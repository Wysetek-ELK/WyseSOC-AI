"""
AIS 4.2d — Centralized Manual Action Center Service.

Consolidates all unresolved human decisions across:
  1. RULE_CONTRACT_CERTIFICATION
  2. ORGANIZATIONAL_AUTHORIZATION
  3. FORTISIEM_DEPENDENCY_GAP
  4. UNSUPPORTED_RULE_SEMANTICS
  5. GROUND_TRUTH_CONFLICT
  6. MISSING_AUTHORITATIVE_EVIDENCE
  7. DEPLOYMENT_APPROVAL

Enforces:
- Strict tenant isolation (never leaks tenant-specific actions across customers).
- Deduplication via (customer, dedup_key).
- Automatic resolution (AUTO_RESOLVED) of machine-verifiable actions once authoritative DB
  evidence resolves them.
- Never repeatedly requests completed approvals unless a new material drift/staleness occurs.
"""

from __future__ import annotations

import hashlib
import ipaddress
import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.ais32_intelligence import (
    ManualActionItem,
    OrganizationalContextRecord,
    RuleContractRecord,
)
from app.models.analyst_feedback import (
    AnalystReviewAdjudication,
    AnalystVerdictReview,
    BenchmarkCohort,
    BenchmarkCohortItem,
)
from app.models.audit import AuditLog
from app.models.four_agent import EvidencePreservationSnapshot, FourAgentInvestigationTrace
from app.models.incident import Incident
from app.models.pilot import PilotConfiguration
from app.models.rule import Rule
from app.models.rule_versioning import RuleDependency
from app.services.cache_service import CacheService
from app.services.organizational_context_service import OrganizationalContextService
from app.services.tenant_scope import effective_tenant_scope, enforce_customer_access, is_platform_admin
from app.utils.datetime_utils import to_naive_utc, utc_now


ACTION_CATEGORIES = (
    "RULE_CONTRACT_CERTIFICATION",
    "ORGANIZATIONAL_AUTHORIZATION",
    "FORTISIEM_DEPENDENCY_GAP",
    "UNSUPPORTED_RULE_SEMANTICS",
    "GROUND_TRUTH_CONFLICT",
    "MISSING_AUTHORITATIVE_EVIDENCE",
    "DEPLOYMENT_APPROVAL",
)

_UNAVAILABLE_SOURCE_COOLDOWN: Dict[str, Dict[str, Any]] = {}
_SOURCE_COOLDOWN_SECONDS = 900


def _bound_dedup_key(dedup_key: str) -> str:
    s = str(dedup_key or "")
    if len(s) <= 128:
        return s
    h = hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]
    return f"{s[:111]}|{h}"


def _short_action_id(prefix: str, customer: str, dedup_key: str) -> str:
    bounded = _bound_dedup_key(dedup_key)
    h = hashlib.sha256(f"{customer}|{bounded}".encode("utf-8")).hexdigest()[:8].upper()
    return f"MA-{prefix}-{h}"


def preserve_reopen_audit_history(
    audit_history: Optional[List[Dict[str, Any]]],
    limit: int = 30,
) -> List[Dict[str, Any]]:
    """
    Truncates inline audit_history_json to `limit` recent entries while NEVER evicting
    historical REOPENED_APPROVED_BY_ADMIN markers.
    """
    entries = [ev for ev in (audit_history or []) if isinstance(ev, dict)]
    if len(entries) <= limit:
        return entries
    reopen_indices = [
        idx for idx, ev in enumerate(entries)
        if str(ev.get("event") or "").upper() == "REOPENED_APPROVED_BY_ADMIN"
    ]
    if not reopen_indices:
        return entries[-limit:]
    keep_set = set(reopen_indices)
    tail_slots = max(0, limit - len(keep_set))
    if tail_slots > 0:
        non_reopen_indices = [idx for idx in range(len(entries)) if idx not in keep_set]
        keep_set.update(non_reopen_indices[-tail_slots:])
    return [entries[idx] for idx in sorted(keep_set)]


def _last_reopen_timestamp(
    audit_history: Optional[List[Dict[str, Any]]],
    metadata: Optional[Dict[str, Any]] = None,
) -> Optional[datetime]:
    """Returns latest admin-reopen timestamp from audit history or durable metadata backup."""
    latest: Optional[datetime] = None
    for ev in audit_history or []:
        if not isinstance(ev, dict):
            continue
        if str(ev.get("event") or "").upper() == "REOPENED_APPROVED_BY_ADMIN":
            ts = ev.get("timestamp")
            if ts:
                try:
                    dt = to_naive_utc(datetime.fromisoformat(str(ts).replace("Z", "+00:00")))
                    if dt and (latest is None or dt > latest):
                        latest = dt
                except ValueError:
                    continue
    if isinstance(metadata, dict) and metadata.get("reopened_approved_by_admin_at"):
        try:
            dt_meta = to_naive_utc(
                datetime.fromisoformat(str(metadata["reopened_approved_by_admin_at"]).replace("Z", "+00:00"))
            )
            if dt_meta and (latest is None or dt_meta > latest):
                latest = dt_meta
        except ValueError:
            pass
    return latest


