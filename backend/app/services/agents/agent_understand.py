"""
AIS 4.2c Phase C — Agent 1: UNDERSTAND (Deterministic).

Determines what the incident represents and what must be investigated by reusing:
  - RuleIntelligenceEngine & DynamicRuleContract
  - RuleExpressionParser (AST, WHERE conditions, subpatterns, joins, aggregations, thresholds, windows)
  - DetectionArchetypeRegistry & VerdictSemanticsEngine
  - RuleMappingService & RuleVersion historical applicability
  - DependencyResolutionService tenant validation

Strictly prohibits generating any preliminary verdict that could bias subsequent investigation.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.incident import Incident
from app.models.rule import Rule
from app.models.rule_versioning import IncidentRuleMapping, RuleVersion
from app.schemas.four_agent import (
    IncidentCategory,
    InvestigationRequirementsContract,
    RuleConditionSpec,
)
from app.schemas.intelligence_package import canonical_sha256
from app.services.dependency_resolution_service import (
    is_valid_tenant_scope,
    normalize_tenant_scope,
)
from app.services.deterministic_rule_engine import (
    BoolNode,
    RuleExpressionParser,
    extract_rule_dependencies,
)
from app.services.rule_intelligence_engine import (
    ARCHETYPE_ORG_CONTEXT_MAP,
    RuleIntelligenceEngine,
)
from app.services.rule_mapping_service import _incident_timestamp_utc
from app.services.verdict_semantics_engine import VerdictSemanticsEngine


_OPERATIONAL_ARCHETYPES = frozenset({"OPERATIONAL_MONITORING"})
_POLICY_ARCHETYPES = frozenset({"WEB_FILTER_POLICY", "CONFIGURATION_MONITORING"})

_AST_ATTR_TO_CANONICAL: Dict[str, str] = {
    "eventtype": "security.event_type",
    "event_type": "security.event_type",
    "normalized_event_type": "security.event_type",
    "event type": "security.event_type",
    "srcipaddr": "network.source_ip",
    "source_ip": "network.source_ip",
    "source ip": "network.source_ip",
    "destipaddr": "network.destination_ip",
    "destination_ip": "network.destination_ip",
    "destination ip": "network.destination_ip",
    "destipport": "network.destination_port",
    "destination_port": "network.destination_port",
    "destination tcp/udp port": "network.destination_port",
    "srcipport": "network.source_port",
    "source_port": "network.source_port",
    "source tcp/udp port": "network.source_port",
    "sentbytes64": "network.bytes_out",
    "sent_bytes": "network.bytes_out",
    "bytes_sent": "network.bytes_out",
    "sent bytes": "network.bytes_out",
    "sentbytes": "network.bytes_out",
    "recvbytes64": "network.bytes_in",
    "received_bytes": "network.bytes_in",
    "bytes_received": "network.bytes_in",
    "received bytes": "network.bytes_in",
    "recvbytes": "network.bytes_in",
    "action": "security.action",
    "fw_action": "security.action",
    "firewall_action": "security.action",
    "firewall action": "security.action",
    "webcategory": "webCategory",
    "web_category": "webCategory",
    "web category": "webCategory",
    "user": "user.name",
    "user_name": "user.name",
    "username": "user.name",
    "hostname": "endpoint.hostname",
    "host_name": "endpoint.hostname",
    "host name": "endpoint.hostname",
    "reptdevname": "endpoint.hostname",
    "reporting_device": "endpoint.hostname",
    "reptdevipaddr": "endpoint.ip",
    "reporting_ip": "endpoint.ip",
    "eventspersec": "telemetry.events_per_sec",
    "events_per_sec": "telemetry.events_per_sec",
    "events per sec": "telemetry.events_per_sec",
    "eventseveritycat": "telemetry.event_severity_category",
    "event_severity_category": "telemetry.event_severity_category",
    "event_severity": "telemetry.event_severity",
    "event severity": "telemetry.event_severity",
    "destname": "network.destination_domain",
    "destination_domain": "network.destination_domain",
    "domain": "network.destination_domain",
    "appname": "network.service",
    "service": "network.service",
    "srccountry": "network.source_country",
    "source_country": "network.source_country",
    "destcountry": "network.destination_country",
    "destination_country": "network.destination_country",
    "cfgobj": "config.object_name",
    "object_name": "config.object_name",
    "objectpath": "config.object_path",
    "object_path": "config.object_path",
    "cfgattr": "config.change_attribute",
    "change_attribute": "config.change_attribute",
}


def _classify_dependency_type(identifier: str) -> str:
    ident_u = str(identifier or "").upper()
    if ident_u.startswith("DEVICETOCMDBATTR:"):
        return "CMDB_THRESHOLD_ATTR"
    if "EVENT" in ident_u:
        return "EVENT_GROUP"
    if "DEVICE" in ident_u:
        return "DEVICE_GROUP"
    if "COUNTRY" in ident_u:
        return "COUNTRY_GROUP"
    if "NETWORK" in ident_u or "NET_" in ident_u or "BOGON" in ident_u:
        return "NETWORK_GROUP"
    return "REFERENCE_LIST"


def _derive_rule_specific_org_requirements(
    *,
    rule_id: str,
    archetype: str,
    requires_auth_for_fp: bool,
    raw_rule_text: str,
) -> List[str]:
    rid_l = str(rule_id or "").lower()
    if archetype == "WEB_FILTER_POLICY" and not requires_auth_for_fp:
        return ["SECURITY_POLICY", "CUSTOMER_EXCEPTION"]
    if archetype == "OPERATIONAL_MONITORING":
        if "decreasing_eps" in rid_l:
            return ["MAINTENANCE_WINDOW", "ASSET_INVENTORY"]
        return ["MAINTENANCE_WINDOW", "ASSET_INVENTORY", "SERVER_CLASSIFICATION"]
    if archetype == "NETWORK_RECONNAISSANCE":
        return ["AUTHORIZED_SCANNER", "SECURITY_ASSESSMENT_SYSTEM", "MAINTENANCE_WINDOW", "CUSTOMER_EXCEPTION"]
    if archetype == "DNS_SECURITY":
        return ["AUTHORIZED_DNS_SERVER", "APPROVED_EXTERNAL_DESTINATION", "SECURITY_POLICY", "CUSTOMER_EXCEPTION"]
    if archetype == "DATA_TRANSFER":
        return ["AUTHORIZED_DATA_TRANSFER", "APPROVED_EXTERNAL_DESTINATION", "TRUSTED_INTEGRATION", "CUSTOMER_EXCEPTION"]
    if archetype == "CONFIGURATION_MONITORING":
        return ["APPROVED_CONFIG_CHANGE", "MAINTENANCE_WINDOW", "SERVICE_ACCOUNT", "CUSTOMER_EXCEPTION"]
    if archetype == "AUTHENTICATION_SECURITY":
        if "vpn" in rid_l or "outside_country" in rid_l:
            return ["IDENTITY_INFO", "APPROVED_EXTERNAL_DESTINATION", "CUSTOMER_EXCEPTION", "MAINTENANCE_WINDOW"]
        if "cleartext" in rid_l:
            return ["SECURITY_POLICY", "SERVICE_ACCOUNT", "CUSTOMER_EXCEPTION", "MAINTENANCE_WINDOW"]
        return ["IDENTITY_INFO", "SERVICE_ACCOUNT", "MAINTENANCE_WINDOW", "CUSTOMER_EXCEPTION"]
    if archetype == "FIREWALL_SECURITY":
        if "bogon" in rid_l:
            return ["NETWORK_ZONE", "CUSTOMER_EXCEPTION"]
        return ["SECURITY_POLICY", "INTERNAL_IP_RANGE", "APPROVED_EXTERNAL_DESTINATION", "CUSTOMER_EXCEPTION", "MAINTENANCE_WINDOW"]
    if archetype == "IPS_IDS":
        return ["AUTHORIZED_SCANNER", "SECURITY_ASSESSMENT_SYSTEM", "MAINTENANCE_WINDOW", "CUSTOMER_EXCEPTION"]
    if archetype == "THREAT_INTELLIGENCE":
        return ["THREAT_CONTEXT", "CUSTOMER_EXCEPTION"]
    return list(ARCHETYPE_ORG_CONTEXT_MAP.get(archetype, ["ASSET_INVENTORY", "MAINTENANCE_WINDOW", "CUSTOMER_EXCEPTION"]))


def _classify_incident_category(archetype: str, rule_id: str, rule_text: str) -> IncidentCategory:
    arch_u = str(archetype or "").upper().strip()
    rid_l = str(rule_id or "").lower()
    txt_l = str(rule_text or "").lower()
    if arch_u in _OPERATIONAL_ARCHETYPES or any(
        tok in rid_l for tok in ("no_logs", "collector_delay", "decreasing_eps", "cpu_", "mem_", "disk_")
    ):
        if "no_logs" in rid_l or "down" in txt_l or "outage" in txt_l:
            return IncidentCategory.AVAILABILITY
        return IncidentCategory.OPERATIONAL
    if arch_u in _POLICY_ARCHETYPES or "web_pol_violation" in rid_l or "config_change" in rid_l:
        return IncidentCategory.POLICY
    return IncidentCategory.SECURITY


def _collect_clauses_from_ast(
    node: Optional[BoolNode],
    *,
    subpattern_name: Optional[str] = None,
    mandatory: bool = True,
    out: Optional[List[RuleConditionSpec]] = None,
) -> List[RuleConditionSpec]:
    items = out if out is not None else []
    if node is None:
        return items
    op_u = str(getattr(node, "op", "") or "").upper()
    if op_u in ("AND", "OR"):
        child_mandatory = mandatory and (op_u == "AND")
        for child in getattr(node, "children", []) or []:
            _collect_clauses_from_ast(
                child,
                subpattern_name=subpattern_name,
                mandatory=child_mandatory,
                out=items,
            )
        return items
    if op_u == "NOT":
        for child in getattr(node, "children", []) or []:
            _collect_clauses_from_ast(
                child,
                subpattern_name=subpattern_name,
                mandatory=mandatory,
                out=items,
            )
        return items
    pred = getattr(node, "predicate", None) or (
        node if (op_u == "PREDICATE" or getattr(node, "attribute", None)) else None
    )
    if pred is not None:
        idx = len(items) + 1
        items.append(
            RuleConditionSpec(
                clause_id=f"COND-{idx}",
                attribute=str(getattr(pred, "attribute", "") or ""),
                operator=str(getattr(pred, "operator", "") or ""),
                expected_values=[str(v) for v in (getattr(pred, "values", None) or [])[:12]],
                mandatory=mandatory,
                subpattern_name=subpattern_name,
                dependency_ref=getattr(pred, "dependency_ref", None),
            )
        )
    return items


class AgentUnderstand:
    """Deterministic Agent 1: builds InvestigationRequirementsContract from incident & rule metadata."""

    @classmethod
    async def run(
        cls,
        db: AsyncSession,
        *,
        incident: Incident,
        rule: Optional[Rule] = None,
        candidate_profile: Optional[str] = None,
    ) -> InvestigationRequirementsContract:
        raw_customer = getattr(incident, "customer", None)
        norm_tenant, tenant_ok = is_valid_tenant_scope(raw_customer)
        if not tenant_ok:
            norm_tenant = normalize_tenant_scope(raw_customer)

        inc_ts = _incident_timestamp_utc(incident)
        inc_ts_iso = inc_ts.isoformat() if inc_ts else None

        # Resolve rule if not passed explicitly
        if rule is None and getattr(incident, "rule_id", None):
            rule = (await db.execute(select(Rule).where(Rule.id == incident.rule_id))).scalar_one_or_none()
        if rule is None and getattr(incident, "event_type", None):
            rule = (
                await db.execute(select(Rule).where(Rule.event_type == incident.event_type).limit(1))
            ).scalar_one_or_none()

        # Resolve historical version & mapping status
        hist_ver_status = "HISTORICAL_RULE_VERSION_UNVERIFIED"
        rule_ver_num: Optional[int] = getattr(rule, "current_version_number", None) if rule else None
        rule_def_sha = ""
        inc_db_id = getattr(incident, "id", None)
        if inc_db_id:
            inc_map = (
                await db.execute(
                    select(IncidentRuleMapping).where(IncidentRuleMapping.incident_db_id == inc_db_id)
                )
            ).scalar_one_or_none()
            if inc_map is not None:
                hist_ver_status = inc_map.historical_version_status or hist_ver_status
                if inc_map.resolved_rule_version_number is not None:
                    rule_ver_num = inc_map.resolved_rule_version_number
                if inc_map.resolved_rule_version_id:
                    rv = (
                        await db.execute(select(RuleVersion).where(RuleVersion.id == inc_map.resolved_rule_version_id))
                    ).scalar_one_or_none()
                    if rv is not None:
                        rule_def_sha = rv.canonical_definition_sha256 or rv.raw_artifact_sha256 or ""

        if rule is not None and not rule_def_sha:
            rv_id = getattr(rule, "current_version_id", None)
            if rv_id:
                rv = (await db.execute(select(RuleVersion).where(RuleVersion.id == rv_id))).scalar_one_or_none()
                if rv is not None:
                    rule_def_sha = rv.canonical_definition_sha256 or rv.raw_artifact_sha256 or ""
                    if rv.verified_effective_timestamp and inc_ts and inc_ts >= rv.verified_effective_timestamp:
                        hist_ver_status = "VERIFIED_EFFECTIVE"
                    elif inc_ts and rv.import_timestamp and inc_ts >= rv.import_timestamp:
                        hist_ver_status = "VERIFIED_EFFECTIVE"

        dyn_contract = None
        cert_status = "PROVISIONAL"
        if rule is not None:
            dyn_contract, contract_rec = await RuleIntelligenceEngine.get_or_build_contract_for_rule(db, rule)
            cert_status = (
                str(contract_rec.approval_state)
                if contract_rec is not None and getattr(contract_rec, "approval_state", None)
                else str(dyn_contract.approval_state.value if hasattr(dyn_contract.approval_state, "value") else dyn_contract.approval_state)
            )
            if not rule_def_sha:
                rule_def_sha = dyn_contract.rule_definition_hash

        rule_id_str = (
            dyn_contract.fortisiem_rule_id
            if dyn_contract is not None
            else str(getattr(rule, "rule_id", None) or getattr(rule, "event_type", None) or getattr(incident, "event_type", None) or "UNKNOWN_RULE")
        )
        rule_name_str = (
            dyn_contract.rule_name
            if dyn_contract is not None
            else str(getattr(rule, "name", None) or getattr(incident, "title", None) or rule_id_str)
        )

        raw_rule_text = ""
        if rule is not None:
            raw_rule_text = str(getattr(rule, "pattern_logic", "") or getattr(rule, "raw_rule_text", "") or "")
            full_raw = str(getattr(rule, "raw_rule_text", "") or "")
            if raw_rule_text and full_raw and "time window" not in raw_rule_text.lower():
                wm = re.search(
                    r"in\s+any\s+\d+\s*(?:s|sec|second|seconds|m|min|minute|minutes|h|hr|hour|hours)\s+time\s+window",
                    full_raw,
                    re.IGNORECASE,
                )
                if wm:
                    raw_rule_text = f"{raw_rule_text}\nTime window: {wm.group(0)}"
        if not rule_def_sha:
            rule_def_sha = canonical_sha256(raw_rule_text or rule_id_str)

        ast = RuleExpressionParser.parse(
            rule_id=rule_id_str,
            rule_text=raw_rule_text,
            allow_statistical_evaluation=True,
            allow_cross_subpattern=True,
        )

        # Extract conditions across root + subpatterns
        all_conds: List[RuleConditionSpec] = []
        _collect_clauses_from_ast(ast.if_root, subpattern_name=None, mandatory=True, out=all_conds)
        subpattern_names: List[str] = []
        for sp in ast.subpatterns or []:
            sp_name = str(getattr(sp, "name", "") or "")
            if sp_name:
                subpattern_names.append(sp_name)
            _collect_clauses_from_ast(
                getattr(sp, "if_root", None),
                subpattern_name=sp_name or None,
                mandatory=(str(ast.subpattern_operator or "AND").upper() == "AND"),
                out=all_conds,
            )

        mandatory_conds = [c for c in all_conds if c.mandatory]
        optional_conds = [c for c in all_conds if not c.mandatory]

        # Threshold & aggregation summary
        aggs = list(ast.where_aggs or [])
        for sp in ast.subpatterns or []:
            aggs.extend(getattr(sp, "where_aggs", []) or [])
        stats_list = list(ast.where_stats or [])
        for sp in ast.subpatterns or []:
            stats_list.extend(getattr(sp, "where_stats", []) or [])

        threshold_reqs: Dict[str, Any] = {
            "aggregations": [
                {
                    "func": getattr(a, "func", ""),
                    "attr": getattr(a, "attribute", ""),
                    "operator": getattr(a, "operator", ""),
                    "threshold": getattr(a, "threshold", None),
                    "distinct": getattr(a, "distinct", False),
                }
                for a in aggs
            ],
            "statistical_baselines": [
                {
                    "kind": getattr(s, "kind", ""),
                    "stat_func": getattr(s, "stat_func", ""),
                    "stat_metric": getattr(s, "stat_metric", ""),
                    "operator": getattr(s, "operator", ""),
                    "threshold": getattr(s, "threshold", None),
                }
                for s in stats_list
            ],
            "global_joins": [
                getattr(j, "raw_text", str(j)) for j in (ast.global_joins or [])
            ],
        }

        archetype = dyn_contract.rule_archetype if dyn_contract is not None else "GENERIC_UNKNOWN"
        sem_rule = VerdictSemanticsEngine.get_mapping_rule(
            archetype,
            rule_id=rule_id_str,
            candidate_profile=candidate_profile,
        )
        eff_archetype = sem_rule.archetype or archetype

        incident_category = _classify_incident_category(eff_archetype, rule_id_str, raw_rule_text)

        dep_refs = extract_rule_dependencies(raw_rule_text)
        req_deps = sorted({d["identifier"] for d in dep_refs if d.get("identifier")})
        dep_types = {dep_id: _classify_dependency_type(dep_id) for dep_id in req_deps}

        # Derive rule-specific required evidence fields from parsed AST & contract (avoid generic fallback when AST/contract exists)
        ast_fields: List[str] = []
        for cond in mandatory_conds:
            attr_norm = str(cond.attribute or "").strip().lower()
            mapped_f = _AST_ATTR_TO_CANONICAL.get(attr_norm)
            if mapped_f and mapped_f not in ast_fields:
                ast_fields.append(mapped_f)
        for grp in (ast.group_by or []):
            mapped_g = _AST_ATTR_TO_CANONICAL.get(str(grp or "").strip().lower())
            if mapped_g and mapped_g not in ast_fields:
                ast_fields.append(mapped_g)
        for agg in aggs:
            mapped_a = _AST_ATTR_TO_CANONICAL.get(str(getattr(agg, "attribute", "") or "").strip().lower())
            if mapped_a and mapped_a not in ast_fields:
                ast_fields.append(mapped_a)

        contract_mand = list(dyn_contract.mandatory_evidence_fields) if dyn_contract is not None else []
        extra_mand: List[str] = []
        if "cleartext" in str(rule_id_str or "").lower():
            extra_mand.extend(["security.action", "network.bytes_out"])
        mand_ev = list(dict.fromkeys(ast_fields + contract_mand + extra_mand)) or [
            "security.event_type", "network.source_ip", "endpoint.hostname"
        ]
        opt_ev = [f for f in (list(dyn_contract.optional_evidence_fields) if dyn_contract is not None else []) if f not in mand_ev]
        rule_specific_intel = bool(raw_rule_text.strip() and (all_conds or aggs or stats_list or ast.group_by or req_deps))
        org_reqs = _derive_rule_specific_org_requirements(
            rule_id=rule_id_str,
            archetype=eff_archetype,
            requires_auth_for_fp=bool(sem_rule.requires_authorization_for_fp),
            raw_rule_text=raw_rule_text,
        )

        # Build concise deterministic correlation summary
        corr_parts: List[str] = []
        if mandatory_conds:
            corr_parts.append(
                "IF " + " AND ".join(
                    f"{c.attribute} {c.operator} {','.join(c.expected_values[:3])}"
                    for c in mandatory_conds[:5]
                )
            )
        if aggs:
            corr_parts.append(
                "WHERE " + "; ".join(
                    f"{getattr(a, 'func', '')}({'DISTINCT ' if getattr(a, 'distinct', False) else ''}{getattr(a, 'attribute', '')}) {getattr(a, 'operator', '')} {getattr(a, 'threshold', '')}"
                    for a in aggs[:3]
                )
            )
        if stats_list:
            corr_parts.append(
                "BASELINE " + "; ".join(
                    f"{getattr(s, 'stat_func', '')}({getattr(s, 'stat_metric', '')}) {getattr(s, 'operator', '')} {getattr(s, 'threshold', '')}"
                    for s in stats_list[:2]
                )
            )
        if ast.group_by:
            corr_parts.append(f"GROUP BY {', '.join(ast.group_by[:4])}")
        if ast.time_window_seconds:
            corr_parts.append(f"WINDOW {ast.time_window_seconds}s")
        if ast.subpattern_operator and subpattern_names:
            corr_parts.append(f"SUBPATTERN_OP {ast.subpattern_operator} ({','.join(subpattern_names[:3])})")
        correlation_summary = " | ".join(corr_parts) if corr_parts else f"SIEM trigger rule {rule_id_str} ({eff_archetype})"

        # Determine applicable investigation tools deterministically (avoid async lazy-load)
        loaded_events = incident.__dict__.get("events")
        if loaded_events is None and getattr(incident, "id", None) is not None:
            try:
                from sqlalchemy import inspect as sa_inspect
                if "events" not in sa_inspect(incident).unloaded:
                    loaded_events = getattr(incident, "events", None)
            except Exception:
                loaded_events = []
        raw_p = getattr(incident, "raw_payload", None)
        reported_cnt = 0
        if isinstance(raw_p, dict):
            try:
                reported_cnt = int(raw_p.get("count") or raw_p.get("incidentCount") or 0)
            except (TypeError, ValueError):
                reported_cnt = 0
        tools: List[str] = [
            "incident_attribute_extractor",
            "local_event_store_reader",
            "evidence_preservation_store",
        ]
        if not loaded_events or (reported_cnt > len(loaded_events or []) and len(loaded_events or []) < 100):
            tools.append("fortisiem_paginated_event_connector")
        if req_deps:
            tools.append("fortisiem_dependency_resolver")
        if org_reqs:
            tools.append("organizational_context_registry")
        if incident_category in (IncidentCategory.SECURITY, IncidentCategory.POLICY):
            tools.extend(["cmdb_asset_ownership_lookup", "threat_intel_and_rag_retriever"])
        if threshold_reqs["statistical_baselines"]:
            tools.append("historical_baseline_lookup")
        tools.append("related_incident_correlator")

        verdict_criteria = {
            "true_positive_criteria": list(dyn_contract.tp_criteria) if dyn_contract else [],
            "false_positive_criteria": list(dyn_contract.fp_criteria) if dyn_contract else [],
            "inconclusive_criteria": list(dyn_contract.inconclusive_criteria) if dyn_contract else [],
            "detection_objective_type": sem_rule.detection_objective_type,
            "requires_authorization_for_fp": sem_rule.requires_authorization_for_fp,
            "blocked_traffic_can_still_be_tp": sem_rule.blocked_traffic_can_still_be_tp,
        }

        uncertainties: List[str] = []
        if not tenant_ok:
            uncertainties.append(f"TENANT_SCOPE_INVALID_OR_AMBIGUOUS:{raw_customer}")
        if not raw_rule_text.strip():
            uncertainties.append("RULE_DEFINITION_METADATA_ONLY_OR_EMPTY")
        if ast.parse_errors:
            uncertainties.extend(f"AST_PARSE_ERROR:{e}" for e in ast.parse_errors[:5])
        if ast.unsupported_operators:
            uncertainties.extend(f"UNSUPPORTED_OPERATOR:{u}" for u in ast.unsupported_operators[:5])
        if hist_ver_status != "VERIFIED_EFFECTIVE":
            uncertainties.append(f"HISTORICAL_RULE_VERSION_STATUS:{hist_ver_status}")
        if threshold_reqs["statistical_baselines"]:
            uncertainties.append("STATISTICAL_BASELINE_REQUIRES_HISTORICAL_WINDOW")

        rule_desc = str(getattr(rule, "description", "") or "").strip()
        base_det_obj = (
            dyn_contract.detection_objective
            if (dyn_contract is not None and getattr(dyn_contract, "detection_objective", ""))
            else ""
        )
        detection_obj = (
            f"{rule_desc} ({base_det_obj})"
            if (rule_desc and base_det_obj and rule_desc.lower() not in base_det_obj.lower())
            else (
                base_det_obj
                or rule_desc
                or f"Evaluate FortiSIEM rule {rule_id_str} ({eff_archetype}) under category {incident_category.value}."
            )
        )
        det_vs_auth_boundary = (
            f"Rule '{rule_id_str}' ({eff_archetype}, objective={sem_rule.detection_objective_type}) "
            f"triggers on pattern match ONLY; requires_authorization_for_fp={sem_rule.requires_authorization_for_fp}, "
            f"blocked_traffic_can_still_be_tp={sem_rule.blocked_traffic_can_still_be_tp}. "
            "Separate rule match from maliciousness, operational failure, and organizational authorization."
        )

        tenant_intel_req: Dict[str, Any] = {
            "tenant_scope": norm_tenant,
            "required_context_types": org_reqs,
            "profile_configured": False,
            "investigation_ready": bool(tenant_ok),
            "optional_fields_blocking": False,
            "candidate_profile": candidate_profile or "PHASE4-CANDIDATE",
            "rule_specific_intelligence_available": rule_specific_intel,
        }
        if tenant_ok and db is not None:
            try:
                from app.services.tenant_environment_profile_service import TenantEnvironmentProfileService
                compact_prof = await TenantEnvironmentProfileService.build_compact_incident_profile_context(
                    db, customer=norm_tenant
                )
                tenant_intel_req.update({
                    "profile_configured": bool(compact_prof.get("profile_configured")),
                    "fortisiem_org_name": compact_prof.get("fortisiem_org_name"),
                    "inventory_count": compact_prof.get("inventory_count", 0),
                    "policy_count": compact_prof.get("policy_count", 0),
                    "verified_auth_count": compact_prof.get("verified_auth_count", 0),
                    "cache_version": compact_prof.get("cache_version", 1),
                })
            except Exception:
                pass

        return InvestigationRequirementsContract(
            incident_id=str(getattr(incident, "incident_id", "") or ""),
            incident_db_id=inc_db_id,
            tenant_scope=norm_tenant,
            tenant_valid=tenant_ok,
            incident_timestamp_utc=inc_ts_iso,
            rule_id=rule_id_str,
            rule_name=rule_name_str,
            rule_version_number=rule_ver_num,
            rule_definition_sha256=rule_def_sha,
            historical_version_status=hist_ver_status,
            certification_status=cert_status,
            archetype=eff_archetype,
            incident_category=incident_category,
            detection_objective=detection_obj,
            mandatory_conditions=mandatory_conds,
            optional_conditions=optional_conds,
            subpatterns=subpattern_names,
            subpattern_operator=ast.subpattern_operator if subpattern_names else None,
            aggregation_grouping=list(ast.group_by or []),
            threshold_requirements=threshold_reqs,
            correlation_window_seconds=ast.time_window_seconds,
            mandatory_evidence_requirements=mand_ev,
            optional_evidence_requirements=opt_ev,
            required_dependencies=req_deps,
            organizational_context_requirements=org_reqs,
            relevant_investigation_tools=tools,
            applicable_verdict_criteria=verdict_criteria,
            known_uncertainties_and_limitations=uncertainties,
            tenant_intelligence_requirements=tenant_intel_req,
            contract_id=dyn_contract.contract_id if dyn_contract else None,
            contract_hash=dyn_contract.contract_hash if dyn_contract else None,
            rule_specific_intelligence_available=rule_specific_intel,
            correlation_summary=correlation_summary,
            dependency_types=dep_types,
            detection_vs_authorization_boundary=det_vs_auth_boundary,
        )
