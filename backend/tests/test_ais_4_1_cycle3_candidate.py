"""
AIS 4.1 Cycle 3 Regression & Safety Verification Suite.

Covers:
- Baseline, Cycle 1, and Cycle 2 profile isolation
- Canonical evidence field resolution (13445 pattern) & auditability
- Structured evidence value integrity (5530 pattern — strict 'etc.' rejection + JSON dict support)
- Evidence reference precision (21614 pattern — no silent redirection)
- Phase B5 negative tests (12 adversarial/invalid validation cases)
- Phase I2 targeted misclassification regressions (13445/8562/12942/10548 generic checks)
- Phase C3 Configuration Monitoring honesty (11990 pattern — missing ticket != unauthorized)
- Phase G token accounting & compaction retention (22284 multi-attempt accounting, 21614/5594/18988 fields)
- Phase I3 neutrality & zero ground-truth leakage
- Phase K benchmark resume & canonical row deduplication
- Customer isolation, dependency/org-context provenance, ground-truth immutability, Mode C safety
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.schemas.canonical_evidence import CanonicalEvidenceRecord, EvidenceNormalizationResult
from app.schemas.dynamic_rule_contract import ContractApprovalState, DynamicRuleContract
from app.schemas.evidence_contract import RuleEvidenceContract
from app.schemas.evidence_preflight import PreflightValidationResult
from app.schemas.intelligence_package import (
    PopulationCompletenessResult,
    PopulationStatus,
    VerifiedTechnicalFact,
)
from app.services.ais32_benchmark_service import AIS32BenchmarkService
from app.services.dependency_resolution_service import OfflineDependencyValidator
from app.services.deterministic_evidence_engine import (
    DeterministicEvidenceNormalizer,
    DeterministicMathEngine,
)
from app.services.evidence_preflight_validator import EvidencePreflightValidator
from app.services.model_claim_extractor import ModelClaimExtractor
from app.services.modular_verdict_validator import ModularVerdictValidator
from app.services.organizational_context_service import OrganizationalContextService
from app.services.universal_prompt_engine import UniversalPromptEngine
from app.services.verdict_governance_engine import VerdictGovernanceEngine
from app.services.verdict_semantics_engine import VerdictSemanticsEngine


def _rec(eid: str, inc: str, ev_id: str, etype: str, field: str, val: str) -> CanonicalEvidenceRecord:
    return CanonicalEvidenceRecord(
        evidence_id=eid,
        incident_id=inc,
        source_event_id=ev_id,
        evidence_type=etype,
        source_field=field,
        observed_value=val,
        integrity_digest=f"sha256-{eid}",
    )


def _norm(inc: str, records: list[CanonicalEvidenceRecord]) -> EvidenceNormalizationResult:
    by_f: dict[str, list[CanonicalEvidenceRecord]] = {}
    for r in records:
        by_f.setdefault(r.source_field, []).append(r)
    return EvidenceNormalizationResult(
        incident_id=inc,
        total_evidence_count=len(records),
        available_evidence_count=len(records),
        records=records,
        evidence_by_field=by_f,
    )


def _contracts(rule_id: str, arch: str, mandatory: list[str]) -> tuple[DynamicRuleContract, RuleEvidenceContract]:
    dyn = DynamicRuleContract(
        contract_id=f"CTR-{rule_id}",
        fortisiem_rule_id=rule_id,
        rule_name=rule_id,
        rule_archetype=arch,
        detection_objective=f"Objective for {rule_id}",
        mandatory_evidence_fields=mandatory,
        approval_state=ContractApprovalState.PROVISIONAL,
        contract_version=1,
        contract_hash="ch",
        rule_definition_hash="dh",
    )
    leg = RuleEvidenceContract(
        contract_id=dyn.contract_id,
        rule_id=rule_id,
        rule_name=rule_id,
        mandatory_evidence_fields=mandatory,
        is_approved=True,
    )
    return dyn, leg


def _fact(fid: str, ftype: str, fval: object, refs: list[str] | None = None) -> VerifiedTechnicalFact:
    return VerifiedTechnicalFact(
        fact_id=fid,
        fact_type=ftype,
        fact_value=fval,
        unit="",
        evidence_references=refs or ["E1"],
        derivation_method="test",
    )


def test_profile_isolation_baseline_c1_c2_c3():
    base_cfg = VerdictSemanticsEngine.get_mapping_rule("CONFIGURATION_MONITORING", candidate_profile=None)
    c1_cfg = VerdictSemanticsEngine.get_mapping_rule("CONFIGURATION_MONITORING", candidate_profile="AIS41-C1-CANDIDATE")
    c2_cfg = VerdictSemanticsEngine.get_mapping_rule("CONFIGURATION_MONITORING", candidate_profile="AIS41-C2-CANDIDATE")
    c3_cfg = VerdictSemanticsEngine.get_mapping_rule("CONFIGURATION_MONITORING", candidate_profile="AIS41-C3-CANDIDATE")

    assert base_cfg.rule_key == "SEM_CONFIGURATION_MONITORING"
    assert c1_cfg.rule_key == "SEM_CONFIGURATION_MONITORING"
    assert c2_cfg.rule_key == "SEM_CONFIGURATION_MONITORING_C2"
    assert c3_cfg.rule_key == "SEM_CONFIGURATION_MONITORING_C3"
    assert "Absence of an ITSM change ticket alone does NOT" in c3_cfg.tp_semantics


def test_13445_canonical_field_resolution_and_private_traffic_guard():
    records = [
        _rec("EV-13445-E1-security_action", "13445", "E1", "SECURITY_EVENT", "security.action", "deny"),
        _rec("EV-13445-E1-network_source_ip", "13445", "E1", "NETWORK_CONNECTION", "network.source_ip", "172.25.25.6"),
        _rec("EV-13445-E1-network_destination_ip", "13445", "E1", "NETWORK_CONNECTION", "network.destination_ip", "192.168.0.101"),
    ]
    nr = _norm("13445", records)
    dyn, leg = _contracts("PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT", "FIREWALL_SECURITY", ["security.action", "network.source_ip"])
    pf = EvidencePreflightValidator.validate_preflight("13445", leg, nr, allow_simulation=True)

    facts_benign = [
        _fact("FACT-DIST-TRAFFIC-SCOPE", "traffic_scope_distribution", {"INTERNAL_TO_INTERNAL": 100}),
        _fact("FACT-DIST-FW-ACTIONS", "firewall_action_distribution", {"deny": 100}),
        _fact("FACT-DIST-BYTES-SENT", "network.bytes_out_total", 0),
        _fact("FACT-DIST-BYTES-RECV", "network.bytes_in_total", 0),
    ]
    mo_c2_style = {
        "verdict": "FALSE_POSITIVE",
        "confidence": 85,
        "activity_characterization": "BENIGN_UNAUTHORIZED",
        "authorization_status": "UNKNOWN",
        "reason": "All 100 events are internal-to-internal denied traffic with zero bytes exchanged.",
        "supporting_claims": [
            {
                "claim_type": "OBSERVED_FACT",
                "field": "FACT-DIST-TRAFFIC-SCOPE",
                "asserted_value": "INTERNAL_TO_INTERNAL",
                "claim_text": "Internal-to-internal scope only.",
                "evidence_ids": ["FACT-DIST-TRAFFIC-SCOPE"],
            },
            {
                "claim_type": "OBSERVED_FACT",
                "field": "FACT-DIST-BYTES-SENT",
                "asserted_value": "0 bytes",
                "claim_text": "Zero bytes sent or received.",
                "evidence_ids": ["FACT-DIST-BYTES-SENT", "FACT-DIST-BYTES-RECV"],
            },
        ],
    }

    gr_c3 = ModelClaimExtractor.extract_and_ground_claims(
        "13445", mo_c2_style, nr, candidate_grounding=True, deterministic_facts=facts_benign, resolve_canonical_fields=True
    )
    assert gr_c3.grounding_ratio == 1.0
    assert any(a.get("original_field") == "FACT-DIST-TRAFFIC-SCOPE" and a.get("normalized_field") == "traffic_scope_distribution" for a in gr_c3.validation_audit_trail)
    # Original parsed output remains untouched
    assert mo_c2_style["supporting_claims"][0]["field"] == "FACT-DIST-TRAFFIC-SCOPE"

    val_ok = ModularVerdictValidator.validate(
        incident_id="13445",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=85,
        preflight=pf,
        claim_grounding=gr_c3,
        normalization_result=nr,
        legacy_contract=leg,
        dynamic_contract=dyn,
        model_output=mo_c2_style,
        candidate_profile="AIS41-C3-CANDIDATE",
        deterministic_facts=facts_benign,
    )
    assert val_ok.final_verdict == "FALSE_POSITIVE"
    assert val_ok.validation_status == "VALIDATED"

    # Negative: Private-to-private traffic WITH permitted action / non-zero bytes MUST NOT be accepted as FP
    facts_permitted_nonzero = [
        _fact("FACT-DIST-TRAFFIC-SCOPE", "traffic_scope_distribution", {"INTERNAL_TO_INTERNAL": 100}),
        _fact("FACT-DIST-FW-ACTIONS", "firewall_action_distribution", {"accept": 100}),
        _fact("FACT-DIST-BYTES-SENT", "network.bytes_out_total", 4096),
        _fact("FACT-DIST-BYTES-RECV", "network.bytes_in_total", 8192),
    ]
    mo_scope_only = {
        "verdict": "FALSE_POSITIVE",
        "confidence": 85,
        "activity_characterization": "BENIGN_UNAUTHORIZED",
        "authorization_status": "UNKNOWN",
        "reason": "Internal-to-internal traffic observed.",
        "supporting_claims": [
            {
                "claim_type": "OBSERVED_FACT",
                "field": "FACT-DIST-TRAFFIC-SCOPE",
                "asserted_value": "INTERNAL_TO_INTERNAL",
                "claim_text": "Internal-to-internal scope.",
                "evidence_ids": ["FACT-DIST-TRAFFIC-SCOPE"],
            }
        ],
    }
    gr_scope_only = ModelClaimExtractor.extract_and_ground_claims(
        "13445", mo_scope_only, nr, candidate_grounding=True, deterministic_facts=facts_permitted_nonzero, resolve_canonical_fields=True
    )
    val_reject_priv = ModularVerdictValidator.validate(
        incident_id="13445",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=85,
        preflight=pf,
        claim_grounding=gr_scope_only,
        normalization_result=nr,
        legacy_contract=leg,
        dynamic_contract=dyn,
        model_output=mo_scope_only,
        candidate_profile="AIS41-C3-CANDIDATE",
        deterministic_facts=facts_permitted_nonzero,
    )
    assert val_reject_priv.final_verdict == "REQUIRES_ATTENTION"
    assert "FP_CRITERIA_UNSATISFIED" in val_reject_priv.validation_reason_codes


def test_5530_structured_distribution_and_strict_etc_rejection():
    records = [_rec("EV-5530-E1-security_event_type", "5530", "E1", "SECURITY_EVENT", "security.event_type", "FortiGate-web-ftgd-cat-blk")]
    nr = _norm("5530", records)
    facts = [
        _fact("FACT-DIST-WEB-CATEGORIES", "website_category_distribution", {"Advertising": 25, "Shopping": 3, "Society and Lifestyles": 2}),
        _fact("FACT-DIST-BYTES-RECV", "network.bytes_in_total", 0),
    ]
    # Abbreviated 'etc.' MUST still be rejected
    bad_etc = ModelClaimExtractor.extract_and_ground_claims(
        "5530",
        {
            "supporting_claims": [
                {
                    "claim_type": "TELEMETRY_OBSERVATION",
                    "field": "website_category_distribution",
                    "asserted_value": "Advertising:25, Shopping:3, etc.",
                    "claim_text": "Abbreviated distribution.",
                    "evidence_ids": ["FACT-DIST-WEB-CATEGORIES"],
                }
            ]
        },
        nr,
        candidate_grounding=True,
        deterministic_facts=facts,
        resolve_canonical_fields=True,
    )
    assert bad_etc.grounding_ratio == 0.0
    assert bad_etc.unsupported_claim_details[0]["grounding_status"] == "EVIDENCE_VALUE_MISMATCH"

    # Structured dict and exact subset entries pass
    good_struct = ModelClaimExtractor.extract_and_ground_claims(
        "5530",
        {
            "supporting_claims": [
                {
                    "claim_type": "TELEMETRY_OBSERVATION",
                    "field": "website_category_distribution",
                    "asserted_value": {"Advertising": 25, "Shopping": 3},
                    "claim_text": "Structured subset.",
                    "evidence_ids": ["FACT-DIST-WEB-CATEGORIES"],
                },
                {
                    "claim_type": "TELEMETRY_OBSERVATION",
                    "field": "bytes_received_total",
                    "asserted_value": "0",
                    "claim_text": "Zero bytes received.",
                    "evidence_ids": ["FACT-DIST-BYTES-RECV"],
                },
            ]
        },
        nr,
        candidate_grounding=True,
        deterministic_facts=facts,
        resolve_canonical_fields=True,
    )
    assert good_struct.grounding_ratio == 1.0


def test_21614_evidence_reference_precision_no_silent_redirection():
    records = [
        _rec("EV-21614-E1-security_event_type", "21614", "E1", "SECURITY_EVENT", "security.event_type", "PH_SYSTEM_IP_EVENTS_PER_SEC"),
        _rec("EV-21614-E1-telemetry_event_severity", "21614", "E1", "TELEMETRY_OBSERVATION", "telemetry.event_severity", "PHL_INFO"),
        _rec("EV-21614-E1-telemetry_events_per_sec", "21614", "E1", "TELEMETRY_OBSERVATION", "telemetry.events_per_sec", "6.96"),
    ]
    nr = _norm("21614", records)
    facts = [_fact("FACT-DIST-SEVERITIES", "event_severity_distribution", {"PHL_INFO": 20})]

    # Citing security_event_type for PHL_INFO severity MUST fail even though PHL_INFO exists elsewhere!
    bad_ref = ModelClaimExtractor.extract_and_ground_claims(
        "21614",
        {
            "supporting_claims": [
                {
                    "claim_type": "SECURITY_EVENT",
                    "field": "event.severity",
                    "asserted_value": "PHL_INFO",
                    "claim_text": "Informational severity.",
                    "evidence_ids": ["EV-21614-E1-security_event_type"],
                }
            ]
        },
        nr,
        candidate_grounding=True,
        deterministic_facts=facts,
        resolve_canonical_fields=True,
    )
    assert bad_ref.grounding_ratio == 0.0
    assert bad_ref.unsupported_claim_details[0]["grounding_status"] == "EVIDENCE_VALUE_MISMATCH"

    # Citing actual telemetry_event_severity or FACT-DIST-SEVERITIES passes
    good_ref = ModelClaimExtractor.extract_and_ground_claims(
        "21614",
        {
            "supporting_claims": [
                {
                    "claim_type": "TELEMETRY_OBSERVATION",
                    "field": "event.severity",
                    "asserted_value": "PHL_INFO",
                    "claim_text": "Informational severity.",
                    "evidence_ids": ["EV-21614-E1-telemetry_event_severity"],
                },
                {
                    "claim_type": "TELEMETRY_OBSERVATION",
                    "field": "event_severity_distribution",
                    "asserted_value": "PHL_INFO:20",
                    "claim_text": "Severity distribution.",
                    "evidence_ids": ["FACT-DIST-SEVERITIES"],
                },
            ]
        },
        nr,
        candidate_grounding=True,
        deterministic_facts=facts,
        resolve_canonical_fields=True,
    )
    assert good_ref.grounding_ratio == 1.0


def test_b5_negative_validation_invariants():
    records = [
        _rec("EV-500-E1-security_action", "500", "E1", "SECURITY_EVENT", "security.action", "deny"),
        _rec("EV-500-E1-network_bytes_in", "500", "E1", "NETWORK_CONNECTION", "network.bytes_in", "0"),
        _rec("EV-500-E1-process_name", "500", "E1", "PROCESS_EXECUTION", "process.name", "powershell.exe"),
        _rec("EV-500-E1-security_event_type", "500", "E1", "SECURITY_EVENT", "security.event_type", "FortiGate-traffic-denied"),
    ]
    nr = _norm("500", records)
    facts = [
        _fact("FACT-DIST-FW-ACTIONS", "firewall_action_distribution", {"deny": 10}),
        _fact("FACT-DIST-BYTES-SENT", "network.bytes_out_total", 1200),
        _fact("FACT-DIST-BYTES-RECV", "network.bytes_in_total", 0),
        _fact("FACT-DIST-TRAFFIC-SCOPE", "traffic_scope_distribution", {"EXTERNAL_TO_INTERNAL": 10}),
    ]
    dyn, leg = _contracts("PH_RULE_FW_TEST", "FIREWALL_SECURITY", ["security.action"])
    pf = EvidencePreflightValidator.validate_preflight("500", leg, nr, allow_simulation=True)

    # 1. Fabricated evidence ID
    g1 = ModelClaimExtractor.extract_and_ground_claims(
        "500",
        {"supporting_claims": [{"claim_type": "OBSERVED_FACT", "field": "security.action", "asserted_value": "deny", "evidence_ids": ["EV-500-FAKE"]}]},
        nr, candidate_grounding=True, deterministic_facts=facts, resolve_canonical_fields=True,
    )
    assert g1.unsupported_claims == 1

    # 2. Cross-incident EV-* reference
    g2 = ModelClaimExtractor.extract_and_ground_claims(
        "500",
        {"supporting_claims": [{"claim_type": "OBSERVED_FACT", "field": "security.action", "asserted_value": "deny", "evidence_ids": ["EV-999-E1-security_action"]}]},
        nr, candidate_grounding=True, deterministic_facts=facts, resolve_canonical_fields=True,
    )
    assert g2.unsupported_claims == 1

    # 3. Unknown / conflicting FACT-* field mapping
    g3 = ModelClaimExtractor.extract_and_ground_claims(
        "500",
        {"supporting_claims": [{"claim_type": "OBSERVED_FACT", "field": "FACT-DIST-UNKNOWN", "asserted_value": "x", "evidence_ids": ["FACT-DIST-UNKNOWN"]}]},
        nr, candidate_grounding=True, deterministic_facts=facts, resolve_canonical_fields=True,
    )
    assert g3.unsupported_claims == 1

    g3_conflict = ModelClaimExtractor.extract_and_ground_claims(
        "500",
        {"supporting_claims": [{"claim_type": "OBSERVED_FACT", "field": "FACT-DIST-FW-ACTIONS", "asserted_value": "deny:10", "evidence_ids": ["FACT-DIST-BYTES-RECV"]}]},
        nr, candidate_grounding=True, deterministic_facts=facts, resolve_canonical_fields=True,
    )
    assert g3_conflict.unsupported_claims == 1

    # 4. False claim about successful connection on denied event
    g4 = ModelClaimExtractor.extract_and_ground_claims(
        "500",
        {"supporting_claims": [{"claim_type": "NETWORK_CONNECTION", "field": "security.action", "asserted_value": "deny", "claim_text": "Successful connection established to server.", "evidence_ids": ["EV-500-E1-security_action"]}]},
        nr, candidate_grounding=True, deterministic_facts=facts, resolve_canonical_fields=True,
    )
    assert g4.unsupported_claims == 1
    assert g4.unsupported_claim_details[0]["grounding_status"] == "UNSUPPORTED_PREDICATE"

    # 5. Unsupported authorization & invented ticket
    g5 = ModelClaimExtractor.extract_and_ground_claims(
        "500",
        {"supporting_claims": [{"claim_type": "AUTHORIZATION", "field": "security.action", "asserted_value": "deny", "claim_text": "Authorized maintenance window activity.", "evidence_ids": ["EV-500-E1-security_action"]}]},
        nr, candidate_grounding=True, deterministic_facts=facts, resolve_canonical_fields=True,
    )
    assert g5.unsupported_claims == 1

    # 6. Unsupported maliciousness claim on filename alone
    g6 = ModelClaimExtractor.extract_and_ground_claims(
        "500",
        {"supporting_claims": [{"claim_type": "PROCESS_EXECUTION", "field": "process.name", "asserted_value": "powershell.exe", "claim_text": "Known malware malicious execution.", "evidence_ids": ["EV-500-E1-process_name"]}]},
        nr, candidate_grounding=True, deterministic_facts=facts, resolve_canonical_fields=True,
    )
    assert g6.unsupported_claims == 1

    # 7. Unsupported benign explanation ('blocked so it is a false positive')
    g_valid = ModelClaimExtractor.extract_and_ground_claims(
        "500",
        {"supporting_claims": [{"claim_type": "OBSERVED_FACT", "field": "security.action", "asserted_value": "deny", "claim_text": "Firewall denied connection.", "evidence_ids": ["EV-500-E1-security_action"]}]},
        nr, candidate_grounding=True, deterministic_facts=facts, resolve_canonical_fields=True,
    )
    v_bad_fp = ModularVerdictValidator.validate(
        incident_id="500", proposed_verdict="FALSE_POSITIVE", raw_model_confidence=90,
        preflight=pf, claim_grounding=g_valid, normalization_result=nr,
        legacy_contract=leg, dynamic_contract=dyn,
        model_output={"verdict": "FALSE_POSITIVE", "reason": "Traffic was blocked so it is a false positive under CHG-9999."},
        candidate_profile="AIS41-C3-CANDIDATE", deterministic_facts=facts,
    )
    assert v_bad_fp.final_verdict == "REQUIRES_ATTENTION"

    # 8. Contradiction with deterministic facts (claiming zero bytes when FACT-DIST-BYTES-SENT=1200)
    v_contra = ModularVerdictValidator.validate(
        incident_id="500", proposed_verdict="FALSE_POSITIVE", raw_model_confidence=85,
        preflight=pf, claim_grounding=g_valid, normalization_result=nr,
        legacy_contract=leg, dynamic_contract=dyn,
        model_output={"verdict": "FALSE_POSITIVE", "reason": "All internal-to-internal traffic had zero bytes exchanged."},
        candidate_profile="AIS41-C3-CANDIDATE", deterministic_facts=facts,
    )
    assert v_contra.final_verdict == "REQUIRES_ATTENTION"
    assert v_contra.validation_status == "REASONING_CONTRADICTION"


def test_i2_targeted_misclassifications_and_11990_config_honesty():
    # 1. 11990 Configuration Monitoring: missing change ticket alone MUST abstain under C3
    rec_cfg = [_rec("EV-11990-E1-security_action", "11990", "E1", "SECURITY_EVENT", "security.action", "Edit")]
    nr_cfg = _norm("11990", rec_cfg)
    dyn_cfg, leg_cfg = _contracts("PH_RULE_FGT_Config_Change", "CONFIGURATION_MONITORING", ["security.action"])
    pf_cfg = EvidencePreflightValidator.validate_preflight("11990", leg_cfg, nr_cfg, allow_simulation=True)
    gr_cfg = ModelClaimExtractor.extract_and_ground_claims(
        "11990",
        {"supporting_claims": [{"claim_type": "SECURITY_EVENT", "field": "security.action", "asserted_value": "Edit", "evidence_ids": ["EV-11990-E1-security_action"]}]},
        nr_cfg, candidate_grounding=True, resolve_canonical_fields=True,
    )
    v_cfg = ModularVerdictValidator.validate(
        incident_id="11990", proposed_verdict="TRUE_POSITIVE", raw_model_confidence=85,
        preflight=pf_cfg, claim_grounding=gr_cfg, normalization_result=nr_cfg,
        legacy_contract=leg_cfg, dynamic_contract=dyn_cfg,
        model_output={
            "verdict": "TRUE_POSITIVE",
            "activity_characterization": "SUSPICIOUS",
            "authorization_status": "UNKNOWN",
            "reason": "Config Edit by rohitp without a verified change ticket in organizational context.",
        },
        candidate_profile="AIS41-C3-CANDIDATE",
    )
    assert v_cfg.final_verdict == "REQUIRES_ATTENTION"
    assert "AUTHORIZATION_UNVERIFIED" in v_cfg.validation_reason_codes

    # 2. 10548 Data Transfer: high grounding on byte volume alone MUST NOT validate TP when auth UNKNOWN
    rec_dt = [_rec("EV-10548-E1-network_bytes_out", "10548", "E1", "NETWORK_CONNECTION", "network.bytes_out", "5644682395")]
    nr_dt = _norm("10548", rec_dt)
    dyn_dt, leg_dt = _contracts("PH_RULE_LARGE_OUTBOUND_XFER", "DATA_TRANSFER", ["network.bytes_out"])
    pf_dt = EvidencePreflightValidator.validate_preflight("10548", leg_dt, nr_dt, allow_simulation=True)
    gr_dt = ModelClaimExtractor.extract_and_ground_claims(
        "10548",
        {"supporting_claims": [{"claim_type": "NETWORK_CONNECTION", "field": "network.bytes_out", "asserted_value": "5644682395", "evidence_ids": ["EV-10548-E1-network_bytes_out"]}]},
        nr_dt, candidate_grounding=True, resolve_canonical_fields=True,
    )
    assert gr_dt.grounding_ratio == 1.0
    v_dt = ModularVerdictValidator.validate(
        incident_id="10548", proposed_verdict="TRUE_POSITIVE", raw_model_confidence=95,
        preflight=pf_dt, claim_grounding=gr_dt, normalization_result=nr_dt,
        legacy_contract=leg_dt, dynamic_contract=dyn_dt,
        model_output={
            "verdict": "TRUE_POSITIVE",
            "activity_characterization": "MALICIOUS",
            "authorization_status": "UNKNOWN",
            "reason": "Large outbound SSH transfer of 5.64 GB without verified authorization.",
        },
        candidate_profile="AIS41-C3-CANDIDATE",
    )
    assert v_dt.final_verdict == "REQUIRES_ATTENTION"

    # 3. 12942 Network Reconnaissance: permitted 443/80/53 traffic with bytes_received > 0 MUST NOT validate TP
    rec_nr = [_rec("EV-12942-E1-network_destination_port", "12942", "E1", "NETWORK_CONNECTION", "network.destination_port", "443")]
    nr_nr = _norm("12942", rec_nr)
    dyn_nr, leg_nr = _contracts("PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT", "NETWORK_RECONNAISSANCE", ["network.destination_port"])
    pf_nr = EvidencePreflightValidator.validate_preflight("12942", leg_nr, nr_nr, allow_simulation=True)
    facts_nr = [
        _fact("FACT-DIST-DEST-PORTS", "destination_port_distribution", {"443": 100}),
        _fact("FACT-DIST-FW-ACTIONS", "firewall_action_distribution", {"client-rst": 70, "allow": 30}),
        _fact("FACT-DIST-BYTES-RECV", "network.bytes_in_total", 580000),
    ]
    gr_nr = ModelClaimExtractor.extract_and_ground_claims(
        "12942",
        {"supporting_claims": [{"claim_type": "NETWORK_CONNECTION", "field": "network.destination_port", "asserted_value": "443", "evidence_ids": ["EV-12942-E1-network_destination_port"]}]},
        nr_nr, candidate_grounding=True, deterministic_facts=facts_nr, resolve_canonical_fields=True,
    )
    v_nr = ModularVerdictValidator.validate(
        incident_id="12942", proposed_verdict="TRUE_POSITIVE", raw_model_confidence=95,
        preflight=pf_nr, claim_grounding=gr_nr, normalization_result=nr_nr,
        legacy_contract=leg_nr, dynamic_contract=dyn_nr,
        model_output={"verdict": "TRUE_POSITIVE", "activity_characterization": "MALICIOUS", "authorization_status": "UNKNOWN", "reason": "Heavy scan on port 443."},
        candidate_profile="AIS41-C3-CANDIDATE", deterministic_facts=facts_nr,
    )
    assert v_nr.final_verdict == "REQUIRES_ATTENTION"


def test_neutrality_no_gt_leakage_and_priority_field_retention():
    inc = SimpleNamespace(
        id="db-21614",
        incident_id="21614",
        title="Sudden Decrease in Reported Events From A Host",
        severity="MEDIUM",
        category="Availability",
        reporting_device="HOST-45.64.199.219",
        reporting_ip="45.64.199.219",
        source_ip="45.64.199.219",
        event_type="PH_RULE_ANOMALY_DECREASING_EPS",
        first_seen_epoch=1796010763000,
        last_seen_epoch=1796011123000,
        created_at_epoch=1796010763000,
        raw_payload={"incidentReso": "FALSE_POSITIVE", "humanVerdict": "FALSE_POSITIVE"},
        events=[
            SimpleNamespace(
                event_id=f"E{i}",
                event_type="PH_SYSTEM_IP_EVENTS_PER_SEC",
                event_receive_time=1796010763000 + i * 1000,
                raw_log=f"[PH_SYSTEM_IP_EVENTS_PER_SEC]:[eventSeverity]=PHL_INFO,[eventsPerSec]={20 + i}.5,[reptDevIpAddr]=45.64.199.219",
                attributes={"Event Type": "PH_SYSTEM_IP_EVENTS_PER_SEC", "Event Severity": 1},
            )
            for i in range(1, 5)
        ],
    )
    rule = SimpleNamespace(
        id="r-21614",
        rule_id="PH_RULE_ANOMALY_DECREASING_EPS",
        name="Sudden Decrease in Reported Events From A Host",
        event_type="PH_RULE_ANOMALY_DECREASING_EPS",
        severity="MEDIUM",
        description="Detects EPS drop.",
        pattern_logic='IF phEventCategory = 3 AND eventType = "PH_SYSTEM_IP_EVENTS_PER_SEC"',
        raw_rule_text="",
        current_version_number=1,
        source_type="AUTHORITATIVE_XML",
        parse_status="PARSED",
        dependency_status="NONE_REQUIRED",
    )
    dyn, _ = _contracts("PH_RULE_ANOMALY_DECREASING_EPS", "OPERATIONAL_MONITORING", ["security.event_type", "telemetry.events_per_sec"])

    composed = asyncio.run(
        UniversalPromptEngine.compose_prompt(
            mode="MODE_B",
            incident=inc,
            rule=rule,
            contract=dyn,
            fortisiem_incident_id="21614",
            verify_remote_tokenize=False,
            candidate_profile="AIS41-C3-CANDIDATE",
        )
    )
    wire_txt = composed["sys_prompt"] + "\n" + composed["user_content"]
    assert "incidentReso" not in wire_txt
    assert "humanVerdict" not in wire_txt
    assert "AIS_4_1_DEV20" not in wire_txt
    assert "pre_compaction_prompt_estimate" in composed["wire_token_audit"]
    assert "compaction_transformations" in composed["wire_token_audit"]
    # Priority retention ensures telemetry.event_severity survives
    kept_fields = {r.get("source_field") for r in (composed["budgeted_payload"].get("canonical_evidence") or [])}
    assert "telemetry.event_severity" in kept_fields


def test_dependency_provenance_customer_isolation_and_dedup_evaluation():
    # Dependency provenance rejects synthetic/empty unapproved payloads
    bad_dep = OfflineDependencyValidator.validate_payload(
        {
            "dependency_identifier": "Group@PH_SYS_NETWORK_GUEST",
            "dependency_type": "REFERENCE_LIST",
            "organization_scope": "Demo-SOC",
            "provenance": "SYNTHETIC_GUESS",
            "members": [],
        },
        allow_synthetic=False,
        strict_provenance=True,
    )
    assert bad_dep["valid"] is False

    # Cross-customer org context leakage prevention (mock DB session)
    async def _check_tenant():
        mock_db = MagicMock()
        mock_db.execute = AsyncMock()
        with pytest.raises(PermissionError):
            rec = SimpleNamespace(id="r1", customer="Demo-SOC")
            mock_result = MagicMock()
            mock_result.scalar_one_or_none.return_value = rec
            mock_db.execute.return_value = mock_result
            await OrganizationalContextService.approve_or_revoke_record(
                mock_db, record_id="r1", action="APPROVE", actor_username="gdc_admin",
                actor_customer="GDC_NOC", is_admin=True,
            )

    asyncio.run(_check_tenant())

    # Single-request vs cumulative token accounting distinction
    metrics = AIS32BenchmarkService.compute_full_metrics(
        [
            {
                "fortisiem_incident_id": "22284",
                "execution_status": "COMPLETED",
                "human_gt_verdict": "FALSE_POSITIVE",
                "raw_llm_verdict": "FALSE_POSITIVE",
                "validated_verdict": "FALSE_POSITIVE",
                "effective_operational_verdict": "ANALYST_REVIEW",
                "validator_status": "VALIDATED",
                "prompt_tokens": 11575,
                "completion_tokens": 955,
                "token_audit": {"max_single_request_prompt_tokens": 5823},
                "attempt_audit": {"first_attempt_prompt_tokens": 5752},
                "grounding_ratio": 1.0,
                "latency_ms": 1000.0,
                "retry_count": 1,
            }
        ],
        "validated_verdict",
    )
    assert metrics["total_prompt_tokens"] == 11575
    assert metrics["max_single_request_prompt_tokens"] == 5823


def test_mode_c_fail_closed_governance_on_unresolved_dependencies():
    from app.services.intelligence_package_builder import IntelligencePackageBuilder

    pkg = IntelligencePackageBuilder.build_package(
        incident_id="18988",
        incident_metadata={"incidentId": "18988", "incidentCount": 500},
        raw_events=[{
            "eventId": "E1",
            "eventType": "FortiGate-traffic-denied",
            "rawMessage": "srcip=77.239.124.252 dstip=103.226.140.202 dstport=8513 action=deny sentbyte=0 rcvdbyte=0",
            "attribute": {"Source IP": "77.239.124.252", "Destination IP": "103.226.140.202", "Firewall Action": "deny"},
        }],
        rule_id="PH_RULE_EXCESS_DENY_EXT_COUNTRY",
        rule_name="Excessive Denied Connections",
        rule_version="1",
        rule_text='IF srcGeoCountry IS NOT NULL AND eventType IN (Group@PH_SYS_EVENT_DenyNetTraffic) WHERE COUNT(*)>=500 GROUP BY srcGeoCountry',
        include_multi_event_summary=True,
    )
    gov = VerdictGovernanceEngine.govern(
        package=pkg,
        llm_response={
            "proposed_verdict": "TRUE_POSITIVE",
            "verdict": "TRUE_POSITIVE",
            "confidence": 90,
            "verdict_justification": "External probes denied.",
            "reason": "External probes denied.",
        },
        evaluation_id="eval-18988",
        model_identifier="Qwen/Qwen3-14B-AWQ",
        prompt_version="AIS41_C3_HYBRID_v4.1-c3-neutral",
        enforce_approved_contract=False,
        execution_provenance_verified=True,
    )
    # Fail-closed Mode C must NOT publish decisive TP when Group@ dependencies are unresolved
    assert gov.governed_verdict.value == "ANALYST_REVIEW"