def _action_permission_profile(category: str, meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Separates deployment & security approvals from operational intelligence actions."""
    cat_u = str(category or "").upper().strip()
    m = meta if isinstance(meta, dict) else {}
    if cat_u == "DEPLOYMENT_APPROVAL":
        return {
            "approval_domain": "DEPLOYMENT_AND_SECURITY",
            "separate_permission_required": True,
            "required_role": "Administrator / SuperAdmin",
            "batch_eligible": False,
            "requires_explicit_confirmation": True,
        }
    batch_ok = False
    if cat_u == "RULE_CONTRACT_CERTIFICATION":
        batch_ok = bool(m.get("batch_eligible"))
    elif cat_u == "ORGANIZATIONAL_AUTHORIZATION":
        batch_ok = bool(m.get("record_ids")) or bool(m.get("observed_entities"))
    return {
        "approval_domain": "OPERATIONAL_INTELLIGENCE",
        "separate_permission_required": False,
        "required_role": "Administrator / SOC Lead",
        "batch_eligible": batch_ok,
        "requires_explicit_confirmation": cat_u == "ORGANIZATIONAL_AUTHORIZATION",
    }


def _build_guided_org_workflow(
    row: ManualActionItem,
    meta: Dict[str, Any],
    *,
    inventory_count: int = 0,
) -> Dict[str, Any]:
    """Builds guided Administrator resolution details for ORGANIZATIONAL_AUTHORIZATION items."""
    ctype = str(meta.get("context_type") or "CUSTOMER_EXCEPTION").upper().strip()
    obs_entities = [str(e).strip() for e in (meta.get("observed_entities") or []) if str(e).strip()]
    ent_status = dict(meta.get("observed_entities_status") or {})
    aff_rules = [str(r).strip() for r in (row.affected_rules_json or []) if str(r).strip()]
    aff_incs = [str(i).strip() for i in (row.affected_incidents_json or []) if str(i).strip()]
    scope_str = str(meta.get("activity_scope") or (",".join(aff_rules) if aff_rules else "TENANT_WIDE"))
    has_pending_recs = bool(meta.get("record_ids"))
    return {
        "missing_authorization_evidence": (
            f"Pending {ctype} record(s) require authoritative evidence verification and UTC validity confirmation."
            if has_pending_recs
            else f"No provenance-verified EXPLICIT_AUTHORIZATION covers {ctype} for tenant '{row.customer}' ({len(obs_entities)} observed entity(ies))."
        ),
        "target_entity_activity_tenant": {
            "tenant": row.customer,
            "context_type": ctype,
            "activity_scope": scope_str,
            "observed_entities": obs_entities,
            "observed_entities_status": ent_status,
        },
        "required_authoritative_evidence": {
            "accepted_evidence_types": [
                "ITSM_CHANGE_TICKET",
                "SCANNER_REGISTER",
                "CMDB_OWNER_RECORD",
                "SIGNED_POLICY_EXCEPTION",
            ],
            "requires_attestation": True,
            "requires_validity_period": True,
            "auto_authorization_blocked": True,
            "inventory_records_present": int(meta.get("reconciled_inventory_count") or inventory_count),
            "inventory_grants_authorization": False,
        },
        "related_incidents": aff_incs,
        "related_rules": aff_rules,
        "recommended_next_action": (
            "Review pending authorization record(s), verify ITSM/scanner/CMDB proof, set UTC validity, and confirm attestation."
            if has_pending_recs
            else "Run read-only Automated Evidence Recovery first, then verify entity authorization with ITSM/CMDB evidence or request evidence."
        ),
        "authorization_scope": {
            "allowed_rules": aff_rules,
            "allowed_targets": list(meta.get("allowed_targets") or []),
            "allowed_ports": list(meta.get("allowed_ports") or []),
            "valid_until_required": True,
        },
    }


class ManualActionCenterService:
    """Centralized, tenant-isolated, auto-reconciling Manual Action Center."""

    @classmethod
    async def reconcile_actions(
        cls,
        db: AsyncSession,
        *,
        actor_username: str = "system_reconciler",
        persist: bool = True,
    ) -> Dict[str, Any]:
        """
        Scans authoritative database state across all 7 manual decision domains,
        upserts deduplicated actions, and automatically transitions resolved items
        to AUTO_RESOLVED without fabricating approvals.
        """
        now = utc_now()
        now_iso = now.isoformat()
        candidates: List[Dict[str, Any]] = []

        # Map total incident count for coverage impact context
        all_incidents = (
            await db.execute(
                select(Incident.id, Incident.incident_id, Incident.customer, Incident.event_type, Incident.rule_id)
            )
        ).all()
        inc_by_rule_key: Dict[str, List[str]] = defaultdict(list)
        inc_by_cust_rule: Dict[tuple[str, str], List[str]] = defaultdict(list)
        for inc_db_id, fid, cust, ev_t, r_db_id in all_incidents:
            cust_s = str(cust or "DEFAULT").strip() or "DEFAULT"
            if ev_t:
                inc_by_rule_key[str(ev_t)].append(str(fid))
                inc_by_cust_rule[(cust_s, str(ev_t))].append(str(fid))
            if r_db_id:
                inc_by_rule_key[str(r_db_id)].append(str(fid))

        # 1. RULE_CONTRACT_CERTIFICATION & 4. UNSUPPORTED_RULE_SEMANTICS
        contract_rows = (
            await db.execute(
                select(Rule, RuleContractRecord).join(
                    RuleContractRecord,
                    (RuleContractRecord.rule_db_id == Rule.id) & (RuleContractRecord.is_active.is_(True)),
                )
            )
        ).all()
        rule_inc_counts: Dict[str, int] = {
            r.rule_id: int(rec.incident_count or 0) for r, rec in contract_rows if r.rule_id
        }

        cert_groups: Dict[tuple[str, str], List[tuple[Rule, RuleContractRecord]]] = defaultdict(list)
        unsup_groups: Dict[tuple[str, str], List[tuple[Rule, RuleContractRecord]]] = defaultdict(list)
        for rule, rec in contract_rows:
            lstate = str(rec.lifecycle_state or rec.approval_state or "PROVISIONAL").upper()
            if str(rec.approval_state).upper() in ("APPROVED", "CERTIFIED"):
                lstate = "CERTIFIED"
            if lstate == "CERTIFIED":
                continue
            cust_scope = str(getattr(rule, "organization_scope", None) or "GLOBAL").strip() or "GLOBAL"
            vsum = rec.verification_summary_json or {}
            sem_arch = str(vsum.get("semantic_archetype") or rec.primary_archetype or "UNKNOWN")

            if lstate in ("HUMAN_APPROVAL_PENDING", "MACHINE_VERIFIED", "STALE"):
                gkey = rec.equivalence_group_key or f"INDIV-{rule.rule_id}"
                cert_groups[(cust_scope, gkey)].append((rule, rec))
            elif lstate == "BLOCKED":
                blockers = sorted(str(b) for b in (vsum.get("blockers") or ["BLOCKED"]))
                primary_b = blockers[0].split(":")[0] if blockers else "UNSUPPORTED"
                if primary_b != "UNRESOLVED_DEPENDENCIES":
                    unsup_groups[(cust_scope, f"{sem_arch}:{primary_b}")].append((rule, rec))

        for (cust_scope, gkey), pairs in cert_groups.items():
            rules_list = [r.rule_id for r, _ in pairs]
            inc_impact = sum(int(rec.incident_count or 0) for _, rec in pairs)
            prio = min((rec.priority_tier or "P3" for _, rec in pairs), key=lambda p: {"P0": 0, "P1": 1, "P2": 2, "P3": 3}.get(p, 9))
            any_stale = any((rec.lifecycle_state == "STALE" or rec.stale_reason) for _, rec in pairs)
            batch_ok = all(bool(rec.batch_eligible) for _, rec in pairs) and not any_stale
            aff_incs: List[str] = []
            for r, _ in pairs[:15]:
                aff_incs.extend(inc_by_rule_key.get(r.rule_id, [])[:5])
            dedup = f"CERT:{gkey}"
            candidates.append({
                "action_id": _short_action_id("CERT", cust_scope, dedup),
                "category": "RULE_CONTRACT_CERTIFICATION",
                "priority": prio,
                "customer": cust_scope,
                "dedup_key": dedup,
                "title": (
                    f"{'Re-certify stale' if any_stale else 'Certify'} {len(pairs)} "
                    f"{pairs[0][1].primary_archetype} contract(s) ({gkey[:24]})"
                ),
                "blocking_reason": (
                    f"Rule definition drift detected ({pairs[0][1].stale_reason})"
                    if any_stale
                    else f"{len(pairs)} technically verified contract(s) awaiting human certification"
                ),
                "required_evidence": "Authoritative FortiSIEM XML & 16-point deterministic verification audit",
                "recommended_resolution": (
                    "Review group equivalence semantics and batch-certify in Agent Intelligence Studio"
                    if batch_ok
                    else "Inspect individual rule contract verification matrix and certify/correct"
                ),
                "responsible_role": "Detection Engineer / SOC Lead",
                "navigation_path": (
                    f"/agent-intelligence-studio?tab=contracts&priority={prio}"
                    if prio == "P0"
                    else "/agent-intelligence-studio?tab=contracts"
                ),
                "affected_rules": rules_list[:50],
                "affected_incidents": sorted(set(aff_incs))[:25],
                "incident_coverage_impact": inc_impact,
                "metadata": {
                    "equivalence_group_key": gkey,
                    "batch_eligible": batch_ok,
                    "contract_count": len(pairs),
                    "contract_versions": sorted({int(rec.contract_version or 1) for _, rec in pairs}),
                    "contract_hashes": [str(rec.contract_hash or "")[:16] for _, rec in pairs[:10]],
                },
            })

        for (cust_scope, bkey), pairs in unsup_groups.items():
            rules_list = [r.rule_id for r, _ in pairs]
            inc_impact = sum(int(rec.incident_count or 0) for _, rec in pairs)
            prio = min((rec.priority_tier or "P3" for _, rec in pairs), key=lambda p: {"P0": 0, "P1": 1, "P2": 2, "P3": 3}.get(p, 9))
            aff_incs: List[str] = []
            for r, _ in pairs[:15]:
                aff_incs.extend(inc_by_rule_key.get(r.rule_id, [])[:5])
            dedup = f"UNSUP:{bkey}"
            candidates.append({
                "action_id": _short_action_id("UNSUP", cust_scope, dedup),
                "category": "UNSUPPORTED_RULE_SEMANTICS",
                "priority": prio,
                "customer": cust_scope,
                "dedup_key": dedup,
                "title": f"Resolve {len(pairs)} blocked rule(s): {bkey}",
                "blocking_reason": f"Rules blocked in deterministic verification ({bkey})",
                "required_evidence": "Authoritative FortiSIEM XML export or explicit semantic/operator mapping",
                "recommended_resolution": "Import missing authoritative FortiSIEM XML under Detection Intelligence -> XML Upload, or map rule semantics.",
                "responsible_role": "Detection Engineer",
                "navigation_path": "/detection-intelligence",
                "affected_rules": rules_list[:50],
                "affected_incidents": sorted(set(aff_incs))[:25],
                "incident_coverage_impact": inc_impact,
                "metadata": {"blocker_key": bkey, "rule_count": len(pairs)},
            })

        # 2. ORGANIZATIONAL_AUTHORIZATION:
        #    (a) Pending/unverified/expired EXPLICIT_AUTHORIZATION records (excludes the 36 VERIFIED_INVENTORY rows)
        #    (b) Uncovered cohort authorization gaps across active cohorts, deduplicated by (tenant, policy/context_type, activity_scope)
        org_rows = (await db.execute(select(OrganizationalContextRecord))).scalars().all()
        org_pending_groups: Dict[tuple[str, str], List[OrganizationalContextRecord]] = defaultdict(list)
        approved_explicit_auth: List[OrganizationalContextRecord] = []
        inventory_by_customer: Dict[str, List[str]] = defaultdict(list)

        for o in org_rows:
            auth_cls = OrganizationalContextService.classify_authorization_classification(o.context_type, o.metadata_json)
            if auth_cls == "VERIFIED_INVENTORY":
                if o.approval_status == "APPROVED":
                    inventory_by_customer[o.customer].append(o.id)
                continue  # Inventory never grants authorization or generates auth requests on its own
            is_expired = bool(o.valid_until and o.valid_until < now)
            if o.approval_status == "PENDING" or (o.approval_status == "APPROVED" and (o.verification_status != "VERIFIED" or is_expired)):
                scope_key = ",".join(sorted(str(x) for x in ((o.metadata_json or {}).get("allowed_rules") or []))) or "TENANT_WIDE"
                org_pending_groups[(o.customer, f"{o.context_type}:{scope_key}")].append(o)
            elif o.approval_status == "APPROVED" and o.verification_status == "VERIFIED" and not is_expired and OrganizationalContextService.has_verified_structured_provenance(o)[0]:
                approved_explicit_auth.append(o)

        def _entity_covered_by_record(entity_val: str, rec: OrganizationalContextRecord) -> bool:
            ent_clean = str(entity_val or "").strip()
            if not ent_clean:
                return False
            ent_l = ent_clean.lower()
            meta_r = rec.metadata_json if isinstance(rec.metadata_json, dict) else {}
            patterns: List[str] = []
            for p_raw in [
                rec.match_pattern,
                rec.context_value,
                *(meta_r.get("allowed_ips") or []),
                *(meta_r.get("allowed_hosts") or []),
                *(meta_r.get("allowed_users") or []),
            ]:
                p_str = str(p_raw or "").strip()
                if p_str:
                    patterns.append(p_str)
            try:
                ent_ip = ipaddress.ip_address(ent_clean)
            except ValueError:
                ent_ip = None
            for pat in patterns:
                if pat.lower() == ent_l:
                    return True
                if ent_ip is not None:
                    try:
                        if "/" in pat:
                            if ent_ip in ipaddress.ip_network(pat, strict=False):
                                return True
                        elif ent_ip == ipaddress.ip_address(pat):
                            return True
                    except ValueError:
                        continue
            return False

        def _record_matches_rules(rec: OrganizationalContextRecord, rules_set: Set[str]) -> bool:
            meta_r = rec.metadata_json if isinstance(rec.metadata_json, dict) else {}
            excluded = {str(x).strip() for x in (meta_r.get("excluded_rules") or []) if str(x).strip()}
            if rules_set and (rules_set & excluded):
                return False
            rec_rules = {str(x).strip() for x in (meta_r.get("allowed_rules") or []) if str(x).strip()}
            if not rec_rules and meta_r.get("rule_id"):
                rec_rules = {str(meta_r.get("rule_id")).strip()}
            return (not rec_rules) or (not rules_set) or rules_set.issubset(rec_rules)

        def _is_scope_authorized(
            cust: str,
            ctype: str,
            rules_set: Set[str],
            entities_set: Optional[Set[str]] = None,
        ) -> bool:
            ep_needed = OrganizationalContextService.classify_epistemic_category(ctype)
            matching_recs: List[OrganizationalContextRecord] = []
            for rec in approved_explicit_auth:
                if rec.customer != cust or str(rec.context_type or "").upper() != str(ctype or "").upper():
                    continue
                rec_ep = OrganizationalContextService.classify_epistemic_category(rec.context_type, rec.metadata_json, rec.source_system)
                if ep_needed == "EXPLICIT_AUTHORIZATION" and rec_ep != "EXPLICIT_AUTHORIZATION":
                    continue
                if _record_matches_rules(rec, rules_set):
                    matching_recs.append(rec)
            if not matching_recs:
                return False
            if not entities_set:
                return True
            return all(any(_entity_covered_by_record(ent, rec) for rec in matching_recs) for ent in entities_set)

        for (cust, okey), recs in org_pending_groups.items():
            ctype = recs[0].context_type
            rules_aff = sorted({
                str(r)
                for rec in recs
                for r in ((rec.metadata_json or {}).get("allowed_rules") or [])
                if str(r).strip()
            })
            pending_obs_set: Set[str] = set()
            for rec in recs:
                meta_rec = rec.metadata_json if isinstance(rec.metadata_json, dict) else {}
                for raw_ent in [
                    *(meta_rec.get("observed_entities") or []),
                    *(meta_rec.get("allowed_ips") or []),
                    *(meta_rec.get("allowed_hosts") or []),
                    rec.match_pattern,
                ]:
                    ent_s = str(raw_ent or "").strip()
                    if ent_s and ent_s != "*":
                        pending_obs_set.add(ent_s)
            pending_obs = sorted(pending_obs_set)[:20]
            incs_aff: List[str] = []
            for rec in recs:
                for iid in ((rec.metadata_json or {}).get("affected_incidents") or []):
                    incs_aff.append(str(iid))
            for r_id in rules_aff:
                incs_aff.extend(inc_by_cust_rule.get((cust, r_id), [])[:10])
            dedup = _bound_dedup_key(f"ORG:{okey}")
            candidates.append({
                "action_id": _short_action_id("ORG", cust, dedup),
                "category": "ORGANIZATIONAL_AUTHORIZATION",
                "priority": "P0" if incs_aff else "P1",
                "customer": cust,
                "dedup_key": dedup,
                "title": f"[{cust}] Approve/verify {ctype} organizational authorization ({len(recs)} record(s))",
                "blocking_reason": f"{len(recs)} {ctype} record(s) pending verification/approval or expired for tenant '{cust}'",
                "required_evidence": "CMDB owner record, approved ITSM change ticket, or authorized scanner/transfer register with validity dates",
                "recommended_resolution": "Inspect supporting ticket/evidence and Approve or Reject in Agent Intelligence Studio -> Organizational Intelligence.",
                "responsible_role": "Tenant Owner / SOC Admin",
                "navigation_path": "/agent-intelligence-studio?tab=organizational_intelligence",
                "affected_rules": rules_aff[:30],
                "affected_incidents": sorted(set(incs_aff))[:30],
                "incident_coverage_impact": len(set(incs_aff)),
                "metadata": {
                    "context_type": ctype,
                    "record_ids": [r.id for r in recs],
                    "observed_entities": pending_obs,
                    "observed_entities_status": {e: "PENDING_RECORD" for e in pending_obs},
                    "reconciled_inventory_count": len(inventory_by_customer.get(cust, [])),
                    "inventory_grants_authorization": False,
                },
            })

        # Discover missing explicit authorization gaps across non-protected cohorts AND operational tenant incidents (FND-10)
        from app.services.tenant_discovery_service import TenantDiscoveryService, is_protected_cohort

        cohort_auth_buckets: Dict[tuple[str, str], Dict[str, Any]] = {}
        active_cohorts = (
            await db.execute(select(BenchmarkCohort.cohort_key, BenchmarkCohort.is_frozen))
        ).all()
        for ck, c_frozen in active_cohorts:
            if is_protected_cohort(ck, c_frozen):
                continue
            try:
                disc = await OrganizationalContextService.discover_proposed_context_for_cohort(
                    db, cohort_key=ck, persist=False
                )
            except Exception:
                continue
            for item in (disc.get("missing_manual_context_required") or []):
                cust = str(item.get("customer") or "").strip()
                ctype = str(item.get("context_type") or "").strip()
                if not cust or not ctype:
                    continue
                rules_list = sorted({str(r).strip() for r in (item.get("affected_rules") or []) if str(r).strip()})
                cand_entities = {str(x).strip() for x in (item.get("observed_candidates_requiring_human_confirmation") or []) if str(x).strip()}
                if not cand_entities:
                    if any(k[0] == cust and k[1].startswith(f"{ctype}:") for k in org_pending_groups):
                        continue
                    if _is_scope_authorized(cust, ctype, set(rules_list)):
                        continue
                else:
                    if _is_scope_authorized(cust, ctype, set(rules_list), cand_entities):
                        continue
                b = cohort_auth_buckets.setdefault(
                    (cust, ctype),
                    {
                        "customer": cust,
                        "context_type": ctype,
                        "rules": set(),
                        "incidents": set(),
                        "entities": set(),
                        "entity_incidents": {},
                        "cohorts": set(),
                    },
                )
                b["rules"].update(rules_list)
                b["incidents"].update(str(x) for x in (item.get("needed_for_incidents") or []) if str(x).strip())
                b["entities"].update(cand_entities)
                for ent_k, inc_vals in (item.get("entity_incidents") or {}).items():
                    b["entity_incidents"].setdefault(str(ent_k).strip(), set()).update(str(iv) for iv in (inc_vals or []) if str(iv).strip())
                b["cohorts"].add(ck)

        # Also include operational tenant incidents (excluding protected HOLDOUT/PILOT artifacts)
        op_tenants = sorted({
            str(cust or "").strip()
            for _, _, cust, _, _ in all_incidents
            if cust and str(cust).strip() and str(cust).strip().upper() not in ("DEFAULT", "GLOBAL", "ALL", "UNKNOWN", "UNASSIGNED", "AMBIGUOUS_OWNERSHIP")
        })
        for op_t in op_tenants:
            try:
                t_disc = await TenantDiscoveryService.discover_tenant_environment(
                    db, customer=op_t, persist=False, max_incidents=150
                )
            except Exception:
                continue
            for prop in (t_disc.get("proposals") or []):
                if prop.get("epistemic_category") != "OBSERVED_ACTIVITY":
                    continue
                ctype = str(prop.get("context_type") or "").strip()
                meta_p = prop.get("metadata_json") or {}
                rules_list = sorted({str(r).strip() for r in (meta_p.get("allowed_rules") or []) if str(r).strip()})
                cand_entities = {str(x).strip() for x in (meta_p.get("observed_entities") or []) if str(x).strip()}
                if not ctype:
                    continue
                if cand_entities and _is_scope_authorized(op_t, ctype, set(rules_list), cand_entities):
                    continue
                if not cand_entities and (
                    any(k[0] == op_t and k[1].startswith(f"{ctype}:") for k in org_pending_groups)
                    or _is_scope_authorized(op_t, ctype, set(rules_list))
                ):
                    continue
                b = cohort_auth_buckets.setdefault(
                    (op_t, ctype),
                    {
                        "customer": op_t,
                        "context_type": ctype,
                        "rules": set(),
                        "incidents": set(),
                        "entities": set(),
                        "entity_incidents": {},
                        "cohorts": set(),
                    },
                )
                b["rules"].update(rules_list)
                inc_ids_p = [str(x) for x in (meta_p.get("observed_incident_ids") or []) if str(x).strip()]
                b["incidents"].update(inc_ids_p)
                b["entities"].update(cand_entities)
                for ent_v in cand_entities:
                    b["entity_incidents"].setdefault(ent_v, set()).update(inc_ids_p)
                b["cohorts"].add("OPERATIONAL_TENANT_DISCOVERY")

        for (cust, ctype), b in sorted(cohort_auth_buckets.items()):
            rules_aff = sorted(b["rules"])
            rules_set = set(rules_aff)
            all_entities = sorted(b["entities"])
            ep_needed = OrganizationalContextService.classify_epistemic_category(ctype)
            approved_recs_for_bucket = [
                rec
                for rec in approved_explicit_auth
                if rec.customer == cust
                and str(rec.context_type or "").upper() == str(ctype or "").upper()
                and not (
                    ep_needed == "EXPLICIT_AUTHORIZATION"
                    and OrganizationalContextService.classify_epistemic_category(rec.context_type, rec.metadata_json, rec.source_system) != "EXPLICIT_AUTHORIZATION"
                )
                and _record_matches_rules(rec, rules_set)
            ]
            pending_recs_for_bucket = [
                rec
                for (p_cust, p_key), recs in org_pending_groups.items()
                if p_cust == cust and p_key.startswith(f"{ctype}:")
                for rec in recs
            ]
            if all_entities:
                approved_entities = {
                    ent for ent in all_entities if any(_entity_covered_by_record(ent, rec) for rec in approved_recs_for_bucket)
                }
                pending_entities = {
                    ent
                    for ent in all_entities
                    if ent not in approved_entities and any(_entity_covered_by_record(ent, rec) for rec in pending_recs_for_bucket)
                }
                unonboarded_entities = [ent for ent in all_entities if ent not in approved_entities and ent not in pending_entities]
                entities_status = {
                    ent: ("APPROVED" if ent in approved_entities else ("PENDING_RECORD" if ent in pending_entities else "UNONBOARDED"))
                    for ent in all_entities
                }
                if not unonboarded_entities:
                    # Either 100% approved or all remaining entities are already tracked in org_pending_groups
                    continue
                entities = unonboarded_entities
                ent_inc_map = b.get("entity_incidents") or {}
                if ent_inc_map:
                    incs_aff = sorted({inc_id for ent in entities for inc_id in ent_inc_map.get(ent, set())}) or sorted(b["incidents"])
                else:
                    incs_aff = sorted(b["incidents"])
            else:
                entities = []
                entities_status = {}
                incs_aff = sorted(b["incidents"])
            scope_str = ",".join(rules_aff) if rules_aff else "TENANT_WIDE"
            dedup = _bound_dedup_key(f"ORG:{ctype}:{cust}")
            ep_cat = OrganizationalContextService.classify_epistemic_category(ctype)
            candidates.append({
                "action_id": _short_action_id("ORG", cust, dedup),
                "category": "ORGANIZATIONAL_AUTHORIZATION",
                "priority": "P0" if incs_aff else "P1",
                "customer": cust,
                "dedup_key": dedup,
                "title": f"[{cust}] Onboard {ctype} ({len(incs_aff)} incident(s))",
                "blocking_reason": (
                    f"No active {ep_cat} record covers {ctype} for tenant '{cust}' "
                    f"(scope={scope_str}; {len(entities)} entity(ies) un-onboarded; "
                    f"{len(inventory_by_customer.get(cust, []))} inventory record(s) are non-authorizing)"
                ),
                "required_evidence": "Authoritative ITSM change ticket, approved scanner/DNS/data-transfer register, or signed policy exception with UTC validity window",
                "recommended_resolution": "Onboard verified record with supporting_evidence in Agent Intelligence Studio -> Organizational Intelligence.",
                "responsible_role": "Tenant Owner / SOC Admin",
                "navigation_path": "/agent-intelligence-studio?tab=organizational_intelligence",
                "affected_rules": rules_aff[:30],
                "affected_incidents": incs_aff[:30],
                "incident_coverage_impact": len(incs_aff),
                "metadata": {
                    "context_type": ctype,
                    "epistemic_category": ep_cat,
                    "activity_scope": scope_str,
                    "observed_entities": entities[:20],
                    "observed_entities_status": entities_status,
                    "cohorts": sorted(b["cohorts"]),
                    "reconciled_inventory_count": len(inventory_by_customer.get(cust, [])),
                    "inventory_grants_authorization": False,
                },
            })

        # 3. FORTISIEM_DEPENDENCY_GAP (exclude runtime dynamic watchlists PH_DYNLIST_*/WATCHLIST@* and VERIFIED_EMPTY resolved rows)
        dep_rows = (
            await db.execute(
                select(RuleDependency).where(
                    (RuleDependency.resolution_status != "RESOLVED") | (RuleDependency.membership_available.is_(False))
                )
            )
        ).scalars().all()
        for dep in dep_rows:
            ident_u = str(dep.dependency_identifier or "").upper().strip()
            dtype_u = str(dep.dependency_type or "").upper().strip()
            if dtype_u == "STATIC_WATCHLIST" or ident_u.startswith(("PH_DYNLIST_", "WATCHLIST@")):
                continue
            meta_d = dep.metadata_json if isinstance(getattr(dep, "metadata_json", None), dict) else {}
            if str(meta_d.get("verification_status") or "").upper() == "VERIFIED_EMPTY" and dep.resolution_status == "RESOLVED":
                continue
            cust_scope = str(dep.organization_scope or "GLOBAL").strip() or "GLOBAL"
            ref_rules = list(dep.referencing_event_types_json or [])
            aff_incs_all: Set[str] = set()
            contract_inc_sum = 0
            for rr in ref_rules:
                rr_s = str(rr)
                aff_incs_all.update(inc_by_rule_key.get(rr_s, []))
                contract_inc_sum += rule_inc_counts.get(rr_s, 0)
            exact_impact = max(len(aff_incs_all), contract_inc_sum)
            dedup = f"DEP:{dep.siem_instance_id}:{dep.dependency_identifier}"
            candidates.append({
                "action_id": _short_action_id("DEP", cust_scope, dedup),
                "category": "FORTISIEM_DEPENDENCY_GAP",
                "priority": "P0" if exact_impact > 0 else ("P1" if int(dep.referencing_rule_count or 0) > 0 else "P2"),
                "customer": cust_scope,
                "dedup_key": dedup,
                "title": f"Resolve FortiSIEM dependency {dep.dependency_identifier}",
                "blocking_reason": f"Dependency '{dep.dependency_identifier}' status={dep.resolution_status} (membership_available={dep.membership_available})",
                "required_evidence": "Read-only FortiSIEM supervisor CMDB/watchlist export or privileged REST sync",
                "recommended_resolution": "Run SIEM dependency sync under Detection Intelligence / Agent Configuration or upload verified offline export.",
                "responsible_role": "FortiSIEM Admin / Detection Engineer",
                "navigation_path": "/detection-intelligence",
                "affected_rules": ref_rules[:40],
                "affected_incidents": sorted(aff_incs_all)[:30],
                "incident_coverage_impact": exact_impact,
                "metadata": {
                    "dependency_identifier": dep.dependency_identifier,
                    "dependency_type": dep.dependency_type,
                    "referencing_rule_count": int(dep.referencing_rule_count or 0),
                },
            })

        # 5. GROUND_TRUTH_CONFLICT (from disputed reviews lacking adjudication or cohort CONFLICT_PENDING_ADJUDICATION)
        conflict_cohort_items = (
            await db.execute(
                select(BenchmarkCohortItem).where(
                    BenchmarkCohortItem.certification_status == "CONFLICT_PENDING_ADJUDICATION"
                )
            )
        ).scalars().all()
        disputed_reviews = (
            await db.execute(
                select(AnalystVerdictReview).where(AnalystVerdictReview.ground_truth_status == "DISPUTED")
            )
        ).scalars().all()
        adj_review_ids = {
            r for r in (await db.execute(select(AnalystReviewAdjudication.review_id))).scalars().all()
        }
        gt_by_cust: Dict[str, Dict[str, Any]] = {}
        for it in conflict_cohort_items:
            c = str(it.customer or "DEFAULT").strip() or "DEFAULT"
            b = gt_by_cust.setdefault(c, {"incs": [], "rules": set(), "count": 0})
            b["count"] += 1
            if it.fortisiem_incident_id:
                b["incs"].append(str(it.fortisiem_incident_id))
            if it.rule_id:
                b["rules"].add(str(it.rule_id))
        for rev in disputed_reviews:
            if rev.id in adj_review_ids:
                continue
            c = str(rev.customer or "DEFAULT").strip() or "DEFAULT"
            b = gt_by_cust.setdefault(c, {"incs": [], "rules": set(), "count": 0})
            b["count"] += 1
            if rev.incident_id:
                b["incs"].append(str(rev.incident_id))
            if rev.rule_id:
                b["rules"].add(str(rev.rule_id))
        for cust, b in gt_by_cust.items():
            dedup = f"GT:CONFLICT_QUEUE:{cust}"
            candidates.append({
                "action_id": _short_action_id("GT", cust, dedup),
                "category": "GROUND_TRUTH_CONFLICT",
                "priority": "P1",
                "customer": cust,
                "dedup_key": dedup,
                "title": f"[{cust}] Adjudicate {b['count']} ground-truth review conflict(s)",
                "blocking_reason": "Dual blind reviews disagree; awaiting independent adjudicator decision",
                "required_evidence": "Independent third-reviewer adjudication rationale (without altering frozen cohorts silently)",
                "recommended_resolution": "Open Human Review Queue and adjudicate conflicting items.",
                "responsible_role": "SOC Lead / Adjudicator",
                "navigation_path": "/human-review-queue",
                "affected_rules": sorted(b["rules"])[:30],
                "affected_incidents": sorted(set(b["incs"]))[:30],
                "incident_coverage_impact": len(set(b["incs"])) or b["count"],
                "metadata": {"conflict_count": b["count"]},
            })

        # 6. MISSING_AUTHORITATIVE_EVIDENCE (from EvidencePreservationSnapshot unavailable/not retrieved)
        ev_snaps = (
            await db.execute(
                select(EvidencePreservationSnapshot).where(
                    EvidencePreservationSnapshot.evidence_availability_status.in_([
                        "EVIDENCE_NOT_RETRIEVED",
                        "CONNECTOR_OR_PERMISSION_FAILURE",
                        "INCORRECT_QUERY_SCOPE",
                    ])
                )
            )
        ).scalars().all()
        ev_by_tenant: Dict[str, List[EvidencePreservationSnapshot]] = defaultdict(list)
        for sn in ev_snaps:
            ev_by_tenant[str(sn.customer or "DEFAULT")].append(sn)
        for cust, snaps in ev_by_tenant.items():
            dedup = f"EVID:UNRETRIEVED:{cust}"
            candidates.append({
                "action_id": _short_action_id("EVID", cust, dedup),
                "category": "MISSING_AUTHORITATIVE_EVIDENCE",
                "priority": "P1",
                "customer": cust,
                "dedup_key": dedup,
                "title": f"[{cust}] Recover missing raw event evidence for {len(snaps)} incident(s)",
                "blocking_reason": "Incidents have preserved snapshots in EVIDENCE_NOT_RETRIEVED / CONNECTOR_OR_PERMISSION_FAILURE state",
                "required_evidence": "Read-only FortiSIEM eventQuery or archived event export within retention window",
                "recommended_resolution": "Trigger historical evidence recovery via Agent Configuration / FortiSIEM connector.",
                "responsible_role": "FortiSIEM Admin / SOC Engineer",
                "navigation_path": "/agent-configuration",
                "affected_rules": sorted({str(s.rule_id) for s in snaps if s.rule_id})[:30],
                "affected_incidents": [str(s.fortisiem_incident_id) for s in snaps[:30]],
                "incident_coverage_impact": len(snaps),
                "metadata": {"snapshot_count": len(snaps)},
            })

        # 7. DEPLOYMENT_APPROVAL (check acceptance threshold sign-off status)
        pilot_cfgs = (await db.execute(select(PilotConfiguration))).scalars().all()
        threshold_approved = any(
            getattr(p, "pilot_stage", "") == "THRESHOLD_APPROVED" or getattr(p, "is_active", False)
            for p in pilot_cfgs
        )
        if pilot_cfgs and not threshold_approved:
            dedup = "DEPLOY:ACCEPTANCE_THRESHOLDS"
            candidates.append({
                "action_id": _short_action_id("DEPLOY", "GLOBAL", dedup),
                "category": "DEPLOYMENT_APPROVAL",
                "priority": "P1",
                "customer": "GLOBAL",
                "dedup_key": dedup,
                "title": "Approve empirical acceptance thresholds & UPLA release gates",
                "blocking_reason": "Pre-registered acceptance thresholds or UPLA deployment gate awaiting authorized approval",
                "required_evidence": "Live benchmark results & UPLA governance report",
                "recommended_resolution": "Review acceptance metrics in Agent Intelligence Studio and approve/decide thresholds.",
                "responsible_role": "SOC Lead / System Owner",
                "navigation_path": "/agent-intelligence-studio?tab=acceptance_thresholds",
                "affected_rules": [],
                "affected_incidents": [],
                "incident_coverage_impact": 0,
                "metadata": {},
            })

        if not persist:
            return {
                "total_candidates": len(candidates),
                "candidates": candidates,
            }

        existing_items = (await db.execute(select(ManualActionItem))).scalars().all()
        by_key: Dict[tuple[str, str], ManualActionItem] = {
            (it.customer, it.dedup_key): it for it in existing_items
        }
        seen_keys: Set[tuple[str, str]] = set()
        opened = 0
        updated = 0
        auto_resolved = 0

        for cand in candidates:
            cand["dedup_key"] = _bound_dedup_key(cand["dedup_key"])
            key = (cand["customer"], cand["dedup_key"])
            seen_keys.add(key)
            existing = by_key.get(key)
            if existing is None:
                row = ManualActionItem(
                    id=str(uuid.uuid4()),
                    action_id=cand["action_id"],
                    category=cand["category"],
                    priority=cand["priority"],
                    customer=cand["customer"],
                    dedup_key=cand["dedup_key"],
                    title=cand["title"][:256],
                    blocking_reason=cand["blocking_reason"],
                    required_evidence=cand["required_evidence"],
                    recommended_resolution=cand["recommended_resolution"],
                    responsible_role=cand["responsible_role"],
                    navigation_path=cand["navigation_path"],
                    affected_rules_json=cand["affected_rules"],
                    affected_incidents_json=cand["affected_incidents"],
                    incident_coverage_impact=int(cand["incident_coverage_impact"] or 0),
                    metadata_json=cand["metadata"],
                    status="OPEN",
                    audit_history_json=[{
                        "timestamp": now_iso,
                        "actor": actor_username,
                        "event": "CREATED",
                        "status": "OPEN",
                    }],
                )
                db.add(row)
                opened += 1
            else:
                # Reopen AUTO_RESOLVED items if drift recurs, and reopen RULE_CONTRACT_CERTIFICATION items
                # that were manually marked RESOLVED without actually certifying the underlying RuleContractRecord.
                prev_hist = list(existing.audit_history_json or [])
                if existing.status == "AUTO_RESOLVED" or (
                    existing.status == "RESOLVED" and cand["category"] == "RULE_CONTRACT_CERTIFICATION"
                ):
                    reopen_ev = (
                        "REOPENED_UNVERIFIED_CONTRACT"
                        if existing.status == "RESOLVED"
                        else "REOPENED_BY_RUNTIME_DRIFT"
                    )
                    existing.status = "OPEN"
                    existing.resolved_by = None
                    existing.resolved_at = None
                    existing.resolution_notes = ""
                    prev_hist.append({
                        "timestamp": now_iso,
                        "actor": actor_username,
                        "event": reopen_ev,
                        "status": "OPEN",
                    })
                existing.priority = cand["priority"]
                existing.title = cand["title"][:256]
                existing.blocking_reason = cand["blocking_reason"]
                existing.required_evidence = cand["required_evidence"]
                existing.recommended_resolution = cand["recommended_resolution"]
                existing.affected_rules_json = cand["affected_rules"]
                existing.affected_incidents_json = cand["affected_incidents"]
                existing.incident_coverage_impact = int(cand["incident_coverage_impact"] or 0)
                existing.metadata_json = cand["metadata"]
                existing.audit_history_json = preserve_reopen_audit_history(prev_hist)
                db.add(existing)
                updated += 1

        # Helper: verify authoritative DB completion before any AUTO_RESOLVED transition.
        # NEVER auto-close an unresolved item merely because it disappeared from discovery results!
        contract_state_by_rule: Dict[str, str] = {}
        for r, rec in contract_rows:
            st_c = str(rec.approval_state or rec.lifecycle_state or "PROVISIONAL").upper()
            if r.rule_id:
                contract_state_by_rule[str(r.rule_id)] = st_c

        dep_by_key: Dict[str, RuleDependency] = {}
        all_deps = (await db.execute(select(RuleDependency))).scalars().all()
        for d in all_deps:
            dep_by_key[f"DEP:{d.siem_instance_id}:{d.dependency_identifier}"] = d

        org_by_id: Dict[str, OrganizationalContextRecord] = {o.id: o for o in org_rows}

        def _is_authoritatively_verified_resolved(item: ManualActionItem) -> bool:
            cat_u = str(item.category or "").upper().strip()
            meta_i = item.metadata_json if isinstance(item.metadata_json, dict) else {}
            reopened_at = _last_reopen_timestamp(item.audit_history_json, meta_i)
            if cat_u == "RULE_CONTRACT_CERTIFICATION":
                aff = [str(x) for x in (item.affected_rules_json or []) if str(x).strip()]
                return bool(aff) and all(contract_state_by_rule.get(rk) in ("CERTIFIED", "APPROVED") for rk in aff)
            if cat_u == "UNSUPPORTED_RULE_SEMANTICS":
                aff = [str(x) for x in (item.affected_rules_json or []) if str(x).strip()]
                return bool(aff) and all(contract_state_by_rule.get(rk) in ("CERTIFIED", "APPROVED", "MACHINE_VERIFIED", "HUMAN_APPROVAL_PENDING") for rk in aff)
            if cat_u == "FORTISIEM_DEPENDENCY_GAP":
                drow = dep_by_key.get(str(item.dedup_key or ""))
                if drow is None:
                    return False
                dmeta = drow.metadata_json if isinstance(getattr(drow, "metadata_json", None), dict) else {}
                return (
                    (drow.resolution_status == "RESOLVED" and bool(drow.membership_available))
                    or (drow.resolution_status == "RESOLVED" and str(dmeta.get("verification_status") or "").upper() == "VERIFIED_EMPTY")
                )
            if cat_u == "ORGANIZATIONAL_AUTHORIZATION":
                rec_ids = [str(x) for x in (meta_i.get("record_ids") or []) if str(x).strip()]
                if rec_ids:
                    recs = [org_by_id.get(rid) for rid in rec_ids]
                    return all(
                        r is not None
                        and r.approval_status == "APPROVED"
                        and r.verification_status == "VERIFIED"
                        and not (r.valid_until and r.valid_until < now)
                        and OrganizationalContextService.has_verified_structured_provenance(r)[0]
                        and (
                            reopened_at is None
                            or (
                                to_naive_utc(r.approved_at or r.updated_at or r.created_at) is not None
                                and to_naive_utc(r.approved_at or r.updated_at or r.created_at) > reopened_at
                            )
                        )
                        for r in recs
                    )
                if reopened_at is not None:
                    ctype_i = str(meta_i.get("context_type") or "").upper().strip()
                    obs_ents = {str(x).strip() for x in (meta_i.get("observed_entities") or []) if str(x).strip()}
                    rules_i = {str(x).strip() for x in (item.affected_rules_json or []) if str(x).strip()}
                    if not ctype_i or not obs_ents:
                        return False
                    newer_auth = [
                        r for r in approved_explicit_auth
                        if r.customer == item.customer
                        and str(r.context_type or "").upper() == ctype_i
                        and _record_matches_rules(r, rules_i)
                        and (
                            to_naive_utc(r.approved_at or r.updated_at or r.created_at) is not None
                            and to_naive_utc(r.approved_at or r.updated_at or r.created_at) > reopened_at
                        )
                    ]
                    return bool(newer_auth) and all(
                        any(_entity_covered_by_record(ent, rec) for rec in newer_auth) for ent in obs_ents
                    )
                ctype_i = str(meta_i.get("context_type") or "").upper().strip()
                obs_ents = {str(x).strip() for x in (meta_i.get("observed_entities") or []) if str(x).strip()}
                rules_i = {str(x).strip() for x in (item.affected_rules_json or []) if str(x).strip()}
                if not ctype_i or not obs_ents:
                    return False
                return _is_scope_authorized(item.customer, ctype_i, rules_i, obs_ents)
            if cat_u == "GROUND_TRUTH_CONFLICT":
                return item.customer not in gt_by_cust
            if cat_u == "MISSING_AUTHORITATIVE_EVIDENCE":
                return item.customer not in ev_by_tenant
            if cat_u == "DEPLOYMENT_APPROVAL":
                return threshold_approved
            return False

        preserved_open = 0
        for key, existing in by_key.items():
            if key not in seen_keys and existing.status == "OPEN":
                if _is_authoritatively_verified_resolved(existing):
                    existing.status = "AUTO_RESOLVED"
                    existing.resolved_by = actor_username
                    existing.resolved_at = now
                    existing.resolution_notes = "Automatically resolved: authoritative database state verified complete."
                    hist = list(existing.audit_history_json or [])
                    hist.append({
                        "timestamp": now_iso,
                        "actor": actor_username,
                        "event": "AUTO_RESOLVED",
                        "status": "AUTO_RESOLVED",
                    })
                    existing.audit_history_json = preserve_reopen_audit_history(hist)
                    db.add(existing)
                    auto_resolved += 1
                else:
                    # Preserve unresolved item even when absent from latest discovery sweep
                    ex_meta = dict(existing.metadata_json or {})
                    if ex_meta.get("discovery_presence") != "NOT_IN_LATEST_DISCOVERY_PRESERVED":
                        ex_meta["discovery_presence"] = "NOT_IN_LATEST_DISCOVERY_PRESERVED"
                        ex_meta["last_preserved_at"] = now_iso
                        existing.metadata_json = ex_meta
                        db.add(existing)
                    preserved_open += 1

        await db.commit()
        return {
            "total_active_candidates": len(candidates),
            "opened": opened,
            "updated": updated,
            "auto_resolved": auto_resolved,
            "preserved_open": preserved_open,
        }

    @classmethod
    async def list_actions(
        cls,
        db: AsyncSession,
        *,
        current_user: Any,
        category: Optional[str] = None,
        priority: Optional[str] = None,
        status_filter: Optional[str] = "OPEN",
        customer: Optional[str] = None,
    ) -> Dict[str, Any]:
        scope = effective_tenant_scope(current_user)
        stmt = select(ManualActionItem).order_by(desc(ManualActionItem.incident_coverage_impact), ManualActionItem.priority.asc())
        if scope is not None:
            if customer and customer != scope:
                raise PermissionError("Cross-tenant manual action access denied.")
            stmt = stmt.where(ManualActionItem.customer.in_([scope, "GLOBAL"]))
        elif customer and customer != "ALL":
            stmt = stmt.where(ManualActionItem.customer == customer)

        rows = (await db.execute(stmt)).scalars().all()
        norm_category = str(category or "").upper().strip()
        if norm_category == "HUMAN_VERDICT_REVIEW":
            norm_category = "GROUND_TRUTH_CONFLICT"

        summary = {
            "total": len(rows),
            "open": 0,
            "auto_resolved": 0,
            "resolved": 0,
            "available_tenants": sorted({str(r.customer) for r in rows if r.customer}),
            "by_category": defaultdict(int),
            "by_priority": defaultdict(int),
            "by_workflow_bucket": {
                "READY_FOR_HUMAN_APPROVAL": {"count": 0, "incident_impact": 0},
                "REQUIRES_ADDITIONAL_EVIDENCE": {"count": 0, "incident_impact": 0},
                "REQUIRES_EXTERNAL_FORTISIEM_ACCESS": {"count": 0, "incident_impact": 0},
                "BLOCKED_BY_DEPENDENCIES": {"count": 0, "incident_impact": 0},
                "AUTOMATICALLY_RESOLVED": {"count": 0, "incident_impact": 0},
            },
        }
        filtered: List[Dict[str, Any]] = []
        for r in rows:
            meta = r.metadata_json if isinstance(r.metadata_json, dict) else {}
            if r.status == "AUTO_RESOLVED":
                bucket = "AUTOMATICALLY_RESOLVED"
                comp_criteria = "Verified complete automatically against database state."
            elif r.category == "FORTISIEM_DEPENDENCY_GAP":
                bucket = "REQUIRES_EXTERNAL_FORTISIEM_ACCESS"
                comp_criteria = "Resolve Group@ dependency via FortiSIEM API/CSV export and verify offline validator."
            elif r.category == "MISSING_AUTHORITATIVE_EVIDENCE":
                bucket = "REQUIRES_EXTERNAL_FORTISIEM_ACCESS"
                comp_criteria = "Recover triggering raw events via FortiSIEM export or privileged eventQuery."
            elif r.category == "RULE_CONTRACT_CERTIFICATION":
                if meta.get("batch_eligible"):
                    bucket = "READY_FOR_HUMAN_APPROVAL"
                    comp_criteria = "Certify contract(s) with mandatory review notes in Priority Certification Queue."
                elif "BLOCKED" in str(r.blocking_reason or "").upper() or "DEPENDENC" in str(r.blocking_reason or "").upper():
                    bucket = "BLOCKED_BY_DEPENDENCIES"
                    comp_criteria = "Resolve blocking dependencies/XML before human certification."
                else:
                    bucket = "READY_FOR_HUMAN_APPROVAL"
                    comp_criteria = "Complete individual contract review and certify/reject in Studio."
            elif r.category == "ORGANIZATIONAL_AUTHORIZATION":
                if meta.get("record_ids") and not str(r.dedup_key or "").startswith("ORG-GAP:"):
                    bucket = "READY_FOR_HUMAN_APPROVAL"
                    comp_criteria = "Review scope/evidence and approve/reject in Assisted Authorization Review Queue."
                else:
                    bucket = "REQUIRES_ADDITIONAL_EVIDENCE"
                    comp_criteria = "Attach authoritative change ticket/allowlist/exception evidence and approve record."
            elif r.category == "DEPLOYMENT_APPROVAL":
                bucket = "READY_FOR_HUMAN_APPROVAL"
                comp_criteria = "Approve empirical thresholds and UPLA Gate 1/2 release authorization."
            else:
                bucket = "REQUIRES_ADDITIONAL_EVIDENCE"
                comp_criteria = "Provide required authoritative XML, GT-3 review, or semantic mapping."

            if r.status == "OPEN":
                summary["open"] += 1
                summary["by_category"][r.category] += 1
                summary["by_priority"][r.priority] += 1
                summary["by_workflow_bucket"][bucket]["count"] += 1
                summary["by_workflow_bucket"][bucket]["incident_impact"] += int(r.incident_coverage_impact or 0)
            elif r.status == "AUTO_RESOLVED":
                summary["auto_resolved"] += 1
                summary["by_workflow_bucket"]["AUTOMATICALLY_RESOLVED"]["count"] += 1
                summary["by_workflow_bucket"]["AUTOMATICALLY_RESOLVED"]["incident_impact"] += int(r.incident_coverage_impact or 0)
            elif r.status in ("RESOLVED", "DISMISSED"):
                summary["resolved"] += 1

            if status_filter and status_filter.upper() != "ALL" and r.status != status_filter.upper().strip():
                continue
            if norm_category and norm_category != "ALL" and r.category != norm_category:
                continue
            if priority and priority.upper() != "ALL" and r.priority != priority.upper().strip():
                continue

            w_info = cls.classify_workload_item(r)
            guided = _build_guided_org_workflow(r, meta) if r.category == "ORGANIZATIONAL_AUTHORIZATION" else None
            perm_profile = _action_permission_profile(r.category, meta)
            measured = meta.get("measured_impact") if isinstance(meta.get("measured_impact"), dict) else None
            rec_prov = meta.get("recovery_provenance") if isinstance(meta.get("recovery_provenance"), dict) else None
            filtered.append({
                "action_id": r.action_id,
                "category": r.category,
                "workflow_domain": "HUMAN_VERDICT_REVIEW" if r.category == "GROUND_TRUTH_CONFLICT" else r.category,
                "priority": r.priority,
                "workflow_bucket": bucket,
                "completion_criteria": comp_criteria,
                "tenant": r.customer,
                "title": r.title,
                "blocking_reason": r.blocking_reason,
                "required_evidence": r.required_evidence,
                "recommended_resolution": r.recommended_resolution,
                "responsible_role": r.responsible_role,
                "navigation_path": r.navigation_path,
                "affected_rules": r.affected_rules_json or [],
                "affected_incidents": r.affected_incidents_json or [],
                "incident_coverage_impact": r.incident_coverage_impact,
                "estimated_benefiting_incidents": w_info["estimated_benefiting_incidents"],
                "impact_basis": "ESTIMATE_FROM_SCOPE",
                "measured_improvement": measured,
                "priority_score": w_info["priority_score"],
                "score_breakdown": w_info["score_breakdown"],
                "why_important": w_info["why_important"],
                "workload_classification": w_info["workload_classification"],
                "equivalence_group": w_info["equivalence_group"],
                "grouping_dimensions": w_info["grouping_dimensions"],
                "guided_workflow": guided,
                "recovery_provenance": rec_prov,
                "permission_control": perm_profile,
                "metadata": meta,
                "status": r.status,
                "resolved_by": r.resolved_by,
                "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None,
                "resolution_notes": r.resolution_notes,
                "audit_history": r.audit_history_json or [],
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            })

        filtered.sort(key=lambda item: (-float(item.get("priority_score") or 0.0), str(item.get("action_id") or "")))

        return {
            "total": len(filtered),
            "summary": {
                "total": summary["total"],
                "open": summary["open"],
                "auto_resolved": summary["auto_resolved"],
                "resolved": summary["resolved"],
                "available_tenants": summary["available_tenants"],
                "by_category": dict(summary["by_category"]),
                "by_priority": dict(summary["by_priority"]),
                "by_workflow_bucket": summary["by_workflow_bucket"],
            },
            "items": filtered,
        }

    @classmethod
    async def resolve_action(
        cls,
        db: AsyncSession,
        *,
        action_id: str,
        current_user: Any,
        resolution_status: str = "RESOLVED",
        notes: str = "",
        deployment_approval_confirmed: bool = False,
    ) -> Dict[str, Any]:
        row = (
            await db.execute(select(ManualActionItem).where(ManualActionItem.action_id == action_id))
        ).scalar_one_or_none()
        if row is None:
            raise ValueError(f"Manual action '{action_id}' not found.")
        if row.customer not in ("GLOBAL", "DEFAULT", ""):
            enforce_customer_access(current_user, row.customer, resource_label="manual action")
        st_u = str(resolution_status or "RESOLVED").upper().strip()
        if st_u not in ("RESOLVED", "DISMISSED"):
            raise ValueError("resolution_status must be 'RESOLVED' or 'DISMISSED'.")
        if not str(notes or "").strip():
            raise ValueError("Explicit human resolution notes / supporting evidence reference required.")
        if row.category == "DEPLOYMENT_APPROVAL":
            if not is_platform_admin(current_user):
                raise PermissionError("Deployment and security approvals require Administrator/SuperAdmin privileges.")
            if st_u == "RESOLVED" and not deployment_approval_confirmed:
                raise ValueError(
                    "Deployment and security approvals require explicit deployment_approval_confirmed=True and separate gate verification."
                )
        if row.category == "RULE_CONTRACT_CERTIFICATION" and st_u == "RESOLVED":
            aff_rules = [str(r) for r in (row.affected_rules_json or []) if str(r).strip()]
            if aff_rules:
                c_rows = (
                    await db.execute(
                        select(RuleContractRecord).where(
                            RuleContractRecord.fortisiem_rule_id.in_(aff_rules),
                            RuleContractRecord.is_active.is_(True),
                        )
                    )
                ).scalars().all()
                uncertified = [
                    c.fortisiem_rule_id
                    for c in c_rows
                    if str(c.approval_state or "").upper() not in ("CERTIFIED", "APPROVED")
                ]
                if not c_rows or uncertified:
                    raise ValueError(
                        "Cannot mark RULE_CONTRACT_CERTIFICATION resolved while underlying contracts remain uncertified "
                        f"({', '.join(uncertified[:5]) or 'missing contracts'}). Execute certification under "
                        "Agent Intelligence Studio -> Contracts & Batch Cert."
                    )
        if row.category == "ORGANIZATIONAL_AUTHORIZATION" and st_u == "RESOLVED":
            meta_ma = row.metadata_json if isinstance(row.metadata_json, dict) else {}
            rec_ids = [str(x).strip() for x in (meta_ma.get("record_ids") or []) if str(x).strip()]
            if rec_ids:
                org_recs = (
                    await db.execute(
                        select(OrganizationalContextRecord).where(
                            OrganizationalContextRecord.id.in_(rec_ids),
                            OrganizationalContextRecord.customer == row.customer,
                        )
                    )
                ).scalars().all()
                unapproved = [
                    r.context_value
                    for r in org_recs
                    if r.approval_status != "APPROVED"
                    or r.verification_status != "VERIFIED"
                    or (r.valid_until and r.valid_until < utc_now())
                    or not OrganizationalContextService.has_verified_structured_provenance(r)[0]
                ]
                if len(org_recs) != len(rec_ids) or unapproved:
                    raise ValueError(
                        "Cannot mark ORGANIZATIONAL_AUTHORIZATION resolved while underlying records remain unapproved/expired or lack verified provenance."
                    )
            else:
                obs_ents = [str(x).strip() for x in (meta_ma.get("observed_entities") or []) if str(x).strip()]
                if obs_ents:
                    ctype_ma = str(meta_ma.get("context_type") or "").upper().strip()
                    approved_rows = (
                        await db.execute(
                            select(OrganizationalContextRecord).where(
                                OrganizationalContextRecord.customer == row.customer,
                                OrganizationalContextRecord.context_type == ctype_ma,
                                OrganizationalContextRecord.approval_status == "APPROVED",
                                OrganizationalContextRecord.verification_status == "VERIFIED",
                            )
                        )
                    ).scalars().all()
                    verified_rows = [
                        r for r in approved_rows
                        if OrganizationalContextService.has_verified_structured_provenance(r)[0]
                    ]
                    if not verified_rows:
                        raise ValueError(
                            f"Cannot mark ORGANIZATIONAL_AUTHORIZATION resolved: no provenance-verified approved {ctype_ma} record exists for '{row.customer}'."
                        )

        now = utc_now()
        row.status = st_u
        row.resolved_by = current_user.username
        row.resolved_at = now
        row.resolution_notes = notes.strip()
        hist = list(row.audit_history_json or [])
        hist.append({
            "timestamp": now.isoformat(),
            "actor": current_user.username,
            "event": st_u,
            "notes": notes.strip(),
        })
        row.audit_history_json = preserve_reopen_audit_history(hist)
        db.add(row)
        from app.services.audit_service import AuditService, compute_audit_signature
        audit_action = (
            f"DEPLOYMENT_APPROVAL_{st_u}"
            if row.category == "DEPLOYMENT_APPROVAL"
            else f"MANUAL_ACTION_{st_u}"
        )
        audit_details = {
            "category": row.category,
            "customer": row.customer,
            "notes": notes.strip(),
            "approval_domain": "DEPLOYMENT_AND_SECURITY" if row.category == "DEPLOYMENT_APPROVAL" else "OPERATIONAL_INTELLIGENCE",
        }
        audit_sig = compute_audit_signature(
            user_id=getattr(current_user, "id", None),
            action=audit_action,
            resource_type="MANUAL_ACTION",
            resource_id=row.action_id,
            created_at=now,
            details=audit_details,
        )
        db.add(
            AuditLog(
                user_id=getattr(current_user, "id", None),
                username=current_user.username,
                action=audit_action,
                resource_type="MANUAL_ACTION",
                resource_id=row.action_id,
                details=audit_details,
                created_at=now,
                signature=audit_sig,
                key_id=AuditService.KEY_ID,
            )
        )
        await db.commit()
        CacheService.invalidate_tenant_caches(row.customer)
        return {
            "action_id": row.action_id,
            "status": row.status,
            "resolved_by": row.resolved_by,
            "approval_domain": audit_details["approval_domain"],
        }

    @staticmethod
    def classify_workload_item(row: ManualActionItem) -> Dict[str, Any]:
        """
        Deterministic, explainable workload prioritization and grouping across:
        - security risk
        - incident impact
        - verdict accuracy impact
        - definitive verdict coverage improvement
        - incident recurrence
        - evidence availability
        """
        cat = str(row.category or "").upper().strip()
        prio = str(row.priority or "P3").upper().strip()
        meta = row.metadata_json if isinstance(row.metadata_json, dict) else {}
        inc_impact = int(row.incident_coverage_impact or 0)
        aff_rules = [str(r) for r in (row.affected_rules_json or []) if str(r).strip()]
        aff_incs = [str(i) for i in (row.affected_incidents_json or []) if str(i).strip()]
        estimated_benefiting = max(inc_impact, len(aff_incs))

        cat_security_weight = {
            "DEPLOYMENT_APPROVAL": 10.0,
            "ORGANIZATIONAL_AUTHORIZATION": 8.0,
            "FORTISIEM_DEPENDENCY_GAP": 8.0,
            "RULE_CONTRACT_CERTIFICATION": 6.0,
            "MISSING_AUTHORITATIVE_EVIDENCE": 6.0,
            "UNSUPPORTED_RULE_SEMANTICS": 5.0,
            "GROUND_TRUTH_CONFLICT": 5.0,
        }.get(cat, 4.0)
        security_risk_score = {"P0": 40.0, "P1": 26.0, "P2": 14.0, "P3": 6.0}.get(prio, 4.0) + cat_security_weight
        incident_impact_score = round(min(estimated_benefiting * 2.5, 45.0), 2)
        verdict_accuracy_impact_score = {
            "RULE_CONTRACT_CERTIFICATION": 18.0,
            "UNSUPPORTED_RULE_SEMANTICS": 16.0,
            "MISSING_AUTHORITATIVE_EVIDENCE": 16.0,
            "FORTISIEM_DEPENDENCY_GAP": 15.0,
            "ORGANIZATIONAL_AUTHORIZATION": 14.0,
            "GROUND_TRUTH_CONFLICT": 12.0,
            "DEPLOYMENT_APPROVAL": 8.0,
        }.get(cat, 10.0)
        definitive_coverage_impact_score = (
            round(min(estimated_benefiting * 1.5, 30.0), 2)
            if cat in (
                "MISSING_AUTHORITATIVE_EVIDENCE",
                "FORTISIEM_DEPENDENCY_GAP",
                "ORGANIZATIONAL_AUTHORIZATION",
                "RULE_CONTRACT_CERTIFICATION",
                "UNSUPPORTED_RULE_SEMANTICS",
            )
            else 4.0
        )
        recurrence = max(1, len(aff_incs), len(aff_rules))
        incident_recurrence_score = round(min(recurrence * 1.5, 25.0), 2)

        rule_scope = ",".join(sorted(aff_rules)[:3]) or "ALL_RULES"
        entity_scope = "NONE"
        auth_scope = str(meta.get("activity_scope") or "N/A")
        evidence_req = str(row.required_evidence or "")[:80]

        if cat == "RULE_CONTRACT_CERTIFICATION":
            eq_key = str(meta.get("equivalence_group_key") or (aff_rules[0] if aff_rules else row.dedup_key))
            group_key = f"{row.customer}|CERT|{eq_key}"
            auth_scope = eq_key
            if meta.get("batch_eligible"):
                w_cls = "REQUIRES_ADMINISTRATOR_DECISION"
                evidence_availability_score = 16.0
            elif "UNVERIFIED" in str(row.blocking_reason or "").upper() or "MACHINE" in str(row.blocking_reason or "").upper():
                w_cls = "AUTOMATICALLY_VERIFIABLE"
                evidence_availability_score = 20.0
            else:
                w_cls = "REQUIRES_ADMINISTRATOR_DECISION"
                evidence_availability_score = 10.0
        elif cat == "FORTISIEM_DEPENDENCY_GAP":
            dep_id = str(meta.get("dependency_identifier") or row.dedup_key)
            group_key = f"{row.customer}|DEP|{dep_id}"
            entity_scope = dep_id
            dep_type = str(meta.get("dependency_type") or "").upper()
            if dep_type in ("NETWORK_GROUP", "REFERENCE_LIST", "EVENT_GROUP"):
                w_cls = "AUTOMATICALLY_RECOVERABLE"
                evidence_availability_score = 18.0
            else:
                w_cls = "REQUIRES_AUTHORITATIVE_EVIDENCE"
                evidence_availability_score = 8.0
        elif cat == "MISSING_AUTHORITATIVE_EVIDENCE":
            group_key = f"{row.customer}|EVID|{rule_scope}"
            w_cls = "AUTOMATICALLY_RECOVERABLE" if int(meta.get("snapshot_count") or 0) > 0 else "REQUIRES_AUTHORITATIVE_EVIDENCE"
            evidence_availability_score = 18.0 if int(meta.get("snapshot_count") or 0) > 0 else 6.0
        elif cat == "ORGANIZATIONAL_AUTHORIZATION":
            ctype = str(meta.get("context_type") or "CUSTOMER_EXCEPTION")
            ents = sorted(str(e) for e in (meta.get("observed_entities") or []) if str(e).strip())
            entity_scope = "|".join(ents[:3]) or "TENANT_WIDE"
            auth_scope = f"{ctype}:{str(meta.get('activity_scope') or rule_scope)}"
            group_key = f"{row.customer}|ORG|{ctype}|{entity_scope}"
            if meta.get("record_ids"):
                w_cls = "REQUIRES_ADMINISTRATOR_DECISION"
                evidence_availability_score = 14.0
            else:
                w_cls = "REQUIRES_AUTHORITATIVE_EVIDENCE"
                evidence_availability_score = 6.0 if not meta.get("reconciled_inventory_count") else 10.0
        elif cat == "UNSUPPORTED_RULE_SEMANTICS":
            bkey = str(meta.get("blocker_key") or row.dedup_key)
            group_key = f"{row.customer}|UNSUP|{bkey}"
            w_cls = "REQUIRES_ENGINEERING_CORRECTION"
            evidence_availability_score = 6.0
        elif cat == "GROUND_TRUTH_CONFLICT":
            group_key = f"{row.customer}|GT_CONFLICT"
            w_cls = "REQUIRES_ENGINEERING_CORRECTION"
            evidence_availability_score = 10.0
        else:
            group_key = f"{row.customer}|{cat}|{row.dedup_key}"
            w_cls = "REQUIRES_ADMINISTRATOR_DECISION"
            evidence_availability_score = 12.0

        score = round(
            security_risk_score
            + incident_impact_score
            + verdict_accuracy_impact_score
            + definitive_coverage_impact_score
            + incident_recurrence_score
            + evidence_availability_score,
            2,
        )
        score_breakdown = {
            "security_risk_score": security_risk_score,
            "incident_impact_score": incident_impact_score,
            "verdict_accuracy_impact_score": verdict_accuracy_impact_score,
            "definitive_coverage_impact_score": definitive_coverage_impact_score,
            "incident_recurrence_score": incident_recurrence_score,
            "evidence_availability_score": evidence_availability_score,
        }
        why_important = (
            f"{prio} {cat.replace('_', ' ').lower()} affecting {estimated_benefiting} estimated incident(s) "
            f"across {len(aff_rules) or 1} rule(s) (recurrence={recurrence}); resolving improves "
            "evidence sufficiency, definitive verdict coverage, and grounding accuracy."
        )
        return {
            "workload_classification": w_cls,
            "equivalence_group": group_key,
            "priority_score": score,
            "score_breakdown": score_breakdown,
            "why_important": why_important,
            "incident_impact": inc_impact,
            "estimated_benefiting_incidents": estimated_benefiting,
            "recurrence_frequency": recurrence,
            "grouping_dimensions": {
                "tenant": row.customer,
                "rule_scope": rule_scope,
                "entity_scope": entity_scope,
                "authorization_scope": auth_scope,
                "evidence_requirements": evidence_req,
            },
        }

    @classmethod
    async def get_workload_optimization_summary(
        cls,
        db: AsyncSession,
        *,
        current_user: Any,
        customer: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Calculates actual open baseline, deterministic workload classifications, grouping by
        tenant/rule/entity/authorization scope/evidence requirements, and priority ranking,
        strictly separating estimates from measured improvements.
        """
        scope = effective_tenant_scope(current_user)
        stmt = select(ManualActionItem)
        if scope is not None:
            if customer and customer != scope:
                raise PermissionError("Cross-tenant workload inspection denied.")
            stmt = stmt.where(ManualActionItem.customer.in_([scope, "GLOBAL"]))
        elif customer and customer != "ALL":
            stmt = stmt.where(ManualActionItem.customer == customer)

        rows = (await db.execute(stmt)).scalars().all()
        open_rows = [r for r in rows if r.status == "OPEN"]
        auto_resolved_rows = [r for r in rows if r.status == "AUTO_RESOLVED"]
        resolved_rows = [r for r in rows if r.status in ("RESOLVED", "DISMISSED")]

        by_category: Dict[str, int] = defaultdict(int)
        by_classification: Dict[str, int] = defaultdict(int)
        groups: Dict[str, Dict[str, Any]] = {}
        prioritized_items: List[Dict[str, Any]] = []
        duplicate_identified_count = 0

        for r in open_rows:
            by_category[r.category] += 1
            info = cls.classify_workload_item(r)
            w_cls = info["workload_classification"]
            eq_grp = info["equivalence_group"]
            if eq_grp in groups:
                duplicate_identified_count += 1
                eff_cls = "DUPLICATE_OR_SUPERSEDED"
            else:
                eff_cls = w_cls
            by_classification[eff_cls] += 1

            gdim = info["grouping_dimensions"]
            grp = groups.setdefault(
                eq_grp,
                {
                    "equivalence_group": eq_grp,
                    "customer": r.customer,
                    "category": r.category,
                    "primary_action_id": r.action_id,
                    "action_ids": [],
                    "action_count": 0,
                    "max_priority_score": info["priority_score"],
                    "score_breakdown": info["score_breakdown"],
                    "why_important": info["why_important"],
                    "total_incident_impact": 0,
                    "estimated_benefiting_incidents": 0,
                    "impact_basis": "ESTIMATE_FROM_SCOPE",
                    "rule_scope": gdim["rule_scope"],
                    "entity_scope": gdim["entity_scope"],
                    "authorization_scope": gdim["authorization_scope"],
                    "evidence_requirements": gdim["evidence_requirements"],
                    "workload_classification": w_cls,
                    "title": r.title,
                },
            )
            grp["action_ids"].append(r.action_id)
            grp["action_count"] += 1
            if info["priority_score"] > grp["max_priority_score"]:
                grp["max_priority_score"] = info["priority_score"]
                grp["score_breakdown"] = info["score_breakdown"]
            grp["total_incident_impact"] += int(r.incident_coverage_impact or 0)
            grp["estimated_benefiting_incidents"] += int(info["estimated_benefiting_incidents"])

            meta_r = r.metadata_json if isinstance(r.metadata_json, dict) else {}
            prioritized_items.append({
                "action_id": r.action_id,
                "customer": r.customer,
                "category": r.category,
                "priority": r.priority,
                "title": r.title,
                "workload_classification": eff_cls,
                "equivalence_group": eq_grp,
                "priority_score": info["priority_score"],
                "score_breakdown": info["score_breakdown"],
                "why_important": info["why_important"],
                "incident_coverage_impact": int(r.incident_coverage_impact or 0),
                "estimated_benefiting_incidents": info["estimated_benefiting_incidents"],
                "impact_basis": "ESTIMATE_FROM_SCOPE",
                "measured_improvement": meta_r.get("measured_impact"),
                "affected_rules_count": len(r.affected_rules_json or []),
            })

        prioritized_items.sort(key=lambda x: (-x["priority_score"], x["action_id"]))
        grouped_clusters = sorted(
            groups.values(),
            key=lambda g: (-g["max_priority_score"], -g["action_count"], g["equivalence_group"]),
        )

        measured_re_eval_incidents = 0
        measured_sufficiency_gain = 0
        measured_definitive_gain = 0
        for r in rows:
            mi = (r.metadata_json or {}).get("measured_impact") if isinstance(r.metadata_json, dict) else None
            if isinstance(mi, dict):
                measured_re_eval_incidents += int(mi.get("re_evaluated_count") or 0)
                measured_sufficiency_gain += int(mi.get("evidence_sufficiency_delta") or 0)
                measured_definitive_gain += int(mi.get("definitive_verdict_coverage_delta") or 0)

        return {
            "baseline_counts": {
                "total_actions": len(rows),
                "open_actions": len(open_rows),
                "auto_resolved_actions": len(auto_resolved_rows),
                "human_resolved_actions": len(resolved_rows),
                "open_by_category": dict(by_category),
            },
            "workload_classification_counts": dict(by_classification),
            "actual_workload_reduction": {
                "verified_auto_resolved_count": len(auto_resolved_rows),
                "verified_human_resolved_count": len(resolved_rows),
                "note": "Actual workload reduction reflects only authoritatively verified resolutions; unresolved items are never auto-closed on discovery absence.",
            },
            "measured_verdict_impact": {
                "re_evaluated_incidents": measured_re_eval_incidents,
                "evidence_sufficiency_delta": measured_sufficiency_gain,
                "definitive_verdict_coverage_delta": measured_definitive_gain,
                "impact_basis": "MEASURED_POST_RESOLUTION",
            },
            "grouping_and_deduplication": {
                "raw_open_actions": len(open_rows),
                "grouped_equivalent_clusters": len(grouped_clusters),
                "duplicate_or_equivalent_actions_identified": duplicate_identified_count,
                "effective_admin_review_units": len(grouped_clusters),
                "estimated_total_benefiting_incidents": sum(g["estimated_benefiting_incidents"] for g in grouped_clusters),
                "impact_basis": "ESTIMATE_FROM_SCOPE",
            },
            "grouped_clusters": grouped_clusters[:50],
            "top_prioritized_actions": prioritized_items[:50],
        }

    @staticmethod
    def reset_source_cooldown() -> None:
        _UNAVAILABLE_SOURCE_COOLDOWN.clear()

    @classmethod
    async def execute_safe_targeted_recovery(
        cls,
        db: AsyncSession,
        *,
        current_user: Any,
        customer: Optional[str] = None,
        action_ids: Optional[List[str]] = None,
        allow_live_siem_query: bool = False,
        dry_run: bool = True,
    ) -> Dict[str, Any]:
        """
        Attempts safe read-only recovery across existing FortiSIEM connectors (bounded by
        unavailable-source cooldown), imported rule XML/dependencies, organizational context
        records, asset/network inventories, incident telemetry, and preserved snapshots.
        Records provenance and recovery results; escalates only genuinely unresolved items.
        NEVER fabricates evidence, NEVER repeatedly queries unavailable sources, and NEVER
        auto-resolves reopened org authorization gaps without newer explicit authorization.
        """
        if not is_platform_admin(current_user):
            raise PermissionError("Only Administrators may run targeted action recovery.")
        now = utc_now()
        now_iso = now.isoformat()
        now_naive = to_naive_utc(now) or now

        stmt = select(ManualActionItem).where(ManualActionItem.status == "OPEN")
        if customer and customer != "ALL":
            stmt = stmt.where(ManualActionItem.customer == customer)
        if action_ids:
            clean_aids = [str(a).strip() for a in action_ids if str(a).strip()]
            if clean_aids:
                stmt = stmt.where(ManualActionItem.action_id.in_(clean_aids))
        open_items = (await db.execute(stmt)).scalars().all()

        recovered_actions: List[Dict[str, Any]] = []
        enriched_actions: List[Dict[str, Any]] = []
        escalated_actions: List[Dict[str, Any]] = []
        skipped_protected: List[Dict[str, Any]] = []
        skipped_unavailable_sources: List[Dict[str, Any]] = []

        all_deps_raw = (await db.execute(select(RuleDependency))).scalars().all()
        all_deps = {
            f"DEP:{d.siem_instance_id}:{d.dependency_identifier}": d
            for d in all_deps_raw
        }
        all_deps_ci = {
            f"DEP:{d.siem_instance_id}:{d.dependency_identifier}".lower(): d
            for d in all_deps_raw
        }
        escalation_by_category: Dict[str, int] = defaultdict(int)
        escalation_by_priority: Dict[str, int] = defaultdict(int)
        escalation_by_root_cause: Dict[str, int] = defaultdict(int)
        from app.services.audit_service import AuditService, compute_audit_signature
        actor_uname = getattr(current_user, "username", "system_recovery")
        actor_uid = getattr(current_user, "id", None)
        contract_rows = (
            await db.execute(
                select(Rule, RuleContractRecord).join(
                    RuleContractRecord,
                    (RuleContractRecord.rule_db_id == Rule.id) & (RuleContractRecord.is_active.is_(True)),
                )
            )
        ).all()
        contract_by_rule: Dict[str, Tuple[Rule, RuleContractRecord]] = {
            str(r.rule_id): (r, rec) for r, rec in contract_rows if r.rule_id
        }
        present_snaps = {
            (str(s.customer or "DEFAULT"), str(s.fortisiem_incident_id)): s
            for s in (
                await db.execute(
                    select(EvidencePreservationSnapshot).where(
                        EvidencePreservationSnapshot.raw_event_count > 0
                    )
                )
            ).scalars().all()
        }
        org_rows = list((await db.execute(select(OrganizationalContextRecord))).scalars().all())
        inventory_by_cust: Dict[str, List[OrganizationalContextRecord]] = defaultdict(list)
        explicit_auth_by_cust: Dict[str, List[OrganizationalContextRecord]] = defaultdict(list)
        for o in org_rows:
            if o.approval_status != "APPROVED":
                continue
            if o.valid_until and o.valid_until < now:
                continue
            if OrganizationalContextService.classify_authorization_classification(o.context_type, o.metadata_json) == "VERIFIED_INVENTORY":
                inventory_by_cust[o.customer].append(o)
            elif o.verification_status == "VERIFIED" and OrganizationalContextService.has_verified_structured_provenance(o)[0]:
                explicit_auth_by_cust[o.customer].append(o)

        for row in open_items:
            meta = dict(row.metadata_json or {})
            sources_checked: List[str] = []
            sources_succeeded: List[str] = []
            recovered_refs: List[str] = []
            unresolved_reqs: List[str] = []
            local_skipped_sources: List[str] = []

            if row.category == "DEPLOYMENT_APPROVAL":
                skipped_protected.append({"action_id": row.action_id, "reason": "Deployment and security approvals require separate explicit authorization."})
                continue

            if row.category == "UNSUPPORTED_RULE_SEMANTICS":
                sources_checked.extend(["IMPORTED_RULE_XML", "RULE_CONTRACT_STORE"])
                aff_rules = [str(x).strip() for x in (row.affected_rules_json or []) if str(x).strip()]
                verified_rules = []
                for rk in aff_rules:
                    pair = contract_by_rule.get(rk)
                    if pair and (pair[0].raw_rule_text or pair[0].pattern_logic):
                        sources_succeeded.append("IMPORTED_RULE_XML")
                        if str(pair[1].approval_state or "").upper() in ("CERTIFIED", "APPROVED"):
                            verified_rules.append(rk)
                if aff_rules and len(verified_rules) == len(aff_rules):
                    can_recover = True
                    recovery_reason = f"Rule contracts verified certified for all {len(aff_rules)} rule(s)."
                else:
                    can_recover = False
                    recovery_reason = ""
                    unresolved_reqs.append("Authoritative FortiSIEM XML or semantic operator mapping still required.")
                    skipped_protected.append({"action_id": row.action_id, "reason": "Unsupported rule semantics cannot be bulk-certified."})
            elif row.category == "ORGANIZATIONAL_AUTHORIZATION":
                sources_checked.extend(["EXISTING_ORG_CONTEXT", "ASSET_AND_NETWORK_INVENTORY", "INCIDENT_TELEMETRY"])
                inv_recs = inventory_by_cust.get(row.customer, [])
                obs_ents = [str(e).strip() for e in (meta.get("observed_entities") or []) if str(e).strip()]
                inv_matches = [
                    {"id": ir.id, "type": ir.context_type, "value": ir.context_value, "pattern": ir.match_pattern}
                    for ir in inv_recs
                    if any(
                        e.lower() in {str(ir.match_pattern or "").lower(), str(ir.context_value or "").lower()}
                        for e in obs_ents
                    )
                ]
                if inv_matches:
                    sources_succeeded.append("ASSET_AND_NETWORK_INVENTORY")
                    recovered_refs.extend([f"INV:{m['id']}" for m in inv_matches[:10]])

                # Reopened gaps MUST NOT auto-resolve unless newer post-reopen EXPLICIT_AUTHORIZATION exists
                reopened_at = _last_reopen_timestamp(row.audit_history_json, meta)
                ctype_i = str(meta.get("context_type") or "").upper().strip()
                auth_candidates = [
                    ar for ar in explicit_auth_by_cust.get(row.customer, [])
                    if (not ctype_i or str(ar.context_type or "").upper() == ctype_i)
                    and (
                        reopened_at is None
                        or (
                            to_naive_utc(ar.approved_at or ar.updated_at or ar.created_at) is not None
                            and to_naive_utc(ar.approved_at or ar.updated_at or ar.created_at) > reopened_at
                        )
                    )
                ]
                covered_by_auth = False
                if obs_ents and auth_candidates:
                    covered_by_auth = all(
                        any(
                            ent.lower() in {
                                str(ar.match_pattern or "").lower(),
                                str(ar.context_value or "").lower(),
                                *[str(x).lower() for x in ((ar.metadata_json or {}).get("allowed_ips") or [])],
                            }
                            for ar in auth_candidates
                        )
                        for ent in obs_ents
                    )
                if covered_by_auth and reopened_at is None:
                    can_recover = True
                    sources_succeeded.append("EXISTING_ORG_CONTEXT")
                    recovery_reason = f"Verified EXPLICIT_AUTHORIZATION record covers all {len(obs_ents)} entity(ies)."
                else:
                    can_recover = False
                    recovery_reason = ""
                    unresolved_reqs.append(
                        "Explicit human attestation and ITSM/scanner authorization evidence required (inventory is non-authorizing)."
                    )
                    skipped_protected.append({
                        "action_id": row.action_id,
                        "reason": "Organizational authorization requires explicit human attestation/evidence.",
                    })
                    prev_enriched = int((meta.get("recovery_provenance") or {}).get("known_inventory_matches") or 0)
                    if inv_matches:
                        enriched_actions.append({
                            "action_id": row.action_id,
                            "customer": row.customer,
                            "known_inventory_matches": len(inv_matches),
                            "inventory_grants_authorization": False,
                        })
                        if not dry_run and prev_enriched != len(inv_matches):
                            enr_details = {
                                "customer": row.customer,
                                "category": row.category,
                                "known_inventory_matches": len(inv_matches),
                                "inventory_grants_authorization": False,
                                "recovered_refs": recovered_refs[:10],
                            }
                            db.add(
                                AuditLog(
                                    user_id=actor_uid,
                                    username=actor_uname,
                                    action="MANUAL_ACTION_SAFE_RECOVERY_ENRICHED",
                                    resource_type="MANUAL_ACTION",
                                    resource_id=row.action_id,
                                    details=enr_details,
                                    created_at=now,
                                    signature=compute_audit_signature(
                                        user_id=actor_uid,
                                        action="MANUAL_ACTION_SAFE_RECOVERY_ENRICHED",
                                        resource_type="MANUAL_ACTION",
                                        resource_id=row.action_id,
                                        created_at=now,
                                        details=enr_details,
                                    ),
                                    key_id=AuditService.KEY_ID,
                                )
                            )
            elif row.category == "RULE_CONTRACT_CERTIFICATION":
                sources_checked.extend(["IMPORTED_RULE_XML", "RULE_CONTRACT_STORE", "VERIFIED_RULE_DEPENDENCIES"])
                aff_rules = [str(x).strip() for x in (row.affected_rules_json or []) if str(x).strip()]
                if aff_rules and all(
                    rk in contract_by_rule and str(contract_by_rule[rk][1].approval_state or "").upper() in ("CERTIFIED", "APPROVED")
                    for rk in aff_rules
                ):
                    can_recover = True
                    sources_succeeded.append("RULE_CONTRACT_STORE")
                    recovery_reason = f"All {len(aff_rules)} rule contract(s) verified CERTIFIED."
                else:
                    can_recover = False
                    recovery_reason = ""
                    unresolved_reqs.append("Human contract certification signoff required.")
            elif row.category == "FORTISIEM_DEPENDENCY_GAP":
                sources_checked.extend(["VERIFIED_RULE_DEPENDENCIES", "IMPORTED_RULE_XML"])
                dk_str = str(row.dedup_key or "")
                dep = all_deps.get(dk_str) or all_deps_ci.get(dk_str.lower())
                if dep is not None and dep.resolution_status == "RESOLVED" and (
                    dep.membership_available or str((dep.metadata_json or {}).get("verification_status") or "").upper() == "VERIFIED_EMPTY"
                ):
                    can_recover = True
                    sources_succeeded.append("VERIFIED_RULE_DEPENDENCIES")
                    recovered_refs.append(f"DEP:{dep.dependency_identifier}")
                    recovery_reason = f"Dependency '{dep.dependency_identifier}' verified RESOLVED in RuleDependency store."
                else:
                    can_recover = False
                    recovery_reason = ""
                    unresolved_reqs.append(f"FortiSIEM CMDB/watchlist export required for {meta.get('dependency_identifier') or row.dedup_key}.")
            elif row.category == "MISSING_AUTHORITATIVE_EVIDENCE":
                sources_checked.extend(["EVIDENCE_PRESERVATION_SNAPSHOTS", "INCIDENT_TELEMETRY"])
                aff_incs = [str(x) for x in (row.affected_incidents_json or []) if str(x).strip()]
                if aff_incs and all((row.customer, fid) in present_snaps for fid in aff_incs):
                    can_recover = True
                    sources_succeeded.append("EVIDENCE_PRESERVATION_SNAPSHOTS")
                    recovered_refs.extend([f"SNAP:{fid}" for fid in aff_incs[:10]])
                    recovery_reason = f"Preserved raw event snapshots verified present for all {len(aff_incs)} affected incident(s)."
                else:
                    # Attempt read-only local/connector recovery once (respecting cooldown on unavailable sources)
                    src_key = f"FORTISIEM_CONNECTOR:{row.customer}"
                    cool = _UNAVAILABLE_SOURCE_COOLDOWN.get(src_key)
                    if cool and (now_naive - cool["failed_at"]).total_seconds() < _SOURCE_COOLDOWN_SECONDS:
                        local_skipped_sources.append(src_key)
                        skipped_unavailable_sources.append({"action_id": row.action_id, "source": src_key, "reason": cool["reason"]})
                        can_recover = False
                        recovery_reason = ""
                        unresolved_reqs.append(f"Skipped unavailable source '{src_key}' within cooldown ({cool['reason']}).")
                    else:
                        from app.services.agents.agent_investigate import EvidencePreservationService

                        sources_checked.append("FORTISIEM_CONNECTOR")
                        rec_res = await EvidencePreservationService.recover_cohort_evidence(
                            db,
                            incident_ids=aff_incs[:50],
                            allow_live_siem_query=allow_live_siem_query,
                            max_incidents=50,
                        )
                        sub_bd = rec_res.get("subclassification_breakdown") or {}
                        if allow_live_siem_query and (sub_bd.get("CONNECTOR_OR_QUERY_FAILURE") or sub_bd.get("PERMISSION_DENIED")):
                            _UNAVAILABLE_SOURCE_COOLDOWN[src_key] = {
                                "failed_at": now_naive,
                                "reason": "Connector or permission failure during read-only query",
                            }
                        if aff_incs and all(
                            item.get("recovery_subclassification") == "EVIDENCE_RECOVERED"
                            for item in (rec_res.get("items") or [])
                        ) and len(rec_res.get("items") or []) >= len(aff_incs):
                            can_recover = True
                            sources_succeeded.append("INCIDENT_TELEMETRY")
                            recovered_refs.extend([f"INC:{fid}" for fid in aff_incs[:10]])
                            recovery_reason = f"Read-only telemetry recovery succeeded for all {len(aff_incs)} incident(s)."
                        else:
                            can_recover = False
                            recovery_reason = ""
                            unresolved_reqs.append(f"Raw events remain unavailable ({dict(sub_bd)}).")
            else:
                can_recover = False
                recovery_reason = ""
                unresolved_reqs.append("Requires human adjudication or review.")

            provenance_entry = {
                "last_recovery_at": now_iso,
                "sources_checked": sorted(set(sources_checked)),
                "sources_succeeded": sorted(set(sources_succeeded)),
                "sources_unavailable_skipped": local_skipped_sources,
                "recovered_evidence_refs": recovered_refs[:20],
                "unresolved_requirements": unresolved_reqs,
                "escalated_to_human": not can_recover,
                "outcome": (
                    "RECOVERED"
                    if can_recover
                    else ("SKIPPED_UNAVAILABLE_SOURCE" if local_skipped_sources else "ESCALATED_TO_HUMAN")
                ),
            }

            if can_recover:
                recovered_actions.append({
                    "action_id": row.action_id,
                    "category": row.category,
                    "customer": row.customer,
                    "reason": recovery_reason,
                    "provenance": provenance_entry,
                })
                if not dry_run:
                    row.status = "AUTO_RESOLVED"
                    row.resolved_by = actor_uname
                    row.resolved_at = now
                    row.resolution_notes = recovery_reason
                    meta["recovery_provenance"] = provenance_entry
                    row.metadata_json = meta
                    hist = list(row.audit_history_json or [])
                    hist.append({
                        "timestamp": now_iso,
                        "actor": actor_uname,
                        "event": "SAFE_TARGETED_RECOVERY",
                        "status": "AUTO_RESOLVED",
                        "reason": recovery_reason,
                    })
                    row.audit_history_json = preserve_reopen_audit_history(hist)
                    db.add(row)
                    rec_details = {
                        "customer": row.customer,
                        "category": row.category,
                        "previous_status": "OPEN",
                        "new_status": "AUTO_RESOLVED",
                        "reason": recovery_reason,
                        "sources_succeeded": provenance_entry["sources_succeeded"],
                        "recovered_evidence_refs": provenance_entry["recovered_evidence_refs"],
                    }
                    db.add(
                        AuditLog(
                            user_id=actor_uid,
                            username=actor_uname,
                            action="MANUAL_ACTION_SAFE_RECOVERY_RESOLVED",
                            resource_type="MANUAL_ACTION",
                            resource_id=row.action_id,
                            details=rec_details,
                            created_at=now,
                            signature=compute_audit_signature(
                                user_id=actor_uid,
                                action="MANUAL_ACTION_SAFE_RECOVERY_RESOLVED",
                                resource_type="MANUAL_ACTION",
                                resource_id=row.action_id,
                                created_at=now,
                                details=rec_details,
                            ),
                            key_id=AuditService.KEY_ID,
                        )
                    )
            else:
                escalation_by_category[str(row.category or "UNKNOWN")] += 1
                escalation_by_priority[str(row.priority or "P3")] += 1
                if row.category == "RULE_CONTRACT_CERTIFICATION":
                    rc_key = (
                        "DORMANT_P3_RULE_CONTRACT"
                        if str(row.priority or "") == "P3" and int(row.incident_coverage_impact or 0) == 0
                        else "ACTIVE_RULE_CONTRACT_CERTIFICATION"
                    )
                elif row.category == "FORTISIEM_DEPENDENCY_GAP":
                    rc_key = "SIEM_REST_GROUP_EXPORT_REQUIRED"
                elif row.category == "ORGANIZATIONAL_AUTHORIZATION":
                    rc_key = "MISSING_HUMAN_ORG_AUTHORIZATION"
                elif row.category == "UNSUPPORTED_RULE_SEMANTICS":
                    rc_key = "UNSUPPORTED_OPERATOR"
                elif row.category == "MISSING_AUTHORITATIVE_EVIDENCE":
                    rc_key = "SIEM_EVENT_PERMISSION_OR_RETENTION"
                else:
                    rc_key = f"OTHER_{row.category}"
                escalation_by_root_cause[rc_key] += 1

                if row.category == "ORGANIZATIONAL_AUTHORIZATION" and inv_matches:
                    provenance_entry["known_inventory_matches"] = len(inv_matches)

                escalated_actions.append({
                    "action_id": row.action_id,
                    "category": row.category,
                    "customer": row.customer,
                    "unresolved_requirements": unresolved_reqs,
                })
                if not dry_run:
                    meta["recovery_provenance"] = provenance_entry
                    row.metadata_json = meta
                    db.add(row)

        if not dry_run and (recovered_actions or escalated_actions or enriched_actions):
            batch_details = {
                "customer": customer or "ALL",
                "allow_live_siem_query": bool(allow_live_siem_query),
                "recovered_count": len(recovered_actions),
                "enriched_count": len(enriched_actions),
                "escalated_count": len(escalated_actions),
                "protected_skipped_count": len(skipped_protected),
                "escalation_breakdown": {
                    "by_category": dict(escalation_by_category),
                    "by_priority": dict(escalation_by_priority),
                    "by_root_cause": dict(escalation_by_root_cause),
                },
            }
            db.add(
                AuditLog(
                    user_id=actor_uid,
                    username=actor_uname,
                    action="MANUAL_ACTION_SAFE_RECOVERY_EXECUTED",
                    resource_type="MANUAL_ACTION_BATCH",
                    resource_id=customer or "ALL",
                    details=batch_details,
                    created_at=now,
                    signature=compute_audit_signature(
                        user_id=actor_uid,
                        action="MANUAL_ACTION_SAFE_RECOVERY_EXECUTED",
                        resource_type="MANUAL_ACTION_BATCH",
                        resource_id=customer or "ALL",
                        created_at=now,
                        details=batch_details,
                    ),
                    key_id=AuditService.KEY_ID,
                )
            )
            await db.commit()

        return {
            "dry_run": dry_run,
            "recovered_count": len(recovered_actions),
            "recovered_actions": recovered_actions,
            "enriched_count": len(enriched_actions),
            "enriched_actions": enriched_actions,
            "escalated_count": len(escalated_actions),
            "escalated_actions": escalated_actions[:50],
            "escalation_breakdown": {
                "by_category": dict(escalation_by_category),
                "by_priority": dict(escalation_by_priority),
                "by_root_cause": dict(escalation_by_root_cause),
            },
            "skipped_unavailable_sources": skipped_unavailable_sources,
            "protected_skipped_count": len(skipped_protected),
        }

    @staticmethod
    def _is_complete_duplicate_coverage(candidate: Any, open_gap: Any) -> bool:
        """
        Validates whether an active OPEN ManualActionItem completely supersedes a
        candidate across tenant, category, context_type, activity_scope, rules,
        entities, and incidents. Returns False on any partial or uncertain coverage.
        """
        c_cust = str(getattr(candidate, "customer", "") or "").strip()
        o_cust = str(getattr(open_gap, "customer", "") or "").strip()
        if not c_cust or c_cust != o_cust or getattr(candidate, "action_id", None) == getattr(open_gap, "action_id", None):
            return False

        c_cat = str(getattr(candidate, "category", "") or "ORGANIZATIONAL_AUTHORIZATION").upper().strip()
        o_cat = str(getattr(open_gap, "category", "") or "ORGANIZATIONAL_AUTHORIZATION").upper().strip()
        if c_cat != o_cat or c_cat == "DEPLOYMENT_APPROVAL":
            return False

        c_meta = getattr(candidate, "metadata_json", None) if isinstance(getattr(candidate, "metadata_json", None), dict) else {}
        o_meta = getattr(open_gap, "metadata_json", None) if isinstance(getattr(open_gap, "metadata_json", None), dict) else {}
        c_rules = {str(x).strip() for x in (getattr(candidate, "affected_rules_json", None) or []) if str(x).strip()}
        o_rules = {str(x).strip() for x in (getattr(open_gap, "affected_rules_json", None) or []) if str(x).strip()}
        c_ents = {str(x).strip() for x in (c_meta.get("observed_entities") or []) if str(x).strip()}
        o_ents = {str(x).strip() for x in (o_meta.get("observed_entities") or []) if str(x).strip()}
        c_incs = {str(x).strip() for x in (getattr(candidate, "affected_incidents_json", None) or []) if str(x).strip()}
        o_incs = {str(x).strip() for x in (getattr(open_gap, "affected_incidents_json", None) or []) if str(x).strip()}

        if not (c_rules or c_ents or c_incs):
            return False

        if c_cat == "ORGANIZATIONAL_AUTHORIZATION":
            c_ctype = str(c_meta.get("context_type") or "").upper().strip()
            o_ctype = str(o_meta.get("context_type") or "").upper().strip()
            if not c_ctype or c_ctype != o_ctype:
                return False
            c_scope = str(c_meta.get("activity_scope") or "").strip()
            o_scope = str(o_meta.get("activity_scope") or "").strip()
            if c_scope == "TENANT_WIDE" and o_scope != "TENANT_WIDE":
                return False
            if c_scope and not o_scope:
                if not (c_rules and c_rules.issubset(o_rules)):
                    return False
            elif c_scope and o_scope and c_scope != o_scope and o_scope != "TENANT_WIDE":
                c_scope_set = {x.strip() for x in c_scope.split(",") if x.strip()}
                o_scope_set = {x.strip() for x in o_scope.split(",") if x.strip()}
                if not c_scope_set.issubset(o_scope_set):
                    return False
            # If superseding gap tracks specific entities and candidate has none, keep candidate open as uncertain
            if o_ents and not c_ents:
                return False
        else:
            for sub_key in ("equivalence_group_key", "dependency_identifier", "blocker_key"):
                cv = str(c_meta.get(sub_key) or "").strip()
                ov = str(o_meta.get(sub_key) or "").strip()
                if (cv or ov) and cv != ov:
                    return False

        if c_rules and not c_rules.issubset(o_rules):
            return False
        if not c_rules and o_rules and not (c_ents and c_incs):
            return False
        if c_ents and not c_ents.issubset(o_ents):
            return False
        if c_incs and not c_incs.issubset(o_incs):
            return False
        return True

    @classmethod
    async def classify_historical_auto_resolved_org_gaps(
        cls,
        db: AsyncSession,
        *,
        current_user: Any,
        customer: Optional[str] = None,
        gap_rows: Optional[List[ManualActionItem]] = None,
    ) -> Dict[str, Any]:
        """
        Non-destructive reconciliation classifier for historical AUTO_RESOLVED
        ORGANIZATIONAL_AUTHORIZATION gaps (e.g., the 29 historical Phase 1a gaps).

        Classifies each strictly into:
        - VALID_RESOLUTION
        - DUPLICATE_OR_OBSOLETE (missing entity details alone NEVER prove obsolescence)
        - STILL_UNRESOLVED
        - INSUFFICIENT_HISTORICAL_EVIDENCE

        NEVER modifies or reopens live records automatically.
        """
        scope = effective_tenant_scope(current_user)
        if gap_rows is None:
            stmt = select(ManualActionItem).where(
                ManualActionItem.category == "ORGANIZATIONAL_AUTHORIZATION",
                ManualActionItem.status == "AUTO_RESOLVED",
            )
            if scope is not None:
                if customer and customer != scope:
                    raise PermissionError("Cross-tenant historical gap inspection denied.")
                stmt = stmt.where(ManualActionItem.customer == scope)
            elif customer and customer != "ALL":
                stmt = stmt.where(ManualActionItem.customer == customer)
            target_gaps = list((await db.execute(stmt)).scalars().all())
        else:
            target_gaps = [
                g for g in gap_rows
                if (scope is None or g.customer == scope)
                and (not customer or customer == "ALL" or g.customer == customer)
            ]

        now = utc_now()
        org_rows = list((await db.execute(select(OrganizationalContextRecord))).scalars().all())
        open_org_gaps = list(
            (
                await db.execute(
                    select(ManualActionItem).where(
                        ManualActionItem.category == "ORGANIZATIONAL_AUTHORIZATION",
                        ManualActionItem.status == "OPEN",
                    )
                )
            ).scalars().all()
        )
        active_rule_ids = {
            str(r) for r in (await db.execute(select(Rule.rule_id))).scalars().all() if r
        }

        approved_explicit = [
            o for o in org_rows
            if o.approval_status == "APPROVED"
            and o.verification_status == "VERIFIED"
            and not (o.valid_until and o.valid_until < now)
            and OrganizationalContextService.classify_authorization_classification(o.context_type, o.metadata_json) == "EXPLICIT_AUTHORIZATION"
            and OrganizationalContextService.has_verified_structured_provenance(o)[0]
        ]

        classified: List[Dict[str, Any]] = []
        counts = {
            "VALID_RESOLUTION": 0,
            "DUPLICATE_OR_OBSOLETE": 0,
            "STILL_UNRESOLVED": 0,
            "INSUFFICIENT_HISTORICAL_EVIDENCE": 0,
        }
        disposition_counts = {
            "VALID_RESOLUTION": 0,
            "REOPEN_REQUIRED": 0,
            "INSUFFICIENT_EVIDENCE": 0,
            "DUPLICATE_OR_OBSOLETE": 0,
        }
        disposition_map = {
            "VALID_RESOLUTION": "VALID_RESOLUTION",
            "STILL_UNRESOLVED": "REOPEN_REQUIRED",
            "INSUFFICIENT_HISTORICAL_EVIDENCE": "INSUFFICIENT_EVIDENCE",
            "DUPLICATE_OR_OBSOLETE": "DUPLICATE_OR_OBSOLETE",
        }
        grouped_buckets: Dict[tuple, Dict[str, Any]] = {}

        for g in target_gaps:
            meta = g.metadata_json if isinstance(g.metadata_json, dict) else {}
            ctype = str(meta.get("context_type") or "").upper().strip()
            obs_entities = [str(e).strip() for e in (meta.get("observed_entities") or []) if str(e).strip()]
            aff_rules = [str(r).strip() for r in (g.affected_rules_json or []) if str(r).strip()]
            aff_incs = [str(i).strip() for i in (g.affected_incidents_json or []) if str(i).strip()]

            # 1. Check if authoritative DB actually holds a verified covering EXPLICIT_AUTHORIZATION
            matching_auth = [
                o for o in approved_explicit
                if o.customer == g.customer
                and (not ctype or str(o.context_type or "").upper() == ctype)
            ]
            valid_covered = False
            if matching_auth:
                if obs_entities:
                    valid_covered = all(
                        any(
                            str(e).lower() in {
                                str(o.match_pattern or "").lower(),
                                str(o.context_value or "").lower(),
                                *[str(x).lower() for x in ((o.metadata_json or {}).get("allowed_ips") or [])],
                            }
                            for o in matching_auth
                        )
                        for e in obs_entities
                    )
                elif aff_rules:
                    valid_covered = any(
                        not ((o.metadata_json or {}).get("allowed_rules"))
                        or set(aff_rules).issubset(set(str(x) for x in ((o.metadata_json or {}).get("allowed_rules") or [])))
                        for o in matching_auth
                    )

            superseding_open = None
            if valid_covered:
                cls_label = "VALID_RESOLUTION"
                rec_action = "KEEP_RESOLVED"
                rationale = "Authoritative provenance-verified EXPLICIT_AUTHORIZATION covers tenant/entities/rules."
            else:
                # 2. Check if superseding active OPEN MA-ORG gap completely covers tenant, type, scope, rules, entities & incidents
                superseding_open = next(
                    (
                        og for og in open_org_gaps
                        if cls._is_complete_duplicate_coverage(g, og)
                    ),
                    None,
                )
                rules_all_retired = bool(aff_rules) and bool(active_rule_ids) and not any(r in active_rule_ids for r in aff_rules)
                if superseding_open is not None:
                    cls_label = "DUPLICATE_OR_OBSOLETE"
                    rec_action = "MARK_DUPLICATE"
                    rationale = f"Superseded by active OPEN gap {superseding_open.action_id} covering identical scope/rules."
                elif rules_all_retired:
                    cls_label = "DUPLICATE_OR_OBSOLETE"
                    rec_action = "MARK_DUPLICATE"
                    rationale = "All referenced rules are no longer present in active rule catalog."
                elif not aff_rules and not aff_incs and not obs_entities:
                    # Missing entity details alone do NOT prove obsolescence; missing all metadata -> insufficient historical evidence
                    cls_label = "INSUFFICIENT_HISTORICAL_EVIDENCE"
                    rec_action = "REDISCOVER_EVIDENCE"
                    rationale = "Missing rules, incidents, and entity metadata; requires scoped re-discovery rather than assuming obsolescence."
                elif not obs_entities and (not ctype or not aff_rules):
                    cls_label = "INSUFFICIENT_HISTORICAL_EVIDENCE"
                    rec_action = "REDISCOVER_EVIDENCE"
                    rationale = "Incomplete historical rule/context metadata (missing entities alone never prove obsolescence); schedule scoped re-discovery."
                else:
                    cls_label = "STILL_UNRESOLVED"
                    rec_action = "REOPEN_SELECTIVE"
                    rationale = "No covering EXPLICIT_AUTHORIZATION and no superseding OPEN gap; selective reopen recommended."

            counts[cls_label] += 1
            disp_label = disposition_map.get(cls_label, cls_label)
            disposition_counts[disp_label] = disposition_counts.get(disp_label, 0) + 1
            ev_sources = sorted({
                str(o.source_system or "").strip()
                for o in matching_auth
                if str(o.source_system or "").strip()
            })
            if ev_sources:
                ev_source_str = ", ".join(ev_sources)
            elif superseding_open is not None:
                ev_source_str = f"SUPERSEDING_GAP:{superseding_open.action_id}"
            else:
                ev_source_str = "NONE_RECORDED"
            res_notes_s = str(g.resolution_notes or "").strip()
            ctx_type_s = ctype or "UNSET"
            is_reopen_cand = cls_label == "STILL_UNRESOLVED"
            classified.append({
                "action_id": g.action_id,
                "customer": g.customer,
                "priority": g.priority,
                "context_type": ctx_type_s,
                "observed_entities_count": len(obs_entities),
                "observed_entities": obs_entities[:12],
                "affected_rules": aff_rules,
                "affected_incidents_count": len(aff_incs),
                "resolution_notes": res_notes_s,
                "resolved_at": g.resolved_at.isoformat() if g.resolved_at else None,
                "evidence_source": ev_source_str,
                "classification": cls_label,
                "disposition": disp_label,
                "recommended_action": rec_action,
                "rationale": rationale,
                "reopen_candidate": is_reopen_cand,
            })
            gkey = (str(g.customer or "UNKNOWN"), disp_label, ctx_type_s, ev_source_str)
            gb = grouped_buckets.setdefault(
                gkey,
                {
                    "customer": str(g.customer or "UNKNOWN"),
                    "disposition": disp_label,
                    "classification": cls_label,
                    "context_type": ctx_type_s,
                    "evidence_source": ev_source_str,
                    "recommended_action": rec_action,
                    "rationale": rationale,
                    "count": 0,
                    "incidents_impact": 0,
                    "action_ids": [],
                    "reopen_candidate_ids": [],
                },
            )
            gb["count"] += 1
            gb["incidents_impact"] += len(aff_incs)
            gb["action_ids"].append(g.action_id)
            if is_reopen_cand:
                gb["reopen_candidate_ids"].append(g.action_id)

        tenant_groups = sorted(
            grouped_buckets.values(),
            key=lambda x: (x["customer"], x["disposition"], -x["count"], x["context_type"]),
        )
        return {
            "total_inspected": len(classified),
            "classification_counts": counts,
            "disposition_counts": disposition_counts,
            "tenant_groups": tenant_groups,
            "selective_reopen_candidates": [c["action_id"] for c in classified if c["reopen_candidate"]],
            "items": classified,
            "auto_modified": False,
        }

    @classmethod
    async def reopen_selected_org_gaps(
        cls,
        db: AsyncSession,
        *,
        action_ids: List[str],
        current_user: Any,
        approval_reason: str,
    ) -> Dict[str, Any]:
        """
        Selectively reopens ONLY explicitly approved historical AUTO_RESOLVED org gaps
        while preserving and appending to audit_history_json and HMAC AuditLog.
        """
        if not is_platform_admin(current_user):
            raise PermissionError("Only Administrators may reopen historical authorization gaps.")
        clean_reason = str(approval_reason or "").strip()
        if len(clean_reason) < 5:
            raise ValueError("Explicit approval_reason (>= 5 characters) required to reopen gaps.")
        clean_ids = list(dict.fromkeys(str(x).strip() for x in (action_ids or []) if str(x).strip()))
        if not clean_ids:
            raise ValueError("action_ids must not be empty.")

        rows = (
            await db.execute(
                select(ManualActionItem).where(
                    ManualActionItem.action_id.in_(clean_ids),
                    ManualActionItem.category == "ORGANIZATIONAL_AUTHORIZATION",
                )
            )
        ).scalars().all()
        if len(rows) != len(clean_ids):
            found = {r.action_id for r in rows}
            missing = [x for x in clean_ids if x not in found]
            raise ValueError(f"Manual action(s) not found: {', '.join(missing[:5])}")

        now = utc_now()
        now_iso = now.isoformat()
        reopened: List[str] = []
        from app.services.audit_service import AuditService, compute_audit_signature

        for row in rows:
            if row.status == "OPEN":
                continue
            prev_status = row.status
            row.status = "OPEN"
            row.resolved_by = None
            row.resolved_at = None
            row.resolution_notes = ""
            hist = list(row.audit_history_json or [])
            hist.append({
                "timestamp": now_iso,
                "actor": current_user.username,
                "event": "REOPENED_APPROVED_BY_ADMIN",
                "previous_status": prev_status,
                "status": "OPEN",
                "reason": clean_reason,
            })
            row_meta = dict(row.metadata_json or {})
            row_meta["reopened_approved_by_admin_at"] = now_iso
            row.metadata_json = row_meta
            row.audit_history_json = preserve_reopen_audit_history(hist)
            db.add(row)
            audit_details = {"previous_status": prev_status, "reason": clean_reason, "customer": row.customer}
            db.add(
                AuditLog(
                    user_id=getattr(current_user, "id", None),
                    username=current_user.username,
                    action="MANUAL_ACTION_SELECTIVE_REOPEN",
                    resource_type="MANUAL_ACTION",
                    resource_id=row.action_id,
                    details=audit_details,
                    created_at=now,
                    signature=compute_audit_signature(
                        user_id=getattr(current_user, "id", None),
                        action="MANUAL_ACTION_SELECTIVE_REOPEN",
                        resource_type="MANUAL_ACTION",
                        resource_id=row.action_id,
                        created_at=now,
                        details=audit_details,
                    ),
                    key_id=AuditService.KEY_ID,
                )
            )
            reopened.append(row.action_id)

        await db.commit()
        return {
            "reopened_count": len(reopened),
            "reopened_action_ids": reopened,
            "approved_by": current_user.username,
        }

    @classmethod
    async def inspect_duplicate_candidates(
        cls,
        db: AsyncSession,
        *,
        current_user: Any,
        customer: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Inspects OPEN backlog items (including reopened historical duplicate candidates)
        and identifies ONLY verified complete-coverage duplicates. Partial overlaps and
        uncertain records are explicitly marked to KEEP OPEN.
        """
        scope = effective_tenant_scope(current_user)
        stmt = select(ManualActionItem).where(ManualActionItem.status == "OPEN")
        if scope is not None:
            if customer and customer != scope:
                raise PermissionError("Cross-tenant duplicate inspection denied.")
            stmt = stmt.where(ManualActionItem.customer == scope)
        elif customer and customer != "ALL":
            stmt = stmt.where(ManualActionItem.customer == customer)

        open_rows = list((await db.execute(stmt)).scalars().all())
        open_rows.sort(
            key=lambda r: (
                1 if _last_reopen_timestamp(r.audit_history_json) is not None else 0,
                -int(r.incident_coverage_impact or 0),
                to_naive_utc(r.created_at) or datetime.max,
                str(r.action_id),
            )
        )
        rank_by_id = {r.action_id: idx for idx, r in enumerate(open_rows)}

        verified_duplicates: List[Dict[str, Any]] = []
        partial_overlaps: List[Dict[str, Any]] = []
        uncertain_open: List[Dict[str, Any]] = []

        for cand in open_rows:
            c_meta = cand.metadata_json if isinstance(cand.metadata_json, dict) else {}
            if c_meta.get("consolidation_status") == "CONSOLIDATED_DUPLICATE":
                continue
            is_reopened = _last_reopen_timestamp(cand.audit_history_json) is not None
            c_rules = {str(x).strip() for x in (cand.affected_rules_json or []) if str(x).strip()}
            c_ents = {str(x).strip() for x in (c_meta.get("observed_entities") or []) if str(x).strip()}
            c_incs = {str(x).strip() for x in (cand.affected_incidents_json or []) if str(x).strip()}

            superseding_target: Optional[ManualActionItem] = None
            partial_peer_ids: List[str] = []

            for other in open_rows:
                if other.action_id == cand.action_id or other.customer != cand.customer or other.category != cand.category:
                    continue
                if cls._is_complete_duplicate_coverage(cand, other):
                    # If other also completely covers cand symmetrically, keep the lower-ranked (primary) item open
                    if cls._is_complete_duplicate_coverage(other, cand) and rank_by_id[other.action_id] > rank_by_id[cand.action_id]:
                        continue
                    superseding_target = other
                    break
                o_meta = other.metadata_json if isinstance(other.metadata_json, dict) else {}
                o_rules = {str(x).strip() for x in (other.affected_rules_json or []) if str(x).strip()}
                o_ents = {str(x).strip() for x in (o_meta.get("observed_entities") or []) if str(x).strip()}
                o_incs = {str(x).strip() for x in (other.affected_incidents_json or []) if str(x).strip()}
                if (c_rules & o_rules) or (c_ents & o_ents) or (c_incs & o_incs):
                    partial_peer_ids.append(other.action_id)

            if superseding_target is not None:
                s_meta = superseding_target.metadata_json if isinstance(superseding_target.metadata_json, dict) else {}
                verified_duplicates.append({
                    "action_id": cand.action_id,
                    "customer": cand.customer,
                    "category": cand.category,
                    "title": cand.title,
                    "is_reopened_historical": is_reopened,
                    "status_classification": "VERIFIED_COMPLETE_DUPLICATE",
                    "superseding_action_id": superseding_target.action_id,
                    "superseding_title": superseding_target.title,
                    "coverage_verification": {
                        "tenant_match": True,
                        "category_match": True,
                        "context_type_match": c_meta.get("context_type") == s_meta.get("context_type"),
                        "entity_count_covered": len(c_ents),
                        "rule_count_covered": len(c_rules),
                        "incident_count_covered": len(c_incs),
                    },
                })
            elif is_reopened and ((cand.category == "ORGANIZATIONAL_AUTHORIZATION" and not c_ents) or not (c_rules or c_ents or c_incs)):
                uncertain_open.append({
                    "action_id": cand.action_id,
                    "customer": cand.customer,
                    "category": cand.category,
                    "title": cand.title,
                    "is_reopened_historical": True,
                    "status_classification": "UNCERTAIN_KEEP_OPEN",
                    "reason": "Missing entity or scope metadata makes duplicate coverage uncertain; kept OPEN.",
                })
            elif partial_peer_ids:
                partial_overlaps.append({
                    "action_id": cand.action_id,
                    "customer": cand.customer,
                    "category": cand.category,
                    "title": cand.title,
                    "is_reopened_historical": is_reopened,
                    "status_classification": "PARTIAL_OVERLAP_KEEP_OPEN",
                    "partial_peer_action_ids": partial_peer_ids[:5],
                    "reason": "Only partial rule/entity/incident overlap exists; kept OPEN to prevent silent coverage loss.",
                })
            elif is_reopened:
                uncertain_open.append({
                    "action_id": cand.action_id,
                    "customer": cand.customer,
                    "category": cand.category,
                    "title": cand.title,
                    "is_reopened_historical": True,
                    "status_classification": "UNCERTAIN_KEEP_OPEN",
                    "reason": "No active OPEN item provides verified 100% tenant/context/scope/entity/rule/incident coverage.",
                })

        return {
            "total_open_inspected": len(open_rows),
            "verified_complete_duplicates_count": len(verified_duplicates),
            "partial_overlap_kept_open_count": len(partial_overlaps),
            "uncertain_kept_open_count": len(uncertain_open),
            "verified_duplicates": verified_duplicates,
            "partial_overlaps": partial_overlaps,
            "uncertain_records": uncertain_open,
        }

    @classmethod
    async def consolidate_verified_duplicates(
        cls,
        db: AsyncSession,
        *,
        current_user: Any,
        action_ids: Optional[List[str]] = None,
        customer: Optional[str] = None,
        notes: str = "",
        dry_run: bool = True,
    ) -> Dict[str, Any]:
        """
        Consolidates ONLY verified complete-coverage duplicates into their superseding
        OPEN action while preserving individual evidence, references, and audit history.
        Never resolves partial overlaps or uncertain records.
        """
        if not is_platform_admin(current_user):
            raise PermissionError("Only Administrators may consolidate duplicate manual actions.")
        clean_notes = str(notes or "").strip()
        if not dry_run and len(clean_notes) < 5:
            raise ValueError("Mandatory review notes (>= 5 characters) required to consolidate duplicates.")

        inspection = await cls.inspect_duplicate_candidates(db, current_user=current_user, customer=customer)
        verified_map = {d["action_id"]: d for d in inspection["verified_duplicates"]}
        requested_ids = [str(a).strip() for a in (action_ids or []) if str(a).strip()]

        if requested_ids:
            non_verified = [aid for aid in requested_ids if aid not in verified_map]
            if non_verified:
                existing_rows = (
                    await db.execute(select(ManualActionItem).where(ManualActionItem.action_id.in_(non_verified)))
                ).scalars().all()
                already = [
                    r.action_id for r in existing_rows
                    if r.status == "RESOLVED" and (r.metadata_json or {}).get("consolidation_status") == "CONSOLIDATED_DUPLICATE"
                ]
                blocked = [aid for aid in non_verified if aid not in already]
                if blocked:
                    raise ValueError(
                        f"Cannot consolidate unverified or partial-overlap action(s): {', '.join(blocked[:5])}. Uncertain records remain OPEN."
                    )
            target_entries = [verified_map[aid] for aid in requested_ids if aid in verified_map]
        else:
            target_entries = list(verified_map.values())

        if dry_run or not target_entries:
            return {
                "dry_run": dry_run,
                "consolidated_count": len(target_entries),
                "consolidated_actions": target_entries,
                "kept_open_partial_count": inspection["partial_overlap_kept_open_count"],
                "kept_open_uncertain_count": inspection["uncertain_kept_open_count"],
            }

        now = utc_now()
        now_iso = now.isoformat()
        all_needed_ids = {e["action_id"] for e in target_entries} | {e["superseding_action_id"] for e in target_entries}
        rows_by_id = {
            r.action_id: r
            for r in (await db.execute(select(ManualActionItem).where(ManualActionItem.action_id.in_(list(all_needed_ids))))).scalars().all()
        }

        from app.services.audit_service import AuditService, compute_audit_signature

        consolidated_out: List[Dict[str, Any]] = []
        for entry in target_entries:
            cand = rows_by_id.get(entry["action_id"])
            sup = rows_by_id.get(entry["superseding_action_id"])
            if cand is None or sup is None or sup.status != "OPEN":
                continue
            if cand.status == "RESOLVED" and (cand.metadata_json or {}).get("consolidation_status") == "CONSOLIDATED_DUPLICATE":
                continue

            c_meta = dict(cand.metadata_json or {})
            s_meta = dict(sup.metadata_json or {})

            # Preserve all individual evidence, references, rules, entities, incidents & audit history on superseding item
            sup.affected_rules_json = sorted(set(sup.affected_rules_json or []) | set(cand.affected_rules_json or []))
            sup.affected_incidents_json = sorted(set(sup.affected_incidents_json or []) | set(cand.affected_incidents_json or []))
            sup_ents = sorted(set(s_meta.get("observed_entities") or []) | set(c_meta.get("observed_entities") or []))
            if sup_ents:
                s_meta["observed_entities"] = sup_ents

            preserved_list = list(s_meta.get("consolidated_duplicates") or [])
            if not any(p.get("action_id") == cand.action_id for p in preserved_list if isinstance(p, dict)):
                preserved_list.append({
                    "action_id": cand.action_id,
                    "dedup_key": cand.dedup_key,
                    "title": cand.title,
                    "consolidated_at": now_iso,
                    "consolidated_by": current_user.username,
                    "notes": clean_notes,
                    "preserved_rules": list(cand.affected_rules_json or []),
                    "preserved_incidents": list(cand.affected_incidents_json or []),
                    "preserved_entities": list(c_meta.get("observed_entities") or []),
                    "preserved_resolution_notes": cand.resolution_notes,
                    "preserved_audit_history": list(cand.audit_history_json or []),
                })
            s_meta["consolidated_duplicates"] = preserved_list
            sup.metadata_json = s_meta
            s_hist = list(sup.audit_history_json or [])
            s_hist.append({
                "timestamp": now_iso,
                "actor": current_user.username,
                "event": "CONSOLIDATED_DUPLICATE_ABSORBED",
                "source_action_id": cand.action_id,
                "notes": clean_notes,
            })
            sup.audit_history_json = preserve_reopen_audit_history(s_hist)

            c_meta["consolidation_status"] = "CONSOLIDATED_DUPLICATE"
            c_meta["consolidated_into_action_id"] = sup.action_id
            cand.metadata_json = c_meta
            cand.status = "RESOLVED"
            cand.resolved_by = current_user.username
            cand.resolved_at = now
            cand.resolution_notes = f"Consolidated verified duplicate into {sup.action_id}: {clean_notes}"
            c_hist = list(cand.audit_history_json or [])
            c_hist.append({
                "timestamp": now_iso,
                "actor": current_user.username,
                "event": "CONSOLIDATED_INTO_SUPERSEDING",
                "superseding_action_id": sup.action_id,
                "notes": clean_notes,
            })
            cand.audit_history_json = preserve_reopen_audit_history(c_hist)

            db.add(sup)
            db.add(cand)
            audit_details = {
                "customer": cand.customer,
                "superseding_action_id": sup.action_id,
                "notes": clean_notes,
                "preserved_entities": list(c_meta.get("observed_entities") or []),
            }
            db.add(
                AuditLog(
                    user_id=getattr(current_user, "id", None),
                    username=current_user.username,
                    action="MANUAL_ACTION_DUPLICATE_CONSOLIDATED",
                    resource_type="MANUAL_ACTION",
                    resource_id=cand.action_id,
                    details=audit_details,
                    created_at=now,
                    signature=compute_audit_signature(
                        user_id=getattr(current_user, "id", None),
                        action="MANUAL_ACTION_DUPLICATE_CONSOLIDATED",
                        resource_type="MANUAL_ACTION",
                        resource_id=cand.action_id,
                        created_at=now,
                        details=audit_details,
                    ),
                    key_id=AuditService.KEY_ID,
                )
            )
            consolidated_out.append({
                "action_id": cand.action_id,
                "superseding_action_id": sup.action_id,
                "customer": cand.customer,
            })

        await db.commit()
        return {
            "dry_run": False,
            "consolidated_count": len(consolidated_out),
            "consolidated_actions": consolidated_out,
            "kept_open_partial_count": inspection["partial_overlap_kept_open_count"],
            "kept_open_uncertain_count": inspection["uncertain_kept_open_count"],
        }

    @classmethod
    async def safe_batch_approve_actions(
        cls,
        db: AsyncSession,
        *,
        current_user: Any,
        action_ids: List[str],
        reason: str,
        attestation_confirmed: bool = False,
        evidence_type: Optional[str] = None,
        authoritative_source: Optional[str] = None,
        evidence_reference: Optional[str] = None,
        valid_from: Optional[datetime] = None,
        valid_until: Optional[datetime] = None,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Safely batch-approves ONLY independently verified equivalent records within a single
        tenant and equivalence group. Strictly rejects DEPLOYMENT_APPROVAL, mixed tenants,
        mixed categories, incident-observation-only sources, or unattested org approvals.
        """
        if not is_platform_admin(current_user):
            raise PermissionError("Only Administrators may execute batch approvals.")
        clean_ids = list(dict.fromkeys(str(x).strip() for x in (action_ids or []) if str(x).strip()))
        if not clean_ids:
            raise ValueError("action_ids must not be empty.")
        clean_reason = str(reason or "").strip()
        if len(clean_reason) < 5:
            raise ValueError("Mandatory review reason (>= 5 characters) required for batch approval.")

        clean_idem = str(idempotency_key or "").strip()
        if clean_idem:
            prior_logs = (
                await db.execute(
                    select(AuditLog)
                    .where(AuditLog.action == "MANUAL_ACTION_BATCH_APPROVED")
                    .order_by(desc(AuditLog.created_at))
                    .limit(50)
                )
            ).scalars().all()
            for pl in prior_logs:
                det = pl.details if isinstance(pl.details, dict) else {}
                if det.get("idempotency_key") == clean_idem:
                    return {
                        "idempotent_replay": True,
                        "idempotency_key": clean_idem,
                        "approved_count": len(det.get("action_ids") or []),
                        "action_ids": list(det.get("action_ids") or []),
                        "customer": det.get("customer"),
                    }

        rows = list(
            (await db.execute(select(ManualActionItem).where(ManualActionItem.action_id.in_(clean_ids)))).scalars().all()
        )
        if len(rows) != len(clean_ids):
            found = {r.action_id for r in rows}
            missing = [aid for aid in clean_ids if aid not in found]
            raise ValueError(f"Manual action(s) not found: {', '.join(missing[:5])}")

        if any(r.status != "OPEN" for r in rows):
            raise ValueError("All actions in a batch approval must currently be OPEN.")

        customers = {r.customer for r in rows}
        categories = {r.category for r in rows}
        if len(customers) != 1 or len(categories) != 1:
            raise ValueError("Batch approval requires identical tenant and category across all selected actions.")

        customer = next(iter(customers))
        category = next(iter(categories))
        if category == "DEPLOYMENT_APPROVAL":
            raise PermissionError("Deployment and security approvals cannot be batch-approved.")

        now = utc_now()
        approved_results: List[Dict[str, Any]] = []

        if category == "ORGANIZATIONAL_AUTHORIZATION":
            if not attestation_confirmed:
                raise ValueError("Explicit human attestation_confirmed=True is required for organizational authorization batch approval.")
            ev_type_u = str(evidence_type or "").upper().strip()
            auth_src = str(authoritative_source or "").strip()
            ev_ref = str(evidence_reference or "").strip()
            if not ev_type_u or not auth_src or not ev_ref:
                raise ValueError("Authoritative evidence_type, authoritative_source, and evidence_reference are required.")
            if auth_src.upper() in ("AUTO_DISCOVERY_PROPOSAL", "INCIDENT_OBSERVATION", "OBSERVED_ACTIVITY"):
                raise ValueError("Incident observations alone cannot establish organizational authorization.")
            if valid_until is not None and to_naive_utc(valid_until) <= to_naive_utc(now):
                raise ValueError("valid_until must be in the future.")

            ctypes = {str((r.metadata_json or {}).get("context_type") or "").upper().strip() for r in rows}
            scopes = {str((r.metadata_json or {}).get("activity_scope") or "").strip() for r in rows}
            if len(ctypes) != 1 or "" in ctypes or len(scopes) > 1:
                raise ValueError("Batch organizational approval requires matching context_type and activity_scope.")

            for r in rows:
                rmeta = r.metadata_json if isinstance(r.metadata_json, dict) else {}
                rec_ids = [str(x).strip() for x in (rmeta.get("record_ids") or []) if str(x).strip()]
                if rec_ids:
                    for rid in rec_ids:
                        res = await OrganizationalContextService.decide_assisted_onboarding_proposal(
                            db,
                            decision="YES_AUTHORIZED",
                            actor_username=current_user.username,
                            actor_customer=getattr(current_user, "customer", None),
                            is_admin=True,
                            record_id=rid,
                            reason=clean_reason,
                            attestation_confirmed=True,
                            evidence_type=ev_type_u,
                            authoritative_source=auth_src,
                            evidence_reference=ev_ref,
                            valid_from=valid_from,
                            valid_until=valid_until,
                        )
                        approved_results.append(res)
                    r.status = "RESOLVED"
                    r.resolved_by = current_user.username
                    r.resolved_at = now
                    r.resolution_notes = f"Batch approved ({ev_ref}): {clean_reason}"
                    db.add(r)
                else:
                    res = await OrganizationalContextService.decide_assisted_onboarding_proposal(
                        db,
                        decision="YES_AUTHORIZED",
                        actor_username=current_user.username,
                        actor_customer=getattr(current_user, "customer", None),
                        is_admin=True,
                        action_id=r.action_id,
                        reason=clean_reason,
                        attestation_confirmed=True,
                        evidence_type=ev_type_u,
                        authoritative_source=auth_src,
                        evidence_reference=ev_ref,
                        valid_from=valid_from,
                        valid_until=valid_until,
                    )
                    approved_results.append(res)
        elif category == "RULE_CONTRACT_CERTIFICATION":
            eq_keys = {str((r.metadata_json or {}).get("equivalence_group_key") or "").strip() for r in rows}
            if len(eq_keys) != 1 or "" in eq_keys or not all((r.metadata_json or {}).get("batch_eligible") for r in rows):
                raise ValueError("Batch contract certification requires batch_eligible=True and matching equivalence_group_key.")
            from app.services.rule_contract_intelligence_service import RuleContractIntelligenceService

            all_rule_ids = sorted({str(rid).strip() for r in rows for rid in (r.affected_rules_json or []) if str(rid).strip()})
            cert_res = await RuleContractIntelligenceService.execute_batch_action(
                db,
                rule_ids=all_rule_ids,
                action="CERTIFY",
                actor_username=current_user.username,
                review_notes=clean_reason,
                equivalence_group_key=next(iter(eq_keys)),
            )
            for r in rows:
                r.status = "RESOLVED"
                r.resolved_by = current_user.username
                r.resolved_at = now
                r.resolution_notes = f"Batch certified: {clean_reason}"
                db.add(r)
            approved_results.append(cert_res)
        else:
            raise ValueError(f"Category '{category}' does not support verified equivalent batch approval.")

        from app.services.audit_service import AuditService, compute_audit_signature

        audit_details = {
            "customer": customer,
            "category": category,
            "action_ids": clean_ids,
            "reason": clean_reason,
            "evidence_reference": evidence_reference,
            "idempotency_key": clean_idem or None,
        }
        db.add(
            AuditLog(
                user_id=getattr(current_user, "id", None),
                username=current_user.username,
                action="MANUAL_ACTION_BATCH_APPROVED",
                resource_type="MANUAL_ACTION_BATCH",
                resource_id=clean_idem or clean_ids[0],
                details=audit_details,
                created_at=now,
                signature=compute_audit_signature(
                    user_id=getattr(current_user, "id", None),
                    action="MANUAL_ACTION_BATCH_APPROVED",
                    resource_type="MANUAL_ACTION_BATCH",
                    resource_id=clean_idem or clean_ids[0],
                    created_at=now,
                    details=audit_details,
                ),
                key_id=AuditService.KEY_ID,
            )
        )
        await db.commit()
        cache_info = CacheService.invalidate_tenant_caches(customer)
        return {
            "idempotent_replay": False,
            "customer": customer,
            "category": category,
            "approved_count": len(clean_ids),
            "action_ids": clean_ids,
            "results": approved_results,
            "cache_invalidation": cache_info,
        }

    @classmethod
    async def re_evaluate_affected_incidents(
        cls,
        db: AsyncSession,
        *,
        current_user: Any,
        action_id: str,
        provider_type: str = "OPENAI_COMPATIBLE",
        provider_instance: Optional[Any] = None,
        max_incidents: int = 25,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """
        Verdict Impact Integration (Task 7):
        1. Invalidates ONLY relevant tenant-scoped caches.
        2. Identifies affected incidents strictly in tenant scope, excluding protected holdouts.
        3. Captures prior sufficiency & verdict metrics from FourAgentInvestigationTrace.
        4. Re-evaluates eligible incidents via FourAgentOrchestrator while preserving prior
           verdicts, evidence, and audit history.
        5. Measures actual changes in evidence sufficiency & definitive verdict coverage.
        NEVER publishes unsupported verdicts, NEVER closes FortiSIEM incidents, NEVER modifies holdouts.
        """
        from app.services.agents.orchestrator import FourAgentOrchestrator
        from app.services.tenant_discovery_service import TenantDiscoveryService

        row = (
            await db.execute(select(ManualActionItem).where(ManualActionItem.action_id == action_id))
        ).scalar_one_or_none()
        if row is None:
            raise ValueError(f"Manual action '{action_id}' not found.")
        if row.customer not in ("GLOBAL", "DEFAULT", ""):
            enforce_customer_access(current_user, row.customer, resource_label="manual action re-evaluation")

        cache_invalidation = CacheService.invalidate_tenant_caches(row.customer)
        protected_ids = await TenantDiscoveryService._protected_incident_db_ids(db)

        aff_inc_ids = [str(x).strip() for x in (row.affected_incidents_json or []) if str(x).strip()]
        aff_rule_ids = [str(x).strip() for x in (row.affected_rules_json or []) if str(x).strip()]

        inc_stmt = select(Incident).options(selectinload(Incident.events), selectinload(Incident.rule))
        if row.customer not in ("GLOBAL", "DEFAULT", ""):
            inc_stmt = inc_stmt.where(Incident.customer == row.customer)
        if aff_inc_ids:
            inc_stmt = inc_stmt.where(Incident.incident_id.in_(aff_inc_ids))
        elif aff_rule_ids:
            inc_stmt = inc_stmt.where(Incident.event_type.in_(aff_rule_ids))
        else:
            inc_stmt = inc_stmt.where(Incident.id == "__NONE__")

        candidate_incidents = list((await db.execute(inc_stmt.limit(max(1, min(int(max_incidents), 100))))).scalars().all())
        eligible_incidents: List[Incident] = []
        protected_skipped = 0
        for inc in candidate_incidents:
            if str(inc.id) in protected_ids:
                protected_skipped += 1
                continue
            eligible_incidents.append(inc)

        before_sufficient = 0
        after_sufficient = 0
        before_definitive = 0
        after_definitive = 0
        incident_outcomes: List[Dict[str, Any]] = []

        for inc in eligible_incidents:
            prior_trace = (
                await db.execute(
                    select(FourAgentInvestigationTrace)
                    .where(
                        FourAgentInvestigationTrace.fortisiem_incident_id == inc.incident_id,
                        FourAgentInvestigationTrace.customer == inc.customer,
                    )
                    .order_by(desc(FourAgentInvestigationTrace.created_at))
                    .limit(1)
                )
            ).scalar_one_or_none()
            b_verdict = str(prior_trace.final_verdict if prior_trace else (inc.ai_verdict or "NOT_EVALUATED"))
            b_ctx = prior_trace.verify_context_json if (prior_trace and isinstance(prior_trace.verify_context_json, dict)) else {}
            b_suff_state = str(b_ctx.get("sufficiency_state") or "UNKNOWN")
            b_is_suff = bool(b_ctx.get("supports_definitive_verdict")) or b_suff_state == "SUFFICIENT"
            b_is_def = b_verdict in ("TRUE_POSITIVE", "FALSE_POSITIVE")
            if b_is_suff:
                before_sufficient += 1
            if b_is_def:
                before_definitive += 1

            if dry_run:
                incident_outcomes.append({
                    "incident_id": inc.incident_id,
                    "customer": inc.customer,
                    "before_trace_id": prior_trace.trace_id if prior_trace else None,
                    "before_verdict": b_verdict,
                    "before_sufficiency_state": b_suff_state,
                    "eligible_for_reevaluation": True,
                })
                continue

            wf_res = await FourAgentOrchestrator.execute(
                db,
                incident=inc,
                rule=inc.rule,
                mode="MODE_C",
                candidate_profile="AIS42C-CANDIDATE",
                provider_type=provider_type,
                provider_instance=provider_instance,
                allow_live_siem_query=False,
                verify_remote_tokenize=False,
                enforce_approved_contract=False,
                persist_trace=True,
            )
            a_verdict = str(wf_res.final_verdict or "ANALYST_REVIEW")
            a_suff_state = str(wf_res.verified_context.sufficiency_state if wf_res.verified_context else "UNKNOWN")
            a_is_suff = bool(wf_res.verified_context and wf_res.verified_context.supports_definitive_verdict)
            a_is_def = a_verdict in ("TRUE_POSITIVE", "FALSE_POSITIVE")
            if a_is_suff:
                after_sufficient += 1
            if a_is_def:
                after_definitive += 1

            incident_outcomes.append({
                "incident_id": inc.incident_id,
                "customer": inc.customer,
                "before_trace_id": prior_trace.trace_id if prior_trace else None,
                "after_trace_id": wf_res.trace_id,
                "before_verdict": b_verdict,
                "after_verdict": a_verdict,
                "before_sufficiency_state": b_suff_state,
                "after_sufficiency_state": a_suff_state,
                "operational_publication_enabled": wf_res.operational_publication_enabled,
                "auto_closure_enabled": bool((wf_res.closure_eligibility or {}).get("auto_closure_enabled", False)),
            })

        now = utc_now()
        measured_summary = {
            "impact_basis": "MEASURED_POST_RESOLUTION" if not dry_run else "DRY_RUN_ELIGIBILITY_CHECK",
            "measured_at_utc": now.isoformat(),
            "incidents_identified": len(candidate_incidents),
            "incidents_eligible": len(eligible_incidents),
            "protected_holdout_skipped": protected_skipped,
            "re_evaluated_count": 0 if dry_run else len(incident_outcomes),
            "before_sufficient_count": before_sufficient,
            "after_sufficient_count": after_sufficient if not dry_run else None,
            "evidence_sufficiency_delta": (after_sufficient - before_sufficient) if not dry_run else 0,
            "before_definitive_count": before_definitive,
            "after_definitive_count": after_definitive if not dry_run else None,
            "definitive_verdict_coverage_delta": (after_definitive - before_definitive) if not dry_run else 0,
            "operational_publication_enabled": False,
            "auto_closure_enabled": False,
        }

        if not dry_run:
            meta = dict(row.metadata_json or {})
            meta["measured_impact"] = measured_summary
            row.metadata_json = meta
            hist = list(row.audit_history_json or [])
            hist.append({
                "timestamp": now.isoformat(),
                "actor": current_user.username,
                "event": "AFFECTED_INCIDENTS_REEVALUATED",
                "re_evaluated_count": len(incident_outcomes),
                "evidence_sufficiency_delta": measured_summary["evidence_sufficiency_delta"],
                "definitive_verdict_coverage_delta": measured_summary["definitive_verdict_coverage_delta"],
            })
            row.audit_history_json = preserve_reopen_audit_history(hist)
            db.add(row)

            from app.services.audit_service import AuditService, compute_audit_signature

            audit_details = {
                "action_id": row.action_id,
                "customer": row.customer,
                "re_evaluated_count": len(incident_outcomes),
                "protected_holdout_skipped": protected_skipped,
                "evidence_sufficiency_delta": measured_summary["evidence_sufficiency_delta"],
                "definitive_verdict_coverage_delta": measured_summary["definitive_verdict_coverage_delta"],
            }
            db.add(
                AuditLog(
                    user_id=getattr(current_user, "id", None),
                    username=current_user.username,
                    action="MANUAL_ACTION_INCIDENT_REEVALUATION",
                    resource_type="MANUAL_ACTION",
                    resource_id=row.action_id,
                    details=audit_details,
                    created_at=now,
                    signature=compute_audit_signature(
                        user_id=getattr(current_user, "id", None),
                        action="MANUAL_ACTION_INCIDENT_REEVALUATION",
                        resource_type="MANUAL_ACTION",
                        resource_id=row.action_id,
                        created_at=now,
                        details=audit_details,
                    ),
                    key_id=AuditService.KEY_ID,
                )
            )
            await db.commit()

        return {
            "action_id": row.action_id,
            "customer": row.customer,
            "dry_run": dry_run,
            "cache_invalidation": cache_invalidation,
            "measured_impact": measured_summary,
            "incidents": incident_outcomes,
        }
