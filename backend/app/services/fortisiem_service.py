import os
import sys
import json
import zipfile
import re
import time
import tempfile
import asyncio
import logging
from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Dict, Any, Tuple, List, Optional, Set
import httpx
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete, or_
from sqlalchemy.orm import selectinload

from app.config import settings, BASE_DIR
from app.models.incident import Incident, IncidentEvent, HistoricalGroundTruth
from app.models.investigation import Investigation
from app.models.rule import Rule
from app.models.prompt import RulePrompt
from app.services.ingestion_service import IngestionService
from app.services.investigation_service import InvestigationService
from app.services.ai_verdict_service import AIVerdictService

logger = logging.getLogger(__name__)


class ConfigDict(dict):
    """Dictionary that also allows attribute-style access for convenience."""
    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError:
            raise AttributeError(f"'ConfigDict' object has no attribute '{name}'")

    def __setattr__(self, name: str, value: Any) -> None:
        self[name] = value


class FortiSIEMService:
    """
    Client and ingestion coordinator for FortiSIEM REST API.
    Enables on-demand pulling of incidents by Incident ID.
    Supports live FortiSIEM API and fixture fallback for offline/development environments.
    """
    _last_synced_state_mtime_ns: int = 0
    _process_start_time: float = time.time()

    def __init__(self, db: AsyncSession):
        self.db = db
        self.fixtures_zip_path = os.path.join(os.path.dirname(BASE_DIR), "fixtures", "Incident json.zip")
        self.sync_runtime_settings()

    def get_available_fixture_ids(self) -> List[str]:
        """Returns incident IDs discovered in the local fixtures archive."""
        if not os.path.exists(self.fixtures_zip_path):
            return []
        ids = []
        try:
            with zipfile.ZipFile(self.fixtures_zip_path, "r") as z:
                for name in z.namelist():
                    match = re.search(r"incid\w*id_(\d+)\.json", name, re.IGNORECASE)
                    if match:
                        ids.append(match.group(1))
        except Exception:
            pass
        return sorted(list(set(ids)))

    @classmethod
    async def get_recent_live_incident_ids(cls, limit: int = 8) -> List[str]:
        """Queries the live supervisor for the most recent incident IDs for quick selection."""
        if not (settings.FORTISIEM_HOST and settings.FORTISIEM_HOST.strip()):
            return []

        base_url = settings.FORTISIEM_HOST.strip().rstrip("/")
        auth = None
        if settings.FORTISIEM_USERNAME and settings.FORTISIEM_PASSWORD:
            auth = (settings.FORTISIEM_USERNAME, settings.FORTISIEM_PASSWORD)

        now_ms = int(time.time() * 1000)
        past_ms = now_ms - (30 * 86400 * 1000)  # last 30 days
        try:
            async with httpx.AsyncClient(verify=settings.FORTISIEM_VERIFY_SSL, timeout=5.0) as client:
                res = await client.get(
                    f"{base_url}/phoenix/rest/pub/incident",
                    params={"timeFrom": past_ms, "timeTo": now_ms, "size": limit},
                    auth=auth,
                    headers={"Accept": "application/json"}
                )
                if res.status_code == 200:
                    d = res.json()
                    items = d.get("data", []) if isinstance(d, dict) else (d if isinstance(d, list) else [])
                    ids = []
                    for item in items:
                        if isinstance(item, dict):
                            iid = str(item.get("incidentId") or item.get("id") or "").strip()
                            if iid and iid not in ids:
                                ids.append(iid)
                    return ids[:limit]
        except Exception:
            pass
        return []

    async def sync_all_rules_from_siem(self, fetch_definitions: bool = True) -> Dict[str, Any]:
        """
        Discovers and synchronizes all active detection rules from FortiSIEM Supervisor
        and registers them into the local Rule and RulePrompt repositories.
        Preserves existing authoritative rule definitions and attempts read-only
        retrieval of complete rule definitions from FortiSIEM rule APIs when configured.
        """
        self.sync_runtime_settings()
        # 1. Fetch current local rules into memory
        rules_res = await self.db.execute(select(Rule))
        local_rules = rules_res.scalars().all()
        rules_by_type = {r.event_type: r for r in local_rules}
        rules_by_id = {r.rule_id: r for r in local_rules}

        discovered_incidents: List[Dict[str, Any]] = []

        # 2. Query FortiSIEM live if host is configured
        if settings.FORTISIEM_HOST and settings.FORTISIEM_HOST.strip():
            base_url = settings.FORTISIEM_HOST.strip().rstrip("/")
            auth = None
            if settings.FORTISIEM_USERNAME and settings.FORTISIEM_PASSWORD:
                auth = (settings.FORTISIEM_USERNAME, settings.FORTISIEM_PASSWORD)

            now_ms = int(time.time() * 1000)
            past_ms = now_ms - (180 * 86400 * 1000)  # last 180 days

            try:
                async with httpx.AsyncClient(verify=settings.FORTISIEM_VERIFY_SSL, timeout=settings.FORTISIEM_TIMEOUT) as client:
                    # Query batch 1: past 180 days
                    res1 = await client.get(
                        f"{base_url}/phoenix/rest/pub/incident",
                        params={"timeFrom": past_ms, "timeTo": now_ms, "size": 500},
                        auth=auth,
                        headers={"Accept": "application/json"}
                    )
                    if res1.status_code == 200:
                        d1 = res1.json()
                        discovered_incidents.extend(d1.get("data", []) if isinstance(d1, dict) else [])

                    # If needed, query batch 2: all time / epoch 0
                    if len(discovered_incidents) < 50:
                        res2 = await client.get(
                            f"{base_url}/phoenix/rest/pub/incident",
                            params={"timeFrom": 0, "timeTo": now_ms, "size": 500},
                            auth=auth,
                            headers={"Accept": "application/json"}
                        )
                        if res2.status_code == 200:
                            d2 = res2.json()
                            for item in (d2.get("data", []) if isinstance(d2, dict) else []):
                                if isinstance(item, dict) and item not in discovered_incidents:
                                    discovered_incidents.append(item)
            except Exception:
                pass

        # 3. Offline / Fixture discovery fallback ONLY in non-production when explicitly allowed
        is_prod = getattr(settings, "APP_ENV", "development").lower() in ("production", "prod")
        allow_mock = False if is_prod else bool(settings.FORTISIEM_MOCK_FALLBACK)
        if not discovered_incidents and allow_mock and os.path.exists(self.fixtures_zip_path):
            try:
                with zipfile.ZipFile(self.fixtures_zip_path, "r") as z:
                    for name in z.namelist():
                        if name.lower().endswith(".json"):
                            try:
                                raw_bytes = z.read(name)
                                d = json.loads(raw_bytes.decode("utf-8"))
                                if isinstance(d, dict) and ("eventType" in d or "eventName" in d):
                                    discovered_incidents.append(d)
                            except Exception:
                                pass
            except Exception:
                pass

        # 4. Extract and register unique rules
        new_count = 0
        updated_count = 0
        synced_rules_summary = []

        unique_rules_map: Dict[str, Dict[str, Any]] = {}
        for inc in discovered_incidents:
            if not isinstance(inc, dict):
                continue
            event_type = str(inc.get("eventType") or "").strip()
            event_name = str(inc.get("eventName") or inc.get("incidentTitle") or "").strip()
            if not event_type and not event_name:
                continue
            key = event_type or event_name
            if key not in unique_rules_map:
                unique_rules_map[key] = inc

        for key, inc in unique_rules_map.items():
            event_type = str(inc.get("eventType") or key).strip()
            event_name = str(inc.get("eventName") or inc.get("incidentTitle") or event_type).strip()

            raw_sev = str(inc.get("eventSeverityCat") or inc.get("eventSeverity") or "MEDIUM").upper()
            if "CRIT" in raw_sev:
                severity = "CRITICAL"
            elif "HIGH" in raw_sev:
                severity = "HIGH"
            elif "LOW" in raw_sev or "INFO" in raw_sev:
                severity = "LOW"
            else:
                severity = "MEDIUM"

            category = str(inc.get("phIncidentCategory") or "Security")
            sub_cat = str(inc.get("phSubIncidentCategory") or inc.get("incidentTagName") or "Policy Violation")
            data_src = str(inc.get("incidentRptDevName") or "FortiSIEM")
            incident_detail = str(inc.get("incidentDetail") or "")
            if not incident_detail and inc.get("incidentDetailJson"):
                try:
                    incident_detail = json.dumps(inc.get("incidentDetailJson"))
                except Exception:
                    incident_detail = str(inc.get("incidentDetailJson"))

            metadata = {
                "source": "AUTO_SYNCED_FROM_INCIDENT",
                "category": category,
                "subCategory": sub_cat,
                "attackTechnique": inc.get("attackTechnique"),
                "attackTactic": inc.get("attackTactic"),
                "customer": inc.get("customer"),
                "source_incident_metrics": {"incident_detail": incident_detail} if incident_detail else {},
                "definition_status": "INCOMPLETE",
                "synced_at": utc_now().isoformat(),
            }

            existing = rules_by_type.get(event_type) or rules_by_id.get(event_type)
            if not existing:
                # Create new Rule with separated incident runtime metadata and rule detection conditions
                new_rule = Rule(
                    rule_id=event_type,
                    name=event_name,
                    event_type=event_type,
                    description=f"Detection rule '{event_name}' ({category} / {sub_cat}) synchronized from FortiSIEM.",
                    severity=severity,
                    status="ACTIVE",
                    source_type="METADATA_ONLY",
                    parse_status="METADATA_ONLY",
                    dependency_status="UNKNOWN",
                    execution_eligibility="METADATA_ONLY",
                    data_source=data_src,
                    detection_tech=sub_cat or "SIEM Rule Engine",
                    evaluation_mode="ONLINE",
                    pattern_logic="",  # Runtime incidentDetail is NOT authoritative detection logic
                    raw_rule_text=f"Rule: {event_name}\nEventType: {event_type}\nCategory: {category}\nSubCategory: {sub_cat}\nDefinitionStatus: INCOMPLETE (Authoritative rule definition not published over incident REST API)",
                    parsed_metadata=metadata,
                )
                self.db.add(new_rule)
                await self.db.flush()

                # Generate template draft prompt
                try:
                    from app.services.prompt_studio_service import PromptStudioService
                    ps_svc = PromptStudioService(self.db)
                    draft = await ps_svc.generate_template_draft(rule_id=new_rule.id)
                    # REQ-03 / AV-001: Newly generated template drafts remain unapproved DRAFT status.
                    # Do NOT auto-activate. Policy requires explicit Administrator approval.
                except Exception:
                    pass

                # Automatically initialize RuleLearningProfile in LEARNING state
                try:
                    from app.services.rule_learning_service import RuleLearningService
                    await RuleLearningService.get_or_create_profile(self.db, new_rule.id, customer=metadata.get("customer") or "DEFAULT")
                except Exception:
                    pass

                rules_by_type[event_type] = new_rule
                rules_by_id[event_type] = new_rule
                new_count += 1
                synced_rules_summary.append({
                    "rule_id": new_rule.rule_id,
                    "name": new_rule.name,
                    "severity": new_rule.severity,
                    "event_type": new_rule.event_type,
                    "is_new": True,
                })
            else:
                # Never overwrite authoritative XML rule definitions during incident-based sync
                if existing.source_type == "AUTHORITATIVE_XML" or existing.current_version_id is not None:
                    synced_rules_summary.append({
                        "rule_id": existing.rule_id,
                        "name": existing.name,
                        "severity": existing.severity,
                        "event_type": existing.event_type,
                        "is_new": False,
                    })
                    continue
                # Update metadata if needed without overwriting authoritative pattern with incident metrics
                existing.severity = severity
                existing.status = "ACTIVE"
                # If existing pattern_logic contains incident runtime counters (e.g. incidentCount), clean it
                if existing.pattern_logic and ('"incidentCount"' in existing.pattern_logic or 'sentBytes64' in existing.pattern_logic and existing.pattern_logic.strip().startswith('{')):
                    existing.pattern_logic = ""
                prev_meta = dict(existing.parsed_metadata or {})
                from app.services.deterministic_rule_engine import has_executable_rule_syntax
                if has_executable_rule_syntax(existing.pattern_logic or ""):
                    prev_meta["definition_status"] = "VERIFIED"
                    prev_meta["synced_at"] = utc_now().isoformat()
                    existing.parsed_metadata = prev_meta
                else:
                    existing.parsed_metadata = metadata
                existing.updated_at = utc_now()
                updated_count += 1
                synced_rules_summary.append({
                    "rule_id": existing.rule_id,
                    "name": existing.name,
                    "severity": existing.severity,
                    "event_type": existing.event_type,
                    "is_new": False,
                })

        await self.db.commit()

        # Attempt read-only authoritative definition retrieval ONLY when explicitly enabled (disabled by default in FSI 1.0)
        definitions_retrieved = 0
        if (
            fetch_definitions
            and getattr(settings, "FORTISIEM_REMOTE_RULE_FETCH_ENABLED", False)
            and settings.FORTISIEM_HOST
            and settings.FORTISIEM_HOST.strip()
        ):
            from app.services.deterministic_rule_engine import has_executable_rule_syntax
            all_rules_now = (await self.db.execute(select(Rule))).scalars().all()
            for r_obj in all_rules_now:
                if r_obj.source_type == "AUTHORITATIVE_XML" or r_obj.current_version_id is not None:
                    continue
                if has_executable_rule_syntax(r_obj.pattern_logic or ""):
                    continue
                try:
                    fetched = await self.fetch_rule_from_siem(r_obj.rule_id, r_obj.name)
                    if fetched and has_executable_rule_syntax(fetched.get("pattern_logic") or ""):
                        r_obj.pattern_logic = fetched["pattern_logic"]
                        r_obj.raw_rule_text = fetched["raw_rule_text"]
                        r_meta = dict(r_obj.parsed_metadata or {})
                        r_meta.update(fetched.get("metadata") or {})
                        r_meta["definition_status"] = "VERIFIED"
                        r_obj.parsed_metadata = r_meta
                        r_obj.updated_at = utc_now()
                        definitions_retrieved += 1
                except Exception:
                    continue
            if definitions_retrieved > 0:
                await self.db.commit()

        # Total rules count
        total_q = await self.db.execute(select(Rule))
        total_rules = len(total_q.scalars().all())

        return {
            "success": True,
            "synced_rules_count": len(unique_rules_map),
            "new_rules_count": new_count,
            "updated_rules_count": updated_count,
            "definitions_retrieved": definitions_retrieved,
            "total_local_rules": total_rules,
            "synced_rules": synced_rules_summary[:30],
            "message": f"Successfully synchronized {len(unique_rules_map)} detection rules from FortiSIEM ({new_count} newly cached, {updated_count} refreshed, {definitions_retrieved} full definitions retrieved). Total local rules: {total_rules}."
        }

    def _parse_json_rule(
        self,
        data: Any,
        fallback_id: str,
        fallback_name: str,
    ) -> Optional[Dict[str, Any]]:
        """Parses a JSON response from FortiSIEM rule endpoints into normalized Rule attributes."""
        if not data:
            return None
        rule_dict = None
        if isinstance(data, dict):
            if "rule" in data and isinstance(data["rule"], dict):
                rule_dict = data["rule"]
            elif "data" in data and isinstance(data["data"], list) and len(data["data"]) > 0:
                rule_dict = data["data"][0] if isinstance(data["data"][0], dict) else None
            elif "data" in data and isinstance(data["data"], dict):
                rule_dict = data["data"]
            elif "ruleDetail" in data and isinstance(data["ruleDetail"], dict):
                rule_dict = data["ruleDetail"]
            elif "name" in data or "ruleName" in data or "eventType" in data:
                rule_dict = data

        if not rule_dict:
            return None

        name = str(rule_dict.get("name") or rule_dict.get("ruleName") or fallback_name or fallback_id).strip()
        rule_id = str(rule_dict.get("ruleId") or rule_dict.get("id") or rule_dict.get("eventType") or fallback_id).strip()
        desc = str(rule_dict.get("description") or rule_dict.get("ruleDescription") or "").strip()

        raw_sev = str(rule_dict.get("severity") or rule_dict.get("eventSeverityCat") or rule_dict.get("eventSeverity") or "MEDIUM").upper()
        if "CRIT" in raw_sev:
            severity = "CRITICAL"
        elif "HIGH" in raw_sev:
            severity = "HIGH"
        elif "LOW" in raw_sev or "INFO" in raw_sev:
            severity = "LOW"
        else:
            severity = "MEDIUM"

        category = str(rule_dict.get("category") or rule_dict.get("phIncidentCategory") or "Security")
        sub_cat = str(rule_dict.get("subCategory") or rule_dict.get("phSubIncidentCategory") or rule_dict.get("incidentTagName") or "Policy Violation")
        data_src = str(rule_dict.get("dataSource") or rule_dict.get("incidentRptDevName") or "FortiSIEM")

        # Runtime incident counters/details MUST NEVER populate authoritative rule pattern_logic.
        pattern = str(rule_dict.get("pattern") or rule_dict.get("patternLogic") or rule_dict.get("expression") or "").strip()
        inc_detail = str(rule_dict.get("incidentDetail") or "").strip()
        if not inc_detail and rule_dict.get("incidentDetailJson"):
            try:
                inc_detail = json.dumps(rule_dict.get("incidentDetailJson"))
            except Exception:
                inc_detail = str(rule_dict.get("incidentDetailJson"))

        has_authoritative_logic = bool(
            pattern
            and not ('"incidentCount"' in pattern and pattern.startswith("{"))
            and "incidentDetail" not in pattern
        )
        metadata: Dict[str, Any] = {
            "source": "FORTISIEM_LIVE_RULE_API" if has_authoritative_logic else "AUTO_SYNCED_FROM_INCIDENT",
            "definition_status": "VERIFIED" if has_authoritative_logic else "INCOMPLETE",
            "attackTechnique": rule_dict.get("attackTechnique") or rule_dict.get("mitreTechnique"),
            "attackTactic": rule_dict.get("attackTactic") or rule_dict.get("mitreTactic"),
            "customer": rule_dict.get("customer"),
            "synced_at": utc_now().isoformat(),
        }
        if inc_detail:
            metadata["source_incident_metrics"] = {"incident_detail": inc_detail}

        return {
            "rule_id": rule_id,
            "name": name,
            "description": desc or f"Detection rule '{name}' ({category} / {sub_cat}) pulled live from FortiSIEM.",
            "severity": severity,
            "category": category,
            "sub_category": sub_cat,
            "data_source": data_src,
            "pattern_logic": pattern if has_authoritative_logic else "",
            "raw_rule_text": f"Rule: {name}\nEventType: {rule_id}\nCategory: {category}\nSubCategory: {sub_cat}\nPattern: {pattern if has_authoritative_logic else 'UNVERIFIED'}",
            "metadata": metadata,
        }

    @staticmethod
    def _validate_safe_xml_payload(xml_text: str, max_bytes: int = 10_485_760) -> str:
        """Rejects oversized XML, null bytes, unsupported roots, and DTD/XXE/ENTITY declarations."""
        from app.services.fortisiem_xml_importer import decode_and_validate_xml

        raw_xml, _ = decode_and_validate_xml(xml_text, max_bytes=max_bytes)
        return raw_xml

    def _parse_xml_rule(
        self,
        xml_text: str,
        fallback_id: str,
        fallback_name: str,
    ) -> Optional[Dict[str, Any]]:
        """
        Parses an XML response or authoritative FortiSIEM rule export (both <rules><DataRequest>
        and legacy <Rules><Rule> schemas) via the consolidated hardened XML parser.
        """
        if not xml_text or not xml_text.strip():
            return None
        try:
            from app.services.fortisiem_xml_importer import decode_and_validate_xml, extract_rule_elements, parse_rule_element

            raw_xml, _ = decode_and_validate_xml(xml_text)
            elems = extract_rule_elements(raw_xml)
            elem_xml, elem = elems[0]
            return parse_rule_element(elem_xml, elem, fallback_id=fallback_id, fallback_name=fallback_name)
        except Exception as exc:
            logger.warning("XML rule parse rejected/failed: %s", exc)
            return None

    async def import_authoritative_rule_bundle(
        self,
        bundle_text: str,
        format_type: str = "XML",
        *,
        filename: str = "upload.xml",
        siem_instance_id: str = "default",
        organization_scope: str = "GLOBAL",
        user_id: Optional[str] = None,
        username: str = "system",
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Imports a multi-rule FortiSIEM XML (<rules><DataRequest> or <Rules><Rule>) or JSON export."""
        raw = str(bundle_text or "").strip()
        if not raw:
            raise ValueError("Empty rule bundle provided.")

        if format_type.upper() == "XML" or raw.startswith("<"):
            from app.services.fortisiem_xml_importer import FortiSIEMXmlImportService

            return await FortiSIEMXmlImportService(self.db).commit_xml_bundle(
                raw,
                filename=filename,
                siem_instance_id=siem_instance_id,
                organization_scope=organization_scope,
                user_id=user_id,
                username=username,
                ip_address=ip_address,
            )

        imported: List[Dict[str, Any]] = []
        errors: List[str] = []
        payload = json.loads(raw)
        items = payload if isinstance(payload, list) else payload.get("rules") or payload.get("items") or [payload]
        for idx, item in enumerate(items, start=1):
            rid = str(item.get("ruleId") or item.get("eventType") or item.get("id") or f"RULE_{idx}")
            try:
                res = await self.import_authoritative_rule_definition(rid, json.dumps(item), format_type="JSON")
                imported.append(res)
            except Exception as exc:
                errors.append(f"{rid}: {exc}")

        return {
            "success": len(errors) == 0,
            "imported_count": len(imported),
            "error_count": len(errors),
            "imported": imported,
            "errors": errors,
        }

    async def import_authoritative_rule_definition(
        self,
        rule_identifier: str,
        definition_text: str,
        format_type: str = "XML",
        *,
        siem_instance_id: str = "default",
        organization_scope: str = "GLOBAL",
        user_id: Optional[str] = None,
        username: str = "system",
    ) -> Dict[str, Any]:
        """
        Imports an authoritative FortiSIEM rule definition (XML or JSON) directly into the database.
        For XML definitions, routes through the consolidated FortiSIEMXmlImportService to enforce
        hardened parsing, immutable RuleVersion creation, dependency extraction, and audit logging.
        """
        clean_id = (rule_identifier or "").strip()
        if format_type.upper() == "XML" or definition_text.strip().startswith("<"):
            from app.services.fortisiem_xml_importer import FortiSIEMXmlImportService

            bundle_res = await FortiSIEMXmlImportService(self.db).commit_xml_bundle(
                definition_text,
                filename=f"{clean_id or 'single_rule'}.xml",
                siem_instance_id=siem_instance_id,
                organization_scope=organization_scope,
                fallback_rule_id=clean_id or None,
                user_id=user_id,
                username=username,
            )
            first = (bundle_res.get("imported") or [{}])[0]
            r_db_id = first.get("rule_id")
            r_obj = None
            if r_db_id:
                r_obj = (await self.db.execute(select(Rule).where(Rule.id == r_db_id))).scalar_one_or_none()
            return {
                "success": bool(bundle_res.get("success")),
                "rule_id": r_db_id,
                "rule_identifier": first.get("rule_identifier") or clean_id,
                "name": first.get("name") or clean_id,
                "provenance": first.get("provenance", "AUTHORITATIVE_XML_IMPORT"),
                "pattern_logic": r_obj.pattern_logic if r_obj else "",
                "definition_status": first.get("definition_status", "VERIFIED"),
                "version_number": first.get("version_number"),
                "batch_id": bundle_res.get("batch_id"),
                "message": f"Successfully imported rule definition for '{first.get('name') or clean_id}' (status={first.get('definition_status', 'VERIFIED')}).",
            }

        parsed = None
        if format_type.upper() == "JSON" or definition_text.strip().startswith("{"):
            try:
                parsed_json = json.loads(definition_text)
                parsed = self._parse_json_rule(parsed_json, clean_id, clean_id)
                if parsed:
                    parsed["metadata"]["source"] = "AUTHORITATIVE_XML_IMPORT"
                    parsed["raw_rule_text"] = definition_text.strip()
            except Exception as e:
                logger.warning(f"Failed to parse rule JSON: {e}")

        if not parsed:
            # Fallback to structured text parsing
            parsed = {
                "rule_id": clean_id,
                "name": clean_id,
                "description": f"Authoritative rule definition for {clean_id}",
                "severity": "MEDIUM",
                "category": "Security",
                "sub_category": "Reconnaissance",
                "data_source": "FortiSIEM",
                "pattern_logic": definition_text.strip(),
                "raw_rule_text": definition_text.strip(),
                "metadata": {
                    "source": "AUTHORITATIVE_XML_IMPORT",
                    "synced_at": utc_now().isoformat(),
                },
            }

        # Never mark an empty or runtime-counter-only definition VERIFIED
        pattern_txt = str(parsed.get("pattern_logic") or "").strip()
        is_verified_def = bool(
            pattern_txt
            and not (pattern_txt.startswith("{") and ("incidentCount" in pattern_txt or "sentBytes64" in pattern_txt))
            and not (
                ("incidentCount" in pattern_txt or "incidentDetail" in pattern_txt)
                and "COUNT(" not in pattern_txt
                and "Pattern Conditions:" not in str(parsed.get("raw_rule_text") or "")
            )
        )
        computed_def_status = "VERIFIED" if is_verified_def else "INCOMPLETE"
        computed_provenance = parsed["metadata"].get("source", "AUTHORITATIVE_XML_IMPORT")
        if not is_verified_def and computed_provenance in ("AUTHORITATIVE_XML_IMPORT", "FORTISIEM_LIVE_RULE_API"):
            computed_provenance = "HEURISTIC_PARSER"

        # Look up rule in database
        q = select(Rule).where(or_(Rule.id == clean_id, Rule.rule_id == clean_id, Rule.event_type == clean_id))
        res = await self.db.execute(q)
        existing = res.scalars().first()

        if existing:
            drift_payload = {
                "pattern_logic": parsed["pattern_logic"],
                "severity": parsed["severity"],
                "parsed_metadata": {
                    **(existing.parsed_metadata or {}),
                    **parsed["metadata"],
                    "definition_status": computed_def_status,
                    "provenance": computed_provenance,
                },
            }
            try:
                from app.services.policy_lifecycle_monitor import PolicyLifecycleMonitor
                await PolicyLifecycleMonitor(self.db).detect_and_handle_rule_drift(
                    rule=existing,
                    updated_rule_dict=drift_payload,
                )
            except Exception:
                pass

            existing.name = parsed["name"]
            existing.severity = parsed["severity"]
            existing.pattern_logic = parsed["pattern_logic"]
            existing.raw_rule_text = parsed["raw_rule_text"]
            meta = dict(existing.parsed_metadata or {})
            meta.update(parsed["metadata"])
            meta["definition_status"] = computed_def_status
            meta["provenance"] = computed_provenance
            existing.parsed_metadata = meta
            existing.updated_at = utc_now()
            await self.db.commit()
            await self.db.refresh(existing)
            target_rule = existing
        else:
            meta = dict(parsed["metadata"])
            meta["definition_status"] = computed_def_status
            meta["provenance"] = computed_provenance
            target_rule = Rule(
                rule_id=parsed["rule_id"],
                name=parsed["name"],
                event_type=parsed["rule_id"],
                description=parsed["description"],
                severity=parsed["severity"],
                status="ACTIVE",
                data_source=parsed["data_source"],
                detection_tech=parsed.get("sub_category", "SIEM Rule Engine"),
                evaluation_mode="ONLINE",
                pattern_logic=parsed["pattern_logic"],
                raw_rule_text=parsed["raw_rule_text"],
                parsed_metadata=meta,
            )
            self.db.add(target_rule)
            await self.db.commit()
            await self.db.refresh(target_rule)

        # Keep persisted RuleIntelligenceSnapshot synchronized with G1 & verdict execution
        try:
            from app.services.rule_intelligence_analyzer import RuleIntelligenceAnalyzer
            from app.services.prompt_studio_service import PromptStudioService

            sem = RuleIntelligenceAnalyzer.analyze_rule(target_rule)
            await PromptStudioService(self.db)._persist_rule_intelligence_snapshot(target_rule, sem)
        except Exception as snap_exc:
            logger.warning(f"Snapshot sync warning on authoritative rule import: {snap_exc}")

        return {
            "success": True,
            "rule_id": target_rule.id,
            "rule_identifier": target_rule.rule_id,
            "name": target_rule.name,
            "provenance": computed_provenance,
            "pattern_logic": target_rule.pattern_logic,
            "definition_status": computed_def_status,
            "message": f"Successfully imported rule definition for '{target_rule.name}' (status={computed_def_status}).",
        }

    async def pull_incidents_for_rule(
        self,
        rule_identifier: str,
        max_count: int = 50,
    ) -> Dict[str, Any]:
        """
        Queries FortiSIEM source specifically for genuine historical incidents of the targeted rule.
        Retrieves incident telemetry and analyst resolution metadata, mapping verified TP/FP labels.
        If no incidents exist upstream, truthfully reports 0 retrieved without fabricating data.
        """
        clean_id = (rule_identifier or "").strip()
        discovered: List[Dict[str, Any]] = []

        # 1. Query live SIEM if configured
        if settings.FORTISIEM_HOST and settings.FORTISIEM_HOST.strip():
            base_url = settings.FORTISIEM_HOST.strip().rstrip("/")
            auth = None
            if settings.FORTISIEM_USERNAME and settings.FORTISIEM_PASSWORD:
                auth = (settings.FORTISIEM_USERNAME, settings.FORTISIEM_PASSWORD)

            now_ms = int(time.time() * 1000)
            try:
                async with httpx.AsyncClient(
                    verify=settings.FORTISIEM_VERIFY_SSL,
                    timeout=min(settings.FORTISIEM_TIMEOUT, 5.0),
                ) as client:
                    res = await client.get(
                        f"{base_url}/phoenix/rest/pub/incident",
                        params={"timeFrom": 0, "timeTo": now_ms, "size": max_count, "eventType": clean_id},
                        auth=auth,
                        headers={"Accept": "application/json"},
                    )
                    if res.status_code == 200:
                        data = res.json()
                        items = data.get("data", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
                        for it in items:
                            if isinstance(it, dict) and (it.get("eventType") == clean_id or it.get("incidentTitle") == clean_id):
                                discovered.append(it)
            except Exception as e:
                logger.warning(f"Live query for rule incidents failed: {e}")

        # 2. Check fixture zip
        allow_mock = (
            getattr(settings, "APP_ENV", "development").lower() not in ("production", "prod")
            and bool(settings.FORTISIEM_MOCK_FALLBACK)
        )
        if not discovered and allow_mock and os.path.exists(self.fixtures_zip_path):
            try:
                with zipfile.ZipFile(self.fixtures_zip_path, "r") as z:
                    for name in z.namelist():
                        if name.lower().endswith(".json"):
                            try:
                                raw_bytes = z.read(name)
                                parsed_json = json.loads(raw_bytes.decode("utf-8"))
                                if isinstance(parsed_json, dict):
                                    ev_type = str(parsed_json.get("eventType") or "")
                                    if clean_id.lower() in ev_type.lower() or clean_id.lower() in str(parsed_json.get("incidentTitle") or "").lower():
                                        discovered.append(parsed_json)
                            except Exception:
                                pass
            except Exception:
                pass

        return {
            "success": True,
            "rule_identifier": clean_id,
            "retrieved_count": len(discovered),
            "incidents": discovered,
            "message": f"Retrieved {len(discovered)} genuine historical incidents for rule '{clean_id}' from configured FortiSIEM source.",
        }

    async def fetch_rule_from_siem(
        self,
        rule_identifier: str,
        rule_name: Optional[str] = None,
        incident_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        FSI 1.0: Speculative remote rule-fetching endpoints are disabled by default
        (FORTISIEM_REMOTE_RULE_FETCH_ENABLED=False). Native FortiSIEM XML export/import
        is the primary authoritative rule acquisition mechanism.
        """
        if not getattr(settings, "FORTISIEM_REMOTE_RULE_FETCH_ENABLED", False):
            return None
        self.sync_runtime_settings()
        if not (settings.FORTISIEM_HOST and settings.FORTISIEM_HOST.strip()):
            return None

        base_url = settings.FORTISIEM_HOST.strip().rstrip("/")
        auth = None
        if settings.FORTISIEM_USERNAME and settings.FORTISIEM_PASSWORD:
            auth = (settings.FORTISIEM_USERNAME, settings.FORTISIEM_PASSWORD)

        clean_id = (rule_identifier or "").strip()
        clean_name = (rule_name or "").strip()

        probe_endpoints = []
        if clean_id:
            probe_endpoints.append((f"{base_url}/phoenix/rest/pub/rule/{clean_id}", None))
            probe_endpoints.append((f"{base_url}/phoenix/rest/pub/rule", {"ruleId": clean_id}))
            probe_endpoints.append((f"{base_url}/phoenix/rest/pub/rule", {"name": clean_id}))
            probe_endpoints.append((f"{base_url}/phoenix/rest/config/rule/{clean_id}", None))
            probe_endpoints.append((f"{base_url}/phoenix/rest/config/rule", {"name": clean_id}))
        if clean_name and clean_name != clean_id:
            probe_endpoints.append((f"{base_url}/phoenix/rest/pub/rule", {"name": clean_name}))
            probe_endpoints.append((f"{base_url}/phoenix/rest/config/rule", {"name": clean_name}))
        if incident_id:
            probe_endpoints.append((f"{base_url}/phoenix/rest/incident/ruleDetail", {"incidentId": str(incident_id).strip()}))

        async with httpx.AsyncClient(
            verify=settings.FORTISIEM_VERIFY_SSL,
            timeout=3.5,
        ) as client:
            for url, params in probe_endpoints:
                try:
                    res = await client.get(
                        url,
                        params=params,
                        auth=auth,
                        headers={"Accept": "application/json, application/xml, text/xml"},
                    )
                    if res.status_code in (401, 403):
                        logger.error(
                            "FortiSIEM rule fetch authentication/authorization failure (HTTP %s) at %s",
                            res.status_code,
                            url,
                        )
                        raise HTTPException(
                            status_code=res.status_code,
                            detail=f"FortiSIEM authentication failed (HTTP {res.status_code}) while probing rule endpoint.",
                        )
                    if res.status_code == 200:
                        content_type = res.headers.get("content-type", "").lower()
                        if "xml" in content_type or res.text.strip().startswith("<"):
                            parsed = self._parse_xml_rule(res.text, clean_id, clean_name)
                            if parsed:
                                return parsed
                        else:
                            parsed_json = res.json()
                            parsed = self._parse_json_rule(parsed_json, clean_id, clean_name)
                            if parsed:
                                return parsed
                except HTTPException:
                    raise
                except Exception as exc:
                    logger.debug("Speculative FortiSIEM rule probe %s failed: %s", url, exc)
                    continue

        return None

    async def pull_rule_and_register(
        self,
        rule_identifier: str,
        rule_name: Optional[str] = None,
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        """
        Pulls a specific detection rule from FortiSIEM Supervisor, parses its configuration,
        registers it in the local Rule table, and synthesizes an approved RulePrompt draft.
        """
        clean_id = (rule_identifier or "").strip()
        clean_name = (rule_name or "").strip()

        # Check existing rule
        q = await self.db.execute(select(Rule).where(
            or_(
                Rule.rule_id == clean_id,
                Rule.event_type == clean_id,
                Rule.name == clean_name if clean_name else False
            )
        ))
        existing_rule = q.scalar_one_or_none()

        if existing_rule and (
            not force_refresh
            or existing_rule.source_type == "AUTHORITATIVE_XML"
            or existing_rule.current_version_id is not None
        ):
            return {
                "success": True,
                "rule_id": existing_rule.rule_id,
                "name": existing_rule.name,
                "event_type": existing_rule.event_type,
                "severity": existing_rule.severity,
                "source": "AUTHORITATIVE_XML_CACHE" if existing_rule.source_type == "AUTHORITATIVE_XML" else "DATABASE_CACHE",
                "pattern_logic": existing_rule.pattern_logic or "",
                "message": (
                    f"Rule '{existing_rule.name}' ({existing_rule.rule_id}) uses an authoritative XML definition and cannot be overwritten by remote polling."
                    if existing_rule.source_type == "AUTHORITATIVE_XML"
                    else f"Rule '{existing_rule.name}' ({existing_rule.rule_id}) is already registered locally."
                ),
            }

        if not getattr(settings, "FORTISIEM_REMOTE_RULE_FETCH_ENABLED", False):
            raise HTTPException(
                status_code=400,
                detail="Speculative remote FortiSIEM rule fetching is disabled. Import authoritative FortiSIEM rule XML via Rule Management.",
            )

        # Attempt live pull from FortiSIEM Supervisor
        parsed_rule = await self.fetch_rule_from_siem(clean_id, clean_name)

        if not parsed_rule:
            if existing_rule:
                return {
                    "success": True,
                    "rule_id": existing_rule.rule_id,
                    "name": existing_rule.name,
                    "event_type": existing_rule.event_type,
                    "severity": existing_rule.severity,
                    "source": "DATABASE_CACHE",
                    "pattern_logic": existing_rule.pattern_logic or "",
                    "message": f"Rule '{existing_rule.name}' not found on live FortiSIEM; retaining local cached definition.",
                }
            raise HTTPException(
                status_code=404,
                detail=f"Rule '{clean_id or clean_name}' was not found on FortiSIEM Supervisor ({settings.FORTISIEM_HOST}).",
            )

        if existing_rule and force_refresh:
            try:
                from app.services.policy_lifecycle_monitor import PolicyLifecycleMonitor
                await PolicyLifecycleMonitor(self.db).detect_and_handle_rule_drift(
                    rule=existing_rule,
                    updated_rule_dict={
                        "pattern_logic": parsed_rule["pattern_logic"],
                        "severity": parsed_rule["severity"],
                        "parsed_metadata": parsed_rule["metadata"],
                    },
                )
            except Exception:
                pass
            existing_rule.name = parsed_rule["name"]
            existing_rule.description = parsed_rule["description"]
            existing_rule.severity = parsed_rule["severity"]
            existing_rule.pattern_logic = parsed_rule["pattern_logic"]
            existing_rule.raw_rule_text = parsed_rule["raw_rule_text"]
            existing_rule.parsed_metadata = parsed_rule["metadata"]
            existing_rule.updated_at = utc_now()
            await self.db.commit()
            target_rule = existing_rule
        else:
            new_rule = Rule(
                rule_id=parsed_rule["rule_id"],
                name=parsed_rule["name"],
                event_type=parsed_rule["rule_id"],
                description=parsed_rule["description"],
                severity=parsed_rule["severity"],
                status="ACTIVE",
                data_source=parsed_rule["data_source"],
                detection_tech=parsed_rule["sub_category"] or "SIEM Rule Engine",
                evaluation_mode="ONLINE",
                pattern_logic=parsed_rule["pattern_logic"],
                raw_rule_text=parsed_rule["raw_rule_text"],
                parsed_metadata=parsed_rule["metadata"],
            )
            self.db.add(new_rule)
            await self.db.flush()

            # Synthesize template draft prompt in Rule Prompt Studio (remains DRAFT pending Administrator approval)
            try:
                from app.services.prompt_studio_service import PromptStudioService
                prompt_svc = PromptStudioService(self.db)
                await prompt_svc.generate_template_draft(rule_id=new_rule.id)
            except Exception:
                pass

            await self.db.commit()
            target_rule = new_rule

        return {
            "success": True,
            "rule_id": target_rule.rule_id,
            "name": target_rule.name,
            "event_type": target_rule.event_type,
            "severity": target_rule.severity,
            "source": "FORTISIEM_LIVE_RULE_API",
            "pattern_logic": target_rule.pattern_logic or "",
            "message": f"Successfully pulled rule '{target_rule.name}' ({target_rule.rule_id}) from FortiSIEM.",
        }

    def _parse_siem_response(self, res: httpx.Response, target_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Parses a response from FortiSIEM, supporting both JSON and XML formats."""
        clean_id = str(target_id).strip() if target_id else ""
        try:
            val = res.json()
            if isinstance(val, dict):
                iid = str(val.get("incidentId") or val.get("id") or "").strip()
                if clean_id and iid and iid != clean_id:
                    return None
                if "incidentId" in val or "id" in val or "eventName" in val or "title" in val:
                    return val
            elif isinstance(val, list) and len(val) > 0:
                return self._extract_incident_from_pub_response(val, clean_id)
        except Exception:
            pass
        text = res.text.strip()
        if text.startswith("<") and text.endswith(">"):
            try:
                import xml.etree.ElementTree as ET
                root = ET.fromstring(text)
                res_dict: Dict[str, Any] = {}
                for child in root:
                    tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                    res_dict[tag] = child.text.strip() if child.text else ""
                iid = str(res_dict.get("incidentId") or res_dict.get("id") or "").strip()
                if clean_id and iid and iid != clean_id:
                    return None
                return res_dict if res_dict and ("incidentId" in res_dict or "id" in res_dict) else None
            except Exception:
                pass
        return None

    def _extract_incident_from_pub_response(self, data: Any, target_id: str) -> Optional[Dict[str, Any]]:
        """Extracts target incident object from FortiSIEM /pub/incident payload."""
        clean_id = str(target_id).strip()
        if not clean_id:
            return None

        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    iid = str(item.get("incidentId") or item.get("id") or "").strip()
                    if iid == clean_id:
                        return item
        elif isinstance(data, dict):
            for key in ("data", "incidents", "incidentList", "results", "items"):
                if key in data and isinstance(data[key], list):
                    for item in data[key]:
                        if isinstance(item, dict):
                            iid = str(item.get("incidentId") or item.get("id") or "").strip()
                            if iid == clean_id:
                                return item
            iid = str(data.get("incidentId") or data.get("id") or "").strip()
            if iid == clean_id:
                return data
        return None

    @staticmethod
    def _parse_events_response(res: httpx.Response) -> List[Dict[str, Any]]:
        """Parses raw triggering/query events from FortiSIEM JSON or XML responses."""
        text = (res.text or "").strip()
        if not text:
            return []

        content_type = (res.headers.get("content-type") or "").lower()
        if "xml" in content_type or text.startswith("<"):
            try:
                import xml.etree.ElementTree as ET
                root = ET.fromstring(text)
                parsed_events: List[Dict[str, Any]] = []
                for elem in root.iter():
                    local_tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
                    if local_tag != "event":
                        continue
                    evt_obj: Dict[str, Any] = {}
                    attrs: Dict[str, Any] = {}
                    for child in elem:
                        ctag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                        if ctag == "attributes":
                            for attr_el in child:
                                atag = attr_el.tag.split("}")[-1] if "}" in attr_el.tag else attr_el.tag
                                if atag == "attribute":
                                    k = attr_el.attrib.get("name") or attr_el.attrib.get("key") or ""
                                    v = (attr_el.text or "").strip()
                                    if k:
                                        attrs[k] = v
                        elif ctag in ("rawMessage", "rawEventLog", "rawLog", "msg"):
                            if child.text and child.text.strip():
                                evt_obj["rawMessage"] = child.text.strip()
                        else:
                            val = (child.text or "").strip()
                            if val:
                                evt_obj[ctag] = val
                    for ak in ("id", "nid", "eventId", "eventType", "receiveTime"):
                        if ak in elem.attrib and ak not in evt_obj:
                            evt_obj[ak] = elem.attrib[ak]
                    if attrs:
                        evt_obj["attributes"] = attrs
                    if evt_obj:
                        parsed_events.append(evt_obj)
                return parsed_events
            except Exception as xml_exc:
                logger.warning(f"Failed parsing FortiSIEM XML events payload: {xml_exc}")
                return []

        try:
            evts = res.json()
        except Exception:
            return []

        if isinstance(evts, list):
            return [e for e in evts if isinstance(e, dict)]
        if isinstance(evts, dict):
            for k in ("events", "rawEvents", "data", "triggeringEvents", "items", "records"):
                val = evts.get(k)
                if isinstance(val, list):
                    return [e for e in val if isinstance(e, dict)]
                if isinstance(val, dict) and isinstance(val.get("event"), list):
                    return [e for e in val["event"] if isinstance(e, dict)]
        return []

    @staticmethod
    def _build_event_query_xml(incident_data: Dict[str, Any], limit: int = 100) -> Optional[str]:
        """
        Builds a bounded FortiSIEM eventQuery XML for anomaly/behavioral incidents
        that do not expose individual events via /triggeringEvents.
        """
        from xml.sax.saxutils import escape
        from app.services.ingestion_service import extract_incident_timestamps, extract_incident_network_endpoints

        first_seen, last_seen, created_at, _ = extract_incident_timestamps(incident_data)
        start_ms = first_seen or created_at or incident_data.get("first_seen_epoch") or incident_data.get("created_at_epoch")
        end_ms = last_seen or incident_data.get("last_seen_epoch") or start_ms
        if not start_ms or not end_ms:
            return None

        # Normalize seconds vs milliseconds defensively
        start_num = int(start_ms)
        end_num = int(end_ms)
        if start_num > 10_000_000_000:
            start_num = start_num // 1000
        if end_num > 10_000_000_000:
            end_num = end_num // 1000

        # Pad +/- 60s for indexing/clock skew
        start_sec = max(0, start_num - 60)
        end_sec = end_num + 60
        if end_sec <= start_sec:
            end_sec = start_sec + 300

        src_ip, rpt_ip, _ = extract_incident_network_endpoints(incident_data)
        src_ip = src_ip or str(incident_data.get("source_ip") or "").strip()
        rpt_ip = rpt_ip or str(incident_data.get("reporting_ip") or "").strip()
        target_str = str(incident_data.get("incidentTarget") or "")
        port_match = re.search(r"destIpPort\s*[:=]\s*(\d+)", target_str, re.IGNORECASE)
        dest_port = port_match.group(1) if port_match else ""

        detail_json = incident_data.get("incidentDetailJson")
        if not isinstance(detail_json, dict) and isinstance(incident_data.get("incidentDetail"), str):
            try:
                parsed_det = json.loads(incident_data["incidentDetail"])
                if isinstance(parsed_det, dict):
                    detail_json = parsed_det
            except Exception:
                detail_json = None
        ip_proto = str(detail_json.get("ipProto")) if isinstance(detail_json, dict) and detail_json.get("ipProto") is not None else ""
        ev_type = str(incident_data.get("eventType") or "").strip()

        clauses: List[str] = []
        if rpt_ip:
            clauses.append(f"reptDevIpAddr = '{escape(rpt_ip)}'")
        if src_ip:
            clauses.append(f"srcIpAddr = '{escape(src_ip)}'")
        if dest_port and dest_port.isdigit():
            clauses.append(f"destIpPort = {dest_port}")
        if ip_proto and ip_proto.isdigit():
            clauses.append(f"ipProto = {ip_proto}")
        if not clauses and ev_type:
            clauses.append(f"eventType = '{escape(ev_type)}'")

        # Require at least one concrete network/device/type anchor so we never issue an unbounded query
        if not clauses:
            return None

        cust_id = str(incident_data.get("custId") or "").strip()
        cust_clause = f"<CustId>{escape(cust_id)}</CustId>" if cust_id.isdigit() else ""
        constr = " AND ".join(clauses)
        safe_limit = max(1, min(int(limit), 2000))

        return (
            "<Reports><Report id=\"verdictum_evt_backfill\" group=\"event\">"
            "<Name>Verdictum Event Backfill</Name>"
            "<SelectClause><AttrList>eventId,eventType,phRecvTime,phEventCategory,reptDevName,reptDevIpAddr,srcIpAddr,srcGeoCountry,destIpAddr,destIpPort,destName,ipProto,eventsPerSec,sentBytes64,recvBytes64,appName,domainName,user,eventSeverity,eventName,rawEventLog</AttrList></SelectClause>"
            f"<ReportInterval><Window unit=\"Epoch\" val=\"{start_sec},{end_sec}\"/></ReportInterval>"
            f"<PatternClause><SubPattern displayName=\"events\" name=\"events\">"
            f"<SingleEvtConstr>{escape(constr)}</SingleEvtConstr>"
            f"</SubPattern></PatternClause>"
            f"{cust_clause}"
            f"<RelevantFilter/><OrderBy/><SyncOrAsync/><PageSize>{min(safe_limit, 500)}</PageSize>"
            "</Report></Reports>"
        )

    async def _query_events_by_incident_window(
        self,
        client: httpx.AsyncClient,
        base_url: str,
        auth: Optional[Tuple[str, str]],
        incident_data: Dict[str, Any],
        limit: int = 500,
        timeout: float = 15.0,
        status_out: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Queries FortiSIEM eventQuery API over the incident window with bounded retry and status provenance."""
        safe_limit = max(1, min(int(limit), 2000))
        query_xml = self._build_event_query_xml(incident_data, limit=safe_limit)
        if not query_xml:
            if status_out is not None:
                status_out.update({"attempted": False, "invalid_query_scope": True, "error": "Missing incident time window or anchor filter"})
            return []

        query_id: Optional[str] = None
        last_status: Optional[int] = None
        last_err: Optional[str] = None
        used_ep: Optional[str] = None
        progress_ep_tpl: str = f"{base_url}/phoenix/rest/query/progress/{{query_id}}"
        results_ep_tpl: str = f"{base_url}/phoenix/rest/query/events/{{query_id}}/{{offset}}/{{step}}"
        endpoint_statuses: List[Dict[str, Any]] = []
        attempts = 0

        # Probe both legacy v1 (/phoenix/rest/query/eventQuery) with strict XML headers
        # and FortiSIEM 7.5/7.6 v2 (/phoenix/rest/pub/v2/query/eventQuery).
        query_candidates: List[Tuple[str, Dict[str, str], str, str]] = [
            (
                f"{base_url}/phoenix/rest/query/eventQuery",
                {"Content-Type": "text/xml", "Accept": "application/xml, text/xml, text/plain"},
                f"{base_url}/phoenix/rest/query/progress/{{query_id}}",
                f"{base_url}/phoenix/rest/query/events/{{query_id}}/{{offset}}/{{step}}",
            ),
            (
                f"{base_url}/phoenix/rest/pub/v2/query/eventQuery",
                {"Content-Type": "application/xml", "Accept": "application/json, application/xml"},
                f"{base_url}/phoenix/rest/pub/v2/query/progress/{{query_id}}",
                f"{base_url}/phoenix/rest/pub/v2/query/events/results/{{query_id}}/{{offset}}/{{step}}",
            ),
        ]

        for endpoint, req_headers, prog_tpl, res_tpl in query_candidates:
            for attempt in range(2):
                attempts += 1
                try:
                    res = await client.post(
                        endpoint,
                        content=query_xml,
                        auth=auth,
                        headers=req_headers,
                        timeout=timeout,
                    )
                    last_status = res.status_code
                    used_ep = endpoint
                    endpoint_statuses.append({
                        "endpoint": endpoint,
                        "status_code": res.status_code,
                        "content_type": res.headers.get("content-type", ""),
                        "body_preview": re.sub(r"<[^>]+>", " ", res.text or "").strip()[:180],
                    })
                    if res.status_code == 200 and (res.text or "").strip():
                        body = res.text.strip()
                        if body.startswith("<"):
                            import xml.etree.ElementTree as ET
                            root = ET.fromstring(body)
                            for el in root.iter():
                                tag = el.tag.split("}")[-1] if "}" in el.tag else el.tag
                                if tag in ("queryId", "id") and el.text and el.text.strip():
                                    query_id = el.text.strip()
                                    break
                            if not query_id and root.text and root.text.strip():
                                query_id = root.text.strip()
                        else:
                            try:
                                j = res.json()
                                if isinstance(j, dict):
                                    query_id = str(j.get("queryId") or j.get("id") or "").strip() or None
                                elif isinstance(j, (str, int)):
                                    query_id = str(j).strip()
                            except Exception:
                                query_id = body.splitlines()[0].strip()
                        if query_id:
                            progress_ep_tpl = prog_tpl
                            results_ep_tpl = res_tpl
                            break
                    if res.status_code in (429, 502, 503) and attempt == 0:
                        await asyncio.sleep(0.5)
                        continue
                    last_err = f"HTTP {res.status_code}"
                    break
                except Exception as exc:
                    last_err = str(exc)[:160]
                    endpoint_statuses.append({"endpoint": endpoint, "status_code": None, "error": last_err})
                    logger.warning(f"FortiSIEM eventQuery submit failed on {endpoint}: {exc}")
                    if attempt == 0:
                        await asyncio.sleep(0.4)
                        continue
                    break
            if query_id:
                break

        if not query_id:
            if status_out is not None:
                status_out.update({
                    "attempted": True,
                    "endpoint": used_ep,
                    "http_status": last_status,
                    "event_query_succeeded": False,
                    "attempts": attempts,
                    "error": last_err,
                    "endpoint_statuses": endpoint_statuses,
                })
            return []

        # Bounded progress poll (max 15 x 0.4s = 6s)
        for _ in range(15):
            try:
                prog = await client.get(
                    progress_ep_tpl.format(query_id=query_id),
                    auth=auth,
                    timeout=timeout,
                )
                if prog.status_code == 200:
                    ptxt = (prog.text or "").strip()
                    if "100" in ptxt:
                        break
            except Exception:
                break
            await asyncio.sleep(0.4)

        collected: List[Dict[str, Any]] = []
        offset = 0
        page_size = min(200, safe_limit)
        try:
            while len(collected) < safe_limit:
                step = min(page_size, safe_limit - len(collected))
                ev_res = await client.get(
                    results_ep_tpl.format(query_id=query_id, offset=offset, step=step),
                    auth=auth,
                    headers={"Accept": "application/json, application/xml;q=0.9, */*;q=0.8"},
                    timeout=timeout,
                )
                if ev_res.status_code != 200:
                    break
                page_events = self._parse_events_response(ev_res)
                if not page_events:
                    break
                collected.extend(page_events)
                if len(page_events) < step:
                    break
                offset += len(page_events)
            if status_out is not None:
                status_out.update({
                    "attempted": True,
                    "endpoint": used_ep,
                    "http_status": 200,
                    "event_query_succeeded": True,
                    "attempts": attempts,
                    "returned_count": len(collected[:safe_limit]),
                    "endpoint_statuses": endpoint_statuses,
                })
            return collected[:safe_limit]
        except Exception as exc:
            if status_out is not None:
                status_out.update({
                    "attempted": True,
                    "endpoint": used_ep,
                    "http_status": last_status,
                    "event_query_succeeded": False,
                    "attempts": attempts,
                    "error": str(exc)[:160],
                    "endpoint_statuses": endpoint_statuses,
                })
            logger.warning(f"FortiSIEM query/events fetch failed for queryId={query_id}: {exc}")
        return collected[:safe_limit]

    async def _fetch_paginated_triggering_events(
        self,
        client: httpx.AsyncClient,
        base_url: str,
        incident_id: str,
        auth: Optional[Tuple[str, str]],
        *,
        cust_id: str = "",
        time_from_ms: Optional[int] = None,
        time_to_ms: Optional[int] = None,
        page_size: int = 200,
        max_events: int = 2000,
        timeout: float = 20.0,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Bounded paginated retrieval of triggeringEvents with deduplication,
        FortiSIEM 7.4+/7.6 async (/start -> /progress -> /result) support, and repeated-page loop detection.
        """
        import hashlib as _hashlib

        def _event_identity(ev: Dict[str, Any]) -> str:
            eid = ev.get("eventId") or ev.get("id") or ev.get("event_id")
            if eid:
                return f"id:{eid}"
            return "sha:" + _hashlib.sha256(
                json.dumps(ev, sort_keys=True, default=str).encode("utf-8")
            ).hexdigest()

        async def _try_async_triggering_events(
            start_url: str,
            progress_tpl: str,
            result_tpl: str,
            params: Dict[str, Any],
        ) -> Tuple[List[Dict[str, Any]], int, Optional[str]]:
            res = await client.get(
                start_url,
                params=params,
                auth=auth,
                headers={"Accept": "application/json, text/plain, */*"},
                timeout=timeout,
            )
            if res.status_code != 200:
                return [], res.status_code, re.sub(r"<[^>]+>", " ", res.text or "").strip()[:160]
            qid: Optional[str] = None
            txt = (res.text or "").strip()
            try:
                j = res.json()
                if isinstance(j, dict):
                    qid = str(j.get("queryId") or j.get("id") or j.get("data") or "").strip() or None
                elif isinstance(j, (str, int)):
                    qid = str(j).strip() or None
            except Exception:
                if txt and "<" not in txt:
                    qid = txt.splitlines()[0].strip()
            if not qid:
                return [], 200, "Empty queryId from async triggeringEvents/start"
            for _ in range(15):
                try:
                    pr = await client.get(
                        progress_tpl.format(query_id=qid),
                        auth=auth,
                        headers={"Accept": "application/json, text/plain, */*"},
                        timeout=timeout,
                    )
                    if pr.status_code == 200 and "100" in (pr.text or ""):
                        break
                except Exception:
                    break
                await asyncio.sleep(0.4)
            rr = await client.get(
                result_tpl.format(query_id=qid),
                auth=auth,
                headers={"Accept": "application/json, application/xml;q=0.9, */*;q=0.8"},
                timeout=timeout,
            )
            if rr.status_code != 200:
                return [], rr.status_code, re.sub(r"<[^>]+>", " ", rr.text or "").strip()[:160]
            return self._parse_events_response(rr), 200, None

        base_endpoints: List[Tuple[str, Dict[str, Any], bool]] = [
            (f"{base_url}/phoenix/rest/pub/incident/triggeringEvents", {"incidentId": incident_id}, True),
        ]
        if time_from_ms is not None and time_to_ms is not None:
            tw_params: Dict[str, Any] = {"incidentId": incident_id, "timeFrom": time_from_ms, "timeTo": time_to_ms}
            if cust_id:
                tw_params["custId"] = cust_id
            base_endpoints.insert(0, (f"{base_url}/phoenix/rest/pub/incident/triggeringEvents", tw_params, False))
        if cust_id:
            base_endpoints.append(
                (f"{base_url}/phoenix/rest/pub/incident/triggeringEvents", {"incidentId": incident_id, "custId": cust_id}, True)
            )
        base_endpoints.extend([
            (f"{base_url}/phoenix/rest/incident/triggeringEvents", {"incidentIds": incident_id}, False),
            (f"{base_url}/phoenix/rest/incident/triggeringEvents", {"incidentId": incident_id}, False),
        ])

        eff_page = max(50, min(int(page_size), 500))
        eff_max = max(100, min(int(max_events), 5000))
        best_events: List[Dict[str, Any]] = []
        best_meta: Dict[str, Any] = {
            "endpoint_used": None,
            "pages_fetched": 0,
            "retrieved_raw_count": 0,
            "unique_event_count": 0,
            "duplicate_dropped_count": 0,
            "source_reported_total": None,
            "truncated_at_max": False,
            "http_200_count": 0,
            "http_error_statuses": [],
            "endpoint_statuses": [],
            "probe_errors": [],
        }
        http_200_count = 0
        http_error_statuses: List[int] = []
        endpoint_statuses: List[Dict[str, Any]] = []
        probe_errors: List[str] = []

        # 0. Try FortiSIEM 7.4+/7.6 async triggeringEvents/start workflow first when window is known
        async_candidates: List[Tuple[str, str, str, Dict[str, Any]]] = []
        async_params_base: Dict[str, Any] = {"incidentId": incident_id}
        if time_from_ms is not None and time_to_ms is not None:
            async_params_base["timeFrom"] = time_from_ms
            async_params_base["timeTo"] = time_to_ms
        if cust_id:
            async_params_base["custId"] = cust_id
        async_candidates.append((
            f"{base_url}/phoenix/rest/pub/incident/triggeringEvents/start",
            f"{base_url}/phoenix/rest/pub/incident/triggeringEvents/progress/{{query_id}}",
            f"{base_url}/phoenix/rest/pub/incident/triggeringEvents/result/{{query_id}}",
            dict(async_params_base),
        ))
        async_candidates.append((
            f"{base_url}/phoenix/rest/incident/triggeringEvents/start",
            f"{base_url}/phoenix/rest/incident/triggeringEvents/progress/{{query_id}}",
            f"{base_url}/phoenix/rest/incident/triggeringEvents/result/{{query_id}}",
            dict(async_params_base),
        ))
        for s_url, p_tpl, r_tpl, a_params in async_candidates:
            try:
                evts_a, st_a, msg_a = await _try_async_triggering_events(s_url, p_tpl, r_tpl, a_params)
                endpoint_statuses.append({"endpoint": s_url, "status_code": st_a, "count": len(evts_a), "note": msg_a})
                if st_a == 200:
                    http_200_count += 1
                else:
                    http_error_statuses.append(st_a)
                if evts_a:
                    deduped: List[Dict[str, Any]] = []
                    seen_a: Set[str] = set()
                    for ev in evts_a:
                        if not isinstance(ev, dict):
                            continue
                        k = _event_identity(ev)
                        if k not in seen_a:
                            seen_a.add(k)
                            deduped.append(ev)
                    best_events = deduped[:eff_max]
                    best_meta.update({
                        "endpoint_used": s_url,
                        "pages_fetched": 1,
                        "retrieved_raw_count": len(evts_a),
                        "unique_event_count": len(best_events),
                        "duplicate_dropped_count": len(evts_a) - len(deduped),
                        "truncated_at_max": len(deduped) >= eff_max,
                        "http_200_count": http_200_count,
                        "http_error_statuses": http_error_statuses,
                        "endpoint_statuses": endpoint_statuses,
                        "probe_errors": probe_errors,
                    })
                    return best_events, best_meta
            except Exception as exc:
                probe_errors.append(str(exc)[:160])
                endpoint_statuses.append({"endpoint": s_url, "status_code": None, "error": str(exc)[:160]})

        for url, base_params, supports_paging in base_endpoints:
            collected: List[Dict[str, Any]] = []
            seen_ids: Set[str] = set()
            pages = 0
            raw_total = 0
            dup_dropped = 0
            reported_total: Optional[int] = None
            start = 0

            while len(collected) < eff_max and pages < 30:
                params = dict(base_params)
                if supports_paging:
                    params["start"] = start
                    params["size"] = min(eff_page, eff_max - len(collected))
                try:
                    res = await client.get(
                        url,
                        params=params,
                        auth=auth,
                        headers={"Accept": "application/json, application/xml;q=0.9, */*;q=0.8"},
                        timeout=timeout,
                    )
                except Exception as exc:
                    probe_errors.append(str(exc)[:160])
                    endpoint_statuses.append({"endpoint": url, "status_code": None, "error": str(exc)[:160]})
                    logger.warning(f"Paginated triggeringEvents probe failed for {incident_id} on {url}: {exc}")
                    break

                if res.status_code != 200:
                    http_error_statuses.append(res.status_code)
                    endpoint_statuses.append({
                        "endpoint": url,
                        "status_code": res.status_code,
                        "body_preview": re.sub(r"<[^>]+>", " ", res.text or "").strip()[:160],
                    })
                    break

                http_200_count += 1
                endpoint_statuses.append({"endpoint": url, "status_code": 200})

                pages += 1
                try:
                    payload_json = res.json()
                    if isinstance(payload_json, dict):
                        for k in ("total", "totalCount", "count"):
                            if payload_json.get(k) is not None:
                                try:
                                    reported_total = int(payload_json[k])
                                    break
                                except Exception:
                                    pass
                except Exception:
                    pass

                page_events = self._parse_events_response(res)
                if not page_events:
                    break

                raw_total += len(page_events)
                new_in_page = 0
                for ev in page_events:
                    if not isinstance(ev, dict):
                        continue
                    key = _event_identity(ev)
                    if key in seen_ids:
                        dup_dropped += 1
                        continue
                    seen_ids.add(key)
                    collected.append(ev)
                    new_in_page += 1

                if not supports_paging or new_in_page == 0:
                    break
                if reported_total is not None and len(collected) >= reported_total:
                    break
                if len(page_events) < int(params.get("size") or eff_page):
                    break
                start += len(page_events)

            if len(collected) > len(best_events):
                best_events = collected
                best_meta = {
                    "endpoint_used": url,
                    "pages_fetched": pages,
                    "retrieved_raw_count": raw_total,
                    "unique_event_count": len(collected),
                    "duplicate_dropped_count": dup_dropped,
                    "source_reported_total": reported_total,
                    "truncated_at_max": len(collected) >= eff_max,
                    "http_200_count": http_200_count,
                    "http_error_statuses": http_error_statuses,
                    "probe_errors": probe_errors,
                }
            if best_events and (reported_total is None or len(best_events) >= reported_total):
                break

        best_meta["http_200_count"] = http_200_count
        best_meta["http_error_statuses"] = http_error_statuses
        best_meta["endpoint_statuses"] = endpoint_statuses
        best_meta["probe_errors"] = probe_errors
        return best_events, best_meta

    async def _enrich_triggering_events(
        self,
        client: httpx.AsyncClient,
        base_url: str,
        incident_id: str,
        auth: Optional[Tuple[str, str]],
        incident_data: Dict[str, Any],
        timeout: float = 10.0,
        allow_event_query_fallback: bool = False,
    ) -> None:
        """
        Fetches and populates rawEvents if the main incident object lacks triggering events.
        Continues probing fallback endpoints when an endpoint returns HTTP 200 with an empty list [].
        """
        if incident_data.get("rawEvents") and isinstance(incident_data["rawEvents"], list) and len(incident_data["rawEvents"]) > 0:
            return

        probe_urls: List[Tuple[str, Dict[str, Any]]] = [
            (f"{base_url}/phoenix/rest/pub/incident/triggeringEvents", {"incidentId": incident_id, "size": 100}),
        ]
        cust_id = str(incident_data.get("custId") or "").strip()
        if cust_id:
            probe_urls.append(
                (f"{base_url}/phoenix/rest/pub/incident/triggeringEvents", {"incidentId": incident_id, "custId": cust_id, "size": 100})
            )
        probe_urls.extend([
            (f"{base_url}/phoenix/rest/incident/triggeringEvents", {"incidentIds": incident_id}),
            (f"{base_url}/phoenix/rest/incident/triggeringEvents", {"incidentId": incident_id}),
        ])

        for url, params in probe_urls:
            try:
                res = await client.get(
                    url,
                    params=params,
                    auth=auth,
                    headers={"Accept": "application/json, application/xml;q=0.9, */*;q=0.8"},
                    timeout=timeout,
                )
                if res.status_code == 200:
                    evts = self._parse_events_response(res)
                    if evts:
                        incident_data["rawEvents"] = evts
                        return
                elif res.status_code not in (404,):
                    logger.warning(f"FortiSIEM triggeringEvents returned HTTP {res.status_code} for incident {incident_id} on {url}")
            except Exception as exc:
                logger.warning(f"FortiSIEM triggeringEvents probe failed for incident {incident_id} on {url}: {exc}")
                continue

        if allow_event_query_fallback:
            evts = await self._query_events_by_incident_window(
                client=client,
                base_url=base_url,
                auth=auth,
                incident_data=incident_data,
                limit=100,
                timeout=timeout,
            )
            if evts:
                incident_data["rawEvents"] = evts

    async def _query_live_siem_endpoints(
        self,
        client: httpx.AsyncClient,
        base_url: str,
        clean_id: str,
        auth: Optional[Tuple[str, str]],
    ) -> Optional[Dict[str, Any]]:
        """
        Queries FortiSIEM REST API endpoints in sequence to locate the target incident.
        Supports both legacy incidentDetail and modern JSON Public Incident API.
        """
        numeric_id = int(clean_id) if clean_id.isdigit() else clean_id

        # Strategy 1: /phoenix/rest/incident/incidentDetail (Standard & Mocked endpoint)
        try:
            res = await client.get(
                f"{base_url}/phoenix/rest/incident/incidentDetail",
                params={"incidentId": clean_id},
                auth=auth,
                headers={"Accept": "application/json, application/xml;q=0.9, */*;q=0.8"},
            )
            if res.status_code == 200:
                parsed = self._parse_siem_response(res, clean_id)
                if parsed:
                    await self._enrich_triggering_events(client, base_url, clean_id, auth, parsed, allow_event_query_fallback=True)
                    return parsed
            elif res.status_code in (401, 403):
                raise HTTPException(
                    status_code=502,
                    detail="FortiSIEM authentication failed. Verify FORTISIEM_USERNAME and FORTISIEM_PASSWORD."
                )
        except HTTPException:
            raise
        except Exception:
            pass

        # Strategy 2: Modern Public JSON Incident API (POST filter)
        try:
            post_payload = {
                "filters": {
                    "incidentId": [numeric_id]
                },
                "start": 0,
                "size": 10,
            }
            res = await client.post(
                f"{base_url}/phoenix/rest/pub/incident",
                json=post_payload,
                auth=auth,
                headers={"Content-Type": "application/json", "Accept": "application/json"},
            )
            if res.status_code == 200:
                parsed = self._extract_incident_from_pub_response(res.json(), clean_id)
                if parsed:
                    await self._enrich_triggering_events(client, base_url, clean_id, auth, parsed, allow_event_query_fallback=True)
                    return parsed
            elif res.status_code in (401, 403):
                raise HTTPException(
                    status_code=502,
                    detail="FortiSIEM authentication failed. Verify FORTISIEM_USERNAME and FORTISIEM_PASSWORD."
                )
        except HTTPException:
            raise
        except Exception:
            pass

        # Strategy 3: Modern Public JSON Incident API (GET filter)
        try:
            res = await client.get(
                f"{base_url}/phoenix/rest/pub/incident",
                params={"incidentId": clean_id},
                auth=auth,
                headers={"Accept": "application/json"},
            )
            if res.status_code == 200:
                parsed = self._extract_incident_from_pub_response(res.json(), clean_id)
                if parsed:
                    await self._enrich_triggering_events(client, base_url, clean_id, auth, parsed, allow_event_query_fallback=True)
                    return parsed
        except HTTPException:
            raise
        except Exception:
            pass

        # Strategy 4: Direct path /phoenix/rest/pub/incident/{id}
        try:
            res = await client.get(
                f"{base_url}/phoenix/rest/pub/incident/{clean_id}",
                auth=auth,
                headers={"Accept": "application/json"},
            )
            if res.status_code == 200:
                parsed = self._parse_siem_response(res, clean_id)
                if parsed:
                    await self._enrich_triggering_events(client, base_url, clean_id, auth, parsed, allow_event_query_fallback=True)
                    return parsed
        except HTTPException:
            raise
        except Exception:
            pass

        return None

    async def fetch_incident_from_siem(self, incident_id: str) -> Tuple[Dict[str, Any], str]:
        """
        Fetches incident JSON from FortiSIEM REST API.
        Falls back to local fixture archive if SIEM host is unconfigured or in offline fallback mode.
        """
        self.sync_runtime_settings()
        clean_id = str(incident_id).strip()
        if not clean_id:
            raise HTTPException(status_code=400, detail="Incident ID cannot be empty.")

        is_prod = getattr(settings, "APP_ENV", "development").lower() in ("production", "prod")
        allow_mock = False if is_prod else bool(settings.FORTISIEM_MOCK_FALLBACK)

        # 1. Try Live FortiSIEM REST API if host is configured
        if settings.FORTISIEM_HOST and settings.FORTISIEM_HOST.strip():
            base_url = settings.FORTISIEM_HOST.strip().rstrip("/")
            auth = None
            if settings.FORTISIEM_USERNAME and settings.FORTISIEM_PASSWORD:
                auth = (settings.FORTISIEM_USERNAME, settings.FORTISIEM_PASSWORD)

            live_data = None
            try:
                async with httpx.AsyncClient(
                    verify=settings.FORTISIEM_VERIFY_SSL,
                    timeout=settings.FORTISIEM_TIMEOUT,
                ) as client:
                    live_data = await self._query_live_siem_endpoints(client, base_url, clean_id, auth)
            except HTTPException:
                raise
            except httpx.RequestError as exc:
                if not allow_mock:
                    raise HTTPException(
                        status_code=502,
                        detail=f"Failed to connect to FortiSIEM host ({base_url}): {str(exc)}"
                    )

            if live_data:
                return live_data, "LIVE"

            # If not found on live SIEM, and mock fallback is explicitly disabled, raise 404
            if not allow_mock:
                raise HTTPException(
                    status_code=404,
                    detail=f"Incident '{clean_id}' was not found in live FortiSIEM ({base_url})."
                )

        # 2. Fixture fallback (Development, offline, demo mode, or when not found on live SIEM)
        if allow_mock and os.path.exists(self.fixtures_zip_path):
            with zipfile.ZipFile(self.fixtures_zip_path, "r") as z:
                for name in z.namelist():
                    match = re.search(r"incid\w*id_(\d+)\.json", name, re.IGNORECASE)
                    if match and match.group(1) == clean_id:
                        raw_bytes = z.read(name)
                        data = json.loads(raw_bytes.decode("utf-8"))
                        return data, "FIXTURE_FALLBACK"

        # Not found in live SIEM and not found in fixture fallback
        available = self.get_available_fixture_ids()
        fixture_hint = f" Available fixture samples: {', '.join(available[:6])}." if available else ""
        if settings.FORTISIEM_HOST and settings.FORTISIEM_HOST.strip():
            msg = (
                f"Incident '{clean_id}' was not found on FortiSIEM Supervisor ({settings.FORTISIEM_HOST}). "
                f"Please verify the ID or select one of the live active incidents displayed on the ingestion portal.{fixture_hint}"
            )
        else:
            msg = (
                f"Incident '{clean_id}' was not found in offline sample fixtures.{fixture_hint}"
            )
        raise HTTPException(status_code=404, detail=msg)

    @staticmethod
    def extract_ground_truth_data(raw_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Extracts normalized resolution, clearing info, and closure status
        from FortiSIEM incident telemetry across all API schemas.
        """
        from app.services.ingestion_service import parse_any_timestamp

        raw_res = str(
            raw_data.get("resolution") or
            raw_data.get("incidentResolution") or
            raw_data.get("incidentReso") or
            raw_data.get("incidentRes") or
            raw_data.get("Resolution") or
            ""
        ).strip()
        if raw_res.lower() in ("open", "none", "null", "unassigned", "0"):
            resolution = ""
        elif "false positive" in raw_res.lower() or raw_res.lower() == "fp":
            resolution = "False Positive"
        elif "true positive" in raw_res.lower() or raw_res.lower() == "tp":
            resolution = "True Positive"
        else:
            resolution = raw_res

        cleared_reason = str(
            raw_data.get("clearedReason") or
            raw_data.get("clearReason") or
            raw_data.get("incidentClearedReason") or
            raw_data.get("Cleared Reason") or
            ""
        ).strip()

        comments = str(
            raw_data.get("comments") or
            raw_data.get("incidentComments") or
            raw_data.get("comment") or
            raw_data.get("notes") or
            raw_data.get("Comments") or
            ""
        ).strip()

        cleared_user = str(
            raw_data.get("clearedUser") or
            raw_data.get("cmsClearUser") or
            raw_data.get("clearUser") or
            raw_data.get("caseUser") or
            raw_data.get("case_user") or
            raw_data.get("Cleared User") or
            raw_data.get("Case User") or
            ""
        ).strip()

        cleared_time = parse_any_timestamp(
            raw_data.get("clearedTime") or
            raw_data.get("incidentClearedTime") or
            raw_data.get("clearTime") or
            raw_data.get("Cleared Time")
        )
        if cleared_time == 0:
            cleared_time = None

        resolved_at = parse_any_timestamp(
            raw_data.get("resolvedAt") or
            raw_data.get("incidentResolvedTime") or
            raw_data.get("incidentResTime") or
            raw_data.get("Resolved Time")
        )
        if resolved_at == 0:
            resolved_at = None
        if resolved_at is None and cleared_time is not None:
            resolved_at = cleared_time

        raw_status = raw_data.get("incidentStatus") or raw_data.get("statusName") or raw_data.get("status") or raw_data.get("Incident Status")
        status_code = 1
        try:
            if raw_status is not None:
                status_code = int(raw_status)
        except Exception:
            status_code = 2 if str(raw_status).strip().lower() in ("closed", "manually cleared", "auto cleared", "resolved") else 1

        raw_status_str = str(raw_status or "").strip()
        if (
            status_code == 2 or
            raw_status_str.lower() in ("closed", "manually cleared", "auto cleared", "resolved") or
            cleared_reason or
            cleared_user or
            (cleared_time and cleared_time > 0) or
            resolution
        ):
            status_code = 2
            status_name = "Manually Cleared" if (cleared_user or "manually" in raw_status_str.lower()) else ("Closed" if not raw_status_str or raw_status_str == "2" else raw_status_str)
        else:
            status_code = 1
            status_name = "Open"

        from app.services.historical_ground_truth_validator import HistoricalGroundTruthValidator

        is_ml_generated = HistoricalGroundTruthValidator.detect_automated_or_ml_text(
            comments=comments,
            resolution=resolution,
            cleared_reason=cleared_reason,
            cleared_user=cleared_user,
            raw_status=raw_status_str,
        )

        return {
            "resolution": resolution,
            "cleared_reason": cleared_reason,
            "comments": comments,
            "cleared_user": cleared_user,
            "cleared_time_epoch": cleared_time,
            "resolved_at_epoch": resolved_at,
            "is_ml_generated": is_ml_generated,
            "status_code": status_code,
            "status_name": status_name,
        }

    async def sync_incident_ground_truth(self, incident: Incident, raw_data: Dict[str, Any]) -> bool:
        """
        Synchronizes historical resolution, clearing notes, and status
        from fresh raw telemetry into an existing Incident and HistoricalGroundTruth.
        Returns True if any ground truth fields were updated.
        """
        gt_data = self.extract_ground_truth_data(raw_data)
        updated = False

        # Load existing Ground Truth record
        gt_res = await self.db.execute(
            select(HistoricalGroundTruth).where(HistoricalGroundTruth.incident_id == incident.id)
        )
        gt = gt_res.scalar_one_or_none()

        if not gt:
            gt = HistoricalGroundTruth(
                incident_id=incident.id,
                resolution=gt_data["resolution"],
                cleared_reason=gt_data["cleared_reason"],
                comments=gt_data["comments"],
                cleared_user=gt_data["cleared_user"],
                cleared_time_epoch=gt_data["cleared_time_epoch"],
                resolved_at_epoch=gt_data["resolved_at_epoch"],
                is_ml_generated=gt_data["is_ml_generated"],
            )
            self.db.add(gt)
            if gt_data["resolution"] or gt_data["cleared_reason"] or gt_data["cleared_user"]:
                updated = True
        else:
            if gt_data["resolution"] and gt.resolution != gt_data["resolution"]:
                gt.resolution = gt_data["resolution"]
                updated = True
            if gt_data["cleared_reason"] and gt.cleared_reason != gt_data["cleared_reason"]:
                gt.cleared_reason = gt_data["cleared_reason"]
                updated = True
            if gt_data["comments"] and gt.comments != gt_data["comments"]:
                gt.comments = gt_data["comments"]
                updated = True
            if gt_data["cleared_user"] and gt.cleared_user != gt_data["cleared_user"]:
                gt.cleared_user = gt_data["cleared_user"]
                updated = True
            if gt_data["cleared_time_epoch"] and gt.cleared_time_epoch != gt_data["cleared_time_epoch"]:
                gt.cleared_time_epoch = gt_data["cleared_time_epoch"]
                updated = True
            if gt_data["resolved_at_epoch"] and gt.resolved_at_epoch != gt_data["resolved_at_epoch"]:
                gt.resolved_at_epoch = gt_data["resolved_at_epoch"]
                updated = True
            if gt_data["is_ml_generated"] != gt.is_ml_generated:
                gt.is_ml_generated = gt_data["is_ml_generated"]
                updated = True
            if updated:
                gt.updated_at = utc_now()

        # Update Incident status if closed/cleared
        if gt_data["status_code"] == 2 and incident.status_code != 2:
            incident.status_code = 2
            incident.status_name = gt_data["status_name"]
            updated = True
        elif gt_data["status_name"] and incident.status_name != gt_data["status_name"]:
            incident.status_name = gt_data["status_name"]
            updated = True

        # Merge raw_data into incident raw_payload
        if raw_data and isinstance(incident.raw_payload, dict):
            merged_payload = dict(incident.raw_payload)
            for k, v in raw_data.items():
                if v is not None and v != "":
                    merged_payload[k] = v
            incident.raw_payload = merged_payload

        return updated

    async def persist_events_for_incident(
        self,
        inc: Incident,
        raw_events: List[Dict[str, Any]],
        replace: bool = False,
    ) -> int:
        """Persists raw FortiSIEM event dicts into IncidentEvent rows and raw_payload['rawEvents']."""
        valid_events = [e for e in (raw_events or []) if isinstance(e, dict)]
        if not valid_events:
            return 0

        existing_events = list(inc.events or [])
        if existing_events and not replace:
            return 0

        if replace and existing_events:
            await self.db.execute(delete(IncidentEvent).where(IncidentEvent.incident_id == inc.id))

        from app.services.ingestion_service import extract_event_data

        persisted: List[IncidentEvent] = []
        for idx, revt in enumerate(valid_events):
            evt_id, evt_recv, evt_t, raw_log, attrs = extract_event_data(
                revt, inc.incident_id, idx, fallback_event_type=inc.event_type
            )
            db_evt = IncidentEvent(
                incident_id=inc.id,
                event_id=evt_id,
                event_receive_time=evt_recv or inc.first_seen_epoch,
                event_type=evt_t,
                raw_log=raw_log,
                attributes=attrs,
            )
            self.db.add(db_evt)
            persisted.append(db_evt)

        merged_payload = dict(inc.raw_payload) if isinstance(inc.raw_payload, dict) else {}
        merged_payload["rawEvents"] = valid_events
        inc.raw_payload = merged_payload
        inc.events = persisted
        self.db.add(inc)
        return len(persisted)

    async def pull_and_ingest(
        self,
        incident_id: str,
        force_refresh: bool = False,
        username: str = "system",
    ) -> Dict[str, Any]:
        """
        Pulls incident telemetry from FortiSIEM, parses rules & raw events,
        isolates ground-truth, and registers in the analyst queue.
        """
        clean_id = str(incident_id).strip()

        # Check existing record
        existing_stmt = select(Incident).where(
            Incident.incident_id == clean_id
        ).options(selectinload(Incident.events))
        existing_res = await self.db.execute(existing_stmt)
        existing_inc = existing_res.scalar_one_or_none()

        if existing_inc and not force_refresh:
            # Check if live SIEM or fresh telemetry has updated resolution / status or missing raw events
            res_updated = False
            events_backfilled = 0
            try:
                raw_data, _ = await self.fetch_incident_from_siem(clean_id)
                if raw_data:
                    res_updated = await self.sync_incident_ground_truth(existing_inc, raw_data)
                    if len(existing_inc.events or []) == 0:
                        raw_evts = raw_data.get("rawEvents") or raw_data.get("triggeringEvents") or []
                        if isinstance(raw_evts, list) and raw_evts:
                            events_backfilled = await self.persist_events_for_incident(existing_inc, raw_evts)
                    if res_updated or events_backfilled > 0:
                        await self.db.commit()
            except Exception:
                pass

            gt_res = await self.db.execute(
                select(HistoricalGroundTruth).where(HistoricalGroundTruth.incident_id == existing_inc.id)
            )
            gt = gt_res.scalar_one_or_none()

            return {
                "success": True,
                "incident_id": existing_inc.incident_id,
                "db_id": existing_inc.id,
                "title": existing_inc.title,
                "event_type": existing_inc.event_type,
                "severity": existing_inc.severity,
                "status_name": existing_inc.status_name,
                "event_count": len(existing_inc.events or []),
                "source": "DATABASE_CACHE",
                "resolution": gt.resolution if gt else "",
                "cleared_reason": gt.cleared_reason if gt else "",
                "cleared_user": gt.cleared_user if gt else "",
                "cleared_time_epoch": gt.cleared_time_epoch if gt else None,
                "resolution_updated": res_updated,
                "message": (
                    f"Incident '{clean_id}' backfilled {events_backfilled} raw events from FortiSIEM."
                    if events_backfilled > 0
                    else (
                        f"Incident '{clean_id}' resolution synchronized from FortiSIEM."
                        if res_updated
                        else f"Incident '{clean_id}' is already present in the local database."
                    )
                ),
            }

        # Fetch telemetry
        raw_data, source_type = await self.fetch_incident_from_siem(clean_id)

        # Handle force refresh deletion if present
        if existing_inc and force_refresh:
            # Delete old ground truth and investigation
            await self.db.execute(delete(HistoricalGroundTruth).where(HistoricalGroundTruth.incident_id == existing_inc.id))
            await self.db.execute(delete(Investigation).where(Investigation.incident_id == existing_inc.id))
            await self.db.execute(delete(IncidentEvent).where(IncidentEvent.incident_id == existing_inc.id))
            await self.db.execute(delete(Incident).where(Incident.id == existing_inc.id))
            await self.db.commit()

        # Ingest using IngestionService
        ingestion = IngestionService(self.db)
        job, result, msg = await ingestion.ingest_single_json(
            raw_data=raw_data,
            filename=f"fortisiem_{clean_id}.json",
            username=username,
        )

        if result == "error":
            raise HTTPException(status_code=500, detail=f"Ingestion processing error: {msg}")

        # Ensure investigation record is created for this incident
        investigation_svc = InvestigationService(self.db)
        await investigation_svc.ensure_all_incidents_have_investigations()

        # Retrieve saved incident
        res = await self.db.execute(
            select(Incident).where(Incident.incident_id == clean_id).options(selectinload(Incident.events))
        )
        saved = res.scalar_one_or_none()
        if not saved:
            raise HTTPException(status_code=500, detail="Failed to retrieve saved incident after ingestion.")

        gt_res = await self.db.execute(
            select(HistoricalGroundTruth).where(HistoricalGroundTruth.incident_id == saved.id)
        )
        saved_gt = gt_res.scalar_one_or_none()

        return {
            "success": True,
            "incident_id": saved.incident_id,
            "db_id": saved.id,
            "title": saved.title,
            "event_type": saved.event_type,
            "severity": saved.severity,
            "status_name": saved.status_name,
            "event_count": len(saved.events),
            "source": source_type,
            "resolution": saved_gt.resolution if saved_gt else "",
            "cleared_reason": saved_gt.cleared_reason if saved_gt else "",
            "cleared_user": saved_gt.cleared_user if saved_gt else "",
            "cleared_time_epoch": saved_gt.cleared_time_epoch if saved_gt else None,
            "resolution_updated": bool(saved_gt and saved_gt.resolution),
            "message": (
                f"Incident '{clean_id}' successfully pulled live from FortiSIEM Supervisor."
                if source_type == "LIVE"
                else f"Incident '{clean_id}' successfully loaded from offline fixture archive (not found on live FortiSIEM)."
            ),
        }

    async def pull_all_incidents(
        self,
        time_from: Optional[int] = None,
        time_to: Optional[int] = None,
        max_count: int = 200,
        auto_triage_llm: bool = True,
        force_refresh: bool = False,
        username: str = "system",
    ) -> Dict[str, Any]:
        """
        Discovers and pulls incidents in batch from FortiSIEM without requiring individual Incident IDs.
        Queries the live FortiSIEM REST API by time range, or falls back to offline fixture archive.
        Ingests incidents into PostgreSQL, registers investigations, tracks high-water mark,
        and optionally auto-triggers Verdictum AI evaluations via LLM.
        """
        self.sync_runtime_settings()
        discovered_incidents: List[Dict[str, Any]] = []
        source_mode = "LIVE"

        # 1. Query Live FortiSIEM if configured
        if settings.FORTISIEM_HOST and settings.FORTISIEM_HOST.strip():
            base_url = settings.FORTISIEM_HOST.strip().rstrip("/")
            auth = None
            if settings.FORTISIEM_USERNAME and settings.FORTISIEM_PASSWORD:
                auth = (settings.FORTISIEM_USERNAME, settings.FORTISIEM_PASSWORD)

            now_ms = time_to or int(time.time() * 1000)
            # Default window: past 90 days if not specified
            start_ms = time_from if time_from is not None else (now_ms - (90 * 86400 * 1000))

            try:
                async with httpx.AsyncClient(
                    verify=settings.FORTISIEM_VERIFY_SSL,
                    timeout=settings.FORTISIEM_TIMEOUT,
                ) as client:
                    # Query /phoenix/rest/pub/incident with pagination
                    page_size = min(max_count, 100)
                    start = 0
                    while len(discovered_incidents) < max_count:
                        res = await client.get(
                            f"{base_url}/phoenix/rest/pub/incident",
                            params={"timeFrom": start_ms, "timeTo": now_ms, "start": start, "size": page_size},
                            auth=auth,
                            headers={"Accept": "application/json"},
                        )
                        if res.status_code == 200:
                            data = res.json()
                            items = data.get("data", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
                            if not items:
                                break
                            for item in items:
                                if isinstance(item, dict):
                                    discovered_incidents.append(item)
                            if len(items) < page_size:
                                break
                            start += len(items)
                        else:
                            break

                    # Fallback query with epoch 0 if window returned empty and start_ms > 0
                    if not discovered_incidents and start_ms > 0:
                        res2 = await client.get(
                            f"{base_url}/phoenix/rest/pub/incident",
                            params={"timeFrom": 0, "timeTo": now_ms, "start": 0, "size": min(max_count, 100)},
                            auth=auth,
                            headers={"Accept": "application/json"},
                        )
                        if res2.status_code == 200:
                            d2 = res2.json()
                            items2 = d2.get("data", []) if isinstance(d2, dict) else (d2 if isinstance(d2, list) else [])
                            for it in items2:
                                if isinstance(it, dict):
                                    discovered_incidents.append(it)

                    # Live query complete. Triggering event enrichment is deferred
                    # specifically to newly discovered alerts below to prevent 504 timeouts.

            except Exception:
                pass

        # 2. Fixture fallback if live returned empty and mock fallback enabled
        allow_mock = (
            getattr(settings, "APP_ENV", "development").lower() not in ("production", "prod")
            and bool(settings.FORTISIEM_MOCK_FALLBACK)
        )
        if not discovered_incidents and allow_mock and os.path.exists(self.fixtures_zip_path):
            source_mode = "FIXTURE_FALLBACK"
            try:
                with zipfile.ZipFile(self.fixtures_zip_path, "r") as z:
                    for name in z.namelist():
                        if name.lower().endswith(".json"):
                            try:
                                raw_bytes = z.read(name)
                                parsed_json = json.loads(raw_bytes.decode("utf-8"))
                                if isinstance(parsed_json, dict) and ("incidentId" in parsed_json or "id" in parsed_json or "eventType" in parsed_json):
                                    discovered_incidents.append(parsed_json)
                            except Exception:
                                pass
            except Exception:
                pass

        if not discovered_incidents:
            return {
                "success": True,
                "total_discovered": 0,
                "newly_ingested": 0,
                "already_cached": 0,
                "ai_verdicts_generated": 0,
                "checkpoint_epoch": int(time.time() * 1000),
                "source": source_mode,
                "sample_incidents": [],
                "message": "No incidents found in the specified window.",
            }

        # 3. High-Performance Deduplication and Ingestion loop
        ingestion = IngestionService(self.db)
        investigation_svc = InvestigationService(self.db)

        newly_ingested = 0
        already_cached = 0
        resolutions_synced = 0
        highest_timestamp = 0
        incidents_to_evaluate: List[str] = []
        sample_results: List[Dict[str, Any]] = []

        candidate_incidents = discovered_incidents[:max_count]
        candidate_ids = [str(x.get("incidentId") or x.get("id") or "").strip() for x in candidate_incidents]
        candidate_ids = [cid for cid in candidate_ids if cid]

        # Instant DB existence lookup in a single query
        existing_map: Dict[str, Incident] = {}
        if candidate_ids:
            existing_stmt = select(Incident).where(Incident.incident_id.in_(candidate_ids)).options(selectinload(Incident.events))
            existing_res = await self.db.execute(existing_stmt)
            for ex in existing_res.scalars().all():
                existing_map[ex.incident_id] = ex

        # Filter candidate incidents that actually require ingestion or 0-event backfill
        needs_ingestion = [
            inc for inc in candidate_incidents
            if str(inc.get("incidentId") or inc.get("id") or "").strip() not in existing_map or force_refresh
        ]
        needs_event_backfill = [
            inc for inc in candidate_incidents
            if (
                str(inc.get("incidentId") or inc.get("id") or "").strip() in existing_map
                and not force_refresh
                and len(existing_map[str(inc.get("incidentId") or inc.get("id") or "").strip()].events or []) == 0
            )
        ][:25]
        enrichment_targets = needs_ingestion + needs_event_backfill

        # Concurrently enrich triggering events for new incidents and 0-event cached incidents
        if enrichment_targets and settings.FORTISIEM_HOST and settings.FORTISIEM_HOST.strip():
            sem = asyncio.Semaphore(5)
            base_url = settings.FORTISIEM_HOST.strip().rstrip("/")
            auth = None
            if settings.FORTISIEM_USERNAME and settings.FORTISIEM_PASSWORD:
                auth = (settings.FORTISIEM_USERNAME, settings.FORTISIEM_PASSWORD)

            try:
                async with httpx.AsyncClient(
                    verify=settings.FORTISIEM_VERIFY_SSL,
                    timeout=settings.FORTISIEM_TIMEOUT,
                ) as enrich_client:
                    async def _safe_enrich(inc_item: Dict[str, Any]):
                        iid = str(inc_item.get("incidentId") or inc_item.get("id") or "").strip()
                        if iid and not (inc_item.get("rawEvents") and isinstance(inc_item["rawEvents"], list) and len(inc_item["rawEvents"]) > 0):
                            async with sem:
                                try:
                                    await self._enrich_triggering_events(
                                        enrich_client, base_url, iid, auth, inc_item,
                                        timeout=10.0, allow_event_query_fallback=False,
                                    )
                                except Exception:
                                    pass
                    await asyncio.gather(*[_safe_enrich(inc_item) for inc_item in enrichment_targets], return_exceptions=True)
            except Exception:
                pass

        for raw_inc in candidate_incidents:
            clean_id = str(raw_inc.get("incidentId") or raw_inc.get("id") or "").strip()
            if not clean_id:
                continue

            existing_inc = existing_map.get(clean_id)

            if existing_inc and not force_refresh:
                already_cached += 1
                ts = existing_inc.last_seen_epoch or existing_inc.created_at_epoch or 0
                highest_timestamp = max(highest_timestamp, ts)
                # Check and sync latest resolution / status and backfill missing raw events
                try:
                    res_changed = await self.sync_incident_ground_truth(existing_inc, raw_inc)
                    if res_changed:
                        resolutions_synced += 1
                    if len(existing_inc.events or []) == 0:
                        raw_evts = raw_inc.get("rawEvents") or raw_inc.get("triggeringEvents") or []
                        if isinstance(raw_evts, list) and raw_evts:
                            persisted_cnt = await self.persist_events_for_incident(existing_inc, raw_evts)
                            if persisted_cnt > 0:
                                resolutions_synced += 1
                except Exception:
                    pass
                if existing_inc.ai_verdict is None and auto_triage_llm:
                    incidents_to_evaluate.append(clean_id)
                if len(sample_results) < 10:
                    sample_results.append({
                        "incident_id": existing_inc.incident_id,
                        "title": existing_inc.title,
                        "severity": existing_inc.severity,
                        "event_type": existing_inc.event_type,
                        "status": "CACHED",
                        "has_ai_verdict": existing_inc.ai_verdict is not None,
                    })
                continue

            # If force_refresh and existing, remove old records
            if existing_inc and force_refresh:
                await self.db.execute(delete(HistoricalGroundTruth).where(HistoricalGroundTruth.incident_id == existing_inc.id))
                await self.db.execute(delete(Investigation).where(Investigation.incident_id == existing_inc.id))
                await self.db.execute(delete(IncidentEvent).where(IncidentEvent.incident_id == existing_inc.id))
                await self.db.execute(delete(Incident).where(Incident.id == existing_inc.id))
                await self.db.commit()

            # Ingest single JSON
            job, result, msg = await ingestion.ingest_single_json(
                raw_data=raw_inc,
                filename=f"fortisiem_{clean_id}.json",
                username=username,
            )

            if result != "error":
                new_q = await self.db.execute(
                    select(Incident).where(Incident.incident_id == clean_id).options(selectinload(Incident.events))
                )
                saved = new_q.scalar_one_or_none()
                if saved:
                    newly_ingested += 1
                    ts = saved.last_seen_epoch or saved.created_at_epoch or 0
                    highest_timestamp = max(highest_timestamp, ts)
                    if auto_triage_llm:
                        incidents_to_evaluate.append(clean_id)
                    if len(sample_results) < 10:
                        sample_results.append({
                            "incident_id": saved.incident_id,
                            "title": saved.title,
                            "severity": saved.severity,
                            "event_type": saved.event_type,
                            "status": "INGESTED",
                            "has_ai_verdict": False,
                        })

        # Ensure all incidents have an investigation row
        await investigation_svc.ensure_all_incidents_have_investigations()

        # 4. Auto-Triage via LLM Verdict Engine (or Controlled SOC Pilot if active)
        ai_verdicts_generated = 0
        if auto_triage_llm and incidents_to_evaluate:
            from app.services.pilot_service import PilotService
            pilot_svc = PilotService(self.db)
            pilot_cfg = await pilot_svc.get_or_create_config()
            if pilot_cfg.mode != "DISABLED":
                if not pilot_cfg.is_paused:
                    for iid in incidents_to_evaluate[:5]:
                        p_res = await pilot_svc.evaluate_incident_for_pilot(
                            incident_id=iid,
                            source_type="LIVE",
                            actor=username,
                            allow_simulated=False,
                        )
                        if p_res.get("status") in ("EVALUATED", "ABSTAINED"):
                            ai_verdicts_generated += 1
            else:
                ai_service = AIVerdictService(self.db)
                is_llm_online = await ai_service.is_local_llm_available()
                is_prod = getattr(settings, "APP_ENV", "development").lower() in ("production", "prod")
                allow_mock = False if is_prod else getattr(settings, "LOCAL_LLM_ALLOW_MOCK_FALLBACK", False)

                if is_llm_online or allow_mock:
                    # Evaluate up to 2 synchronously to provide immediate verified verdict in response
                    sync_batch = incidents_to_evaluate[:2]
                    for iid in sync_batch:
                        try:
                            await ai_service.evaluate_incident(
                                iid,
                                username=username,
                                allow_simulated_fallback=allow_mock,
                                only_if_pending=True,
                            )
                            ai_verdicts_generated += 1
                        except Exception as eval_exc:
                            print(f"[FortiSIEM Auto-Triage Error] Failed evaluating incident {iid}: {eval_exc}")

                    # Dispatch remaining to background worker so HTTP response returns immediately without 504 timeout
                    remaining = incidents_to_evaluate[2:]
                    if remaining:
                        asyncio.create_task(self._evaluate_incidents_background(remaining, username))
                else:
                    print(
                        f"[FortiSIEM Ingestion] Local LLM (Server 2) is offline. "
                        f"{len(incidents_to_evaluate)} newly ingested incidents saved and queued for evaluation once Local LLM is online."
                    )

        checkpoint = highest_timestamp if highest_timestamp > 0 else int(time.time() * 1000)

        bg_queued_count = max(0, len(incidents_to_evaluate) - ai_verdicts_generated)
        bg_msg = f" (+{bg_queued_count} queued for Local LLM)" if bg_queued_count > 0 else ""

        # Commit any cached incident resolution updates
        if resolutions_synced > 0:
            await self.db.commit()

        return {
            "success": True,
            "total_discovered": len(discovered_incidents[:max_count]),
            "newly_ingested": newly_ingested,
            "already_cached": already_cached,
            "resolutions_updated": resolutions_synced,
            "ai_verdicts_generated": ai_verdicts_generated,
            "checkpoint_epoch": checkpoint,
            "source": source_mode,
            "sample_incidents": sample_results,
            "message": (
                f"Batch pull completed: {newly_ingested} newly ingested, {already_cached} cached "
                f"({resolutions_synced} resolutions updated). "
                f"{ai_verdicts_generated} AI verdicts generated{bg_msg} via LLM ({source_mode})."
            ),
        }

    @classmethod
    async def _evaluate_incidents_background(cls, incident_ids: List[str], username: str) -> None:
        """Evaluates pending incidents asynchronously in the background one by one once Local LLM is online."""
        if not incident_ids:
            return
        try:
            from app.database import AsyncSessionLocal
            async with AsyncSessionLocal() as session:
                ai_service = AIVerdictService(session)
                is_prod = getattr(settings, "APP_ENV", "development").lower() in ("production", "prod")
                allow_mock = False if is_prod else getattr(settings, "LOCAL_LLM_ALLOW_MOCK_FALLBACK", False)
                for iid in incident_ids:
                    # Halt immediately if Local LLM goes offline mid-batch
                    if not await ai_service.is_local_llm_available() and not allow_mock:
                        print(f"[Background AI Worker] Local LLM went offline. Halting remaining {len(incident_ids)} incidents until online.")
                        break
                    try:
                        await ai_service.evaluate_incident(
                            iid,
                            username=username,
                            allow_simulated_fallback=allow_mock,
                            only_if_pending=True,
                        )
                        await session.commit()
                        await asyncio.sleep(0.15)
                    except Exception as exc:
                        print(f"[Background AI Evaluation] Incident {iid}: {exc}")
        except Exception as bg_exc:
            print(f"[Background AI Worker Error]: {bg_exc}")

    async def reconcile_pending_triage(
        self,
        max_count: int = 100,
        username: str = "scheduler",
    ) -> Dict[str, Any]:
        """
        Reconciles pending triage for all incidents in the database without an AI verdict,
        evaluating them sequentially one by one with the Verdict Triage Agent.
        """
        ai_service = AIVerdictService(self.db)
        return await ai_service.reconcile_pending_triage(
            max_batch=max_count,
            username=username,
            pause_between_s=0.15,
        )

    # Backward compatibility alias
    process_pending_incidents = reconcile_pending_triage

    async def pull_incremental_incidents(
        self,
        since_epoch: Optional[int] = None,
        lookback_minutes: int = 5,
        auto_triage_llm: bool = True,
        username: str = "scheduler",
    ) -> Dict[str, Any]:
        """
        Polls for newly generated or updated FortiSIEM incidents since the last watermark timestamp.
        Includes a 2-minute safety overlap buffer to prevent dropped alerts during ingestion lag.
        """
        now_ms = int(time.time() * 1000)
        buffer_ms = 2 * 60 * 1000  # 2 minutes safety buffer
        if since_epoch and since_epoch > 0:
            start_ms = max(0, since_epoch - buffer_ms)
        else:
            start_ms = max(0, now_ms - (lookback_minutes * 60 * 1000))

        return await self.pull_all_incidents(
            time_from=start_ms,
            time_to=now_ms,
            max_count=200,
            auto_triage_llm=auto_triage_llm,
            force_refresh=False,
            username=username,
        )

    @classmethod
    def _state_file_path(cls) -> str:
        override = os.environ.get("FORTISIEM_CONFIG_STATE_FILE")
        if override:
            return override
        is_pytest = "pytest" in sys.modules or "PYTEST_CURRENT_TEST" in os.environ
        if is_pytest:
            import tempfile
            return os.path.join(tempfile.gettempdir(), f"verdictum_test_fortisiem_config_state_{os.getpid()}.json")
        return os.path.join(BASE_DIR, "fortisiem_config_state.json")

    @classmethod
    def _persist_runtime_state(cls) -> None:
        """
        Atomically writes active FortiSIEM configuration to a shared runtime state file
        so all Uvicorn API workers and background pollers stay synchronized across processes.
        Excludes plaintext passwords.
        """
        state_file = cls._state_file_path()
        payload = {
            "host": settings.FORTISIEM_HOST,
            "username": settings.FORTISIEM_USERNAME,
            "verify_ssl": bool(settings.FORTISIEM_VERIFY_SSL),
            "timeout": float(settings.FORTISIEM_TIMEOUT),
            "mock_fallback": bool(settings.FORTISIEM_MOCK_FALLBACK),
            "auto_poll_enabled": bool(getattr(settings, "FORTISIEM_AUTO_POLL_ENABLED", False)),
            "poll_interval_seconds": int(getattr(settings, "FORTISIEM_POLL_INTERVAL_SECONDS", 180)),
            "auto_ai_verdict": bool(getattr(settings, "FORTISIEM_AUTO_AI_VERDICT", True)),
            "updated_at": time.time(),
        }
        tmp_path: Optional[str] = None
        try:
            parent_dir = os.path.dirname(os.path.abspath(state_file))
            os.makedirs(parent_dir, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(prefix=".fsiem_cfg_", suffix=".tmp", dir=parent_dir)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, state_file)
            cls._last_synced_state_mtime_ns = os.stat(state_file).st_mtime_ns
        except Exception as exc:
            logger.warning(f"Failed to persist shared FortiSIEM runtime state: {exc}")

    @classmethod
    def sync_runtime_settings(cls) -> bool:
        """
        Synchronizes in-memory FORTISIEM_* settings from the shared runtime state file
        when another worker process updates FortiSIEM config.
        Returns True if settings changed in the current worker process.
        """
        state_file = cls._state_file_path()
        if not os.path.exists(state_file):
            return False

        is_pytest = "pytest" in sys.modules or "PYTEST_CURRENT_TEST" in os.environ
        try:
            st = os.stat(state_file)
            if is_pytest and (st.st_mtime_ns / 1e9) < cls._process_start_time:
                return False
            if st.st_mtime_ns <= cls._last_synced_state_mtime_ns:
                return False

            with open(state_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return False

            changed = False
            new_host = str(data.get("host") or "").strip()
            if new_host and new_host != settings.FORTISIEM_HOST:
                settings.FORTISIEM_HOST = new_host
                changed = True

            new_user = str(data.get("username") or "").strip()
            if new_user and new_user != settings.FORTISIEM_USERNAME:
                settings.FORTISIEM_USERNAME = new_user
                changed = True

            if data.get("verify_ssl") is not None:
                new_verify = bool(data["verify_ssl"])
                if new_verify != bool(settings.FORTISIEM_VERIFY_SSL):
                    settings.FORTISIEM_VERIFY_SSL = new_verify
                    changed = True

            if data.get("timeout") is not None:
                new_timeout = float(data["timeout"])
                if new_timeout != float(settings.FORTISIEM_TIMEOUT):
                    settings.FORTISIEM_TIMEOUT = new_timeout
                    changed = True

            if data.get("mock_fallback") is not None:
                is_prod = getattr(settings, "APP_ENV", "development").lower() in ("production", "prod")
                new_mock = False if is_prod else bool(data["mock_fallback"])
                if new_mock != bool(settings.FORTISIEM_MOCK_FALLBACK):
                    settings.FORTISIEM_MOCK_FALLBACK = new_mock
                    changed = True

            if data.get("auto_poll_enabled") is not None:
                new_poll = bool(data["auto_poll_enabled"])
                if new_poll != bool(getattr(settings, "FORTISIEM_AUTO_POLL_ENABLED", False)):
                    settings.FORTISIEM_AUTO_POLL_ENABLED = new_poll
                    changed = True

            if data.get("poll_interval_seconds") is not None:
                new_interval = int(data["poll_interval_seconds"])
                if new_interval != int(getattr(settings, "FORTISIEM_POLL_INTERVAL_SECONDS", 180)):
                    settings.FORTISIEM_POLL_INTERVAL_SECONDS = new_interval
                    changed = True

            if data.get("auto_ai_verdict") is not None:
                new_auto_ai = bool(data["auto_ai_verdict"])
                if new_auto_ai != bool(getattr(settings, "FORTISIEM_AUTO_AI_VERDICT", True)):
                    settings.FORTISIEM_AUTO_AI_VERDICT = new_auto_ai
                    changed = True

            cls._last_synced_state_mtime_ns = st.st_mtime_ns
            return changed
        except Exception as exc:
            logger.debug(f"Could not sync shared FortiSIEM runtime state: {exc}")
            return False

    @classmethod
    def get_config(cls) -> Dict[str, Any]:
        """Returns the current FortiSIEM connector configuration (password masked)."""
        cls.sync_runtime_settings()
        is_configured = bool(settings.FORTISIEM_HOST and settings.FORTISIEM_HOST.strip())
        return ConfigDict({
            "is_configured": is_configured,
            "host": settings.FORTISIEM_HOST,
            "username": settings.FORTISIEM_USERNAME,
            "is_password_set": bool(settings.FORTISIEM_PASSWORD and settings.FORTISIEM_PASSWORD.strip()),
            "verify_ssl": settings.FORTISIEM_VERIFY_SSL,
            "timeout": settings.FORTISIEM_TIMEOUT,
            "mock_fallback": settings.FORTISIEM_MOCK_FALLBACK,
            "auto_poll_enabled": getattr(settings, "FORTISIEM_AUTO_POLL_ENABLED", False),
            "poll_interval_seconds": getattr(settings, "FORTISIEM_POLL_INTERVAL_SECONDS", 180),
            "auto_ai_verdict": getattr(settings, "FORTISIEM_AUTO_AI_VERDICT", True),
        })

    @classmethod
    def update_config(
        cls,
        host: Any = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        verify_ssl: bool = False,
        timeout: float = 25.0,
        mock_fallback: bool = True,
        auto_poll_enabled: Optional[bool] = None,
        poll_interval_seconds: Optional[int] = None,
        auto_ai_verdict: Optional[bool] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        """
        Updates FortiSIEM settings dynamically in memory and persists to .env file.
        Supports both Pydantic schema objects or keyword arguments.
        """
        if hasattr(host, "host"):
            data = host
            raw_host = getattr(data, "host", "") or ""
            raw_user = getattr(data, "username", "") or ""
            password = getattr(data, "password", None) if getattr(data, "password", None) is not None else password
            verify_ssl = getattr(data, "verify_ssl", verify_ssl)
            timeout = getattr(data, "timeout", timeout)
            mock_fallback = getattr(data, "mock_fallback", mock_fallback)
            auto_poll_enabled = getattr(data, "auto_poll_enabled", auto_poll_enabled)
            poll_interval_seconds = getattr(data, "poll_interval_seconds", poll_interval_seconds)
            auto_ai_verdict = getattr(data, "auto_ai_verdict", auto_ai_verdict)
        else:
            raw_host = str(host or "")
            raw_user = str(username or "")

        clean_host = raw_host.strip().rstrip("/")
        if clean_host and not (clean_host.startswith("http://") or clean_host.startswith("https://")):
            clean_host = f"https://{clean_host}"

        clean_user = raw_user.strip()

        # 1. Update in-memory settings
        is_prod = getattr(settings, "APP_ENV", "development").lower() in ("production", "prod")
        settings.FORTISIEM_HOST = clean_host
        settings.FORTISIEM_USERNAME = clean_user
        if password is not None and password.strip():
            settings.FORTISIEM_PASSWORD = password.strip()
        settings.FORTISIEM_VERIFY_SSL = verify_ssl
        settings.FORTISIEM_TIMEOUT = float(timeout)
        settings.FORTISIEM_MOCK_FALLBACK = False if is_prod else bool(mock_fallback)
        if auto_poll_enabled is not None:
            settings.FORTISIEM_AUTO_POLL_ENABLED = bool(auto_poll_enabled)
        if poll_interval_seconds is not None:
            settings.FORTISIEM_POLL_INTERVAL_SECONDS = int(poll_interval_seconds)
        if auto_ai_verdict is not None:
            settings.FORTISIEM_AUTO_AI_VERDICT = bool(auto_ai_verdict)

        # 2. Persist shared runtime state so other workers sync immediately
        cls._persist_runtime_state()

        # 3. Persist non-secret FortiSIEM settings to .env so they survive service restarts across all environments
        env_path = os.path.join(BASE_DIR, ".env")
        env_updates = {
            "FORTISIEM_HOST": f'"{settings.FORTISIEM_HOST}"',
            "FORTISIEM_USERNAME": f'"{settings.FORTISIEM_USERNAME}"',
            "FORTISIEM_VERIFY_SSL": "true" if settings.FORTISIEM_VERIFY_SSL else "false",
            "FORTISIEM_TIMEOUT": str(settings.FORTISIEM_TIMEOUT),
            "FORTISIEM_MOCK_FALLBACK": "true" if settings.FORTISIEM_MOCK_FALLBACK else "false",
        }
        # Note: In compliance with REQ-01 / AV-014, FORTISIEM_PASSWORD is never written to .env on disk.
        try:
            cls._upsert_env_vars(env_path, env_updates)
            logger.info(f"Persisted FortiSIEM configuration to {env_path}")
        except Exception as e:
            logger.warning(f"Could not persist FortiSIEM settings to {env_path}: {e}")

        return cls.get_config()

    @classmethod
    def _upsert_env_vars(cls, env_path: str, updates: Dict[str, str]) -> None:
        """
        Idempotently updates or inserts managed FortiSIEM keys in `.env` in-place.
        """
        existing_lines: List[str] = []
        if os.path.exists(env_path):
            with open(env_path, "r", encoding="utf-8") as f:
                existing_lines = f.readlines()

        new_lines: List[str] = []
        seen_keys: set = set()

        for line in existing_lines:
            match = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
            if match:
                key = match.group(1)
                if key in updates:
                    if key not in seen_keys:
                        seen_keys.add(key)
                        new_lines.append(f"{key}={updates[key]}\n")
                    continue
            new_lines.append(line)

        missing_keys = [k for k in updates if k not in seen_keys]
        if missing_keys:
            if new_lines and new_lines[-1].strip():
                new_lines.append("\n")
            for k in missing_keys:
                new_lines.append(f"{k}={updates[k]}\n")

        with open(env_path, "w", encoding="utf-8") as f:
            f.writelines(new_lines)
        if hasattr(os, "chmod"):
            try:
                os.chmod(env_path, 0o600)
            except Exception:
                pass

    @classmethod
    async def test_siem_connection(
        cls,
        host: str,
        username: str,
        password: Optional[str] = None,
        verify_ssl: bool = False,
        timeout: float = 10.0,
    ) -> Dict[str, Any]:
        """
        Tests connection and authentication against the specified FortiSIEM Supervisor.
        """
        import time
        cls.sync_runtime_settings()
        clean_host = host.strip().rstrip("/")
        if not clean_host:
            raise HTTPException(status_code=400, detail="FortiSIEM Host URL/IP is required.")

        if not (clean_host.startswith("http://") or clean_host.startswith("https://")):
            clean_host = f"https://{clean_host}"

        clean_user = username.strip()
        auth_pass = password.strip() if (password is not None and password.strip()) else settings.FORTISIEM_PASSWORD

        if not clean_user:
            raise HTTPException(status_code=400, detail="FortiSIEM Username is required.")

        start_t = time.time()
        auth = (clean_user, auth_pass) if auth_pass else None
        endpoint = f"{clean_host}/phoenix/rest/incident/incidentDetail"

        try:
            async with httpx.AsyncClient(verify=verify_ssl, timeout=timeout) as client:
                res = await client.get(endpoint, params={"incidentId": "0"}, auth=auth, headers={"Accept": "application/json"})
                latency = int((time.time() - start_t) * 1000)

                # Status 200 or 404 indicates server reached and auth passed
                if res.status_code in (200, 404):
                    return {
                        "success": True,
                        "status_code": res.status_code,
                        "latency_ms": latency,
                        "message": f"Successfully connected to FortiSIEM Supervisor at {clean_host} (Latency: {latency}ms).",
                        "details": {"endpoint": endpoint, "status_code": res.status_code},
                    }
                elif res.status_code in (401, 403):
                    return {
                        "success": False,
                        "status_code": res.status_code,
                        "latency_ms": latency,
                        "message": "Authentication failed: FortiSIEM rejected the provided username or password.",
                        "details": {"status_code": res.status_code},
                    }
                else:
                    return {
                        "success": False,
                        "status_code": res.status_code,
                        "latency_ms": latency,
                        "message": f"Supervisor returned HTTP {res.status_code}: {res.text[:150]}",
                        "details": {"status_code": res.status_code},
                    }
        except httpx.ConnectTimeout:
            return {
                "success": False,
                "status_code": None,
                "latency_ms": int((time.time() - start_t) * 1000),
                "message": f"Connection timed out after {timeout} seconds connecting to {clean_host}.",
                "details": {"error": "Timeout"},
            }
        except httpx.ConnectError as ce:
            return {
                "success": False,
                "status_code": None,
                "latency_ms": int((time.time() - start_t) * 1000),
                "message": f"Could not establish network connection to {clean_host}. Verify IP, port 443, and firewall rules.",
                "details": {"error": str(ce)},
            }
        except Exception as exc:
            return {
                "success": False,
                "status_code": None,
                "latency_ms": int((time.time() - start_t) * 1000),
                "message": f"Connection error: {str(exc)}",
                "details": {"error": str(exc)},
            }

    async def sync_all_resolutions(self) -> Dict[str, Any]:
        """
        Synchronizes FortiSIEM resolution, cleared reasons, cleared users, and statuses:
        1. Evaluates all local incidents whose raw_payload contains resolution / clearing details.
        2. Queries live FortiSIEM REST API to pull the latest incident statuses & resolutions.
        """
        # 1. Local raw_payload sync across all incidents in the database
        inc_res = await self.db.execute(
            select(Incident).options(selectinload(Incident.ground_truth))
        )
        incidents = inc_res.scalars().all()
        total_checked = len(incidents)
        updated_count = 0
        inc_map = {inc.incident_id: inc for inc in incidents}

        for inc in incidents:
            if inc.raw_payload:
                changed = await self.sync_incident_ground_truth(inc, inc.raw_payload)
                if changed:
                    updated_count += 1

        # 2. Live FortiSIEM query if host is configured
        if settings.FORTISIEM_HOST and settings.FORTISIEM_HOST.strip():
            base_url = settings.FORTISIEM_HOST.strip().rstrip("/")
            auth = None
            if settings.FORTISIEM_USERNAME and settings.FORTISIEM_PASSWORD:
                auth = (settings.FORTISIEM_USERNAME, settings.FORTISIEM_PASSWORD)

            now_ms = int(time.time() * 1000)
            start_ms = now_ms - (90 * 86400 * 1000)
            try:
                async with httpx.AsyncClient(
                    verify=settings.FORTISIEM_VERIFY_SSL,
                    timeout=settings.FORTISIEM_TIMEOUT,
                ) as client:
                    for s_time in (start_ms, 0):
                        res = await client.get(
                            f"{base_url}/phoenix/rest/pub/incident",
                            params={"timeFrom": s_time, "timeTo": now_ms, "start": 0, "size": 100},
                            auth=auth,
                            headers={"Accept": "application/json"},
                        )
                        if res.status_code == 200:
                            data = res.json()
                            items = data.get("data", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
                            for it in items:
                                if isinstance(it, dict):
                                    iid = str(it.get("incidentId") or it.get("id") or "").strip()
                                    if iid in inc_map:
                                        chg = await self.sync_incident_ground_truth(inc_map[iid], it)
                                        if chg:
                                            updated_count += 1
                            if items:
                                break
            except Exception as e:
                logger.warning(f"Error querying live FortiSIEM for resolutions: {e}")

        await self.db.commit()

        # Count total non-empty resolutions now in DB
        gt_count_res = await self.db.execute(
            select(HistoricalGroundTruth).where(HistoricalGroundTruth.resolution != "")
        )
        active_gt = len(gt_count_res.scalars().all())

        return {
            "success": True,
            "total_incidents_checked": total_checked,
            "resolutions_updated": updated_count,
            "total_with_resolution": active_gt,
            "message": f"Successfully synchronized resolutions: {updated_count} incidents updated. {active_gt} total resolved incidents in database.",
        }

    async def sync_single_incident_resolution(self, incident_id: str) -> Dict[str, Any]:
        """
        Pulls latest resolution from live FortiSIEM for a specific incident and persists to DB.
        """
        clean_id = str(incident_id).strip()
        q = await self.db.execute(
            select(Incident).where(
                or_(Incident.incident_id == clean_id, Incident.id == clean_id)
            ).options(selectinload(Incident.ground_truth))
        )
        inc = q.scalar_one_or_none()
        if not inc:
            raise HTTPException(status_code=404, detail=f"Incident '{clean_id}' not found in database.")

        raw_data, source_type = await self.fetch_incident_from_siem(inc.incident_id)
        updated = await self.sync_incident_ground_truth(inc, raw_data)
        await self.db.commit()

        # Fetch refreshed ground truth
        gt_res = await self.db.execute(
            select(HistoricalGroundTruth).where(HistoricalGroundTruth.incident_id == inc.id)
        )
        gt = gt_res.scalar_one_or_none()

        return {
            "success": True,
            "incident_id": inc.incident_id,
            "db_id": inc.id,
            "status_name": inc.status_name,
            "status_code": inc.status_code,
            "resolution": gt.resolution if gt else "",
            "cleared_reason": gt.cleared_reason if gt else "",
            "cleared_user": gt.cleared_user if gt else "",
            "cleared_time_epoch": gt.cleared_time_epoch if gt else None,
            "comments": gt.comments if gt else "",
            "is_ml_generated": gt.is_ml_generated if gt else False,
            "updated": updated,
            "source": source_type,
            "message": f"Resolution successfully synchronized for incident '{inc.incident_id}'.",
        }

    async def fetch_incident_events(
        self,
        incident_id: str,
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        """
        On-demand fetch and persistence of raw security events for an existing incident.
        Probes FortiSIEM triggeringEvents (JSON/XML) and falls back to bounded eventQuery
        over the incident window when triggeringEvents returns empty.
        """
        clean_id = str(incident_id).strip()
        q = await self.db.execute(
            select(Incident).where(
                or_(Incident.incident_id == clean_id, Incident.id == clean_id)
            ).options(selectinload(Incident.events))
        )
        inc = q.scalar_one_or_none()
        if not inc:
            raise HTTPException(status_code=404, detail=f"Incident '{clean_id}' not found in database.")

        existing_cnt = len(inc.events or [])
        if existing_cnt > 0 and not force_refresh:
            return {
                "success": True,
                "incident_id": inc.incident_id,
                "db_id": inc.id,
                "event_count": existing_cnt,
                "newly_persisted": 0,
                "source": "DATABASE_CACHE",
                "message": f"{existing_cnt} raw event(s) already recorded for incident '{inc.incident_id}'.",
            }

        FortiSIEMService.sync_runtime_settings()
        if not (settings.FORTISIEM_HOST and settings.FORTISIEM_HOST.strip()):
            raise HTTPException(
                status_code=400,
                detail="FortiSIEM Supervisor host is not configured. Configure it under Agent Configuration first.",
            )

        base_url = settings.FORTISIEM_HOST.strip().rstrip("/")
        auth = (
            (settings.FORTISIEM_USERNAME, settings.FORTISIEM_PASSWORD)
            if (settings.FORTISIEM_USERNAME and settings.FORTISIEM_PASSWORD)
            else None
        )

        probe_payload: Dict[str, Any] = dict(inc.raw_payload) if isinstance(inc.raw_payload, dict) else {}
        if force_refresh:
            probe_payload.pop("rawEvents", None)
            probe_payload.pop("triggeringEvents", None)
        probe_payload.setdefault("incidentId", inc.incident_id)
        if inc.first_seen_epoch:
            probe_payload.setdefault("incidentFirstSeen", inc.first_seen_epoch)
        if inc.last_seen_epoch:
            probe_payload.setdefault("incidentLastSeen", inc.last_seen_epoch)
        if inc.reporting_ip:
            probe_payload.setdefault("incidentRptIp", inc.reporting_ip)
        if inc.source_ip:
            probe_payload.setdefault("sourceIp", inc.source_ip)

        async with httpx.AsyncClient(
            verify=settings.FORTISIEM_VERIFY_SSL,
            timeout=settings.FORTISIEM_TIMEOUT,
        ) as client:
            await self._enrich_triggering_events(
                client=client,
                base_url=base_url,
                incident_id=inc.incident_id,
                auth=auth,
                incident_data=probe_payload,
                timeout=max(10.0, float(settings.FORTISIEM_TIMEOUT or 10.0)),
                allow_event_query_fallback=True,
            )

        raw_evts = probe_payload.get("rawEvents") or probe_payload.get("triggeringEvents") or []
        if not isinstance(raw_evts, list) or len(raw_evts) == 0:
            return {
                "success": True,
                "incident_id": inc.incident_id,
                "db_id": inc.id,
                "event_count": existing_cnt,
                "newly_persisted": 0,
                "source": "LIVE",
                "message": (
                    f"FortiSIEM returned 0 triggering or matching window events for incident '{inc.incident_id}'. "
                    "Statistical anomaly alerts or purged retention windows may not retain individual raw logs on Supervisor."
                ),
            }

        persisted_cnt = await self.persist_events_for_incident(inc, raw_evts, replace=force_refresh)
        await self.db.commit()

        return {
            "success": True,
            "incident_id": inc.incident_id,
            "db_id": inc.id,
            "event_count": len(inc.events or []),
            "newly_persisted": persisted_cnt,
            "source": "LIVE",
            "message": f"Fetched and saved {persisted_cnt} raw event(s) from FortiSIEM for incident '{inc.incident_id}'.",
        }

    async def get_live_incident_state(self, incident_id: str) -> Dict[str, Any]:
        """
        Queries FortiSIEM for the target incident's current status prior to automated closure.
        Fails safely when FortiSIEM host is unconfigured or unreachable.
        """
        clean_id = str(incident_id).strip()
        if not (settings.FORTISIEM_HOST and settings.FORTISIEM_HOST.strip()):
            return {
                "reachable": False,
                "incident_id": clean_id,
                "status_code": None,
                "state": "SIEM_UNCONFIGURED",
                "already_closed": False,
                "error": "FORTISIEM_HOST is not configured.",
            }

        base_url = settings.FORTISIEM_HOST.strip().rstrip("/")
        auth = (settings.FORTISIEM_USERNAME, settings.FORTISIEM_PASSWORD) if (settings.FORTISIEM_USERNAME and settings.FORTISIEM_PASSWORD) else None
        try:
            async with httpx.AsyncClient(verify=settings.FORTISIEM_VERIFY_SSL, timeout=settings.FORTISIEM_TIMEOUT) as client:
                res = await client.get(
                    f"{base_url}/phoenix/rest/incident/incidentDetail",
                    params={"incidentId": clean_id},
                    auth=auth,
                    headers={"Accept": "application/json"},
                )
                if res.status_code == 200:
                    data = res.json() if res.content else {}
                    raw_status = str(data.get("incidentStatus") or data.get("status") or "").strip().lower()
                    already_closed = raw_status in ("1", "2", "cleared", "closed", "resolved", "auto-cleared", "manually cleared")
                    return {
                        "reachable": True,
                        "incident_id": clean_id,
                        "status_code": res.status_code,
                        "state": raw_status or "open",
                        "already_closed": already_closed,
                        "raw": data,
                    }
                return {
                    "reachable": True,
                    "incident_id": clean_id,
                    "status_code": res.status_code,
                    "state": "HTTP_ERROR",
                    "already_closed": False,
                    "error": f"FortiSIEM returned HTTP {res.status_code}",
                }
        except Exception as exc:
            return {
                "reachable": False,
                "incident_id": clean_id,
                "status_code": None,
                "state": "CONNECTION_ERROR",
                "already_closed": False,
                "error": str(exc),
            }

    async def close_incident_in_fortisiem(
        self,
        incident_id: str,
        resolution_reason: str,
        comments: str,
        audit_id: str,
        dry_run: bool = True,
    ) -> Dict[str, Any]:
        """
        Governed FortiSIEM incident closure interface for validated FALSE_POSITIVE verdicts.
        Defaults to dry_run=True to guarantee zero live FortiSIEM mutation during testing/validation.
        In live mode (dry_run=False), verifies pre-state, submits closure, and verifies post-state.
        """
        clean_id = str(incident_id).strip()
        tx_id = f"FSM-TX-{audit_id[:12]}"
        closure_payload = {
            "incidentId": clean_id,
            "incidentStatus": 2,  # FortiSIEM Manually/Auto Cleared
            "incidentReso": "False Positive",
            "clearedReason": resolution_reason[:500],
            "comments": comments[:1000],
            "auditId": audit_id,
        }

        if dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "execution_status": "DRY_RUN_WOULD_CLOSE",
                "incident_id": clean_id,
                "siem_status_code": 200,
                "siem_transaction_id": f"DRYRUN-{tx_id}",
                "remote_verified": True,
                "payload_preview": closure_payload,
                "message": f"[DRY-RUN] Verified payload and would close FortiSIEM incident {clean_id} as False Positive (no remote write executed).",
            }

        if not (settings.FORTISIEM_HOST and settings.FORTISIEM_HOST.strip()):
            return {
                "ok": False,
                "dry_run": False,
                "execution_status": "FAILED_SIEM_UNCONFIGURED",
                "incident_id": clean_id,
                "siem_status_code": None,
                "siem_transaction_id": tx_id,
                "remote_verified": False,
                "message": "Live FortiSIEM closure aborted: FORTISIEM_HOST is not configured.",
            }

        # 1. Verify current FortiSIEM state before writing
        pre_state = await self.get_live_incident_state(clean_id)
        if not pre_state.get("reachable"):
            return {
                "ok": False,
                "dry_run": False,
                "execution_status": "FAILED_SIEM_UNREACHABLE",
                "incident_id": clean_id,
                "siem_status_code": pre_state.get("status_code"),
                "siem_transaction_id": tx_id,
                "remote_verified": False,
                "message": f"FortiSIEM pre-check failed: {pre_state.get('error')}",
            }
        if pre_state.get("already_closed"):
            return {
                "ok": True,
                "dry_run": False,
                "execution_status": "ALREADY_CLOSED_IN_SIEM",
                "incident_id": clean_id,
                "siem_status_code": pre_state.get("status_code"),
                "siem_transaction_id": tx_id,
                "remote_verified": True,
                "message": f"Incident {clean_id} is already closed/cleared in FortiSIEM (state={pre_state.get('state')}); idempotent no-op.",
            }

        # 2. Submit FortiSIEM closure write-back
        base_url = settings.FORTISIEM_HOST.strip().rstrip("/")
        auth = (settings.FORTISIEM_USERNAME, settings.FORTISIEM_PASSWORD) if (settings.FORTISIEM_USERNAME and settings.FORTISIEM_PASSWORD) else None
        try:
            async with httpx.AsyncClient(verify=settings.FORTISIEM_VERIFY_SSL, timeout=settings.FORTISIEM_TIMEOUT) as client:
                res = await client.post(
                    f"{base_url}/phoenix/rest/incident/external",
                    json=closure_payload,
                    auth=auth,
                    headers={"Accept": "application/json", "Content-Type": "application/json"},
                )
                if res.status_code not in (200, 201, 202, 204):
                    return {
                        "ok": False,
                        "dry_run": False,
                        "execution_status": "FAILED_SIEM_WRITE",
                        "incident_id": clean_id,
                        "siem_status_code": res.status_code,
                        "siem_transaction_id": tx_id,
                        "remote_verified": False,
                        "message": f"FortiSIEM closure rejected with HTTP {res.status_code}: {res.text[:200]}",
                    }

            # 3. Post-closure remote verification
            post_state = await self.get_live_incident_state(clean_id)
            remote_ok = bool(post_state.get("reachable") and post_state.get("already_closed"))
            return {
                "ok": remote_ok,
                "dry_run": False,
                "execution_status": "CLOSED_AND_VERIFIED" if remote_ok else "CLOSED_PENDING_RECONCILIATION",
                "incident_id": clean_id,
                "siem_status_code": res.status_code,
                "siem_transaction_id": tx_id,
                "remote_verified": remote_ok,
                "message": (
                    f"Incident {clean_id} closed in FortiSIEM and remote cleared state verified."
                    if remote_ok
                    else f"Closure accepted (HTTP {res.status_code}) but post-check state is '{post_state.get('state')}'; queued for reconciliation."
                ),
            }
        except Exception as exc:
            return {
                "ok": False,
                "dry_run": False,
                "execution_status": "FAILED_RECONCILIATION_REQUIRED",
                "incident_id": clean_id,
                "siem_status_code": None,
                "siem_transaction_id": tx_id,
                "remote_verified": False,
                "message": f"FortiSIEM write-back error requiring reconciliation: {exc}",
            }

    @classmethod
    async def check_supervisor_connectivity(cls, timeout: float = 4.0) -> Dict[str, Any]:
        """
        Checks live FortiSIEM Supervisor connectivity using the exact same connector
        configuration and credentials as the GUI connection test (non-mutating).
        """
        cfg = cls.get_config()
        host = str(cfg.get("host") or "").strip()
        username = str(cfg.get("username") or "").strip()
        if not host or not username:
            return {
                "supervisor_available": False,
                "configured": False,
                "host": host or None,
                "username": username or None,
                "is_password_set": bool(cfg.get("is_password_set")),
                "latency_ms": None,
                "status_code": None,
                "blocking_reason": "FortiSIEM Supervisor host or username is not configured.",
            }
        try:
            probe = await cls.test_siem_connection(
                host=host,
                username=username,
                password=None,
                verify_ssl=bool(cfg.get("verify_ssl", False)),
                timeout=min(float(cfg.get("timeout") or timeout), timeout),
            )
            ok = bool(probe.get("success"))
            return {
                "supervisor_available": ok,
                "configured": True,
                "host": host,
                "username": username,
                "is_password_set": bool(cfg.get("is_password_set")),
                "verify_ssl": bool(cfg.get("verify_ssl", False)),
                "latency_ms": probe.get("latency_ms"),
                "status_code": probe.get("status_code"),
                "endpoint": (probe.get("details") or {}).get("endpoint"),
                "blocking_reason": None if ok else str(probe.get("message") or "Supervisor connectivity probe failed."),
            }
        except HTTPException as he:
            return {
                "supervisor_available": False,
                "configured": bool(host),
                "host": host or None,
                "username": username or None,
                "is_password_set": bool(cfg.get("is_password_set")),
                "latency_ms": None,
                "status_code": he.status_code,
                "blocking_reason": str(he.detail),
            }
        except Exception as exc:
            return {
                "supervisor_available": False,
                "configured": bool(host),
                "host": host or None,
                "username": username or None,
                "is_password_set": bool(cfg.get("is_password_set")),
                "latency_ms": None,
                "status_code": None,
                "blocking_reason": str(exc),
            }

    @staticmethod
    def _build_manual_dependency_export_guide(missing_identifiers: List[str]) -> List[Dict[str, Any]]:
        """Returns exact FortiSIEM GUI export & Verdictum import requirements for unresolved Group@ dependencies."""
        guide: List[Dict[str, Any]] = []
        for ident in sorted(set(missing_identifiers)):
            clean = ident if ident.startswith("Group@") else f"Group@{ident}"
            upper = clean.upper()
            if "EVENT_" in upper:
                fsiem_path = "Resources > Event Types > Groups (or Admin > General Settings > Event Groups)"
                exp_fmt = "EventType identifiers (CSV/XML/JSON list of exact FortiSIEM eventType values)"
                dep_type = "EVENT_GROUP"
            elif "DEVICE_" in upper:
                fsiem_path = "CMDB > Groups > Device Groups (export device IP/hostname members)"
                exp_fmt = "Device IPs/CIDRs or CMDB XML export"
                dep_type = "DEVICE_GROUP"
            elif "NETWORK_" in upper or "APP_" in upper or "COUNTRY_" in upper:
                fsiem_path = "Admin > Settings > System > Named Values / Network & Application Groups"
                exp_fmt = "IPs/CIDRs/ranges, country names/codes, or FortiSIEM Group XML"
                dep_type = "REFERENCE_LIST"
            else:
                fsiem_path = "Resources / CMDB Groups"
                exp_fmt = "Verified member values JSON/CSV/XML"
                dep_type = "REFERENCE_LIST"
            guide.append({
                "dependency_identifier": clean,
                "dependency_type": dep_type,
                "fortisiem_ui_export_path": fsiem_path,
                "expected_member_format": exp_fmt,
                "verdictum_import_endpoint": "POST /api/rules/dependencies/import-batch",
            })
        return guide

    async def acquire_dependencies_from_siem(
        self,
        *,
        dependency_identifiers: Optional[List[str]] = None,
        customers: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Attempts read-only dependency acquisition from the configured FortiSIEM Supervisor
        reusing the exact same connector configuration, credentials, SSL, and timeout settings
        as `test_siem_connection`. Never fabricates dependency members; validates any retrieved
        entries via `OfflineDependencyValidator` before persisting to `RuleDependency`.
        """
        try:
            from defusedxml import ElementTree as DefusedET
            _has_defusedxml = True
        except ImportError:
            import xml.etree.ElementTree as DefusedET
            _has_defusedxml = False
        from app.models.rule_versioning import RuleDependency
        from app.services.dependency_resolution_service import (
            OfflineDependencyValidator,
            normalize_tenant_scope,
        )

        def _parse_xml(raw_text: str):
            raw_bytes = raw_text.encode("utf-8")
            if _has_defusedxml:
                return DefusedET.fromstring(
                    raw_bytes,
                    forbid_dtd=True,
                    forbid_entities=True,
                    forbid_external=True,
                )
            return DefusedET.fromstring(raw_bytes)

        self.sync_runtime_settings()
        req_timeout = min(float(settings.FORTISIEM_TIMEOUT or 25.0), 10.0)
        conn = await self.check_supervisor_connectivity(timeout=req_timeout)
        if not conn.get("supervisor_available"):
            return {
                "supervisor_available": False,
                "connection": conn,
                "endpoint_probes": [],
                "resolved_count": 0,
                "resolved": [],
                "persistence_errors": [],
                "unresolved_count": len(dependency_identifiers or []),
                "unresolved": sorted(set(dependency_identifiers or [])),
                "manual_export_requirements": self._build_manual_dependency_export_guide(list(dependency_identifiers or [])),
            }

        base_url = str(settings.FORTISIEM_HOST or "").strip().rstrip("/")
        auth = (
            (settings.FORTISIEM_USERNAME, settings.FORTISIEM_PASSWORD)
            if settings.FORTISIEM_USERNAME and settings.FORTISIEM_PASSWORD
            else None
        )
        probe_results: List[Dict[str, Any]] = []
        discovered_by_scope: Dict[Tuple[str, str], List[str]] = {}
        domain_records: List[Dict[str, Any]] = []
        cmdb_devices: List[Dict[str, Any]] = []
        watchlists_found: List[Dict[str, Any]] = []

        async with httpx.AsyncClient(
            verify=bool(settings.FORTISIEM_VERIFY_SSL),
            timeout=req_timeout,
        ) as client:
            # 1. Organizations / Domains + IP ranges (/phoenix/rest/organization/list, /phoenix/rest/config/Domain, /phoenix/rest/organization/all)
            domain_candidates = (
                ("/phoenix/rest/organization/list", {"Accept": "application/json"}),
                ("/phoenix/rest/organization/list", {"Accept": "application/xml"}),
                ("/phoenix/rest/config/Domain", {"Accept": "application/xml"}),
                ("/phoenix/rest/config/Domain", {"Accept": "application/json"}),
                ("/phoenix/rest/config/Domain", {"Accept": "*/*"}),
                ("/phoenix/rest/config/domain", {"Accept": "application/xml"}),
                ("/phoenix/rest/organization/all", {"Accept": "application/xml"}),
                ("/phoenix/rest/organization/all", {"Accept": "application/json"}),
            )
            for domain_ep, hdrs in domain_candidates:
                try:
                    res = await client.get(f"{base_url}{domain_ep}", auth=auth, headers=hdrs)
                    probe_results.append({
                        "endpoint": domain_ep,
                        "accept": hdrs.get("Accept"),
                        "status_code": res.status_code,
                        "bytes": len(res.content or b""),
                    })
                    if res.status_code == 200 and res.text.strip():
                        txt = res.text.strip()
                        if txt.startswith("<"):
                            root = _parse_xml(txt)
                            for dom in root.findall(".//domain") + root.findall(".//Domain") + root.findall(".//organization"):
                                d_name = str(dom.findtext("name") or dom.attrib.get("name") or "").strip()
                                inc_r = str(dom.findtext("includeRange") or "").strip()
                                exc_r = str(dom.findtext("excludeRange") or "").strip()
                                cust_id = str(dom.findtext("domainId") or dom.findtext("id") or dom.attrib.get("id") or "").strip()
                                domain_records.append({
                                    "name": d_name,
                                    "domain_id": cust_id,
                                    "include_range": inc_r,
                                    "exclude_range": exc_r,
                                })
                                if d_name and inc_r:
                                    members = [x.strip() for x in re.split(r"[,;\s]+", inc_r) if x.strip()]
                                    if members:
                                        scope = normalize_tenant_scope("GLOBAL" if d_name.lower() in ("super", "global", "default") else d_name)
                                        discovered_by_scope[("Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET", scope)] = (
                                            members,
                                            "FORTISIEM_DOMAIN_CONFIG_API",
                                            "domain-includeRange",
                                        )
                        else:
                            payload = res.json()
                            dom_list = payload if isinstance(payload, list) else (payload.get("data") or payload.get("domains") or payload.get("organizations") or [])
                            for dom in dom_list:
                                if not isinstance(dom, dict):
                                    continue
                                d_name = str(dom.get("name") or dom.get("custName") or "").strip()
                                inc_r = str(dom.get("includeRange") or "").strip()
                                domain_records.append({"name": d_name, "domain_id": dom.get("domainId") or dom.get("id"), "include_range": inc_r})
                                if d_name and inc_r:
                                    members = [x.strip() for x in re.split(r"[,;\s]+", inc_r) if x.strip()]
                                    if members:
                                        scope = normalize_tenant_scope("GLOBAL" if d_name.lower() in ("super", "global", "default") else d_name)
                                        discovered_by_scope[("Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET", scope)] = (
                                            members,
                                            "FORTISIEM_DOMAIN_CONFIG_API",
                                            "domain-includeRange",
                                        )
                        break
                except Exception as exc:
                    probe_results.append({"endpoint": domain_ep, "accept": hdrs.get("Accept"), "status_code": None, "error": str(exc)[:160]})

            # 2. CMDB Device Inventory (/phoenix/rest/cmdbDeviceInfo/devices)
            inferred_customers = list(customers or [])
            if not inferred_customers and domain_records:
                inferred_customers = [
                    str(d.get("name") or "").strip()
                    for d in domain_records
                    if str(d.get("name") or "").strip().lower() not in ("", "super", "global", "default")
                ][:5]
            dev_queries: List[Tuple[str, Optional[Dict[str, str]]]] = [("/phoenix/rest/cmdbDeviceInfo/devices", None)]
            for cust in inferred_customers:
                norm_cust = normalize_tenant_scope(cust)
                if norm_cust != "GLOBAL":
                    dev_queries.append(("/phoenix/rest/cmdbDeviceInfo/devices", {"organization": norm_cust}))
            seen_cmdb_keys: set = set()
            global_untagged_keys: set = set()
            for dev_ep, dev_params in dev_queries:
                try:
                    res = await client.get(
                        f"{base_url}{dev_ep}",
                        params=dev_params,
                        auth=auth,
                        headers={"Accept": "application/xml, application/json"},
                    )
                    probe_results.append({
                        "endpoint": dev_ep,
                        "params": dev_params,
                        "status_code": res.status_code,
                        "bytes": len(res.content or b""),
                    })
                    if res.status_code == 200 and res.text.strip():
                        txt = res.text.strip()
                        if txt.startswith("<"):
                            root = _parse_xml(txt)
                            for dev in root.findall(".//device") + root.findall(".//Device"):
                                ip = str(dev.findtext("accessIp") or dev.attrib.get("accessIp") or "").strip()
                                dt_el = dev.find("deviceType")
                                dtype = (
                                    " ".join(t.strip() for t in dt_el.itertext() if t and t.strip())
                                    if dt_el is not None
                                    else str(dev.findtext("type") or "").strip()
                                )
                                name = str(dev.findtext("name") or "").strip()
                                explicit_org = str(dev.findtext("organization") or "").strip()
                                if not explicit_org and dev_params and (ip, name) in global_untagged_keys:
                                    continue
                                raw_org = explicit_org or (dev_params or {}).get("organization") or "GLOBAL"
                                org = normalize_tenant_scope(raw_org)
                                if not explicit_org and not dev_params and ip:
                                    global_untagged_keys.add((ip, name))
                                if ip and (ip, org, name) not in seen_cmdb_keys:
                                    seen_cmdb_keys.add((ip, org, name))
                                    cmdb_devices.append({"ip": ip, "name": name, "device_type": dtype, "organization": org})
                        else:
                            payload = res.json()
                            dlist = payload if isinstance(payload, list) else (payload.get("data") or payload.get("devices") or [])
                            for dev in dlist:
                                if not isinstance(dev, dict):
                                    continue
                                ip = str(dev.get("accessIp") or dev.get("ip") or "").strip()
                                dt_raw = dev.get("deviceType") or dev.get("type") or ""
                                dtype = str(dt_raw.get("model") if isinstance(dt_raw, dict) else dt_raw).strip()
                                name = str(dev.get("name") or "").strip()
                                explicit_org = str(dev.get("organization") or "").strip()
                                if not explicit_org and dev_params and (ip, name) in global_untagged_keys:
                                    continue
                                raw_org = explicit_org or (dev_params or {}).get("organization") or "GLOBAL"
                                org = normalize_tenant_scope(raw_org)
                                if not explicit_org and not dev_params and ip:
                                    global_untagged_keys.add((ip, name))
                                if ip and (ip, org, name) not in seen_cmdb_keys:
                                    seen_cmdb_keys.add((ip, org, name))
                                    cmdb_devices.append({"ip": ip, "name": name, "device_type": dtype, "organization": org})
                except Exception as exc:
                    probe_results.append({"endpoint": dev_ep, "params": dev_params, "status_code": None, "error": str(exc)[:160]})

            if cmdb_devices:
                # Group CMDB-derived IPs by organization scope; never fabricate Group@PH_SYS_APP_ACCELOPS from FSM nodes.
                by_org_fw: Dict[str, set] = {}
                by_org_rs: Dict[str, set] = {}
                by_org_fsm: Dict[str, set] = {}
                for d in cmdb_devices:
                    org_s = normalize_tenant_scope(d.get("organization") or "GLOBAL")
                    dt_l = str(d.get("device_type") or "").lower()
                    ip = str(d.get("ip") or "").strip()
                    if not ip:
                        continue
                    if any(k in dt_l for k in ("fortigate", "firewall", "asa", "paloalto", "checkpoint", "fortinet")):
                        by_org_fw.setdefault(org_s, set()).add(ip)
                    if any(k in dt_l for k in ("router", "switch", "cisco ios", "juniper")):
                        by_org_rs.setdefault(org_s, set()).add(ip)
                    if any(k in dt_l for k in ("fortisiem", "accelops", "supervisor", "collector", "worker")):
                        by_org_fsm.setdefault(org_s, set()).add(ip)
                for org_s, ips in by_org_fw.items():
                    discovered_by_scope[("Group@PH_SYS_DEVICE_FIREWALL", org_s)] = (
                        sorted(ips),
                        "FORTISIEM_CMDB_DEVICE_INVENTORY",
                        "cmdb-deviceType-inferred",
                    )
                for org_s, ips in by_org_rs.items():
                    discovered_by_scope[("Group@PH_SYS_DEVICE_ROUTER_SWITCH", org_s)] = (
                        sorted(ips),
                        "FORTISIEM_CMDB_DEVICE_INVENTORY",
                        "cmdb-deviceType-inferred",
                    )
                for org_s, ips in by_org_fsm.items():
                    discovered_by_scope[("Group@PH_SYS_DEVICE_FSM", org_s)] = (
                        sorted(ips),
                        "FORTISIEM_CMDB_DEVICE_INVENTORY",
                        "cmdb-deviceType-inferred",
                    )

            # 3. Watchlists / Named Resource Lists / Lookup Tables / CMDB / Event Types / Rules (read-only authorized probes)
            for wl_ep, accept_hdr in (
                ("/phoenix/rest/watchlist/all", "application/json"),
                ("/phoenix/rest/watchlist/all", "application/xml"),
                ("/phoenix/rest/watchlist/all", "*/*"),
                ("/phoenix/rest/h5/lists", "application/json"),
                ("/phoenix/rest/pub/lookupTable", "application/json"),
                ("/phoenix/rest/query/cmdb/schema", "application/json"),
                ("/phoenix/rest/query/cmdb", "application/xml"),
                ("/phoenix/rest/pub/namedValue", "application/xml"),
                ("/phoenix/rest/namedValue/all", "application/json"),
                ("/phoenix/rest/namedValue/all", "application/xml"),
                ("/phoenix/rest/config/eventType", "application/xml"),
                ("/phoenix/rest/pub/eventType", "application/xml"),
                ("/phoenix/rest/resource/eventType", "application/xml"),
                ("/phoenix/rest/pub/group", "application/xml"),
                ("/phoenix/rest/group/all", "application/xml"),
                ("/phoenix/rest/pub/rule", "application/json"),
                ("/phoenix/rest/pub/rule", "application/xml"),
                ("/phoenix/rest/config/rule", "application/xml"),
            ):
                try:
                    res = await client.get(f"{base_url}{wl_ep}", auth=auth, headers={"Accept": accept_hdr})
                    probe_results.append({
                        "endpoint": wl_ep,
                        "accept": accept_hdr,
                        "status_code": res.status_code,
                        "bytes": len(res.content or b""),
                    })
                    if res.status_code == 200 and res.text.strip():
                        txt = res.text.strip()
                        parsed_wl_names: List[str] = []
                        if txt.startswith("<"):
                            try:
                                wroot = _parse_xml(txt)
                                for wnode in wroot.findall(".//watchlist") + wroot.findall(".//Watchlist") + wroot.findall(".//group") + wroot.findall(".//Group") + wroot.findall(".//namedValue"):
                                    wname = str(wnode.attrib.get("name") or wnode.findtext("name") or wnode.findtext("displayName") or "").strip()
                                    if wname:
                                        parsed_wl_names.append(wname)
                            except Exception:
                                pass
                        watchlists_found.append({
                            "endpoint": wl_ep,
                            "bytes": len(res.content or b""),
                            "parsed_names": parsed_wl_names[:30],
                            "preview": txt[:300],
                        })
                except Exception as exc:
                    probe_results.append({"endpoint": wl_ep, "accept": accept_hdr, "status_code": None, "error": str(exc)[:160]})

        # Persist ONLY genuinely retrieved & OfflineDependencyValidator-verified memberships
        dep_rows = (await self.db.execute(select(RuleDependency))).scalars().all()
        by_ident_scope: Dict[Tuple[str, str], RuleDependency] = {}
        by_ident_ci: Dict[Tuple[str, str], RuleDependency] = {}
        for d in dep_rows:
            if d.siem_instance_id != "default":
                continue
            norm_s = normalize_tenant_scope(d.organization_scope)
            by_ident_scope[(d.dependency_identifier, norm_s)] = d
            by_ident_scope[(d.dependency_identifier, d.organization_scope)] = d
            by_ident_ci[(d.dependency_identifier.lower(), norm_s.lower())] = d

        now = utc_now()
        resolved_out: List[Dict[str, Any]] = []
        validation_errors: List[Dict[str, Any]] = []
        persistence_errors: List[Dict[str, Any]] = []

        target_set = {x if x.startswith("Group@") else f"Group@{x}" for x in (dependency_identifiers or [])}
        for (ident, raw_scope), disc_tuple in discovered_by_scope.items():
            raw_members, src_tag, src_rev = disc_tuple
            if target_set and ident not in target_set:
                continue
            scope = normalize_tenant_scope(raw_scope)
            existing_dep = (
                by_ident_scope.get((ident, scope))
                or by_ident_ci.get((ident.lower(), scope.lower()))
                or by_ident_scope.get((ident, "GLOBAL"))
            )
            dtype = existing_dep.dependency_type if existing_dep else (
                "DEVICE_GROUP" if "DEVICE_" in ident else ("EVENT_GROUP" if "EVENT_" in ident else "REFERENCE_LIST")
            )
            is_cmdb_inferred = src_tag == "FORTISIEM_CMDB_DEVICE_INVENTORY"
            val = OfflineDependencyValidator.validate_payload(
                {
                    "dependency_identifier": ident,
                    "dependency_type": dtype,
                    "group_type": dtype,
                    "siem_instance_id": "default",
                    "organization_scope": scope,
                    "scope_resolution_policy": "TENANT_OVERRIDE" if scope != "GLOBAL" else "GLOBAL_FALLBACK",
                    "provenance": "FORTISIEM_LIVE_API",
                    "source": src_tag,
                    "members": raw_members,
                    "version_or_snapshot": now.strftime("siem-%Y%m%dT%H%M%SZ"),
                    "source_revision": src_rev,
                    "extracted_at": now,
                    "approval_state": "PENDING_REVIEW" if is_cmdb_inferred else "APPROVED",
                },
                allow_synthetic=False,
                strict_provenance=True,
            )
            if not val["valid"]:
                validation_errors.append({"dependency_identifier": ident, "organization_scope": scope, "errors": val["errors"]})
                continue

            try:
                async with self.db.begin_nested():
                    target_row = by_ident_scope.get((ident, scope)) or by_ident_ci.get((ident.lower(), scope.lower()))
                    if target_row is None:
                        target_row = RuleDependency(
                            dependency_identifier=ident,
                            dependency_type=dtype,
                            siem_instance_id="default",
                            organization_scope=scope,
                            referencing_rule_count=existing_dep.referencing_rule_count if existing_dep else 0,
                            referencing_event_types_json=list(existing_dep.referencing_event_types_json or []) if existing_dep else [],
                        )
                        self.db.add(target_row)
                    target_row.members_json = val["canonical_members"]
                    target_row.membership_available = True
                    target_row.approval_state = "PENDING_REVIEW" if is_cmdb_inferred else "APPROVED"
                    target_row.resolution_status = "RESOLVED"
                    target_row.scope_resolution_policy = val["scope_resolution_policy"]
                    target_row.validation_status = val["validation_status"]
                    target_row.membership_checksum = val["membership_checksum"]
                    target_row.provenance = "FORTISIEM_LIVE_API"
                    target_row.source = src_tag
                    target_row.source_revision = src_rev
                    target_row.version_or_snapshot = now.strftime("siem-%Y%m%dT%H%M%SZ")
                    target_row.extracted_at = now
                    target_row.last_verified_at = now
                    target_row.updated_at = now
                    await self.db.flush()
                    by_ident_scope[(ident, target_row.organization_scope)] = target_row
                resolved_out.append({
                    "dependency_identifier": ident,
                    "organization_scope": scope,
                    "members_count": len(val["canonical_members"]),
                    "membership_checksum": val["membership_checksum"],
                    "source": src_tag,
                    "source_revision": src_rev,
                    "authoritative_group_membership": not is_cmdb_inferred,
                })
            except Exception as db_exc:
                persistence_errors.append({
                    "dependency_identifier": ident,
                    "organization_scope": scope,
                    "error": str(db_exc)[:240],
                })

        # Clean up any legacy Cycle 4 CMDB-aliased Group@PH_SYS_APP_ACCELOPS row if not authoritatively exported
        for d in dep_rows:
            if (
                d.dependency_identifier == "Group@PH_SYS_APP_ACCELOPS"
                and str(d.source or "") == "FORTISIEM_SUPERVISOR_REST"
                and str(d.source_revision or "") == "live-rest"
                and ("Group@PH_SYS_APP_ACCELOPS", normalize_tenant_scope(d.organization_scope)) not in discovered_by_scope
            ):
                d.members_json = None
                d.membership_available = False
                d.resolution_status = "UNRESOLVED"
                d.approval_state = "PENDING"
                d.updated_at = now
                self.db.add(d)

        if resolved_out or any(d.dependency_identifier == "Group@PH_SYS_APP_ACCELOPS" and d.resolution_status == "UNRESOLVED" for d in dep_rows):
            try:
                await self.db.commit()
            except Exception as commit_exc:
                await self.db.rollback()
                persistence_errors.append({"stage": "commit", "error": str(commit_exc)[:240]})
                resolved_out = []

        resolved_idents = {r["dependency_identifier"] for r in resolved_out}
        unresolved_idents = sorted(ident for ident in target_set if ident not in resolved_idents) if target_set else []
        return {
            "supervisor_available": True,
            "connection": conn,
            "domains_discovered": len(domain_records),
            "domain_records": domain_records,
            "cmdb_devices_discovered": len(cmdb_devices),
            "cmdb_devices": cmdb_devices,
            "watchlists_discovered": len(watchlists_found),
            "watchlists_found": watchlists_found,
            "endpoint_probes": probe_results,
            "resolved_count": len(resolved_out),
            "resolved": resolved_out,
            "validation_errors": validation_errors,
            "persistence_errors": persistence_errors,
            "unresolved_count": len(unresolved_idents),
            "unresolved": unresolved_idents,
            "manual_export_requirements": self._build_manual_dependency_export_guide(unresolved_idents),
        }

    @classmethod
    async def verify_cohort_dependency_authenticity(
        cls,
        db: AsyncSession,
        cohort_key: str,
    ) -> Dict[str, Any]:
        """
        Audits authenticity, completeness, and tenant scope for all dependencies required
        by `cohort_key`, explicitly distinguishing CMDB-derived heuristics from authoritative
        FortiSIEM Group@ exports.
        """
        from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
        from app.models.rule_versioning import RuleDependency
        from app.services.dependency_resolution_service import normalize_tenant_scope
        from app.services.deterministic_rule_engine import (
            RuleExpressionParser,
            _collect_dependency_predicate_nodes,
            canonicalize_rule_attribute,
            extract_rule_dependencies,
        )

        cohort = (
            await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == cohort_key))
        ).scalar_one_or_none()
        if not cohort:
            raise ValueError(f"Cohort '{cohort_key}' not found.")

        items = (
            await db.execute(
                select(BenchmarkCohortItem)
                .where(BenchmarkCohortItem.cohort_id == cohort.id)
                .options(selectinload(BenchmarkCohortItem.incident))
            )
        ).scalars().all()
        rule_ids = {str(it.rule_id) for it in items if it.rule_id}
        rules = (await db.execute(select(Rule).where(Rule.event_type.in_(rule_ids) | Rule.rule_id.in_(rule_ids)))).scalars().all()
        rule_by_key: Dict[str, Rule] = {}
        for r in rules:
            if r.event_type:
                rule_by_key[r.event_type] = r
            if r.rule_id:
                rule_by_key[r.rule_id] = r

        dep_rows = (await db.execute(select(RuleDependency))).scalars().all()
        rows_by_ident: Dict[str, List[RuleDependency]] = {}
        for d in dep_rows:
            ident = d.dependency_identifier if d.dependency_identifier.startswith("Group@") else f"Group@{d.dependency_identifier}"
            rows_by_ident.setdefault(ident, []).append(d)

        required_map: Dict[str, Dict[str, Any]] = {}
        for it in items:
            r = rule_by_key.get(str(it.rule_id))
            txt = f"{getattr(r, 'pattern_logic', '') or ''}\n{getattr(r, 'raw_rule_text', '') or ''}" if r else ""
            rep_dev = str(getattr(it.incident, "reporting_device", "") or "").strip() if it.incident else ""
            cust = str(it.customer or "DEFAULT")
            pred_usage_by_ident: Dict[str, List[Dict[str, str]]] = {}
            if txt.strip():
                try:
                    ast = RuleExpressionParser.parse(rule_id=str(it.rule_id or ""), rule_text=txt)
                    dep_nodes = _collect_dependency_predicate_nodes(ast.if_root)
                    for pnode in dep_nodes:
                        attr_canon = canonicalize_rule_attribute(pnode.attribute or "")
                        op_u = str(pnode.operator or "").upper()
                        gids: List[str] = []
                        for pv in pnode.values:
                            gm = re.search(r"Group@[A-Za-z0-9_.\-]+", str(pv or ""))
                            if gm:
                                gids.append(gm.group(0))
                        if not gids and pnode.dependency_ref:
                            gids = [pnode.dependency_ref]
                        for gid in gids:
                            pred_usage_by_ident.setdefault(gid, []).append({
                                "incident_id": str(it.fortisiem_incident_id),
                                "attribute": str(pnode.attribute or ""),
                                "canonical_attribute": attr_canon,
                                "operator": op_u,
                            })
                    if not dep_nodes:
                        # Fallback for rules with unsupported statistical/join operators where ast.if_root is empty
                        for pm in re.finditer(
                            r"([A-Za-z][A-Za-z0-9_.]+)\s+(NOT\s+IN|IN|!=|==|=)\s*\(([^)]*Group@[^)]*)\)",
                            txt,
                            re.IGNORECASE,
                        ):
                            raw_attr, raw_op, rhs_body = pm.group(1).strip(), pm.group(2).strip(), pm.group(3)
                            op_norm = (
                                "NOT_IN" if re.match(r"NOT\s+IN", raw_op, re.I)
                                else ("IN" if raw_op.upper() == "IN" else ("NOT_EQUALS" if raw_op == "!=" else "EQUALS"))
                            )
                            attr_canon = canonicalize_rule_attribute(raw_attr)
                            for gm in re.finditer(r"Group@[A-Za-z0-9_.\-]+", rhs_body):
                                pred_usage_by_ident.setdefault(gm.group(0), []).append({
                                    "incident_id": str(it.fortisiem_incident_id),
                                    "attribute": raw_attr,
                                    "canonical_attribute": attr_canon,
                                    "operator": op_norm,
                                })
                except Exception:
                    pass
            for ref in extract_rule_dependencies(txt):
                ident_k = ref["identifier"] if isinstance(ref, dict) else str(ref)
                ident_k = ident_k if ident_k.startswith("Group@") else f"Group@{ident_k}"
                rec = required_map.setdefault(ident_k, {
                    "incidents": [],
                    "customers": set(),
                    "reporting_devices": set(),
                    "predicate_usages": [],
                })
                rec["incidents"].append(str(it.fortisiem_incident_id))
                rec["customers"].add(cust)
                for u_entry in pred_usage_by_ident.get(ident_k, []):
                    if u_entry not in rec["predicate_usages"]:
                        rec["predicate_usages"].append(u_entry)
                if rep_dev:
                    for part in re.split(r"[,;\s]+", rep_dev):
                        clean_part = re.sub(r"^HOST-", "", part.strip(), flags=re.IGNORECASE)
                        if clean_part:
                            rec["reporting_devices"].add(clean_part)

        verifications: List[Dict[str, Any]] = []
        for ident, info in sorted(required_map.items()):
            matching_rows = rows_by_ident.get(ident, [])
            resolved_rows = [d for d in matching_rows if d.resolution_status == "RESOLVED" and d.membership_available]
            scopes = sorted({normalize_tenant_scope(d.organization_scope) for d in resolved_rows})
            all_members: List[str] = []
            app_pkg_count = 0
            ver_statuses: List[str] = []
            for d in resolved_rows:
                if isinstance(d.members_json, list):
                    all_members.extend(str(x) for x in d.members_json)
                d_meta = getattr(d, "metadata_json", None) or {}
                if isinstance(d_meta, dict):
                    if d_meta.get("verification_status"):
                        ver_statuses.append(str(d_meta["verification_status"]).upper())
                    if isinstance(d_meta.get("app_packages"), list):
                        app_pkg_count = max(app_pkg_count, len(d_meta["app_packages"]))
            all_members_set = set(all_members)

            origins: List[str] = []
            authoritative = False
            for d in resolved_rows:
                src_u = str(d.source or "").upper()
                rev_u = str(d.source_revision or "").upper()
                prov_u = str(d.provenance or "").upper()
                if (
                    "CMDB" in src_u
                    or "CMDB" in rev_u
                    or (src_u == "FORTISIEM_SUPERVISOR_REST" and rev_u == "LIVE-REST")
                ):
                    origins.append("CMDB_DEVICE_INVENTORY_INFERRED")
                elif (
                    "PGSQL" in prov_u
                    or "FORTISIEM_SUPERVISOR" in prov_u
                    or "XML" in prov_u
                    or "CSV" in prov_u
                    or "EXPORT" in prov_u
                    or "BATCH_IMPORT" in src_u
                    or "DOMAIN" in src_u
                    or "ADMIN_VERIFIED" in prov_u
                ):
                    origins.append("AUTHORITATIVE_GROUP_EXPORT")
                    authoritative = True
                else:
                    origins.append(prov_u or "UNKNOWN")

            is_verified_empty = (
                bool(resolved_rows)
                and len(all_members_set) == 0
                and app_pkg_count == 0
                and ("VERIFIED_EMPTY" in ver_statuses)
            )
            usages = list(info.get("predicate_usages") or [])
            positive_reporting_inclusion = any(
                u.get("operator") in ("IN", "EQUALS")
                and u.get("canonical_attribute") in ("reporting_device", "reporting_ip", "host_ip")
                for u in usages
            )
            exclusion_only = bool(usages) and all(
                u.get("operator") in ("NOT_IN", "NOT_EQUALS")
                for u in usages
            )
            missing_rep_devs: List[str] = []
            if (
                ("DEVICE_FIREWALL" in ident or "DEVICE_" in ident)
                and not is_verified_empty
                and not exclusion_only
                and (positive_reporting_inclusion or not usages)
            ):
                missing_rep_devs = sorted(d for d in info["reporting_devices"] if d not in all_members_set)

            if not resolved_rows:
                comp_status = "UNRESOLVED"
            elif not authoritative:
                comp_status = "CMDB_HEURISTIC_NOT_AUTHORITATIVE_GROUP"
            elif is_verified_empty:
                comp_status = "AUTHORITATIVE_VERIFIED_EMPTY"
            elif missing_rep_devs:
                comp_status = "INCOMPLETE_MISSING_COHORT_DEVICES"
            else:
                comp_status = "AUTHORITATIVE_COMPLETE"

            verifications.append({
                "dependency_identifier": ident,
                "incident_ids": sorted(set(info["incidents"])),
                "cohort_customers": sorted(info["customers"]),
                "resolved": bool(resolved_rows),
                "authoritative_group_membership": authoritative,
                "membership_origins": sorted(set(origins)),
                "tenant_scopes_present": scopes,
                "tenant_coverage_gap": [c for c in sorted(info["customers"]) if c not in scopes and "GLOBAL" not in scopes],
                "members_count": len(all_members_set),
                "members_sample": sorted(all_members_set)[:10],
                "cohort_reporting_devices_observed": sorted(info["reporting_devices"]),
                "predicate_usages": usages,
                "positive_reporting_device_match_required": positive_reporting_inclusion,
                "missing_cohort_reporting_devices": missing_rep_devs,
                "completeness_status": comp_status,
            })

        return {
            "cohort_key": cohort_key,
            "total_required": len(verifications),
            "resolved_any_origin_count": sum(1 for v in verifications if v["resolved"]),
            "authoritative_group_count": sum(1 for v in verifications if v["authoritative_group_membership"]),
            "cmdb_inferred_count": sum(1 for v in verifications if v["resolved"] and not v["authoritative_group_membership"]),
            "unresolved_count": sum(1 for v in verifications if not v["resolved"]),
            "verifications": verifications,
        }

    async def acquire_complete_incident_events_snapshot(
        self,
        incident_id: str,
        *,
        max_events: int = 2000,
        include_events: bool = False,
        allow_event_query_fallback: bool = True,
    ) -> Dict[str, Any]:
        """
        Read-only paginated event acquisition from FortiSIEM for an incident.
        NEVER mutates frozen Incident or IncidentEvent DB records.
        """
        import hashlib as _hashlib

        self.sync_runtime_settings()
        clean_id = str(incident_id).strip()
        inc = (
            await self.db.execute(
                select(Incident)
                .where(Incident.incident_id == clean_id)
                .options(selectinload(Incident.events))
            )
        ).scalar_one_or_none()
        if not inc:
            raise HTTPException(status_code=404, detail=f"Incident '{clean_id}' not found.")

        frozen_db_count = len(inc.events or [])
        if not (settings.FORTISIEM_HOST and settings.FORTISIEM_HOST.strip()):
            return {
                "incident_id": clean_id,
                "frozen_db_event_count": frozen_db_count,
                "frozen_db_mutated": False,
                "siem_reachable": False,
                "completeness_status": "SIEM_UNCONFIGURED",
                "error": "FORTISIEM_HOST is not configured.",
            }

        base_url = settings.FORTISIEM_HOST.strip().rstrip("/")
        auth = (
            (settings.FORTISIEM_USERNAME, settings.FORTISIEM_PASSWORD)
            if (settings.FORTISIEM_USERNAME and settings.FORTISIEM_PASSWORD)
            else None
        )

        source_count: Optional[int] = None
        cust_id = ""
        detail_meta: Dict[str, Any] = {}
        try:
            async with httpx.AsyncClient(
                verify=settings.FORTISIEM_VERIFY_SSL,
                timeout=max(20.0, float(settings.FORTISIEM_TIMEOUT or 20.0)),
            ) as client:
                # 1. Inspect authoritative incident detail count/window (read-only)
                try:
                    post_res = await client.post(
                        f"{base_url}/phoenix/rest/pub/incident",
                        json={
                            "filters": {"incidentId": [int(clean_id) if clean_id.isdigit() else clean_id]},
                            "start": 0,
                            "size": 10,
                        },
                        auth=auth,
                        headers={"Content-Type": "application/json", "Accept": "application/json"},
                    )
                    if post_res.status_code == 200:
                        extracted = self._extract_incident_from_pub_response(post_res.json(), clean_id)
                        if isinstance(extracted, dict):
                            detail_meta = extracted
                            if extracted.get("count") is not None:
                                source_count = int(extracted["count"])
                            cust_id = str(extracted.get("custId") or "").strip()
                except Exception:
                    pass

                # 2. Paginated triggeringEvents retrieval (including FortiSIEM 7.4+/7.6 async /start flow)
                win_start_ms: Optional[int] = None
                win_end_ms: Optional[int] = None
                try:
                    raw_first = detail_meta.get("incidentFirstSeen") or inc.first_seen_epoch
                    raw_last = detail_meta.get("incidentLastSeen") or inc.last_seen_epoch or raw_first
                    if raw_first is not None:
                        v1 = int(raw_first)
                        win_start_ms = v1 * 1000 if v1 < 10_000_000_000 else v1
                    if raw_last is not None:
                        v2 = int(raw_last)
                        win_end_ms = v2 * 1000 if v2 < 10_000_000_000 else v2
                    if win_start_ms is not None and win_end_ms is not None:
                        win_start_ms = max(0, win_start_ms - 60_000)
                        win_end_ms = win_end_ms + 60_000
                except Exception:
                    win_start_ms = None
                    win_end_ms = None

                trig_events, pag_meta = await self._fetch_paginated_triggering_events(
                    client,
                    base_url,
                    clean_id,
                    auth,
                    cust_id=cust_id,
                    time_from_ms=win_start_ms,
                    time_to_ms=win_end_ms,
                    page_size=200,
                    max_events=max_events,
                )

                acq_events = list(trig_events)
                acq_method = "PAGINATED_TRIGGERING_EVENTS"

                # 3. Bounded eventQuery fallback when triggeringEvents is empty (aged-out cache),
                # capped (e.g., 100 from /triggeringEvents), or truncated below source_count.
                event_query_count = 0
                eq_status: Dict[str, Any] = {}
                should_run_event_query = allow_event_query_fallback and (
                    len(acq_events) == 0
                    or (source_count is not None and len(acq_events) < source_count)
                    or (source_count is None and len(acq_events) >= 100)
                )
                if should_run_event_query:
                    raw_inc = inc.raw_payload if isinstance(inc.raw_payload, dict) else {}
                    win_payload: Dict[str, Any] = dict(raw_inc)
                    if isinstance(detail_meta, dict) and detail_meta:
                        win_payload.update(detail_meta)
                    win_payload.setdefault("incidentId", clean_id)
                    win_payload.setdefault("incidentFirstSeen", inc.first_seen_epoch)
                    win_payload.setdefault("incidentLastSeen", inc.last_seen_epoch)
                    win_payload.setdefault("incidentSrc", inc.source_ip)
                    win_payload.setdefault("incidentRptIp", inc.reporting_ip)
                    win_payload.setdefault("eventType", inc.event_type)
                    win_payload.setdefault("incidentDetail", inc.detail)
                    if cust_id:
                        win_payload.setdefault("custId", cust_id)

                    target_limit = min(max_events, max(source_count or 0, 500))
                    q_events = await self._query_events_by_incident_window(
                        client=client,
                        base_url=base_url,
                        auth=auth,
                        incident_data=win_payload,
                        limit=target_limit,
                        timeout=30.0,
                        status_out=eq_status,
                    )
                    event_query_count = len(q_events or [])
                    if event_query_count > len(acq_events):
                        acq_events = q_events
                        acq_method = "BOUNDED_EVENT_QUERY_WINDOW_FALLBACK"

                serialized = json.dumps(acq_events, sort_keys=True, default=str)
                snapshot_sha256 = _hashlib.sha256(serialized.encode("utf-8")).hexdigest()
                unique_cnt = len(acq_events)
                raw_inc_obj = inc.raw_payload if isinstance(inc.raw_payload, dict) else {}
                db_reported_count: Optional[int] = None
                try:
                    if raw_inc_obj.get("count") is not None:
                        db_reported_count = int(raw_inc_obj["count"])
                except (ValueError, TypeError):
                    db_reported_count = None
                recovery_subclass = "EVIDENCE_RECOVERED"
                if unique_cnt == 0:
                    from app.services.agents.agent_investigate import (
                        classify_historical_evidence_availability,
                        classify_recovery_subclassification,
                    )
                    http_200_ok = int(pag_meta.get("http_200_count") or 0) > 0 or bool(eq_status.get("event_query_succeeded"))
                    err_statuses = list(pag_meta.get("http_error_statuses") or [])
                    if eq_status.get("http_status") and eq_status.get("http_status") != 200:
                        err_statuses.append(int(eq_status["http_status"]))
                    probe_errs = list(pag_meta.get("probe_errors") or [])
                    if eq_status.get("error"):
                        probe_errs.append(str(eq_status["error"]))
                    siem_ok = http_200_ok or (not probe_errs and not err_statuses and bool(detail_meta))
                    probe_ctx = {
                        "siem_reachable": siem_ok or bool(err_statuses),
                        "http_status": err_statuses[-1] if err_statuses else None,
                        "error": probe_errs[-1] if probe_errs else None,
                        "source_reported_count": source_count,
                        "event_query_succeeded": bool(eq_status.get("event_query_succeeded")),
                        "retention_horizon_confirmed": False,
                        "invalid_query_scope": bool(eq_status.get("invalid_query_scope")),
                    }
                    inc_ts_iso = None
                    if inc.first_seen_epoch:
                        from datetime import datetime, timezone
                        ep_s = float(inc.first_seen_epoch) / (1000.0 if inc.first_seen_epoch > 1e11 else 1.0)
                        inc_ts_iso = datetime.fromtimestamp(ep_s, tz=timezone.utc).isoformat()
                    avail_enum, retention_reason = classify_historical_evidence_availability(
                        raw_event_count=0,
                        local_db_event_count=frozen_db_count,
                        siem_probe_result=probe_ctx,
                        incident_timestamp_utc=inc_ts_iso,
                    )
                    recovery_subclass = classify_recovery_subclassification(
                        availability_class=avail_enum,
                        local_db_event_count=frozen_db_count,
                        retrieved_event_count=0,
                        has_metadata_payload=bool(raw_inc_obj or inc.detail),
                        http_statuses=err_statuses,
                        event_query_status=eq_status,
                    )
                    comp_status = "CONNECTOR_ERROR" if not siem_ok else "EMPTY_UPSTREAM"
                    avail_class = avail_enum.value
                elif source_count is not None and unique_cnt >= source_count:
                    comp_status = "COMPLETE"
                    avail_class = "COMPLETE"
                    retention_reason = "Retrieved event count satisfies reported upstream incident count."
                elif source_count is not None and unique_cnt < source_count:
                    comp_status = f"PARTIAL_{unique_cnt}_OF_{source_count}"
                    avail_class = "EVIDENCE_NOT_RETRIEVED" if frozen_db_count < unique_cnt else "PARTIAL_SAMPLE"
                    retention_reason = f"Upstream returned {unique_cnt} of {source_count} reported events."
                else:
                    comp_status = "RETRIEVED_UNKNOWN_TOTAL"
                    avail_class = "EVIDENCE_NOT_RETRIEVED" if frozen_db_count < unique_cnt else "RETRIEVED_UNKNOWN_TOTAL"
                    retention_reason = (
                        f"Retrieved {unique_cnt} events via {acq_method}; authoritative total count not exposed by pub/incident."
                    )

                result: Dict[str, Any] = {
                    "incident_id": clean_id,
                    "frozen_db_event_count": frozen_db_count,
                    "db_reported_trigger_count": db_reported_count,
                    "frozen_db_mutated": False,
                    "siem_reachable": bool(unique_cnt > 0 or int(pag_meta.get("http_200_count") or 0) > 0 or (not pag_meta.get("probe_errors") and not pag_meta.get("http_error_statuses"))),
                    "http_status": (pag_meta.get("http_error_statuses") or [None])[-1],
                    "error": (pag_meta.get("probe_errors") or [None])[-1],
                    "acquisition_method": acq_method,
                    "source_reported_count": source_count,
                    "retrieved_event_count": unique_cnt,
                    "event_query_fallback_attempted": bool(should_run_event_query),
                    "event_query_fallback_count": event_query_count,
                    "completeness_ratio": (
                        round(unique_cnt / source_count, 4) if source_count and source_count > 0 else None
                    ),
                    "completeness_status": comp_status,
                    "evidence_availability_classification": avail_class,
                    "recovery_subclassification": recovery_subclass,
                    "event_query_status": eq_status,
                    "completeness_reason": retention_reason,
                    "pagination_meta": pag_meta,
                    "snapshot_sha256": snapshot_sha256,
                }
                if include_events:
                    result["events"] = acq_events
                return result
        except HTTPException:
            raise
        except Exception as exc:
            return {
                "incident_id": clean_id,
                "frozen_db_event_count": frozen_db_count,
                "frozen_db_mutated": False,
                "siem_reachable": False,
                "completeness_status": "ACQUISITION_ERROR",
                "error": str(exc)[:300],
            }

    @staticmethod
    def _classify_capability_probe(
        status_code: Optional[int],
        body_text: str,
        *,
        parsed_count: Optional[int] = None,
        error: Optional[str] = None,
    ) -> Tuple[str, str]:
        """Classifies a FortiSIEM REST probe into an exact root cause without collapsing all errors to permission failure."""
        if error:
            return "CONNECTIVITY_ERROR", error[:180]
        if status_code == 200:
            if parsed_count == 0:
                return "GENUINE_EMPTY_TELEMETRY", "HTTP 200 returned valid empty result set (0 rows)."
            return "SUPPORTED_WORKING", "HTTP 200 returned valid payload."
        low = (body_text or "").lower()
        if status_code == 401:
            return "AUTH_FAILURE", "HTTP 401 Unauthorized (invalid credentials or auth scheme)."
        if status_code == 403:
            if "tenant" in low or "organization" in low or "domain" in low or "cust" in low:
                return "INCORRECT_TENANT_SCOPE", "HTTP 403 organization/tenant scope restriction."
            return "INSUFFICIENT_PERMISSION", "HTTP 403 Forbidden (account role lacks endpoint privilege)."
        if status_code == 404:
            if "incident" in low and ("not found" in low or "does not exist" in low):
                return "RETENTION_LIMITATION", "HTTP 404 target incident no longer present or aged out."
            return "INVALID_ENDPOINT", "HTTP 404 Not Found (endpoint path absent on this FortiSIEM version)."
        if status_code == 406:
            return "INVALID_QUERY_OR_FORMAT", "HTTP 406 Not Acceptable (Accept/Content-Type media negotiation mismatch or disabled endpoint)."
        if status_code == 400:
            if "retention" in low or "expired" in low or "range" in low:
                return "RETENTION_LIMITATION", "HTTP 400 query window outside retention or invalid range."
            return "INVALID_QUERY_OR_FORMAT", "HTTP 400 Bad Request (missing/invalid query parameter or schema)."
        if status_code == 405:
            return "UNSUPPORTED_API", "HTTP 405 Method Not Allowed on this FortiSIEM version."
        if status_code == 501:
            return "UNSUPPORTED_API", "HTTP 501 Not Implemented."
        return "CONNECTIVITY_ERROR", f"HTTP {status_code}"

    async def diagnose_siem_api_capabilities(
        self,
        *,
        sample_incident_id: Optional[str] = None,
        cust_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Bounded, read-only FortiSIEM API capability diagnostics across incident,
        triggering-event (sync + async), eventQuery (v1 + v2), organization/domain,
        CMDB, watchlist, lookup-table, group, and rule endpoints.
        """
        self.sync_runtime_settings()
        cfg = self.get_config()
        base_url = str(settings.FORTISIEM_HOST or "").strip().rstrip("/")
        if not base_url:
            return {"configured": False, "error": "FORTISIEM_HOST is not configured.", "capability_matrix": []}

        auth = (
            (settings.FORTISIEM_USERNAME, settings.FORTISIEM_PASSWORD)
            if (settings.FORTISIEM_USERNAME and settings.FORTISIEM_PASSWORD)
            else None
        )
        req_timeout = min(float(settings.FORTISIEM_TIMEOUT or 15.0), 12.0)
        matrix: List[Dict[str, Any]] = []
        now_ms = int(time.time() * 1000)
        past_ms = now_ms - (30 * 86400 * 1000)

        live_inc_id = str(sample_incident_id or "").strip() or None
        live_cust_id = str(cust_id or "").strip() or ""
        win_from = now_ms - (3600 * 1000)
        win_to = now_ms
        live_inc_meta: Dict[str, Any] = {}

        async with httpx.AsyncClient(verify=bool(settings.FORTISIEM_VERIFY_SSL), timeout=req_timeout) as client:
            try:
                r_inc = await client.get(
                    f"{base_url}/phoenix/rest/pub/incident",
                    params={"timeFrom": past_ms, "timeTo": now_ms, "size": 5},
                    auth=auth,
                    headers={"Accept": "application/json"},
                )
                txt = re.sub(r"<[^>]+>", " ", r_inc.text or "").strip()
                items = []
                if r_inc.status_code == 200:
                    j = r_inc.json()
                    items = j.get("data", []) if isinstance(j, dict) else (j if isinstance(j, list) else [])
                    if items and isinstance(items[0], dict):
                        live_inc_meta = items[0]
                        if not live_inc_id:
                            live_inc_id = str(live_inc_meta.get("incidentId") or live_inc_meta.get("id") or "").strip() or None
                        if not live_cust_id:
                            live_cust_id = str(live_inc_meta.get("custId") or "").strip()
                        fs = live_inc_meta.get("incidentFirstSeen")
                        ls = live_inc_meta.get("incidentLastSeen") or fs
                        if fs is not None:
                            fs_i = int(fs)
                            win_from = (fs_i * 1000 if fs_i < 10_000_000_000 else fs_i) - 60_000
                        if ls is not None:
                            ls_i = int(ls)
                            win_to = (ls_i * 1000 if ls_i < 10_000_000_000 else ls_i) + 60_000
                rc, detail = self._classify_capability_probe(r_inc.status_code, txt, parsed_count=len(items) if r_inc.status_code == 200 else None)
                matrix.append({
                    "capability": "incident_list",
                    "endpoint": "/phoenix/rest/pub/incident",
                    "method": "GET",
                    "accept": "application/json",
                    "status_code": r_inc.status_code,
                    "root_cause": rc,
                    "resolution": detail,
                    "body_preview": txt[:180],
                })
            except Exception as exc:
                matrix.append({
                    "capability": "incident_list",
                    "endpoint": "/phoenix/rest/pub/incident",
                    "method": "GET",
                    "status_code": None,
                    "root_cause": "CONNECTIVITY_ERROR",
                    "resolution": str(exc)[:180],
                })

            test_iid = live_inc_id or "13960"
            probe_specs: List[Dict[str, Any]] = [
                {
                    "capability": "incident_post_filter",
                    "method": "POST",
                    "path": "/phoenix/rest/pub/incident",
                    "json": {"filters": {"incidentId": [int(test_iid) if test_iid.isdigit() else test_iid]}, "start": 0, "size": 5},
                    "headers": {"Content-Type": "application/json", "Accept": "application/json"},
                },
                {
                    "capability": "incident_detail_legacy",
                    "method": "GET",
                    "path": "/phoenix/rest/incident/incidentDetail",
                    "params": {"incidentId": test_iid},
                    "headers": {"Accept": "application/xml, application/json"},
                },
                {
                    "capability": "triggering_events_async_pub_start",
                    "method": "GET",
                    "path": "/phoenix/rest/pub/incident/triggeringEvents/start",
                    "params": {"incidentId": test_iid, "timeFrom": win_from, "timeTo": win_to, **({"custId": live_cust_id} if live_cust_id else {})},
                    "headers": {"Accept": "application/json, text/plain, */*"},
                },
                {
                    "capability": "triggering_events_async_start",
                    "method": "GET",
                    "path": "/phoenix/rest/incident/triggeringEvents/start",
                    "params": {"incidentId": test_iid, "timeFrom": win_from, "timeTo": win_to},
                    "headers": {"Accept": "application/json, text/plain, */*"},
                },
                {
                    "capability": "triggering_events_sync_pub_with_window",
                    "method": "GET",
                    "path": "/phoenix/rest/pub/incident/triggeringEvents",
                    "params": {"incidentId": test_iid, "timeFrom": win_from, "timeTo": win_to, **({"custId": live_cust_id} if live_cust_id else {})},
                    "headers": {"Accept": "application/json"},
                },
                {
                    "capability": "triggering_events_sync_pub_paged",
                    "method": "GET",
                    "path": "/phoenix/rest/pub/incident/triggeringEvents",
                    "params": {"incidentId": test_iid, "start": 0, "size": 50},
                    "headers": {"Accept": "application/json"},
                },
                {
                    "capability": "triggering_events_sync_legacy",
                    "method": "GET",
                    "path": "/phoenix/rest/incident/triggeringEvents",
                    "params": {"incidentId": test_iid},
                    "headers": {"Accept": "application/json, application/xml"},
                },
                {
                    "capability": "organization_list_v7",
                    "method": "GET",
                    "path": "/phoenix/rest/organization/list",
                    "headers": {"Accept": "application/json"},
                },
                {
                    "capability": "organization_domain_xml",
                    "method": "GET",
                    "path": "/phoenix/rest/config/Domain",
                    "headers": {"Accept": "application/xml"},
                },
                {
                    "capability": "organization_domain_any",
                    "method": "GET",
                    "path": "/phoenix/rest/config/Domain",
                    "headers": {"Accept": "*/*"},
                },
                {
                    "capability": "cmdb_devices",
                    "method": "GET",
                    "path": "/phoenix/rest/cmdbDeviceInfo/devices",
                    "headers": {"Accept": "application/xml, application/json"},
                },
                {
                    "capability": "cmdb_query_schema",
                    "method": "GET",
                    "path": "/phoenix/rest/query/cmdb/schema",
                    "headers": {"Accept": "application/json, application/xml"},
                },
                {
                    "capability": "watchlist_json",
                    "method": "GET",
                    "path": "/phoenix/rest/watchlist/all",
                    "headers": {"Accept": "application/json"},
                },
                {
                    "capability": "watchlist_xml",
                    "method": "GET",
                    "path": "/phoenix/rest/watchlist/all",
                    "headers": {"Accept": "application/xml"},
                },
                {
                    "capability": "lookup_table_pub",
                    "method": "GET",
                    "path": "/phoenix/rest/pub/lookupTable",
                    "headers": {"Accept": "application/json"},
                },
                {
                    "capability": "named_value_json",
                    "method": "GET",
                    "path": "/phoenix/rest/namedValue/all",
                    "headers": {"Accept": "application/json"},
                },
                {
                    "capability": "rule_pub_json",
                    "method": "GET",
                    "path": "/phoenix/rest/pub/rule",
                    "headers": {"Accept": "application/json"},
                },
                {
                    "capability": "group_pub",
                    "method": "GET",
                    "path": "/phoenix/rest/pub/group",
                    "headers": {"Accept": "application/xml, application/json"},
                },
                {
                    "capability": "h5_lists",
                    "method": "GET",
                    "path": "/phoenix/rest/h5/lists",
                    "headers": {"Accept": "application/json"},
                },
            ]

            for spec in probe_specs:
                try:
                    res = await client.request(
                        spec["method"],
                        f"{base_url}{spec['path']}",
                        params=spec.get("params"),
                        json=spec.get("json"),
                        auth=auth,
                        headers=spec.get("headers"),
                    )
                    body_clean = re.sub(r"<[^>]+>", " ", res.text or "").strip()
                    rc, detail = self._classify_capability_probe(res.status_code, body_clean)
                    matrix.append({
                        "capability": spec["capability"],
                        "endpoint": spec["path"],
                        "method": spec["method"],
                        "accept": (spec.get("headers") or {}).get("Accept"),
                        "status_code": res.status_code,
                        "content_type": res.headers.get("content-type", ""),
                        "bytes": len(res.content or b""),
                        "root_cause": rc,
                        "resolution": detail,
                        "body_preview": body_clean[:180],
                    })
                except Exception as exc:
                    matrix.append({
                        "capability": spec["capability"],
                        "endpoint": spec["path"],
                        "method": spec["method"],
                        "status_code": None,
                        "root_cause": "CONNECTIVITY_ERROR",
                        "resolution": str(exc)[:180],
                    })

            eq_xml = (
                f'<Reports><Report id="diag_evt" group="event"><Name>Diag</Name>'
                f'<SelectClause><AttrList>eventId,eventType,phRecvTime</AttrList></SelectClause>'
                f'<ReportInterval><Window unit="Epoch" val="{int(win_from // 1000)},{int(win_to // 1000)}"/></ReportInterval>'
                f'<PatternClause><SubPattern displayName="events" name="events"><SingleEvtConstr>eventSeverity &gt;= 0</SingleEvtConstr></SubPattern></PatternClause>'
                f'<PageSize>5</PageSize></Report></Reports>'
            )
            for cap_name, ep_path, hdrs in (
                ("event_query_v1_xml", "/phoenix/rest/query/eventQuery", {"Content-Type": "text/xml", "Accept": "application/xml, text/plain"}),
                ("event_query_v2_pub", "/phoenix/rest/pub/v2/query/eventQuery", {"Content-Type": "application/xml", "Accept": "application/json, application/xml"}),
            ):
                try:
                    res = await client.post(f"{base_url}{ep_path}", content=eq_xml, auth=auth, headers=hdrs)
                    body_clean = re.sub(r"<[^>]+>", " ", res.text or "").strip()
                    rc, detail = self._classify_capability_probe(res.status_code, body_clean)
                    matrix.append({
                        "capability": cap_name,
                        "endpoint": ep_path,
                        "method": "POST",
                        "accept": hdrs.get("Accept"),
                        "status_code": res.status_code,
                        "content_type": res.headers.get("content-type", ""),
                        "bytes": len(res.content or b""),
                        "root_cause": rc,
                        "resolution": detail,
                        "body_preview": body_clean[:180],
                    })
                except Exception as exc:
                    matrix.append({
                        "capability": cap_name,
                        "endpoint": ep_path,
                        "method": "POST",
                        "status_code": None,
                        "root_cause": "CONNECTIVITY_ERROR",
                        "resolution": str(exc)[:180],
                    })

        return {
            "configured": True,
            "host": cfg.get("host"),
            "username": cfg.get("username"),
            "auth_mechanism": "HTTP_BASIC_MULTI_TENANT (org/username)",
            "sample_incident_id_used": live_inc_id or "13960",
            "cust_id_used": live_cust_id or "GLOBAL",
            "working_endpoints": [m["endpoint"] for m in matrix if m.get("root_cause") in ("SUPPORTED_WORKING", "GENUINE_EMPTY_TELEMETRY")],
            "capability_matrix": matrix,
        }
