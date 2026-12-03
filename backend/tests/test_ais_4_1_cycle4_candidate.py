"""
AIS 4.1 Cycle 4 Regression, Connectivity, Metric Integrity & Evidence Optimization Suite.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.schemas.canonical_evidence import CanonicalEvidenceRecord, EvidenceNormalizationResult
from app.schemas.dynamic_rule_contract import ContractApprovalState, DynamicRuleContract
from app.schemas.evidence_contract import RuleEvidenceContract
from app.schemas.evidence_preflight import PreflightValidationResult
from app.schemas.ground_truth import RuleDefinitionView
from app.schemas.intelligence_package import VerifiedTechnicalFact
from app.services.ais32_benchmark_service import AIS32BenchmarkService
from app.services.llm_config_service import LLMConfigService
from app.services.deterministic_evidence_engine import (
    DeterministicEvidenceNormalizer,
    DeterministicMathEngine,
    EvidenceCompletenessEngine,
)
from app.services.evidence_preflight_validator import EvidencePreflightValidator
from app.services.fortisiem_service import FortiSIEMService
from app.services.ground_truth_certification_service import GroundTruthCertificationService
from app.services.model_claim_extractor import ModelClaimExtractor
from app.services.modular_verdict_validator import ModularVerdictValidator
from app.services.organizational_context_service import (
    SUPPORTED_CONTEXT_TYPES,
    OrganizationalContextService,
    _scope_allows_incident,
)
from app.services.rule_intelligence_engine import ARCHETYPE_ORG_CONTEXT_MAP
from app.services.universal_prompt_engine import (
    PROMPT_ENGINE_VERSION_C4,
    UNIVERSAL_NEUTRAL_POLICY_AIS41_C3,
    UNIVERSAL_NEUTRAL_POLICY_AIS41_C4,
    UniversalPromptEngine,
)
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
        source_vendor="FortiSIEM",
        rule_archetype=arch,
        detection_objective="Test objective",
        mandatory_evidence_fields=mandatory,
        approved_organizational_context_types=ARCHETYPE_ORG_CONTEXT_MAP.get(arch, []),
        approval_state=ContractApprovalState.PROVISIONAL,
        rule_definition_hash=f"hash-{rule_id}",
    )
    leg = RuleEvidenceContract(
        contract_id=f"LEG-{rule_id}",
        rule_id=rule_id,
        rule_name=rule_id,
        archetype=arch,
        required_evidence_fields=[],
    )
    return dyn, leg


def test_fortisiem_connectivity_probe_uses_saved_connector_config():
    """Verify check_supervisor_connectivity reuses get_config() + test_siem_connection()."""
    with patch.object(
        FortiSIEMService,
        "get_config",
        return_value={
            "is_configured": True,
            "host": "https://172.26.26.31",
            "username": "super/test",
            "is_password_set": True,
            "verify_ssl": False,
            "timeout": 25.0,
        },
    ), patch.object(
        FortiSIEMService,
        "test_siem_connection",
        new=AsyncMock(
            return_value={
                "success": True,
                "status_code": 404,
                "latency_ms": 31,
                "message": "OK",
                "details": {"endpoint": "https://172.26.26.31/phoenix/rest/incident/incidentDetail"},
            }
        ),
    ) as mock_test:
        res = asyncio.run(FortiSIEMService.check_supervisor_connectivity(timeout=4.0))
        assert res["supervisor_available"] is True
        assert res["host"] == "https://172.26.26.31"
        assert res["latency_ms"] == 31
        mock_test.assert_awaited_once()


def test_manual_dependency_export_guide_never_fabricates_members():
    """Unresolved FortiSIEM Group@ refs produce explicit GUI export guides, zero fabricated members."""
    guide = FortiSIEMService._build_manual_dependency_export_guide([
        "Group@PH_SYS_EVENT_DenyNetTraffic",
        "Group@PH_SYS_NETWORK_BOGON_NET",
        "Group@PH_SYS_DEVICE_FIREWALL",
    ])
    assert len(guide) == 3
    by_id = {g["dependency_identifier"]: g for g in guide}
    assert by_id["Group@PH_SYS_EVENT_DenyNetTraffic"]["dependency_type"] == "EVENT_GROUP"
    assert by_id["Group@PH_SYS_DEVICE_FIREWALL"]["dependency_type"] == "DEVICE_GROUP"
    assert by_id["Group@PH_SYS_NETWORK_BOGON_NET"]["dependency_type"] == "REFERENCE_LIST"
    assert all(g["verdictum_import_endpoint"] == "POST /api/rules/dependencies/import-batch" for g in guide)


def test_org_context_supports_dns_and_port_scope():
    """Verify AUTHORIZED_DNS_SERVER and port-scoped metadata enforcement."""
    assert "AUTHORIZED_DNS_SERVER" in SUPPORTED_CONTEXT_TYPES
    assert "AUTHORIZED_DNS_SERVER" in ARCHETYPE_ORG_CONTEXT_MAP["DNS_SECURITY"]

    ok_match, _ = _scope_allows_incident(
        {"allowed_ports": ["53"], "allowed_ips": ["8.8.8.8"]},
        hosts=[],
        users=[],
        ips=["8.8.8.8"],
        ports=["53"],
        rule_id="PH_RULE_EXCESS_DNS_QUERY",
    )
    assert ok_match is True

    bad_port, reason = _scope_allows_incident(
        {"allowed_ports": ["53"]},
        hosts=[],
        users=[],
        ips=["8.8.8.8"],
        ports=["443"],
        rule_id="PH_RULE_EXCESS_DNS_QUERY",
    )
    assert bad_port is False
    assert "allowed_ports" in (reason or "")


def test_org_context_missing_never_authorizes():
    """Absent DB / unmatched context returns UNKNOWN with authorizes_activity=False."""
    res = asyncio.run(
        OrganizationalContextService.resolve_relevant_context(
            None,
            customer="Demo-SOC",
            allowed_context_types=["AUTHORIZED_SCANNER"],
            observed_entities={"ips": ["172.27.29.50"]},
        )
    )
    assert res["context_status"] == "UNKNOWN"
    assert res["authorizes_activity"] is False


def test_metric_and_token_accounting_integrity():
    """
    Verify coverage-aware TP precision/recall/F1, distinct selective vs overall vs yield,
    and multi-attempt GPU request & cumulative token reconciliation.
    """
    rows = []
    # 1 TP correct (1 attempt, 5000 prompt, 300 completion)
    rows.append({
        "fortisiem_incident_id": "5594",
        "rule_id": "R1",
        "archetype": "AUTHENTICATION_SECURITY",
        "execution_status": "COMPLETED",
        "human_gt_verdict": "TRUE_POSITIVE",
        "raw_llm_verdict": "TRUE_POSITIVE",
        "validated_verdict": "TRUE_POSITIVE",
        "effective_operational_verdict": "ANALYST_REVIEW",
        "validator_status": "VALIDATED",
        "grounding_ratio": 1.0,
        "latency_ms": 1000.0,
        "attempts": 1,
        "retry_count": 0,
        "prompt_tokens": 5000,
        "completion_tokens": 300,
        "attempt_audit": {"first_attempt_valid": True, "first_attempt_prompt_tokens": 5000, "attempt_usage": [{"prompt_tokens": 5000}]},
        "token_audit": {"max_single_request_prompt_tokens": 5000},
    })
    # 2 TPs abstained (one with 2 attempts: 5752 + 5823 = 11575 cumulative prompt tokens)
    rows.append({
        "fortisiem_incident_id": "11990",
        "rule_id": "R2",
        "archetype": "CONFIGURATION_MONITORING",
        "execution_status": "COMPLETED",
        "human_gt_verdict": "TRUE_POSITIVE",
        "raw_llm_verdict": "REQUIRES_ATTENTION",
        "validated_verdict": "REQUIRES_ATTENTION",
        "effective_operational_verdict": "ANALYST_REVIEW",
        "validator_status": "VALIDATED",
        "grounding_ratio": 1.0,
        "latency_ms": 1500.0,
        "attempts": 2,
        "retry_count": 1,
        "prompt_tokens": 11575,
        "completion_tokens": 700,
        "attempt_audit": {
            "first_attempt_valid": False,
            "first_attempt_prompt_tokens": 5752,
            "attempt_usage": [{"prompt_tokens": 5752}, {"prompt_tokens": 5823}],
        },
        "token_audit": {"max_single_request_prompt_tokens": 5823},
    })
    rows.append({
        "fortisiem_incident_id": "18988",
        "rule_id": "R3",
        "archetype": "FIREWALL_SECURITY",
        "execution_status": "COMPLETED",
        "human_gt_verdict": "TRUE_POSITIVE",
        "raw_llm_verdict": "REQUIRES_ATTENTION",
        "validated_verdict": "REQUIRES_ATTENTION",
        "effective_operational_verdict": "ANALYST_REVIEW",
        "validator_status": "VALIDATED",
        "grounding_ratio": 1.0,
        "latency_ms": 1200.0,
        "attempts": 1,
        "retry_count": 0,
        "prompt_tokens": 6000,
        "completion_tokens": 250,
        "attempt_audit": {"first_attempt_valid": True, "first_attempt_prompt_tokens": 6000, "attempt_usage": [{"prompt_tokens": 6000}]},
        "token_audit": {"max_single_request_prompt_tokens": 6000},
    })
    # 1 FP correct
    rows.append({
        "fortisiem_incident_id": "5530",
        "rule_id": "R4",
        "archetype": "FIREWALL_SECURITY",
        "execution_status": "COMPLETED",
        "human_gt_verdict": "FALSE_POSITIVE",
        "raw_llm_verdict": "FALSE_POSITIVE",
        "validated_verdict": "FALSE_POSITIVE",
        "effective_operational_verdict": "ANALYST_REVIEW",
        "validator_status": "VALIDATED",
        "grounding_ratio": 1.0,
        "latency_ms": 900.0,
        "attempts": 1,
        "retry_count": 0,
        "prompt_tokens": 4500,
        "completion_tokens": 200,
        "attempt_audit": {"first_attempt_valid": True, "first_attempt_prompt_tokens": 4500, "attempt_usage": [{"prompt_tokens": 4500}]},
        "token_audit": {"max_single_request_prompt_tokens": 4500},
    })
    # 1 INCONCLUSIVE escalated
    rows.append({
        "fortisiem_incident_id": "10548",
        "rule_id": "R5",
        "archetype": "DATA_TRANSFER",
        "execution_status": "COMPLETED",
        "human_gt_verdict": "INCONCLUSIVE",
        "raw_llm_verdict": "REQUIRES_ATTENTION",
        "validated_verdict": "REQUIRES_ATTENTION",
        "effective_operational_verdict": "ANALYST_REVIEW",
        "validator_status": "VALIDATED",
        "grounding_ratio": 1.0,
        "latency_ms": 950.0,
        "attempts": 1,
        "retry_count": 0,
        "prompt_tokens": 5100,
        "completion_tokens": 210,
        "attempt_audit": {"first_attempt_valid": True, "first_attempt_prompt_tokens": 5100, "attempt_usage": [{"prompt_tokens": 5100}]},
        "token_audit": {"max_single_request_prompt_tokens": 5100},
    })

    m = AIS32BenchmarkService.compute_full_metrics(rows, "validated_verdict")
    # Coverage-aware TP metrics: P=100%, R=1/3=33.33%, F1=50.0% (NOT 100%)
    assert m["tp_precision_pct"] == 100.0
    assert m["tp_recall_all_tps_pct"] == 33.33
    assert m["conditional_tp_recall_pct"] == 100.0
    assert m["tp_f1_pct"] == 50.0
    # Selective vs Overall vs Yield vs Coverage
    assert m["selective_accuracy_pct"] == 100.0  # 2/2 decided
    assert m["decision_coverage_pct"] == 50.0  # 2/4 binary GT
    assert m["overall_binary_accuracy_pct"] == 50.0  # 2/4 binary GT
    assert m["correct_verdict_yield_pct"] == 50.0
    assert m["full_cohort_overall_accuracy_pct"] == 60.0  # (1+1+1)/5
    # Token & GPU request reconciliation
    assert m["total_gpu_requests"] == 6
    assert m["total_retries"] == 1
    assert m["total_prompt_tokens"] == 32175
    assert m["total_completion_tokens"] == 1660
    assert m["cumulative_tokens"] == 33835
    assert m["max_single_request_prompt_tokens"] == 6000
    expected_ctx = int(LLMConfigService.resolve_runtime_token_budget().get("effective_max_context") or 8192)
    assert m["configured_context_limit"] == expected_ctx


def test_reconciliation_package_populates_rule_logic_and_blind_fields():
    """Verify get_reconciliation_package reads RuleDefinitionView attributes & unresolved deps cleanly."""
    fake_cohort = SimpleNamespace(id="C1", cohort_key="AIS_4_1_DEV20")
    fake_item = SimpleNamespace(
        fortisiem_incident_id="8531",
        customer="Demo-SOC",
        rule_id="PH_RULE_BOGON_TRAFFIC",
        rule_name="Traffic to bogon networks",
        certification_status="GT2_SINGLE_REVIEW",
    )
    fake_detail = SimpleNamespace(
        my_review=None,
        rule_definition=RuleDefinitionView(
            rule_id="PH_RULE_BOGON_TRAFFIC",
            rule_name="Traffic to bogon networks",
            category="FortiSIEM",
            severity="MEDIUM",
            description="Detects traffic to bogon networks",
            condition_summary="IF srcIpAddr IN (Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET) AND destIpAddr IN (Group@PH_SYS_NETWORK_BOGON_NET)",
            rule_definition_sha256="abc123",
        ),
        incident_overview={
            "rule_source_type": "AUTHORITATIVE_XML",
            "missing_evidence_summary": ["3 unresolved FortiSIEM dependency groups"],
            "unresolved_dependencies": ["Group@PH_SYS_NETWORK_BOGON_NET"],
            "resolved_dependencies": [],
            "organizational_context_records": [],
        },
        raw_logs=[
            SimpleNamespace(
                index=1,
                event_id="EV1",
                event_type="FortiGate-traffic-end-forward-timeout",
                timestamp="2026-11-23T02:48:58",
                source_ip="172.26.27.50",
                destination_ip="192.0.2.50",
                host="GDC-MSSP-FW2",
                raw_log="srcip=172.26.27.50 dstip=192.0.2.50",
            )
        ],
        raw_evidence_sha256="deadbeef",
        locked_reviewers_count=1,
        revisions=[],
    )

    mock_db = AsyncMock()
    mock_scalars = MagicMock()
    mock_scalars.all.return_value = [fake_item]
    mock_exec = MagicMock()
    mock_exec.scalars.return_value = mock_scalars
    mock_db.execute.return_value = mock_exec

    with patch.object(
        GroundTruthCertificationService, "_get_cohort_or_404", new=AsyncMock(return_value=fake_cohort)
    ), patch.object(
        GroundTruthCertificationService, "get_incident_detail", new=AsyncMock(return_value=fake_detail)
    ):
        pkg = asyncio.run(
            GroundTruthCertificationService.get_reconciliation_package(
                mock_db, "AIS_4_1_DEV20", incident_ids=["8531"], current_user=None
            )
        )
    assert pkg["blind_review_enforced"] is True
    assert pkg["total_items"] == 1
    it = pkg["items"][0]
    assert it["ai_verdict_hidden"] is True
    assert "Group@PH_SYS_NETWORK_BOGON_NET" in it["rule_condition_summary"]
    assert it["unresolved_dependencies"] == ["Group@PH_SYS_NETWORK_BOGON_NET"]
    assert it["missing_dependency_hints"] == ["3 unresolved FortiSIEM dependency groups"]
    assert len(it["raw_events_preview"]) == 1


def test_c4_profile_isolation_and_deterministic_port_count_fact():
    """Verify AIS41-C4-CANDIDATE isolates C3/production and adds FACT-DIST-DEST-PORT-COUNT."""
    assert "AIS41-C3" not in UNIVERSAL_NEUTRAL_POLICY_AIS41_C4
    assert PROMPT_ENGINE_VERSION_C4 == "v4.1-c4-evidence"
    assert "EXTERNAL_TO_EXTERNAL" not in UNIVERSAL_NEUTRAL_POLICY_AIS41_C3

    raw_events = [
        {"eventId": "E1", "eventType": "FT", "srcIpAddr": "172.25.27.98", "destIpAddr": "1.1.1.1", "destIpPort": "443", "sentBytes": 500, "recvBytes": 5000, "action": "close", "service": "Browsing"},
        {"eventId": "E2", "eventType": "FT", "srcIpAddr": "172.25.27.98", "destIpAddr": "8.8.8.8", "destIpPort": "53", "sentBytes": 100, "recvBytes": 200, "action": "close", "service": "Browsing"},
    ]
    norm_ev, _, _ = DeterministicEvidenceNormalizer.normalize_events(incident_id="8562", raw_events=raw_events)
    pop = EvidenceCompletenessEngine.assess_completeness(supplied_events=norm_ev, incident_metadata={})
    summary, facts = DeterministicMathEngine.compute_multi_event_distribution_summary(
        events=norm_ev, population_completeness=pop, incident_metadata={}, rule_version="1"
    )
    assert summary["verified_fact_ids"]["distinct_destination_port_count"] == "FACT-DIST-DEST-PORT-COUNT"
    port_count_fact = next(f for f in facts if f.fact_id == "FACT-DIST-DEST-PORT-COUNT")
    assert port_count_fact.fact_value == 2


def test_c4_validator_accepts_browsing_scan_fp_and_rejects_restricted_port_scan_fp():
    """
    C4 validator allows FALSE_POSITIVE for strictly permitted HTTPS/DNS browsing (ports 80/443/53),
    while rejecting unverified FALSE_POSITIVE on multi-port restricted scanning (e.g. 22/135/445).
    """
    dyn, leg = _contracts("PH_RULE_HEAVY_TCP_HOST_SCAN", "NETWORK_RECONNAISSANCE", ["network.source_ip"])
    recs = [
        _rec("EV-8562-1-src", "8562", "1", "NETWORK", "network.source_ip", "172.25.27.98"),
        _rec("EV-8562-1-svc", "8562", "1", "NETWORK", "scan.policy_and_service", "policy=OpenSource; service=Browsing"),
    ]
    norm_res = _norm("8562", recs)
    preflight = EvidencePreflightValidator.validate_preflight(
        incident_id="8562",
        contract=leg,
        normalization_result=norm_res,
        allow_simulation=True,
    )
    browsing_facts = [
        VerifiedTechnicalFact(fact_id="FACT-DIST-DEST-PORTS", fact_type="destination_port_distribution", fact_value={"443": 90, "53": 10}, evidence_references=["EV-8562-1-src"], derivation_method="test", verification_status="VERIFIED"),
        VerifiedTechnicalFact(fact_id="FACT-DIST-FW-ACTIONS", fact_type="firewall_action_distribution", fact_value={"close": 68, "accept": 1}, evidence_references=["EV-8562-1-src"], derivation_method="test", verification_status="VERIFIED"),
        VerifiedTechnicalFact(fact_id="FACT-DIST-SERVICES", fact_type="service_distribution", fact_value={"Browsing": 100}, evidence_references=["EV-8562-1-src"], derivation_method="test", verification_status="VERIFIED"),
        VerifiedTechnicalFact(fact_id="FACT-DIST-BYTES-RECV", fact_type="network.bytes_in_total", fact_value=500000, evidence_references=["EV-8562-1-src"], derivation_method="test", verification_status="VERIFIED"),
    ]
    model_out = {
        "verdict": "FALSE_POSITIVE",
        "confidence": 90,
        "reason": "Permitted bidirectional HTTPS/DNS web browsing on ports 443 and 53 with substantial bytes received and zero denied flows.",
        "supporting_claims": [
            {"claim_type": "TELEMETRY_OBSERVATION", "field": "destination_port_distribution", "asserted_value": "443:90, 53:10", "evidence_ids": ["FACT-DIST-DEST-PORTS"]},
            {"claim_type": "TELEMETRY_OBSERVATION", "field": "bytes_received_total", "asserted_value": "500000", "evidence_ids": ["FACT-DIST-BYTES-RECV"]},
        ],
    }
    grounding = ModelClaimExtractor.extract_and_ground_claims(
        incident_id="8562",
        raw_verdict_output=model_out,
        normalization_result=norm_res,
        candidate_grounding=True,
        deterministic_facts=browsing_facts,
        resolve_canonical_fields=True,
    )
    assert grounding.grounding_ratio == 1.0
    val_ok = ModularVerdictValidator.validate(
        incident_id="8562",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=90.0,
        preflight=preflight,
        claim_grounding=grounding,
        normalization_result=norm_res,
        legacy_contract=leg,
        dynamic_contract=dyn,
        org_context={"context_status": "UNKNOWN", "matched_records": [], "authorizes_activity": False},
        model_output=model_out,
        allow_provisional_contracts=True,
        candidate_profile="AIS41-C4-CANDIDATE",
        deterministic_facts=browsing_facts,
    )
    assert val_ok.final_verdict == "FALSE_POSITIVE"
    assert val_ok.validation_status == "VALIDATED"

    # Restricted-port scan (ports 22, 135, 445, 0 bytes received) must NOT validate as FP without org context
    restricted_facts = [
        VerifiedTechnicalFact(fact_id="FACT-DIST-DEST-PORTS", fact_type="destination_port_distribution", fact_value={"22": 5, "135": 5, "445": 5}, evidence_references=["EV-8562-1-src"], derivation_method="test", verification_status="VERIFIED"),
        VerifiedTechnicalFact(fact_id="FACT-DIST-FW-ACTIONS", fact_type="firewall_action_distribution", fact_value={"timeout": 15}, evidence_references=["EV-8562-1-src"], derivation_method="test", verification_status="VERIFIED"),
        VerifiedTechnicalFact(fact_id="FACT-DIST-SERVICES", fact_type="service_distribution", fact_value={"SSH": 5, "DCE-RPC": 5}, evidence_references=["EV-8562-1-src"], derivation_method="test", verification_status="VERIFIED"),
        VerifiedTechnicalFact(fact_id="FACT-DIST-BYTES-RECV", fact_type="network.bytes_in_total", fact_value=0, evidence_references=["EV-8562-1-src"], derivation_method="test", verification_status="VERIFIED"),
    ]
    model_out_bad = {
        "verdict": "FALSE_POSITIVE",
        "confidence": 80,
        "reason": "Ports 22, 135, 445 scanned.",
        "supporting_claims": [
            {"claim_type": "TELEMETRY_OBSERVATION", "field": "destination_port_distribution", "asserted_value": "22:5, 135:5, 445:5", "evidence_ids": ["FACT-DIST-DEST-PORTS"]},
        ],
    }
    grounding_bad = ModelClaimExtractor.extract_and_ground_claims(
        incident_id="8562",
        raw_verdict_output=model_out_bad,
        normalization_result=norm_res,
        candidate_grounding=True,
        deterministic_facts=restricted_facts,
        resolve_canonical_fields=True,
    )
    val_rej = ModularVerdictValidator.validate(
        incident_id="8562",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=80.0,
        preflight=preflight,
        claim_grounding=grounding_bad,
        normalization_result=norm_res,
        legacy_contract=leg,
        dynamic_contract=dyn,
        org_context={"context_status": "UNKNOWN", "matched_records": [], "authorizes_activity": False},
        model_output=model_out_bad,
        allow_provisional_contracts=True,
        candidate_profile="AIS41-C4-CANDIDATE",
        deterministic_facts=restricted_facts,
    )
    assert val_rej.final_verdict == "REQUIRES_ATTENTION"
    assert val_rej.validation_status == "INSUFFICIENT_EVIDENCE"


@pytest.mark.asyncio
async def test_acquire_dependencies_from_siem_sqlite_nested_devicetype_and_scope():
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.database import Base
    from app.models.rule_versioning import RuleDependency

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    async with session_maker() as db:
        db.add(
            RuleDependency(
                dependency_identifier="Group@PH_SYS_DEVICE_FIREWALL",
                dependency_type="DEVICE_GROUP",
                organization_scope="GLOBAL",
                resolution_status="UNRESOLVED",
            )
        )
        db.add(
            RuleDependency(
                dependency_identifier="Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET",
                dependency_type="REFERENCE_LIST",
                organization_scope="DEFAULT",
                resolution_status="UNRESOLVED",
            )
        )
        await db.commit()

        svc = FortiSIEMService(db)

        class _Resp:
            def __init__(self, status_code=200, text=""):
                self.status_code = status_code
                self.text = text
                self.content = text.encode("utf-8")

        async def _fake_get(self_client, url, **kwargs):
            if "Domain" in url:
                return _Resp(
                    200,
                    "<domains><domain><name>DEFAULT</name><domainId>1</domainId><includeRange>192.168.1.0/24</includeRange></domain>"
                    "<domain><name>Demo-SOC</name><domainId>2</domainId><includeRange>10.10.0.0/16</includeRange></domain></domains>",
                )
            if "cmdbDeviceInfo" in url:
                return _Resp(
                    200,
                    "<devices><device><name>fw1</name><accessIp>10.1.1.1</accessIp>"
                    "<deviceType><vendor>Fortinet</vendor><model>FortiGate-100F</model></deviceType></device></devices>",
                )
            return _Resp(404, "not found")

        with patch.object(
            FortiSIEMService,
            "check_supervisor_connectivity",
            new=AsyncMock(return_value={"supervisor_available": True, "latency_ms": 12}),
        ), patch("httpx.AsyncClient.get", new=_fake_get):
            out = await svc.acquire_dependencies_from_siem(
                dependency_identifiers=[
                    "Group@PH_SYS_DEVICE_FIREWALL",
                    "Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET",
                    "Group@PH_SYS_EVENT_Logon_Failure",
                ]
            )

        assert out["supervisor_available"] is True
        assert out["persistence_errors"] == []
        assert out["resolved_count"] == 3
        resolved_idents = {(r["dependency_identifier"], r["organization_scope"]) for r in out["resolved"]}
        assert ("Group@PH_SYS_DEVICE_FIREWALL", "GLOBAL") in resolved_idents
        assert ("Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET", "GLOBAL") in resolved_idents
        assert ("Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET", "Demo-SOC") in resolved_idents
        assert out["unresolved"] == ["Group@PH_SYS_EVENT_Logon_Failure"]

        rows = (await db.execute(select(RuleDependency))).scalars().all()
        fw_row = next(r for r in rows if r.dependency_identifier == "Group@PH_SYS_DEVICE_FIREWALL")
        assert fw_row.resolution_status == "RESOLVED"
        assert fw_row.members_json == ["10.1.1.1"]

    await engine.dispose()
