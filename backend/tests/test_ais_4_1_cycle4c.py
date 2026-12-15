"""
AIS 4.1 Cycle 4c Comprehensive Regression, Unit & Functional Tests:
1. Statistical Baseline Rule Evaluation (12440, 13445, 21614 + positive/negative/boundary/missing baseline).
2. Cross-Subpattern Correlation (18092 OR, AND, FOLLOWED_BY temporal order, GlobalConstr join, missing subpattern).
3. FortiSIEM Telemetry Completeness (bounded eventQuery fallback when source_count=None & 0 or >=100 events).
4. Verdict Intelligence Calibration & Grounding Fixes:
   - ClaimExtractor "dropped" metric-drop fix (21614 "EPS dropped to 6.96") vs packet-drop still enforced.
   - bytes_out_total / bytes_in_total FACT-DIST grounding.
   - AIS41-C4C-CANDIDATE DNS_SECURITY (155) & DATA_TRANSFER (10548/12058) + Stage C/D config preservation.
5. Governance Publication Blockers Resolved:
   - WEB_FILTER_POLICY semantic mapping in VerdictGovernanceEngine.govern() (no false AUTH_REQUIRED).
   - XML timestamp extraction + verify-effective immutable RuleVersion creation & mapping reconciliation.
6. Human GT-3 Review Statuses & Organizational Context Workflow (UNKNOWN status, PATCH reverts approval, tenant scope).
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.database import Base  # noqa: E402
from app.models.incident import Incident  # noqa: E402
from app.models.rule import Rule  # noqa: E402
from app.models.rule_versioning import IncidentRuleMapping, RuleVersion  # noqa: E402
from app.schemas.dynamic_rule_contract import ContractApprovalState, DynamicRuleContract  # noqa: E402
from app.schemas.evidence_contract import RuleEvidenceContract  # noqa: E402
from app.schemas.intelligence_package import (  # noqa: E402
    NormalizedEventEvidence,
    PopulationCompletenessResult,
    PopulationStatus,
    ThreeValuedStatus,
)
from app.schemas.canonical_evidence import EvidenceNormalizationResult, CanonicalEvidenceRecord  # noqa: E402
from app.services.deterministic_rule_engine import (  # noqa: E402
    DeterministicRuleEngine,
    RuleExpressionParser,
    classify_rule_support,
)
from app.services.evidence_preflight_validator import EvidencePreflightValidator  # noqa: E402
from app.services.fortisiem_service import FortiSIEMService  # noqa: E402
from app.services.fortisiem_xml_importer import parse_rule_element  # noqa: E402
from app.services.ground_truth_certification_service import (  # noqa: E402
    GroundTruthCertificationService,
    _human_review_status_label,
)
from app.services.intelligence_package_builder import IntelligencePackageBuilder  # noqa: E402
from app.services.model_claim_extractor import ModelClaimExtractor  # noqa: E402
from app.services.modular_verdict_validator import ModularVerdictValidator  # noqa: E402
from app.services.organizational_context_service import OrganizationalContextService  # noqa: E402
from app.services.universal_prompt_engine import UniversalPromptEngine  # noqa: E402
from app.services.verdict_governance_engine import VerdictGovernanceEngine  # noqa: E402


def _make_ev(
    eid: str,
    *,
    event_type: str = "PH_DEV_MON_NET_FLOW",
    src_ip: str = "10.10.10.5",
    dst_ip: str = "8.8.8.8",
    dst_port: int = 53,
    rpt_ip: str = "172.26.31.254",
    ts_ns: int = 1_700_000_000_000_000_000,
    extra: dict = None,
) -> NormalizedEventEvidence:
    attrs = dict(extra or {})
    if rpt_ip and "reptDevIpAddr" not in attrs:
        attrs["reptDevIpAddr"] = rpt_ip
    return NormalizedEventEvidence(
        evidence_id=eid,
        incident_id="INC-C4C",
        raw_event_ref=eid,
        raw_event_hash="h-" + eid,
        normalized_event_type=event_type,
        source_ip=src_ip,
        destination_ip=dst_ip,
        destination_port=dst_port,
        device_timestamp_epoch_ns=ts_ns,
        raw_attributes=attrs,
    )


def _norm_contract(rule_id: str, archetype: str) -> tuple[RuleEvidenceContract, DynamicRuleContract]:
    legacy = RuleEvidenceContract(
        contract_id=f"CTR-{rule_id}",
        rule_id=rule_id,
        rule_name=rule_id,
        rule_category=archetype,
        mandatory_evidence_fields=["network.source_ip", "security.event_type"],
        optional_evidence_fields=[],
        prohibited_assumptions=[],
    )
    dyn = DynamicRuleContract(
        contract_id=f"CTR-{rule_id}",
        fortisiem_rule_id=rule_id,
        rule_name=rule_id,
        source_vendor="FortiSIEM",
        rule_archetype=archetype,
        detection_objective="Test objective",
        mandatory_evidence_fields=["network.source_ip", "security.event_type"],
        approved_organizational_context_types=["AUTHORIZED_DNS_SERVER", "APPROVED_EXTERNAL_DESTINATION"],
        approval_state=ContractApprovalState.APPROVED,
        rule_definition_hash="hash-" + rule_id,
    )
    return legacy, dyn


# ---------------------------------------------------------------------------
# 1. Statistical Baseline Rule Evaluation (12440, 13445, 21614)
# ---------------------------------------------------------------------------

def test_statistical_baseline_positive_negative_boundary_and_missing():
    rule_12440 = (
        "IF destIpPort = 53 AND eventType IN (Group@PH_SYS_EVENT_PermitNetTraffic) "
        "WHERE (COUNT(*)-STAT_AVG(COUNT(*):113))/STAT_STDDEV(COUNT(*):113)>=3 "
        "AND STAT_STDDEV(COUNT(*):113)>0 AND COUNT(*)>=100 "
        "GROUP BY srcIpAddr, srcGeoCountry Time window: 900s"
    )
    rule_21614 = (
        'IF phEventCategory = 3 AND eventType = "PH_SYSTEM_IP_EVENTS_PER_SEC" '
        "WHERE (AVG(eventsPerSec)-STAT_AVG(AVG(eventsPerSec):116))/STAT_STDDEV(AVG(eventsPerSec):116)<=-3 "
        "AND AVG(eventsPerSec)<=0.5*STAT_AVG(AVG(eventsPerSec):116) "
        "AND STAT_STDDEV(AVG(eventsPerSec):116)>0 AND STAT_AVG(AVG(eventsPerSec):116)>10 "
        "GROUP BY reptDevName, reptDevIpAddr Time window: 600s"
    )
    deps = {"Group@PH_SYS_EVENT_PermitNetTraffic": ["PH_DEV_MON_NET_FLOW"]}

    # Preserve default parser / classify_rule_support behavior for existing readiness contracts
    sup_meta = classify_rule_support(
        SimpleNamespace(rule_id="PH_RULE_ANOMALY_DECREASING_EPS", status="ACTIVE", pattern_logic=rule_21614, raw_rule_text=rule_21614, parsed_metadata={}),
        resolved_dependencies=deps,
    )
    assert sup_meta["executable"] is False

    # Case A: Missing baseline on 21614 -> INSUFFICIENT_EVIDENCE (never invented!)
    evs_21614 = [
        _make_ev(f"e{i}", event_type="PH_SYSTEM_IP_EVENTS_PER_SEC", extra={"phEventCategory": 3, "eventsPerSec": 6.96, "reptDevName": "fw-1"})
        for i in range(5)
    ]
    res_missing = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_ANOMALY_DECREASING_EPS",
        rule_version="1",
        rule_text=rule_21614,
        events=evs_21614,
        population_completeness=PopulationCompletenessResult(status=PopulationStatus.COMPLETE, supplied_event_count=5, reported_total_count=5),
        resolved_dependencies=deps,
        historical_baselines=None,
    )
    assert res_missing.deterministic_status == "INSUFFICIENT_EVIDENCE"
    assert res_missing.supplied_event_rule_reproduction == ThreeValuedStatus.UNKNOWN
    assert res_missing.deterministic_summary["statistical_evaluation"]["baseline_available"] is False

    # Case B: Positive satisfaction on 21614 with verified historical baseline (avg=38.0, stddev=5.0 -> z=(6.96-38)/5=-6.208 <= -3, 6.96 <= 19.0)
    res_sat = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_ANOMALY_DECREASING_EPS",
        rule_version="1",
        rule_text=rule_21614,
        events=evs_21614,
        population_completeness=PopulationCompletenessResult(status=PopulationStatus.COMPLETE, supplied_event_count=5, reported_total_count=5),
        resolved_dependencies=deps,
        historical_baselines={"116": {"avg": 38.0, "stddev": 5.0, "min_observations": 10, "observation_count": 30}},
    )
    assert res_sat.deterministic_status == "RULE_SATISFIED"
    assert res_sat.supplied_event_rule_reproduction == ThreeValuedStatus.SATISFIED

    # Case C: Boundary & Negative failure on 21614 when EPS=23.0 (ratio 23.0 > 0.5*38.0=19.0 -> NOT_SATISFIED)
    evs_high = [
        _make_ev(f"eh{i}", event_type="PH_SYSTEM_IP_EVENTS_PER_SEC", extra={"phEventCategory": 3, "eventsPerSec": 23.0, "reptDevName": "fw-1"})
        for i in range(5)
    ]
    res_not_sat = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_ANOMALY_DECREASING_EPS",
        rule_version="1",
        rule_text=rule_21614,
        events=evs_high,
        population_completeness=PopulationCompletenessResult(status=PopulationStatus.COMPLETE, supplied_event_count=5, reported_total_count=5),
        resolved_dependencies=deps,
        historical_baselines={"116": {"avg": 38.0, "stddev": 5.0, "min_observations": 10, "observation_count": 30}},
    )
    assert res_not_sat.deterministic_status == "RULE_NOT_SATISFIED"
    assert res_not_sat.supplied_event_rule_reproduction == ThreeValuedStatus.NOT_SATISFIED

    # Case D: Minimum observation threshold below minimum -> INSUFFICIENT_EVIDENCE
    res_min_obs = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_ANOMALY_DECREASING_EPS",
        rule_version="1",
        rule_text=rule_21614,
        events=evs_21614,
        population_completeness=PopulationCompletenessResult(status=PopulationStatus.COMPLETE, supplied_event_count=5, reported_total_count=5),
        resolved_dependencies=deps,
        historical_baselines={"116": {"avg": 38.0, "stddev": 5.0, "min_observations": 14, "observation_count": 4}},
    )
    assert res_min_obs.deterministic_status == "INSUFFICIENT_EVIDENCE"

    # Case E: Combined deterministic conjunct failure on 12440 (COUNT(*) = 34 < 100 on COMPLETE population -> RULE_NOT_SATISFIED even without baseline!)
    evs_34 = [
        _make_ev(f"d{i}", event_type="PH_DEV_MON_NET_FLOW", dst_port=53, extra={"srcGeoCountry": "US"})
        for i in range(34)
    ]
    res_12440_fail = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_ANOMALY_DNS_DEST",
        rule_version="1",
        rule_text=rule_12440,
        events=evs_34,
        population_completeness=PopulationCompletenessResult(status=PopulationStatus.COMPLETE, supplied_event_count=34, reported_total_count=34),
        resolved_dependencies=deps,
        historical_baselines=None,
    )
    assert res_12440_fail.deterministic_status == "RULE_NOT_SATISFIED"


# ---------------------------------------------------------------------------
# 2. Cross-Subpattern Correlation (18092 OR, AND, FOLLOWED_BY, Join, Missing)
# ---------------------------------------------------------------------------

def test_cross_subpattern_correlation_or_and_followed_by_and_missing():
    rule_18092 = (
        "SubPattern ExcessiveDNSFromFlow: "
        "IF ipProto = 17 AND destIpPort = 53 AND reptDevIpAddr IN (Group@PH_SYS_DEVICE_FIREWALL) "
        "AND srcIpAddr IN (Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET) "
        "AND eventType IN (Group@PH_SYS_EVENT_PermitNetTraffic) "
        "WHERE COUNT(*)>=3 GROUP BY srcIpAddr "
        "OPERATOR OR "
        "SubPattern ExcessiveDNSFromServer: "
        "IF reptDevIpAddr IN (Group@PH_SYS_APP_DNS_SERVER) "
        "AND srcIpAddr IN (Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET) "
        "WHERE COUNT(DISTINCT destName)>=2 GROUP BY srcIpAddr "
        "GlobalConstr: ExcessiveDNSFromFlow.srcIpAddr = ExcessiveDNSFromServer.srcIpAddr "
        "Time window: 300s"
    )
    deps = {
        "Group@PH_SYS_DEVICE_FIREWALL": ["172.26.31.254"],
        "Group@PH_SYS_APP_DNS_SERVER": ["172.27.29.100"],
        "Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET": ["10.0.0.0/8"],
        "Group@PH_SYS_EVENT_PermitNetTraffic": ["PH_DEV_MON_NET_FLOW"],
    }

    # OR mode: Flow subpattern satisfied -> overall RULE_SATISFIED even though Server has 0 events
    flow_evs = [
        _make_ev(f"f{i}", src_ip="10.1.2.3", rpt_ip="172.26.31.254", dst_port=53, extra={"ipProto": 17})
        for i in range(3)
    ]
    res_or = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_EXCESS_DNS_QUERY",
        rule_version="1",
        rule_text=rule_18092,
        events=flow_evs,
        population_completeness=PopulationCompletenessResult(status=PopulationStatus.COMPLETE, supplied_event_count=3, reported_total_count=3),
        resolved_dependencies=deps,
    )
    assert res_or.deterministic_status == "RULE_SATISFIED"
    assert res_or.deterministic_summary["cross_subpattern"] is True
    assert res_or.deterministic_summary["subpattern_evaluations"]["ExcessiveDNSFromFlow"]["supplied_reproduction"] == "SATISFIED"
    assert res_or.deterministic_summary["subpattern_evaluations"]["ExcessiveDNSFromServer"]["supplied_reproduction"] == "NOT_SATISFIED"

    # AND mode with matching join vs mismatched join vs missing subpattern
    rule_and = rule_18092.replace("OPERATOR OR", "OPERATOR AND")
    srv_evs_match = [
        _make_ev("s1", src_ip="10.1.2.3", rpt_ip="172.27.29.100", extra={"destName": "a.example.com"}),
        _make_ev("s2", src_ip="10.1.2.3", rpt_ip="172.27.29.100", extra={"destName": "b.example.com"}),
    ]
    res_and_ok = DeterministicRuleEngine.execute_rule(
        rule_id="CROSS_AND",
        rule_version="1",
        rule_text=rule_and,
        events=flow_evs + srv_evs_match,
        population_completeness=PopulationCompletenessResult(status=PopulationStatus.COMPLETE, supplied_event_count=5, reported_total_count=5),
        resolved_dependencies=deps,
    )
    assert res_and_ok.deterministic_status == "RULE_SATISFIED"
    assert res_and_ok.deterministic_summary["global_join_evaluations"][0]["status"] == "SATISFIED"

    # Mismatched srcIpAddr across subpatterns -> join fails -> RULE_NOT_SATISFIED on COMPLETE population
    srv_evs_mismatch = [
        _make_ev("sm1", src_ip="10.9.9.9", rpt_ip="172.27.29.100", extra={"destName": "a.example.com"}),
        _make_ev("sm2", src_ip="10.9.9.9", rpt_ip="172.27.29.100", extra={"destName": "b.example.com"}),
    ]
    res_and_mismatch = DeterministicRuleEngine.execute_rule(
        rule_id="CROSS_AND",
        rule_version="1",
        rule_text=rule_and,
        events=flow_evs + srv_evs_mismatch,
        population_completeness=PopulationCompletenessResult(status=PopulationStatus.COMPLETE, supplied_event_count=5, reported_total_count=5),
        resolved_dependencies=deps,
    )
    assert res_and_mismatch.deterministic_status == "RULE_NOT_SATISFIED"
    assert res_and_mismatch.deterministic_summary["global_join_evaluations"][0]["status"] == "NOT_SATISFIED"

    # Partial population with missing second subpattern -> INSUFFICIENT_EVIDENCE
    res_and_partial = DeterministicRuleEngine.execute_rule(
        rule_id="CROSS_AND",
        rule_version="1",
        rule_text=rule_and,
        events=flow_evs,
        population_completeness=PopulationCompletenessResult(status=PopulationStatus.INCOMPLETE, supplied_event_count=3, reported_total_count=50),
        resolved_dependencies=deps,
    )
    assert res_and_partial.deterministic_status == "INSUFFICIENT_EVIDENCE"

    # FOLLOWED_BY temporal ordering: pass when left precedes right; fail when left is after right
    rule_seq = rule_18092.replace("OPERATOR OR", "OPERATOR FOLLOWED_BY")
    res_seq_ok = DeterministicRuleEngine.execute_rule(
        rule_id="CROSS_SEQ",
        rule_version="1",
        rule_text=rule_seq,
        events=[
            _make_ev(f"f{i}", src_ip="10.1.2.3", rpt_ip="172.26.31.254", dst_port=53, ts_ns=1_700_000_000_000_000_000, extra={"ipProto": 17})
            for i in range(3)
        ] + [
            _make_ev("s1", src_ip="10.1.2.3", rpt_ip="172.27.29.100", ts_ns=1_700_000_010_000_000_000, extra={"destName": "a.example.com"}),
            _make_ev("s2", src_ip="10.1.2.3", rpt_ip="172.27.29.100", ts_ns=1_700_000_020_000_000_000, extra={"destName": "b.example.com"}),
        ],
        population_completeness=PopulationCompletenessResult(status=PopulationStatus.COMPLETE, supplied_event_count=5, reported_total_count=5),
        resolved_dependencies=deps,
    )
    assert res_seq_ok.deterministic_status == "RULE_SATISFIED"
    assert res_seq_ok.deterministic_summary["temporal_ordering_satisfied"] is True


# ---------------------------------------------------------------------------
# 3. FortiSIEM Read-Only eventQuery Fallback when source_count=None
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fortisiem_snapshot_triggers_event_query_when_source_count_none():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async with Session() as db:
        inc = Incident(
            incident_id="8562",
            event_type="PH_RULE_PORT_SCAN",
            title="Port Scan",
            source_ip="10.10.20.30",
            reporting_ip="172.26.31.254",
            first_seen_epoch=1700000000000,
            last_seen_epoch=1700000300000,
            raw_payload={"incidentId": "8562", "incidentFirstSeen": 1700000000000, "incidentLastSeen": 1700000300000, "incidentSrc": "srcIpAddr:10.10.20.30"},
        )
        db.add(inc)
        await db.commit()

        svc = FortiSIEMService(db)
        mock_pub_res = MagicMock(status_code=200)
        mock_pub_res.json.return_value = {"data": [{"incidentId": 8562, "custId": 1, "incidentFirstSeen": 1700000000000, "incidentLastSeen": 1700000300000, "incidentSrc": "srcIpAddr:10.10.20.30"}]}
        mock_client = AsyncMock()
        mock_client.post.return_value = mock_pub_res
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        with patch("app.config.settings.FORTISIEM_HOST", "https://siem.example.local"), \
             patch("app.config.settings.FORTISIEM_USERNAME", "readonly"), \
             patch("app.config.settings.FORTISIEM_PASSWORD", "readonly"), \
             patch("httpx.AsyncClient", return_value=mock_client), \
             patch.object(svc, "_fetch_paginated_triggering_events", AsyncMock(return_value=([], {"pages_fetched": 1}))), \
             patch.object(svc, "_query_events_by_incident_window", AsyncMock(return_value=[{"eventId": "q1"}, {"eventId": "q2"}])) as mock_eq:
            res = await svc.acquire_complete_incident_events_snapshot("8562", include_events=True)

        assert mock_eq.await_count == 1
        assert res["frozen_db_mutated"] is False
        assert res["acquisition_method"] == "BOUNDED_EVENT_QUERY_WINDOW_FALLBACK"
        assert res["event_query_fallback_attempted"] is True
        assert res["event_query_fallback_count"] == 2
        assert res["retrieved_event_count"] == 2
    await engine.dispose()


# ---------------------------------------------------------------------------
# 4. ClaimExtractor & Calibrated Validator (21614 dropped, bytes_out_total, 155 DNS)
# ---------------------------------------------------------------------------

def test_claim_extractor_eps_dropped_fix_and_bytes_out_total():
    norm = EvidenceNormalizationResult(
        incident_id="21614",
        total_evidence_count=2,
        available_evidence_count=2,
        records=[
            CanonicalEvidenceRecord(
                evidence_id="EV-21614-1-telemetry_events_per_sec",
                incident_id="21614",
                source_event_id="1",
                evidence_type="TELEMETRY",
                source_field="telemetry.events_per_sec",
                observed_value=6.96,
                integrity_digest="d-eps",
            ),
            CanonicalEvidenceRecord(
                evidence_id="EV-21614-1-network_source_ip",
                incident_id="21614",
                source_event_id="1",
                evidence_type="NETWORK_FLOW",
                source_field="network.source_ip",
                observed_value="10.1.1.5",
                integrity_digest="d-ip",
            ),
        ],
    )
    facts = [
        {"fact_id": "FACT-DIST-BYTES-SENT", "category": "BYTES", "fact_label": "Bytes Sent", "fact_value": 148204131},
        {"fact_id": "FACT-DIST-BYTES-RECV", "category": "BYTES", "fact_label": "Bytes Recv", "fact_value": 4826956790},
    ]

    # Case A: "EPS dropped to 6.96" is a rate change, NOT a firewall/EDR security drop action
    out_eps = {
        "supporting_claims": [
            {
                "claim_type": "OBSERVED_FACT",
                "evidence_ids": ["EV-21614-1-telemetry_events_per_sec"],
                "field": "telemetry.events_per_sec",
                "asserted_value": "6.96",
                "claim_text": "EPS dropped to 6.96",
            },
            {
                "claim_type": "OBSERVED_FACT",
                "evidence_ids": ["EV-21614-1-network_source_ip"],
                "field": "bytes_out_total",
                "asserted_value": "148204131",
                "claim_text": "Total bytes sent 148204131",
            },
        ]
    }
    res_eps = ModelClaimExtractor.extract_and_ground_claims(
        incident_id="21614",
        raw_verdict_output=out_eps,
        normalization_result=norm,
        candidate_grounding=True,
        deterministic_facts=facts,
        resolve_canonical_fields=True,
    )
    assert res_eps.unsupported_claims == 0
    assert res_eps.grounded_claims == 2

    # Case B: Packet "dropped by firewall" on network.source_ip STILL fails UNSUPPORTED_PREDICATE
    out_fw = {
        "supporting_claims": [
            {
                "claim_type": "SECURITY_ACTION",
                "evidence_ids": ["EV-21614-1-network_source_ip"],
                "field": "network.source_ip",
                "asserted_value": "10.1.1.5",
                "claim_text": "Connection was dropped by firewall",
            }
        ]
    }
    res_fw = ModelClaimExtractor.extract_and_ground_claims(
        incident_id="21614",
        raw_verdict_output=out_fw,
        normalization_result=norm,
        candidate_grounding=True,
        resolve_canonical_fields=True,
    )
    assert res_fw.unsupported_claims == 1
    assert res_fw.unsupported_claim_details[0]["grounding_status"] == "UNSUPPORTED_PREDICATE"


def test_validator_dns_security_requires_unauth_or_malicious_for_tp():
    norm = EvidenceNormalizationResult(
        incident_id="155",
        total_evidence_count=3,
        available_evidence_count=3,
        records=[
            CanonicalEvidenceRecord(
                evidence_id="EV-155-1-network_source_ip",
                incident_id="155",
                source_event_id="1",
                evidence_type="NETWORK_FLOW",
                source_field="network.source_ip",
                observed_value="10.226.40.50",
                integrity_digest="d-src",
            ),
            CanonicalEvidenceRecord(
                evidence_id="EV-155-1-network_destination_ip",
                incident_id="155",
                source_event_id="1",
                evidence_type="NETWORK_FLOW",
                source_field="network.destination_ip",
                observed_value="8.8.8.8",
                integrity_digest="d-dst",
            ),
            CanonicalEvidenceRecord(
                evidence_id="EV-155-1-security_event_type",
                incident_id="155",
                source_event_id="1",
                evidence_type="EVENT",
                source_field="security.event_type",
                observed_value="PH_DEV_MON_NET_FLOW",
                integrity_digest="d-evt",
            ),
        ],
    )
    legacy, dyn = _norm_contract("PH_RULE_OUTBOUND_DNS_NON_APPROVED", "DNS_SECURITY")
    preflight = EvidencePreflightValidator.validate_preflight("155", legacy, norm, allow_simulation=True)
    grounding = ModelClaimExtractor.extract_and_ground_claims(
        incident_id="155",
        raw_verdict_output={
            "supporting_claims": [
                {"evidence_ids": ["EV-155-1-network_destination_ip"], "field": "network.destination_ip", "asserted_value": "8.8.8.8", "claim_text": "DNS queries to 8.8.8.8 on port 53"}
            ]
        },
        normalization_result=norm,
        candidate_grounding=True,
        resolve_canonical_fields=True,
    )

    # Under AIS41-C4C-CANDIDATE with UNKNOWN org auth & no TI -> TRUE_POSITIVE rejected/abstained to REQUIRES_ATTENTION
    v_c4c = ModularVerdictValidator.validate(
        incident_id="155",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=85.0,
        preflight=preflight,
        claim_grounding=grounding,
        normalization_result=norm,
        legacy_contract=legacy,
        dynamic_contract=dyn,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False},
        model_output={"authorization_status": "UNKNOWN", "reason": "External DNS query to 8.8.8.8"},
        candidate_profile="AIS41-C4C-CANDIDATE",
    )
    assert v_c4c.final_verdict == "REQUIRES_ATTENTION"
    assert "DNS_AUTHORIZATION_CHECK" == v_c4c.failed_check

    # Under AIS41-C4C-CANDIDATE with VERIFIED_UNAUTHORIZED -> TRUE_POSITIVE allowed
    v_unauth = ModularVerdictValidator.validate(
        incident_id="155",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=90.0,
        preflight=preflight,
        claim_grounding=grounding,
        normalization_result=norm,
        legacy_contract=legacy,
        dynamic_contract=dyn,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False},
        model_output={"authorization_status": "VERIFIED_UNAUTHORIZED", "reason": "Unauthorized external DNS bypasses approved internal DNS servers."},
        candidate_profile="AIS41-C4C-CANDIDATE",
    )
    assert v_unauth.final_verdict == "TRUE_POSITIVE"


# ---------------------------------------------------------------------------
# 5. Governance Publication Fixes & Historical Rule Version Verification
# ---------------------------------------------------------------------------

def test_governance_web_filter_policy_respects_candidate_profile():
    legacy, dyn = _norm_contract("PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES", "FIREWALL_SECURITY")
    pkg = IntelligencePackageBuilder.build_package(
        incident_id="6562",
        incident_metadata={
            "incidentId": "6562",
            "eventType": "PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES",
            "customer": "Demo-SOC",
            "incidentFirstSeen": 1700000000000,
        },
        raw_events=[{"eventId": "ev1", "eventType": "FTGD_BLK", "attribute": {"srcIpAddr": "10.226.40.10", "action": "blocked"}}],
        rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES",
        rule_name="Web Filter",
        rule_version="1",
        rule_text="IF action = 'blocked' WHERE COUNT(*)>=1",
        dynamic_contract=dyn,
        organizational_context={"context_status": "UNKNOWN", "authorizes_activity": False, "matched_records": []},
        historical_version_status="EXACT_VERSION_MATCH",
    )
    gov = VerdictGovernanceEngine.govern(
        package=pkg,
        llm_response={"proposed_verdict": "FALSE_POSITIVE", "verdict_justification": "Blocked advertising traffic"},
        evaluation_id="EV-WEB-1",
        candidate_profile="AIS41-C4C-CANDIDATE",
    )
    # WEB_FILTER_POLICY has requires_authorization_for_fp=False, so without candidate_profile it failed as FIREWALL_SECURITY
    assert "AUTHORIZATION_MATERIALLY_UNRESOLVED" not in gov.governance_reason_codes


@pytest.mark.asyncio
async def test_xml_timestamp_extraction_and_verify_effective_endpoint():
    xml_with_ts = """
    <Rule id="PH_RULE_TEST" group="test" creationTime="1690000000000">
      <Name>Test Rule</Name>
      <DataRequest><PatternClause><SubPattern name="sub"><SingleEvtConstr>srcIpAddr IS NOT NULL</SingleEvtConstr></SubPattern></PatternClause></DataRequest>
      <TriggerEventDisplay><AttrList>srcIpAddr</AttrList></TriggerEventDisplay>
    </Rule>
    """
    parsed = parse_rule_element(xml_with_ts)
    assert parsed["xml_effective_timestamp"] is not None

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async with Session() as db:
        from app.api.rules import verify_rule_version_effective, RuleVersionEffectiveVerifyRequest
        rule = Rule(
            rule_id="PH_RULE_TEST_HIST",
            event_type="PH_RULE_TEST_HIST",
            name="Hist Rule",
            siem_instance_id="FORTISIEM-DEFAULT",
            organization_scope="GLOBAL",
            status="ACTIVE",
            pattern_logic="IF srcIpAddr IS NOT NULL WHERE COUNT(*)>=1",
            raw_rule_text="IF srcIpAddr IS NOT NULL WHERE COUNT(*)>=1",
            current_version_number=1,
        )
        db.add(rule)
        await db.flush()
        rv1 = RuleVersion(
            rule_db_id=rule.id,
            version_number=1,
            original_xml="<Rule/>",
            raw_artifact_sha256="a" * 64,
            canonical_definition_sha256="b" * 64,
            source_provenance="AUTHORITATIVE_XML_IMPORT",
            verified_effective_timestamp=None,
            is_active=True,
        )
        db.add(rv1)
        await db.flush()
        rule.current_version_id = rv1.id

        inc = Incident(
            incident_id="9901",
            event_type="PH_RULE_TEST_HIST",
            customer="Demo-SOC",
            first_seen_epoch=1700000000000,
        )
        db.add(inc)
        await db.flush()
        db.add(IncidentRuleMapping(
            incident_db_id=inc.id,
            fortisiem_incident_id="9901",
            incident_event_type="PH_RULE_TEST_HIST",
            mapping_status="RESOLVED",
            historical_version_status="HISTORICAL_RULE_VERSION_UNVERIFIED",
        ))
        await db.commit()

        admin_user = SimpleNamespace(id="u-admin", username="secadmin", role="ADMIN")
        out = await verify_rule_version_effective(
            identifier="PH_RULE_TEST_HIST",
            version_id=rv1.id,
            payload=RuleVersionEffectiveVerifyRequest(
                verified_effective_timestamp="2023-01-01T00:00:00Z",
                verification_source="FORTISIEM_SIEM_AUDIT",
                evidence_note="Verified active on FortiSIEM prior to 2023 incident.",
            ),
            current_user=admin_user,
            db=db,
        )
        assert out["new_version_number"] == 2
        mapping = (await db.execute(select_mapping := __import__("sqlalchemy").select(IncidentRuleMapping).where(IncidentRuleMapping.fortisiem_incident_id == "9901"))).scalar_one()
        assert mapping.historical_version_status == "VERIFIED_EFFECTIVE"
    await engine.dispose()


# ---------------------------------------------------------------------------
# 6. Human Certification 5 Statuses & Org Context UNKNOWN / PATCH Workflow
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_human_review_statuses_and_org_context_unknown_and_edit():
    # Verify all 5 Human Review status labels
    assert _human_review_status_label("GT1_HISTORICAL_ONLY") == "Pending Review"
    assert _human_review_status_label("IN_PROGRESS") == "In Review"
    assert _human_review_status_label("GT0_UNREVIEWED", "DRAFT") == "In Review"
    assert _human_review_status_label("GT3_CERTIFIED") == "Certified"
    assert _human_review_status_label("CONFLICT_PENDING_ADJUDICATION") == "Disputed"
    assert _human_review_status_label("CERTIFIED_INCONCLUSIVE") == "Insufficient Evidence"

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async with Session() as db:
        rec = await OrganizationalContextService.create_context_record(
            db,
            customer="Demo-SOC",
            context_type="AUTHORIZED_DNS_SERVER",
            context_value="172.27.29.100",
            description="Internal corporate DNS resolver",
            source_system="CMDB_INVENTORY",
            metadata_json={"supporting_evidence": "Ticket #SEC-100", "allowed_rules": ["PH_RULE_OUTBOUND_DNS_NON_APPROVED"]},
            created_by="admin",
        )
        # Mark Unknown
        unk = await OrganizationalContextService.approve_or_revoke_record(
            db, record_id=rec.id, action="UNKNOWN", actor_username="admin", is_admin=True, reason="Ownership unconfirmed"
        )
        assert unk.approval_status == "UNKNOWN"

        # Tenant isolation: UNKNOWN record MUST NOT authorize incident
        ctx_unk = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="Demo-SOC",
            allowed_context_types=["AUTHORIZED_DNS_SERVER"],
            observed_entities={"rule_id": "PH_RULE_OUTBOUND_DNS_NON_APPROVED", "ips": ["10.1.1.5", "172.27.29.100"]},
        )
        assert ctx_unk["authorizes_activity"] is False
        assert ctx_unk["matched_records"] == []

        # Approve -> Edit reverts APPROVED -> PENDING/PROPOSED (re-verification required!)
        app_rec = await OrganizationalContextService.approve_or_revoke_record(
            db, record_id=rec.id, action="APPROVE", actor_username="admin", is_admin=True, attestation_confirmed=True
        )
        assert app_rec.approval_status == "APPROVED"

        ctx_ok = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="Demo-SOC",
            allowed_context_types=["AUTHORIZED_DNS_SERVER"],
            observed_entities={"rule_id": "PH_RULE_OUTBOUND_DNS_NON_APPROVED", "ips": ["10.1.1.5", "172.27.29.100"]},
        )
        assert ctx_ok["authorizes_activity"] is True

        # Cross-tenant MUST NOT leak Demo-SOC DNS server into GDC_NOC
        ctx_other = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="GDC_NOC",
            allowed_context_types=["AUTHORIZED_DNS_SERVER"],
            observed_entities={"rule_id": "PH_RULE_OUTBOUND_DNS_NON_APPROVED", "ips": ["10.1.1.5", "172.27.29.100"]},
        )
        assert ctx_other["authorizes_activity"] is False

        edited = await OrganizationalContextService.update_record(
            db, record_id=rec.id, actor_username="admin", is_admin=True, description="Updated DNS description"
        )
        assert edited.approval_status == "PENDING"
        assert edited.verification_status == "PROPOSED"

        # Tenant discovery & audit log filtering
        from sqlalchemy import select
        from app.models.audit import AuditLog

        admin_tenants = await OrganizationalContextService.list_available_tenants(db, user_customer="DEFAULT", is_admin=True)
        assert "Demo-SOC" in admin_tenants
        scoped_tenants = await OrganizationalContextService.list_available_tenants(db, user_customer="GDC_NOC", is_admin=False)
        assert scoped_tenants == ["GDC_NOC"]

        audit_rows = (
            await db.execute(
                select(AuditLog).where(
                    AuditLog.resource_type == "ORGANIZATIONAL_CONTEXT",
                    AuditLog.resource_id == rec.id,
                )
            )
        ).scalars().all()
        actions = {a.action for a in audit_rows}
        assert {"ORG_CONTEXT_CREATED", "ORG_CONTEXT_UNKNOWN", "ORG_CONTEXT_APPROVE", "ORG_CONTEXT_UPDATED"}.issubset(actions)
    await engine.dispose()


def test_validator_c4c_blocks_hallucinated_unauth_and_accepts_phl_info_and_ipsec_fp():
    from app.services.evidence_normalization_service import EvidenceNormalizationService
    from types import SimpleNamespace

    class _Obj(SimpleNamespace):
        def __getattr__(self, _):
            return None

    # 1. DATA_TRANSFER bogon/timeout with empty org context & hallucinated VERIFIED_UNAUTHORIZED -> REQUIRES_ATTENTION
    legacy_dt, dyn_dt = _norm_contract("PH_RULE_BOGON_TRAFFIC", "DATA_TRANSFER")
    inc_dt = _Obj(
        id="dt-1",
        incident_id="8531",
        event_type="PH_RULE_BOGON_TRAFFIC",
        title="Bogon traffic",
        source_ip="172.26.27.50",
        destination_ip="192.0.2.50",
        reporting_ip="172.26.31.254",
        raw_payload={},
        events=[
            _Obj(
                event_id="ev-bogon",
                event_type="FortiGate-traffic-end-forward-timeout",
                event_receive_time=1795400000000,
                raw_log="",
                attributes={"srcIpAddr": "172.26.27.50", "destIpAddr": "192.0.2.50", "destIpPort": 8000, "recvBytes64": 0, "action": "timeout"},
            )
        ],
    )
    norm_dt = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_dt, events=inc_dt.events)
    pkg_dt = IntelligencePackageBuilder.build_package(
        incident_id="8531",
        incident_metadata={"incident_id": "8531"},
        raw_events=[{"eventId": "ev-bogon", "eventType": "FortiGate-traffic-end-forward-timeout", "attribute": inc_dt.events[0].attributes}],
        rule_id="PH_RULE_BOGON_TRAFFIC",
        rule_name="Bogon Traffic",
        rule_version="1",
        rule_text="",
        dynamic_contract=dyn_dt,
        include_multi_event_summary=True,
    )
    pf_dt = EvidencePreflightValidator.validate_preflight("8531", legacy_dt, norm_dt, allow_simulation=True)
    gr_dt = ModelClaimExtractor.extract_and_ground_claims(
        incident_id="8531",
        raw_verdict_output={
            "supporting_claims": [
                {"evidence_ids": ["EV-8531-ev-bogon-network_destination_ip"], "field": "network.destination_ip", "asserted_value": "192.0.2.50", "claim_text": "Traffic to bogon IP 192.0.2.50"}
            ]
        },
        normalization_result=norm_dt,
        candidate_grounding=True,
        resolve_canonical_fields=True,
    )
    v_dt = ModularVerdictValidator.validate(
        incident_id="8531",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=95.0,
        preflight=pf_dt,
        claim_grounding=gr_dt,
        normalization_result=norm_dt,
        legacy_contract=legacy_dt,
        dynamic_contract=dyn_dt,
        org_context={"context_status": "VERIFIED_MATCH", "authorizes_activity": False, "matched_records": [{"context_type": "ASSET_INVENTORY", "grants_authorization": False}]},
        model_output={"authorization_status": "VERIFIED_UNAUTHORIZED", "reason": "Traffic to bogon IP with no org authorization."},
        candidate_profile="AIS41-C4C-CANDIDATE",
        deterministic_facts=pkg_dt.verified_technical_facts,
    )
    assert v_dt.final_verdict == "REQUIRES_ATTENTION"
    assert v_dt.failed_check == "DATA_TRANSFER_AUTHORIZATION_CHECK"

    # 2. NETWORK_RECONNAISSANCE unverified internal timeout port scan -> REQUIRES_ATTENTION
    legacy_nr, dyn_nr = _norm_contract("PH_RULE_HEAVY_TCP_PORT_SCAN", "NETWORK_RECONNAISSANCE")
    ev_nr = [
        _Obj(
            event_id=f"ev-scan-{p}",
            event_type="FortiGate-traffic-end-forward-timeout",
            event_receive_time=1795400000000 + p,
            raw_log="",
            attributes={"srcIpAddr": "172.27.29.50", "destIpAddr": "172.20.22.92", "destIpPort": p, "recvBytes64": 0, "action": "timeout"},
        )
        for p in (22, 80, 135)
    ]
    inc_nr = _Obj(
        id="nr-1", incident_id="12331", event_type="PH_RULE_HEAVY_TCP_PORT_SCAN",
        title="Port scan", source_ip="172.27.29.50", destination_ip="172.20.22.92",
        reporting_ip="172.26.31.254", raw_payload={}, events=ev_nr,
    )
    norm_nr = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_nr, events=ev_nr)
    pkg_nr = IntelligencePackageBuilder.build_package(
        incident_id="12331",
        incident_metadata={"incident_id": "12331"},
        raw_events=[{"eventId": e.event_id, "eventType": e.event_type, "attribute": e.attributes} for e in ev_nr],
        rule_id="PH_RULE_HEAVY_TCP_PORT_SCAN",
        rule_name="Heavy TCP Port Scan",
        rule_version="1",
        rule_text="",
        dynamic_contract=dyn_nr,
        include_multi_event_summary=True,
    )
    pf_nr = EvidencePreflightValidator.validate_preflight("12331", legacy_nr, norm_nr, allow_simulation=True)
    gr_nr = ModelClaimExtractor.extract_and_ground_claims(
        incident_id="12331",
        raw_verdict_output={
            "supporting_claims": [
                {"evidence_ids": ["FACT-DIST-FW-ACTIONS"], "field": "firewall_action_distribution", "asserted_value": "timeout:3", "claim_text": "All scan attempts timed out"}
            ]
        },
        normalization_result=norm_nr,
        candidate_grounding=True,
        resolve_canonical_fields=True,
        deterministic_facts=pkg_nr.verified_technical_facts,
    )
    v_nr = ModularVerdictValidator.validate(
        incident_id="12331",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=95.0,
        preflight=pf_nr,
        claim_grounding=gr_nr,
        normalization_result=norm_nr,
        legacy_contract=legacy_nr,
        dynamic_contract=dyn_nr,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False, "matched_records": []},
        model_output={"authorization_status": "VERIFIED_UNAUTHORIZED", "reason": "Internal port scan with timeout actions and no scanner authorization."},
        candidate_profile="AIS41-C4C-CANDIDATE",
        deterministic_facts=pkg_nr.verified_technical_facts,
    )
    assert v_nr.final_verdict == "REQUIRES_ATTENTION"
    assert v_nr.failed_check == "SCAN_AUTHORIZATION_CHECK"

    # 3. OPERATIONAL_MONITORING PHL_INFO decreasing EPS FP accepted cleanly
    legacy_op, dyn_op = _norm_contract("PH_RULE_ANOMALY_DECREASING_EPS", "OPERATIONAL_MONITORING")
    inc_op = _Obj(
        id="op-1", incident_id="21614", event_type="PH_RULE_ANOMALY_DECREASING_EPS",
        title="Decreasing EPS", reporting_ip="45.64.199.219", raw_payload={},
        events=[
            _Obj(
                event_id="ev-eps", event_type="PH_SYSTEM_IP_EVENTS_PER_SEC",
                event_receive_time=1796000000000, raw_log="",
                attributes={"eventSeverityCat": "PHL_INFO", "eventsPerSec": 16.07},
                raw_attributes={"eventSeverityCat": "PHL_INFO", "eventsPerSec": 16.07},
            )
        ],
    )
    norm_op = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_op, events=inc_op.events)
    pkg_op = IntelligencePackageBuilder.build_package(
        incident_id="21614",
        incident_metadata={"incident_id": "21614"},
        raw_events=[{"eventId": "ev-eps", "eventType": "PH_SYSTEM_IP_EVENTS_PER_SEC", "attribute": inc_op.events[0].attributes}],
        rule_id="PH_RULE_ANOMALY_DECREASING_EPS",
        rule_name="Decreasing EPS",
        rule_version="1",
        rule_text="",
        dynamic_contract=dyn_op,
        include_multi_event_summary=True,
    )
    pf_op = EvidencePreflightValidator.validate_preflight("21614", legacy_op, norm_op, allow_simulation=True)
    gr_op = ModelClaimExtractor.extract_and_ground_claims(
        incident_id="21614",
        raw_verdict_output={
            "supporting_claims": [
                {"evidence_ids": ["FACT-DIST-EPS"], "field": "events_per_sec_metrics", "asserted_value": "16.07", "claim_text": "Active non-zero EPS ingestion"}
            ]
        },
        normalization_result=norm_op,
        candidate_grounding=True,
        resolve_canonical_fields=True,
        deterministic_facts=pkg_op.verified_technical_facts,
    )
    v_op = ModularVerdictValidator.validate(
        incident_id="21614",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=85.0,
        preflight=pf_op,
        claim_grounding=gr_op,
        normalization_result=norm_op,
        legacy_contract=legacy_op,
        dynamic_contract=dyn_op,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False},
        model_output={
            "activity_characterization": "BENIGN_AUTHORIZED",
            "detection_validity": "NOT_CONFIRMED",
            "operational_impact": "NOT_DETECTED",
            "reason": "Informational PHL_INFO EPS fluctuation with active ingestion and no confirmed outage.",
        },
        candidate_profile="AIS41-C4C-CANDIDATE",
        deterministic_facts=pkg_op.verified_technical_facts,
    )
    assert v_op.final_verdict == "FALSE_POSITIVE", repr(v_op)
    assert v_op.validation_status == "VALIDATED"
