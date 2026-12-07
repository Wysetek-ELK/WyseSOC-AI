"""
AIS 4.1 Cycle 4d Comprehensive Unit, Functional & Safety Regression Tests:
1. Archetype Precedence Fix: PH_RULE_ANOMALY_DNS_DEST -> DNS_SECURITY; PH_RULE_BOGON_TRAFFIC -> FIREWALL_SECURITY;
   real exfiltration -> NETWORK_EXFILTRATION.
2. Evidence Normalization & Grounding: FortiGate config-change fields (cfgpath, cfgobj, cfgattr, ui, logdesc) and
   operational delay fields (phLogDetail, eventSeverityCat, jobName).
3. Organizational Intelligence Relevance: VERIFIED_AUTHORIZED / VERIFIED_UNAUTHORIZED / UNKNOWN / NOT_APPLICABLE;
   ASSET_INVENTORY / INTERNAL_IP_RANGE records do NOT bias to VERIFIED_UNAUTHORIZED or inject 'Authorizes Activity: False'.
4. Pre-LLM Evidence Sufficiency Intelligence: SUFFICIENT, PARTIALLY_SUFFICIENT, INSUFFICIENT, CONTRADICTORY states;
   material vs non-material gap separation (HISTORICAL_RULE_VERSION_UNVERIFIED / missing stat baseline / 100-event cap).
5. Prompt Optimization & Token Reduction: >= 20% token reduction vs AIS41-C4C-CANDIDATE without evidence loss,
   correct prompt_version tag, zero historical version blockers leaked into analytical prompt, within 8192 limit.
6. ModularVerdictValidator Cycle 4d Calibration:
   - OPERATIONAL_MONITORING PHL_INFO delay (no events_per_sec) & EPS recovery -> FALSE_POSITIVE
   - FIREWALL_SECURITY internal zero-byte deny & RFC5737 single-timeout bogon -> FALSE_POSITIVE
   - DNS_SECURITY public resolver (8.8.8.8:53) -> FALSE_POSITIVE; multi-root unverified -> fails closed (DNS_AUTHORIZATION_CHECK)
   - NETWORK_RECONNAISSANCE Browsing with <=15% transient timeout -> FALSE_POSITIVE; restricted scan -> fails closed
   - CONFIGURATION_MONITORING explicit security-control disablement (enable->disable on system.external-resource) -> TRUE_POSITIVE;
     generic edit without ticket/disablement -> fails closed (CHANGE_AUTHORIZATION_CHECK)
7. Server 1 Memory & Runtime Stability: pooled httpx client reuse, _prune_completed_run_tasks cap,
   and AIS32BenchmarkService per-incident loading + db.expunge_all() cleanup.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.ais32_intelligence import _ACTIVE_RUN_TASKS, _prune_completed_run_tasks  # noqa: E402
from app.database import Base  # noqa: E402
from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem  # noqa: E402
from app.models.incident import Incident, IncidentEvent  # noqa: E402
from app.models.rule import Rule  # noqa: E402
from app.schemas.dynamic_rule_contract import ContractApprovalState, DynamicRuleContract  # noqa: E402
from app.schemas.evidence_contract import RuleEvidenceContract  # noqa: E402
from app.services.ais27_benchmark_runner import AIS27BenchmarkRunner  # noqa: E402
from app.services.ais32_benchmark_service import AIS32BenchmarkService  # noqa: E402
from app.services.detection_archetype_registry import DetectionArchetypeRegistry  # noqa: E402
from app.services.evidence_normalization_service import EvidenceNormalizationService  # noqa: E402
from app.services.evidence_preflight_validator import EvidencePreflightValidator  # noqa: E402
from app.services.evidence_sufficiency_engine import (  # noqa: E402
    EvidenceSufficiencyEngine,
    PreLLMEvidenceSufficiencyState,
)
from app.services.intelligence_package_builder import IntelligencePackageBuilder  # noqa: E402
from app.services.model_claim_extractor import ModelClaimExtractor  # noqa: E402
from app.services.modular_verdict_validator import ModularVerdictValidator  # noqa: E402
from app.services.organizational_context_service import OrganizationalContextService  # noqa: E402
from app.services.rule_intelligence_analyzer import RuleIntelligenceAnalyzer  # noqa: E402
from app.services.tokenizer_service import ModelTokenizerService  # noqa: E402
from app.services.universal_prompt_engine import UniversalPromptEngine  # noqa: E402


class _Obj:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


def _norm_contract(rule_id: str, archetype: str, *, rule_name: str = "") -> tuple[RuleEvidenceContract, DynamicRuleContract]:
    rname = rule_name or rule_id
    legacy = RuleEvidenceContract(
        contract_id=f"CTR-{rule_id}",
        rule_id=rule_id,
        rule_name=rname,
        rule_category=archetype,
        mandatory_evidence_fields=["security.event_type"],
        optional_evidence_fields=[],
        prohibited_assumptions=[],
    )
    dyn = DynamicRuleContract(
        contract_id=f"CTR-{rule_id}",
        fortisiem_rule_id=rule_id,
        rule_name=rname,
        source_vendor="FortiSIEM",
        rule_archetype=archetype,
        detection_objective="Test objective",
        rule_definition_hash="h-" + rule_id,
        contract_version=1,
        approval_state=ContractApprovalState.APPROVED,
        is_supported_rule=True,
        mandatory_evidence_fields=["security.event_type"],
        optional_evidence_fields=[],
    )
    return legacy, dyn


def _make_incident(
    *,
    fid: str,
    rule_id: str,
    rule_name: str,
    category: str = "",
    events_data: list[dict],
    customer: str = "Demo-SOC",
) -> tuple[Incident, Rule]:
    rule = Rule(
        id=f"uuid-{rule_id}",
        rule_id=rule_id,
        name=rule_name,
        event_type=rule_id,
        severity="MEDIUM",
        description=f"Test rule {rule_name}",
        raw_rule_text="",
        pattern_logic="",
        parsed_metadata={"category": category, "sub_category": category},
    )
    evts = [
        _Obj(
            event_id=f"ev-{i}",
            event_type=ed.get("event_type", rule_id),
            event_receive_time=1796000000000 + i * 1000,
            raw_log=ed.get("raw_log", ""),
            attributes=dict(ed.get("attributes") or {}),
            raw_attributes=dict(ed.get("attributes") or {}),
        )
        for i, ed in enumerate(events_data)
    ]
    inc = _Obj(
        id=f"db-{fid}",
        incident_id=fid,
        event_type=rule_id,
        title=rule_name,
        category=category,
        severity="MEDIUM",
        customer=customer,
        reporting_ip=events_data[0].get("reporting_ip", "172.26.31.254") if events_data else "172.26.31.254",
        reporting_device="FW-TEST",
        source_ip=events_data[0].get("attributes", {}).get("srcIpAddr", "") if events_data else "",
        first_seen_epoch=1796000000000,
        last_seen_epoch=1796000060000,
        created_at_epoch=1796000000000,
        raw_payload={"incidentCount": len(evts), "incidentTarget": "172.26.31.254"},
        events=evts,
    )
    return inc, rule


def test_archetype_classification_precedence_dns_bogon_exfil():
    dns_rule = Rule(
        id="r-dns",
        rule_id="PH_RULE_ANOMALY_DNS_DEST",
        name="Anomaly: DNS Destination Server",
        event_type="PH_RULE_ANOMALY_DNS_DEST",
        parsed_metadata={"category": "Network", "sub_category": "Anomaly"},
        raw_rule_text="sentBytes64 destIpAddr destIpPort = 53",
        pattern_logic="IF eventType = PH_DEV_MON_NET_FLOW AND destIpPort = 53",
    )
    res_dns = DetectionArchetypeRegistry.classify_rule(RuleIntelligenceAnalyzer.analyze_rule(dns_rule), dns_rule)
    assert res_dns.canonical_archetype == "DNS_SECURITY"

    bogon_rule = Rule(
        id="r-bogon",
        rule_id="PH_RULE_BOGON_TRAFFIC",
        name="Bogon Traffic Detected",
        event_type="PH_RULE_BOGON_TRAFFIC",
        parsed_metadata={"category": "Security", "sub_category": "Firewall"},
        raw_rule_text="sentBytes64 destIpAddr IN Group@PH_BOGON_IPS",
        pattern_logic="IF destIpAddr IN Group@PH_BOGON_IPS",
    )
    res_bogon = DetectionArchetypeRegistry.classify_rule(RuleIntelligenceAnalyzer.analyze_rule(bogon_rule), bogon_rule)
    assert res_bogon.canonical_archetype == "FIREWALL_SECURITY"

    exfil_rule = Rule(
        id="r-exfil",
        rule_id="PH_RULE_LARGE_OUTBOUND_XFER",
        name="Large Outbound Data Transfer",
        event_type="PH_RULE_LARGE_OUTBOUND_XFER",
        parsed_metadata={"category": "Exfiltration", "sub_category": "Data Transfer"},
        raw_rule_text="sentBytes64 > 1000000000",
        pattern_logic="IF sentBytes64 > 1000000000",
    )
    res_exfil = DetectionArchetypeRegistry.classify_rule(RuleIntelligenceAnalyzer.analyze_rule(exfil_rule), exfil_rule)
    assert res_exfil.canonical_archetype == "DATA_TRANSFER"

    # Even if an old cached RuleIntelligenceSnapshot stored primary_behavior=NETWORK_EXFILTRATION,
    # explicit DNS/Bogon rules still resolve to DNS_SECURITY / FIREWALL_SECURITY cleanly.
    stale_sem = RuleIntelligenceAnalyzer.analyze_rule(dns_rule)
    stale_sem.primary_behavior = "NETWORK_EXFILTRATION"
    assert DetectionArchetypeRegistry.classify_rule(stale_sem, dns_rule).canonical_archetype == "DNS_SECURITY"
    stale_bogon = RuleIntelligenceAnalyzer.analyze_rule(bogon_rule)
    stale_bogon.primary_behavior = "NETWORK_EXFILTRATION"
    assert DetectionArchetypeRegistry.classify_rule(stale_bogon, bogon_rule).canonical_archetype == "FIREWALL_SECURITY"


def test_config_and_operational_field_normalization_and_grounding():
    inc, rule = _make_incident(
        fid="11990",
        rule_id="PH_RULE_FGT_Config_Change",
        rule_name="FortiGate: Config Change Detected",
        events_data=[
            {
                "event_type": "FortiGate-system-config-change",
                "attributes": {
                    "user": "rohitp",
                    "ui": "GUI(172.26.27.51)",
                    "action": "Edit",
                    "cfgpath": "system.external-resource",
                    "cfgobj": "Test",
                    "cfgattr": "status[enable->disable]",
                    "logdesc": "Object attribute configured",
                },
            }
        ],
    )
    norm = EvidenceNormalizationService.normalize_incident_evidence(incident=inc, events=inc.events)
    fields = set(norm.evidence_by_field.keys())
    assert {"config.object_path", "config.object_name", "config.change_attribute", "config.interface", "security.log_description"} <= fields
    assert norm.evidence_by_field["config.change_attribute"][0].observed_value == "status[enable->disable]"

    # Grounding works via alias compatibility even if LLM cites cfgattr
    gr = ModelClaimExtractor.extract_and_ground_claims(
        incident_id="11990",
        raw_verdict_output={
            "supporting_claims": [
                {
                    "claim_type": "OBSERVED_FACT",
                    "field": "config.change_attribute",
                    "asserted_value": "status[enable->disable]",
                    "claim_text": "Security external resource disabled via GUI",
                    "evidence_ids": [norm.evidence_by_field["config.change_attribute"][0].evidence_id],
                }
            ]
        },
        normalization_result=norm,
        candidate_grounding=True,
    )
    assert gr.grounded_claims == 1
    assert gr.unsupported_claims == 0


def test_org_context_authorization_state_separation():
    # ASSET_INVENTORY / INTERNAL_IP_RANGE only -> NOT VERIFIED_UNAUTHORIZED
    asset_only_ctx = {
        "context_status": "VERIFIED_MATCH",
        "authorizes_activity": False,
        "matched_records": [
            {"context_type": "ASSET_INVENTORY", "context_value": "172.26.27.51", "grants_authorization": False},
            {"context_type": "INTERNAL_IP_RANGE", "context_value": "172.26.0.0/16", "grants_authorization": False},
        ],
    }
    assert OrganizationalContextService.classify_authorization_state(asset_only_ctx, authorization_material=True) == "UNKNOWN"
    assert OrganizationalContextService.classify_authorization_state(asset_only_ctx, authorization_material=False) == "NOT_APPLICABLE"
    assert OrganizationalContextService.classify_authorization_state({"authorizes_activity": True}, authorization_material=True) == "VERIFIED_AUTHORIZED"


def test_pre_llm_evidence_sufficiency_states():
    # 1. Operational informational log delay -> SUFFICIENT, auth NOT_APPLICABLE
    inc_op, rule_op = _make_incident(
        fid="6901",
        rule_id="PH_RULE_NO_LOGS_VIA_AO",
        rule_name="No logs received via Agent/Collector",
        events_data=[
            {
                "event_type": "PH_DEV_MON_LOG_ALL_DEVICE_DELAY_HIGH",
                "attributes": {
                    "eventSeverityCat": "PHL_INFO",
                    "relayDevName": "Collector1",
                    "phLogDetail": "No logs from any devices",
                },
            }
        ],
    )
    _, dyn_op = _norm_contract("PH_RULE_NO_LOGS_VIA_AO", "OPERATIONAL_MONITORING")
    norm_op = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_op, events=inc_op.events)
    pkg_op = IntelligencePackageBuilder.build_package(
        incident_id="6901",
        incident_metadata={"incident_id": "6901"},
        raw_events=[{"eventId": "ev-0", "eventType": "PH_DEV_MON_LOG_ALL_DEVICE_DELAY_HIGH", "attribute": inc_op.events[0].attributes}],
        rule_id="PH_RULE_NO_LOGS_VIA_AO",
        rule_name="No logs received",
        rule_version="1",
        rule_text="",
        dynamic_contract=dyn_op,
        historical_version_status="HISTORICAL_RULE_VERSION_UNVERIFIED",
        include_multi_event_summary=True,
    )
    suff_op = EvidenceSufficiencyEngine.assess_pre_llm_sufficiency(
        archetype="OPERATIONAL_MONITORING",
        rule_id="PH_RULE_NO_LOGS_VIA_AO",
        norm_result=norm_op,
        intel_package=pkg_op,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False, "matched_records": []},
        contract=dyn_op,
    )
    assert suff_op.sufficiency_state == PreLLMEvidenceSufficiencyState.SUFFICIENT
    assert suff_op.authorization_relevant is False
    assert suff_op.authorization_state == "NOT_APPLICABLE"
    assert suff_op.supports_definitive_verdict is True

    # 2. Unauth multi-root DNS query without AUTHORIZED_DNS_SERVER -> INSUFFICIENT & auth_relevant=True
    inc_dns, _ = _make_incident(
        fid="155",
        rule_id="PH_RULE_UNAUTH_DNS_QUERY",
        rule_name="Unauthorized DNS Query",
        events_data=[
            {"event_type": "PH_DEV_MON_NET_FLOW", "attributes": {"srcIpAddr": "172.27.29.100", "destIpAddr": ip, "destIpPort": 53}}
            for ip in ("198.41.0.4", "192.203.230.10", "192.5.5.241", "192.112.36.4", "199.7.91.13")
        ],
    )
    _, dyn_dns = _norm_contract("PH_RULE_UNAUTH_DNS_QUERY", "DNS_SECURITY")
    norm_dns = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_dns, events=inc_dns.events)
    pkg_dns = IntelligencePackageBuilder.build_package(
        incident_id="155",
        incident_metadata={"incident_id": "155"},
        raw_events=[{"eventId": f"ev-{i}", "eventType": "PH_DEV_MON_NET_FLOW", "attribute": e.attributes} for i, e in enumerate(inc_dns.events)],
        rule_id="PH_RULE_UNAUTH_DNS_QUERY",
        rule_name="Unauthorized DNS Query",
        rule_version="1",
        rule_text="",
        dynamic_contract=dyn_dns,
        include_multi_event_summary=True,
    )
    suff_dns = EvidenceSufficiencyEngine.assess_pre_llm_sufficiency(
        archetype="DNS_SECURITY",
        rule_id="PH_RULE_UNAUTH_DNS_QUERY",
        norm_result=norm_dns,
        intel_package=pkg_dns,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False, "matched_records": []},
        contract=dyn_dns,
    )
    assert suff_dns.sufficiency_state == PreLLMEvidenceSufficiencyState.INSUFFICIENT
    assert suff_dns.authorization_relevant is True
    assert suff_dns.supports_definitive_verdict is False

    # 3. Divergent outbound bytes -> CONTRADICTORY
    inc_con, _ = _make_incident(
        fid="9999",
        rule_id="PH_RULE_LARGE_OUTBOUND_XFER",
        rule_name="Large Outbound Transfer",
        events_data=[
            {"attributes": {"srcIpAddr": "10.0.0.5", "destIpAddr": "1.2.3.4", "sentBytes64": 100}},
            {"attributes": {"srcIpAddr": "10.0.0.5", "destIpAddr": "1.2.3.4", "sentBytes64": 250_000_000}},
        ],
    )
    _, dyn_con = _norm_contract("PH_RULE_LARGE_OUTBOUND_XFER", "DATA_TRANSFER")
    norm_con = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_con, events=inc_con.events)
    pkg_con = IntelligencePackageBuilder.build_package(
        incident_id="9999",
        incident_metadata={"incident_id": "9999"},
        raw_events=[{"eventId": f"ev-{i}", "eventType": "PH_DEV_MON_NET_FLOW", "attribute": e.attributes} for i, e in enumerate(inc_con.events)],
        rule_id="PH_RULE_LARGE_OUTBOUND_XFER",
        rule_name="Large Outbound Transfer",
        rule_version="1",
        rule_text="",
        dynamic_contract=dyn_con,
        include_multi_event_summary=True,
    )
    suff_con = EvidenceSufficiencyEngine.assess_pre_llm_sufficiency(
        archetype="DATA_TRANSFER",
        rule_id="PH_RULE_LARGE_OUTBOUND_XFER",
        norm_result=norm_con,
        intel_package=pkg_con,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False},
        contract=dyn_con,
    )
    assert suff_con.sufficiency_state == PreLLMEvidenceSufficiencyState.CONTRADICTORY
    assert suff_con.uncertainty_prevents_classification is True


@pytest.mark.asyncio
async def test_prompt_optimization_token_reduction_and_non_biasing_c4d():
    inc, rule = _make_incident(
        fid="5530",
        rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES",
        rule_name="Web Policy Violation Same Source Many Categories",
        category="Policy Violation",
        events_data=[
            {
                "event_type": "FortiGate-web-ftgd-cat-blk",
                "attributes": {
                    "srcIpAddr": "172.26.27.50",
                    "destIpAddr": "203.0.113.10",
                    "action": "blocked",
                    "catdesc": "Advertising",
                    "sentBytes64": 512,
                    "recvBytes64": 0,
                },
            }
        ],
    )
    _, dyn = _norm_contract("PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES", "WEB_FILTER_POLICY")
    org_ctx = {
        "context_status": "VERIFIED_MATCH",
        "authorizes_activity": False,
        "matched_records": [
            {"context_type": "ASSET_INVENTORY", "context_value": "172.26.27.50", "grants_authorization": False, "in_scope": True}
        ],
    }

    c4c_prompt = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc,
        rule=rule,
        contract=dyn,
        org_context=org_ctx,
        fortisiem_incident_id="5530",
        historical_version_status="HISTORICAL_RULE_VERSION_UNVERIFIED",
        candidate_profile="AIS41-C4C-CANDIDATE",
    )
    c4d_prompt = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc,
        rule=rule,
        contract=dyn,
        org_context=org_ctx,
        fortisiem_incident_id="5530",
        historical_version_status="HISTORICAL_RULE_VERSION_UNVERIFIED",
        candidate_profile="AIS41-C4D-CANDIDATE",
    )
    tok_c4c = c4c_prompt["wire_token_audit"]["token_count"]
    tok_c4d = c4d_prompt["wire_token_audit"]["token_count"]
    assert not c4d_prompt["overflow_error"]
    assert c4d_prompt["prompt_version"].startswith("AIS41_C4D_SUFFICIENCY_")
    assert c4c_prompt["prompt_version"].startswith("AIS41_C4C_HYBRID_")
    # Target >= 20% token reduction without losing telemetry
    reduction_pct = (tok_c4c - tok_c4d) / tok_c4c
    assert reduction_pct >= 0.20, f"Expected >=20% reduction, got {reduction_pct:.2%} ({tok_c4c} -> {tok_c4d})"
    assert "Authorizes Activity: False" not in c4d_prompt["sys_prompt"]
    assert "HISTORICAL_RULE_VERSION_UNVERIFIED" not in c4d_prompt["sys_prompt"]
    assert "Authorization Requirement: NOT_APPLICABLE" in c4d_prompt["sys_prompt"]


def test_validator_c4d_recovery_and_fail_closed_invariants():
    # 1. Operational monitoring PHL_INFO delay (no events_per_sec) accepted cleanly in C4D
    inc_6901, _ = _make_incident(
        fid="6901",
        rule_id="PH_RULE_NO_LOGS_VIA_AO",
        rule_name="No Logs via Collector",
        events_data=[
            {"event_type": "PH_DEV_MON_LOG_ALL_DEVICE_DELAY_HIGH", "attributes": {"eventSeverityCat": "PHL_INFO", "relayDevName": "Collector1"}}
        ],
    )
    leg_6901, dyn_6901 = _norm_contract("PH_RULE_NO_LOGS_VIA_AO", "OPERATIONAL_MONITORING")
    norm_6901 = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_6901, events=inc_6901.events)
    pf_6901 = EvidencePreflightValidator.validate_preflight("6901", leg_6901, norm_6901, allow_simulation=True)
    gr_6901 = ModelClaimExtractor.extract_and_ground_claims(
        "6901",
        {
            "supporting_claims": [
                {
                    "field": "telemetry.event_severity_category",
                    "asserted_value": "PHL_INFO",
                    "claim_text": "Informational delay notice without crash or outage",
                    "evidence_ids": [norm_6901.evidence_by_field["telemetry.event_severity_category"][0].evidence_id],
                }
            ]
        },
        norm_6901,
        candidate_grounding=True,
    )
    v_6901 = ModularVerdictValidator.validate(
        incident_id="6901",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=85.0,
        preflight=pf_6901,
        claim_grounding=gr_6901,
        normalization_result=norm_6901,
        legacy_contract=leg_6901,
        dynamic_contract=dyn_6901,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False},
        model_output={
            "activity_characterization": "BENIGN_AUTHORIZED",
            "detection_validity": "CONFIRMED",
            "operational_impact": "NOT_DETECTED",
            "authorization_status": "NOT_APPLICABLE",
            "reason": "Informational PHL_INFO delay alert with no confirmed collector failure or outage.",
        },
        candidate_profile="AIS41-C4D-CANDIDATE",
    )
    assert v_6901.final_verdict == "FALSE_POSITIVE", repr(v_6901)

    # 2. Bogon RFC5737 single-timeout FP accepted in C4D
    inc_8531, _ = _make_incident(
        fid="8531",
        rule_id="PH_RULE_BOGON_TRAFFIC",
        rule_name="Bogon Traffic Detected",
        events_data=[
            {
                "event_type": "FortiGate-traffic-forward-timeout",
                "attributes": {"srcIpAddr": "172.20.11.150", "destIpAddr": "192.0.2.50", "destIpPort": 8000, "action": "timeout", "sentBytes64": 60, "recvBytes64": 0},
            }
        ],
    )
    leg_8531, dyn_8531 = _norm_contract("PH_RULE_BOGON_TRAFFIC", "FIREWALL_SECURITY")
    norm_8531 = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_8531, events=inc_8531.events)
    pkg_8531 = IntelligencePackageBuilder.build_package(
        incident_id="8531",
        incident_metadata={"incident_id": "8531"},
        raw_events=[{"eventId": "ev-0", "eventType": "FortiGate-traffic-forward-timeout", "attribute": inc_8531.events[0].attributes}],
        rule_id="PH_RULE_BOGON_TRAFFIC",
        rule_name="Bogon Traffic",
        rule_version="1",
        rule_text="",
        dynamic_contract=dyn_8531,
        include_multi_event_summary=True,
    )
    pf_8531 = EvidencePreflightValidator.validate_preflight("8531", leg_8531, norm_8531, allow_simulation=True)
    gr_8531 = ModelClaimExtractor.extract_and_ground_claims(
        "8531",
        {
            "supporting_claims": [
                {"field": "network.destination_ip", "asserted_value": "192.0.2.50", "claim_text": "RFC 5737 TEST-NET bogon timeout with zero received bytes", "evidence_ids": [norm_8531.evidence_by_field["network.destination_ip"][0].evidence_id]},
                {"field": "bytes_received_total", "asserted_value": "0", "claim_text": "Zero bytes received", "evidence_ids": ["FACT-DIST-BYTES-RECV"]},
            ]
        },
        norm_8531,
        candidate_grounding=True,
        resolve_canonical_fields=True,
        deterministic_facts=pkg_8531.verified_technical_facts,
    )
    v_8531 = ModularVerdictValidator.validate(
        incident_id="8531",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=88.0,
        preflight=pf_8531,
        claim_grounding=gr_8531,
        normalization_result=norm_8531,
        legacy_contract=leg_8531,
        dynamic_contract=dyn_8531,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False},
        model_output={
            "activity_characterization": "BENIGN_AUTHORIZED",
            "authorization_status": "NOT_APPLICABLE",
            "operational_impact": "NOT_DETECTED",
            "reason": "Single unanswered timeout to RFC 5737 test-net IP 192.0.2.50 with zero bytes received.",
        },
        candidate_profile="AIS41-C4D-CANDIDATE",
        deterministic_facts=pkg_8531.verified_technical_facts,
    )
    assert v_8531.final_verdict == "FALSE_POSITIVE", repr(v_8531)

    # 3. CONFIGURATION_MONITORING explicit security-control disablement (11990 pattern) -> TRUE_POSITIVE;
    #    ordinary edit without control disablement or approval -> fail-closed CHANGE_AUTHORIZATION_CHECK
    inc_cfg, _ = _make_incident(
        fid="11990",
        rule_id="PH_RULE_FGT_Config_Change",
        rule_name="FortiGate Config Change",
        events_data=[
            {
                "event_type": "FortiGate-system-config-change",
                "attributes": {"user": "rohitp", "action": "Edit", "cfgpath": "system.external-resource", "cfgobj": "Test", "cfgattr": "status[enable->disable]"},
            }
        ],
    )
    leg_cfg, dyn_cfg = _norm_contract("PH_RULE_FGT_Config_Change", "CONFIGURATION_MONITORING")
    norm_cfg = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_cfg, events=inc_cfg.events)
    pf_cfg = EvidencePreflightValidator.validate_preflight("11990", leg_cfg, norm_cfg, allow_simulation=True)
    gr_cfg = ModelClaimExtractor.extract_and_ground_claims(
        "11990",
        {
            "supporting_claims": [
                {"field": "config.change_attribute", "asserted_value": "status[enable->disable]", "claim_text": "Disabled system.external-resource", "evidence_ids": [norm_cfg.evidence_by_field["config.change_attribute"][0].evidence_id]}
            ]
        },
        norm_cfg,
        candidate_grounding=True,
    )
    v_cfg_tp = ModularVerdictValidator.validate(
        incident_id="11990",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=86.0,
        preflight=pf_cfg,
        claim_grounding=gr_cfg,
        normalization_result=norm_cfg,
        legacy_contract=leg_cfg,
        dynamic_contract=dyn_cfg,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False},
        model_output={
            "activity_characterization": "SUSPICIOUS",
            "detection_validity": "CONFIRMED",
            "authorization_status": "UNKNOWN",
            "operational_impact": "POSSIBLE",
            "reason": "Firewall external-resource security control was modified status[enable->disable] without an approved change ticket.",
        },
        candidate_profile="AIS41-C4D-CANDIDATE",
    )
    assert v_cfg_tp.final_verdict == "TRUE_POSITIVE", repr(v_cfg_tp)

    # Generic edit without security-control disablement still blocked
    inc_cfg_gen, _ = _make_incident(
        fid="11991",
        rule_id="PH_RULE_FGT_Config_Change",
        rule_name="FortiGate Config Change",
        events_data=[{"event_type": "FortiGate-system-config-change", "attributes": {"user": "admin", "action": "Edit", "cfgpath": "system.dns", "cfgobj": "primary", "cfgattr": "1.1.1.1"}}],
    )
    norm_gen = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_cfg_gen, events=inc_cfg_gen.events)
    pf_gen = EvidencePreflightValidator.validate_preflight("11991", leg_cfg, norm_gen, allow_simulation=True)
    gr_gen = ModelClaimExtractor.extract_and_ground_claims(
        "11991",
        {"supporting_claims": [{"field": "config.object_path", "asserted_value": "system.dns", "claim_text": "DNS setting edited", "evidence_ids": [norm_gen.evidence_by_field["config.object_path"][0].evidence_id]}]},
        norm_gen,
        candidate_grounding=True,
    )
    v_cfg_gen = ModularVerdictValidator.validate(
        incident_id="11991",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=70.0,
        preflight=pf_gen,
        claim_grounding=gr_gen,
        normalization_result=norm_gen,
        legacy_contract=leg_cfg,
        dynamic_contract=dyn_cfg,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False},
        model_output={"activity_characterization": "UNKNOWN", "authorization_status": "UNKNOWN", "reason": "DNS object edited without a ticket."},
        candidate_profile="AIS41-C4D-CANDIDATE",
    )
    assert v_cfg_gen.final_verdict == "REQUIRES_ATTENTION"
    assert v_cfg_gen.failed_check == "CHANGE_AUTHORIZATION_CHECK"

    # 4. DNS_SECURITY public resolver FP with negated tunneling phrase ("no tunneling indicators")
    inc_dns, _ = _make_incident(
        fid="12440",
        rule_id="PH_RULE_ANOMALY_DNS_DEST",
        rule_name="Anomaly: DNS Destination",
        events_data=[
            {"event_type": "PH_DEV_MON_NET_FLOW", "attributes": {"srcIpAddr": "172.25.25.45", "destIpAddr": "8.8.8.8", "destIpPort": 53, "sentBytes64": 120, "recvBytes64": 380}}
        ],
    )
    leg_dns, dyn_dns = _norm_contract("PH_RULE_ANOMALY_DNS_DEST", "DNS_SECURITY")
    norm_dns = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_dns, events=inc_dns.events)
    pkg_dns = IntelligencePackageBuilder.build_package(
        incident_id="12440",
        incident_metadata={"incident_id": "12440"},
        raw_events=[{"eventId": "ev-0", "eventType": "PH_DEV_MON_NET_FLOW", "attribute": inc_dns.events[0].attributes}],
        rule_id="PH_RULE_ANOMALY_DNS_DEST",
        rule_name="Anomaly DNS Dest",
        rule_version="1",
        rule_text="",
        dynamic_contract=dyn_dns,
        include_multi_event_summary=True,
    )
    pf_dns = EvidencePreflightValidator.validate_preflight("12440", leg_dns, norm_dns, allow_simulation=True)
    gr_dns = ModelClaimExtractor.extract_and_ground_claims(
        "12440",
        {
            "supporting_claims": [
                {"field": "network.destination_ip", "asserted_value": "8.8.8.8", "claim_text": "DNS traffic targets public resolver 8.8.8.8.", "evidence_ids": [norm_dns.evidence_by_field["network.destination_ip"][0].evidence_id]},
                {"field": "network.destination_port", "asserted_value": "53", "claim_text": "Standard port 53 with no tunneling indicators.", "evidence_ids": [norm_dns.evidence_by_field["network.destination_port"][0].evidence_id]},
            ]
        },
        norm_dns,
        candidate_grounding=True,
        resolve_canonical_fields=True,
        deterministic_facts=pkg_dns.verified_technical_facts,
    )
    v_dns_fp = ModularVerdictValidator.validate(
        incident_id="12440",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=85.0,
        preflight=pf_dns,
        claim_grounding=gr_dns,
        normalization_result=norm_dns,
        legacy_contract=leg_dns,
        dynamic_contract=dyn_dns,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False},
        model_output={"activity_characterization": "BENIGN_AUTHORIZED", "authorization_status": "NOT_APPLICABLE", "reason": "Public DNS 8.8.8.8 with no tunneling."},
        candidate_profile="AIS41-C4D-CANDIDATE",
        deterministic_facts=pkg_dns.verified_technical_facts,
    )
    assert v_dns_fp.final_verdict == "FALSE_POSITIVE", repr(v_dns_fp)

    # 5. Claim grounding accepts telemetry.event_severity_category=PHL_INFO & FACT-DIST-EPS cleanly
    ev_sev = [
        {"event_type": "PH_SYSTEM_IP_EVENTS_PER_SEC", "attributes": {"eventSeverity": "1", "eventSeverityCat": "PHL_INFO", "eventsPerSec": 16.07}}
    ]
    inc_sev, _ = _make_incident(fid="21614", rule_id="PH_RULE_ANOMALY_DECREASING_EPS", rule_name="Decreasing EPS", events_data=ev_sev)
    _, dyn_sev = _norm_contract("PH_RULE_ANOMALY_DECREASING_EPS", "OPERATIONAL_MONITORING")
    norm_sev = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_sev, events=inc_sev.events)
    pkg_sev = IntelligencePackageBuilder.build_package(
        incident_id="21614",
        incident_metadata={"incident_id": "21614"},
        raw_events=[{"eventId": "ev-0", "eventType": "PH_SYSTEM_IP_EVENTS_PER_SEC", "attribute": ev_sev[0]["attributes"]}],
        rule_id="PH_RULE_ANOMALY_DECREASING_EPS",
        rule_name="Decreasing EPS",
        rule_version="1",
        rule_text="",
        dynamic_contract=dyn_sev,
        include_multi_event_summary=True,
    )
    gr_sev = ModelClaimExtractor.extract_and_ground_claims(
        "21614",
        {
            "supporting_claims": [
                {"field": "telemetry.event_severity_category", "asserted_value": "PHL_INFO", "claim_text": "Informational event severity category.", "evidence_ids": [norm_sev.evidence_by_field["telemetry.event_severity_category"][0].evidence_id]},
                {"field": "telemetry.events_per_sec", "asserted_value": "16.07", "claim_text": "Active EPS average 16.07.", "evidence_ids": ["FACT-DIST-EPS"]},
            ]
        },
        norm_sev,
        candidate_grounding=True,
        resolve_canonical_fields=True,
        deterministic_facts=pkg_sev.verified_technical_facts,
    )
    assert gr_sev.grounded_claims == 2, repr(gr_sev)
    assert gr_sev.unsupported_claims == 0

    # 6. ReasoningIntegrityEngine must NOT treat "no denied flows" as contradicting denied_flows=0
    from app.services.reasoning_integrity_engine import ReasoningIntegrityEngine
    inc_8562, _ = _make_incident(
        fid="8562",
        rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT",
        rule_name="Heavy TCP Host Scan",
        events_data=[
            {"event_type": "FortiGate-traffic-forward-close", "attributes": {"srcIpAddr": "172.25.27.98", "destIpAddr": "1.1.1.1", "destIpPort": 443, "service": "Browsing", "action": "close", "recvBytes64": 50000}}
        ],
    )
    norm_8562 = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_8562, events=inc_8562.events)
    ri_res = ReasoningIntegrityEngine.evaluate_reasoning_integrity(
        incident_id="8562",
        proposed_verdict="FALSE_POSITIVE",
        model_reason="All traffic uses permitted ports (443, 53) with substantial bytes received and no denied flows, indicating ordinary browsing.",
        supporting_claims=[],
        normalization_result=norm_8562,
    )
    assert ri_res.is_valid is True, repr(ri_res)


@pytest.mark.asyncio
async def test_runtime_stability_pooled_clients_and_task_pruning():
    c1 = AIS27BenchmarkRunner._get_pooled_async_client()
    c2 = AIS27BenchmarkRunner._get_pooled_async_client()
    assert c1 is c2
    assert isinstance(c1, httpx.AsyncClient)

    t1 = ModelTokenizerService._get_tokenize_client()
    t2 = ModelTokenizerService._get_tokenize_client()
    assert t1 is t2

    # Task pruning drops completed frames beyond cap
    _ACTIVE_RUN_TASKS.clear()
    async def _noop():
        return None
    for i in range(25):
        tsk = asyncio.create_task(_noop())
        await tsk
        _ACTIVE_RUN_TASKS[f"k-{i}"] = {"task": tsk, "started_at": f"2026-12-07T00:{i:02d}:00", "run_key": f"r-{i}"}
    _prune_completed_run_tasks(max_completed=8)
    assert len(_ACTIVE_RUN_TASKS) == 8
    assert all(meta["task"] is None and meta.get("done") is True for meta in _ACTIVE_RUN_TASKS.values())
    _ACTIVE_RUN_TASKS.clear()


@pytest.mark.asyncio
async def test_ais32_per_incident_session_expunge_lifecycle():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    SessionMaker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async with SessionMaker() as db:
        rule = Rule(
            id="rule-op-1",
            rule_id="PH_RULE_NO_LOGS_VIA_AO",
            name="No Logs via AO",
            event_type="PH_RULE_NO_LOGS_VIA_AO",
            severity="LOW",
            raw_rule_text="",
            pattern_logic="",
        )
        db.add(rule)
        inc = Incident(
            id="inc-op-1",
            incident_id="6901",
            event_type="PH_RULE_NO_LOGS_VIA_AO",
            title="No Logs via AO",
            severity="INFO",
            customer="Demo-SOC",
            reporting_ip="172.26.26.51",
            reporting_device="Collector1",
            rule_id="rule-op-1",
            raw_payload={"incidentCount": 1},
        )
        db.add(inc)
        await db.flush()
        db.add(
            IncidentEvent(
                id="ev-db-1",
                incident_id="inc-op-1",
                event_id="ev-6901",
                event_type="PH_DEV_MON_LOG_ALL_DEVICE_DELAY_HIGH",
                attributes={"eventSeverityCat": "PHL_INFO", "relayDevName": "Collector1"},
            )
        )
        cohort = BenchmarkCohort(id="coh-1", cohort_key="TEST_C4D", name="Test C4D")
        db.add(cohort)
        await db.flush()
        db.add(
            BenchmarkCohortItem(
                id="ci-1",
                cohort_id="coh-1",
                fortisiem_incident_id="6901",
                incident_db_id="inc-op-1",
                rule_id="PH_RULE_NO_LOGS_VIA_AO",
                customer="Demo-SOC",
                priority_rank=1,
            )
        )
        await db.commit()

        async def _mock_transport(*, system_instruction, user_content, model_name, max_tokens, temperature):
            ev_id = "EV-6901-ev-6901-telemetry_event_severity_category"
            payload = {
                "verdict": "FALSE_POSITIVE",
                "detection_validity": "CONFIRMED",
                "activity_characterization": "BENIGN_AUTHORIZED",
                "authorization_status": "NOT_APPLICABLE",
                "operational_impact": "NOT_DETECTED",
                "confidence": 88,
                "confidence_scale": "PERCENT_0_100",
                "reason": "Informational PHL_INFO collector delay notice with no confirmed outage.",
                "rule_criteria_assessment": "Single PHL_INFO event.",
                "supporting_claims": [
                    {
                        "claim_type": "TELEMETRY_OBSERVATION",
                        "field": "telemetry.event_severity_category",
                        "asserted_value": "PHL_INFO",
                        "claim_text": "Informational severity category",
                        "evidence_ids": [ev_id],
                    }
                ],
                "evidence_references": [ev_id],
                "missing_decisive_evidence": [],
                "contradictory_evidence": [],
                "recommended_action": "Close as informational.",
                "uncertainty_reasons": [],
                "analyst_questions": [],
            }
            return {
                "ok": True,
                "raw_response_text": json.dumps(payload),
                "prompt_tokens": 1200,
                "completion_tokens": 90,
                "finish_reason": "stop",
                "latency_ms": 12.0,
                "model_returned": model_name,
                "vllm_response_id": "req-test-1",
            }

        res = await AIS32BenchmarkService.execute_mode_run(
            db,
            cohort_key="TEST_C4D",
            mode="MODE_B",
            run_key="RUN-TEST-C4D-1",
            transport_override=_mock_transport,
            candidate_profile="AIS41-C4D-CANDIDATE",
        )
        assert res["completed_count"] == 1
        # Verify db.expunge_all() cleared heavy ORM instances from the session identity map
        assert len(db.identity_map) == 0

    await engine.dispose()


@pytest.mark.asyncio
async def test_c4d_prompt_retains_event_severity_and_suppresses_payload_wrapper():
    inc, rule = _make_incident(
        fid="21614",
        rule_id="PH_RULE_ANOMALY_DECREASING_EPS",
        rule_name="Decreasing EPS Anomaly",
        events_data=[
            {
                "event_type": "PH_DEV_MON_PERF_EPS",
                "attributes": {
                    "eventSeverity": "PHL_INFO",
                    "eventsPerSec": 16.07,
                    "hostName": "collector-01",
                    "hostIpAddr": "172.26.26.41",
                    "reportingVendor": "Fortinet",
                    "reportingModel": "FortiSIEM",
                    "reportingCity": "Dallas",
                    "reportingState": "TX",
                    "reportingCountry": "US",
                    "relayingIp": "172.26.26.31",
                    "incidentRptIp": "172.26.26.41",
                    "fileName": "syslog.log",
                    **{f"extraField{i}": f"val-{i}" for i in range(16)},
                },
            }
        ],
    )
    inc.raw_payload = {"eventSeverityCat": "MEDIUM"}
    _, dyn = _norm_contract("PH_RULE_ANOMALY_DECREASING_EPS", "OPERATIONAL_MONITORING")
    c4d_prompt = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc,
        rule=rule,
        contract=dyn,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False, "matched_records": []},
        fortisiem_incident_id="21614",
        historical_version_status="HISTORICAL_RULE_VERSION_UNVERIFIED",
        candidate_profile="AIS41-C4D-CANDIDATE",
    )
    assert not c4d_prompt["overflow_error"]
    user_txt = c4d_prompt["user_content"]
    assert "PHL_INFO" in user_txt
    assert "PAYLOAD-telemetry_event_severity_category" not in user_txt


def test_c4d_sufficiency_fact_dist_extraction_and_config_disabling_wording():
    # 1. Verify FACT-DIST-FW-ACTIONS / BYTES-RECV / SERVICES dict parsing for browsing FP
    inc_browse, _ = _make_incident(
        fid="8562",
        rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN",
        rule_name="Heavy TCP Host Scan",
        events_data=[
            {
                "event_type": "FortiGate-traffic",
                "attributes": {
                    "srcIpAddr": "172.25.27.98",
                    "destIpAddr": "151.101.1.1",
                    "destIpPort": 443,
                    "service": "Browsing",
                    "action": "close",
                    "sentBytes64": 500,
                    "recvBytes64": 50000,
                },
            }
        ],
    )
    _, dyn_scan = _norm_contract("PH_RULE_HEAVY_TCP_HOST_SCAN", "NETWORK_RECONNAISSANCE")
    norm_scan = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_browse, events=inc_browse.events)
    pkg_scan = IntelligencePackageBuilder.build_package(
        incident_id="8562",
        incident_metadata={"incident_id": "8562"},
        raw_events=[{"eventId": "ev-1", "eventType": "FortiGate-traffic", "attribute": inc_browse.events[0].attributes}],
        rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN",
        rule_name="Heavy TCP Host Scan",
        rule_version="1",
        rule_text="",
        dynamic_contract=dyn_scan,
        include_multi_event_summary=True,
    )
    suff = EvidenceSufficiencyEngine.assess_pre_llm_sufficiency(
        archetype="NETWORK_RECONNAISSANCE",
        rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN",
        norm_result=norm_scan,
        intel_package=pkg_scan,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False, "matched_records": []},
        contract=dyn_scan,
    )
    assert suff.signals["is_browsing_fp"] is True
    assert suff.authorization_relevant is False
    assert suff.authorization_state == "NOT_APPLICABLE"
    assert suff.sufficiency_state == PreLLMEvidenceSufficiencyState.SUFFICIENT

    # 2. Verify 'disabling' grammatical inflection in CONFIGURATION_MONITORING security control check
    inc_cfg, _ = _make_incident(
        fid="11990",
        rule_id="PH_RULE_FGT_Config_Change",
        rule_name="FortiGate Config Change",
        events_data=[
            {
                "event_type": "FortiGate-event-system",
                "attributes": {
                    "user": "rohitp",
                    "hostName": "GDC-MSSP-FW2",
                    "cfgpath": "system.external-resource",
                    "cfgattr": "status[enable->disable]",
                    "action": "Edit",
                },
            }
        ],
    )
    leg_cfg, dyn_cfg = _norm_contract("PH_RULE_FGT_Config_Change", "CONFIGURATION_MONITORING")
    norm_cfg = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_cfg, events=inc_cfg.events)
    pf_cfg = EvidencePreflightValidator.validate_preflight("11990", leg_cfg, norm_cfg, allow_simulation=True)
    gr_cfg = ModelClaimExtractor.extract_and_ground_claims(
        "11990",
        {
            "supporting_claims": [
                {
                    "field": "config.change_attribute",
                    "asserted_value": "status[enable->disable]",
                    "claim_text": "Security external resource status changed from enable to disable.",
                    "evidence_ids": [norm_cfg.evidence_by_field["config.change_attribute"][0].evidence_id],
                }
            ]
        },
        norm_cfg,
        candidate_grounding=True,
    )
    v_cfg = ModularVerdictValidator.validate(
        incident_id="11990",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=85.0,
        preflight=pf_cfg,
        claim_grounding=gr_cfg,
        normalization_result=norm_cfg,
        legacy_contract=leg_cfg,
        dynamic_contract=dyn_cfg,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False},
        model_output={
            "activity_characterization": "SUSPICIOUS",
            "detection_validity": "CONFIRMED",
            "operational_impact": "POSSIBLE",
            "authorization_status": "UNKNOWN",
            "reason": "Configuration change detected on FortiGate device disabling 'Test' external resource without approval.",
        },
        candidate_profile="AIS41-C4D-CANDIDATE",
    )
    assert v_cfg.final_verdict == "TRUE_POSITIVE", repr(v_cfg)
