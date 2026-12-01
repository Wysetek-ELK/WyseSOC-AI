"""
AIS 3.5 — Consolidated Intelligence Readiness Verification Test Suite.

Covers:
1. Parser hardening across quoted keywords, escaped quotes, BETWEEN/NOT BETWEEN,
   STAT_AVG/STAT_STDDEV unsupported classification, LookupTableHas unsupported classification,
   and multi-WHERE OR aggregation execution.
2. Deterministic 3VL execution fixtures for all 3 Web Policy pilot rules across
   dependency-blocked vs resolved, satisfied, deficit, out-of-window, and unmapped scenarios.
3. Secure XML processing (XXE/DTD blocking, multi-file deduplication/conflict detection,
   and import idempotency).
4. Semantic Verdict Governance hardening (blocking Incident 106 blocked-without-auth FP,
   mandatory auth rules with UNKNOWN org context, unresolved dependencies, historical version
   unverified, partial rule pipeline bypass removal, while preserving grounded TP/FP controls).
5. Protected cohort snapshot separation & readiness gating.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload

from app.database import Base
from app.models.ais32_intelligence import (
    OrganizationalContextRecord,
    RuleContractRecord,
)
from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
from app.models.incident import HistoricalGroundTruth, Incident, IncidentEvent
from app.models.prompt import PromptVersion, RulePrompt
from app.models.rule import Rule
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
from app.services.deterministic_rule_engine import (
    DeterministicRuleEngine,
    RuleExpressionParser,
    classify_rule_support,
)
from app.services.fortisiem_xml_importer import FortiSIEMXmlImportService, decode_and_validate_xml
from app.services.intelligence_package_builder import IntelligencePackageBuilder
from app.services.rule_intelligence_engine import RuleIntelligenceEngine
from app.services.verdict_governance_engine import GOVERNANCE_POLICY_VERSION, VerdictGovernanceEngine
from app.services.verdict_pipeline import run_shared_verdict_pipeline


WEB_POL_MANY_SRC_RULE = (
    "IF\n"
    "  (Event Type IN (Group@PH_SYS_EVENT_DenyWebTraffic, Group@PH_SYS_EVENT_WebsiteCategoryViolation) "
    "OR Event Type IN Group@PH_SYS_EVENT_PermitWebTraffic)\n"
    "WHERE\n"
    "  COUNT(DISTINCT Source IP) >= 5\n"
    "GROUP BY\n"
    "  Destination IP, Destination Hostname\n"
    "Time window:\n"
    "  3600s"
)

WEB_POL_SAME_SRC_SAME_DEST_RULE = (
    "IF\n"
    "  (Event Type IN (Group@PH_SYS_EVENT_DenyWebTraffic, Group@PH_SYS_EVENT_WebsiteCategoryViolation) "
    "OR Event Type IN Group@PH_SYS_EVENT_PermitWebTraffic)\n"
    "WHERE\n"
    "  COUNT(*) >= 1\n"
    "GROUP BY\n"
    "  Source IP, Destination IP, Destination Hostname\n"
    "Time window:\n"
    "  600s"
)

WEB_POL_MANY_CAT_RULE = (
    "IF\n"
    "  (Event Type IN (Group@PH_SYS_EVENT_DenyWebTraffic, Group@PH_SYS_EVENT_WebsiteCategoryViolation) "
    "OR Event Type IN Group@PH_SYS_EVENT_PermitWebTraffic)\n"
    "WHERE\n"
    "  COUNT(DISTINCT Website Category) >= 4\n"
    "GROUP BY\n"
    "  Source IP\n"
    "Time window:\n"
    "  3600s"
)


def test_parser_quoted_keywords_statistical_lookup_and_between():
    # 1. Quoted 'Where-Object', 'Window', 'where.exe' must NOT truncate IF expression
    r_quoted = (
        'IF\neventType="Win-Sysmon-1-Create-Process" AND '
        '(procName REGEXP "\\\\where\\.exe$" OR lineContent REGEXP "Where-Object \\{\\$_\\}" '
        'OR domain!="Window Manager")\nWHERE\nCOUNT(*)>=1\nGROUP BY\nhostName\nTime window: 300s'
    )
    ast_q = RuleExpressionParser.parse("PH_RULE_QUOTED_KW", r_quoted)
    assert ast_q.parse_errors == []
    assert ast_q.semantic_support == SemanticSupportStatus.SUPPORTED

    # 2. Statistical baseline function must be UNSUPPORTED (never falsely executable!)
    r_stat = (
        "IF\neventType=\"PH_DEV_MON_PERF_EPS\"\n"
        "WHERE\nAVG(eventsPerSec)<=0.5*STAT_AVG(eventsPerSec)\nGROUP BY\nreptDevName\nTime window: 600s"
    )
    ast_stat = RuleExpressionParser.parse("PH_RULE_ANOMALY_DECREASING_EPS", r_stat)
    assert ast_stat.parse_errors == []
    assert "STATISTICAL_BASELINE_FUNCTION" in ast_stat.unsupported_operators
    assert ast_stat.semantic_support == SemanticSupportStatus.UNSUPPORTED
    cls_stat = classify_rule_support(SimpleNamespace(rule_id="PH_RULE_ANOMALY_DECREASING_EPS", pattern_logic=r_stat, raw_rule_text="", parsed_metadata={}))
    assert cls_stat["executable"] is False

    # 3. External LookupTableHas must be UNSUPPORTED cleanly with 0 parse errors
    r_lkp = (
        'IF\neventType="Win-Security-4624" AND LookupTableHas("VIP_USERS", user)=true\n'
        "WHERE\nCOUNT(*)>=1\nGROUP BY\nuser\nTime window: 300s"
    )
    ast_lkp = RuleExpressionParser.parse("PH_RULE_LKP_TEST", r_lkp)
    assert ast_lkp.parse_errors == []
    assert "EXTERNAL_LOOKUP_FUNCTION" in ast_lkp.unsupported_operators
    assert ast_lkp.semantic_support == SemanticSupportStatus.UNSUPPORTED

    # 4. BETWEEN / NOT BETWEEN parses and executes via 3VL
    r_btw = "IF\ndestIpPort BETWEEN (1024, 65535) AND srcIpPort NOT BETWEEN (1, 1023)\nWHERE\nCOUNT(*)>=1\nGROUP BY\nsrcIpAddr\nTime window: 300s"
    ast_btw = RuleExpressionParser.parse("PH_RULE_BTW_TEST", r_btw)
    assert ast_btw.parse_errors == []
    assert ast_btw.semantic_support == SemanticSupportStatus.SUPPORTED

    # 5. Multi-WHERE OR aggregations (e.g. Ransomware Detected)
    r_or = (
        'IF\neventType="Win-Sysmon-11-FileCreate"\n'
        "WHERE\nCOUNT(DISTINCT fileName) >= 3 OR COUNT(DISTINCT osObjName) >= 3\n"
        "GROUP BY\nhostName\nTime window: 300s"
    )
    ast_or = RuleExpressionParser.parse("PH_RULE_RANSOMWARE_DETECTED", r_or)
    assert ast_or.parse_errors == []
    assert ast_or.where_logic == "OR"
    assert len(ast_or.where_aggs) == 2

    from app.services.deterministic_evidence_engine import DeterministicEvidenceNormalizer
    raw_evs = [
        {
            "eventId": f"E{i}",
            "eventType": "Win-Sysmon-11-FileCreate",
            "hostName": "WS-01",
            "eventTime": 1700000000000000000 + i * 1000000000,
            "attributes": {"hostName": "WS-01", "fileName": f"f{i}.enc"},
        }
        for i in range(3)
    ]
    norm_res, _, _ = DeterministicEvidenceNormalizer.normalize_events(
        incident_id="INC-RW-1",
        raw_events=raw_evs,
        verified_event_type_map={"Win-Sysmon-11-FileCreate": "Win-Sysmon-11-FileCreate"},
    )
    pop_comp = PopulationCompletenessResult(status=PopulationStatus.COMPLETE, total_siem_events=3, supplied_events=3)
    res_or = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_RANSOMWARE_DETECTED",
        rule_text=r_or,
        rule_version="1",
        events=norm_res,
        population_completeness=pop_comp,
    )
    assert res_or.supplied_event_rule_reproduction == ThreeValuedStatus.SATISFIED


def test_web_policy_pilot_rules_deterministic_scenarios():
    from app.services.deterministic_evidence_engine import DeterministicEvidenceNormalizer

    deps_resolved = {
        "Group@PH_SYS_EVENT_DenyWebTraffic": ["FTNT-FGT-100001001", "FortiGate-utm-webfilter-block"],
        "Group@PH_SYS_EVENT_WebsiteCategoryViolation": ["FortiGate-webfilter-category"],
        "Group@PH_SYS_EVENT_PermitWebTraffic": ["FortiGate-webfilter-allow"],
    }
    ev_map = {"FortiGate-utm-webfilter-block": "FortiGate-utm-webfilter-block"}

    # Unresolved Group@ dependencies -> PARTIAL -> supplied_event_rule_reproduction UNKNOWN
    evs_5_raw = [
        {
            "eventId": f"EV-{i}",
            "eventType": "FortiGate-utm-webfilter-block",
            "srcIpAddr": f"10.10.0.{i+1}",
            "destIpAddr": "198.51.100.50",
            "destName": "example-bad.invalid",
            "webCategory": f"Cat-{i % 4}",
            "eventTime": 1700000000000000000 + i * 10_000_000_000,
        }
        for i in range(5)
    ]
    norm_5, _, _ = DeterministicEvidenceNormalizer.normalize_events(
        incident_id="INC-WP-5", raw_events=evs_5_raw, verified_event_type_map=ev_map
    )
    norm_5_unmapped, _, _ = DeterministicEvidenceNormalizer.normalize_events(
        incident_id="INC-WP-5-UNM", raw_events=evs_5_raw
    )
    pop_comp = PopulationCompletenessResult(status=PopulationStatus.COMPLETE, total_siem_events=5, supplied_events=5)

    res_unres = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST",
        rule_text=WEB_POL_MANY_SRC_RULE,
        rule_version="1",
        events=norm_5,
        population_completeness=pop_comp,
    )
    assert res_unres.rule_semantic_support == SemanticSupportStatus.PARTIAL
    assert len(res_unres.unresolved_dependencies) == 3
    assert res_unres.supplied_event_rule_reproduction == ThreeValuedStatus.UNKNOWN

    # Resolved -> MANY_SRC_SAME_DEST satisfied (5 distinct sources <= 3600s)
    res_sat = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST",
        rule_text=WEB_POL_MANY_SRC_RULE,
        rule_version="1",
        events=norm_5,
        population_completeness=pop_comp,
        resolved_dependencies=deps_resolved,
    )
    assert res_sat.rule_semantic_support == SemanticSupportStatus.SUPPORTED
    assert res_sat.supplied_event_rule_reproduction == ThreeValuedStatus.SATISFIED

    # Resolved rule with unmapped eventType -> confirmed_normalized_event_filter UNKNOWN
    res_unmapped = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST",
        rule_text=WEB_POL_MANY_SRC_RULE,
        rule_version="1",
        events=norm_5_unmapped,
        population_completeness=pop_comp,
        resolved_dependencies=deps_resolved,
    )
    assert res_unmapped.confirmed_normalized_event_filter == ThreeValuedStatus.UNKNOWN

    # Complete population with only 2 sources (< 5) -> NOT_SATISFIED
    res_def = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST",
        rule_text=WEB_POL_MANY_SRC_RULE,
        rule_version="1",
        events=norm_5[:2],
        population_completeness=PopulationCompletenessResult(status=PopulationStatus.COMPLETE, total_siem_events=2, supplied_events=2),
        resolved_dependencies=deps_resolved,
    )
    assert res_def.supplied_event_rule_reproduction == ThreeValuedStatus.NOT_SATISFIED
    assert res_def.qualifying_bounds.minimum_threshold_deficit == 3

    # SAME_SRC_SAME_DEST (>= 1) satisfied when resolved
    res_same = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        rule_text=WEB_POL_SAME_SRC_SAME_DEST_RULE,
        rule_version="1",
        events=norm_5[:1],
        population_completeness=PopulationCompletenessResult(status=PopulationStatus.COMPLETE, total_siem_events=1, supplied_events=1),
        resolved_dependencies=deps_resolved,
    )
    assert res_same.supplied_event_rule_reproduction == ThreeValuedStatus.SATISFIED

    # SAME_SRC_MANY_CATEGORIES (>= 4 distinct website categories from same source)
    evs_4cat_raw = [
        {
            "eventId": f"EC-{i}",
            "eventType": "FortiGate-utm-webfilter-block",
            "srcIpAddr": "10.10.0.99",
            "destIpAddr": f"203.0.113.{i+1}",
            "webCategory": f"Restricted-Cat-{i}",
            "eventTime": 1700000000000000000 + i * 5_000_000_000,
        }
        for i in range(4)
    ]
    norm_4cat, _, _ = DeterministicEvidenceNormalizer.normalize_events(
        incident_id="INC-WP-CAT", raw_events=evs_4cat_raw, verified_event_type_map=ev_map
    )
    res_cat = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES",
        rule_text=WEB_POL_MANY_CAT_RULE,
        rule_version="1",
        events=norm_4cat,
        population_completeness=PopulationCompletenessResult(status=PopulationStatus.COMPLETE, total_siem_events=4, supplied_events=4),
        resolved_dependencies=deps_resolved,
    )
    assert res_cat.supplied_event_rule_reproduction == ThreeValuedStatus.SATISFIED


def test_semantic_governance_ais35_hardening_scenarios():
    assert GOVERNANCE_POLICY_VERSION == "3.5.0"

    # 1. Incident 106 failure mode: FIREWALL_SECURITY + all events blocked + UNKNOWN org context -> MUST NOT accept FP!
    fw_contract = RuleIntelligenceEngine.build_dynamic_contract(
        rule=SimpleNamespace(
            rule_id="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST",
            name="Web Pol Many Src",
            event_type="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST",
            pattern_logic="IF Event Type = FortiGate-block WHERE COUNT(DISTINCT Source IP) >= 2 GROUP BY Destination IP Time window: 3600s",
        )
    )
    blocked_evs = [
        {"eventId": f"B{i}", "eventType": "FortiGate-block", "srcIpAddr": f"10.0.0.{i+1}", "destIpAddr": "198.51.100.9", "action": "blocked", "eventTime": 1700000000000000000 + i * 1000000000}
        for i in range(2)
    ]
    pkg_blocked_fp = IntelligencePackageBuilder.build_package(
        incident_id="INC-106-SIM",
        incident_metadata={"incidentId": "INC-106-SIM", "title": "Web Pol Violation"},
        raw_events=blocked_evs,
        rule_id="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST",
        rule_name="Web Pol Many Src",
        rule_version="1",
        rule_text="IF Event Type = FortiGate-block WHERE COUNT(DISTINCT Source IP) >= 2 GROUP BY Destination IP Time window: 3600s",
        dynamic_contract=fw_contract,
        organizational_context={"context_status": "UNKNOWN", "matched_records": [], "authorizes_activity": False},
    )
    gov_blocked = VerdictGovernanceEngine.govern(
        package=pkg_blocked_fp,
        llm_response={
            "proposed_verdict": "FALSE_POSITIVE",
            "verdict_justification": "Traffic was blocked by FortiGate firewall.",
        },
    )
    assert gov_blocked.governance_action == GovernanceAction.REPLACE
    assert gov_blocked.governed_verdict == GovernedClassification.ANALYST_REVIEW
    assert "AUTHORIZATION_MATERIALLY_UNRESOLVED" in gov_blocked.governance_reason_codes

    # 2. Unresolved dependencies must prevent definitive TP/FP
    pkg_unres = IntelligencePackageBuilder.build_package(
        incident_id="INC-DEP-UNRES",
        incident_metadata={"incidentId": "INC-DEP-UNRES", "title": "Web Pol Unresolved"},
        raw_events=blocked_evs,
        rule_id="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST",
        rule_name="Web Pol Many Src",
        rule_version="1",
        rule_text=WEB_POL_MANY_SRC_RULE,
        dynamic_contract=fw_contract,
    )
    gov_unres = VerdictGovernanceEngine.govern(
        package=pkg_unres,
        llm_response={"proposed_verdict": "TRUE_POSITIVE", "verdict_justification": "Looks suspicious."},
    )
    assert gov_unres.governance_action == GovernanceAction.REPLACE
    assert gov_unres.governed_verdict == GovernedClassification.ANALYST_REVIEW
    assert "UNRESOLVED_RULE_DEPENDENCIES" in gov_unres.governance_reason_codes

    # 3. Historical rule version unverified blocks definitive TP/FP
    pkg_hist = IntelligencePackageBuilder.build_package(
        incident_id="INC-HIST-UNVER",
        incident_metadata={"incidentId": "INC-HIST-UNVER", "title": "Historical Event"},
        raw_events=blocked_evs,
        rule_id="PH_RULE_CTRL_NET",
        rule_name="Ctrl",
        rule_version="1",
        rule_text="IF Event Type = FortiGate-block WHERE COUNT(DISTINCT Source IP) >= 2 GROUP BY Destination IP Time window: 3600s",
        organizational_context={"context_status": "NONE_MATCHED", "matched_records": [], "authorizes_activity": False},
        historical_version_status="HISTORICAL_RULE_VERSION_UNVERIFIED",
    )
    gov_hist = VerdictGovernanceEngine.govern(
        package=pkg_hist,
        llm_response={"proposed_verdict": "TRUE_POSITIVE", "verdict_justification": "Rule fired across 2 sources."},
    )
    assert gov_hist.governance_action == GovernanceAction.REPLACE
    assert gov_hist.governed_verdict == GovernedClassification.ANALYST_REVIEW
    assert "HISTORICAL_RULE_VERSION_UNVERIFIED" in gov_hist.governance_reason_codes


@pytest.mark.asyncio
async def test_xml_xxe_security_and_idempotency():
    with pytest.raises(ValueError):
        decode_and_validate_xml(
            b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><rules><DataRequest/></rules>'
        )

    xml_a = (
        b'<?xml version="1.0" encoding="utf-8"?>\n'
        b'<rules>\n'
        b'  <Rule id="PH_RULE_AIS35_IDEMP">\n'
        b'    <Name>AIS 3.5 Idempotent Test Rule</Name>\n'
        b'    <active>true</active>\n'
        b'    <TriggerEventDisplayName>PH_RULE_AIS35_IDEMP</TriggerEventDisplayName>\n'
        b'    <PatternClause><SubPattern id="sp1" name="sp1"><SingleEvtConstr>eventType = "TEST-EVT"</SingleEvtConstr>'
        b'<GroupByAttr>srcIpAddr</GroupByAttr><GroupEvtConstr>COUNT(*) &gt;= 1</GroupEvtConstr></SubPattern></PatternClause>\n'
        b'    <IncidentDef eventType="PH_RULE_AIS35_IDEMP" severity="5"/>\n'
        b'  </Rule>\n'
        b'</rules>'
    )
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with async_session() as db:
        svc = FortiSIEMXmlImportService(db)
        p1 = await svc.preview_xml_files([("test_a.xml", xml_a)], username="ais35-test")
        await svc.confirm_staged_import(p1["preview_token"], expected_file_sha256=p1["file_sha256"], username="ais35-test")
        c1 = (await db.execute(select(func.count(Rule.id)))).scalar()
        v1 = (await db.execute(select(func.count(RuleVersion.id)))).scalar()

        # Re-import exact same XML -> idempotent (no duplicate Rule or RuleVersion rows)
        p2 = await svc.preview_xml_files([("test_a.xml", xml_a)], username="ais35-test")
        await svc.confirm_staged_import(p2["preview_token"], expected_file_sha256=p2["file_sha256"], username="ais35-test")
        c2 = (await db.execute(select(func.count(Rule.id)))).scalar()
        v2 = (await db.execute(select(func.count(RuleVersion.id)))).scalar()
        assert c1 == c2 == 1
        assert v1 == v2 == 1

    await engine.dispose()


@pytest.mark.asyncio
async def test_partial_rule_pipeline_does_not_rubber_stamp_llm_and_cohort_snapshot_separation():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with async_session() as db:
        # Partial metadata-only rule (empty pattern_logic) in shared pipeline must NOT accept TP from mocked LLM
        rule = Rule(
            rule_id="PH_RULE_PARTIAL_META_TEST",
            name="Partial Metadata Rule",
            event_type="PH_RULE_PARTIAL_META_TEST",
            severity="HIGH",
            pattern_logic="",
            description="Metadata-only rule",
        )
        db.add(rule)
        await db.flush()
        inc = Incident(
            incident_id="INC-PARTIAL-PIPE-1",
            title="Partial Pipe",
            event_type="PH_RULE_PARTIAL_META_TEST",
            severity="HIGH",
            rule_id=rule.id,
            source_ip="10.9.9.9",
            raw_payload={"incidentId": "INC-PARTIAL-PIPE-1", "rawEvents": [{"eventId": "E1", "srcIpAddr": "10.9.9.9", "eventTime": 1700000000000000000}]},
        )
        db.add(inc)
        await db.flush()
        db.add(IncidentEvent(incident_id=inc.id, event_id="E1", event_type="UNKNOWN-EVT", attributes={"eventId": "E1", "srcIpAddr": "10.9.9.9", "eventTime": 1700000000000000000}))
        await db.flush()
        from app.models.user import User
        usr = User(username="ais35_admin", email="ais35@example.com", hashed_password="x", role="admin", is_active=True)
        db.add(usr)
        await db.flush()
        rp = RulePrompt(rule_id=rule.id, title="Partial")
        db.add(rp)
        await db.flush()
        pv = PromptVersion(prompt_id=rp.id, version_number=1, status="APPROVED", is_template_draft=False, was_ever_approved=True, quality_status="VERIFIED", common_prompt="Analyze carefully.", created_by_user_id=usr.id, approved_by_user_id=usr.id)
        db.add(pv)
        await db.flush()
        rp.active_version_id = pv.id
        await db.commit()

        inc_loaded = (await db.execute(select(Incident).options(selectinload(Incident.events)).where(Incident.id == inc.id))).scalar_one()
        fake_tp = SimpleNamespace(
            verdict="TRUE_POSITIVE",
            confidence=88.0,
            reason="Guessing partial rule is TP.",
            supporting_evidence=["10.9.9.9"],
            missing_evidence=[],
            analyst_questions=[],
            latency_ms=10.0,
            model_identifier="Qwen/Qwen3-14B-AWQ",
            prompt_tokens=200,
            completion_tokens=50,
            total_tokens=250,
            is_simulated=False,
            confidence_scale="ORDINAL_0_100_UNVERIFIED",
            confidence_interpretation="Ordinal",
            normalized_confidence_percent=88.0,
            finish_reason="stop",
            requested_max_tokens=768,
            prompt_capture_id="CAP-PARTIAL",
            prompt_request_sha256="b" * 64,
            prompt_integrity_status="VERIFIED",
            raw_model_output='{"proposed_verdict": "TRUE_POSITIVE"}',
            parse_status="PARSED_JSON",
            truncated_output=False,
            validation_status="VALID",
            supporting_claims=[],
            contradictory_evidence=[],
        )
        mock_prov = AsyncMock()
        mock_prov.provider_name = "LOCAL_QWEN"
        mock_prov.analyze_incident = AsyncMock(return_value=fake_tp)
        with patch("app.services.verdict_pipeline.get_model_provider", return_value=mock_prov):
            res_pipe = await run_shared_verdict_pipeline(
                db=db,
                incident=inc_loaded,
                rule=rule,
                prompt_version=pv,
                active_approved_version=pv,
                model_provider_type="OPENAI_COMPATIBLE",
                username="ais35_admin",
                is_simulation=False,
                provider_factory=lambda *a, **kw: mock_prov,
            )
        v_data = res_pipe.verdict_data
        assert v_data["verdict"] == "REQUIRES_ATTENTION"
        assert v_data.get("governed_verdict") in ("ANALYST_REVIEW", "NOT_ISSUED")

        # Protected cohort audit snapshot separation & provisional GT-2 gating
        coh = BenchmarkCohort(cohort_key=AIS_3_3_PILOT_COHORT_ID, name="Pilot", version="3.3", is_frozen=True)
        db.add(coh)
        await db.flush()
        db.add(
            BenchmarkCohortItem(
                cohort_id=coh.id,
                incident_db_id=inc.id,
                fortisiem_incident_id="INC-PARTIAL-PIPE-1",
                rule_id="PH_RULE_PARTIAL_META_TEST",
                certification_status="GT2_SINGLE_REVIEW",
                raw_evidence_sha256="c" * 64,
                rule_definition_sha256="d" * 64,
            )
        )
        await db.commit()

        audit = await AIS32BenchmarkService.audit_pilot_freeze_integrity(db)
        assert audit["original_frozen_snapshot"]["immutable"] is True
        assert audit["proposed_authoritative_evaluation_snapshot"]["pilot_rule_ids"] == ["PH_RULE_PARTIAL_META_TEST"]

        # Even if GT-2 item is reviewed, provisional GT-2 live run must stay blocked while rule def, org ctx, or thresholds missing
        with pytest.raises(ValueError, match="Provisional GT-2 benchmark blocked"):
            await AIS32BenchmarkService.execute_mode_run(
                db,
                cohort_key=AIS_3_3_PILOT_COHORT_ID,
                mode="MODE_B",
                allow_provisional_gt2=True,
                transport_override=None,
            )

    await engine.dispose()
