"""
AIS 3.3 — Core Intelligence Closeout, Production Parity, Rule Intelligence,
Organizational Context Scope, Metric Denominators & Unseen Pilot Cohort Tests.
"""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models.actual_prompt_capture import ActualLLMPromptCapture
from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
from app.models.incident import HistoricalGroundTruth, Incident, IncidentEvent
from app.models.learning import LearningRecord
from app.models.prompt import PromptVersion, RulePrompt
from app.models.rule import Rule
from app.models.user import User
from app.services.ais32_benchmark_service import (
    AIS32BenchmarkService,
    AIS_3_2_DEVELOPMENT_COHORT_ID,
    AIS_3_3_PILOT_COHORT_ID,
)
from app.services.blind_review_guard import FROZEN_AIS_2_6E_COHORT_ID
from app.services.deterministic_rule_engine import (
    RuleExpressionParser,
    classify_rule_support,
    has_executable_rule_syntax,
)
from app.services.fortisiem_service import FortiSIEMService
from app.services.organizational_context_service import OrganizationalContextService
from app.services.rule_intelligence_engine import RuleIntelligenceEngine
from app.services.verdict_pipeline import run_shared_verdict_pipeline
from app.utils.datetime_utils import utc_now
from app.utils.security import create_access_token, get_password_hash


def test_fortisiem_native_xml_parsing_and_rule_support_classification():
    native_xml = """
    <Rule id="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST" active="true">
      <Name>Website access policy violation: Multiple Sources and Same Destination</Name>
      <Description>Detects multiple sources hitting blocked web categories.</Description>
      <IncidentDef eventType="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST" severity="7" />
      <PatternClause window="3600">
        <SubPattern id="sp1">
          <SingleEvtConstr>(Event Type IN (PH_DEV_MON_NET_WEB_ACCESS_DENIED, FortiGate-webfilter-block))</SingleEvtConstr>
          <GroupEvtConstr>COUNT(DISTINCT Source IP) >= 5</GroupEvtConstr>
          <GroupByAttr>Destination IP</GroupByAttr>
        </SubPattern>
      </PatternClause>
    </Rule>
    """.strip()

    svc = FortiSIEMService(db=None)  # type: ignore[arg-type]
    parsed = svc._parse_xml_rule(native_xml, "PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST", "Web Pol")
    assert parsed is not None
    assert parsed["rule_id"] == "PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST"
    assert parsed["severity"] == "HIGH"
    assert "COUNT(DISTINCT Source IP) >= 5" in parsed["pattern_logic"]
    assert "Time window: 3600s" in parsed["pattern_logic"]
    assert len(parsed["metadata"]["rule_definition_hash"]) == 64

    # Verify single-source-of-truth classification across all states (zero 3-vs-4 discrepancy)
    r_exec = Rule(
        rule_id="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST",
        name=parsed["name"],
        event_type=parsed["rule_id"],
        status="ACTIVE",
        pattern_logic=parsed["pattern_logic"],
        raw_rule_text=parsed["raw_rule_text"],
        parsed_metadata={"source": "AUTHORITATIVE_XML_IMPORT", "definition_status": "VERIFIED"},
    )
    cls_exec = classify_rule_support(r_exec, contract_approval_state="PROVISIONAL")
    assert cls_exec["classification"] == "COMPLETE_AND_EXECUTABLE"
    assert cls_exec["executable"] is True
    assert cls_exec["approved_for_operational_use"] is False

    # Metadata stub containing English "if" in description MUST NOT falsely parse as executable!
    r_stub = Rule(
        rule_id="PH_RULE_SOME_STUB",
        name="Stub Rule",
        event_type="PH_RULE_SOME_STUB",
        status="ACTIVE",
        pattern_logic="",
        raw_rule_text="Rule: Stub Rule\nDescription: Fires if threshold exceeded.\nDefinitionStatus: INCOMPLETE (Authoritative rule definition not published over incident REST API)",
        parsed_metadata={"source": "AUTO_SYNCED_FROM_INCIDENT", "definition_status": "INCOMPLETE"},
    )
    assert has_executable_rule_syntax(r_stub.raw_rule_text) is False
    cls_stub = classify_rule_support(r_stub)
    assert cls_stub["classification"] == "METADATA_ONLY"
    assert cls_stub["executable"] is False

    r_part = Rule(
        rule_id="PH_RULE_SEQ_PARTIAL",
        name="Sequence Partial Rule",
        event_type="PH_RULE_SEQ_PARTIAL",
        status="ACTIVE",
        pattern_logic="IF Event Type = A FOLLOWED BY Event Type = B WHERE COUNT(Matched Events) >= 1",
        raw_rule_text="IF Event Type = A FOLLOWED BY Event Type = B WHERE COUNT(Matched Events) >= 1",
        parsed_metadata={"source": "AUTHORITATIVE_XML_IMPORT", "definition_status": "VERIFIED"},
    )
    assert classify_rule_support(r_part)["classification"] == "COMPLETE_PARTIALLY_SUPPORTED"

    r_unsup = Rule(
        rule_id="PH_RULE_SEQ",
        name="Sequence Rule",
        event_type="PH_RULE_SEQ",
        status="ACTIVE",
        pattern_logic="IF Event Type = A FOLLOWED BY Event Type = B",
        raw_rule_text="IF Event Type = A FOLLOWED BY Event Type = B",
        parsed_metadata={"source": "AUTHORITATIVE_XML_IMPORT", "definition_status": "VERIFIED"},
    )
    cls_unsup = classify_rule_support(r_unsup)
    assert cls_unsup["classification"] == "COMPLETE_UNSUPPORTED"
    assert cls_unsup["executable"] is False

    r_syn = Rule(rule_id="RULE-SYN-1", name="Synthetic", event_type="RULE-SYN-1", status="ACTIVE", pattern_logic="IF Event Type = X")
    assert classify_rule_support(r_syn)["classification"] == "SYNTHETIC_TEST"
    assert classify_rule_support(None)["classification"] == "MISSING"


