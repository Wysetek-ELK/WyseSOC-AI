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
from typing import Any, Dict, List, Optional, Set

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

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
from app.models.four_agent import EvidencePreservationSnapshot
from app.models.incident import Incident
from app.models.pilot import PilotConfiguration
from app.models.rule import Rule
from app.models.rule_versioning import RuleDependency
from app.services.organizational_context_service import OrganizationalContextService
from app.services.tenant_scope import effective_tenant_scope, enforce_customer_access, is_platform_admin
from app.utils.datetime_utils import utc_now


ACTION_CATEGORIES = (
    "RULE_CONTRACT_CERTIFICATION",
    "ORGANIZATIONAL_AUTHORIZATION",
    "FORTISIEM_DEPENDENCY_GAP",
    "UNSUPPORTED_RULE_SEMANTICS",
    "GROUND_TRUTH_CONFLICT",
    "MISSING_AUTHORITATIVE_EVIDENCE",
    "DEPLOYMENT_APPROVAL",
)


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
                existing.audit_history_json = prev_hist[-30:]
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
                        for r in recs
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
                    existing.audit_history_json = hist[-30:]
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
        summary = {
            "total": len(rows),
            "open": 0,
            "auto_resolved": 0,
            "resolved": 0,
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
            if category and category.upper() != "ALL" and r.category != category.upper().strip():
                continue
            if priority and priority.upper() != "ALL" and r.priority != priority.upper().strip():
                continue
            filtered.append({
                "action_id": r.action_id,
                "category": r.category,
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
                "metadata": meta,
                "status": r.status,
                "resolved_by": r.resolved_by,
                "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None,
                "resolution_notes": r.resolution_notes,
                "audit_history": r.audit_history_json or [],
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            })

        return {
            "total": len(filtered),
            "summary": {
                "total": summary["total"],
                "open": summary["open"],
                "auto_resolved": summary["auto_resolved"],
                "resolved": summary["resolved"],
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
        row.audit_history_json = hist[-30:]
        db.add(row)
        from app.services.audit_service import AuditService, compute_audit_signature
        audit_details = {"category": row.category, "customer": row.customer, "notes": notes.strip()}
        audit_sig = compute_audit_signature(
            user_id=getattr(current_user, "id", None),
            action=f"MANUAL_ACTION_{st_u}",
            resource_type="MANUAL_ACTION",
            resource_id=row.action_id,
            created_at=now,
            details=audit_details,
        )
        db.add(
            AuditLog(
                user_id=getattr(current_user, "id", None),
                username=current_user.username,
                action=f"MANUAL_ACTION_{st_u}",
                resource_type="MANUAL_ACTION",
                resource_id=row.action_id,
                details=audit_details,
                created_at=now,
                signature=audit_sig,
                key_id=AuditService.KEY_ID,
            )
        )
        await db.commit()
        return {"action_id": row.action_id, "status": row.status, "resolved_by": row.resolved_by}

    @staticmethod
    def classify_workload_item(row: ManualActionItem) -> Dict[str, Any]:
        """
        Classifies an open ManualActionItem into:
        - AUTOMATICALLY_VERIFIABLE
        - AUTOMATICALLY_RECOVERABLE
        - DUPLICATE_OR_SUPERSEDED
        - REQUIRES_AUTHORITATIVE_EVIDENCE
        - REQUIRES_ADMINISTRATOR_DECISION
        - REQUIRES_ENGINEERING_CORRECTION
        plus equivalence group key and deterministic priority score.
        """
        cat = str(row.category or "").upper().strip()
        prio = str(row.priority or "P3").upper().strip()
        meta = row.metadata_json if isinstance(row.metadata_json, dict) else {}
        inc_impact = int(row.incident_coverage_impact or 0)
        aff_rules = [str(r) for r in (row.affected_rules_json or []) if str(r).strip()]
        aff_incs = [str(i) for i in (row.affected_incidents_json or []) if str(i).strip()]

        prio_base = {"P0": 100.0, "P1": 65.0, "P2": 35.0, "P3": 15.0}.get(prio, 10.0)
        recoverability_bonus = 0.0

        if cat == "RULE_CONTRACT_CERTIFICATION":
            eq_key = str(meta.get("equivalence_group_key") or (aff_rules[0] if aff_rules else row.dedup_key))
            group_key = f"{row.customer}|CERT|{eq_key}"
            if meta.get("batch_eligible"):
                w_cls = "REQUIRES_ADMINISTRATOR_DECISION"
                recoverability_bonus = 18.0
            elif "UNVERIFIED" in str(row.blocking_reason or "").upper() or "MACHINE" in str(row.blocking_reason or "").upper():
                w_cls = "AUTOMATICALLY_VERIFIABLE"
                recoverability_bonus = 25.0
            else:
                w_cls = "REQUIRES_ADMINISTRATOR_DECISION"
                recoverability_bonus = 10.0
        elif cat == "FORTISIEM_DEPENDENCY_GAP":
            dep_id = str(meta.get("dependency_identifier") or row.dedup_key)
            group_key = f"{row.customer}|DEP|{dep_id}"
            dep_type = str(meta.get("dependency_type") or "").upper()
            if dep_type in ("NETWORK_GROUP", "REFERENCE_LIST", "EVENT_GROUP"):
                w_cls = "AUTOMATICALLY_RECOVERABLE"
                recoverability_bonus = 20.0
            else:
                w_cls = "REQUIRES_AUTHORITATIVE_EVIDENCE"
                recoverability_bonus = 8.0
        elif cat == "MISSING_AUTHORITATIVE_EVIDENCE":
            group_key = f"{row.customer}|EVID|{'|'.join(sorted(aff_rules)[:3]) or 'TENANT'}"
            w_cls = "AUTOMATICALLY_RECOVERABLE" if int(meta.get("snapshot_count") or 0) > 0 else "REQUIRES_AUTHORITATIVE_EVIDENCE"
            recoverability_bonus = 20.0
        elif cat == "ORGANIZATIONAL_AUTHORIZATION":
            ctype = str(meta.get("context_type") or "CUSTOMER_EXCEPTION")
            ents = sorted(str(e) for e in (meta.get("observed_entities") or []) if str(e).strip())
            group_key = f"{row.customer}|ORG|{ctype}|{'|'.join(ents[:3]) or 'TENANT_WIDE'}"
            if meta.get("record_ids"):
                w_cls = "REQUIRES_ADMINISTRATOR_DECISION"
                recoverability_bonus = 15.0
            else:
                w_cls = "REQUIRES_AUTHORITATIVE_EVIDENCE"
                recoverability_bonus = 10.0
        elif cat == "UNSUPPORTED_RULE_SEMANTICS":
            bkey = str(meta.get("blocker_key") or row.dedup_key)
            group_key = f"{row.customer}|UNSUP|{bkey}"
            w_cls = "REQUIRES_ENGINEERING_CORRECTION"
        elif cat == "GROUND_TRUTH_CONFLICT":
            group_key = f"{row.customer}|GT_CONFLICT"
            w_cls = "REQUIRES_ENGINEERING_CORRECTION"
        else:
            group_key = f"{row.customer}|{cat}|{row.dedup_key}"
            w_cls = "REQUIRES_ADMINISTRATOR_DECISION"

        recurrence = max(1, len(aff_incs), len(aff_rules))
        score = round(
            prio_base
            + min(inc_impact * 2.5, 100.0)
            + min(recurrence * 1.5, 40.0)
            + recoverability_bonus,
            2,
        )
        return {
            "workload_classification": w_cls,
            "equivalence_group": group_key,
            "priority_score": score,
            "incident_impact": inc_impact,
            "recurrence_frequency": recurrence,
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
        Calculates actual open baseline, workload classifications, equivalence grouping,
        and priority ranking, explicitly reporting actual workload reduction separately
        from action grouping and duplicate identification.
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
                    "total_incident_impact": 0,
                    "workload_classification": w_cls,
                    "title": r.title,
                },
            )
            grp["action_ids"].append(r.action_id)
            grp["action_count"] += 1
            grp["max_priority_score"] = max(grp["max_priority_score"], info["priority_score"])
            grp["total_incident_impact"] += int(r.incident_coverage_impact or 0)

            prioritized_items.append({
                "action_id": r.action_id,
                "customer": r.customer,
                "category": r.category,
                "priority": r.priority,
                "title": r.title,
                "workload_classification": eff_cls,
                "equivalence_group": eq_grp,
                "priority_score": info["priority_score"],
                "incident_coverage_impact": int(r.incident_coverage_impact or 0),
                "affected_rules_count": len(r.affected_rules_json or []),
            })

        prioritized_items.sort(key=lambda x: (-x["priority_score"], x["action_id"]))
        grouped_clusters = sorted(
            groups.values(),
            key=lambda g: (-g["max_priority_score"], -g["action_count"], g["equivalence_group"]),
        )

        # Report actual workload reduction SEPARATELY from grouping/deduplication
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
            "grouping_and_deduplication": {
                "raw_open_actions": len(open_rows),
                "grouped_equivalent_clusters": len(grouped_clusters),
                "duplicate_or_equivalent_actions_identified": duplicate_identified_count,
                "effective_admin_review_units": len(grouped_clusters),
            },
            "grouped_clusters": grouped_clusters[:50],
            "top_prioritized_actions": prioritized_items[:50],
        }

    @classmethod
    async def execute_safe_targeted_recovery(
        cls,
        db: AsyncSession,
        *,
        current_user: Any,
        customer: Optional[str] = None,
        dry_run: bool = True,
    ) -> Dict[str, Any]:
        """
        Safely resolves/recovers ONLY items whose authoritative DB evidence already
        satisfies completion (e.g., RuleDependency already RESOLVED with memberships,
        or EvidencePreservationSnapshot already holds raw events).
        NEVER bulk-certifies unsupported rule contracts and NEVER auto-authorizes org gaps.
        """
        if not is_platform_admin(current_user):
            raise PermissionError("Only Administrators may run targeted action recovery.")
        now = utc_now()
        now_iso = now.isoformat()

        stmt = select(ManualActionItem).where(ManualActionItem.status == "OPEN")
        if customer and customer != "ALL":
            stmt = stmt.where(ManualActionItem.customer == customer)
        open_items = (await db.execute(stmt)).scalars().all()

        recovered_actions: List[Dict[str, Any]] = []
        skipped_protected: List[Dict[str, Any]] = []

        all_deps = {
            f"DEP:{d.siem_instance_id}:{d.dependency_identifier}": d
            for d in (await db.execute(select(RuleDependency))).scalars().all()
        }
        present_snaps = {
            (str(s.customer or "DEFAULT"), str(s.fortisiem_incident_id))
            for s in (
                await db.execute(
                    select(EvidencePreservationSnapshot).where(
                        EvidencePreservationSnapshot.raw_event_count > 0
                    )
                )
            ).scalars().all()
        }

        for row in open_items:
            if row.category == "UNSUPPORTED_RULE_SEMANTICS":
                skipped_protected.append({"action_id": row.action_id, "reason": "Unsupported rule semantics cannot be bulk-certified."})
                continue
            if row.category == "ORGANIZATIONAL_AUTHORIZATION":
                skipped_protected.append({"action_id": row.action_id, "reason": "Organizational authorization requires explicit human attestation/evidence."})
                continue

            can_recover = False
            recovery_reason = ""
            if row.category == "FORTISIEM_DEPENDENCY_GAP":
                dep = all_deps.get(str(row.dedup_key or ""))
                if dep is not None and dep.resolution_status == "RESOLVED" and (
                    dep.membership_available or str((dep.metadata_json or {}).get("verification_status") or "").upper() == "VERIFIED_EMPTY"
                ):
                    can_recover = True
                    recovery_reason = f"Dependency '{dep.dependency_identifier}' verified RESOLVED in RuleDependency store."
            elif row.category == "MISSING_AUTHORITATIVE_EVIDENCE":
                aff_incs = [str(x) for x in (row.affected_incidents_json or []) if str(x).strip()]
                if aff_incs and all((row.customer, fid) in present_snaps for fid in aff_incs):
                    can_recover = True
                    recovery_reason = f"Preserved raw event snapshots verified present for all {len(aff_incs)} affected incident(s)."

            if can_recover:
                recovered_actions.append({
                    "action_id": row.action_id,
                    "category": row.category,
                    "customer": row.customer,
                    "reason": recovery_reason,
                })
                if not dry_run:
                    row.status = "AUTO_RESOLVED"
                    row.resolved_by = getattr(current_user, "username", "system_recovery")
                    row.resolved_at = now
                    row.resolution_notes = recovery_reason
                    hist = list(row.audit_history_json or [])
                    hist.append({
                        "timestamp": now_iso,
                        "actor": getattr(current_user, "username", "system_recovery"),
                        "event": "SAFE_TARGETED_RECOVERY",
                        "status": "AUTO_RESOLVED",
                        "reason": recovery_reason,
                    })
                    row.audit_history_json = hist[-30:]
                    db.add(row)

        if not dry_run and recovered_actions:
            await db.commit()

        return {
            "dry_run": dry_run,
            "recovered_count": len(recovered_actions),
            "recovered_actions": recovered_actions,
            "protected_skipped_count": len(skipped_protected),
        }

    @staticmethod
    def _is_complete_duplicate_coverage(candidate: Any, open_gap: Any) -> bool:
        """
        Validates whether an active OPEN ManualActionItem completely supersedes a
        historical gap across tenant, context_type, activity_scope, rules, entities,
        and incidents. Returns False on any partial or uncertain coverage.
        """
        c_cust = str(getattr(candidate, "customer", "") or "").strip()
        o_cust = str(getattr(open_gap, "customer", "") or "").strip()
        if not c_cust or c_cust != o_cust or getattr(candidate, "action_id", None) == getattr(open_gap, "action_id", None):
            return False
        c_meta = getattr(candidate, "metadata_json", None) if isinstance(getattr(candidate, "metadata_json", None), dict) else {}
        o_meta = getattr(open_gap, "metadata_json", None) if isinstance(getattr(open_gap, "metadata_json", None), dict) else {}
        c_ctype = str(c_meta.get("context_type") or "").upper().strip()
        o_ctype = str(o_meta.get("context_type") or "").upper().strip()
        if not c_ctype or c_ctype != o_ctype:
            return False
        c_scope = str(c_meta.get("activity_scope") or "").strip()
        o_scope = str(o_meta.get("activity_scope") or "").strip()
        if c_scope and o_scope and c_scope != o_scope and o_scope != "TENANT_WIDE":
            c_scope_set = {x.strip() for x in c_scope.split(",") if x.strip()}
            o_scope_set = {x.strip() for x in o_scope.split(",") if x.strip()}
            if not c_scope_set.issubset(o_scope_set):
                return False
        c_rules = {str(x).strip() for x in (getattr(candidate, "affected_rules_json", None) or []) if str(x).strip()}
        o_rules = {str(x).strip() for x in (getattr(open_gap, "affected_rules_json", None) or []) if str(x).strip()}
        c_ents = {str(x).strip() for x in (c_meta.get("observed_entities") or []) if str(x).strip()}
        o_ents = {str(x).strip() for x in (o_meta.get("observed_entities") or []) if str(x).strip()}
        c_incs = {str(x).strip() for x in (getattr(candidate, "affected_incidents_json", None) or []) if str(x).strip()}
        o_incs = {str(x).strip() for x in (getattr(open_gap, "affected_incidents_json", None) or []) if str(x).strip()}
        if not (c_rules or c_ents or c_incs):
            return False
        if c_rules and not c_rules.issubset(o_rules):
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
            row.audit_history_json = hist[-30:]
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
