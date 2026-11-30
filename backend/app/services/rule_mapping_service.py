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

        # Query all candidate rules matching exact event_type (never fuzzy name similarity!)
        cand_q = select(Rule).where(
            Rule.siem_instance_id == siem_instance_id,
            Rule.event_type == event_type,
        )
        candidates = (await self.db.execute(cand_q)).scalars().all()

        # Check org-specific match first, then GLOBAL fallback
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
            mapping_status = "RULE_NOT_FOUND"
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
                resolved_ver = (
                    await self.db.execute(select(RuleVersion).where(RuleVersion.id == resolved_rule.current_version_id))
                ).scalar_one_or_none()

            if resolved_ver is not None:
                inc_ts = _incident_timestamp_utc(incident)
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

        # Link Incident.rule_id ONLY if currently NULL (never touch raw_payload, events, ground_truth, or ai_verdict)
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
        """Reconciles existing incidents without altering raw evidence, ground truth, or historical verdicts."""
        q = select(Incident)
        if organization_scope and organization_scope != "GLOBAL":
            q = q.where(Incident.customer == organization_scope)
        incidents = (await self.db.execute(q)).scalars().all()

        status_counts: Dict[str, int] = {}
        hist_counts: Dict[str, int] = {}
        for inc in incidents:
            m = await self.resolve_rule_for_incident(
                inc,
                siem_instance_id=siem_instance_id,
                organization_scope=organization_scope,
                persist=False,
            )
            status_counts[m.mapping_status] = status_counts.get(m.mapping_status, 0) + 1
            hist_counts[m.historical_version_status] = hist_counts.get(m.historical_version_status, 0) + 1

        await self.db.commit()
        coverage = await self.get_coverage_metrics()
        return {
            "reconciled_incidents": len(incidents),
            "mapping_status_breakdown": status_counts,
            "historical_version_breakdown": hist_counts,
            "coverage": coverage,
        }

    async def get_coverage_metrics(self) -> Dict[str, Any]:
        """Computes explicit numerator/denominator coverage metrics across all incidents."""
        incidents = (await self.db.execute(select(Incident))).scalars().all()
        mappings = (await self.db.execute(select(IncidentRuleMapping))).scalars().all()
        rules = (await self.db.execute(select(Rule))).scalars().all()

        map_by_inc = {m.incident_db_id: m for m in mappings}
        rule_by_id = {r.id: r for r in rules}

        total_inc = len(incidents)
        mapped_inc = 0
        auth_identity_inc = 0
        verified_ver_inc = 0
        executable_inc = 0
        dep_complete_inc = 0
        hist_verified_inc = 0

        for inc in incidents:
            m = map_by_inc.get(inc.id)
            r = rule_by_id.get(m.resolved_rule_db_id) if (m and m.resolved_rule_db_id) else rule_by_id.get(inc.rule_id or "")
            if m and m.resolved_rule_db_id and m.mapping_status not in ("RULE_NOT_FOUND", "SCOPE_MISMATCH", "AMBIGUOUS_MATCH"):
                mapped_inc += 1
            elif not m and r is not None:
                mapped_inc += 1

            if r and r.source_type == "AUTHORITATIVE_XML":
                auth_identity_inc += 1
            if m and m.mapping_status in ("EXACT_MATCH", "AUTHORITATIVE_VERSION_VERIFIED"):
                verified_ver_inc += 1
            if r and r.parse_status == "EXECUTABLE":
                executable_inc += 1
            if r and r.dependency_status in ("NONE_REQUIRED", "RESOLVED"):
                dep_complete_inc += 1
            if m and m.historical_version_status == "VERIFIED_EFFECTIVE":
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
