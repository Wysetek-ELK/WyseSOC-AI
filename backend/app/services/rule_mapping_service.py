"""
FSI 1.0 — Automatic Incident-to-Rule Mapping & Historical Reconciliation Service.

Resolves incidents against authoritative FortiSIEM rules scoped by instance and
organization without mutating original raw logs, incident metadata, analyst ground
truth, or historical verdict artifacts.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.incident import Incident
from app.models.rule import Rule
from app.models.rule_versioning import IncidentRuleMapping, RuleVersion
from app.utils.datetime_utils import utc_now


def _incident_timestamp_utc(incident: Incident) -> Optional[datetime]:
    epoch = incident.first_seen_epoch or incident.created_at_epoch
    if epoch and epoch > 0:
        sec = epoch / 1000.0 if epoch > 10_000_000_000 else float(epoch)
        try:
            return datetime.fromtimestamp(sec, tz=timezone.utc).replace(tzinfo=None)
        except Exception:
            pass
    return incident.created_at


class RuleMappingService:
    """Automatic incident-to-rule resolution and versioned mapping reconciliation."""

    def __init__(self, db: AsyncSession):
        self.db = db

    def _compute_mapping_outcome(
        self,
        *,
        event_type: str,
        inc_org: str,
        inc_ts: Optional[datetime],
        siem_instance_id: str,
        candidates: List[Rule],
        ver_by_id: Dict[str, RuleVersion],
    ) -> Dict[str, Any]:
        """Pure resolution helper shared across single-incident and bulk reconciliation paths."""
        org_matches = [r for r in candidates if r.organization_scope == inc_org]
        global_matches = [r for r in candidates if r.organization_scope == "GLOBAL"]
        other_org_matches = [r for r in candidates if r.organization_scope not in (inc_org, "GLOBAL")]
        selected_pool = org_matches if org_matches else global_matches

        resolved_rule: Optional[Rule] = None
        resolved_ver: Optional[RuleVersion] = None
        mapping_status = "RULE_NOT_FOUND"
        hist_status = "NO_AUTHORITATIVE_RULE"
        rationale = ""
        cand_ids = [r.id for r in candidates]

        if not candidates:
            rationale = f"No rule registered for event_type '{event_type}' in instance '{siem_instance_id}'."
        elif not selected_pool and other_org_matches:
            mapping_status = "SCOPE_MISMATCH"
            rationale = (
                f"Rules for '{event_type}' exist only under other organization scopes "
                f"({sorted({r.organization_scope for r in other_org_matches})}), not '{inc_org}' or 'GLOBAL'."
            )
        elif len(selected_pool) > 1:
            mapping_status = "AMBIGUOUS_MATCH"
            rationale = f"Multiple ({len(selected_pool)}) rules matched '{event_type}' in scope; manual disambiguation required."
        else:
            resolved_rule = selected_pool[0]
            if resolved_rule.current_version_id:
                resolved_ver = ver_by_id.get(resolved_rule.current_version_id)

            if resolved_ver is not None:
                if resolved_ver.verified_effective_timestamp and inc_ts and inc_ts >= resolved_ver.verified_effective_timestamp:
                    hist_status = "VERIFIED_EFFECTIVE"
                    base_status = "AUTHORITATIVE_VERSION_VERIFIED"
                elif inc_ts and resolved_ver.import_timestamp and inc_ts >= resolved_ver.import_timestamp:
                    hist_status = "VERIFIED_EFFECTIVE"
                    base_status = "EXACT_MATCH"
                else:
                    hist_status = "HISTORICAL_RULE_VERSION_UNVERIFIED"
                    base_status = "HISTORICAL_VERSION_UNVERIFIED"

                if resolved_rule.dependency_status == "UNRESOLVED_DEPENDENCIES" or resolved_ver.parse_status == "DEPENDENCY_REQUIRED":
                    mapping_status = "DEPENDENCY_REQUIRED"
                    rationale = (
                        f"Matched authoritative rule v{resolved_ver.version_number} ({base_status}), "
                        f"but unresolved external dependencies exist."
                    )
                else:
                    mapping_status = base_status
                    rationale = (
                        f"Resolved authoritative XML rule '{resolved_rule.event_type}' "
                        f"v{resolved_ver.version_number} ({hist_status})."
                    )
            else:
                is_metadata_only = (
                    resolved_rule.source_type in ("METADATA_ONLY", "AUTO_SYNCED_FROM_INCIDENT", "UNKNOWN")
                    and not (resolved_rule.pattern_logic or "").strip()
                )
                if is_metadata_only:
                    mapping_status = "RULE_NOT_FOUND"
                    hist_status = "NO_AUTHORITATIVE_RULE"
                    rationale = f"Only metadata-only stub exists for '{event_type}'; authoritative XML not yet imported."
                else:
                    mapping_status = "CURRENT_VERSION_ONLY"
                    hist_status = "HISTORICAL_RULE_VERSION_UNVERIFIED"
                    rationale = f"Matched legacy unversioned rule '{resolved_rule.event_type}' without immutable XML version."

        return {
            "resolved_rule": resolved_rule,
            "resolved_ver": resolved_ver,
            "mapping_status": mapping_status,
            "hist_status": hist_status,
            "rationale": rationale,
            "cand_ids": cand_ids,
        }

    async def resolve_rule_for_incident(
        self,
        incident: Incident,
        *,
        siem_instance_id: str = "default",
        organization_scope: Optional[str] = None,
        persist: bool = True,
    ) -> IncidentRuleMapping:
        event_type = str(incident.event_type or "").strip()
        inc_org = (organization_scope or incident.customer or "").strip() or "GLOBAL"

        cand_q = select(Rule).where(
            Rule.siem_instance_id == siem_instance_id,
            Rule.event_type == event_type,
        )
        candidates = (await self.db.execute(cand_q)).scalars().all()
        ver_ids = [r.current_version_id for r in candidates if r.current_version_id]
        ver_by_id: Dict[str, RuleVersion] = {}
        if ver_ids:
            vers = (await self.db.execute(select(RuleVersion).where(RuleVersion.id.in_(ver_ids)))).scalars().all()
            ver_by_id = {v.id: v for v in vers}

        outcome = self._compute_mapping_outcome(
            event_type=event_type,
            inc_org=inc_org,
            inc_ts=_incident_timestamp_utc(incident),
            siem_instance_id=siem_instance_id,
            candidates=list(candidates),
            ver_by_id=ver_by_id,
        )
        resolved_rule = outcome["resolved_rule"]
        resolved_ver = outcome["resolved_ver"]
        mapping_status = outcome["mapping_status"]
        hist_status = outcome["hist_status"]
        rationale = outcome["rationale"]
        cand_ids = outcome["cand_ids"]

        now = utc_now()
        existing_map = (
            await self.db.execute(
                select(IncidentRuleMapping).where(IncidentRuleMapping.incident_db_id == incident.id)
            )
        ).scalar_one_or_none()

        if existing_map:
            existing_map.siem_instance_id = siem_instance_id
            existing_map.organization_scope = inc_org
            existing_map.incident_event_type = event_type
            existing_map.resolved_rule_db_id = resolved_rule.id if resolved_rule else None
            existing_map.resolved_rule_version_id = resolved_ver.id if resolved_ver else None
            existing_map.resolved_rule_version_number = resolved_ver.version_number if resolved_ver else None
            existing_map.mapping_status = mapping_status
            existing_map.historical_version_status = hist_status
            existing_map.mapping_rationale = rationale
            existing_map.candidate_rule_ids_json = cand_ids
            existing_map.updated_at = now
            mapping = existing_map
        else:
            mapping = IncidentRuleMapping(
                incident_db_id=incident.id,
                fortisiem_incident_id=incident.incident_id,
                siem_instance_id=siem_instance_id,
                organization_scope=inc_org,
                incident_event_type=event_type,
                resolved_rule_db_id=resolved_rule.id if resolved_rule else None,
                resolved_rule_version_id=resolved_ver.id if resolved_ver else None,
                resolved_rule_version_number=resolved_ver.version_number if resolved_ver else None,
                mapping_status=mapping_status,
                historical_version_status=hist_status,
                mapping_rationale=rationale,
                candidate_rule_ids_json=cand_ids,
                mapped_at=now,
                updated_at=now,
            )
            self.db.add(mapping)

        if resolved_rule is not None and incident.rule_id is None and mapping_status not in ("SCOPE_MISMATCH", "AMBIGUOUS_MATCH"):
            incident.rule_id = resolved_rule.id

        if persist:
            await self.db.commit()
            await self.db.refresh(mapping)
        return mapping

    async def reconcile_incidents(
        self,
        *,
        siem_instance_id: str = "default",
        organization_scope: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Reconciles existing incidents via bulk queries without loading raw_payload or altering ground truth."""
        from sqlalchemy import update

        inc_q = select(
            Incident.id,
            Incident.incident_id,
            Incident.event_type,
            Incident.customer,
            Incident.rule_id,
            Incident.first_seen_epoch,
            Incident.created_at_epoch,
            Incident.created_at,
        )
        if organization_scope and organization_scope != "GLOBAL":
            inc_q = inc_q.where(Incident.customer == organization_scope)
        inc_rows = (await self.db.execute(inc_q)).all()

        cand_rules = (
            await self.db.execute(select(Rule).where(Rule.siem_instance_id == siem_instance_id))
        ).scalars().all()
        rules_by_et: Dict[str, List[Rule]] = {}
        ver_ids: List[str] = []
        for r in cand_rules:
            et_key = str(r.event_type or "").strip()
            rules_by_et.setdefault(et_key, []).append(r)
            if r.current_version_id:
                ver_ids.append(r.current_version_id)

        ver_by_id: Dict[str, RuleVersion] = {}
        if ver_ids:
            vers = (await self.db.execute(select(RuleVersion).where(RuleVersion.id.in_(ver_ids)))).scalars().all()
            ver_by_id = {v.id: v for v in vers}

        existing_maps = (await self.db.execute(select(IncidentRuleMapping))).scalars().all()
        map_by_inc = {m.incident_db_id: m for m in existing_maps}

        now = utc_now()
        status_counts: Dict[str, int] = {}
        hist_counts: Dict[str, int] = {}
        new_mappings: List[IncidentRuleMapping] = []
        rule_id_backfills: Dict[str, List[str]] = {}

        for row in inc_rows:
            inc_id, fid, ev_type_raw, cust, cur_rule_id, fs_ep, cr_ep, cr_dt = row
            event_type = str(ev_type_raw or "").strip()
            inc_org = (organization_scope or cust or "").strip() or "GLOBAL"
            inc_ts = None
            epoch = fs_ep or cr_ep
            if epoch and epoch > 0:
                sec = epoch / 1000.0 if epoch > 10_000_000_000 else float(epoch)
                try:
                    inc_ts = datetime.fromtimestamp(sec, tz=timezone.utc).replace(tzinfo=None)
                except Exception:
                    inc_ts = cr_dt
            else:
                inc_ts = cr_dt

            outcome = self._compute_mapping_outcome(
                event_type=event_type,
                inc_org=inc_org,
                inc_ts=inc_ts,
                siem_instance_id=siem_instance_id,
                candidates=rules_by_et.get(event_type, []),
                ver_by_id=ver_by_id,
            )
            resolved_rule = outcome["resolved_rule"]
            resolved_ver = outcome["resolved_ver"]
            mapping_status = outcome["mapping_status"]
            hist_status = outcome["hist_status"]
            rationale = outcome["rationale"]
            cand_ids = outcome["cand_ids"]

            status_counts[mapping_status] = status_counts.get(mapping_status, 0) + 1
            hist_counts[hist_status] = hist_counts.get(hist_status, 0) + 1

            existing_map = map_by_inc.get(inc_id)
            if existing_map:
                existing_map.siem_instance_id = siem_instance_id
                existing_map.organization_scope = inc_org
                existing_map.incident_event_type = event_type
                existing_map.resolved_rule_db_id = resolved_rule.id if resolved_rule else None
                existing_map.resolved_rule_version_id = resolved_ver.id if resolved_ver else None
                existing_map.resolved_rule_version_number = resolved_ver.version_number if resolved_ver else None
                existing_map.mapping_status = mapping_status
                existing_map.historical_version_status = hist_status
                existing_map.mapping_rationale = rationale
                existing_map.candidate_rule_ids_json = cand_ids
                existing_map.updated_at = now
            else:
                new_mappings.append(
                    IncidentRuleMapping(
                        incident_db_id=inc_id,
                        fortisiem_incident_id=fid,
                        siem_instance_id=siem_instance_id,
                        organization_scope=inc_org,
                        incident_event_type=event_type,
                        resolved_rule_db_id=resolved_rule.id if resolved_rule else None,
                        resolved_rule_version_id=resolved_ver.id if resolved_ver else None,
                        resolved_rule_version_number=resolved_ver.version_number if resolved_ver else None,
                        mapping_status=mapping_status,
                        historical_version_status=hist_status,
                        mapping_rationale=rationale,
                        candidate_rule_ids_json=cand_ids,
                        mapped_at=now,
                        updated_at=now,
                    )
                )

            if resolved_rule is not None and cur_rule_id is None and mapping_status not in ("SCOPE_MISMATCH", "AMBIGUOUS_MATCH"):
                rule_id_backfills.setdefault(resolved_rule.id, []).append(inc_id)

        if new_mappings:
            self.db.add_all(new_mappings)
        for target_rule_id, inc_ids in rule_id_backfills.items():
            for i in range(0, len(inc_ids), 500):
                chunk = inc_ids[i : i + 500]
                await self.db.execute(
                    update(Incident)
                    .where(Incident.id.in_(chunk), Incident.rule_id.is_(None))
                    .values(rule_id=target_rule_id)
                )

        await self.db.commit()
        coverage = await self.get_coverage_metrics()
        return {
            "reconciled_incidents": len(inc_rows),
            "mapping_status_breakdown": status_counts,
            "historical_version_breakdown": hist_counts,
            "coverage": coverage,
        }

    async def get_coverage_metrics(self) -> Dict[str, Any]:
        """Computes explicit numerator/denominator coverage metrics across all incidents using lightweight columns."""
        inc_rows = (await self.db.execute(select(Incident.id, Incident.rule_id))).all()
        map_rows = (
            await self.db.execute(
                select(
                    IncidentRuleMapping.incident_db_id,
                    IncidentRuleMapping.resolved_rule_db_id,
                    IncidentRuleMapping.mapping_status,
                    IncidentRuleMapping.historical_version_status,
                )
            )
        ).all()
        rule_rows = (
            await self.db.execute(
                select(Rule.id, Rule.source_type, Rule.parse_status, Rule.dependency_status)
            )
        ).all()

        map_by_inc = {r[0]: r for r in map_rows}
        rule_by_id = {r[0]: r for r in rule_rows}

        total_inc = len(inc_rows)
        mapped_inc = 0
        auth_identity_inc = 0
        verified_ver_inc = 0
        executable_inc = 0
        dep_complete_inc = 0
        hist_verified_inc = 0

        for inc_id, inc_rule_id in inc_rows:
            m = map_by_inc.get(inc_id)
            m_rule_id = m[1] if m else None
            m_status = m[2] if m else None
            m_hist = m[3] if m else None
            r = rule_by_id.get(m_rule_id) if m_rule_id else rule_by_id.get(inc_rule_id or "")

            if m and m_rule_id and m_status not in ("RULE_NOT_FOUND", "SCOPE_MISMATCH", "AMBIGUOUS_MATCH"):
                mapped_inc += 1
            elif not m and r is not None:
                mapped_inc += 1

            if r:
                _, src_type, p_status, d_status = r
                if src_type == "AUTHORITATIVE_XML":
                    auth_identity_inc += 1
                if p_status == "EXECUTABLE":
                    executable_inc += 1
                if d_status in ("NONE_REQUIRED", "RESOLVED"):
                    dep_complete_inc += 1
            if m_status in ("EXACT_MATCH", "AUTHORITATIVE_VERSION_VERIFIED"):
                verified_ver_inc += 1
            if m_hist == "VERIFIED_EFFECTIVE":
                hist_verified_inc += 1

        def _pct(num: int, den: int) -> float:
            return round((num / den) * 100.0, 2) if den > 0 else 0.0

        return {
            "total_incidents": total_inc,
            "total_incident_mapping": {"numerator": mapped_inc, "denominator": total_inc, "pct": _pct(mapped_inc, total_inc)},
            "authoritative_rule_identity": {"numerator": auth_identity_inc, "denominator": total_inc, "pct": _pct(auth_identity_inc, total_inc)},
            "verified_rule_version": {"numerator": verified_ver_inc, "denominator": total_inc, "pct": _pct(verified_ver_inc, total_inc)},
            "executable_rule_coverage": {"numerator": executable_inc, "denominator": total_inc, "pct": _pct(executable_inc, total_inc)},
            "dependency_complete": {"numerator": dep_complete_inc, "denominator": total_inc, "pct": _pct(dep_complete_inc, total_inc)},
            "historical_version_verified": {"numerator": hist_verified_inc, "denominator": total_inc, "pct": _pct(hist_verified_inc, total_inc)},
        }