@pytest.mark.asyncio
async def test_org_context_scope_prohibited_software_and_incident_timestamp():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with async_session() as db:
        now = utc_now()
        # Scoped admin tool: ONLY authorized on host IT-ADMIN-01 by user itadmin
        await OrganizationalContextService.create_context_record(
            db,
            customer="TENANT1",
            context_type="APPROVED_ADMIN_TOOL",
            context_value="UltraViewer_Service.exe",
            match_pattern="UltraViewer_Service.exe",
            metadata_json={"allowed_hosts": ["IT-ADMIN-01"], "allowed_users": ["itadmin"], "supporting_evidence": "CHG-ADMIN-TOOL-01"},
            valid_from=now - timedelta(days=5),
            valid_until=now + timedelta(days=5),
            created_by="admin",
            auto_approve=True,
            attestation_confirmed=True,
        )
        # Prohibited software NEVER authorizes activity
        await OrganizationalContextService.create_context_record(
            db,
            customer="TENANT1",
            context_type="PROHIBITED_SOFTWARE",
            context_value="MEGAsync.exe",
            match_pattern="MEGAsync.exe",
            created_by="admin",
            auto_approve=True,
        )

        # In-scope match -> authorizes
        in_scope = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="TENANT1",
            allowed_context_types=["APPROVED_ADMIN_TOOL", "PROHIBITED_SOFTWARE"],
            observed_entities={"processes": ["C:\\Program Files\\UltraViewer\\UltraViewer_Service.exe"], "hosts": ["IT-ADMIN-01"], "users": ["itadmin"]},
            incident_timestamp=utc_now(),
        )
        assert in_scope["context_status"] == "VERIFIED_MATCH"
        assert in_scope["authorizes_activity"] is True
        assert in_scope["context_version_hash"]

        # Out-of-scope host -> does NOT authorize!
        out_scope = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="TENANT1",
            allowed_context_types=["APPROVED_ADMIN_TOOL"],
            observed_entities={"processes": ["UltraViewer_Service.exe"], "hosts": ["FINANCE-LAPTOP-09"], "users": ["jdoe"]},
            incident_timestamp=utc_now(),
        )
        assert out_scope["context_status"] == "VERIFIED_MATCH"
        assert out_scope["authorizes_activity"] is False
        assert out_scope["matched_records"][0]["in_scope"] is False

        # Historical timestamp before valid_from -> excluded!
        too_early = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="TENANT1",
            allowed_context_types=["APPROVED_ADMIN_TOOL"],
            observed_entities={"processes": ["UltraViewer_Service.exe"], "hosts": ["IT-ADMIN-01"], "users": ["itadmin"]},
            incident_timestamp=now - timedelta(days=10),
        )
        assert too_early["context_status"] == "UNKNOWN"
        assert too_early["authorizes_activity"] is False

        # Prohibited software -> matched for context enrichment, NEVER authorizes_activity
        prohib = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="TENANT1",
            allowed_context_types=["PROHIBITED_SOFTWARE"],
            observed_entities={"processes": ["MEGAsync.exe"]},
            incident_timestamp=now,
        )
        assert prohib["context_status"] == "VERIFIED_MATCH"
        assert prohib["authorizes_activity"] is False

    await engine.dispose()


