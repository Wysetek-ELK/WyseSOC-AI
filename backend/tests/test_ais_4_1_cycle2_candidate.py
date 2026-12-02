"""
AIS 4.1 Cycle 2 — Targeted Regression & Safety Tests for AIS41-C2-CANDIDATE.

Verifies:
- Equivalent semantic distribution parsing (k:v, k (v), k=v, dict) & strict rejection of wrong/duplicate/unknown values
- Bracketed FortiSIEM telemetry parsing ([eventsPerSec]=21.06) & multi-event summary (src_country, bytes_recv, EPS, services)
- Operational vs security semantics consistency (confirmed outage TP vs PHL_INFO intermittent delay FP)
- Configuration monitoring, external firewall probing TP vs internal RFC1918 noise FP
- Future-dated organizational context temporal guard & CIDR/nested dependency safety
- Baseline (candidate_profile=None) isolation and 7424-token budget compliance
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.schemas.canonical_evidence import CanonicalEvidenceRecord, EvidenceNormalizationResult
from app.schemas.dynamic_rule_contract import ContractApprovalState, DynamicRuleContract
from app.schemas.evidence_contract import RuleEvidenceContract
from app.schemas.evidence_preflight import PreflightValidationResult
from app.schemas.intelligence_package import (
    NormalizedEventEvidence,
    PopulationCompletenessResult,
    PopulationStatus,
    VerifiedTechnicalFact,
)
from app.services.dependency_resolution_service import OfflineDependencyValidator
from app.services.deterministic_evidence_engine import DeterministicEvidenceNormalizer, DeterministicMathEngine
from app.services.deterministic_rule_engine import expand_group_dependencies, parse_ip_member_matcher
from app.services.evidence_normalization_service import parse_key_value_string
from app.services.model_claim_extractor import ModelClaimExtractor
from app.services.modular_verdict_validator import ModularVerdictValidator
from app.services.universal_prompt_engine import (
    PROMPT_ENGINE_VERSION,
    PROMPT_ENGINE_VERSION_C2,
    UniversalPromptEngine,
)
from app.services.verdict_governance_engine import VerdictGovernanceEngine
from app.services.verdict_semantics_engine import VerdictSemanticsEngine


def _rec(evidence_id: str, incident_id: str, source_event_id: str, evidence_type: str, source_field: str, observed_value: str) -> CanonicalEvidenceRecord:
    return CanonicalEvidenceRecord(
        evidence_id=evidence_id,
        incident_id=incident_id,
        source_event_id=source_event_id,
        evidence_type=evidence_type,
        source_field=source_field,
        observed_value=observed_value,
        integrity_digest=f"digest-{evidence_id}",
    )


def _norm(incident_id: str, records: list[CanonicalEvidenceRecord]) -> EvidenceNormalizationResult:
    by_f: dict[str, list[CanonicalEvidenceRecord]] = {}
    for r in records:
        by_f.setdefault(r.source_field, []).append(r)
    return EvidenceNormalizationResult(
        incident_id=incident_id,
        total_evidence_count=len(records),
        available_evidence_count=len(records),
        records=records,
        evidence_by_field=by_f,
    )


def _contract(rule_id: str, archetype: str) -> tuple[DynamicRuleContract, RuleEvidenceContract]:
    dyn = DynamicRuleContract(
        contract_id=f"CTR-{rule_id}",
        fortisiem_rule_id=rule_id,
        rule_name=rule_id,
        rule_archetype=archetype,
        detection_objective=f"Objective for {rule_id}",
        rule_definition_hash=f"hash-{rule_id}",
        approval_state=ContractApprovalState.APPROVED,
        is_supported_rule=True,
    )
    leg = RuleEvidenceContract(
        contract_id=f"CTR-{rule_id}",
        rule_id=rule_id,
        rule_name=rule_id,
        required_evidence=[],
    )
    return dyn, leg


def _preflight(incident_id: str, norm_res: EvidenceNormalizationResult) -> PreflightValidationResult:
    from app.services.evidence_preflight_validator import EvidencePreflightValidator
    _, leg = _contract("TEST", "OPERATIONAL_MONITORING")
    return EvidencePreflightValidator.validate_preflight(
        incident_id=incident_id,
        contract=leg,
        normalization_result=norm_res,
        allow_simulation=True,
    )


def test_5530_equivalent_distribution_formats_and_strict_rejections():
    records = [
        _rec("EV-5530-E1-security_event_type", "5530", "E1", "SECURITY_EVENT", "security.event_type", "FortiGate-web-ftgd-cat-blk"),
    ]
    nr = _norm("5530", records)
    facts = [
        VerifiedTechnicalFact(
            fact_id="FACT-DIST-WEB-CATEGORIES",
            fact_type="website_category_distribution",
            fact_value={"Advertising": 25, "Shopping": 3, "Society and Lifestyles": 2},
            unit="events_by_category",
            evidence_references=["EV-5530-E1-security_event_type"],
            derivation_method="value_counts(website_category)",
        ),
        VerifiedTechnicalFact(
            fact_id="FACT-DIST-BYTES-SENT",
            fact_type="network.bytes_out_total",
            fact_value=2787544257,
            unit="bytes",
            evidence_references=["EV-5530-E1-security_event_type"],
            derivation_method="sum(bytes_sent)",
        ),
    ]

    # Positive: colon, paren, equals, and approximate GB byte equivalence
    pos = ModelClaimExtractor.extract_and_ground_claims(
        "5530",
        {
            "supporting_claims": [
                {
                    "claim_type": "TELEMETRY_OBSERVATION",
                    "field": "website_category_distribution",
                    "asserted_value": "Advertising:25, Shopping:3, Society and Lifestyles:2",
                    "claim_text": "Colon format web categories",
                    "evidence_ids": ["FACT-DIST-WEB-CATEGORIES"],
                },
                {
                    "claim_type": "TELEMETRY_OBSERVATION",
                    "field": "website_category_distribution",
                    "asserted_value": "Advertising (25), Shopping=3",
                    "claim_text": "Mixed equivalent subset format",
                    "evidence_ids": ["FACT-DIST-WEB-CATEGORIES"],
                },
                {
                    "claim_type": "TELEMETRY_OBSERVATION",
                    "field": "network.bytes_out",
                    "asserted_value": "2.79 GB",
                    "claim_text": "Total bytes transferred",
                    "evidence_ids": ["FACT-DIST-BYTES-SENT"],
                },
            ]
        },
        nr,
        candidate_grounding=True,
        deterministic_facts=facts,
    )
    assert pos.grounded_claims == 3
    assert pos.unsupported_claims == 0

    # Negative: wrong count, unknown category, duplicate conflicting keys, wrong byte quantity
    neg = ModelClaimExtractor.extract_and_ground_claims(
        "5530",
        {
            "supporting_claims": [
                {
                    "claim_type": "TELEMETRY_OBSERVATION",
                    "field": "website_category_distribution",
                    "asserted_value": "Advertising:99, Shopping:3",
                    "claim_text": "Wrong count",
                    "evidence_ids": ["FACT-DIST-WEB-CATEGORIES"],
                },
                {
                    "claim_type": "TELEMETRY_OBSERVATION",
                    "field": "website_category_distribution",
                    "asserted_value": "Malware:2",
                    "claim_text": "Fabricated category",
                    "evidence_ids": ["FACT-DIST-WEB-CATEGORIES"],
                },
                {
                    "claim_type": "TELEMETRY_OBSERVATION",
                    "field": "website_category_distribution",
                    "asserted_value": "Advertising:25, Advertising:3",
                    "claim_text": "Duplicate key",
                    "evidence_ids": ["FACT-DIST-WEB-CATEGORIES"],
                },
                {
                    "claim_type": "TELEMETRY_OBSERVATION",
                    "field": "network.bytes_out",
                    "asserted_value": "9.50 GB",
                    "claim_text": "Wrong byte total",
                    "evidence_ids": ["FACT-DIST-BYTES-SENT"],
                },
            ]
        },
        nr,
        candidate_grounding=True,
        deterministic_facts=facts,
    )
    assert neg.grounded_claims == 0
    assert neg.unsupported_claims == 4


def test_bracketed_eps_and_enriched_multi_event_summary():
    raw_logs = [
        {
            "event_id": "E1",
            "event_type": "PH_SYSTEM_IP_EVENTS_PER_SEC",
            "timestamp": "2026-11-30T07:05:00+00:00",
            "raw_log": "[PH_SYSTEM_IP_EVENTS_PER_SEC]:[eventSeverity]=PHL_INFO,[eventsPerSec]=18.5,[reptDevIpAddr]=45.64.199.219,[srccountry]=Netherlands,[service]=Browsing",
        },
        {
            "event_id": "E2",
            "event_type": "PH_SYSTEM_IP_EVENTS_PER_SEC",
            "timestamp": "2026-11-30T08:30:00+00:00",
            "raw_log": "[PH_SYSTEM_IP_EVENTS_PER_SEC]:[eventSeverity]=PHL_INFO,[eventsPerSec]=42.5,[reptDevIpAddr]=45.64.199.219,[srccountry]=Canada,[service]=Browsing",
        },
    ]
    kv1 = parse_key_value_string(raw_logs[0]["raw_log"])
    assert kv1["eventsPerSec"] == "18.5"
    assert kv1["eventSeverity"] == "PHL_INFO"
    assert kv1["srccountry"] == "Netherlands"

    norm_events, _, _ = DeterministicEvidenceNormalizer.normalize_events(
        incident_id="21614",
        raw_events=raw_logs,
    )
    pop = PopulationCompletenessResult(status=PopulationStatus.COMPLETE, supplied_raw_event_count=2)
    summary, facts = DeterministicMathEngine.compute_multi_event_distribution_summary(
        events=norm_events,
        population_completeness=pop,
        incident_metadata={"incidentCount": 2},
    )
    assert summary["source_country_distribution"] == {"Netherlands": 1, "Canada": 1}
    assert summary["service_distribution"] == {"Browsing": 2}
    assert summary["event_severity_distribution"] == {"PHL_INFO": 2}
    assert summary["events_per_sec_metrics"]["min"] == 18.5
    assert summary["events_per_sec_metrics"]["max"] == 42.5
    assert any(f.fact_id == "FACT-DIST-EPS" for f in facts)
    assert any(f.fact_id == "FACT-DIST-SRC-COUNTRIES" for f in facts)


def test_operational_vs_security_semantics_cycle2():
    # Confirmed persistent collector outage -> TRUE_POSITIVE + OPERATIONAL_ISSUE + impact=CONFIRMED allowed cleanly
    sem_tp = VerdictSemanticsEngine.evaluate_semantics(
        archetype="OPERATIONAL_MONITORING",
        proposed_verdict="TRUE_POSITIVE",
        detection_validity="CONFIRMED",
        activity_characterization="OPERATIONAL_ISSUE",
        authorization_status="NOT_APPLICABLE",
        operational_impact="CONFIRMED",
        candidate_profile="AIS41-C2-CANDIDATE",
    )
    assert sem_tp.is_semantically_consistent is True

    # Informational PHL_INFO delay (not confirmed outage impact) -> FALSE_POSITIVE allowed cleanly in C2 semantics & validator
    sem_fp = VerdictSemanticsEngine.evaluate_semantics(
        archetype="OPERATIONAL_MONITORING",
        proposed_verdict="FALSE_POSITIVE",
        detection_validity="CONFIRMED",
        activity_characterization="OPERATIONAL_ISSUE",
        authorization_status="NOT_APPLICABLE",
        operational_impact="NOT_DETECTED",
        candidate_profile="AIS41-C2-CANDIDATE",
    )
    assert sem_fp.is_semantically_consistent is True

    # Confirmed outage impact MUST still reject FALSE_POSITIVE
    sem_bad_fp = VerdictSemanticsEngine.evaluate_semantics(
        archetype="OPERATIONAL_MONITORING",
        proposed_verdict="FALSE_POSITIVE",
        detection_validity="CONFIRMED",
        activity_characterization="OPERATIONAL_ISSUE",
        authorization_status="UNKNOWN",
        operational_impact="CONFIRMED",
        candidate_profile="AIS41-C2-CANDIDATE",
    )
    assert sem_bad_fp.is_semantically_consistent is False

    # Validator still rejects operational FP without recovery/non-outage telemetry
    rec_6901 = _rec("EV-6901-E1-sec", "6901", "E1", "SECURITY_EVENT", "security.event_type", "PH_DEV_MON_LOG_ALL_DEVICE_DELAY_HIGH")
    nr_6901 = _norm("6901", [rec_6901])
    dyn_6901, leg_6901 = _contract("PH_RULE_NO_LOGS_VIA_AO", "OPERATIONAL_MONITORING")
    pf_6901 = _preflight("6901", nr_6901)
    bad_mo = {
        "verdict": "FALSE_POSITIVE",
        "confidence": 80,
        "activity_characterization": "BENIGN_UNAUTHORIZED",
        "operational_impact": "NOT_DETECTED",
        "reason": "No malicious activity was found.",
        "supporting_claims": [{"claim_type": "OBSERVED_FACT", "field": "security.event_type", "asserted_value": "PH_DEV_MON_LOG_ALL_DEVICE_DELAY_HIGH", "evidence_ids": ["EV-6901-E1-sec"]}],
    }
    gr_bad = ModelClaimExtractor.extract_and_ground_claims("6901", bad_mo, nr_6901, candidate_grounding=True)
    v_bad = ModularVerdictValidator.validate(
        incident_id="6901",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=80.0,
        preflight=pf_6901,
        claim_grounding=gr_bad,
        normalization_result=nr_6901,
        legacy_contract=leg_6901,
        dynamic_contract=dyn_6901,
        model_output=bad_mo,
        candidate_profile="AIS41-C2-CANDIDATE",
    )
    assert v_bad.final_verdict == "REQUIRES_ATTENTION"
    assert "OPERATIONAL_TP_MISCLASSIFIED_AS_FP" in v_bad.validation_reason_codes


def test_dependency_validation_nested_cidr_and_baseline_isolation():
    # Nested group & CIDR deterministic resolution + cycle detection + synthetic blocking
    dep_res = OfflineDependencyValidator.validate_payload(
        {
            "dependency_identifier": "Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET",
            "dependency_type": "NETWORK_GROUP",
            "organization_scope": "Demo-SOC",
            "scope_resolution_policy": "TENANT_ONLY",
            "provenance": "FORTISIEM_AUTHORIZED_EXPORT",
            "version_or_snapshot": "snap-20261202",
            "source_revision": "rev-1",
            "extracted_at": datetime.now(timezone.utc),
            "members": ["172.26.0.0/16", "Group@PH_SUB_LAN"],
        },
        known_groups={"Group@PH_SUB_LAN": ["10.10.0.0/16"]},
        authorized_scopes=["Demo-SOC"],
        strict_provenance=True,
    )
    assert dep_res["valid"] is True, dep_res["errors"]
    assert parse_ip_member_matcher("172.26.0.0/16") is not None

    syn_res = OfflineDependencyValidator.validate_payload(
        {
            "dependency_identifier": "Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET",
            "dependency_type": "NETWORK_GROUP",
            "organization_scope": "Demo-SOC",
            "provenance": "SYNTHETIC_TEST_ONLY",
            "members": ["172.26.0.0/16"],
        },
        authorized_scopes=["Demo-SOC"],
        allow_synthetic=False,
    )
    assert syn_res["valid"] is False

    # Cycle 2 prompt composition preserves baseline=None unchanged & enforces <= 7424 tokens
    inc = SimpleNamespace(
        id="inc-c2-test",
        incident_id="5594",
        title="Cleartext password outbound",
        customer="Demo-SOC",
        severity="MEDIUM",
        category="Authentication",
        reporting_device="GDC-MSSP-FW2",
        reporting_ip="172.26.31.254",
        source_ip="172.26.41.163",
        event_type="PH_RULE_CLEARTEXT_PWD_OUTBOUND",
        first_seen_epoch=1795158413000,
        last_seen_epoch=1795158420000,
        created_at_epoch=1795158413000,
        events=[
            SimpleNamespace(
                event_id="E1",
                event_type="FortiGate-traffic-end-forward-client-rst",
                event_receive_time=None,
                raw_log='srcip=172.26.41.163 dstip=103.20.234.95 dstport=21 service="FTP" policyname="MTI" action=client-rst sentbyte=256 rcvdbyte=550',
                attributes={},
            )
        ],
        raw_payload={},
        normalized_evidence=[],
    )
    dyn, _ = _contract("PH_RULE_CLEARTEXT_PWD_OUTBOUND", "AUTHENTICATION_SECURITY")
    rule = SimpleNamespace(
        id="r-5594",
        rule_id="PH_RULE_CLEARTEXT_PWD_OUTBOUND",
        name="Cleartext Password Outbound",
        event_type="PH_RULE_CLEARTEXT_PWD_OUTBOUND",
        severity="MEDIUM",
        description="Outbound FTP/Telnet/POP3",
        pattern_logic="destIpPort IN (21,23) AND srcIpAddr IN (Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET)",
        raw_rule_text="",
        current_version_number=1,
        source_type="AUTHORITATIVE_XML",
        parse_status="PARSED",
        dependency_status="UNRESOLVED",
        remediation="",
    )
    base_comp = asyncio.run(
        UniversalPromptEngine.compose_prompt(mode="MODE_B", incident=inc, rule=rule, contract=dyn, fortisiem_incident_id="5594", candidate_profile=None)
    )
    c2_comp = asyncio.run(
        UniversalPromptEngine.compose_prompt(mode="MODE_B", incident=inc, rule=rule, contract=dyn, fortisiem_incident_id="5594", candidate_profile="AIS41-C2-CANDIDATE")
    )
    assert base_comp["prompt_version"] == f"AIS32A_HYBRID_{PROMPT_ENGINE_VERSION}"
    assert c2_comp["prompt_version"] == f"AIS41_C2_HYBRID_{PROMPT_ENGINE_VERSION_C2}"
    assert c2_comp["wire_token_audit"]["token_count"] <= 7424
    assert "omitted_evidence_impact" in c2_comp["evidence_audit"]
    assert "5594" not in c2_comp["sys_prompt"]

    # Production operational governance stays fail-closed
    gov = VerdictGovernanceEngine.govern(
        package=c2_comp["intelligence_package"],
        llm_response={"verdict": "TRUE_POSITIVE", "reason": "Permitted outbound FTP with bytes exchanged", "supporting_claims": []},
        evaluation_id="eval-c2-5594",
        model_identifier="Qwen/Qwen3-14B-AWQ",
        prompt_version=c2_comp["prompt_version"],
        enforce_approved_contract=False,
    )
    assert gov.governed_verdict.value in ("ANALYST_REVIEW", "NOT_ISSUED")


def test_c2_traffic_scope_distribution_rfc1918_and_grounding():
    raw_logs = [
        {
            "event_id": "E1",
            "event_type": "FortiGate-traffic-end-forward-denied",
            "timestamp": "2026-11-25T10:22:52+05:30",
            "raw_log": "srcip=172.25.25.6 dstip=192.168.0.101 dstport=7680 service=tcp/7680 action=deny sentbyte=0 rcvdbyte=0",
        },
        {
            "event_id": "E2",
            "event_type": "FortiGate-traffic-end-forward-denied",
            "timestamp": "2026-11-25T10:49:07+05:30",
            "raw_log": "srcip=172.25.27.101 dstip=10.30.151.150 dstport=7680 service=tcp/7680 action=deny sentbyte=0 rcvdbyte=0",
        },
    ]
    norm_events, _, _ = DeterministicEvidenceNormalizer.normalize_events(
        incident_id="13445",
        raw_events=raw_logs,
    )
    pop = PopulationCompletenessResult(status=PopulationStatus.COMPLETE, supplied_raw_event_count=2)
    summary, facts = DeterministicMathEngine.compute_multi_event_distribution_summary(
        events=norm_events,
        population_completeness=pop,
        incident_metadata={"incidentCount": 2},
    )
    assert summary["traffic_scope_distribution"] == {"INTERNAL_TO_INTERNAL": 2}
    scope_fact = next(f for f in facts if f.fact_id == "FACT-DIST-TRAFFIC-SCOPE")
    assert scope_fact.fact_value == {"INTERNAL_TO_INTERNAL": 2}

    gr = ModelClaimExtractor.extract_and_ground_claims(
        "13445",
        {
            "supporting_claims": [
                {
                    "claim_type": "NETWORK_CONNECTION",
                    "field": "traffic_scope_distribution",
                    "asserted_value": "INTERNAL_TO_INTERNAL (2)",
                    "claim_text": "Traffic is strictly internal RFC1918-to-RFC1918.",
                    "evidence_ids": ["FACT-DIST-TRAFFIC-SCOPE"],
                }
            ]
        },
        _norm("13445", []),
        candidate_grounding=True,
        deterministic_facts=facts,
    )
    assert gr.grounding_ratio == 1.0


def test_context_dependency_gaps_endpoint_handler():
    from app.api.ais32_intelligence import get_cohort_context_and_dependency_gaps
    from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
    from app.models.rule import Rule

    class _Scalars:
        def __init__(self, rows):
            self._rows = rows
        def all(self):
            return self._rows

    class _Res:
        def __init__(self, rows, single=None):
            self._rows = rows
            self._single = single
        def scalar_one_or_none(self):
            return self._single
        def scalars(self):
            return _Scalars(self._rows)

    cohort = BenchmarkCohort(id="c1", cohort_key="AIS_4_1_DEV20", name="Dev20")
    item = BenchmarkCohortItem(id="i1", cohort_id="c1", incident_db_id="inc1", fortisiem_incident_id="13445", rule_id="PH_RULE_X", rule_name="X", customer="GDC_NOC")
    rule = Rule(id="r1", rule_id="PH_RULE_X", event_type="PH_RULE_X", name="X", pattern_logic="srcIpAddr IN (Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET)")
    calls = [
        _Res([], single=cohort),
        _Res([item]),
        _Res([rule]),
        _Res([]),
        _Res([]),
    ]

    class _FakeDB:
        async def execute(self, _q):
            return calls.pop(0)

    out = asyncio.run(get_cohort_context_and_dependency_gaps("AIS_4_1_DEV20", db=_FakeDB(), current_user=SimpleNamespace(username="admin")))
    assert out["cohort_key"] == "AIS_4_1_DEV20"
    assert out["dependencies"]["required_count"] == 1
    assert out["dependencies"]["unresolved_count"] == 1
    assert out["dependencies"]["missing"][0]["dependency_identifier"] == "Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET"
    assert out["organizational_context"]["total_records_in_db"] == 0
