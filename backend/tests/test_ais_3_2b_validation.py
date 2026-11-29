"""
AIS 3.2b — Regression & Integrity Tests for Cohort Execution, Principle 15 Governance,
Token Compaction, Cache Invalidation, Ground Truth Scoring, and Studio Overview API.
"""

from __future__ import annotations

import pytest
from types import SimpleNamespace

from app.models import (
    BenchmarkCohort,
    BenchmarkCohortItem,
    HistoricalGroundTruth,
    Incident,
    IntelligenceExecutionRecord,
    Rule,
)
from app.schemas.intelligence_package import (
    GovernanceAction,
    GovernedClassification,
    ThreeValuedStatus,
)
from app.services.ais32_benchmark_service import AIS32BenchmarkService
from app.services.deterministic_cache import DeterministicCacheService
from app.services.deterministic_rule_engine import DeterministicRuleEngine, RuleExpressionParser
from app.services.intelligence_package_builder import IntelligencePackageBuilder
from app.services.rule_intelligence_engine import RuleIntelligenceEngine
from app.services.universal_prompt_engine import UniversalPromptEngine
from app.services.verdict_governance_engine import VerdictGovernanceEngine


def test_crowdstrike_and_prisma_time_window_and_attr_resolution():
    cs_rule_txt = """
Pattern: CSDetect
IF
Event Type IN Crowdstrike-Falcon-EppDetectionSummaryEvent-suspicious-activity, Crowdstrike-Falcon-EppDetectionSummaryEvent-suspicious-activity-block
WHERE
COUNT(Matched Events) >= 1
GROUP BY
Host Name, Attack Tactic, Attack Technique, Command, Subtype
Pattern Conditions
PATTERN
CSDetect
OCCURS
in any 300 second time window
"""
    prisma_rule_txt = """
Pattern: Filter_1
IF
Event Type = PaloAltoPrismaSASE-THREAT-file
AND Action = alert
AND Application Name NOT IN ms-update, adobe-update
AND Application Category NOT IN content-delivery-networks
AND File Name REGEXP (?i)\\.(exe|js)$
AND File Name NOT REGEXP (?i)(MicrosoftEdge|onedrive)
WHERE
COUNT(Matched Events) >= 1
GROUP BY
Source User, Source IP, File Name, Application Name, Application Category
Time window: in any 300 second time window
"""
    cs_ast = RuleExpressionParser.parse("PH_RULE_CS_SUSPICIOUS_ACTIVITY", cs_rule_txt)
    assert cs_ast.time_window_seconds == 300
    assert not cs_ast.parse_errors

    prisma_ev = [
        {
            "eventId": "EVT-PRISMA-1",
            "eventType": "file",
            "receiveTime": 1795000000000,
            "attribute": {
                "Event Type": "PaloAltoPrismaSASE-THREAT-file",
                "Event Parse Status": 1,
                "Event Parser Name": "PaloAltoSASE",
                "Action": "alert",
                "Application Name": "web-browsing",
                "Application Category": "travel",
                "File Name": "review.es.system.js",
                "Source User": "corp\\user1",
            },
        }
    ]
    pkg = IntelligencePackageBuilder.build_package(
        incident_id="INC-PRISMA-TEST",
        incident_metadata={"incidentId": "INC-PRISMA-TEST", "title": "Prisma Test"},
        raw_events=prisma_ev,
        rule_id="Prisma_SASE_Suspicious_File_Threat_Detection_",
        rule_name="Prisma SASE",
        rule_version="1",
        rule_text=prisma_rule_txt,
    )
    assert pkg.correlation_execution.time_window_seconds == 300
    assert pkg.correlation_execution.confirmed_normalized_event_filter == ThreeValuedStatus.SATISFIED
    assert pkg.correlation_execution.supplied_event_rule_reproduction == ThreeValuedStatus.SATISFIED