@pytest.mark.asyncio
async def test_production_and_benchmark_canonical_request_parity():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    captured_requests = []

    async def _fake_bench_transport(*, system_instruction, user_content, model_name, max_tokens, temperature=0.0):
        captured_requests.append(("BENCHMARK", system_instruction, user_content))
        import re
        m = re.search(r'"evidence_id":"(EV-[^"]+)"', user_content)
        eid = m.group(1) if m else "EV-1"
        return {
            "ok": True,
            "raw_response_text": json.dumps({
                "verdict": "TRUE_POSITIVE",
                "confidence": 92,
                "reason": "Observed unapproved UltraViewer execution matching rule.",
                "supporting_claims": [{
                    "claim_type": "PROCESS_EXECUTION",
                    "field": "process.name",
                    "asserted_value": "UltraViewer_Service.exe",
                    "claim_text": "UltraViewer_Service.exe observed on host.",
                    "cited_evidence_ids": [eid],
                    "evidence_ids": [eid],
                }],
                "evidence_references": [eid],
            }),
            "finish_reason": "stop",
            "latency_ms": 50.0,
            "prompt_tokens": 900,
            "completion_tokens": 120,
            "model_returned": model_name,
            "vllm_response_id": "cmpl-parity-1",
        }

    class _CapturingProdProvider:
        def __init__(self, *args, **kwargs):
            pass

        async def analyze_incident(self, incident_payload, rule_spec, prompt_text, prompt_version_number=1, **kwargs):
            from app.services.model_provider.openai_compatible import OpenAICompatibleProvider
            from app.services.tokenizer_service import ModelTokenizerService
            from app.services.model_provider.base import StructuredModelVerdict

            sys_inst = OpenAICompatibleProvider.build_system_instruction(prompt_text)
            usr_msg = ModelTokenizerService.render_wire_user_message(incident_payload, rule_spec)
            captured_requests.append(("PRODUCTION", sys_inst, usr_msg))
            eid = (incident_payload.get("canonical_evidence") or [{}])[0].get("evidence_id", "EV-1")
            return StructuredModelVerdict(
                incident_id=str(incident_payload.get("incident_id", "")),
                rule_id="PH_RULE_CS_SUSPICIOUS_ACTIVITY",
                verdict="TRUE_POSITIVE",
                confidence=92.0,
                reason="Observed unapproved UltraViewer execution matching rule.",
                supporting_evidence=[eid],
                supporting_claims=[{
                    "claim_type": "PROCESS_EXECUTION",
                    "field": "process.name",
                    "asserted_value": "UltraViewer_Service.exe",
                    "claim_text": "UltraViewer_Service.exe observed on host.",
                    "cited_evidence_ids": [eid],
                    "evidence_ids": [eid],
                }],
                model_identifier="Qwen/Qwen3-14B-AWQ",
                prompt_version_number=prompt_version_number,
                is_simulated=False,
                validation_status="VALID",
                latency_ms=50,
                prompt_tokens=900,
                completion_tokens=120,
                total_tokens=1020,
            )

    async with async_session() as db:
        rule = Rule(
            rule_id="PH_RULE_CS_SUSPICIOUS_ACTIVITY",
            name="Crowdstrike: Suspicious Activity",
            event_type="PH_RULE_CS_SUSPICIOUS_ACTIVITY",
            severity="MEDIUM",
            status="ACTIVE",
            data_source="CrowdStrike",
            pattern_logic="IF Event Type = Crowdstrike-Falcon-EppDetectionSummaryEvent-suspicious-activity WHERE COUNT(Matched Events) >= 1",
            raw_rule_text="OCCURS in any 300 second time window",
        )
        db.add(rule)
        await db.flush()

        rp = RulePrompt(rule_id=rule.id)
        db.add(rp)
        await db.flush()
        pv = PromptVersion(
            prompt_id=rp.id,
            version_number=1,
            status="APPROVED",
            is_template_draft=False,
            common_prompt="SOC Baseline",
            rule_specific_prompt="CrowdStrike Check",
            detection_conditions="Event Type match",
            required_evidence="process.name, endpoint.hostname",
            tp_indicators="Unauthorized remote admin tool",
            fp_indicators="Approved IT tool",
            missing_info_criteria="Missing host",
            escalation_conditions="P1",
            analyst_questions=["Authorized?"],
        )
        db.add(pv)
        await db.flush()
        rp.active_version_id = pv.id

        inc = Incident(
            incident_id="INC-PARITY-9001",
            rule_id=rule.id,
            event_type="PH_RULE_CS_SUSPICIOUS_ACTIVITY",
            title="Crowdstrike: Suspicious Activity",
            severity="MEDIUM",
            status_code=1,
            status_name="Open",
            category="Security",
            customer="ACME",
            source_ip="10.10.1.5",
            reporting_device="HOST-PARITY-1",
            first_seen_epoch=1795000000000,
            raw_payload={"incidentId": "INC-PARITY-9001", "incidentCount": 1},
        )
        db.add(inc)
        await db.flush()
        db.add(
            IncidentEvent(
                incident_id=inc.id,
                event_id="EVT-P-1",
                event_type="Crowdstrike-Falcon-EppDetectionSummaryEvent-suspicious-activity",
                event_receive_time=1795000000000,
                raw_log="UltraViewer_Service.exe launched",
                attributes={
                    "Event Type": "Crowdstrike-Falcon-EppDetectionSummaryEvent-suspicious-activity",
                    "Event Parse Status": 1,
                    "Host Name": "HOST-PARITY-1",
                    "File Name": "UltraViewer_Service.exe",
                    "Command": "C:\\Program Files\\UltraViewer\\UltraViewer_Service.exe",
                    "User": "SYSTEM",
                },
            )
        )
        # Add ground truth that MUST NOT enter either pathway
        db.add(HistoricalGroundTruth(incident_id=inc.id, resolution="True Positive", cleared_reason="SECRET_GT_MUST_NOT_LEAK"))
        coh = BenchmarkCohort(cohort_key="PARITY_COHORT", name="Parity", version="3.3", is_frozen=True)
        db.add(coh)
        await db.flush()
        db.add(
            BenchmarkCohortItem(
                cohort_id=coh.id,
                incident_db_id=inc.id,
                fortisiem_incident_id="INC-PARITY-9001",
                rule_id="PH_RULE_CS_SUSPICIOUS_ACTIVITY",
                customer="ACME",
            )
        )
        await db.commit()

        # Reload with relationships
        from sqlalchemy.orm import selectinload
        inc_loaded = (
            await db.execute(select(Incident).where(Incident.id == inc.id).options(selectinload(Incident.events), selectinload(Incident.rule)))
        ).scalar_one()

        from app.config import settings
        with patch.object(settings, "LOCAL_LLM_CONTEXT_BUDGET", 8192), \
             patch.object(settings, "LOCAL_LLM_MAX_TOKENS", 768), \
             patch.object(settings, "LOCAL_LLM_TARGET_INPUT_BUDGET", 7424):
            prod_res = await run_shared_verdict_pipeline(
                db=db,
                incident=inc_loaded,
                rule=rule,
                prompt_version=pv,
                active_approved_version=pv,
                model_provider_type="OPENAI_COMPATIBLE",
                allow_simulated_fallback=False,
                is_simulation=False,
                is_prod=False,
                provider_factory=lambda _t: _CapturingProdProvider(),
            )
            await AIS32BenchmarkService.execute_mode_run(
                db,
                cohort_key="PARITY_COHORT",
                mode="MODE_B",
                run_key="PARITY-RUN-B",
                max_context_tokens=8192,
                max_completion_tokens=768,
                transport_override=_fake_bench_transport,
            )

    assert len(captured_requests) == 2
    (_tag_p, prod_sys, prod_usr) = captured_requests[0]
    (_tag_b, bench_sys, bench_usr) = captured_requests[1]
    assert prod_sys == bench_sys
    assert prod_usr == bench_usr
    assert "SECRET_GT_MUST_NOT_LEAK" not in prod_usr
    assert prod_res.verdict_data["canonical_prompt_engine"] == "UniversalPromptEngine"
    assert prod_res.verdict_data["canonical_request_sha256"]

    await engine.dispose()


