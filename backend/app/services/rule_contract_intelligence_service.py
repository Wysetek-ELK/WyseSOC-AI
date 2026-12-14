"""
AIS 4.2d — Automated Rule Contract Intelligence, Archetype Discovery, Incident-Weighted
Prioritization, Risk-Based Batch Certification, and Server-Side Contract Management.

Design invariants:
- 100% deterministic rule analysis & contract verification (ZERO per-rule LLM calls).
- Machine verification (MACHINE_VERIFIED / ELIGIBLE_MACHINE_VERIFIED / HUMAN_APPROVAL_PENDING)
  MUST NEVER be represented or treated as human certification (CERTIFIED / APPROVED).
- Existing CERTIFIED/APPROVED contracts are preserved unless rule definition hash,
  dependency resolution, or deterministic verification fails (which marks them STALE).
- Batch certification revalidates contract hashes and all 8 eligibility prerequisites at
  execution time and records individual RuleContractRecord versions + AuditLog entries.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import uuid
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ais32_intelligence import ContractBatchCertification, RuleContractRecord
from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
from app.models.audit import AuditLog
from app.models.incident import Incident
from app.models.rule import Rule
from app.models.rule_intelligence import RuleIntelligenceSnapshot
from app.models.rule_versioning import RuleDependency
from app.schemas.dynamic_rule_contract import (
    ContractApprovalState,
    DynamicRuleContract,
    is_certified_contract_state,
)
from app.services.cache_service import CacheService
from app.services.dependency_resolution_service import resolve_tenant_dependencies_from_rows
from app.services.deterministic_rule_engine import (
    RuleExpressionParser,
    classify_dependency_identifier,
    classify_rule_support,
    extract_rule_dependencies,
)
from app.services.policy_governance import reconstruct_semantics_from_snapshot
from app.services.rule_intelligence_analyzer import RuleIntelligenceAnalyzer
from app.services.rule_intelligence_engine import RuleIntelligenceEngine
from app.services.tenant_scope import apply_rule_org_filter
from app.utils.datetime_utils import utc_now


# Normalized fine-grained detection archetype taxonomy mapped deterministically from
# authoritative rule AST, event types, MITRE categories, and behavioral semantics.
NORMALIZED_ARCHETYPE_CATALOG: Dict[str, Dict[str, Any]] = {
    "NETWORK_SCANNING": {
        "canonical_runtime_archetype": "NETWORK_RECONNAISSANCE",
        "description": "Horizontal host sweeps, port scans, and reconnaissance probing.",
        "verdict_semantics": "TP if unapproved external/internal probing; FP if verified AUTHORIZED_SCANNER or benign browsing profile.",
    },
    "AUTHENTICATION_FAILURES": {
        "canonical_runtime_archetype": "AUTHENTICATION_SECURITY",
        "description": "Account lockouts, anomalous authentication failures, and invalid credential events.",
        "verdict_semantics": "TP on confirmed unauthorized failure storms/lockouts; FP on verified service account rotation or maintenance.",
    },
    "BRUTE_FORCE_ACTIVITY": {
        "canonical_runtime_archetype": "AUTHENTICATION_SECURITY",
        "description": "High-rate repeated login failures, password spraying, and credential stuffing.",
        "verdict_semantics": "TP on sustained multi-attempt credential attack; FP on verified security assessment or misconfigured approved service.",
    },
    "FIREWALL_POLICY_ENFORCEMENT": {
        "canonical_runtime_archetype": "FIREWALL_SECURITY",
        "description": "Perimeter/internal firewall deny spikes, bogon traffic, and restricted-port probes.",
        "verdict_semantics": "TP on foreign/restricted-port probing or TI match; FP on verified domestic/internal zero-byte noise or authorized traffic.",
    },
    "WEB_ACCESS_POLICY_VIOLATIONS": {
        "canonical_runtime_archetype": "WEB_FILTER_POLICY",
        "description": "Proxy/web-filtering category violations and blocked/allowed web access anomalies.",
        "verdict_semantics": "TP on permitted/bypassed malicious or phishing access; FP on blocked consumer/ad/streaming noise with 0 bytes received.",
    },
    "CONFIGURATION_CHANGES": {
        "canonical_runtime_archetype": "CONFIGURATION_MONITORING",
        "description": "Firewall, network appliance, IAM, and security control configuration modifications.",
        "verdict_semantics": "TP when lacking verified APPROVED_CONFIG_CHANGE or MAINTENANCE_WINDOW; FP when change ticket/window verified.",
    },
    "PRIVILEGED_ACCOUNT_ACTIVITY": {
        "canonical_runtime_archetype": "AUTHENTICATION_SECURITY",
        "description": "Privileged logons, impossible-travel VPN access, sudo/admin escalation, cleartext credentials.",
        "verdict_semantics": "TP on unauthorized privileged exposure or external cleartext creds; FP on verified admin/VPN exception.",
    },
    "MALWARE_DETECTIONS": {
        "canonical_runtime_archetype": "ENDPOINT_SECURITY",
        "description": "Malware binary execution, AV/EDR detections, LOLBins, and malicious threat-intel IOCs.",
        "verdict_semantics": "TP on corroborated malicious hash/command/IOC; FP on verified approved enterprise admin tool or reclaimed IOC.",
    },
    "THREAT_INTEL_IOC": {
        "canonical_runtime_archetype": "THREAT_INTELLIGENCE",
        "description": "Corroborated threat-intelligence feed (MISP/malware IP/domain) matches.",
        "verdict_semantics": "TP on active IOC contact without verified exception; FP on verified sinkhole/allowlist.",
    },
    "DNS_ANOMALIES": {
        "canonical_runtime_archetype": "DNS_SECURITY",
        "description": "Excessive DNS queries, unauthorized external resolvers, and DGA/tunneling anomalies.",
        "verdict_semantics": "TP on non-resolver anomalous exfil/external DNS; FP on verified corporate AUTHORIZED_DNS_SERVER.",
    },
    "DATA_EXFILTRATION": {
        "canonical_runtime_archetype": "DATA_TRANSFER",
        "description": "Large outbound transfers outside country or to untrusted external storage.",
        "verdict_semantics": "TP on unapproved high-volume external egress; FP on verified AUTHORIZED_DATA_TRANSFER / APPROVED_EXTERNAL_DESTINATION.",
    },
    "ABNORMAL_NETWORK_TRANSFERS": {
        "canonical_runtime_archetype": "DATA_TRANSFER",
        "description": "Anomalous internal/external session byte-volume transfers and flow spikes.",
        "verdict_semantics": "TP on unauthorized anomalous transfer; FP on verified backup/CDN/approved business transfer.",
    },
    "AVAILABILITY_INFRASTRUCTURE_MONITORING": {
        "canonical_runtime_archetype": "OPERATIONAL_MONITORING",
        "description": "Device/collector log silence, collector delays, EPS drops, and infra resource exhaustion.",
        "verdict_semantics": "TP (OPERATIONAL_ISSUE) on confirmed outage/no-logs outside maintenance; FP on active EPS/maintenance/recovery.",
    },
    "IPS_EXPLOIT_DETECTIONS": {
        "canonical_runtime_archetype": "IPS_IDS",
        "description": "IPS/IDS/WAF exploit signatures (SQLi, RCE, traversal, code injection).",
        "verdict_semantics": "TP on authentic exploit signature attempt; FP on verified authorized scanner or benign signature false match.",
    },
    "APPLICATION_ANOMALIES": {
        "canonical_runtime_archetype": "OPERATIONAL_MONITORING",
        "description": "Application service faults, protocol errors, and non-security app health alerts.",
        "verdict_semantics": "TP on confirmed unscheduled service degradation; FP on verified maintenance/transient noise.",
    },
    "BEHAVIORAL_ANOMALIES": {
        "canonical_runtime_archetype": "AUTHENTICATION_SECURITY",
        "description": "Statistical/UEBA baseline deviations across user, DNS, or traffic volumes.",
        "verdict_semantics": "Evaluated against historical baseline and verified authorization; abstain when baseline/auth missing.",
    },
    "UNKNOWN_OR_UNSUPPORTED": {
        "canonical_runtime_archetype": "GENERIC_UNKNOWN",
        "description": "Rules with missing XML, unparsed logic, or unsupported temporal sequence semantics.",
        "verdict_semantics": "Fail-closed conservative handling; requires rule XML completion or human semantic mapping.",
    },
}


def derive_semantic_archetype(
    rule: Rule,
    canonical_archetype: str,
    ast: Any = None,
    support_info: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Classifies a rule into the normalized detection archetype taxonomy based on
    authoritative rule AST, event filters, statistical operators, and canonical semantics
    — never solely by rule name.
    """
    sup = support_info or {}
    if canonical_archetype == "GENERIC_UNKNOWN" and not sup.get("original_definition_retrieved"):
        return "UNKNOWN_OR_UNSUPPORTED"

    rtxt = f"{getattr(rule, 'pattern_logic', '') or ''}\n{getattr(rule, 'raw_rule_text', '') or ''}".lower()
    rid = str(getattr(rule, "rule_id", None) or getattr(rule, "event_type", None) or "").lower()
    attr_tokens: Set[str] = set()
    event_vals: List[str] = []
    if ast is not None:
        for pred in getattr(ast, "all_predicates", lambda: [])() if hasattr(ast, "all_predicates") else []:
            attr_tokens.add(str(getattr(pred, "attribute", "") or "").lower())
            for v in getattr(pred, "values", []) or []:
                event_vals.append(str(v).lower())
        if getattr(ast, "where_stats", None):
            # Statistical baseline rule: route by underlying telemetry domain or BEHAVIORAL_ANOMALIES
            if canonical_archetype == "DNS_SECURITY":
                return "DNS_ANOMALIES"
            if canonical_archetype == "OPERATIONAL_MONITORING":
                return "AVAILABILITY_INFRASTRUCTURE_MONITORING"
            if canonical_archetype == "FIREWALL_SECURITY":
                return "FIREWALL_POLICY_ENFORCEMENT"
            if canonical_archetype == "AUTHENTICATION_SECURITY":
                return "PRIVILEGED_ACCOUNT_ACTIVITY"
            return "BEHAVIORAL_ANOMALIES"

    ev_blob = " ".join(event_vals) + " " + rtxt
    if canonical_archetype == "NETWORK_RECONNAISSANCE":
        return "NETWORK_SCANNING"
    if canonical_archetype == "WEB_FILTER_POLICY":
        return "WEB_ACCESS_POLICY_VIOLATIONS"
    if canonical_archetype == "CONFIGURATION_MONITORING":
        return "CONFIGURATION_CHANGES"
    if canonical_archetype == "DNS_SECURITY":
        return "DNS_ANOMALIES"
    if canonical_archetype == "THREAT_INTELLIGENCE":
        return "THREAT_INTEL_IOC"
    if canonical_archetype == "IPS_IDS":
        return "IPS_EXPLOIT_DETECTIONS"
    if canonical_archetype == "ENDPOINT_SECURITY":
        return "MALWARE_DETECTIONS"
    if canonical_archetype == "DATA_TRANSFER":
        if "outside" in rid or "exfil" in ev_blob or "country" in rtxt:
            return "DATA_EXFILTRATION"
        return "ABNORMAL_NETWORK_TRANSFERS"
    if canonical_archetype == "OPERATIONAL_MONITORING":
        if any(tok in ev_blob for tok in ("perf", "eps", "no_logs", "log_delay", "cpu", "mem", "disk", "collector", "agent")):
            return "AVAILABILITY_INFRASTRUCTURE_MONITORING"
        return "APPLICATION_ANOMALIES"
    if canonical_archetype == "AUTHENTICATION_SECURITY":
        if any(tok in ev_blob for tok in ("brute", "excess_failed", "multiplehostlogonfailure", "password_spray")):
            return "BRUTE_FORCE_ACTIVITY"
        if any(tok in ev_blob for tok in ("vpn", "priv", "admin", "sudo", "cleartext", "outside_country", "root")):
            return "PRIVILEGED_ACCOUNT_ACTIVITY"
        return "AUTHENTICATION_FAILURES"
    if canonical_archetype == "FIREWALL_SECURITY":
        return "FIREWALL_POLICY_ENFORCEMENT"
    return "UNKNOWN_OR_UNSUPPORTED"


