"""
AIS 4.1 Cycle 4e Unit & Integrity Tests:
1. GT-3 & Conflict Metric Integrity:
   - Single-Review Coverage counts conflicts (since >=1 human review completed) while
     certified_accuracy_eligible_count strictly excludes CONFLICT_PENDING_ADJUDICATION.
   - ready_for_full_benchmark and provisional_gt2_benchmark_ready fail closed when conflicts > 0.
   - _load_latest_benchmark_statuses falls back to AIS32 IntelligenceExecutionRecord runs.
2. Evaluation Conflict Exclusion:
   - AIS32BenchmarkService.evaluate_run NEVER falls back to locked_reviews for
     CONFLICT_PENDING_ADJUDICATION items and excludes them from certified_gt3_metrics.
"""

from __future__ import annotations

import os
import sys

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.database import Base  # noqa: E402
from app.models.ais32_intelligence import IntelligenceExecutionRecord  # noqa: E402
from app.models.analyst_feedback import (  # noqa: E402
    AnalystVerdictReview,
    BenchmarkCohort,
    BenchmarkCohortItem,
)
from app.models.incident import Incident  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.ais32_benchmark_service import AIS32BenchmarkService  # noqa: E402
from app.services.ground_truth_certification_service import GroundTruthCertificationService  # noqa: E402