def test_phase_g_metric_denominators_and_abstention_accounting():
    # N=5: 2 TP (1 TP predicted, 1 abstained), 1 FP (1 abstained), 2 INCONCLUSIVE (1 AR, 1 erroneous TP)
    rows = [
        {"execution_status": "COMPLETED", "human_gt_verdict": "TRUE_POSITIVE", "effective_operational_verdict": "TRUE_POSITIVE", "raw_llm_verdict": "TRUE_POSITIVE", "validated_verdict": "TRUE_POSITIVE"},
        {"execution_status": "COMPLETED", "human_gt_verdict": "TRUE_POSITIVE", "effective_operational_verdict": "ANALYST_REVIEW", "raw_llm_verdict": "REQUIRES_ATTENTION", "validated_verdict": "REQUIRES_ATTENTION"},
        {"execution_status": "COMPLETED", "human_gt_verdict": "FALSE_POSITIVE", "effective_operational_verdict": "ANALYST_REVIEW", "raw_llm_verdict": "REQUIRES_ATTENTION", "validated_verdict": "REQUIRES_ATTENTION"},
        {"execution_status": "COMPLETED", "human_gt_verdict": "INCONCLUSIVE", "effective_operational_verdict": "ANALYST_REVIEW", "raw_llm_verdict": "REQUIRES_ATTENTION", "validated_verdict": "REQUIRES_ATTENTION"},
        {"execution_status": "COMPLETED", "human_gt_verdict": "INCONCLUSIVE", "effective_operational_verdict": "TRUE_POSITIVE", "raw_llm_verdict": "TRUE_POSITIVE", "validated_verdict": "TRUE_POSITIVE"},
    ]
    m = AIS32BenchmarkService.compute_full_metrics(rows, "effective_operational_verdict")
    assert m["total_eligible_incidents"] == 5
    assert m["binary_gt_incidents"] == 3
    assert m["definitive_verdicts_all"] == 2  # 1 TP on binary + 1 TP on inconclusive
    assert m["conclusive_decisions"] == 1  # DB
    assert m["correct_binary_decisions"] == 1  # C
    assert m["full_cohort_decision_coverage_pct"] == 40.0  # 2/5
    assert m["binary_label_decision_coverage_pct"] == 33.33  # 1/3
    assert m["selective_binary_accuracy_pct"] == 100.0  # 1/1
    assert m["full_cohort_correct_binary_yield_pct"] == 20.0  # 1/5
    assert m["binary_label_correct_decision_yield_pct"] == 33.33  # 1/3
    assert m["tp_abstentions"] == 1
    assert m["fp_abstentions"] == 1
    assert m["inconclusive_escalated"] == 1
    assert m["inconclusive_definitive_verdicts"] == 1
    assert m["denominator_labels"]["full_cohort_decision_coverage"] == "2/5"
    assert m["denominator_labels"]["binary_label_decision_coverage"] == "1/3"