def test_principle_15_satisfied_rule_does_not_force_tp_over_valid_fp():
    rule_txt = "IF Event Type = PaloAltoPrismaSASE-THREAT-file WHERE COUNT(Matched Events) >= 1"
    ev = [
        {
            "eventId": "E1",
            "attribute": {
                "Event Type": "PaloAltoPrismaSASE-THREAT-file",
                "Event Parse Status": 1,
            },
            "receiveTime": 1795000000000,
        }
    ]
    pkg = IntelligencePackageBuilder.build_package(
        incident_id="INC-P15",
        incident_metadata={"incidentId": "INC-P15", "title": "Test"},
        raw_events=ev,
        rule_id="Prisma_SASE_Suspicious_File_Threat_Detection_",
        rule_name="Prisma SASE",
        rule_version="1",
        rule_text=rule_txt,
        retrieval_metadata={"pagination_complete": True, "retrieved_event_count": 1},
    )
    assert pkg.correlation_execution.supplied_event_rule_reproduction == ThreeValuedStatus.SATISFIED

    # With detection_objective_established=None (correlation firing alone != maliciousness),
    # a grounded FALSE_POSITIVE proposal must be ACCEPTED, not forced to TRUE_POSITIVE.
    fp_audit = VerdictGovernanceEngine.govern(
        package=pkg,
        llm_response={
            "proposed_verdict": "FALSE_POSITIVE",
            "verdict_justification": "Observed file review.es.system.js is a benign web widget asset.",
        },
        detection_objective_established=None,
    )
    assert fp_audit.governance_action == GovernanceAction.ACCEPT
    assert fp_audit.governed_verdict == GovernedClassification.FALSE_POSITIVE
    assert fp_audit.verdict_changed is False


@pytest.mark.asyncio
async def test_compaction_preserves_critical_fields_for_multi_event_alert():
    rule = Rule(
        rule_id="PH_RULE_CS_SUSPICIOUS_ACTIVITY",
        name="Crowdstrike: Suspicious Activity",
        event_type="PH_RULE_CS_SUSPICIOUS_ACTIVITY",
        severity="MEDIUM",
        pattern_logic="IF Event Type IN Crowdstrike-Falcon-EppDetectionSummaryEvent-suspicious-activity-block WHERE COUNT(Matched Events) >= 1",
        raw_rule_text="OCCURS in any 300 second time window",
    )
    events = [
        SimpleNamespace(
            event_id=f"68871297330091{i:05d}",
            event_type="Crowdstrike-Falcon-EppDetectionSummaryEvent-suspicious-activity-block",
            event_receive_time=1793791941000 + i * 1000,
            raw_log=f"raw syslog line {i} " + ("x" * 200),
            attributes={
                "Event Type": "Crowdstrike-Falcon-EppDetectionSummaryEvent-suspicious-activity-block",
                "Event Parse Status": 1,
                "Host Name": "TSI-IT-002-200",
                "Command": '"C:\\Program Files (x86)\\UltraViewer\\UltraViewer_Service.exe"',
                "File Name": "UltraViewer_Service.exe",
                "User": "SYSTEM",
            },
        )
        for i in range(34)
    ]
    inc = SimpleNamespace(
        id="inc-uuid-34",
        incident_id="99934001",
        title="Crowdstrike: Suspicious Activity",
        severity="MEDIUM",
        category="Security",
        subcategory="",
        source_ip="10.0.0.5",
        reporting_device="TSI-IT-002-200",
        reporting_ip="10.0.0.5",
        event_type="PH_RULE_CS_SUSPICIOUS_ACTIVITY",
        first_seen_epoch=1793791941000,
        last_seen_epoch=1793795000000,
        created_at_epoch=1793791941000,
        raw_payload={"incidentId": "99934001"},
        events=events,
        rule=rule,
    )
    dyn_c = RuleIntelligenceEngine.build_dynamic_contract(rule=rule)
    comp = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc,
        rule=rule,
        contract=dyn_c,
        fortisiem_incident_id="99934001",
        verify_remote_tokenize=False,
    )
    assert comp["overflow_error"] is None
    assert comp["wire_token_audit"]["token_count"] <= 7168
    assert comp["evidence_audit"]["critical_evidence_dropped"] == []