@pytest.mark.asyncio
async def test_cycle4e_certification_metric_integrity_and_conflict_exclusion():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with Session() as db:
        cohort = BenchmarkCohort(
            cohort_key="AIS_4_1_DEV20",
            name="DEV20",
            description="Test cohort",
            version="4.1",
            is_frozen=True,
            required_reviewers=1,
            excluded_from_learning=True,
        )
        db.add(cohort)
        await db.flush()

        inc1 = Incident(incident_id="101", title="Certified TP", severity="HIGH", customer="Demo-SOC", event_type="R1")
        inc2 = Incident(incident_id="102", title="Conflict Item", severity="MEDIUM", customer="GDC_NOC", event_type="R2")
        db.add_all([inc1, inc2])
        await db.flush()

        item1 = BenchmarkCohortItem(
            cohort_id=cohort.id,
            incident_db_id=inc1.id,
            fortisiem_incident_id="101",
            rule_id="R1",
            rule_name="R1",
            customer="Demo-SOC",
            eligibility_status="ELIGIBLE",
            certification_status="GT3_CERTIFIED",
            certified_verdict="TRUE_POSITIVE",
        )
        item2 = BenchmarkCohortItem(
            cohort_id=cohort.id,
            incident_db_id=inc2.id,
            fortisiem_incident_id="102",
            rule_id="R2",
            rule_name="R2",
            customer="GDC_NOC",
            eligibility_status="ELIGIBLE",
            certification_status="CONFLICT_PENDING_ADJUDICATION",
            certified_verdict=None,
        )
        db.add_all([item1, item2])
        await db.flush()

        # Two independent reviewers on both incidents (agree on 101, disagree on 102)
        db.add_all([
            AnalystVerdictReview(
                incident_id=inc1.id,
                rule_id="R1",
                reviewer_id="admin",
                analyst_verdict="TRUE_POSITIVE",
                analyst_notes="Confirmed TP",
                review_mode="BENCHMARK_CERTIFICATION",
                certification_round=1,
                is_locked=True,
                is_draft=False,
                excluded_from_learning=True,
            ),
            AnalystVerdictReview(
                incident_id=inc1.id,
                rule_id="R1",
                reviewer_id="analyst_b",
                analyst_verdict="TRUE_POSITIVE",
                analyst_notes="Confirmed TP",
                review_mode="BENCHMARK_CERTIFICATION",
                certification_round=1,
                is_locked=True,
                is_draft=False,
                excluded_from_learning=True,
            ),
            AnalystVerdictReview(
                incident_id=inc2.id,
                rule_id="R2",
                reviewer_id="admin",
                analyst_verdict="FALSE_POSITIVE",
                analyst_notes="Benign",
                review_mode="BENCHMARK_CERTIFICATION",
                certification_round=1,
                is_locked=True,
                is_draft=False,
                excluded_from_learning=True,
            ),
            AnalystVerdictReview(
                incident_id=inc2.id,
                rule_id="R2",
                reviewer_id="analyst_b",
                analyst_verdict="TRUE_POSITIVE",
                analyst_notes="Conflicting",
                review_mode="BENCHMARK_CERTIFICATION",
                certification_round=1,
                is_locked=True,
                is_draft=False,
                excluded_from_learning=True,
            ),
        ])

        # AIS32 execution records exist for both incidents
        db.add_all([
            IntelligenceExecutionRecord(
                run_id="run-1",
                run_key="AIS41-C4E-TEST",
                cohort_key="AIS_4_1_DEV20",
                mode="MODE_B",
                fortisiem_incident_id="101",
                incident_db_id=inc1.id,
                rule_id="R1",
                archetype="FIREWALL_SECURITY",
                contract_id="C1",
                contract_hash="ch1",
                policy_hash="ph1",
                wire_prompt_sha256="wp1",
                model_identifier="Qwen/Qwen3-14B-AWQ",
                execution_status="COMPLETED",
                raw_llm_verdict="TRUE_POSITIVE",
                validated_verdict="TRUE_POSITIVE",
                effective_operational_verdict="ANALYST_REVIEW",
                validator_status="VALIDATED",
                grounding_ratio=1.0,
            ),
            IntelligenceExecutionRecord(
                run_id="run-1",
                run_key="AIS41-C4E-TEST",
                cohort_key="AIS_4_1_DEV20",
                mode="MODE_B",
                fortisiem_incident_id="102",
                incident_db_id=inc2.id,
                rule_id="R2",
                archetype="DNS_SECURITY",
                contract_id="C2",
                contract_hash="ch2",
                policy_hash="ph2",
                wire_prompt_sha256="wp2",
                model_identifier="Qwen/Qwen3-14B-AWQ",
                execution_status="COMPLETED",
                raw_llm_verdict="FALSE_POSITIVE",
                validated_verdict="FALSE_POSITIVE",
                effective_operational_verdict="ANALYST_REVIEW",
                validator_status="VALIDATED",
                grounding_ratio=1.0,
            ),
        ])
        await db.commit()

        user = User(id="u-1", username="admin", role="Administrator", is_active=True)
        prog = await GroundTruthCertificationService._build_progress_counters(db, cohort, user)
        assert prog.total == 2
        assert prog.first_reviews_completed_count == 2
        assert prog.second_reviews_completed_count == 2
        assert prog.single_review_coverage_count == 2
        assert prog.gt3_certified == 1
        assert prog.gt3_certified_total_count == 1
        assert prog.conflict_pending_adjudication == 1
        assert prog.inference_eligible_count == 2
        assert prog.benchmark_eligible_count == 2
        assert prog.certified_accuracy_eligible_count == 1
        assert prog.benchmark_executed_count == 2
        assert prog.benchmark_completed_count == 2
        assert prog.ready_for_full_benchmark is False
        assert prog.provisional_gt2_benchmark_ready is False

        eval_res = await AIS32BenchmarkService.evaluate_run(db, run_key="AIS41-C4E-TEST", mode="MODE_B")
        assert eval_res["conflict_excluded_count"] == 1
        by_fid = {r["fortisiem_incident_id"]: r for r in eval_res["incident_results"]}
        assert by_fid["101"]["human_gt_verdict"] == "TRUE_POSITIVE"
        assert by_fid["101"]["gt_provenance_tier"] == "GT3_CERTIFIED"
        # Conflict item MUST NOT fall back to GT2_SINGLE_REVIEW
        assert by_fid["102"]["human_gt_verdict"] == "UNREVIEWED"
        assert by_fid["102"]["gt_provenance_tier"] == "CONFLICT_PENDING_ADJUDICATION"

        # Certified metrics score strictly 1/1 (101) and exclude 102
        assert eval_res["validated_app_metrics"]["human_certified_sample_count"] == 1
        assert eval_res["validated_app_metrics"]["selective_binary_accuracy_pct"] == 100.0
        assert eval_res["certified_gt3_metrics"]["certified_sample_count"] == 1
        assert eval_res["certified_gt3_metrics"]["conflict_excluded_incident_ids"] == ["102"]

    await engine.dispose()