@pytest.mark.asyncio
async def test_ais33_unseen_pilot_cohort_isolation_and_thresholds_api():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _override_get_db():
        async with async_session() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db

    async with async_session() as db:
        adm = User(
            id="adm-33",
            username="ais33_admin",
            email="ais33@example.com",
            hashed_password=get_password_hash("StrongAdminPass123!"),
            role="Administrator",
            is_active=True,
        )
        db.add(adm)
        r1 = Rule(rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT", name="Scan", event_type="PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT", severity="HIGH", status="ACTIVE")
        r2 = Rule(rule_id="PH_RULE_FGT_Config_Change", name="Config", event_type="PH_RULE_FGT_Config_Change", severity="MEDIUM", status="ACTIVE")
        db.add_all([r1, r2])
        await db.flush()

        # Exposed incident in AIS_2_6E_FROZEN_20 & LearningRecord
        inc_old = Incident(incident_id="OLD-EXPOSED-1", rule_id=r1.id, event_type=r1.event_type, title="Old", severity="HIGH", status_code=1, status_name="Open", category="Net", source_ip="1.1.1.1", reporting_device="FW-1", first_seen_epoch=1795000000000)
        db.add(inc_old)
        await db.flush()
        db.add(IncidentEvent(incident_id=inc_old.id, event_id="EV-OLD-1", event_type=r1.event_type, raw_log="scan", attributes={"srcIpAddr": "1.1.1.1"}))
        old_coh = BenchmarkCohort(cohort_key=FROZEN_AIS_2_6E_COHORT_ID, name="Frozen 20", version="2.6e", is_frozen=True)
        db.add(old_coh)
        await db.flush()
        db.add(BenchmarkCohortItem(cohort_id=old_coh.id, incident_db_id=inc_old.id, fortisiem_incident_id="OLD-EXPOSED-1", rule_id=r1.event_type))
        db.add(LearningRecord(incident_id=inc_old.id, rule_id=r1.id, verified_verdict="TRUE_POSITIVE", verification_status="VERIFIED"))
        db.add(ActualLLMPromptCapture(execution_id="ex-1", incident_id="CAP-EXPOSED-2", rule_id=r1.id, rule_name="Scan", model_name="Qwen", provider_type="VLLM", compiled_system_prompt="s", user_message="u", request_sha256="a"*64, policy_snapshot_hash="b"*64))

        # Add 22 fresh unseen incidents across r1 and r2 + 1 duplicate raw hash + 1 prompt-captured incident
        for i in range(22):
            rr = r1 if i % 2 == 0 else r2
            inc_new = Incident(
                incident_id=f"UNSEEN-{i:03d}",
                rule_id=rr.id,
                event_type=rr.event_type,
                title=f"Unseen {i}",
                severity="MEDIUM",
                status_code=1,
                status_name="Open",
                category="Security",
                source_ip=f"10.2.0.{i+1}",
                reporting_device=f"DEV-{i%4}",
                first_seen_epoch=1795100000000 + i * 7200000,
            )
            db.add(inc_new)
            await db.flush()
            db.add(IncidentEvent(incident_id=inc_new.id, event_id=f"EV-U-{i}", event_type=rr.event_type, raw_log=f"unique log {i}", attributes={"srcIpAddr": f"10.2.0.{i+1}", "seq": i}))

        inc_cap = Incident(incident_id="CAP-EXPOSED-2", rule_id=r1.id, event_type=r1.event_type, title="Cap", severity="HIGH", status_code=1, status_name="Open", category="Net", source_ip="9.9.9.9", reporting_device="FW-9", first_seen_epoch=1795900000000)
        db.add(inc_cap)
        await db.flush()
        db.add(IncidentEvent(incident_id=inc_cap.id, event_id="EV-CAP", event_type=r1.event_type, raw_log="cap log", attributes={"srcIpAddr": "9.9.9.9"}))
        await db.commit()

        tok = create_access_token({"sub": adm.id, "username": adm.username, "role": adm.role})

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post("/api/ais32/cohorts/ais33-pilot/ensure", headers={"Authorization": f"Bearer {tok}"})
        assert res.status_code == 200
        data = res.json()
        assert data["cohort_key"] == AIS_3_3_PILOT_COHORT_ID
        assert data["selected_count"] == 22
        assert data["is_frozen"] is True
        assert data["unique_rules"] == 2

        q_res = await client.get(f"/api/ground-truth/cohorts/{AIS_3_3_PILOT_COHORT_ID}/queue", headers={"Authorization": f"Bearer {tok}"})
        assert q_res.status_code == 200
        q_items = q_res.json()["items"]
        q_fids = {it["fortisiem_incident_id"] for it in q_items}
        assert "OLD-EXPOSED-1" not in q_fids
        assert "CAP-EXPOSED-2" not in q_fids
        assert len(q_fids) == 22

        thr_res = await client.get("/api/ais32/acceptance-thresholds", headers={"Authorization": f"Bearer {tok}"})
        assert thr_res.status_code == 200
        assert thr_res.json()["metrics"]["selective_binary_accuracy_pct"]["min"] == 90.0

    app.dependency_overrides.clear()
    await engine.dispose()