def test_deterministic_cache_binds_all_phase_f_dimensions():
    base = dict(
        incident_id="INC-F",
        evidence_hash="e1",
        rule_definition_hash="r1",
        normalization_version="3.2a.1",
        evaluator_version="3.2a.1",
        context_version="c1",
        governance_policy_version="3.2a.1",
        contract_hash="ch1",
        completeness_hash="cm1",
        package_schema_version="3.2a.1",
        prompt_policy_hash="pp1",
        model_config_hash="mc1",
    )
    k0 = DeterministicCacheService.build_cache_key(**base)
    for field, alt in [
        ("contract_hash", "ch2"),
        ("completeness_hash", "cm2"),
        ("package_schema_version", "3.2b.1"),
        ("prompt_policy_hash", "pp2"),
        ("model_config_hash", "mc2"),
    ]:
        assert DeterministicCacheService.build_cache_key(**{**base, field: alt}) != k0


@pytest.mark.asyncio
async def test_evaluate_run_gt1_historical_fallback_and_overview_api(client, db_session, admin_token):
    inc = Incident(
        incident_id="132999999",
        event_type="PH_RULE_CS_SUSPICIOUS_ACTIVITY",
        title="Historical GT1 Fallback Incident",
        severity="MEDIUM",
        status_code=1,
        status_name="Open",
        category="Security",
        source_ip="10.0.0.1",
        reporting_device="HOST-1",
    )
    db_session.add(inc)
    await db_session.flush()
    db_session.add(
        HistoricalGroundTruth(
            incident_id=inc.id,
            resolution="False Positive",
            cleared_reason="Verified benign",
            cleared_user="analyst1",
        )
    )
    cohort = BenchmarkCohort(cohort_key="AIS_GT1_TEST", name="GT1 Test", version="3.2b")
    db_session.add(cohort)
    await db_session.flush()
    db_session.add(
        BenchmarkCohortItem(
            cohort_id=cohort.id,
            incident_db_id=inc.id,
            fortisiem_incident_id="132999999",
            rule_id="PH_RULE_CS_SUSPICIOUS_ACTIVITY",
            certification_status="GT1_HISTORICAL_ONLY",
            certified_verdict=None,
        )
    )
    db_session.add(
        IntelligenceExecutionRecord(
            run_id="RUN-GT1",
            run_key="RUN-GT1-KEY",
            cohort_key="AIS_GT1_TEST",
            mode="MODE_B",
            fortisiem_incident_id="132999999",
            incident_db_id=inc.id,
            rule_id="PH_RULE_CS_SUSPICIOUS_ACTIVITY",
            archetype="ENDPOINT_SECURITY",
            execution_status="COMPLETED",
            raw_llm_verdict="FALSE_POSITIVE",
            validated_verdict="FALSE_POSITIVE",
            effective_operational_verdict="FALSE_POSITIVE",
            validator_status="VALIDATED",
            grounding_ratio=1.0,
            latency_ms=100.0,
            prompt_tokens=500,
            completion_tokens=80,
        )
    )
    await db_session.commit()

    ev = await AIS32BenchmarkService.evaluate_run(db_session, run_key="RUN-GT1-KEY", mode="MODE_B")
    assert ev["gt_provenance_breakdown"]["GT1_HISTORICAL_ONLY"] == 1
    assert ev["raw_llm_metrics"]["binary_gt_incidents"] == 1
    assert ev["raw_llm_metrics"]["conclusive_accuracy_pct"] == 100.0

    ov_res = await client.get("/api/ais32/overview", headers={"Authorization": f"Bearer {admin_token}"})
    assert ov_res.status_code == 200
    ov = ov_res.json()
    assert "rule_contract_readiness" in ov
    assert "live_model_status" in ov
    assert ov["overall_acceptance_status"] == "NOT_MEASURED"


