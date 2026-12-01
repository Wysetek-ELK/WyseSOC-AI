"""
AIS 3.6 — Operational Readiness, Detection Intelligence Consistency,
Rule Reparse Integrity, Gate K04 Dependency Enforcement, and Phase J Governance Tests.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ais32_intelligence import RuleContractRecord
from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
from app.models.policy_quality import PolicyQualityAssessmentRecord
from app.models.prompt import PromptVersion, RulePrompt
from app.models.rule import Rule
from app.models.rule_intelligence import RuleIntelligenceSnapshot
from app.models.rule_versioning import RuleVersion
from app.schemas.intelligence_package import (
    GovernanceAction,
    GovernedClassification,
    PopulationCompletenessResult,
    PopulationStatus,
    SemanticSupportStatus,
    ThreeValuedStatus,
)
from app.services.ais32_benchmark_service import AIS32BenchmarkService, AIS_3_3_PILOT_COHORT_ID
from app.services.intelligence_package_builder import IntelligencePackageBuilder
from app.services.rule_intelligence_engine import RuleIntelligenceEngine
from app.services.verdict_governance_engine import VerdictGovernanceEngine


@pytest.mark.asyncio
async def test_detection_intelligence_readiness_reasons_and_detail_parity(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_user,
    analyst_token: str,
):
    """
    Phase E regression:
    - EXECUTABLE + APPROVED + 8/8 gates -> ACTIVE ("Approved policy active and enabled"), 0 missing
    - DEPENDENCY_REQUIRED + 8/8 legacy QA gates -> BLOCKED ("Unresolved external Group@/CMDB dependencies"), >=1 missing
    - UNSUPPORTED -> BLOCKED ("Unsupported correlation syntax...")
    - METADATA_ONLY -> INCOMPLETE ("Authoritative FortiSIEM XML definition missing or unparsed")
    - List & Detail endpoints return identical readiness status, gate counts, and reasons.
    """
    specs = [
        ("r_act", "PH_RULE_TEST_ACTIVE", "EXECUTABLE", "NONE_REQUIRED", "AUTHORITATIVE_XML", "IF eventType = 'A'"),
        ("r_dep", "PH_RULE_TEST_DEP", "DEPENDENCY_REQUIRED", "UNRESOLVED_DEPENDENCIES", "AUTHORITATIVE_XML", "IF eventType IN Group@G"),
        ("r_uns", "PH_RULE_TEST_UNSUP", "UNSUPPORTED", "NONE_REQUIRED", "AUTHORITATIVE_XML", "WHERE STAT_AVG(x) > 1"),
        ("r_meta", "PH_RULE_TEST_META", "METADATA_ONLY", "UNKNOWN", "UNKNOWN", ""),
    ]
    for rid, et, ps, ds, src, pat in specs:
        r = Rule(
            id=rid,
            rule_id=et,
            name=f"Test {et}",
            event_type=et,
            severity="HIGH",
            status="ACTIVE",
            source_type=src,
            parse_status=ps,
            dependency_status=ds,
            pattern_logic=pat,
        )
        db_session.add(r)
        await db_session.flush()
        db_session.add(
            RuleIntelligenceSnapshot(
                id=f"snap_{rid}",
                rule_id=rid,
                rule_identifier=et,
                definition_status="VERIFIED" if pat else "INCOMPLETE",
                primary_archetype="FIREWALL_SECURITY" if pat else "UNKNOWN",
                threshold=1,
            )
        )
        rp = RulePrompt(id=f"rp_{rid}", rule_id=rid, title=et)
        db_session.add(rp)
        await db_session.flush()
        pv = PromptVersion(
            id=f"pv_{rid}",
            prompt_id=rp.id,
            version_number=1,
            status="APPROVED",
            is_template_draft=False,
            was_ever_approved=True,
            quality_status="VERIFIED",
            common_prompt="Analyze.",
            created_by_user_id=admin_user.id,
            approved_by_user_id=admin_user.id,
        )
        db_session.add(pv)
        await db_session.flush()
        rp.active_version_id = pv.id
        db_session.add(
            PolicyQualityAssessmentRecord(
                id=f"qa_{rid}",
                rule_id=rid,
                prompt_version_id=pv.id,
                quality_score=95.0,
                approval_eligible=True,
                gate_results={f"G{i}": {"status": "PASSED"} for i in range(1, 9)},
                blocking_issues=[],
            )
        )
    await db_session.commit()

    headers = {"Authorization": f"Bearer {analyst_token}"}
    list_res = await client.get("/api/rules?page=1&page_size=20", headers=headers)
    assert list_res.status_code == 200
    by_et = {it["event_type"]: it for it in list_res.json()["items"]}

    assert by_et["PH_RULE_TEST_ACTIVE"]["production_readiness_status"] == "ACTIVE"
    assert by_et["PH_RULE_TEST_ACTIVE"]["gates_passed_count"] == 8
    assert by_et["PH_RULE_TEST_ACTIVE"]["missing_requirements_count"] == 0

    assert by_et["PH_RULE_TEST_DEP"]["production_readiness_status"] == "BLOCKED"
    assert by_et["PH_RULE_TEST_DEP"]["missing_requirements_count"] >= 1
    assert "Group@" in (by_et["PH_RULE_TEST_DEP"]["readiness_reason"] or "")

    assert by_et["PH_RULE_TEST_UNSUP"]["production_readiness_status"] == "BLOCKED"
    assert "Unsupported" in (by_et["PH_RULE_TEST_UNSUP"]["readiness_reason"] or "")

    assert by_et["PH_RULE_TEST_META"]["production_readiness_status"] == "INCOMPLETE"
    assert "XML" in (by_et["PH_RULE_TEST_META"]["readiness_reason"] or "")

    # Verify detail endpoint parity
    for et in ("PH_RULE_TEST_ACTIVE", "PH_RULE_TEST_DEP"):
        det_res = await client.get(f"/api/rules/{et}", headers=headers)
        assert det_res.status_code == 200
        det = det_res.json()
        assert det["production_readiness_status"] == by_et[et]["production_readiness_status"]
        assert det["gates_passed_count"] == by_et[et]["gates_passed_count"]
        assert det["missing_requirements_count"] == by_et[et]["missing_requirements_count"]
        assert det["readiness_reason"] == by_et[et]["readiness_reason"]


@pytest.mark.asyncio
async def test_reparse_updates_stale_parse_status_without_mutating_rule_version(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_token: str,
    analyst_token: str,
):
    """
    Phase B regression: POST /api/rules/reparse is Admin-only, updates stale pre-AIS-3.5
    Rule.parse_status (e.g. STAT_AVG rule falsely marked EXECUTABLE -> UNSUPPORTED),
    and leaves immutable RuleVersion rows untouched.
    """
    rule = Rule(
        id="r_stat_stale",
        rule_id="PH_RULE_ANOMALY_DECREASING_EPS",
        name="Decreasing EPS",
        event_type="PH_RULE_ANOMALY_DECREASING_EPS",
        severity="MEDIUM",
        status="ACTIVE",
        source_type="AUTHORITATIVE_XML",
        parse_status="EXECUTABLE",  # stale pre-AIS 3.5 status
        dependency_status="NONE_REQUIRED",
        execution_eligibility="ELIGIBLE",
        current_version_number=1,
        pattern_logic=(
            'IF\nphEventCategory = 3 AND eventType = "PH_SYSTEM_IP_EVENTS_PER_SEC"\n'
            "WHERE\nAVG(eventsPerSec) <= 0.5 * STAT_AVG(AVG(eventsPerSec):116)\n"
            "GROUP BY\nreptDevName\nTime window: 600s"
        ),
    )
    db_session.add(rule)
    await db_session.flush()
    rv = RuleVersion(
        id="rv_stat_1",
        rule_db_id=rule.id,
        version_number=1,
        original_xml="<Rule/>",
        raw_artifact_sha256="a" * 64,
        canonical_definition_sha256="b" * 64,
        parse_status="EXECUTABLE",
        dependency_status="NONE_REQUIRED",
        execution_eligibility="ELIGIBLE",
        is_active=True,
    )
    db_session.add(rv)
    await db_session.flush()
    rule.current_version_id = rv.id
    await db_session.commit()

    # Analyst cannot reparse
    deny = await client.post("/api/rules/reparse", headers={"Authorization": f"Bearer {analyst_token}"})
    assert deny.status_code == 403

    # Admin reparse updates Rule without mutating RuleVersion
    res = await client.post("/api/rules/reparse", headers={"Authorization": f"Bearer {admin_token}"})
    assert res.status_code == 200
    body = res.json()
    assert body["total_reparsed"] == 1
    assert body["updated_count"] == 1
    assert body["status_breakdown"]["UNSUPPORTED"] == 1

    await db_session.refresh(rule)
    await db_session.refresh(rv)
    assert rule.parse_status == "UNSUPPORTED"
    assert rule.execution_eligibility == "BLOCKED_UNSUPPORTED_SYNTAX"
    assert rv.parse_status == "EXECUTABLE"  # immutable RuleVersion preserved


@pytest.mark.asyncio
async def test_ais33_readiness_counts_xml_and_blocks_unresolved_pilot_dependencies(
    db_session: AsyncSession,
):
    """
    Phase K04 regression:
    - xml_imported_rules_count recognizes Rule.source_type == 'AUTHORITATIVE_XML'
    - Even if all pilot rule contracts are APPROVED, unresolved Group@ dependencies
      keep rule_readiness_ok=False and add a blocking reason.
    """
    rule = Rule(
        id="r_pilot_dep",
        rule_id="PH_RULE_WEB_POL_PILOT_TEST",
        name="Web Pol Pilot",
        event_type="PH_RULE_WEB_POL_PILOT_TEST",
        severity="HIGH",
        status="ACTIVE",
        source_type="AUTHORITATIVE_XML",
        parse_status="DEPENDENCY_REQUIRED",
        dependency_status="UNRESOLVED_DEPENDENCIES",
        pattern_logic="IF Event Type IN Group@PH_SYS_EVENT_DenyWebTraffic\nWHERE COUNT(*) >= 1\nGROUP BY Source IP\nTime window: 600s",
    )
    db_session.add(rule)
    await db_session.flush()

    await RuleIntelligenceEngine.save_contract_version(
        db_session,
        rule=rule,
        overrides={},
        created_by="admin",
        approve=True,
        action="APPROVE",
        review_notes="Approved for test",
        reviewer="admin",
    )

    coh = BenchmarkCohort(cohort_key=AIS_3_3_PILOT_COHORT_ID, name="Pilot", version="3.3", is_frozen=True)
    db_session.add(coh)
    await db_session.flush()
    for idx in range(20):
        db_session.add(
            BenchmarkCohortItem(
                cohort_id=coh.id,
                fortisiem_incident_id=f"PILOT-DEP-{idx}",
                rule_id="PH_RULE_WEB_POL_PILOT_TEST",
                certification_status="GT3_CERTIFIED",
                raw_evidence_sha256="c" * 64,
                rule_definition_sha256="d" * 64,
            )
        )
    await db_session.commit()

    readiness = await AIS32BenchmarkService.get_ais33_benchmark_readiness(db_session)
    assert readiness["xml_import_summary"]["xml_imported_rules_count"] == 1
    assert readiness["rule_readiness_ok"] is False
    assert readiness["ready_for_final_benchmark"] is False
    assert any("unresolved dependencies" in r.lower() for r in readiness["blocking_reasons"])


def test_phase_j_twelve_governance_scenarios():
    """Phase J: Validate all required safe behaviors in VerdictGovernanceEngine."""
    base_events = [
        {
            "eventId": "E1",
            "eventType": "PH_DEV_TEST_EXEC",
            "srcIpAddr": "198.51.100.10",
            "destIpAddr": "203.0.113.5",
            "action": "blocked",
            "eventTime": 1700000000000000000,
        }
    ]
    exec_rule_text = 'IF Event Type = "PH_DEV_TEST_EXEC"\nWHERE COUNT(*) >= 1\nGROUP BY Source IP\nTime window: 600s'

    # 1. Rule matched & maliciousness supported -> TP eligible
    pkg_tp = IntelligencePackageBuilder.build_package(
        incident_id="INC-J1",
        incident_metadata={"title": "Test", "eventType": "PH_DEV_TEST_EXEC"},
        raw_events=base_events,
        rule_id="PH_DEV_TEST_EXEC",
        rule_name="Test Exec",
        rule_version="1",
        rule_text=exec_rule_text,
        security_intelligence={"verified_current_threat_intel": [{"ip": "198.51.100.10", "malicious": True}]},
        retrieval_metadata={"total_matched_events": 1, "retrieved_events": 1, "truncated": False},
    )
    gov_tp = VerdictGovernanceEngine.govern(
        package=pkg_tp,
        llm_response={"proposed_verdict": "TRUE_POSITIVE", "reason": "Confirmed malicious IP matched.", "supporting_claims": []},
    )
    assert gov_tp.governed_verdict == GovernedClassification.TRUE_POSITIVE

    # 2. Rule matched & verified authorized -> FP eligible
    pkg_fp = IntelligencePackageBuilder.build_package(
        incident_id="INC-J2",
        incident_metadata={"title": "Test", "eventType": "PH_DEV_TEST_EXEC"},
        raw_events=base_events,
        rule_id="PH_DEV_TEST_EXEC",
        rule_name="Test Exec",
        rule_version="1",
        rule_text=exec_rule_text,
        organizational_context={"context_status": "VERIFIED_MATCH", "authorizes_activity": True, "covers_all_represented_activity": True},
        retrieval_metadata={"total_matched_events": 1, "retrieved_events": 1, "truncated": False},
    )
    gov_fp = VerdictGovernanceEngine.govern(
        package=pkg_fp,
        llm_response={"proposed_verdict": "FALSE_POSITIVE", "reason": "Authorized scanner.", "supporting_claims": []},
    )
    assert gov_fp.governed_verdict == GovernedClassification.FALSE_POSITIVE

    # 3 & 4. Firewall blocked with unknown authorization -> MUST NOT issue FP
    gov_blk = VerdictGovernanceEngine.govern(
        package=pkg_tp.__class__.model_validate({**pkg_tp.model_dump(), "verified_security_intelligence": {}}),
        llm_response={"proposed_verdict": "FALSE_POSITIVE", "reason": "Traffic was blocked so benign.", "supporting_claims": []},
    )
    # Re-build clean package without TI for test 4
    pkg_blk = IntelligencePackageBuilder.build_package(
        incident_id="INC-J4",
        incident_metadata={"title": "Web Violation", "eventType": "PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST"},
        raw_events=base_events,
        rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        rule_name="Web Pol",
        rule_version="1",
        rule_text=exec_rule_text,
        organizational_context={"context_status": "UNKNOWN", "authorizes_activity": False},
        retrieval_metadata={"total_matched_events": 1, "retrieved_events": 1, "truncated": False},
    )
    gov_blk2 = VerdictGovernanceEngine.govern(
        package=pkg_blk,
        llm_response={"proposed_verdict": "FALSE_POSITIVE", "reason": "Blocked by firewall.", "supporting_claims": []},
    )
    assert gov_blk2.governed_verdict == GovernedClassification.ANALYST_REVIEW

    # 5. Missing dependency -> ANALYST_REVIEW
    pkg_dep = IntelligencePackageBuilder.build_package(
        incident_id="INC-J5",
        incident_metadata={"title": "Dep", "eventType": "PH_RULE_DEP_TEST"},
        raw_events=base_events,
        rule_id="PH_RULE_DEP_TEST",
        rule_name="Dep Test",
        rule_version="1",
        rule_text="IF Event Type IN Group@PH_SYS_EVENT_DenyWebTraffic\nWHERE COUNT(*) >= 1\nGROUP BY Source IP\nTime window: 600s",
        resolved_dependencies={},
        retrieval_metadata={"total_matched_events": 1, "retrieved_events": 1, "truncated": False},
    )
    gov_dep = VerdictGovernanceEngine.govern(
        package=pkg_dep,
        llm_response={"proposed_verdict": "TRUE_POSITIVE", "reason": "Guessing TP.", "supporting_claims": []},
    )
    assert gov_dep.governed_verdict == GovernedClassification.ANALYST_REVIEW

    # 6. Historical rule validity unverified -> ANALYST_REVIEW
    pkg_hist = IntelligencePackageBuilder.build_package(
        incident_id="INC-J6",
        incident_metadata={"title": "Hist", "eventType": "PH_DEV_TEST_EXEC"},
        raw_events=base_events,
        rule_id="PH_DEV_TEST_EXEC",
        rule_name="Hist Test",
        rule_version="1",
        rule_text=exec_rule_text,
        historical_version_status="HISTORICAL_RULE_VERSION_UNVERIFIED",
        retrieval_metadata={"total_matched_events": 5, "retrieved_events": 1, "truncated": True},
    )
    gov_hist = VerdictGovernanceEngine.govern(
        package=pkg_hist,
        llm_response={"proposed_verdict": "TRUE_POSITIVE", "reason": "Historical unverified.", "supporting_claims": []},
    )
    assert gov_hist.governed_verdict == GovernedClassification.ANALYST_REVIEW

    # 7. Required event evidence unavailable (empty events) -> ANALYST_REVIEW
    pkg_empty = IntelligencePackageBuilder.build_package(
        incident_id="INC-J7",
        incident_metadata={"title": "Empty", "eventType": "PH_DEV_TEST_EXEC"},
        raw_events=[],
        rule_id="PH_DEV_TEST_EXEC",
        rule_name="Empty Test",
        rule_version="1",
        rule_text=exec_rule_text,
    )
    assert pkg_empty.population_completeness.status in (PopulationStatus.UNKNOWN, PopulationStatus.INCOMPLETE)
    gov_empty = VerdictGovernanceEngine.govern(
        package=pkg_empty,
        llm_response={"proposed_verdict": "TRUE_POSITIVE", "reason": "No events.", "supporting_claims": []},
    )
    assert gov_empty.governed_verdict == GovernedClassification.ANALYST_REVIEW

    # 8. Unsupported material LLM claim -> REPAIR or REPLACE
    gov_claim = VerdictGovernanceEngine.govern(
        package=pkg_tp,
        llm_response={
            "proposed_verdict": "TRUE_POSITIVE",
            "reason": "Confirmed malware infection and ransomware on host.",
            "supporting_claims": [],
        },
    )
    assert gov_claim.governance_action in (GovernanceAction.REPAIR, GovernanceAction.REPLACE)
    assert len(gov_claim.unsupported_claims) > 0

    # 9. Invalid structured LLM response -> NOT_ISSUED
    gov_inv = VerdictGovernanceEngine.govern(
        package=pkg_tp,
        llm_response={"proposed_verdict": "INVALID"},
        structured_check={"schema_valid": False, "truncated_output": False},
    )
    assert gov_inv.governance_action == GovernanceAction.HOLD
    assert gov_inv.publication_status == "NOT_ISSUED"

    # 10. Truncated response -> NOT_ISSUED
    gov_trunc = VerdictGovernanceEngine.govern(
        package=pkg_tp,
        llm_response={"proposed_verdict": "TRUE_POSITIVE"},
        finish_reason="length",
        structured_check={"schema_valid": False, "truncated_output": True},
    )
    assert gov_trunc.governance_action == GovernanceAction.HOLD
    assert gov_trunc.publication_status == "NOT_ISSUED"

    # 11. Critical evidence dropped / provenance unverified -> NOT_ISSUED
    gov_prov = VerdictGovernanceEngine.govern(
        package=pkg_tp,
        llm_response={"proposed_verdict": "TRUE_POSITIVE"},
        execution_provenance_verified=False,
    )
    assert gov_prov.governance_action == GovernanceAction.HOLD
    assert gov_prov.publication_status == "NOT_ISSUED"