@pytest.mark.asyncio
async def test_cycle4e_c4e_browsing_profile_and_safety_fail_closed():
    from app.models.incident import IncidentEvent
    from app.models.rule import Rule
    from app.schemas.dynamic_rule_contract import ContractApprovalState, DynamicRuleContract
    from app.schemas.evidence_contract import RuleEvidenceContract
    from app.services.evidence_normalization_service import EvidenceNormalizationService
    from app.services.evidence_preflight_validator import EvidencePreflightValidator
    from app.services.evidence_sufficiency_engine import EvidenceSufficiencyEngine, PreLLMEvidenceSufficiencyState
    from app.services.intelligence_package_builder import IntelligencePackageBuilder
    from app.services.model_claim_extractor import ModelClaimExtractor
    from app.services.modular_verdict_validator import ModularVerdictValidator
    from app.services.universal_prompt_engine import UniversalPromptEngine

    rule_scan = Rule(
        id="r-host-scan",
        rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN",
        name="Heavy TCP Host Scan",
        event_type="PH_RULE_HEAVY_TCP_HOST_SCAN",
        severity="MEDIUM",
        description="Detects host scan across many destination IPs",
        raw_rule_text="COUNT(DISTINCT destIpAddr) >= 200",
        pattern_logic="IF COUNT(DISTINCT destIpAddr) >= 200",
        parsed_metadata={"category": "Network", "sub_category": "Reconnaissance"},
    )
    events_browse = [
        IncidentEvent(
            event_id=f"ev-b-{i}",
            event_type="FortiGate-traffic-end-forward-client-rst",
            event_receive_time=1796000000000 + i * 1000,
            raw_log="",
            attributes={
                "srcIpAddr": "172.25.27.98",
                "destIpAddr": f"13.107.139.{10 + i}",
                "destIpPort": 443,
                "service": "Browsing",
                "action": "server-rst" if i == 0 else ("timeout" if i == 1 else "client-rst"),
                "sentBytes64": 2000,
                "recvBytes64": 50000,
            },
        )
        for i in range(25)
    ]
    inc_browse = Incident(
        id="db-8562",
        incident_id="8562",
        title="Heavy TCP Host Scan",
        event_type="PH_RULE_HEAVY_TCP_HOST_SCAN",
        severity="MEDIUM",
        customer="GDC_NOC",
        reporting_ip="45.64.199.219",
        reporting_device="HOST-45.64.199.219",
        source_ip="172.25.27.98",
        first_seen_epoch=1796000000000,
        last_seen_epoch=1796000060000,
        created_at_epoch=1796000000000,
        raw_payload={"incidentCount": 100},
        events=events_browse,
        rule=rule_scan,
    )
    dyn_scan = DynamicRuleContract(
        contract_id="CTR-SCAN",
        fortisiem_rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN",
        rule_name="Heavy TCP Host Scan",
        source_vendor="FortiSIEM",
        rule_archetype="NETWORK_RECONNAISSANCE",
        detection_objective="Detect host scans",
        rule_definition_hash="h-scan",
        contract_version=1,
        approval_state=ContractApprovalState.APPROVED,
        is_supported_rule=True,
        mandatory_evidence_fields=["security.event_type", "network.source_ip"],
        optional_evidence_fields=[],
        thresholds={"distinct_dest_ips": 200},
    )
    leg_scan = RuleEvidenceContract(
        contract_id="CTR-SCAN",
        rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN",
        rule_name="Heavy TCP Host Scan",
        rule_category="NETWORK_RECONNAISSANCE",
        mandatory_evidence_fields=["security.event_type", "network.source_ip"],
        optional_evidence_fields=[],
        prohibited_assumptions=[],
    )

    composed = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc_browse,
        rule=rule_scan,
        contract=dyn_scan,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False, "matched_records": []},
        fortisiem_incident_id="8562",
        candidate_profile="AIS41-C4E-CANDIDATE",
    )
    assert composed["prompt_version"] == "AIS41_C4E_TRUSTWORTHY_v4.1-c4e-trustworthy"
    assert not composed["overflow_error"]
    assert "Deterministic Browsing Telemetry Profile: VERIFIED" in composed["sys_prompt"]
    assert "NON-BLOCKING" in composed["sys_prompt"]

    # Verify validator accepts grounded Browsing FALSE_POSITIVE under AIS41-C4E-CANDIDATE
    norm_b = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_browse, events=events_browse)
    pf_b = EvidencePreflightValidator.validate_preflight("8562", leg_scan, norm_b, allow_simulation=True)
    pkg_b = composed["intelligence_package"]
    gr_b = ModelClaimExtractor.extract_and_ground_claims(
        "8562",
        {
            "supporting_claims": [
                {
                    "field": "service_distribution",
                    "asserted_value": "Browsing:25",
                    "claim_text": "All 25 observed flows used service Browsing on port 443.",
                    "evidence_ids": ["FACT-DIST-SERVICES"],
                },
                {
                    "field": "bytes_received_total",
                    "asserted_value": "1250000",
                    "claim_text": "Substantial bidirectional web response traffic (1,250,000 bytes received).",
                    "evidence_ids": ["FACT-DIST-BYTES-RECV"],
                },
            ]
        },
        norm_b,
        candidate_grounding=True,
        deterministic_facts=pkg_b.verified_technical_facts,
        resolve_canonical_fields=True,
    )
    v_b = ModularVerdictValidator.validate(
        incident_id="8562",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=90.0,
        preflight=pf_b,
        claim_grounding=gr_b,
        normalization_result=norm_b,
        legacy_contract=leg_scan,
        dynamic_contract=dyn_scan,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False},
        model_output={
            "detection_validity": "NOT_CONFIRMED",
            "activity_characterization": "BENIGN_AUTHORIZED",
            "authorization_status": "NOT_APPLICABLE",
            "operational_impact": "NOT_DETECTED",
            "reason": "Observed traffic is permitted HTTPS Browsing on port 443 with 1.25 MB received and <=8% transient teardowns.",
        },
        candidate_profile="AIS41-C4E-CANDIDATE",
        deterministic_facts=pkg_b.verified_technical_facts,
    )
    assert v_b.final_verdict == "FALSE_POSITIVE", repr(v_b)

    # Verify restricted-port timeout scan (12331-like) STILL fails closed (NOT browsing FP)
    events_restricted = [
        IncidentEvent(
            event_id=f"ev-r-{i}",
            event_type="FortiGate-traffic-end-forward-timeout",
            event_receive_time=1796000000000 + i * 1000,
            raw_log="",
            attributes={
                "srcIpAddr": "172.27.29.50",
                "destIpAddr": "172.20.22.92",
                "destIpPort": port,
                "service": "SSH" if port == 22 else "SMB",
                "action": "timeout",
                "sentBytes64": 48,
                "recvBytes64": 0,
            },
        )
        for i, port in enumerate([21, 22, 23, 135, 445])
    ]
    inc_restr = Incident(
        id="db-12331",
        incident_id="12331",
        title="Heavy TCP Port Scan",
        event_type="PH_RULE_HEAVY_TCP_PORT_SCAN",
        severity="MEDIUM",
        customer="Demo-SOC",
        source_ip="172.27.29.50",
        events=events_restricted,
        rule=rule_scan,
    )
    norm_r = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_restr, events=events_restricted)
    pkg_r = IntelligencePackageBuilder.build_package(
        incident_id="12331",
        incident_metadata={"incident_id": "12331"},
        raw_events=[{"eventId": e.event_id, "eventType": e.event_type, "attribute": e.attributes} for e in events_restricted],
        rule_id="PH_RULE_HEAVY_TCP_PORT_SCAN",
        rule_name="Heavy TCP Port Scan",
        rule_version="1",
        rule_text="",
        dynamic_contract=dyn_scan,
        include_multi_event_summary=True,
    )
    suff_r = EvidenceSufficiencyEngine.assess_pre_llm_sufficiency(
        archetype="NETWORK_RECONNAISSANCE",
        rule_id="PH_RULE_HEAVY_TCP_PORT_SCAN",
        norm_result=norm_r,
        intel_package=pkg_r,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False, "matched_records": []},
        contract=dyn_scan,
    )
    assert suff_r.signals["is_browsing_fp"] is False
    assert suff_r.authorization_relevant is True
    assert suff_r.sufficiency_state == PreLLMEvidenceSufficiencyState.INSUFFICIENT

