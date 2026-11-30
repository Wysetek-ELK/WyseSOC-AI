"""
AIS 3.4 FAST-TRACK — Targeted Regression, Token Compaction, Ground Truth Hygiene,
and Hybrid Governance Optimization Tests.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import (
    BenchmarkCohort,
    BenchmarkCohortItem,
    HistoricalGroundTruth,
    Incident,
    Rule,
)
from app.schemas.dynamic_rule_contract import DynamicRuleContract
from app.schemas.intelligence_package import GovernanceAction, GovernedClassification
from app.services.ais32_benchmark_service import AIS32BenchmarkService, AIS_3_3_PILOT_COHORT_ID
from app.services.fortisiem_service import FortiSIEMService
from app.services.intelligence_package_builder import IntelligencePackageBuilder
from app.services.model_provider.openai_compatible import robust_parse_model_verdict_json
from app.services.universal_prompt_engine import UniversalPromptEngine
from app.services.verdict_governance_engine import VerdictGovernanceEngine


def test_pytest_fortisiem_state_isolated_from_repo():
    path = FortiSIEMService._state_file_path()
    assert "SOC-AI-Agent" not in path or os.environ.get("FORTISIEM_CONFIG_STATE_FILE") == path
    assert path.endswith(".json")


def test_robust_parse_model_verdict_json_extracts_confidence():
    raw = '{"verdict": "FALSE_POSITIVE", "confidence": 88.0, "reason": "Benign admin scan'
    parsed, err = robust_parse_model_verdict_json(raw)
    assert err is None
    assert parsed is not None
    assert parsed["verdict"] == "FALSE_POSITIVE"
    assert parsed["confidence"] == 88.0
    assert parsed["_truncated_output"] is True


@pytest.mark.asyncio
async def test_mode_b_658_record_compaction_fits_under_7168_tokens():
    evs = [
        SimpleNamespace(
            event_id=f"EV_{i}",
            event_type="FTNT-FGT-100001001",
            event_receive_time=1795000000000 + i * 1000,
            raw_log=("syslog " + "X" * 300),
            attributes={
                "srcIpAddr": "10.1.1.5",
                "destIpAddr": "198.51.100.10",
                "action": "blocked",
                "catdesc": "Content Delivery",
                **{f"extra_{j}": f"payload_value_{i}_{j}_" + ("Z" * 40) for j in range(28)},
            },
        )
        for i in range(20)
    ]
    inc = SimpleNamespace(
        id="db-106-test",
        incident_id="106",
        title="Website Policy Violation: Same Source Same Destination",
        severity="MEDIUM",
        category="Firewall",
        subcategory="Web Filter",
        reporting_device="FGT-EDGE-01",
        reporting_ip="172.16.0.1",
        source_ip="10.1.1.5",
        event_type="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        first_seen_epoch=1795000000000,
        last_seen_epoch=1795000019000,
        created_at_epoch=1795000000000,
        customer="DEFAULT",
        raw_payload={},
        events=evs,
    )
    rule = SimpleNamespace(
        rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        name="Website Policy Violation: Same Source Same Destination",
        event_type="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        severity="MEDIUM",
        description="Detects repeated web policy violations from same source to same destination.",
        pattern_logic="IF Event Type IN (PH_DEV_MON_NET_WEB_ACCESS_DENIED) WHERE COUNT(Matched Events) >= 2 GROUP BY Source IP, Destination IP",
        raw_rule_text="",
    )
    contract = DynamicRuleContract(
        contract_id="CTR-WEB-01",
        fortisiem_rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        rule_name=rule.name,
        rule_archetype="FIREWALL_SECURITY",
        rule_definition_hash="hash-web-01",
        detection_objective="Detect repeated web policy violations",
        mandatory_evidence_fields=["network.source_ip", "security.event_type", "event.timestamp"],
    )
    res = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc,
        rule=rule,
        contract=contract,
        max_context_tokens=8192,
        max_completion_tokens=1024,
        verify_remote_tokenize=False,
    )
    assert res["overflow_error"] is None
    assert res["wire_token_audit"]["token_count"] <= 7168
    assert res["evidence_audit"]["included_evidence_count"] >= 1


def test_governance_accepts_grounded_fp_on_partial_rule_and_unmapped_filter_without_deficit():
    # 1. Partial metadata-only rule with UNKNOWN pagination and grounded FP -> ACCEPT
    partial_contract = DynamicRuleContract(
        contract_id="CTR-DNS-META",
        fortisiem_rule_id="PH_RULE_EXCESS_DNS_QUERY",
        rule_name="Excess DNS Queries",
        rule_archetype="NETWORK_RECONNAISSANCE",
        rule_definition_hash="hash-dns-meta",
        detection_objective="Detect anomalous DNS query bursts",
        mandatory_evidence_fields=["network.source_ip", "security.event_type"],
    )
    pkg_partial = IntelligencePackageBuilder.build_package(
        incident_id="INC-META-FP",
        incident_metadata={"incidentId": "INC-META-FP", "title": "Excess DNS Queries"},
        raw_events=[{"eventId": "E1", "eventType": "DNS-QUERY", "srcIpAddr": "10.0.0.10", "eventTime": 1700000000000000000}],
        rule_id="PH_RULE_EXCESS_DNS_QUERY",
        rule_name="Excess DNS Queries",
        rule_version="1",
        rule_text="",
        dynamic_contract=partial_contract,
    )
    gov_partial = VerdictGovernanceEngine.govern(
        package=pkg_partial,
        llm_response={
            "proposed_verdict": "FALSE_POSITIVE",
            "verdict_justification": "Observed DNS queries from 10.0.0.10 target internal corporate DNS resolver.",
        },
        requires_authorization_check=False,
        detection_objective_established=False,
    )
    assert gov_partial.governance_action == GovernanceAction.ACCEPT
    assert gov_partial.governed_verdict == GovernedClassification.FALSE_POSITIVE

    # 2. Supported rule with unmapped raw eventType AND zero threshold deficit -> ACCEPT
    supp_rule_txt = "IF Event Type = PH_DEV_MON_NET_WEB_ACCESS_DENIED WHERE COUNT(Matched Events) >= 2 GROUP BY Source IP"
    supp_evs = [
        {"eventId": "E1", "eventType": "FTNT-FGT-100001001", "srcIpAddr": "10.1.1.5", "destIpAddr": "198.51.100.2", "eventTime": 1700000000000000000},
        {"eventId": "E2", "eventType": "FTNT-FGT-100001001", "srcIpAddr": "10.1.1.5", "destIpAddr": "198.51.100.2", "eventTime": 1700000010000000000},
    ]
    pkg_unmapped = IntelligencePackageBuilder.build_package(
        incident_id="INC-UNMAPPED-FP",
        incident_metadata={"incidentId": "INC-UNMAPPED-FP", "title": "Web Pol"},
        raw_events=supp_evs,
        rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        rule_name="Web Pol",
        rule_version="1",
        rule_text=supp_rule_txt,
    )
    gov_unmapped = VerdictGovernanceEngine.govern(
        package=pkg_unmapped,
        llm_response={
            "proposed_verdict": "FALSE_POSITIVE",
            "verdict_justification": "Traffic from 10.1.1.5 to benign CDN was cleanly blocked by policy.",
        },
    )
    assert gov_unmapped.governance_action == GovernanceAction.ACCEPT
    assert gov_unmapped.governed_verdict == GovernedClassification.FALSE_POSITIVE

    # 3. Supported rule WITH positive threshold deficit (1 < 5) must STILL replace to ANALYST_REVIEW
    deficit_rule = "IF Event Type = FTNT-FGT-100001001 WHERE COUNT(DISTINCT Source IP) >= 5 GROUP BY Destination IP"
    pkg_deficit = IntelligencePackageBuilder.build_package(
        incident_id="INC-DEFICIT",
        incident_metadata={"incidentId": "INC-DEFICIT", "title": "Many Src"},
        raw_events=supp_evs[:1],
        rule_id="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST",
        rule_name="Many Src",
        rule_version="1",
        rule_text=deficit_rule,
        verified_event_type_map={"FTNT-FGT-100001001": "FTNT-FGT-100001001"},
    )
    gov_deficit = VerdictGovernanceEngine.govern(
        package=pkg_deficit,
        llm_response={"proposed_verdict": "TRUE_POSITIVE", "verdict_justification": "Likely attack."},
    )
    assert gov_deficit.governance_action == GovernanceAction.REPLACE
    assert gov_deficit.governed_verdict == GovernedClassification.ANALYST_REVIEW


@pytest.mark.asyncio
async def test_dev_cohort_excludes_ml_generated_labels_and_pilot_gate_enforces_gt2():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with async_session() as db:
        r = Rule(rule_id="R-DEV", name="Dev Rule", event_type="R-DEV", severity="MEDIUM")
        db.add(r)
        await db.flush()

        inc_ml = Incident(
            incident_id="INC-ML-1",
            title="ML Label",
            event_type="R-DEV",
            raw_payload={"incidentId": "INC-ML-1", "rawEvents": [{"eventId": "E1", "srcIpAddr": "10.0.0.1"}]},
            rule_id=r.id,
        )
        inc_hu = Incident(
            incident_id="INC-HU-1",
            title="Human Label",
            event_type="R-DEV",
            raw_payload={"incidentId": "INC-HU-1", "rawEvents": [{"eventId": "E2", "srcIpAddr": "10.0.0.2"}]},
            rule_id=r.id,
        )
        db.add_all([inc_ml, inc_hu])
        await db.flush()
        db.add_all([
            HistoricalGroundTruth(incident_id=inc_ml.id, resolution="True Positive", is_ml_generated=True),
            HistoricalGroundTruth(
                incident_id=inc_hu.id,
                resolution="False Positive",
                is_ml_generated=False,
                cleared_user="analyst1",
                cleared_reason="Verified benign scan",
            ),
        ])
        coh_pilot = BenchmarkCohort(cohort_key=AIS_3_3_PILOT_COHORT_ID, name="Pilot", version="3.3", is_frozen=True)
        db.add(coh_pilot)
        await db.flush()
        db.add(BenchmarkCohortItem(
            cohort_id=coh_pilot.id,
            incident_db_id=inc_hu.id,
            fortisiem_incident_id="INC-HU-1",
            rule_id="R-DEV",
            certification_status="GT0_UNREVIEWED",
        ))
        await db.commit()

        dev_res = await AIS32BenchmarkService.build_development_cohort(db)
        assert dev_res["labeled_count"] == 1
        assert dev_res["unlabeled_count"] == 1

        # Provisional GT-2 override MUST still block GT0_UNREVIEWED items!
        with pytest.raises(ValueError, match="Provisional GT-2 benchmark blocked"):
            await AIS32BenchmarkService.execute_mode_run(
                db,
                cohort_key=AIS_3_3_PILOT_COHORT_ID,
                mode="MODE_B",
                allow_provisional_gt2=True,
                transport_override=None,
            )

    await engine.dispose()


@pytest.mark.asyncio
async def test_incident_106_token_expansion_fix_and_stage_breakdown():
    """
    Reproduces Incident 106 FortiGate web-filter log characteristics:
    - 100 events with reporting devname='FGT-EDGE' and 100 distinct web target 'hostname' domains.
    Verifies NO 100-line device_identity conflict explosion, NO 200x duplicate event.timestamp in
    critical_evidence_dropped, 9-stage token measurements populated, and fits safely under 7,168/7,424 tokens.
    """
    from app.models.incident import Incident
    from app.models.rule import Rule
    from app.services.rule_intelligence_engine import RuleIntelligenceEngine
    from app.services.universal_prompt_engine import UniversalPromptEngine

    rule = Rule(
        id="r-106",
        rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        name="Web Policy Violation: Same Src Same Dest",
        event_type="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        pattern_logic="COUNT(*) >= 5 GROUP BY srcIpAddr, destIpAddr",
    )
    raw_events = [
        {
            "eventId": f"EV106-{i:03d}",
            "deviceTime": f"2026-11-30T10:{i // 60:02d}:{i % 60:02d}Z",
            "devname": "FGT-EDGE",
            "hostname": f"cdn-{i}.example-web.test",
            "srcIpAddr": "10.20.30.40",
            "destIpAddr": "198.51.100.77",
            "destPort": 443,
            "action": "blocked",
            "url": f"https://cdn-{i}.example-web.test/asset/{i}",
        }
        for i in range(100)
    ]
    inc = Incident(
        id="db-106",
        incident_id="106",
        event_type="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        title="Web Policy Violation 106",
        reporting_device="FGT-EDGE",
        raw_payload={"incidentId": "106", "rawEvents": raw_events},
    )
    contract = RuleIntelligenceEngine.build_dynamic_contract(rule=rule)
    composed = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc,
        rule=rule,
        contract=contract,
        org_context={"context_status": "NONE_MATCHED", "matched_records": [], "authorizes_activity": False},
        fortisiem_incident_id="106",
        max_context_tokens=8192,
        max_completion_tokens=768,
        verify_remote_tokenize=False,
    )
    assert composed["overflow_error"] is None
    wta = composed["wire_token_audit"]
    assert wta["total_prompt_tokens"] < 7168
    assert composed["evidence_audit"]["actual_wire_token_count"] < 7168
    assert wta["reserved_completion_tokens"] == 768
    dropped = composed["evidence_audit"]["critical_evidence_dropped"]
    assert len(dropped) == len(set(dropped)), "critical_evidence_dropped must contain unique source_field names"
    assert composed["sys_prompt"].count("CONFLICT:") <= 6
    stages = wta.get("stage_token_breakdown") or {}
    for k in (
        "original_raw_evidence_tokens",
        "canonical_evidence_tokens",
        "rule_intelligence_tokens",
        "organizational_context_tokens",
        "system_prompt_tokens",
        "user_prompt_tokens",
        "serialized_provider_request_tokens",
        "actual_wire_tokens",
        "reserved_completion_budget",
    ):
        assert k in stages and isinstance(stages[k], int)


@pytest.mark.asyncio
async def test_benchmark_overflow_and_failure_accounting_separation():
    """
    Verifies upstream CONTEXT_OVERFLOW & FAILED executions are NEVER reported as ACCEPT/PUBLISHED
    and compute_full_metrics / compute_governance_effectiveness separate upstream failures,
    model abstentions, governance abstentions, and operational routing fallbacks cleanly.
    """
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from app.database import Base
    from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
    from app.models.incident import HistoricalGroundTruth, Incident
    from app.models.rule import Rule
    from app.services.ais32_benchmark_service import AIS32BenchmarkService, AIS_3_2_DEVELOPMENT_COHORT_ID

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with Session() as db:
        r = Rule(
            id="r-acc",
            rule_id="PH_RULE_ACC_TEST",
            name="Accounting Test Rule",
            event_type="PH_RULE_ACC_TEST",
            pattern_logic="COUNT(*) >= 2 GROUP BY srcIpAddr",
        )
        r_ovf = Rule(
            id="r-ovf",
            rule_id="PH_RULE_ACC_OVF",
            name="Ovf " + ("ruleword " * 350),
            event_type="PH_RULE_ACC_OVF",
            pattern_logic="COUNT(*) >= 2 GROUP BY srcIpAddr",
        )
        db.add_all([r, r_ovf])
        await db.flush()
        coh = BenchmarkCohort(cohort_key=AIS_3_2_DEVELOPMENT_COHORT_ID, name="Dev", version="3.2")
        db.add(coh)
        await db.flush()

        for fid, r_obj in (("INC-OVF", r_ovf), ("INC-FAIL", r), ("INC-ABS", r)):
            inc = Incident(
                id=f"db-{fid}",
                incident_id=fid,
                title=f"Title {fid}",
                event_type=r_obj.event_type,
                raw_payload={
                    "incidentId": fid,
                    "rawEvents": [{"eventId": f"{fid}-E0", "srcIpAddr": "10.1.1.1", "destIpAddr": "198.51.100.1"}],
                },
                rule_id=r_obj.id,
            )
            db.add(inc)
            await db.flush()
            db.add(
                HistoricalGroundTruth(
                    incident_id=inc.id,
                    resolution="False Positive",
                    cleared_user="",
                    cleared_reason="Test",
                    is_ml_generated=False,
                )
            )
            db.add(
                BenchmarkCohortItem(
                    cohort_id=coh.id,
                    incident_db_id=inc.id,
                    fortisiem_incident_id=fid,
                    rule_id=r_obj.rule_id,
                    certified_verdict="FALSE_POSITIVE",
                    certification_status="DEV_LABELED",
                )
            )
        await db.commit()

        async def _fake_transport(*, user_content: str, **kwargs):
            if "INC-FAIL" in user_content:
                return {"ok": False, "error_message": "Simulated upstream timeout", "latency_ms": 50.0}
            return {
                "ok": True,
                "raw_response_text": (
                    '{"verdict":"REQUIRES_ATTENTION","confidence":25,'
                    '"threat_likelihood":"UNKNOWN","reason":"Unverified",'
                    '"rule_criteria_assessment":"Evaluated","supporting_claims":[],'
                    '"evidence_references":[],"missing_decisive_evidence":["auth"],'
                    '"contradictory_evidence":[],"recommended_action":"Review",'
                    '"uncertainty_reasons":["Insufficient evidence"],"analyst_questions":[]}'
                ),
                "prompt_tokens": 1800,
                "completion_tokens": 60,
                "latency_ms": 100.0,
                "finish_reason": "stop",
                "model_returned": "Qwen/Qwen3-14B-AWQ",
            }

        # Force context overflow ONLY on INC-OVF (>3,800 tokens), while INC-FAIL & INC-ABS fit (~3,132 <= 3,800)
        await AIS32BenchmarkService.execute_mode_run(
            db,
            cohort_key=AIS_3_2_DEVELOPMENT_COHORT_ID,
            mode="MODE_B",
            run_key="RUN-ACC-TEST",
            max_context_tokens=4000,
            max_completion_tokens=200,
            transport_override=_fake_transport,
            allow_repair_retry=False,
        )
        ev = await AIS32BenchmarkService.evaluate_run(db, run_key="RUN-ACC-TEST", mode="MODE_B")
        raw_m = ev["raw_llm_metrics"]
        eff_m = ev["effective_operational_metrics"]
        assert raw_m["successful_inference_requests"] == 1
        assert raw_m["failed_inference_requests"] == 2
        assert raw_m["context_budget_rejection_count"] == 1
        assert raw_m["inference_execution_failure_count"] == 1
        assert raw_m["model_abstention_count"] == 1
        assert eff_m["published_verdict_count"] + eff_m["governance_hold_count"] == 1
        assert eff_m["not_issued_count"] == 2 + eff_m["governance_hold_count"]
        assert raw_m["selective_binary_accuracy_pct"] is None
        assert "selective_binary_accuracy_pct:UNDEFINED" in raw_m["undefined_metrics"]
        # Unverified DEV_LABELED (`cleared_user=""`, `cleared_reason="Test"`) MUST NOT count as verified GT!
        assert raw_m["binary_gt_incidents"] == 0
        assert all(
            r["gt_provenance_tier"] == "DEV_DIAGNOSTIC" and r["human_gt_verdict"] == "UNREVIEWED"
            for r in ev["incident_results"]
        )

        gov_eff = AIS32BenchmarkService.compute_governance_effectiveness(ev["incident_results"])
        assert gov_eff["total_submitted"] == 3
        assert gov_eff["total_evaluated"] == 1
        assert gov_eff["completed_evaluated"] == 1
        assert gov_eff["upstream_inference_failures"] == 2
        assert gov_eff["context_budget_rejections"] == 1
        assert gov_eff["incorrect_verdicts_retained"] == 0
        ovf_tr = next(t for t in gov_eff["transitions"] if t["incident_id"] == "INC-OVF")
        assert ovf_tr["governance_eligible"] is False
        assert ovf_tr["governance_action"] == "NOT_APPLICABLE_UPSTREAM_FAILURE"
        assert ovf_tr["mode_b_raw"] == "NOT_EXECUTED_CONTEXT_OVERFLOW"
        assert ovf_tr["mode_c_governed"] == "NOT_ISSUED"
        assert ovf_tr["publication_status"] == "NOT_ISSUED"
        assert ovf_tr["operational_routing_fallback"] == "ANALYST_REVIEW_REQUIRED"

    await engine.dispose()


@pytest.mark.asyncio
async def test_acceptance_thresholds_persistence_and_run_status_api(client, db_session, admin_token):
    """
    Verifies AIS 3.3 threshold approval starts unapproved without forged AuditLog records,
    persists real owner APPROVE/REVOKE decisions cleanly, and exposes /runs/{run_key}/status.
    """
    headers = {"Authorization": f"Bearer {admin_token}"}
    r0 = await client.get("/api/ais32/acceptance-thresholds", headers=headers)
    assert r0.status_code == 200
    assert r0.json()["status"] == "PROPOSED_PENDING_OWNER_APPROVAL"
    assert r0.json()["persisted_in_db"] is False

    r_app = await client.post(
        "/api/ais32/acceptance-thresholds/decision",
        headers=headers,
        json={"decision": "APPROVE", "notes": "Verified owner sign-off"},
    )
    assert r_app.status_code == 200
    assert r_app.json()["status"] == "APPROVED"
    assert r_app.json()["persisted_in_db"] is True
    assert r_app.json()["approved_by"]

    r_ov = await client.get("/api/ais32/overview", headers=headers)
    assert r_ov.status_code == 200
    assert r_ov.json()["threshold_approval_status"] == "APPROVED"

    r_st = await client.get("/api/ais32/runs/NONEXISTENT-RUN-STATUS/status", headers=headers)
    assert r_st.status_code == 200
    assert r_st.json()["status"] == "PENDING"


@pytest.mark.asyncio
async def test_fortigate_many_src_same_dest_deficit_stays_unknown_and_abstains():
    """
    PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST requires >=5 distinct sources; when 3 distinct
    sources are supplied (deficit=2), deterministic trigger validity MUST stay UNKNOWN.
    """
    from app.models.incident import Incident, IncidentEvent
    from app.models.rule import Rule
    from app.schemas.intelligence_package import ThreeValuedStatus
    from app.services.intelligence_package_builder import IntelligencePackageBuilder
    from app.services.rule_intelligence_engine import RuleIntelligenceEngine

    from app.services.universal_prompt_engine import UniversalPromptEngine

    rule = Rule(
        id="r-fg-many",
        rule_id="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST",
        name="Web Policy Violation Many Src Same Dest",
        event_type="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST",
        pattern_logic=(
            "IF\n  Event Type IN (PH_DEV_MON_NET_WEB_ACCESS_DENIED, FortiGate-webfilter-block)\n"
            "WHERE\n  COUNT(DISTINCT Source IP) >= 5\nGROUP BY\n  Destination IP\nTime window:\n  60 minutes"
        ),
    )
    inc = Incident(
        id="db-fg-3",
        incident_id="INC-FG-3",
        event_type="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST",
        title="Web Policy Violation",
        raw_payload={"incidentId": "INC-FG-3"},
        events=[
            IncidentEvent(
                incident_id="db-fg-3",
                event_id=f"E{i}",
                event_type="FortiGate-webfilter-block",
                attributes={
                    "eventType": "FortiGate-webfilter-block",
                    "srcIpAddr": f"10.0.0.{i}",
                    "destIpAddr": "198.51.100.2",
                },
            )
            for i in (1, 2, 3)
        ],
    )
    contract = RuleIntelligenceEngine.build_dynamic_contract(rule=rule)
    composed = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc,
        rule=rule,
        contract=contract,
        org_context={},
        fortisiem_incident_id="INC-FG-3",
        verify_remote_tokenize=False,
    )
    pkg = composed["intelligence_package"]
    assert pkg.correlation_execution.original_fortisiem_trigger_validity == ThreeValuedStatus.UNKNOWN
    assert pkg.correlation_execution.qualifying_bounds.observed_distinct_source_count == 3
    assert pkg.correlation_execution.qualifying_bounds.required_threshold == 5
    assert pkg.correlation_execution.qualifying_bounds.minimum_threshold_deficit == 2


@pytest.mark.asyncio
async def test_locked_test_audit_and_pilot_freeze_integrity_endpoints(client, db_session, admin_token):
    """
    Verifies blind LOCKED_TEST audit hides per-incident IDs/labels while surfacing provenance &
    exposure metrics, and pilot freeze audit distinguishes membership freeze from eval readiness.
    """
    headers = {"Authorization": f"Bearer {admin_token}"}
    r_lt = await client.get("/api/verdict-intelligence/locked-test-audit", headers=headers)
    assert r_lt.status_code == 200
    body = r_lt.json()
    assert body["blind_isolation_enforced"] is True
    assert "locked_test_partition" in body
    assert "incident_ids" not in body["locked_test_partition"]

    r_fr = await client.get("/api/ais32/cohorts/ais33-pilot/freeze-audit", headers=headers)
    assert r_fr.status_code == 200
    assert "membership_frozen" in r_fr.json()


@pytest.mark.asyncio
async def test_cycle2_incident_106_truncated_tp_never_accepted_or_published():
    """
    Phase 1 P0 Regression (Incident 106):
    A truncated TRUE_POSITIVE / FALSE_POSITIVE (even on SUPPORTED rule with SATISFIED correlation
    and high confidence) MUST NEVER yield ACCEPT or a PUBLISHED definitive verdict.
    Also verifies critical_evidence_dropped, validator rejection, and incomplete JSON holds.
    """
    from app.models.incident import Incident, IncidentEvent
    from app.models.rule import Rule
    from app.schemas.intelligence_package import GovernanceAction, GovernedClassification
    from app.services.evidence_preflight_validator import EvidencePreflightValidator
    from app.services.model_claim_extractor import ModelClaimExtractor
    from app.services.modular_verdict_validator import ModularVerdictValidator
    from app.services.rule_intelligence_engine import RuleIntelligenceEngine
    from app.services.universal_prompt_engine import UniversalPromptEngine
    from app.services.verdict_governance_engine import VerdictGovernanceEngine

    rule = Rule(
        id="r-106-c2",
        rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        name="Web Policy Violation Same Src Same Dest",
        event_type="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        pattern_logic=(
            "IF\n  Event Type IN (FortiGate-webfilter-block)\n"
            "WHERE\n  COUNT(*) >= 2\nGROUP BY\n  Source IP, Destination IP\nTime window:\n  60 minutes"
        ),
    )
    inc = Incident(
        id="db-106-c2",
        incident_id="106",
        event_type="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        title="Web Policy Violation 106",
        reporting_device="FGT-EDGE",
        raw_payload={"incidentId": "106"},
        events=[
            IncidentEvent(
                incident_id="db-106-c2",
                event_id=f"EV-{i}",
                event_type="FortiGate-webfilter-block",
                attributes={
                    "eventType": "FortiGate-webfilter-block",
                    "srcIpAddr": "10.20.30.40",
                    "destIpAddr": "198.51.100.77",
                    "devname": "FGT-EDGE",
                },
            )
            for i in (1, 2)
        ],
    )
    contract = RuleIntelligenceEngine.build_dynamic_contract(rule=rule)
    legacy_contract = RuleIntelligenceEngine.to_legacy_evidence_contract(contract, force_approved_for_eval=True)
    composed = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc,
        rule=rule,
        contract=contract,
        org_context={"context_status": "NONE_MATCHED", "matched_records": [], "authorizes_activity": False},
        fortisiem_incident_id="106",
        verify_remote_tokenize=False,
    )
    pkg = composed["intelligence_package"]
    norm = composed["norm_result"]
    preflight = EvidencePreflightValidator.validate_preflight(
        incident_id="106", contract=legacy_contract, normalization_result=norm, allow_simulation=True
    )
    valid_ev_ids = {r.evidence_id for r in norm.records}

    for proposed_v in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
        trunc_obj = {
            "verdict": proposed_v,
            "confidence": 99.0,
            "reason": "Truncated payload...",
            "_truncated_output": True,
            "supporting_claims": [],
        }
        grounding = ModelClaimExtractor.extract_and_ground_claims(
            incident_id="106", raw_verdict_output=trunc_obj, normalization_result=norm
        )
        struct_chk = {"schema_valid": False, "truncated_output": True, "norm_verdict": proposed_v, "parsed": trunc_obj}
        val_res = ModularVerdictValidator.validate(
            incident_id="106",
            proposed_verdict=proposed_v,
            raw_model_confidence=99.0,
            preflight=preflight,
            claim_grounding=grounding,
            normalization_result=norm,
            legacy_contract=legacy_contract,
            dynamic_contract=contract,
            org_context=pkg.verified_organizational_context,
            model_output=trunc_obj,
            structured_check=struct_chk,
            allow_provisional_contracts=True,
        )
        assert val_res.validation_status == "TRUNCATED_OUTPUT"
        assert val_res.final_verdict == "REQUIRES_ATTENTION"

        gov = VerdictGovernanceEngine.govern(
            package=pkg,
            llm_response={**trunc_obj, "proposed_verdict": proposed_v, "verdict_justification": trunc_obj["reason"]},
            finish_reason="length",
            structured_check=struct_chk,
            validator_result=val_res,
            evidence_audit=composed["evidence_audit"],
            valid_canonical_evidence_ids=valid_ev_ids,
        )
        assert gov.governance_action == GovernanceAction.HOLD
        assert gov.governed_verdict == GovernedClassification.NOT_ISSUED
        assert gov.publication_status == "NOT_ISSUED"
        assert "OUTPUT_TRUNCATED" in gov.governance_reason_codes

    # Validator rejection on valid JSON (ungrounded claim) MUST forbid definitive ACCEPT
    src_rec = next(r for r in norm.records if r.source_field == "network.source_ip")
    bad_claim_obj = {
        "verdict": "TRUE_POSITIVE",
        "confidence": 85.0,
        "confidence_scale": "PERCENT_0_100",
        "reason": "Observed source IP.",
        "supporting_claims": [
            {
                "claim_type": "NETWORK_CONNECTION",
                "field": "network.source_ip",
                "asserted_value": "99.99.99.99",
                "claim_text": "Fabricated IP",
                "evidence_ids": [src_rec.evidence_id],
            }
        ],
    }
    grounding_bad = ModelClaimExtractor.extract_and_ground_claims(
        incident_id="106", raw_verdict_output=bad_claim_obj, normalization_result=norm
    )
    struct_ok = {"schema_valid": True, "truncated_output": False, "norm_verdict": "TRUE_POSITIVE", "parsed": bad_claim_obj}
    val_rej = ModularVerdictValidator.validate(
        incident_id="106",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=85.0,
        preflight=preflight,
        claim_grounding=grounding_bad,
        normalization_result=norm,
        legacy_contract=legacy_contract,
        dynamic_contract=contract,
        org_context=pkg.verified_organizational_context,
        model_output=bad_claim_obj,
        structured_check=struct_ok,
        allow_provisional_contracts=True,
    )
    assert val_rej.final_verdict == "REQUIRES_ATTENTION"
    gov_rej = VerdictGovernanceEngine.govern(
        package=pkg,
        llm_response={**bad_claim_obj, "proposed_verdict": "TRUE_POSITIVE", "verdict_justification": bad_claim_obj["reason"]},
        finish_reason="stop",
        structured_check=struct_ok,
        validator_result=val_rej,
        evidence_audit=composed["evidence_audit"],
        valid_canonical_evidence_ids=valid_ev_ids,
    )
    assert gov_rej.governance_action == GovernanceAction.REPLACE
    assert gov_rej.governed_verdict == GovernedClassification.ANALYST_REVIEW

    # Critical evidence dropped MUST HOLD even on clean response
    gov_drop = VerdictGovernanceEngine.govern(
        package=pkg,
        llm_response={"proposed_verdict": "TRUE_POSITIVE", "verdict_justification": "Valid"},
        evidence_audit={"critical_evidence_dropped": ["event.timestamp"]},
    )
    assert gov_drop.governance_action == GovernanceAction.HOLD
    assert gov_drop.governed_verdict == GovernedClassification.NOT_ISSUED
    assert "CRITICAL_EVIDENCE_DROPPED" in gov_drop.governance_reason_codes


@pytest.mark.asyncio
async def test_cycle2_valid_tp_and_fp_controls_still_accepted():
    """
    Ensures hardening does NOT force legitimate, complete, grounded TP and FP verdicts to abstain.
    """
    from app.models.incident import Incident, IncidentEvent
    from app.models.rule import Rule
    from app.schemas.intelligence_package import GovernanceAction, GovernedClassification
    from app.services.evidence_preflight_validator import EvidencePreflightValidator
    from app.services.model_claim_extractor import ModelClaimExtractor
    from app.services.modular_verdict_validator import ModularVerdictValidator
    from app.services.rule_intelligence_engine import RuleIntelligenceEngine
    from app.services.universal_prompt_engine import UniversalPromptEngine
    from app.services.verdict_governance_engine import VerdictGovernanceEngine

    rule = Rule(
        id="r-ctrl",
        rule_id="PH_RULE_CTRL_NET",
        name="Control Network Rule",
        event_type="PH_RULE_CTRL_NET",
        pattern_logic="IF\n  Event Type = FortiGate-webfilter-block\nWHERE\n  COUNT(*) >= 2\nGROUP BY\n  Source IP\nTime window:\n  60 minutes",
    )
    inc = Incident(
        id="db-ctrl",
        incident_id="CTRL-1",
        event_type="PH_RULE_CTRL_NET",
        title="Control Rule",
        raw_payload={"incidentId": "CTRL-1"},
        events=[
            IncidentEvent(
                incident_id="db-ctrl",
                event_id="EV-1",
                event_type="FortiGate-webfilter-block",
                attributes={"eventType": "FortiGate-webfilter-block", "srcIpAddr": "10.0.0.5", "destIpAddr": "203.0.113.5"},
            ),
            IncidentEvent(
                incident_id="db-ctrl",
                event_id="EV-2",
                event_type="FortiGate-webfilter-block",
                attributes={"eventType": "FortiGate-webfilter-block", "srcIpAddr": "10.0.0.5", "destIpAddr": "203.0.113.6"},
            ),
        ],
    )
    contract = RuleIntelligenceEngine.build_dynamic_contract(rule=rule)
    legacy_contract = RuleIntelligenceEngine.to_legacy_evidence_contract(contract, force_approved_for_eval=True)
    composed = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc,
        rule=rule,
        contract=contract,
        org_context={"context_status": "NONE_MATCHED", "matched_records": [], "authorizes_activity": False},
        fortisiem_incident_id="CTRL-1",
        verify_remote_tokenize=False,
    )
    norm = composed["norm_result"]
    pkg = composed["intelligence_package"]
    valid_ev_ids = {r.evidence_id for r in norm.records}
    src_rec = next(r for r in norm.records if r.source_field == "network.source_ip")
    preflight = EvidencePreflightValidator.validate_preflight(
        incident_id="CTRL-1", contract=legacy_contract, normalization_result=norm, allow_simulation=True
    )

    for v in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
        good_obj = {
            "verdict": v,
            "confidence": 90.0,
            "confidence_scale": "PERCENT_0_100",
            "reason": f"Grounded assessment for 10.0.0.5 ({src_rec.evidence_id}).",
            "supporting_claims": [
                {
                    "claim_type": "NETWORK_CONNECTION",
                    "field": "network.source_ip",
                    "asserted_value": "10.0.0.5",
                    "claim_text": "Observed source IP 10.0.0.5",
                    "evidence_ids": [src_rec.evidence_id],
                }
            ],
            "evidence_references": [src_rec.evidence_id],
            "missing_decisive_evidence": [],
            "contradictory_evidence": [],
            "recommended_action": "Document disposition.",
            "uncertainty_reasons": [],
            "analyst_questions": [],
        }
        grounding = ModelClaimExtractor.extract_and_ground_claims(
            incident_id="CTRL-1", raw_verdict_output=good_obj, normalization_result=norm
        )
        struct_ok = {"schema_valid": True, "truncated_output": False, "norm_verdict": v, "parsed": good_obj}
        val_res = ModularVerdictValidator.validate(
            incident_id="CTRL-1",
            proposed_verdict=v,
            raw_model_confidence=90.0,
            preflight=preflight,
            claim_grounding=grounding,
            normalization_result=norm,
            legacy_contract=legacy_contract,
            dynamic_contract=contract,
            org_context=pkg.verified_organizational_context,
            model_output=good_obj,
            structured_check=struct_ok,
            allow_provisional_contracts=True,
        )
        assert val_res.validation_status == "VALIDATED"
        gov = VerdictGovernanceEngine.govern(
            package=pkg,
            llm_response={**good_obj, "proposed_verdict": v, "verdict_justification": good_obj["reason"]},
            finish_reason="stop",
            structured_check=struct_ok,
            validator_result=val_res,
            evidence_audit=composed["evidence_audit"],
            valid_canonical_evidence_ids=valid_ev_ids,
        )
        assert gov.governance_action == GovernanceAction.ACCEPT
        assert gov.governed_verdict.value == v
        assert gov.publication_status == "PUBLISHED"


@pytest.mark.asyncio
async def test_cycle2_shared_budget_bounded_retry_and_invalid_pub_reconciliation():
    """
    Verifies:
    1. LLMConfigService.resolve_runtime_token_budget allocates 7168/1024, 6656/1536, 6144/2048 cleanly.
    2. Bounded retry recovers from Attempt-1 truncation while preserving first_attempt_truncations == 1.
    3. compute_governance_effectiveness reconciles Cycle 1 incident 106 trace to invalid_assessments_published == 1.
    """
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from app.database import Base
    from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
    from app.models.incident import Incident
    from app.models.rule import Rule
    from app.services.ais32_benchmark_service import AIS32BenchmarkService, AIS_3_2_DEVELOPMENT_COHORT_ID
    from app.services.llm_config_service import LLMConfigService

    for comp, exp_in in ((768, 7424), (1024, 7168), (1536, 6656), (2048, 6144)):
        b = LLMConfigService.resolve_runtime_token_budget(
            model_name="Qwen/Qwen3-14B-AWQ",
            max_context_override=8192,
            max_completion_override=comp,
        )
        assert b["reserved_completion_tokens"] == comp
        assert b["target_input_budget"] == exp_in
        assert b["target_input_budget"] + b["reserved_completion_tokens"] == 8192

    # Verify Cycle 1 trace reconciliation detects invalid published assessment without mutating DB
    rec_rows = [
        {
            "fortisiem_incident_id": "106",
            "rule_id": "PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
            "human_gt_verdict": "UNREVIEWED",
            "execution_status": "COMPLETED",
            "raw_llm_verdict": "TRUE_POSITIVE",
            "effective_operational_verdict": "TRUE_POSITIVE",
            "validator_status": "TRUNCATED_OUTPUT",
            "finish_reason": "length",
            "parsed_truncated_flag": True,
            "evidence_audit": {"critical_evidence_dropped": []},
            "validator_detail": {
                "governance_audit": {
                    "governance_action": "ACCEPT",
                    "governed_verdict": "TRUE_POSITIVE",
                    "publication_status": "PUBLISHED",
                    "governance_reason_codes": ["CORRELATION_VALIDATED_LLM_ASSESSMENT_GOVERNED", "INVALID_OR_TRUNCATED_LLM_OUTPUT", "GOVERNANCE_ACCEPTED"],
                }
            },
        }
    ]
    gov_eff = AIS32BenchmarkService.compute_governance_effectiveness(rec_rows)
    assert gov_eff["invalid_assessments_published"] == 1
    assert gov_eff["invalid_definitive_verdicts_published"] == 1

    # Verify bounded retry preserves first_attempt_truncations while succeeding on Attempt 2
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as db:
        r = Rule(id="r-ret", rule_id="PH_RULE_RETRY", name="Retry Rule", event_type="PH_RULE_RETRY", pattern_logic="COUNT(*) >= 1")
        db.add(r)
        await db.flush()
        coh = BenchmarkCohort(cohort_key=AIS_3_2_DEVELOPMENT_COHORT_ID, name="Dev", version="3.2")
        db.add(coh)
        await db.flush()
        inc = Incident(id="db-ret", incident_id="INC-RETRY-1", title="Retry Inc", event_type="PH_RULE_RETRY", raw_payload={"incidentId": "INC-RETRY-1", "rawEvents": [{"eventId": "E1", "srcIpAddr": "10.0.0.1"}]}, rule_id=r.id)
        db.add(inc)
        await db.flush()
        db.add(BenchmarkCohortItem(cohort_id=coh.id, incident_db_id=inc.id, fortisiem_incident_id="INC-RETRY-1", rule_id="PH_RULE_RETRY"))
        await db.commit()

        call_state = {"n": 0}
        async def _retry_transport(*, max_tokens: int, **kwargs):
            call_state["n"] += 1
            if call_state["n"] == 1:
                return {
                    "ok": True,
                    "raw_response_text": '{"verdict": "TRUE_POSITIVE", "confidence": 85, "reason": "trunc',
                    "finish_reason": "length",
                    "prompt_tokens": 3000,
                    "completion_tokens": max_tokens,
                    "latency_ms": 100.0,
                    "model_returned": "Qwen/Qwen3-14B-AWQ",
                }
            assert max_tokens >= 1024
            return {
                "ok": True,
                "raw_response_text": '{"verdict":"REQUIRES_ATTENTION","confidence":25,"reason":"Rule PH_RULE_RETRY evaluated cleanly (EV-INC-RETRY-1-TOP-security_event_type).","supporting_claims":[{"claim_type":"TELEMETRY_OBSERVATION","field":"security.event_type","asserted_value":"PH_RULE_RETRY","claim_text":"Observed event type","evidence_ids":["EV-INC-RETRY-1-TOP-security_event_type"]}],"evidence_references":["EV-INC-RETRY-1-TOP-security_event_type"],"missing_decisive_evidence":["Auth"],"contradictory_evidence":[],"recommended_action":"Review","uncertainty_reasons":["Insufficient evidence"],"analyst_questions":[]}',
                "finish_reason": "stop",
                "prompt_tokens": 3100,
                "completion_tokens": 180,
                "latency_ms": 90.0,
                "model_returned": "Qwen/Qwen3-14B-AWQ",
            }

        await AIS32BenchmarkService.execute_mode_run(
            db,
            cohort_key=AIS_3_2_DEVELOPMENT_COHORT_ID,
            mode="MODE_B",
            run_key="RUN-RETRY-C2",
            max_context_tokens=8192,
            max_completion_tokens=768,
            transport_override=_retry_transport,
            allow_repair_retry=True,
        )
        ev = await AIS32BenchmarkService.evaluate_run(db, run_key="RUN-RETRY-C2", mode="MODE_B")
        raw_m = ev["raw_llm_metrics"]
        assert raw_m["successful_inference_requests"] == 1
        assert raw_m["valid_structured_outputs"] == 1
        assert raw_m["first_attempt_valid_outputs"] == 0
        assert raw_m["first_attempt_truncations"] == 1
        assert raw_m["final_truncations"] == 0
        assert call_state["n"] == 2
    await engine.dispose()