def _compute_ast_equivalence_key(
    *,
    canonical_archetype: str,
    semantic_archetype: str,
    contract: DynamicRuleContract,
    ast: Any,
    has_stat_ops: bool,
    unsupported_ops: List[str],
) -> Optional[str]:
    """
    Computes a deterministic semantic equivalence group key ONLY from verified AST structure,
    mandatory evidence fields, org context requirements, and detection semantics.
    Never groups rules by rule name or description alone.
    """
    if canonical_archetype == "GENERIC_UNKNOWN" or not contract.is_supported_rule:
        return None
    if unsupported_ops and not (set(unsupported_ops) <= {"STATISTICAL_BASELINE_FUNCTION"}):
        return None
    if ast is None:
        return None

    agg_sig = sorted(
        f"{getattr(a, 'func', '')}:{getattr(a, 'attribute', '')}:{getattr(a, 'operator', '')}"
        for a in (getattr(ast, "where_aggs", None) or [])
    )
    stat_sig = sorted(
        f"{getattr(s, 'kind', '')}:{getattr(s, 'stat_func', '')}:{getattr(s, 'stat_metric', '')}"
        for s in (getattr(ast, "where_stats", None) or [])
    )
    cond_sig = sorted(
        f"{c.attribute}:{c.operator}:{c.negated}"
        for c in (contract.rule_conditions or [])
    )
    if not cond_sig and not agg_sig and not stat_sig:
        return None

    payload = {
        "canonical_archetype": canonical_archetype,
        "semantic_archetype": semantic_archetype,
        "cond_sig": cond_sig[:20],
        "agg_sig": agg_sig,
        "stat_sig": stat_sig,
        "group_by": sorted(str(g).lower() for g in (contract.group_by_fields or [])),
        "mandatory_evidence": sorted(contract.mandatory_evidence_fields or []),
        "org_context_types": sorted(contract.approved_organizational_context_types or []),
        "has_stat_ops": has_stat_ops,
        "subpattern_count": len(getattr(ast, "subpatterns", None) or []),
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    return f"EQ-{semantic_archetype}-{digest}"


def _classify_risk_tier(
    *,
    rule: Rule,
    canonical_archetype: str,
    dependency_status: str,
    has_stat_ops: bool,
    unsupported_ops: List[str],
    incident_count: int,
) -> str:
    sev_u = str(getattr(rule, "severity", "MEDIUM") or "MEDIUM").upper().strip()
    if canonical_archetype == "GENERIC_UNKNOWN" or (unsupported_ops and not set(unsupported_ops) <= {"STATISTICAL_BASELINE_FUNCTION"}):
        return "CRITICAL"
    if dependency_status in ("MISSING", "PARTIAL") or has_stat_ops:
        return "HIGH"
    if canonical_archetype in ("ENDPOINT_SECURITY", "THREAT_INTELLIGENCE", "IPS_IDS", "DATA_TRANSFER") or sev_u in ("CRITICAL", "HIGH"):
        return "HIGH" if incident_count > 0 else "MEDIUM"
    if canonical_archetype in ("OPERATIONAL_MONITORING", "WEB_FILTER_POLICY") and dependency_status == "NONE_REQUIRED":
        return "LOW"
    return "MEDIUM"


class RuleContractIntelligenceService:
    """
    AIS 4.2d centralized deterministic rule contract intelligence, prioritization,
    risk-based batch certification, and server-side query engine.
    """

    @classmethod
    async def _compute_incident_utilization(
        cls,
        db: AsyncSession,
    ) -> Tuple[Dict[str, int], Set[str], Dict[str, List[str]]]:
        """
        Computes per-rule incident volume and active benchmark cohort membership (P0)
        from `incidents` and `benchmark_cohort_items` in bulk SQL queries.
        """
        cohort_rows = (
            await db.execute(
                select(BenchmarkCohort.cohort_key, BenchmarkCohortItem.rule_id)
                .join(BenchmarkCohortItem, BenchmarkCohortItem.cohort_id == BenchmarkCohort.id)
                .where(
                    BenchmarkCohort.cohort_key.in_([
                        "AIS_4_1_DEV20",
                        "AIS_3_0_INDEPENDENT_HOLDOUT_100",
                        "AIS_2_6E_FROZEN_20",
                        "AIS_3_2_DEVELOPMENT",
                    ])
                )
            )
        ).all()
        p0_rule_keys: Set[str] = {str(r[1]).strip().lower() for r in cohort_rows if r[1]}

        inc_rows = (
            await db.execute(
                select(Incident.rule_id, Incident.event_type, Incident.incident_id)
            )
        ).all()
        counts_by_rule_db_id: Counter[str] = Counter()
        counts_by_event_type: Counter[str] = Counter()
        sample_incs_by_key: Dict[str, List[str]] = defaultdict(list)

        for r_db_id, ev_type, fid in inc_rows:
            if r_db_id:
                counts_by_rule_db_id[str(r_db_id)] += 1
                if len(sample_incs_by_key[str(r_db_id)]) < 10:
                    sample_incs_by_key[str(r_db_id)].append(str(fid))
            if ev_type:
                ev_l = str(ev_type).strip().lower()
                counts_by_event_type[ev_l] += 1
                if len(sample_incs_by_key[ev_l]) < 10:
                    sample_incs_by_key[ev_l].append(str(fid))

        merged_counts: Dict[str, int] = {}
        for k, v in counts_by_rule_db_id.items():
            merged_counts[k] = v
        for k, v in counts_by_event_type.items():
            merged_counts[k] = max(merged_counts.get(k, 0), v)
        return merged_counts, p0_rule_keys, sample_incs_by_key

    @classmethod
    def _evaluate_rule_contract_deterministic(
        cls,
        *,
        rule: Rule,
        semantics: Any,
        existing_rec: Optional[RuleContractRecord],
        resolved_deps_map: Dict[str, List[str]],
        incident_count: int,
        is_p0: bool,
        p1_threshold: int,
    ) -> Dict[str, Any]:
        """
        Purely deterministic verification of a single rule's contract, lifecycle state,
        semantic archetype, equivalence group, dependency status, risk tier, and batch eligibility.
        Zero LLM calls.
        """
        contract = RuleIntelligenceEngine.build_dynamic_contract(
            rule=rule,
            semantics=semantics,
            persisted_record=existing_rec,
        )
        sup_default = classify_rule_support(
            rule,
            contract_approval_state=contract.approval_state.value,
            resolved_dependencies=resolved_deps_map,
        )
        rtxt = str(getattr(rule, "pattern_logic", "") or getattr(rule, "raw_rule_text", "") or "").strip()
        ast = (
            RuleExpressionParser.parse(
                contract.fortisiem_rule_id,
                rtxt,
                resolved_dependencies=resolved_deps_map,
                allow_cross_subpattern=True,
                allow_statistical_evaluation=True,
            )
            if rtxt
            else None
        )

        dep_refs = [
            str(d.get("identifier") if isinstance(d, dict) else d)
            for d in (sup_default.get("dependency_refs") or [])
            if (d.get("identifier") if isinstance(d, dict) else d)
        ]
        unresolved = list(sup_default.get("unresolved_dependencies") or [])
        if not dep_refs:
            dep_status = "NONE_REQUIRED"
        elif not unresolved:
            dep_status = "RESOLVED"
        elif len(unresolved) < len(dep_refs):
            dep_status = "PARTIAL"
        else:
            dep_status = "MISSING"

        ev_groups = [d for d in dep_refs if classify_dependency_identifier(d) == "EVENT_GROUP"]
        dev_groups = [d for d in dep_refs if classify_dependency_identifier(d) == "DEVICE_GROUP"]
        ref_lists = [d for d in dep_refs if classify_dependency_identifier(d) not in ("EVENT_GROUP", "DEVICE_GROUP")]

        ast_stat_ops = list(getattr(ast, "unsupported_operators", []) or []) if ast else list(sup_default.get("unsupported_operators") or [])
        default_unsup_ops = list(sup_default.get("unsupported_operators") or [])
        has_stat_ops = "STATISTICAL_BASELINE_FUNCTION" in default_unsup_ops
        blocking_unsup_ops = [op for op in ast_stat_ops if op != "STATISTICAL_BASELINE_FUNCTION"]

        has_xml_or_auth_def = (
            str(getattr(rule, "source_type", "") or "").upper() == "AUTHORITATIVE_XML"
            and bool(sup_default.get("original_definition_retrieved"))
        )
        parsed_with_stat = bool(
            ast
            and not ast.parse_errors
            and (ast.if_root is not None or ast.where_aggs or ast.where_stats or ast.subpatterns)
        )

        checks = {
            "1_authoritative_xml_definition": has_xml_or_auth_def,
            "2_rule_version_recorded": int(getattr(rule, "current_version_number", 0) or 0) >= 1,
            "3_mandatory_where_conditions": bool(ast and (ast.where_aggs or ast.where_stats or ast.if_root is not None)),
            "4_event_filters_parsed": bool(ast and (ast.if_root is not None or ast.subpatterns)),
            "5_event_group_membership": all(g not in unresolved for g in ev_groups),
            "6_device_group_membership": all(g not in unresolved for g in dev_groups),
            "7_network_app_reference_lists": all(g not in unresolved for g in ref_lists),
            "8_aggregation_conditions": bool(contract.aggregation_logic),
            "9_grouping_attributes": bool(contract.group_by_fields) or not bool(ast and (ast.where_aggs or ast.where_stats)),
            "10_event_count_thresholds": bool(
                contract.thresholds and (contract.thresholds.get("value") is not None or contract.thresholds.get("raw"))
            ) or not bool(ast and ast.where_aggs),
            "11_correlation_time_windows": bool(contract.time_window or (ast and ast.time_window_seconds is not None)),
            "12_multi_event_sequences": "TEMPORAL_SEQUENCE_FOLLOWED_BY" not in blocking_unsup_ops and "FOLLOWED_BY" not in blocking_unsup_ops,
            "13_required_evidence_populated": bool(contract.mandatory_evidence_fields),
            "14_trigger_condition_resolution": bool(sup_default.get("successfully_parsed")) or parsed_with_stat,
            "15_verdict_semantics_defined": contract.rule_archetype != "GENERIC_UNKNOWN" and bool(contract.tp_criteria and contract.fp_criteria),
            "16_deterministic_execution_correctness": (
                bool(sup_default.get("executable"))
                or sup_default.get("classification") in ("COMPLETE_AND_EXECUTABLE", "COMPLETE_PARTIALLY_SUPPORTED")
                or (parsed_with_stat and not blocking_unsup_ops and not unresolved)
            ),
        }

        blockers: List[str] = []
        if not checks["1_authoritative_xml_definition"]:
            blockers.append("MISSING_AUTHORITATIVE_XML")
        if unresolved:
            blockers.append(f"UNRESOLVED_DEPENDENCIES:{','.join(unresolved)}")
        if not checks["14_trigger_condition_resolution"]:
            blockers.append("PARSE_FAILURE_OR_EMPTY_LOGIC")
        if not checks["15_verdict_semantics_defined"]:
            blockers.append("GENERIC_OR_MISSING_SEMANTICS")
        if blocking_unsup_ops:
            blockers.extend(f"UNSUPPORTED_OPERATOR:{op}" for op in blocking_unsup_ops)

        technically_verified = (
            checks["1_authoritative_xml_definition"]
            and not unresolved
            and checks["14_trigger_condition_resolution"]
            and checks["15_verdict_semantics_defined"]
            and not blocking_unsup_ops
        )

        # Priority P0 / P1 / P2 / P3
        rule_status_u = str(getattr(rule, "status", "ACTIVE") or "ACTIVE").upper().strip()
        if is_p0:
            priority_tier = "P0"
        elif incident_count >= max(2, p1_threshold) and incident_count > 0:
            priority_tier = "P1"
        elif incident_count > 0:
            priority_tier = "P2"
        else:
            priority_tier = "P3"

        semantic_archetype = derive_semantic_archetype(rule, contract.rule_archetype, ast=ast, support_info=sup_default)
        risk_tier = _classify_risk_tier(
            rule=rule,
            canonical_archetype=contract.rule_archetype,
            dependency_status=dep_status,
            has_stat_ops=has_stat_ops,
            unsupported_ops=blocking_unsup_ops,
            incident_count=incident_count,
        )
        equiv_key = _compute_ast_equivalence_key(
            canonical_archetype=contract.rule_archetype,
            semantic_archetype=semantic_archetype,
            contract=contract,
            ast=ast,
            has_stat_ops=has_stat_ops,
            unsupported_ops=blocking_unsup_ops,
        )

        # Detect staleness on existing certified contracts (never silently transfer approvals on definition or semantic drift)
        stale_reason: Optional[str] = None
        was_certified = existing_rec is not None and is_certified_contract_state(existing_rec.approval_state)
        if was_certified and existing_rec is not None:
            if existing_rec.rule_definition_hash and existing_rec.rule_definition_hash != contract.rule_definition_hash:
                stale_reason = "RULE_DEFINITION_HASH_CHANGED"
            elif existing_rec.contract_hash and existing_rec.contract_hash != contract.contract_hash:
                stale_reason = "SEMANTIC_CONTRACT_HASH_CHANGED"
            elif not technically_verified:
                stale_reason = f"VERIFICATION_FAILED:{','.join(blockers[:2]) or 'UNKNOWN'}"

        # Lifecycle state & approval state resolution (never auto-certify!)
        if was_certified and not stale_reason:
            approval_state = str(existing_rec.approval_state).upper()
            lifecycle_state = "CERTIFIED"
        elif stale_reason:
            approval_state = ContractApprovalState.EXPIRED.value
            lifecycle_state = "STALE"
        elif existing_rec is not None and str(existing_rec.approval_state).upper() == "REJECTED":
            approval_state = "REJECTED"
            lifecycle_state = "REJECTED"
        elif technically_verified:
            # Machine verified! Can be HUMAN_APPROVAL_PENDING or ELIGIBLE_MACHINE_VERIFIED (if P3 & LOW risk & 0 incidents)
            if priority_tier == "P3" and risk_tier == "LOW" and incident_count == 0 and dep_status == "NONE_REQUIRED" and not has_stat_ops:
                approval_state = ContractApprovalState.ELIGIBLE_MACHINE_VERIFIED.value
                lifecycle_state = "ELIGIBLE_MACHINE_VERIFIED"
            else:
                approval_state = ContractApprovalState.HUMAN_APPROVAL_PENDING.value
                lifecycle_state = "HUMAN_APPROVAL_PENDING"
        else:
            approval_state = ContractApprovalState.VERIFICATION_PENDING.value
            lifecycle_state = "BLOCKED"

        # Batch eligibility (all 8 Section 7 requirements enforced strictly)
        batch_eligible = bool(
            technically_verified
            and lifecycle_state in ("HUMAN_APPROVAL_PENDING", "ELIGIBLE_MACHINE_VERIFIED", "MACHINE_VERIFIED")
            and checks["1_authoritative_xml_definition"]
            and checks["13_required_evidence_populated"]
            and dep_status in ("NONE_REQUIRED", "RESOLVED")
            and not blocking_unsup_ops
            and not has_stat_ops
            and equiv_key is not None
            and not stale_reason
        )

        ver_summary = {
            "technically_verified": technically_verified,
            "checks": checks,
            "blockers": blockers,
            "missing_dependencies": unresolved,
            "dependency_refs": dep_refs,
            "support_classification": sup_default.get("classification"),
            "semantic_archetype": semantic_archetype,
            "has_statistical_baseline": has_stat_ops,
            "blocking_unsupported_operators": blocking_unsup_ops,
            "rule_status": rule_status_u,
            "verified_at": utc_now().isoformat(),
        }

        return {
            "contract": contract,
            "approval_state": approval_state,
            "lifecycle_state": lifecycle_state,
            "risk_tier": risk_tier,
            "priority_tier": priority_tier,
            "incident_count": incident_count,
            "dependency_status": dep_status,
            "batch_eligible": batch_eligible,
            "equivalence_group_key": equiv_key,
            "stale_reason": stale_reason,
            "verification_summary": ver_summary,
            "technically_verified": technically_verified,
            "blockers": blockers,
        }

    @classmethod
    async def reconcile_all_rule_contracts(
        cls,
        db: AsyncSession,
        *,
        actor_username: str = "system_inventory",
        persist: bool = True,
        limit: Optional[int] = None,
        rule_ids: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Performs automated deterministic inventory, classification, incident-weighted prioritization,
        and 16-point technical verification across rules in PostgreSQL/SQLite.
        Zero LLM calls. Preserves valid existing CERTIFIED contracts unless definition/semantics changed.
        """
        rules_stmt = select(Rule).order_by(Rule.name.asc())
        if rule_ids:
            clean_rids = [str(r).strip() for r in rule_ids if str(r).strip()]
            if clean_rids:
                rules_stmt = rules_stmt.where(or_(Rule.rule_id.in_(clean_rids), Rule.id.in_(clean_rids)))
        if limit is not None:
            rules_stmt = rules_stmt.limit(limit)
        rules = (await db.execute(rules_stmt)).scalars().all()
        if not rules:
            return {"total_rules": 0, "processed": 0, "created": 0, "updated": 0, "preserved_certified": 0}

        rule_ids = [r.id for r in rules]
        recs_res = await db.execute(
            select(RuleContractRecord)
            .where(RuleContractRecord.rule_db_id.in_(rule_ids), RuleContractRecord.is_active.is_(True))
            .order_by(desc(RuleContractRecord.contract_version))
        )
        rec_by_rule: Dict[str, RuleContractRecord] = {}
        for rec in recs_res.scalars().all():
            if rec.rule_db_id not in rec_by_rule:
                rec_by_rule[rec.rule_db_id] = rec

        snaps_res = await db.execute(
            select(RuleIntelligenceSnapshot).where(RuleIntelligenceSnapshot.rule_id.in_(rule_ids))
        )
        snap_by_rule: Dict[str, RuleIntelligenceSnapshot] = {
            s.rule_id: s for s in snaps_res.scalars().all()
        }

        dep_rows = (
            await db.execute(select(RuleDependency).where(RuleDependency.membership_available == True))
        ).scalars().all()
        deps_cache: Dict[Tuple[str, str], Dict[str, List[str]]] = {}

        inc_counts, p0_rule_keys, _ = await cls._compute_incident_utilization(db)
        nonzero_vols = sorted([v for v in inc_counts.values() if v > 0], reverse=True)
        p1_threshold = nonzero_vols[max(0, min(len(nonzero_vols) - 1, max(1, len(nonzero_vols) // 4)))] if nonzero_vols else 5

        created = 0
        updated = 0
        preserved_certified = 0
        stale_invalidated = 0
        lifecycle_counts: Counter[str] = Counter()
        priority_counts: Counter[str] = Counter()
        archetype_counts: Counter[str] = Counter()

        for rule in rules:
            dk = (getattr(rule, "siem_instance_id", None) or "default", getattr(rule, "organization_scope", None) or "GLOBAL")
            if dk not in deps_cache:
                deps_cache[dk] = resolve_tenant_dependencies_from_rows(
                    dep_rows, siem_instance_id=dk[0], tenant_scope=dk[1]
                ).resolved_map

            existing_rec = rec_by_rule.get(rule.id)
            snap = snap_by_rule.get(rule.id)
            semantics = reconstruct_semantics_from_snapshot(snap) if snap else RuleIntelligenceAnalyzer.analyze_rule(rule)

            rid_l = str(getattr(rule, "rule_id", "") or "").strip().lower()
            ev_l = str(getattr(rule, "event_type", "") or "").strip().lower()
            inc_cnt = max(inc_counts.get(rule.id, 0), inc_counts.get(rid_l, 0), inc_counts.get(ev_l, 0))
            is_p0 = (rid_l in p0_rule_keys) or (ev_l in p0_rule_keys)

            ev = cls._evaluate_rule_contract_deterministic(
                rule=rule,
                semantics=semantics,
                existing_rec=existing_rec,
                resolved_deps_map=deps_cache[dk],
                incident_count=inc_cnt,
                is_p0=is_p0,
                p1_threshold=p1_threshold,
            )

            lifecycle_counts[ev["lifecycle_state"]] += 1
            priority_counts[ev["priority_tier"]] += 1
            archetype_counts[ev["verification_summary"]["semantic_archetype"]] += 1

            if not persist:
                continue

            contract: DynamicRuleContract = ev["contract"]
            contract_json_dump = contract.model_dump(mode="json")
            contract_json_dump["approval_state"] = ev["approval_state"]

            if existing_rec is None:
                new_rec = RuleContractRecord(
                    id=str(uuid.uuid4()),
                    contract_id=contract.contract_id,
                    contract_version=contract.contract_version,
                    rule_db_id=rule.id,
                    fortisiem_rule_id=contract.fortisiem_rule_id,
                    rule_name=contract.rule_name,
                    rule_definition_hash=contract.rule_definition_hash,
                    primary_archetype=contract.rule_archetype,
                    secondary_archetype=contract.secondary_archetype,
                    mapping_rationale=contract.mapping_rationale,
                    approval_state=ev["approval_state"],
                    lifecycle_state=ev["lifecycle_state"],
                    risk_tier=ev["risk_tier"],
                    priority_tier=ev["priority_tier"],
                    incident_count=ev["incident_count"],
                    dependency_status=ev["dependency_status"],
                    batch_eligible=ev["batch_eligible"],
                    equivalence_group_key=ev["equivalence_group_key"],
                    verification_summary_json=ev["verification_summary"],
                    stale_reason=ev["stale_reason"],
                    is_active=True,
                    contract_hash=contract.contract_hash,
                    policy_provenance="AIS42D_AUTOMATED_DETERMINISTIC_VERIFICATION",
                    contract_json=contract_json_dump,
                    overrides_json={"technical_verification": ev["verification_summary"]},
                    created_by=actor_username,
                )
                db.add(new_rec)
                created += 1
            else:
                if is_certified_contract_state(existing_rec.approval_state) and not ev["stale_reason"]:
                    preserved_certified += 1
                elif ev["stale_reason"]:
                    stale_invalidated += 1
                existing_rec.rule_name = contract.rule_name
                existing_rec.rule_definition_hash = contract.rule_definition_hash
                existing_rec.primary_archetype = contract.rule_archetype
                existing_rec.secondary_archetype = contract.secondary_archetype
                existing_rec.mapping_rationale = contract.mapping_rationale
                existing_rec.approval_state = ev["approval_state"]
                existing_rec.lifecycle_state = ev["lifecycle_state"]
                existing_rec.risk_tier = ev["risk_tier"]
                existing_rec.priority_tier = ev["priority_tier"]
                existing_rec.incident_count = ev["incident_count"]
                existing_rec.dependency_status = ev["dependency_status"]
                existing_rec.batch_eligible = ev["batch_eligible"]
                existing_rec.equivalence_group_key = ev["equivalence_group_key"]
                existing_rec.verification_summary_json = ev["verification_summary"]
                existing_rec.stale_reason = ev["stale_reason"]
                existing_rec.contract_hash = contract.contract_hash
                existing_rec.contract_json = contract_json_dump
                merged_ovr = dict(existing_rec.overrides_json or {})
                merged_ovr["technical_verification"] = ev["verification_summary"]
                existing_rec.overrides_json = merged_ovr
                db.add(existing_rec)
                updated += 1

        if persist:
            db.add(
                AuditLog(
                    username=actor_username,
                    action="RULE_CONTRACTS_AUTOMATED_INVENTORY_RECONCILED",
                    resource_type="RULE_CONTRACT",
                    resource_id="BULK_INVENTORY",
                    details={
                        "total_rules": len(rules),
                        "created": created,
                        "updated": updated,
                        "preserved_certified": preserved_certified,
                        "stale_invalidated": stale_invalidated,
                        "lifecycle_counts": dict(lifecycle_counts),
                        "priority_counts": dict(priority_counts),
                    },
                )
            )
            await db.commit()
            CacheService.invalidate_rule_intelligence_caches()

        return {
            "total_rules": len(rules),
            "processed": len(rules),
            "created": created,
            "updated": updated,
            "preserved_certified": preserved_certified,
            "stale_invalidated": stale_invalidated,
            "lifecycle_counts": dict(lifecycle_counts),
            "priority_counts": dict(priority_counts),
            "archetype_counts": dict(archetype_counts),
        }

    @classmethod
    async def list_contracts_paginated(
        cls,
        db: AsyncSession,
        *,
        current_user: Any,
        page: int = 1,
        page_size: int = 25,
        search: Optional[str] = None,
        status_filter: Optional[str] = None,
        archetype: Optional[str] = None,
        risk_tier: Optional[str] = None,
        priority_tier: Optional[str] = None,
        dependency_status: Optional[str] = None,
        batch_eligible: Optional[bool] = None,
        pending_only: bool = True,
        sort_by: str = "incident_count",
        sort_dir: str = "desc",
    ) -> Dict[str, Any]:
        """
        Server-side paginated, filtered, sorted Rule Contract listing backed by PostgreSQL/SQLite.
        Defaults to actionable pending items unless filters specify otherwise.
        """
        base_stmt = apply_rule_org_filter(
            select(Rule, RuleContractRecord).outerjoin(
                RuleContractRecord,
                (RuleContractRecord.rule_db_id == Rule.id) & (RuleContractRecord.is_active.is_(True)),
            ),
            Rule.organization_scope,
            current_user,
        )

        rows_all = (await db.execute(base_stmt)).all()
        counts, items_enriched = cls._build_enriched_contract_items(
            rows_all,
            search=search,
            status_filter=status_filter,
            archetype=archetype,
            risk_tier=risk_tier,
            priority_tier=priority_tier,
            dependency_status=dependency_status,
            batch_eligible=batch_eligible,
            pending_only=pending_only,
        )

        # Fallback if pending_only yielded 0 because rules haven't been inventoried yet
        if pending_only and (not status_filter or status_filter.upper() == "ALL") and not items_enriched and rows_all and counts["provisional"] > 0:
            return await cls.list_contracts_paginated(
                db,
                current_user=current_user,
                page=page,
                page_size=page_size,
                search=search,
                status_filter="ALL",
                archetype=archetype,
                risk_tier=risk_tier,
                priority_tier=priority_tier,
                dependency_status=dependency_status,
                batch_eligible=batch_eligible,
                pending_only=False,
                sort_by=sort_by,
                sort_dir=sort_dir,
            )

        # Sorting
        rev = str(sort_dir or "desc").lower() == "desc"
        prio_order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
        if sort_by == "priority":
            items_enriched.sort(
                key=lambda x: (prio_order.get(x["priority_tier"], 9), -x["incident_count"], x["rule_name"].lower()),
                reverse=rev,
            )
        elif sort_by == "rule_name":
            items_enriched.sort(key=lambda x: x["rule_name"].lower(), reverse=rev)
        elif sort_by == "updated_at":
            items_enriched.sort(key=lambda x: str(x["updated_at"] or ""), reverse=rev)
        else:
            items_enriched.sort(
                key=lambda x: (x["incident_count"], -prio_order.get(x["priority_tier"], 9)),
                reverse=rev,
            )

        total_filtered = len(items_enriched)
        safe_page = max(1, page)
        safe_size = max(1, min(200, page_size))
        start_idx = (safe_page - 1) * safe_size
        page_items = items_enriched[start_idx : start_idx + safe_size]

        return {
            "page": safe_page,
            "page_size": safe_size,
            "total": total_filtered,
            "total_pages": max(1, (total_filtered + safe_size - 1) // safe_size),
            "summary_counts": counts,
            "items": page_items,
        }

    @classmethod
    def _build_enriched_contract_items(
        cls,
        rows_all: List[Any],
        *,
        search: Optional[str] = None,
        status_filter: Optional[str] = None,
        archetype: Optional[str] = None,
        risk_tier: Optional[str] = None,
        priority_tier: Optional[str] = None,
        dependency_status: Optional[str] = None,
        batch_eligible: Optional[bool] = None,
        pending_only: bool = True,
    ) -> Tuple[Dict[str, int], List[Dict[str, Any]]]:
        """Shared enrichment and filtering logic for contract listing, priority queue, and eligible selection."""
        counts = {
            "total_rules": len(rows_all),
            "provisional": 0,
            "machine_verified": 0,
            "human_approval_pending": 0,
            "eligible_machine_verified": 0,
            "certified": 0,
            "blocked": 0,
            "stale": 0,
            "rejected": 0,
            "batch_eligible": 0,
        }
        items_enriched: List[Dict[str, Any]] = []
        for rule, rec in rows_all:
            if rec is not None:
                lstate = str(rec.lifecycle_state or rec.approval_state or "PROVISIONAL").upper()
                astate = str(rec.approval_state or "PROVISIONAL").upper()
                if astate in ("APPROVED", "CERTIFIED"):
                    lstate = "CERTIFIED"
                elif astate == "VERIFICATION_PENDING" and lstate == "PROVISIONAL":
                    lstate = "BLOCKED"
                arch_val = rec.primary_archetype
                vsum = rec.verification_summary_json or {}
                sem_arch = vsum.get("semantic_archetype") or arch_val
                r_tier = rec.risk_tier or "MEDIUM"
                p_tier = rec.priority_tier or "P3"
                inc_cnt = int(rec.incident_count or 0)
                dep_st = rec.dependency_status or "UNKNOWN"
                b_elig = bool(rec.batch_eligible)
                eq_key = rec.equivalence_group_key
                stale_rsn = rec.stale_reason
                c_id = rec.contract_id
                c_ver = rec.contract_version
                c_hash = rec.contract_hash
                c_json = rec.contract_json or {}
                mand_ev = list(c_json.get("mandatory_evidence_fields") or [])
                org_types = list(c_json.get("approved_organizational_context_types") or [])
                blockers = list(vsum.get("blockers") or [])
                checks_passed = int(sum(1 for v in (vsum.get("checks") or {}).values() if v))
                checks_total = int(len(vsum.get("checks") or {}))
            else:
                lstate = "PROVISIONAL"
                astate = "PROVISIONAL"
                arch_val = "GENERIC_UNKNOWN"
                sem_arch = "UNKNOWN_OR_UNSUPPORTED"
                r_tier = "MEDIUM"
                p_tier = "P3"
                inc_cnt = 0
                dep_st = "UNKNOWN"
                b_elig = False
                eq_key = None
                stale_rsn = None
                c_id = f"DRC-{rule.rule_id}-V1"
                c_ver = 1
                c_hash = ""
                mand_ev = []
                org_types = []
                blockers = ["NOT_YET_INVENTORIED"]
                checks_passed = 0
                checks_total = 0

            if lstate == "CERTIFIED":
                counts["certified"] += 1
            elif lstate == "HUMAN_APPROVAL_PENDING":
                counts["human_approval_pending"] += 1
                counts["machine_verified"] += 1
            elif lstate == "ELIGIBLE_MACHINE_VERIFIED":
                counts["eligible_machine_verified"] += 1
                counts["machine_verified"] += 1
            elif lstate == "MACHINE_VERIFIED":
                counts["machine_verified"] += 1
            elif lstate == "BLOCKED":
                counts["blocked"] += 1
            elif lstate == "STALE":
                counts["stale"] += 1
            elif lstate == "REJECTED":
                counts["rejected"] += 1
            else:
                counts["provisional"] += 1
            if b_elig:
                counts["batch_eligible"] += 1

            item = {
                "rule_db_id": rule.id,
                "fortisiem_rule_id": rule.rule_id,
                "rule_name": rule.name,
                "source_vendor": "FortiSIEM",
                "rule_status": rule.status,
                "rule_archetype": arch_val,
                "semantic_archetype": sem_arch,
                "contract_id": c_id,
                "contract_version": c_ver,
                "approval_state": astate,
                "lifecycle_state": lstate,
                "risk_tier": r_tier,
                "priority_tier": p_tier,
                "incident_count": inc_cnt,
                "dependency_status": dep_st,
                "batch_eligible": b_elig,
                "equivalence_group_key": eq_key,
                "stale_reason": stale_rsn,
                "blockers": blockers,
                "checks_passed": checks_passed,
                "checks_total": checks_total,
                "common_detection_semantics": NORMALIZED_ARCHETYPE_CATALOG.get(sem_arch, {}).get("verdict_semantics", ""),
                "mandatory_evidence_fields": mand_ev,
                "approved_organizational_context_types": org_types,
                "is_supported_rule": arch_val != "GENERIC_UNKNOWN",
                "contract_hash": c_hash,
                "approved_by": rec.reviewer if rec else None,
                "approved_at": rec.approved_at.isoformat() if (rec and rec.approved_at) else None,
                "persisted": rec is not None,
                "updated_at": rec.updated_at.isoformat() if (rec and rec.updated_at) else (rule.updated_at.isoformat() if rule.updated_at else None),
            }

            if status_filter and status_filter.upper() != "ALL":
                sf = status_filter.upper().strip()
                if sf == "PENDING_ACTION":
                    if lstate not in ("HUMAN_APPROVAL_PENDING", "BLOCKED", "STALE", "MACHINE_VERIFIED"):
                        continue
                elif lstate != sf and astate != sf:
                    continue
            elif pending_only:
                if lstate not in ("HUMAN_APPROVAL_PENDING", "BLOCKED", "STALE", "MACHINE_VERIFIED"):
                    continue

            if archetype and archetype.upper() != "ALL":
                au = archetype.upper().strip()
                if arch_val.upper() != au and sem_arch.upper() != au:
                    continue
            if risk_tier and risk_tier.upper() != "ALL" and r_tier.upper() != risk_tier.upper().strip():
                continue
            if priority_tier and priority_tier.upper() != "ALL" and p_tier.upper() != priority_tier.upper().strip():
                continue
            if dependency_status and dependency_status.upper() != "ALL" and dep_st.upper() != dependency_status.upper().strip():
                continue
            if batch_eligible is not None and b_elig != batch_eligible:
                continue
            if search and search.strip():
                q = search.strip().lower()
                if q not in rule.name.lower() and q not in str(rule.rule_id).lower() and q not in arch_val.lower() and q not in sem_arch.lower():
                    continue
            items_enriched.append(item)
        return counts, items_enriched

    @classmethod
    async def get_eligible_selection_for_filter(
        cls,
        db: AsyncSession,
        *,
        current_user: Any,
        search: Optional[str] = None,
        status_filter: Optional[str] = None,
        archetype: Optional[str] = None,
        risk_tier: Optional[str] = None,
        priority_tier: Optional[str] = None,
        dependency_status: Optional[str] = None,
        pending_only: bool = True,
    ) -> Dict[str, Any]:
        """Returns exact batch-eligible rule IDs and contract hashes matching the active filter (never hidden/ineligible rules)."""
        base_stmt = apply_rule_org_filter(
            select(Rule, RuleContractRecord).outerjoin(
                RuleContractRecord,
                (RuleContractRecord.rule_db_id == Rule.id) & (RuleContractRecord.is_active.is_(True)),
            ),
            Rule.organization_scope,
            current_user,
        )
        rows_all = (await db.execute(base_stmt)).all()
        _, items_enriched = cls._build_enriched_contract_items(
            rows_all,
            search=search,
            status_filter=status_filter,
            archetype=archetype,
            risk_tier=risk_tier,
            priority_tier=priority_tier,
            dependency_status=dependency_status,
            batch_eligible=True,
            pending_only=pending_only,
        )
        eligible_items = [
            it for it in items_enriched
            if it["batch_eligible"] and it["lifecycle_state"] == "HUMAN_APPROVAL_PENDING" and it["contract_hash"]
        ]
        return {
            "total_eligible": len(eligible_items),
            "total_incident_coverage": sum(int(it["incident_count"] or 0) for it in eligible_items),
            "rule_ids": [it["fortisiem_rule_id"] for it in eligible_items],
            "contract_hashes": {it["fortisiem_rule_id"]: it["contract_hash"] for it in eligible_items},
            "items": eligible_items,
        }

    @classmethod
    async def get_priority_certification_queue(
        cls,
        db: AsyncSession,
        *,
        current_user: Any,
        priority_tier: str = "P0",
    ) -> Dict[str, Any]:
        """
        Reconciles live DB state for the Priority Certification Queue (default P0),
        separating certified, batch-eligible, individual-review, and blocked contracts
        alongside incident-weighted coverage metrics.
        """
        p_norm = str(priority_tier or "P0").upper().strip()
        if p_norm not in ("P0", "P1", "P2", "P3"):
            p_norm = "P0"
        base_stmt = apply_rule_org_filter(
            select(Rule, RuleContractRecord).outerjoin(
                RuleContractRecord,
                (RuleContractRecord.rule_db_id == Rule.id) & (RuleContractRecord.is_active.is_(True)),
            ),
            Rule.organization_scope,
            current_user,
        )
        rows_all = (await db.execute(base_stmt)).all()
        _, all_items = cls._build_enriched_contract_items(
            rows_all,
            status_filter="ALL",
            priority_tier=p_norm,
            pending_only=False,
        )
        all_items.sort(key=lambda x: (-int(x["incident_count"] or 0), x["rule_name"].lower()))

        certified: List[Dict[str, Any]] = []
        batch_eligible: List[Dict[str, Any]] = []
        individual_review: List[Dict[str, Any]] = []
        blocked: List[Dict[str, Any]] = []
        other: List[Dict[str, Any]] = []

        for it in all_items:
            lc = it["lifecycle_state"]
            if lc == "CERTIFIED":
                certified.append(it)
            elif lc in ("BLOCKED", "STALE") or it["dependency_status"] in ("MISSING", "PARTIAL"):
                blocked.append(it)
            elif lc == "HUMAN_APPROVAL_PENDING" and it["batch_eligible"]:
                batch_eligible.append(it)
            elif lc in ("HUMAN_APPROVAL_PENDING", "MACHINE_VERIFIED"):
                individual_review.append(it)
            else:
                other.append(it)

        total_inc = sum(int(x["incident_count"] or 0) for x in all_items)
        cert_inc = sum(int(x["incident_count"] or 0) for x in certified)
        elig_inc = sum(int(x["incident_count"] or 0) for x in batch_eligible)
        indiv_inc = sum(int(x["incident_count"] or 0) for x in individual_review)
        blk_inc = sum(int(x["incident_count"] or 0) for x in blocked)

        return {
            "priority_tier": p_norm,
            "total_rules": len(all_items),
            "total_incidents": total_inc,
            "counts": {
                "certified": len(certified),
                "batch_eligible": len(batch_eligible),
                "individual_review_required": len(individual_review),
                "blocked": len(blocked),
                "other": len(other),
            },
            "incident_weighted_coverage": {
                "certified_incidents": cert_inc,
                "certified_pct": round((cert_inc / total_inc) * 100.0, 2) if total_inc > 0 else 0.0,
                "batch_eligible_incidents": elig_inc,
                "projected_if_batch_certified_pct": round(((cert_inc + elig_inc) / total_inc) * 100.0, 2) if total_inc > 0 else 0.0,
                "individual_review_incidents": indiv_inc,
                "blocked_incidents": blk_inc,
            },
            "already_certified": certified,
            "batch_eligible": batch_eligible,
            "individual_review_required": individual_review,
            "blocked": blocked,
        }

    @classmethod
    async def get_incident_weighted_coverage_report(
        cls,
        db: AsyncSession,
        *,
        current_user: Any,
    ) -> Dict[str, Any]:
        """Generates the Section 6 incident-weighted rule and archetype coverage report from live DB state."""
        rows = (
            await db.execute(
                apply_rule_org_filter(
                    select(Rule, RuleContractRecord).outerjoin(
                        RuleContractRecord,
                        (RuleContractRecord.rule_db_id == Rule.id) & (RuleContractRecord.is_active.is_(True)),
                    ),
                    Rule.organization_scope,
                    current_user,
                )
            )
        ).all()

        total_rules = len(rows)
        active_rules = sum(1 for r, _ in rows if str(getattr(r, "status", "ACTIVE") or "ACTIVE").upper() == "ACTIVE")
        total_incidents = 0
        rules_with_incidents = 0
        verified_inc_vol = 0
        certified_inc_vol = 0
        blocked_inc_vol = 0
        human_review_rules = 0

        by_priority: Dict[str, Dict[str, int]] = {
            p: {"rules": 0, "incidents": 0, "verified_rules": 0, "certified_rules": 0, "blocked_rules": 0}
            for p in ("P0", "P1", "P2", "P3")
        }
        by_archetype: Dict[str, Dict[str, Any]] = {}
        top_rules: List[Dict[str, Any]] = []

        for r, rec in rows:
            inc_cnt = int(rec.incident_count or 0) if rec else 0
            p_tier = (rec.priority_tier or "P3") if rec else "P3"
            lstate = str((rec.lifecycle_state if rec else None) or (rec.approval_state if rec else "PROVISIONAL")).upper()
            if rec and str(rec.approval_state).upper() in ("APPROVED", "CERTIFIED"):
                lstate = "CERTIFIED"
            arch = ((rec.verification_summary_json or {}).get("semantic_archetype") if rec else None) or (rec.primary_archetype if rec else "UNKNOWN_OR_UNSUPPORTED")

            total_incidents += inc_cnt
            if inc_cnt > 0:
                rules_with_incidents += 1
            is_ver = lstate in ("HUMAN_APPROVAL_PENDING", "ELIGIBLE_MACHINE_VERIFIED", "MACHINE_VERIFIED", "CERTIFIED")
            is_cert = lstate == "CERTIFIED"
            is_blk = lstate in ("BLOCKED", "STALE")
            if is_ver:
                verified_inc_vol += inc_cnt
            if is_cert:
                certified_inc_vol += inc_cnt
            if is_blk:
                blocked_inc_vol += inc_cnt
            if lstate in ("HUMAN_APPROVAL_PENDING", "BLOCKED", "STALE"):
                human_review_rules += 1

            pb = by_priority.setdefault(p_tier, {"rules": 0, "incidents": 0, "verified_rules": 0, "certified_rules": 0, "blocked_rules": 0})
            pb["rules"] += 1
            pb["incidents"] += inc_cnt
            if is_ver:
                pb["verified_rules"] += 1
            if is_cert:
                pb["certified_rules"] += 1
            if is_blk:
                pb["blocked_rules"] += 1

            ab = by_archetype.setdefault(
                arch,
                {"archetype": arch, "rules": 0, "incidents": 0, "verified_rules": 0, "certified_rules": 0, "blocked_rules": 0},
            )
            ab["rules"] += 1
            ab["incidents"] += inc_cnt
            if is_ver:
                ab["verified_rules"] += 1
            if is_cert:
                ab["certified_rules"] += 1
            if is_blk:
                ab["blocked_rules"] += 1

            if inc_cnt > 0:
                top_rules.append({
                    "rule_id": r.rule_id,
                    "rule_name": r.name,
                    "priority_tier": p_tier,
                    "lifecycle_state": lstate,
                    "archetype": arch,
                    "incident_count": inc_cnt,
                    "batch_eligible": bool(rec.batch_eligible) if rec else False,
                })

        top_rules.sort(key=lambda x: x["incident_count"], reverse=True)
        cum_pct = 0.0
        cumulative_by_priority: Dict[str, Any] = {}
        for p in ("P0", "P1", "P2", "P3"):
            p_inc = by_priority[p]["incidents"]
            share = round((p_inc / total_incidents) * 100.0, 2) if total_incidents > 0 else 0.0
            cum_pct = round(min(100.0, cum_pct + share), 2)
            cumulative_by_priority[p] = {
                **by_priority[p],
                "incident_share_pct": share,
                "cumulative_incident_coverage_pct": cum_pct,
            }

        return {
            "total_rule_count": total_rules,
            "active_rule_count": active_rules,
            "rules_associated_with_incidents": rules_with_incidents,
            "total_observed_incidents": total_incidents,
            "deterministically_verified_incident_coverage_pct": round((verified_inc_vol / total_incidents) * 100.0, 2) if total_incidents > 0 else 0.0,
            "certified_incident_coverage_pct": round((certified_inc_vol / total_incidents) * 100.0, 2) if total_incidents > 0 else 0.0,
            "blocked_incident_coverage_pct": round((blocked_inc_vol / total_incidents) * 100.0, 2) if total_incidents > 0 else 0.0,
            "rules_requiring_human_judgment": human_review_rules,
            "priority_breakdown": cumulative_by_priority,
            "archetype_breakdown": sorted(by_archetype.values(), key=lambda x: (-x["incidents"], -x["rules"])),
            "top_incident_rules": top_rules[:40],
        }

    @classmethod
    async def get_batch_certification_groups(
        cls,
        db: AsyncSession,
        *,
        current_user: Any,
        only_eligible: bool = False,
        priority_tier: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Groups contracts by verified semantic equivalence (`equivalence_group_key`) or blocked reason
        for Risk-Based Batch Human Certification.
        """
        rows = (
            await db.execute(
                apply_rule_org_filter(
                    select(Rule, RuleContractRecord).join(
                        RuleContractRecord,
                        (RuleContractRecord.rule_db_id == Rule.id) & (RuleContractRecord.is_active.is_(True)),
                    ),
                    Rule.organization_scope,
                    current_user,
                )
            )
        ).all()

        groups: Dict[str, Dict[str, Any]] = {}
        for rule, rec in rows:
            lstate = str(rec.lifecycle_state or rec.approval_state or "PROVISIONAL").upper()
            if str(rec.approval_state).upper() in ("APPROVED", "CERTIFIED"):
                lstate = "CERTIFIED"
            if lstate == "CERTIFIED":
                continue
            if only_eligible and not rec.batch_eligible:
                continue
            if priority_tier and priority_tier.upper() != "ALL" and str(rec.priority_tier or "P3").upper() != priority_tier.upper().strip():
                continue

            vsum = rec.verification_summary_json or {}
            sem_arch = vsum.get("semantic_archetype") or rec.primary_archetype
            group_key = rec.equivalence_group_key or f"INELIGIBLE-{sem_arch}-{rec.lifecycle_state}"

            grp = groups.get(group_key)
            if grp is None:
                c_json = rec.contract_json or {}
                grp = {
                    "group_key": group_key,
                    "archetype": rec.primary_archetype,
                    "semantic_archetype": sem_arch,
                    "common_detection_semantics": NORMALIZED_ARCHETYPE_CATALOG.get(sem_arch, {}).get("verdict_semantics", ""),
                    "mandatory_evidence_fields": list(c_json.get("mandatory_evidence_fields") or []),
                    "org_context_types": list(c_json.get("approved_organizational_context_types") or []),
                    "contract_count": 0,
                    "eligible_count": 0,
                    "total_incident_coverage": 0,
                    "risk_tiers": set(),
                    "dependency_statuses": set(),
                    "lifecycle_states": set(),
                    "batch_eligible": True,
                    "blocking_reasons": set(),
                    "rules": [],
                }
                groups[group_key] = grp

            grp["contract_count"] += 1
            if rec.batch_eligible:
                grp["eligible_count"] += 1
            else:
                grp["batch_eligible"] = False
            grp["total_incident_coverage"] += int(rec.incident_count or 0)
            grp["risk_tiers"].add(rec.risk_tier or "MEDIUM")
            grp["dependency_statuses"].add(rec.dependency_status or "UNKNOWN")
            grp["lifecycle_states"].add(lstate)
            for b in (vsum.get("blockers") or []):
                grp["blocking_reasons"].add(str(b))
            if rec.stale_reason:
                grp["blocking_reasons"].add(str(rec.stale_reason))

            c_json = rec.contract_json or {}
            grp["rules"].append({
                "rule_db_id": rule.id,
                "fortisiem_rule_id": rule.rule_id,
                "rule_name": rule.name,
                "contract_id": rec.contract_id,
                "contract_version": rec.contract_version,
                "contract_hash": rec.contract_hash,
                "lifecycle_state": lstate,
                "risk_tier": rec.risk_tier,
                "priority_tier": rec.priority_tier,
                "incident_count": int(rec.incident_count or 0),
                "dependency_status": rec.dependency_status,
                "batch_eligible": bool(rec.batch_eligible),
                "rule_specific_exceptions": list(c_json.get("known_legitimate_exceptions") or []),
                "thresholds": c_json.get("thresholds") or {},
                "time_window": c_json.get("time_window"),
                "verification_checks": vsum.get("checks") or {},
                "blockers": list(vsum.get("blockers") or []),
            })

        out_groups: List[Dict[str, Any]] = []
        for g in groups.values():
            out_groups.append({
                "group_key": g["group_key"],
                "archetype": g["archetype"],
                "semantic_archetype": g["semantic_archetype"],
                "common_detection_semantics": g["common_detection_semantics"],
                "mandatory_evidence_fields": g["mandatory_evidence_fields"],
                "org_context_types": g["org_context_types"],
                "contract_count": g["contract_count"],
                "eligible_count": g["eligible_count"],
                "total_incident_coverage": g["total_incident_coverage"],
                "risk_classification": sorted(g["risk_tiers"]),
                "dependency_status": sorted(g["dependency_statuses"]),
                "lifecycle_states": sorted(g["lifecycle_states"]),
                "batch_eligible": bool(g["batch_eligible"] and g["eligible_count"] > 0),
                "blocking_reasons": sorted(g["blocking_reasons"]),
                "rules": sorted(g["rules"], key=lambda r: (-r["incident_count"], r["rule_name"])),
            })

        out_groups.sort(key=lambda x: (not x["batch_eligible"], -x["total_incident_coverage"], -x["contract_count"]))
        return {
            "total_groups": len(out_groups),
            "eligible_groups": sum(1 for x in out_groups if x["batch_eligible"]),
            "eligible_contracts_total": sum(x["eligible_count"] for x in out_groups if x["batch_eligible"]),
            "groups": out_groups,
        }

    @classmethod
    async def execute_batch_certification(
        cls,
        db: AsyncSession,
        *,
        rule_ids: List[str],
        excluded_rule_ids: Optional[List[str]] = None,
        expected_contract_hashes: Optional[Dict[str, str]] = None,
        action: str = "CERTIFY",
        review_notes: str = "",
        actor_username: str,
        actor_user_id: Optional[str] = None,
        equivalence_group_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Executes Risk-Based Batch Human Certification or Rejection with strict fail-closed guards:
        - Never auto-certifies unverified, dependency-blocked, unsupported, or stale contracts.
        - Revalidates rule_definition_hash, contract_hash, and deterministic eligibility at certification time.
        - Records individual RuleContractRecord versions and AuditLog entries per contract + batch record.
        """
        act_u = str(action or "CERTIFY").upper().strip()
        if act_u not in ("CERTIFY", "REJECT"):
            raise ValueError("Batch action must be 'CERTIFY' or 'REJECT'.")
        if act_u == "REJECT" and not str(review_notes or "").strip():
            raise ValueError("review_notes is required when rejecting contracts.")

        excluded_set = {str(x).strip() for x in (excluded_rule_ids or []) if str(x).strip()}
        target_ids = [str(x).strip() for x in rule_ids if str(x).strip() and str(x).strip() not in excluded_set]
        if not target_ids:
            raise ValueError("No rule contracts selected after exclusions.")

        rules = (
            await db.execute(
                select(Rule).where(or_(Rule.id.in_(target_ids), Rule.rule_id.in_(target_ids)))
            )
        ).scalars().all()
        if not rules:
            raise ValueError("No matching rules found for batch action.")

        rule_db_ids = [r.id for r in rules]
        recs = (
            await db.execute(
                select(RuleContractRecord)
                .where(RuleContractRecord.rule_db_id.in_(rule_db_ids), RuleContractRecord.is_active.is_(True))
                .order_by(desc(RuleContractRecord.contract_version))
            )
        ).scalars().all()
        rec_by_rule: Dict[str, RuleContractRecord] = {}
        for rec in recs:
            if rec.rule_db_id not in rec_by_rule:
                rec_by_rule[rec.rule_db_id] = rec

        dep_rows = (
            await db.execute(select(RuleDependency).where(RuleDependency.membership_available == True))
        ).scalars().all()
        deps_cache: Dict[Tuple[str, str], Dict[str, List[str]]] = {}

        certified_ids: List[str] = []
        rejected_details: List[Dict[str, str]] = []
        hashes_recorded: Dict[str, str] = {}
        archetypes_seen: Set[str] = set()

        for rule in rules:
            rec = rec_by_rule.get(rule.id)
            if rec is None:
                rejected_details.append({"rule_id": rule.rule_id, "reason": "NO_CONTRACT_RECORD_INVENTORIED"})
                continue

            # Stale hash check against UI snapshot
            if expected_contract_hashes:
                exp_h = expected_contract_hashes.get(rule.rule_id) or expected_contract_hashes.get(rule.id)
                if exp_h and exp_h != rec.contract_hash:
                    rejected_details.append({"rule_id": rule.rule_id, "reason": "STALE_CONTRACT_HASH_MISMATCH"})
                    continue

            dk = (getattr(rule, "siem_instance_id", None) or "default", getattr(rule, "organization_scope", None) or "GLOBAL")
            if dk not in deps_cache:
                deps_cache[dk] = resolve_tenant_dependencies_from_rows(
                    dep_rows, siem_instance_id=dk[0], tenant_scope=dk[1]
                ).resolved_map

            # Revalidate deterministic eligibility fresh at certification time
            semantics = RuleIntelligenceAnalyzer.analyze_rule(rule)
            fresh_eval = cls._evaluate_rule_contract_deterministic(
                rule=rule,
                semantics=semantics,
                existing_rec=rec,
                resolved_deps_map=deps_cache[dk],
                incident_count=int(rec.incident_count or 0),
                is_p0=(rec.priority_tier == "P0"),
                p1_threshold=1,
            )

            if act_u == "CERTIFY":
                if fresh_eval["stale_reason"]:
                    rejected_details.append({"rule_id": rule.rule_id, "reason": f"STALE:{fresh_eval['stale_reason']}"})
                    continue
                if not fresh_eval["batch_eligible"]:
                    rejected_details.append({
                        "rule_id": rule.rule_id,
                        "reason": f"NOT_BATCH_ELIGIBLE:{','.join(fresh_eval['blockers']) or 'REQUIRES_INDIVIDUAL_REVIEW'}",
                    })
                    continue

            # Persist new versioned RuleContractRecord + deactivate prior active versions
            all_prev = (
                await db.execute(
                    select(RuleContractRecord).where(RuleContractRecord.rule_db_id == rule.id)
                )
            ).scalars().all()
            next_ver = (max(p.contract_version for p in all_prev) + 1) if all_prev else 1
            for p in all_prev:
                p.is_active = False
                db.add(p)

            target_approval = "CERTIFIED" if act_u == "CERTIFY" else "REJECTED"
            target_lifecycle = "CERTIFIED" if act_u == "CERTIFY" else "REJECTED"
            merged_ovr = dict(rec.overrides_json or {})
            merged_ovr["technical_verification"] = fresh_eval["verification_summary"]
            if review_notes.strip():
                merged_ovr["review_notes"] = review_notes.strip()

            temp_rec = RuleContractRecord(
                id=str(uuid.uuid4()),
                contract_id=f"DRC-{rule.rule_id}-V{next_ver}",
                contract_version=next_ver,
                rule_db_id=rule.id,
                fortisiem_rule_id=rule.rule_id,
                rule_name=rule.name,
                primary_archetype=rec.primary_archetype,
                approval_state=target_approval,
                lifecycle_state=target_lifecycle,
                risk_tier=fresh_eval["risk_tier"],
                priority_tier=rec.priority_tier or fresh_eval["priority_tier"],
                incident_count=int(rec.incident_count or 0),
                dependency_status=fresh_eval["dependency_status"],
                batch_eligible=False if act_u == "CERTIFY" else fresh_eval["batch_eligible"],
                equivalence_group_key=fresh_eval["equivalence_group_key"],
                verification_summary_json=fresh_eval["verification_summary"],
                stale_reason=None,
                is_active=True,
                overrides_json=merged_ovr,
                reviewer=actor_username,
                approved_at=utc_now() if act_u == "CERTIFY" else None,
                created_by=actor_username,
            )
            built_contract = RuleIntelligenceEngine.build_dynamic_contract(rule=rule, semantics=semantics, persisted_record=temp_rec)
            temp_rec.rule_definition_hash = built_contract.rule_definition_hash
            temp_rec.primary_archetype = built_contract.rule_archetype
            temp_rec.secondary_archetype = built_contract.secondary_archetype
            temp_rec.mapping_rationale = built_contract.mapping_rationale
            temp_rec.contract_hash = built_contract.contract_hash
            temp_rec.contract_json = built_contract.model_dump(mode="json")
            db.add(temp_rec)

            db.add(
                AuditLog(
                    user_id=actor_user_id,
                    username=actor_username,
                    action=f"RULE_CONTRACT_BATCH_{act_u}",
                    resource_type="RULE_CONTRACT",
                    resource_id=temp_rec.id,
                    details={
                        "rule_id": rule.rule_id,
                        "version": next_ver,
                        "approval_state": target_approval,
                        "contract_hash": temp_rec.contract_hash,
                        "equivalence_group_key": equivalence_group_key or temp_rec.equivalence_group_key,
                        "review_notes": review_notes.strip(),
                    },
                )
            )
            certified_ids.append(rule.rule_id)
            hashes_recorded[rule.rule_id] = temp_rec.contract_hash
            archetypes_seen.add(temp_rec.primary_archetype)

        if not certified_ids:
            await db.rollback()
            raise ValueError(
                f"Zero contracts eligible for batch {act_u}. Rejections: "
                + "; ".join(f"{r['rule_id']}={r['reason']}" for r in rejected_details[:5])
            )

        batch_id = f"BATCH-{act_u[:4]}-{utc_now().strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
        batch_rec = ContractBatchCertification(
            id=str(uuid.uuid4()),
            batch_id=batch_id,
            archetype=",".join(sorted(archetypes_seen))[:64] or "MIXED",
            equivalence_group_key=equivalence_group_key,
            actor_username=actor_username,
            action=act_u,
            selected_count=len(target_ids),
            certified_count=len(certified_ids),
            excluded_count=len(excluded_set),
            rule_ids_json=certified_ids,
            excluded_rule_ids_json=sorted(excluded_set),
            contract_hashes_json=hashes_recorded,
            review_notes=review_notes.strip(),
        )
        db.add(batch_rec)
        await db.commit()
        CacheService.invalidate_rule_intelligence_caches()
        try:
            from app.services.manual_action_center_service import ManualActionCenterService
            await ManualActionCenterService.reconcile_actions(
                db, actor_username=actor_username, persist=True
            )
        except Exception:
            pass

        return {
            "batch_id": batch_id,
            "action": act_u,
            "selected_count": len(target_ids),
            "processed_count": len(certified_ids),
            "excluded_count": len(excluded_set),
            "skipped_ineligible_count": len(rejected_details),
            "processed_rule_ids": certified_ids,
            "skipped_ineligible": rejected_details,
            "contract_hashes": hashes_recorded,
        }

    @classmethod
    async def export_inventory(
        cls,
        db: AsyncSession,
        *,
        current_user: Any,
        fmt: str = "json",
    ) -> Tuple[str, str]:
        data = await cls.list_contracts_paginated(
            db,
            current_user=current_user,
            page=1,
            page_size=200,
            status_filter="ALL",
            pending_only=False,
        )
        # Fetch full list without 200-cap for export
        rows = (
            await db.execute(
                apply_rule_org_filter(
                    select(Rule, RuleContractRecord).outerjoin(
                        RuleContractRecord,
                        (RuleContractRecord.rule_db_id == Rule.id) & (RuleContractRecord.is_active.is_(True)),
                    ).order_by(Rule.name.asc()),
                    Rule.organization_scope,
                    current_user,
                )
            )
        ).all()
        export_items = []
        for rule, rec in rows:
            export_items.append({
                "fortisiem_rule_id": rule.rule_id,
                "rule_name": rule.name,
                "status": rule.status,
                "source_type": rule.source_type,
                "lifecycle_state": (rec.lifecycle_state if rec else "PROVISIONAL"),
                "approval_state": (rec.approval_state if rec else "PROVISIONAL"),
                "primary_archetype": (rec.primary_archetype if rec else "GENERIC_UNKNOWN"),
                "semantic_archetype": ((rec.verification_summary_json or {}).get("semantic_archetype") if rec else "UNKNOWN_OR_UNSUPPORTED"),
                "priority_tier": (rec.priority_tier if rec else "P3"),
                "risk_tier": (rec.risk_tier if rec else "MEDIUM"),
                "incident_count": (int(rec.incident_count or 0) if rec else 0),
                "dependency_status": (rec.dependency_status if rec else "UNKNOWN"),
                "batch_eligible": (bool(rec.batch_eligible) if rec else False),
                "contract_version": (rec.contract_version if rec else 1),
                "contract_hash": (rec.contract_hash if rec else ""),
            })
        if fmt.lower() == "csv":
            buf = io.StringIO()
            fieldnames = list(export_items[0].keys()) if export_items else ["fortisiem_rule_id", "rule_name", "lifecycle_state"]
            writer = csv.DictWriter(buf, fieldnames=fieldnames)
            writer.writeheader()
            for row in export_items:
                writer.writerow(row)
            return buf.getvalue(), "text/csv"
        return json.dumps({"summary_counts": data["summary_counts"], "total": len(export_items), "items": export_items}, indent=2), "application/json"