def test_prisma_sase_subtype_vs_event_type_no_false_conflict():
    """PANW Subtype='file' alongside eventType='PaloAltoPrismaSASE-THREAT-file' must not raise a false conflict."""
    raw_events = [
        {
            "eventId": "8067495058999992391",
            "eventType": "PaloAltoPrismaSASE-THREAT-file",
            "receiveTime": 1793845402000,
            "rawMessage": '<14>1 2026-11-05T02:23:22Z host fw - - - {"LogType":"THREAT","Subtype":"file","Action":"alert","FileName":"review.es.system.js"}',
            "attribute": {
                "Event Type": "PaloAltoPrismaSASE-THREAT-file",
                "Event Parse Status": "1",
                "Event Parser Name": "PaloAltoSASE",
                "Source IP": "172.25.6.101",
                "Destination IP": "13.35.36.32",
            },
        }
    ]
    pkg = IntelligencePackageBuilder.build_package(
        incident_id="132596403",
        incident_metadata={"incident_id": "132596403", "title": "Prisma SASE"},
        raw_events=raw_events,
        rule_id="Prisma_SASE_Suspicious_File_Threat_Detection_",
        rule_name="Prisma SASE: Suspicious File Threat Detection",
        rule_version="1",
        rule_text='Expression: ( Event Type = PaloAltoPrismaSASE-THREAT-file AND Action = alert ) COUNT(*) >= 1 in any 5 minute time window',
    )
    assert pkg.input_conflicts == []
    assert pkg.normalized_evidence[0].normalized_event_type == "PaloAltoPrismaSASE-THREAT-file"


def test_governance_accepts_incident_scoped_canonical_ev_ids_and_rejects_cross_incident():
    """VerdictGovernanceEngine must accept canonical EV-{inc}-{event}-{field} citations while still rejecting cross-incident/fake IDs."""
    raw_events = [
        {
            "eventId": "6887129733009796747",
            "eventType": "Crowdstrike-Falcon-EppDetectionSummaryEvent-suspicious-activity-block",
            "receiveTime": 1793845402000,
            "attribute": {
                "Event Type": "Crowdstrike-Falcon-EppDetectionSummaryEvent-suspicious-activity-block",
                "Event Parse Status": "1",
                "Host Name": "PC-TSI-DC",
            },
        }
    ]
    pkg = IntelligencePackageBuilder.build_package(
        incident_id="132474210",
        incident_metadata={"incident_id": "132474210"},
        raw_events=raw_events,
        rule_id="PH_RULE_CS_SUSPICIOUS_ACTIVITY",
        rule_name="Crowdstrike: Suspicious Activity",
        rule_version="1",
        rule_text="WHERE Event Type = Crowdstrike-Falcon-EppDetectionSummaryEvent-suspicious-activity-block HAVING COUNT(*) >= 1 in any 300 second time window",
    )
    valid_ids = {
        "EV-132474210-6887129733009796747-process_name",
        "EV-132474210-TOP-endpoint_hostname",
    }
    gov_ok = VerdictGovernanceEngine.govern(
        package=pkg,
        llm_response={
            "proposed_verdict": "ANALYST_REVIEW",
            "security_claims": [
                {
                    "claim_id": "CLM-1",
                    "claim_type": "PROCESS_EXECUTION",
                    "subject": "process.name",
                    "value": "UltraViewer_Service.exe",
                    "cited_evidence_ids": ["EV-132474210-6887129733009796747-process_name"],
                }
            ],
        },
        valid_canonical_evidence_ids=valid_ids,
    )
    assert gov_ok.unsupported_claims == []
    assert gov_ok.governance_action.value == "ACCEPT"

    gov_cross = VerdictGovernanceEngine.govern(
        package=pkg,
        llm_response={
            "proposed_verdict": "ANALYST_REVIEW",
            "security_claims": [
                {
                    "claim_id": "CLM-BAD",
                    "claim_type": "PROCESS_EXECUTION",
                    "subject": "process.name",
                    "value": "evil.exe",
                    "cited_evidence_ids": ["EV-999999999-6887129733009796747-process_name"],
                }
            ],
        },
        valid_canonical_evidence_ids=valid_ids,
    )
    assert len(gov_cross.unsupported_claims) == 1

