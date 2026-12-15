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
from app.services.tenant_scope import effective_tenant_scope, enforce_customer_access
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
                    "reconciled_inventory_count": len(inventory_by_customer.get(cust, [])),
                    "inventory_grants_authorization": False,
                },
            })

        # Discover missing explicit authorization gaps from non-pilot operational/dev cohorts and deduplicate by (tenant, context_type)
        cohort_auth_buckets: Dict[tuple[str, str], Dict[str, Any]] = {}
        active_cohorts = (
            await db.execute(select(BenchmarkCohort.cohort_key))
        ).scalars().all()
        for ck in active_cohorts:
            if ck not in ("AIS_4_1_DEV20", "AIS_3_0_INDEPENDENT_HOLDOUT_100"):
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

        # Auto-resolve machine-verifiable items no longer present in open candidates
        for key, existing in by_key.items():
            if key not in seen_keys and existing.status == "OPEN":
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

        await db.commit()
        return {
            "total_active_candidates": len(candidates),
            "opened": opened,
            "updated": updated,
            "auto_resolved": auto_resolved,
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
