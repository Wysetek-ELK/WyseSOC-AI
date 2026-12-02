"""
AIS 4.1 Cycle 1 — Targeted Regression & Safety Tests for AIS41-C1-CANDIDATE.

Verifies:
- Neutral prompt instructions & ablation isolation (baseline unchanged when candidate_profile=None)
- WEB_FILTER_POLICY, OPERATIONAL_MONITORING, CONFIGURATION_MONITORING, and FIREWALL_SECURITY semantics
- Deterministic multi-event aggregation (no double-counting, no summing incidentCount, 100-event cap detection)
- Claim field whitespace/alias normalization, multi-ID citation handling, same-event action corroboration, and negative fabricated-claim rejection
- Detection validity uncertainty separation (behavioral TP preserved while operational governance gates remain fail-closed)
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app.schemas.canonical_evidence import CanonicalEvidenceRecord, EvidenceNormalizationResult
from app.schemas.dynamic_rule_contract import ContractApprovalState, DynamicRuleContract
from app.schemas.evidence_contract import RuleEvidenceContract
from app.schemas.evidence_preflight import PreflightValidationResult
from app.schemas.intelligence_package import (
    FieldValueState,
    NormalizedEventEvidence,
    PopulationCompletenessResult,
    PopulationStatus,
    VerifiedTechnicalFact,
)
from app.services.deterministic_evidence_engine import DeterministicMathEngine
from app.services.intelligence_package_builder import IntelligencePackageBuilder
from app.services.model_claim_extractor import ModelClaimExtractor
from app.services.modular_verdict_validator import ModularVerdictValidator
from app.services.universal_prompt_engine import (
    PROMPT_ENGINE_VERSION,
    PROMPT_ENGINE_VERSION_C1,
    UniversalPromptEngine,
)
from app.services.verdict_governance_engine import VerdictGovernanceEngine
from app.services.verdict_semantics_engine import VerdictSemanticsEngine


def _rec(
    evidence_id: str,
    incident_id: str,
    source_event_id: str,
    evidence_type: str,
    source_field: str,
    observed_value: str,
) -> CanonicalEvidenceRecord:
    return CanonicalEvidenceRecord(
        evidence_id=evidence_id,
        incident_id=incident_id,
        source_event_id=source_event_id,
        evidence_type=evidence_type,
        source_field=source_field,
        observed_value=observed_value,
        integrity_digest=f"digest-{evidence_id}",
    )


def _make_norm_result(incident_id: str, records: list[CanonicalEvidenceRecord]) -> EvidenceNormalizationResult:
    by_field: dict[str, list[CanonicalEvidenceRecord]] = {}
    for r in records:
        by_field.setdefault(r.source_field, []).append(r)
    return EvidenceNormalizationResult(
        incident_id=incident_id,
        total_evidence_count=len(records),
        available_evidence_count=len(records),
        records=records,
        evidence_by_field=by_field,
    )


def _make_contract(rule_id: str, archetype: str) -> tuple[DynamicRuleContract, RuleEvidenceContract]:
    dyn = DynamicRuleContract(
        contract_id=f"CTR-{rule_id}",
        fortisiem_rule_id=rule_id,
        rule_name=rule_id,
        rule_archetype=archetype,
        detection_objective=f"Detect {rule_id}",
        mandatory_evidence_fields=["security.event_type", "network.source_ip"],
        approval_state=ContractApprovalState.PROVISIONAL,
        rule_definition_hash="hash-" + rule_id,
    )
    leg = RuleEvidenceContract(
        contract_id=f"CTR-{rule_id}",
        rule_id=rule_id,
        rule_name=rule_id,
        required_evidence=[],
    )
    return dyn, leg


def _make_preflight(incident_id: str, norm_res: EvidenceNormalizationResult) -> PreflightValidationResult:
    from app.services.evidence_preflight_validator import EvidencePreflightValidator
    _, leg = _make_contract("TEST", "OPERATIONAL_MONITORING")
    return EvidencePreflightValidator.validate_preflight(
        incident_id=incident_id,
        contract=leg,
        normalization_result=norm_res,
        allow_simulation=True,
    )


def test_multi_event_deterministic_aggregation_and_100_cap():
    events = []
    for i in range(100):
        events.append(
            NormalizedEventEvidence(
                evidence_id=f"EV-{i}",
                incident_id="18988",
                raw_event_ref=f"raw:18988:{i}",
                raw_event_hash=f"h-{i}",
                source_ip="46.151.178.14",
                destination_ip="45.64.199.13" if i < 60 else "45.64.199.14",
                destination_port=5061 if i < 80 else 443,
                protocol="TCP",
                firewall_action="deny",
                bytes_sent=None,  # Missing bytes must remain None, never inferred as 0
                raw_attributes={"incidentCount": "510", "dstorg": "Corporate Edge"},
            )
        )
    pop = PopulationCompletenessResult(
        status=PopulationStatus.INCOMPLETE,
        supplied_raw_event_count=100,
        original_triggering_count=510,
    )
    summary, facts = DeterministicMathEngine.compute_multi_event_distribution_summary(
        events=events,
        population_completeness=pop,
        incident_metadata={"incidentCount": 510},
    )
    assert summary["total_observed_events"] == 100
    assert summary["original_trigger_count"] == 510
    assert summary["completeness_status"] == "PARTIAL_OBSERVED_SAMPLE"
    assert summary["sample_cap_100_detected"] is True
    assert summary["distinct_destination_ip_count"] == 2
    assert summary["destination_port_distribution"] == {"5061": 80, "443": 20}
    assert summary["firewall_action_distribution"] == {"deny": 100}
    assert summary["bytes_sent"] is None
    assert any(f.fact_id == "FACT-DIST-DEST-IPS" and f.fact_value == 2 for f in facts)

    # Also test 100 events WITHOUT incidentCount: still flagged PARTIAL_OBSERVED_SAMPLE due to 100-event cap
    pop_unk = PopulationCompletenessResult(status=PopulationStatus.UNKNOWN, supplied_raw_event_count=100)
    summary2, _ = DeterministicMathEngine.compute_multi_event_distribution_summary(
        events=events, population_completeness=pop_unk
    )
    assert summary2["completeness_status"] == "PARTIAL_OBSERVED_SAMPLE"


def test_claim_grounding_normalization_multi_id_and_negative_controls():
    records = [
        _rec("EV-109-E1-telemetry_xauthuser", "109", "E1", "USER_CONTEXT", "telemetry.xauthuser", "amits"),
        _rec("EV-109-E1-telemetry_user_group", "109", "E1", "USER_CONTEXT", "telemetry.user group", "VPN-User"),
        _rec("EV-109-E1-network_source_ip", "109", "E1", "NETWORK_CONNECTION", "network.source_ip", "203.134.248.147"),
        _rec("EV-109-E1-security_action", "109", "E1", "SECURITY_EVENT", "security.action", "Blocked"),
        _rec("EV-999-E9-other", "999", "E9", "NETWORK_CONNECTION", "network.source_ip", "1.2.3.4"),
    ]
    norm_res = _make_norm_result("109", records)

    # Positive: space-normalized field + multi-ID citation + same-event action corroboration
    good_output = {
        "supporting_claims": [
            {
                "claim_type": "USER_CONTEXT",
                "field": "telemetry.user_group",
                "asserted_value": "VPN-User",
                "claim_text": "User belongs to VPN-User",
                "evidence_ids": [
                    "EV-109-E1-telemetry_xauthuser",
                    "EV-109-E1-telemetry_user_group",
                ],
            },
            {
                "claim_type": "NETWORK_CONNECTION",
                "field": "network.source_ip",
                "asserted_value": "203.134.248.147",
                "claim_text": "Traffic from 203.134.248.147 was blocked by firewall",
                "evidence_ids": ["EV-109-E1-network_source_ip"],
            },
        ]
    }
    # Baseline rejects multi-ID + space mismatch + action predicate on network.source_ip
    base_res = ModelClaimExtractor.extract_and_ground_claims("109", good_output, norm_res, candidate_grounding=False)
    assert base_res.grounded_claims == 0

    # Candidate accepts both cleanly
    cand_res = ModelClaimExtractor.extract_and_ground_claims("109", good_output, norm_res, candidate_grounding=True)
    assert cand_res.grounded_claims == 2
    assert cand_res.unsupported_claims == 0

    # Negative: fabricated value, fabricated ID, cross-incident ID, and unrelated action without same-event action
    bad_output = {
        "supporting_claims": [
            {
                "claim_type": "USER_CONTEXT",
                "field": "telemetry.xauthuser",
                "asserted_value": "fake_user",
                "evidence_ids": ["EV-109-E1-telemetry_xauthuser"],
            },
            {
                "claim_type": "USER_CONTEXT",
                "field": "telemetry.xauthuser",
                "asserted_value": "amits",
                "evidence_ids": ["EV-109-NONEXISTENT"],
            },
            {
                "claim_type": "NETWORK_CONNECTION",
                "field": "network.source_ip",
                "asserted_value": "1.2.3.4",
                "evidence_ids": ["EV-999-E9-other"],
            },
        ]
    }
    bad_res = ModelClaimExtractor.extract_and_ground_claims("109", bad_output, norm_res, candidate_grounding=True)
    assert bad_res.grounded_claims == 0
    assert bad_res.unsupported_claims == 3


def test_web_filter_operational_and_detection_validity_semantics():
    # 1. Web filter policy violation -> WEB_FILTER_POLICY in candidate mode, FIREWALL_SECURITY in baseline
    assert VerdictSemanticsEngine.canonical_archetype("POLICY_VIOLATION", rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES", candidate_profile=None) == "FIREWALL_SECURITY"
    assert VerdictSemanticsEngine.canonical_archetype("POLICY_VIOLATION", rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES", candidate_profile="AIS41-C1-CANDIDATE") == "WEB_FILTER_POLICY"

    # 2. Behavioral TP with detection_validity=NOT_CONFIRMED (18988 pattern)
    sem_base = VerdictSemanticsEngine.evaluate_semantics(
        archetype="FIREWALL_SECURITY",
        proposed_verdict="TRUE_POSITIVE",
        detection_validity="NOT_CONFIRMED",
        activity_characterization="MALICIOUS",
    )
    assert sem_base.is_semantically_consistent is False

    sem_cand = VerdictSemanticsEngine.evaluate_semantics(
        archetype="FIREWALL_SECURITY",
        proposed_verdict="TRUE_POSITIVE",
        detection_validity="NOT_CONFIRMED",
        activity_characterization="MALICIOUS",
        allow_unconfirmed_detection_for_behavioral_tp=True,
        candidate_profile="AIS41-C1-CANDIDATE",
    )
    assert sem_cand.is_semantically_consistent is True

    # 3. Operational monitoring intermittent collector FP allowed in candidate validator, rejected in baseline
    rec = _rec("EV-6901-TOP-security_event_type", "6901", "TOP", "SECURITY_EVENT", "security.event_type", "PH_RULE_NO_LOGS_VIA_AO")
    norm_6901 = _make_norm_result("6901", [rec])
    dyn_6901, leg_6901 = _make_contract("PH_RULE_NO_LOGS_VIA_AO", "OPERATIONAL_MONITORING")
    pref_6901 = _make_preflight("6901", norm_6901)
    mo_6901 = {
        "verdict": "FALSE_POSITIVE",
        "confidence": 85,
        "detection_validity": "CONFIRMED",
        "activity_characterization": "BENIGN_AUTHORIZED",
        "authorization_status": "NOT_APPLICABLE",
        "reason": "Collector forwards logs intermittently and triggers when no device logs arrive in the window.",
        "supporting_claims": [
            {
                "claim_type": "OBSERVED_FACT",
                "field": "security.event_type",
                "asserted_value": "PH_RULE_NO_LOGS_VIA_AO",
                "evidence_ids": ["EV-6901-TOP-security_event_type"],
            }
        ],
    }
    gr_6901 = ModelClaimExtractor.extract_and_ground_claims("6901", mo_6901, norm_6901, candidate_grounding=True)
    v_base = ModularVerdictValidator.validate(
        incident_id="6901",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=85.0,
        preflight=pref_6901,
        claim_grounding=gr_6901,
        normalization_result=norm_6901,
        legacy_contract=leg_6901,
        dynamic_contract=dyn_6901,
        model_output=mo_6901,
        candidate_profile=None,
    )
    assert v_base.final_verdict == "REQUIRES_ATTENTION"
    assert "OPERATIONAL_TP_MISCLASSIFIED_AS_FP" in v_base.validation_reason_codes

    v_cand = ModularVerdictValidator.validate(
        incident_id="6901",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=85.0,
        preflight=pref_6901,
        claim_grounding=gr_6901,
        normalization_result=norm_6901,
        legacy_contract=leg_6901,
        dynamic_contract=dyn_6901,
        model_output=mo_6901,
        candidate_profile="AIS41-C1-CANDIDATE",
    )
    assert v_cand.final_verdict == "FALSE_POSITIVE"
    assert v_cand.is_decisive_accepted is True


def test_prompt_neutrality_evidence_preservation_and_governance_gates():
    dyn, _ = _make_contract("PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST", "POLICY_VIOLATION")
    raw_ev_list = []
    for i in range(12):
        raw_ev_list.append(
            SimpleNamespace(
                event_id=f"E-{i}",
                event_type="FortiGate-web-ftgd-cat-blk",
                event_receive_time=1796013570000 + i * 1000,
                raw_log=f"date=2026-11-30 srcip=172.25.25.57 dstip=104.97.76.{180 + i} action=Blocked webCategory=Streaming",
                attributes={
                    "srcip": "172.25.25.57",
                    "dstip": f"104.97.76.{180 + i}",
                    "action": "Blocked",
                    "webCategory": "Streaming Media and Download",
                    "sentbyte": "1824",
                    "rcvdbyte": "0",
                },
            )
        )
    inc = SimpleNamespace(
        id="inc-uuid-22284",
        incident_id="22284",
        title="Website access policy violation: Same Source and Destination",
        severity="MEDIUM",
        category="Website Policy Violation",
        reporting_device="FG",
        reporting_ip="45.64.199.219",
        source_ip="172.25.25.57",
        event_type="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        first_seen_epoch=1796013570000,
        last_seen_epoch=1796013582000,
        created_at_epoch=1796013570000,
        raw_payload={"incidentCount": 12},
        events=raw_ev_list,
    )
    rule = SimpleNamespace(
        id="r-uuid",
        rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        name="Website access policy violation: Same Source and Destination",
        event_type="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        severity="MEDIUM",
        description="Detects website access policy violations",
        pattern_logic="Event Type IN Group@PH_SYS_EVENT_DenyWebTraffic",
        raw_rule_text="",
        current_version_number=1,
        source_type="AUTHORITATIVE_XML",
        parse_status="PARSED",
        dependency_status="UNRESOLVED",
        remediation="",
    )

    base_comp = asyncio.run(
        UniversalPromptEngine.compose_prompt(
            mode="MODE_B",
            incident=inc,
            rule=rule,
            contract=dyn,
            fortisiem_incident_id="22284",
            candidate_profile=None,
        )
    )
    cand_comp = asyncio.run(
        UniversalPromptEngine.compose_prompt(
            mode="MODE_B",
            incident=inc,
            rule=rule,
            contract=dyn,
            fortisiem_incident_id="22284",
            candidate_profile="AIS41-C1-CANDIDATE",
        )
    )
    assert base_comp["prompt_version"] == f"AIS32A_HYBRID_{PROMPT_ENGINE_VERSION}"
    assert cand_comp["prompt_version"] == f"AIS41_C1_HYBRID_{PROMPT_ENGINE_VERSION_C1}"
    assert "deterministic_event_summary" in cand_comp["budgeted_payload"]
    assert cand_comp["budgeted_payload"]["deterministic_event_summary"]["distinct_destination_ip_count"] == 12
    assert cand_comp["evidence_audit"]["deterministic_summary_included"] is True
    assert cand_comp["wire_token_audit"]["token_count"] <= 7424

    # Mandatory operational governance publication gates MUST remain unchanged & fail-closed
    pkg = cand_comp["intelligence_package"]
    gov = VerdictGovernanceEngine.govern(
        package=pkg,
        llm_response={"verdict": "FALSE_POSITIVE", "reason": "Blocked streaming category", "supporting_claims": []},
        evaluation_id="eval-22284-c1",
        model_identifier="Qwen/Qwen3-14B-AWQ",
        prompt_version=cand_comp["prompt_version"],
        enforce_approved_contract=False,
    )
    assert gov.governed_verdict.value in ("ANALYST_REVIEW", "NOT_ISSUED")


def test_ablation_discovered_grounding_and_mismatch_fixes():
    # 1. Negated malicious predicate ("no external malicious activity") must ground in candidate mode
    records_4317 = [
        _rec("EV-4317-E1-telemetry_host_ip", "4317", "E1", "TELEMETRY_OBSERVATION", "telemetry.host ip", "172.26.26.51"),
    ]
    norm_4317 = _make_norm_result("4317", records_4317)
    res_4317 = ModelClaimExtractor.extract_and_ground_claims(
        "4317",
        {
            "supporting_claims": [
                {
                    "claim_type": "TELEMETRY_OBSERVATION",
                    "field": "telemetry.host ip",
                    "asserted_value": "172.26.26.51",
                    "claim_text": "The host IP is valid and part of the internal network, indicating no external malicious activity.",
                    "evidence_ids": ["EV-4317-E1-telemetry_host_ip"],
                }
            ]
        },
        norm_4317,
        candidate_grounding=True,
    )
    assert res_4317.grounded_claims == 1

    # 2. Deterministic FACT-DIST-* matching + rejection of fabricated counts/keys
    records_8562 = [
        _rec("EV-8562-E1-network_source_ip", "8562", "E1", "NETWORK_CONNECTION", "network.source_ip", "172.25.27.98"),
    ]
    norm_8562 = _make_norm_result("8562", records_8562)
    det_facts = [
        VerifiedTechnicalFact(
            fact_id="FACT-DIST-DEST-IPS",
            fact_type="distinct_destination_ip_count",
            fact_value=72,
            unit="distinct_ips",
            evidence_references=["EV-8562-E1-network_source_ip"],
            derivation_method="count_distinct(destination_ip)",
        ),
        VerifiedTechnicalFact(
            fact_id="FACT-DIST-DEST-PORTS",
            fact_type="destination_port_distribution",
            fact_value={"443": 99, "53": 1},
            unit="events_by_port",
            evidence_references=["EV-8562-E1-network_source_ip"],
            derivation_method="value_counts(destination_port)",
        ),
        VerifiedTechnicalFact(
            fact_id="FACT-DIST-DEST-COUNTRIES",
            fact_type="destination_country_distribution",
            fact_value={"United States": 18},
            unit="events_by_country",
            evidence_references=["EV-8562-E1-network_source_ip"],
            derivation_method="value_counts(destination_country)",
        ),
    ]
    good_dist = ModelClaimExtractor.extract_and_ground_claims(
        "8562",
        {
            "supporting_claims": [
                {
                    "claim_type": "NETWORK_CONNECTION",
                    "field": "network.destination_ip",
                    "asserted_value": "72 distinct IPs",
                    "claim_text": "72 destinations",
                    "evidence_ids": ["EV-8562-E1"],
                },
                {
                    "claim_type": "NETWORK_CONNECTION",
                    "field": "network.destination_port",
                    "asserted_value": "443 (99), 53 (1)",
                    "claim_text": "Ports observed",
                    "evidence_ids": ["FACT-DIST-DEST-PORTS"],
                },
                {
                    "claim_type": "TELEMETRY_OBSERVATION",
                    "field": "destination_country_distribution",
                    "asserted_value": "United States",
                    "claim_text": "Destination US",
                    "evidence_ids": ["EV-8562-E1"],
                },
            ]
        },
        norm_8562,
        candidate_grounding=True,
        deterministic_facts=det_facts,
    )
    assert good_dist.grounded_claims == 3

    bad_dist = ModelClaimExtractor.extract_and_ground_claims(
        "8562",
        {
            "supporting_claims": [
                {
                    "claim_type": "NETWORK_CONNECTION",
                    "field": "network.destination_port",
                    "asserted_value": "443 (999), 22 (5)",
                    "claim_text": "Fabricated port counts",
                    "evidence_ids": ["FACT-DIST-DEST-PORTS"],
                }
            ]
        },
        norm_8562,
        candidate_grounding=True,
        deterministic_facts=det_facts,
    )
    assert bad_dist.grounded_claims == 0

    # 3. Rule-event mismatch FP acceptance (FID 109 tunnel-down event under logon rule)
    records_109 = [
        _rec("EV-109-E1-security_event_type", "109", "E1", "SECURITY_EVENT", "security.event_type", "FortiGate-ipsec-tunnel-down"),
    ]
    norm_109 = _make_norm_result("109", records_109)
    dyn_109, leg_109 = _make_contract("Logon_New_Country", "AUTHENTICATION_SECURITY")
    pref_109 = _make_preflight("109", norm_109)
    mo_109 = {
        "verdict": "FALSE_POSITIVE",
        "confidence": 85,
        "reason": "The event is a legitimate IPSec tunnel down event, not a logon event; the rule misfires.",
        "supporting_claims": [
            {
                "claim_type": "SECURITY_EVENT",
                "field": "security.event_type",
                "asserted_value": "FortiGate-ipsec-tunnel-down",
                "claim_text": "IPSec tunnel down event",
                "evidence_ids": ["EV-109-E1-security_event_type"],
            }
        ],
    }
    gr_109 = ModelClaimExtractor.extract_and_ground_claims("109", mo_109, norm_109, candidate_grounding=True)
    val_109 = ModularVerdictValidator.validate(
        incident_id="109",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=85.0,
        preflight=pref_109,
        claim_grounding=gr_109,
        normalization_result=norm_109,
        legacy_contract=leg_109,
        dynamic_contract=dyn_109,
        model_output=mo_109,
        candidate_profile="AIS41-C1-CANDIDATE",
    )
    assert val_109.final_verdict == "FALSE_POSITIVE"
    assert val_109.validation_status == "VALIDATED"
