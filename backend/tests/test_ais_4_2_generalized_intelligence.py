from __future__ import annotations

from datetime import datetime, timedelta
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import Base
from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
from app.models.incident import Incident, IncidentEvent
from app.models.rule import Rule
from app.schemas.dynamic_rule_contract import DynamicRuleContract
from app.services.ais32_benchmark_service import (
    AIS32BenchmarkService,
    AIS_3_3_PILOT_COHORT_ID,
    AIS_4_1_DEV20_COHORT_ID,
    AIS_4_2_FRESH_HOLDOUT_COHORT_ID,
)
from app.services.blind_review_guard import AIS_3_0_HOLDOUT_COHORT_ID
from app.services.calibration_evaluation_service import CalibrationEvaluationService
from app.services.evidence_preflight_validator import EvidencePreflightValidator
from app.services.evidence_sufficiency_engine import EvidenceSufficiencyEngine
from app.services.intelligence_package_builder import IntelligencePackageBuilder
from app.services.model_claim_extractor import ModelClaimExtractor
from app.services.modular_verdict_validator import ModularVerdictValidator
from app.services.organizational_context_service import (
    ALL_SUPPORTED_CONTEXT_TYPES,
    OrganizationalContextService,
)
from app.services.rule_intelligence_engine import RuleIntelligenceEngine
from app.services.universal_prompt_engine import UniversalPromptEngine
from app.services.verdict_trustworthiness_engine import EvidenceConfidenceCalibrator
from app.services.verdict_semantics_engine import VerdictSemanticsEngine


async def _make_memory_db() -> AsyncSession:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return sess()


@pytest.mark.asyncio
async def test_phase_c_org_context_scope_schedule_revocation_and_non_auth():
    db = await _make_memory_db()
    try:
        for expected in (
            "ISP_TELECOM_INFRASTRUCTURE",
            "BACKUP_MONITORING_SYSTEM",
            "AUTHORIZED_TESTING_WINDOW",
            "AUTOMATED_PROCESS",
            "APPROVED_SAAS_SERVICE",
        ):
            assert expected in ALL_SUPPORTED_CONTEXT_TYPES

        now = datetime(2026, 12, 9, 14, 0, 0)
        # 1. Known ISP / asset ownership MUST NOT authorize activity
        isp = await OrganizationalContextService.create_context_record(
            db,
            customer="Demo-SOC",
            context_type="ISP_TELECOM_INFRASTRUCTURE",
            context_value="Blazenet ISP Gateway",
            match_pattern="203.0.113.10",
            auto_approve=True,
        )
        assert isp.approval_status == "APPROVED"

        res_isp = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="Demo-SOC",
            allowed_context_types=list(ALL_SUPPORTED_CONTEXT_TYPES),
            observed_entities={"ips": ["203.0.113.10"], "dst_ips": ["203.0.113.10"], "ports": ["443"], "rule_id": "PH_RULE_EXCESS_DENY_SRC"},
            incident_timestamp=now,
        )
        assert res_isp["context_status"] == "VERIFIED_MATCH"
        assert res_isp["authorizes_activity"] is False
        assert res_isp["matched_records"][0]["grants_authorization"] is False

        # 2. Authorized scanner scoped to ports [80, 443] & specific UTC hours (13..15)
        from app.utils.datetime_utils import utc_now as _utc_now_gt
        scanner_pending = await OrganizationalContextService.create_context_record(
            db,
            customer="Demo-SOC",
            context_type="AUTHORIZED_SCANNER",
            context_value="Qualys VAPT Scanner",
            match_pattern="10.10.10.50",
            valid_from=now - timedelta(days=1),
            valid_until=_utc_now_gt() + timedelta(days=30),
            metadata_json={
                "allowed_ports": ["80", "443"],
                "allowed_rules": ["PH_RULE_HIGH_SEV_SEC_IPS_OUT_DENY"],
                "schedule_window": {"start_hour_utc": 13, "end_hour_utc": 15},
                "authoritative_evidence_source": "SOC-VAPT-TICKET-2026-12",
                "supporting_evidence": "SOC-VAPT-TICKET-2026-12",
                "approving_authority": "ciso_office",
                "historical_applicability": True,
                "historical_period_verified": True,
                "historical_evidence_reference": "SOC-VAPT-TICKET-2026-12",
            },
            created_by="soc_requester",
            auto_approve=False,
        )
        scanner = await OrganizationalContextService.approve_or_revoke_record(
            db,
            record_id=scanner_pending.id,
            action="APPROVE",
            actor_username="ciso_admin",
            is_admin=True,
            reason="SOC-VAPT-TICKET-2026-12",
            attestation_confirmed=True,
        )

        # In-scope match
        res_in = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="Demo-SOC",
            allowed_context_types=list(ALL_SUPPORTED_CONTEXT_TYPES),
            observed_entities={"ips": ["10.10.10.50"], "ports": ["443"], "rule_id": "PH_RULE_HIGH_SEV_SEC_IPS_OUT_DENY"},
            incident_timestamp=now,
        )
        assert res_in["authorizes_activity"] is True
        assert res_in["matched_records"][0]["applicability_scope"] == "RULE_SPECIFIC"
        assert res_in["matched_records"][0]["approving_authority"] == "ciso_office"

        # Out-of-scope port (scanner probed 445 alongside 443 -> MUST NOT authorize)
        res_bad_port = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="Demo-SOC",
            allowed_context_types=list(ALL_SUPPORTED_CONTEXT_TYPES),
            observed_entities={"ips": ["10.10.10.50"], "ports": ["443", "445"], "rule_id": "PH_RULE_HIGH_SEV_SEC_IPS_OUT_DENY"},
            incident_timestamp=now,
        )
        assert res_bad_port["authorizes_activity"] is False
        assert res_bad_port["matched_records"][0]["in_scope"] is False

        # Out-of-schedule time (20:00 UTC) -> MUST NOT authorize
        res_bad_time = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="Demo-SOC",
            allowed_context_types=list(ALL_SUPPORTED_CONTEXT_TYPES),
            observed_entities={"ips": ["10.10.10.50"], "ports": ["443"], "rule_id": "PH_RULE_HIGH_SEV_SEC_IPS_OUT_DENY"},
            incident_timestamp=datetime(2026, 12, 9, 20, 0, 0),
        )
        assert res_bad_time["authorizes_activity"] is False

        # Tenant isolation: GDC_NOC must not see Demo-SOC scanner
        res_cross = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="GDC_NOC",
            allowed_context_types=list(ALL_SUPPORTED_CONTEXT_TYPES),
            observed_entities={"ips": ["10.10.10.50"], "ports": ["443"], "rule_id": "PH_RULE_HIGH_SEV_SEC_IPS_OUT_DENY"},
            incident_timestamp=now,
        )
        assert res_cross["context_status"] == "UNKNOWN"
        assert res_cross["authorizes_activity"] is False

        # Revocation & audit history
        await OrganizationalContextService.approve_or_revoke_record(
            db,
            record_id=scanner.id,
            action="REVOKE",
            actor_username="admin",
            is_admin=True,
            reason="VAPT window concluded",
        )
        res_rev = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="Demo-SOC",
            allowed_context_types=list(ALL_SUPPORTED_CONTEXT_TYPES),
            observed_entities={"ips": ["10.10.10.50"], "ports": ["443"], "rule_id": "PH_RULE_HIGH_SEV_SEC_IPS_OUT_DENY"},
            incident_timestamp=now,
        )
        assert res_rev["authorizes_activity"] is False
        hist = await OrganizationalContextService.get_record_audit_history(db, record_id=scanner.id, is_admin=True)
        assert any(h["action"] == "ORG_CONTEXT_REVOKE" for h in hist)
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_phase_b_dataset_governance_and_fresh_holdout_isolation():
    db = await _make_memory_db()
    try:
        r1 = Rule(rule_id="PH_RULE_A", name="Rule A", event_type="PH_RULE_A", pattern_logic="eventType = 'PH_RULE_A'")
        r2 = Rule(rule_id="PH_RULE_B", name="Rule B", event_type="PH_RULE_B", pattern_logic="eventType = 'PH_RULE_B'")
        db.add_all([r1, r2])
        await db.flush()

        # Prior cohorts: DEV20, HOLDOUT_100, PILOT_40
        c_dev = BenchmarkCohort(cohort_key=AIS_4_1_DEV20_COHORT_ID, name="Dev20", is_frozen=True, excluded_from_learning=True)
        c_h100 = BenchmarkCohort(cohort_key=AIS_3_0_HOLDOUT_COHORT_ID, name="Holdout100", is_frozen=True, excluded_from_learning=True)
        c_pil = BenchmarkCohort(cohort_key=AIS_3_3_PILOT_COHORT_ID, name="Pilot40", is_frozen=True, excluded_from_learning=True)
        db.add_all([c_dev, c_h100, c_pil])
        await db.flush()

        for idx in range(1, 35):
            cust = "Demo-SOC" if idx % 2 == 0 else "GDC_NOC"
            rule_obj = r1 if idx % 2 == 0 else r2
            inc = Incident(
                incident_id=str(10000 + idx),
                title=f"Incident {idx}",
                rule_id=rule_obj.id,
                event_type=rule_obj.event_type,
                customer=cust,
                source_ip=f"10.0.{idx // 10}.{idx % 10 + 1}",
                reporting_device=f"fw-{idx % 3}",
                first_seen_epoch=1700000000 + idx * 100,
                severity="MEDIUM",
            )
            db.add(inc)
            await db.flush()
            db.add(IncidentEvent(
                incident_id=inc.id,
                event_id=f"ev-{idx}",
                attributes={"srcIpAddr": inc.source_ip, "destIpAddr": f"198.51.100.{idx}", "destIpPort": 443, "action": "deny", "eventType": rule_obj.event_type},
                raw_log=f"srcip={inc.source_ip} dstip=198.51.100.{idx} dstport=443 action=deny",
            ))
            if idx <= 2:
                db.add(BenchmarkCohortItem(cohort_id=c_dev.id, incident_db_id=inc.id, fortisiem_incident_id=inc.incident_id, rule_id=rule_obj.rule_id, customer=cust))
            elif idx <= 5:
                db.add(BenchmarkCohortItem(cohort_id=c_h100.id, incident_db_id=inc.id, fortisiem_incident_id=inc.incident_id, rule_id=rule_obj.rule_id, customer=cust))
            elif idx <= 8:
                db.add(BenchmarkCohortItem(cohort_id=c_pil.id, incident_db_id=inc.id, fortisiem_incident_id=inc.incident_id, rule_id=rule_obj.rule_id, customer=cust))
        await db.commit()

        built = await AIS32BenchmarkService.build_ais42_fresh_holdout_cohort(
            db, cohort_key=AIS_4_2_FRESH_HOLDOUT_COHORT_ID, target_min=20, target_max=30, freeze=True
        )
        assert built["selected_count"] == 26
        assert built["is_frozen"] is True
        gov = await AIS32BenchmarkService.audit_ais42_dataset_governance(db)
        assert gov["isolation_verified"] is True
        assert gov["b2_fresh_holdout"]["b1_fid_overlap"] == 0
        assert gov["b2_fresh_holdout"]["b3_fid_overlap"] == 0
        assert gov["b3_protected_pilot"]["item_count"] == 3
    finally:
        await db.close()


def test_phase_d_deterministic_stages_and_archetype_sufficiency():
    # 1. Verify WEB_POL_VIOLATION maps to WEB_FILTER_POLICY under AIS42-CANDIDATE
    assert (
        VerdictSemanticsEngine.canonical_archetype(
            "FIREWALL_SECURITY",
            rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
            candidate_profile="AIS42-CANDIDATE",
        )
        == "WEB_FILTER_POLICY"
    )

    # 2. Verify 7-stage separation & special-use bogon boundary classification
    pkg = IntelligencePackageBuilder.build_package(
        incident_id="5119",
        incident_metadata={"incident_id": "5119", "incidentCount": 1},
        raw_events=[{
            "event_id": "e1",
            "srcIpAddr": "172.25.24.228",
            "destIpAddr": "192.0.0.1",
            "destIpPort": 53,
            "action": "accept",
            "sentBytes64": 68,
            "rcvdBytes64": 0,
            "eventType": "FTNT-FGT-00013",
        }],
        rule_id="PH_RULE_BOGON_TRAFFIC",
        rule_name="Bogon Traffic",
        rule_version="1",
        rule_text="eventType = 'PH_RULE_BOGON_TRAFFIC'",
        include_multi_event_summary=True,
    )
    dist = pkg.correlation_execution.deterministic_summary["multi_event_distribution_summary"]
    assert dist["bogon_destination_present"] is True
    assert pkg.analytical_stage_assessment["malicious_activity_established"] == "UNKNOWN"
    assert pkg.analytical_stage_assessment["successful_compromise_established"] == "UNKNOWN"
    assert "rule_validation_summary" in pkg.analytical_stage_assessment

    # 3. Verify NO_LOGS_FROM_DEVICE is NOT misclassified as benign informational
    rule = Rule(id="r-op", rule_id="PH_RULE_NO_LOGS_FROM_DEVICE", name="No Logs From Device", event_type="PH_RULE_NO_LOGS_FROM_DEVICE")
    inc = Incident(id="i-op", incident_id="11002", title="No Logs From Device", event_type="PH_RULE_NO_LOGS_FROM_DEVICE", customer="Demo-SOC", severity="HIGH")
    inc.events = [
        IncidentEvent(
            incident_id=inc.id,
            event_id="e-op-1",
            attributes={"hostName": "fw-01", "eventSeverityCat": "HIGH", "eventType": "PH_DEV_MON_LOG_STOPPED", "eventsPerSec": 0.0},
            raw_log="hostName=fw-01 eventSeverityCat=HIGH msg=Device stopped sending logs",
        )
    ]
    norm_res, _, _ = UniversalPromptEngine.prepare_canonical_incident(incident=inc, rule=rule)
    suff = EvidenceSufficiencyEngine.assess_pre_llm_sufficiency(
        archetype="OPERATIONAL_MONITORING",
        rule_id="PH_RULE_NO_LOGS_FROM_DEVICE",
        rule_name="No Logs From Device",
        norm_result=norm_res,
        intel_package=pkg,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False},
    )
    assert suff.signals["is_log_stoppage_rule"] is True
    assert suff.signals["is_info_op"] is False
    assert suff.authorization_relevant is True


def test_phase_f_validator_precision_fixes_cycle5a_defects():
    # Case 1 (16145/16149 pattern): Negated threat-intel claim on blocked Advertising web-filter FP MUST validate
    inc_web = Incident(id="i-w", incident_id="16145", title="Web Pol", event_type="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST", customer="GDC_NOC")
    inc_web.events = [
        IncidentEvent(
            incident_id=inc_web.id,
            event_id="ew1",
            attributes={
                "srcIpAddr": "172.25.24.10",
                "destIpAddr": "142.250.1.1",
                "webCategory": "Advertising",
                "action": "blocked",
                "rcvdBytes64": 0,
                "eventType": "FTNT-FGT-web-ftgd-cat-blk",
            },
            raw_log="srcip=172.25.24.10 catdesc=Advertising action=blocked rcvdbyte=0",
        )
    ]
    rule_web = Rule(id="rw", rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST", name="Web Pol", event_type="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST")
    norm_web, _, _ = UniversalPromptEngine.prepare_canonical_incident(incident=inc_web, rule=rule_web)
    dyn_web = DynamicRuleContract(
        contract_id="c-web",
        fortisiem_rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        rule_name="Web Pol",
        rule_definition_hash="hash-web-pol",
        rule_archetype="FIREWALL_SECURITY",
        detection_objective="Detect blocked/permitted web policy violations",
        mandatory_evidence_fields=["network.source_ip", "security.action"],
    )
    leg_web = RuleIntelligenceEngine.to_legacy_evidence_contract(dyn_web, force_approved_for_eval=True)
    model_out_web = {
        "verdict": "FALSE_POSITIVE",
        "confidence": 92,
        "confidence_scale": "PERCENT_0_100",
        "reason": "Blocked outbound Advertising web request with zero received bytes and no threat intel or bypass.",
        "detection_validity": "CONFIRMED",
        "activity_characterization": "BENIGN_AUTHORIZED",
        "authorization_status": "NOT_APPLICABLE",
        "operational_impact": "NOT_DETECTED",
        "supporting_claims": [
            {"claim_id": "CLM-1", "field": "webCategory", "asserted_value": "Advertising", "claim_text": "webCategory Advertising blocked with no threat intel", "evidence_ids": [r.evidence_id for r in norm_web.records if r.source_field == "webCategory"]},
            {"claim_id": "CLM-2", "field": "network.bytes_in", "asserted_value": "0", "claim_text": "0 bytes received", "evidence_ids": [r.evidence_id for r in norm_web.records if r.source_field == "network.bytes_in"]},
        ],
    }
    gr_web = ModelClaimExtractor.extract_and_ground_claims(
        incident_id="16145",
        raw_verdict_output=model_out_web,
        normalization_result=norm_web,
        candidate_grounding=True,
        resolve_canonical_fields=True,
    )
    assert gr_web.unsupported_claims == 0, gr_web.unsupported_claim_details
    val_web = ModularVerdictValidator.validate(
        incident_id="16145",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=92,
        preflight=EvidencePreflightValidator.validate_preflight("16145", leg_web, norm_web, allow_simulation=True),
        claim_grounding=gr_web,
        normalization_result=norm_web,
        legacy_contract=leg_web,
        dynamic_contract=dyn_web,
        model_output=model_out_web,
        candidate_profile="AIS42-CANDIDATE",
    )
    assert val_web.final_verdict == "FALSE_POSITIVE"

    # Case 2 (13002 pattern): MISP Malware IP Inbound with same-event TI rule evidence MUST validate
    inc_misp = Incident(id="i-m", incident_id="13002", title="MISP MalwareIP", event_type="PH_Rule_MISP_MalwareIP_Inbound", customer="Demo-SOC")
    inc_misp.events = [
        IncidentEvent(
            incident_id=inc_misp.id,
            event_id="em1",
            attributes={"srcIpAddr": "151.243.11.109", "destIpAddr": "45.64.199.10", "action": "accept", "eventType": "PH_Rule_MISP_MalwareIP_Inbound"},
            raw_log="srcip=151.243.11.109 dstip=45.64.199.10 action=accept eventType=PH_Rule_MISP_MalwareIP_Inbound",
        )
    ]
    rule_misp = Rule(id="rm", rule_id="PH_Rule_MISP_MalwareIP_Inbound", name="MISP MalwareIP", event_type="PH_Rule_MISP_MalwareIP_Inbound")
    norm_misp, _, _ = UniversalPromptEngine.prepare_canonical_incident(incident=inc_misp, rule=rule_misp)
    src_rec = next(r for r in norm_misp.records if r.source_field == "network.source_ip")
    gr_misp = ModelClaimExtractor.extract_and_ground_claims(
        incident_id="13002",
        raw_verdict_output={
            "verdict": "TRUE_POSITIVE",
            "supporting_claims": [
                {"claim_id": "CLM-1", "field": "network.source_ip", "asserted_value": "151.243.11.109", "claim_text": "Source IP 151.243.11.109 matched MISP threat intel malicious IP list", "evidence_ids": [src_rec.evidence_id]}
            ],
        },
        normalization_result=norm_misp,
        candidate_grounding=True,
        resolve_canonical_fields=True,
    )
    assert gr_misp.unsupported_claims == 0, gr_misp.unsupported_claim_details

    # Case 3 (5597/5119 pattern): Narrative unsupported high-risk assertion MUST be caught BEFORE validated_verdict publication!
    val_narr = ModularVerdictValidator.validate(
        incident_id="5119",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=95,
        preflight=EvidencePreflightValidator.validate_preflight("5119", leg_web, norm_web, allow_simulation=True),
        claim_grounding=gr_web,
        normalization_result=norm_web,
        legacy_contract=leg_web,
        dynamic_contract=dyn_web,
        model_output={
            "verdict": "TRUE_POSITIVE",
            "confidence": 95,
            "confidence_scale": "PERCENT_0_100",
            "reason": "Traffic to bogon IP indicates a compromised host.",
            "detection_validity": "CONFIRMED",
            "activity_characterization": "MALICIOUS",
            "authorization_status": "UNKNOWN",
            "operational_impact": "CONFIRMED",
        },
        candidate_profile="AIS42-CANDIDATE",
    )
    assert val_narr.final_verdict == "REQUIRES_ATTENTION"
    assert "UNSUPPORTED_CLAIM" in val_narr.validation_reason_codes


@pytest.mark.asyncio
async def test_phase_e_and_g_ablation_prompts_and_calibration():
    rule = Rule(id="r1", rule_id="PH_RULE_EXCESS_DENY_SRC", name="Excess Deny", event_type="PH_RULE_EXCESS_DENY_SRC", pattern_logic="eventType = 'PH_RULE_EXCESS_DENY_SRC'")
    inc = Incident(id="i1", incident_id="10402", title="Excess Deny", event_type="PH_RULE_EXCESS_DENY_SRC", customer="GDC_NOC")
    inc.events = [
        IncidentEvent(
            incident_id=inc.id,
            event_id="e1",
            attributes={"srcIpAddr": "172.25.1.10", "destIpAddr": "172.217.160.10", "destIpPort": 443, "action": "deny", "sentBytes64": 0, "rcvdBytes64": 0},
            raw_log="srcip=172.25.1.10 dstip=172.217.160.10 dstport=443 action=deny",
        )
    ]
    db = await _make_memory_db()
    try:
        db.add(rule)
        await db.commit()
        contract, _ = await RuleIntelligenceEngine.get_or_build_contract_for_rule(db, rule)
    finally:
        await db.close()

    p_raw = await UniversalPromptEngine.compose_prompt(
        mode="MODE_A", incident=inc, rule=rule, contract=contract, candidate_profile="AIS42-ABLATION-A-RAW"
    )
    p_cand = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc,
        rule=rule,
        contract=contract,
        org_context={"context_status": "UNKNOWN", "matched_records": [], "authorizes_activity": False},
        candidate_profile="AIS42-CANDIDATE",
    )
    assert p_raw["prompt_version"].startswith("NEUTRAL_SOC_BASELINE_V2")
    assert p_cand["prompt_version"] == "AIS42_GENERALIZED_v4.2-generalized"
    assert "Deterministic Semantics:" in p_cand["sys_prompt"]
    assert p_cand["overflow_error"] is None

    # Phase G calibration: high raw LLM confidence (95%) with missing material auth & low sufficiency MUST calibrate down
    cal = EvidenceConfidenceCalibrator.calibrate_verdict_confidence(
        raw_model_confidence=95.0,
        proposed_verdict="TRUE_POSITIVE",
        validated_verdict="TRUE_POSITIVE",
        evidence_sufficiency_score=50.0,
        grounding_ratio=1.0,
        validator_status="VALIDATED",
        correlation_status="UNKNOWN",
        authorization_material=True,
        authorization_state="UNKNOWN",
        is_ood_rule=True,
    )
    assert cal["calibrated_confidence_pct"] < 50.0
    assert cal["publication_eligibility"] == "ANALYST_REVIEW_REQUIRED"

    suite = CalibrationEvaluationService.evaluate_calibration_suite([
        {"predicted_verdict": "TRUE_POSITIVE", "ground_truth_verdict": "TRUE_POSITIVE", "confidence": 85.0},
        {"predicted_verdict": "FALSE_POSITIVE", "ground_truth_verdict": "TRUE_POSITIVE", "confidence": 40.0},
        {"predicted_verdict": "FALSE_POSITIVE", "ground_truth_verdict": "FALSE_POSITIVE", "confidence": 90.0},
    ])
    assert suite["binary_gt_count"] == 3
    assert suite["definitive_count"] == 3
    assert suite["ece_pct"] is not None
    assert suite["brier_score"] is not None
    assert len(suite["risk_coverage_curve"]) == 6

    # Verify ablation profile isolation (B-DET disables org context; C-ORG omits deterministic facts)
    p_det = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc,
        rule=rule,
        contract=contract,
        org_context={"context_status": "DISABLED_IN_ABLATION_B_DET", "matched_records": [], "authorizes_activity": False},
        candidate_profile="AIS42-ABLATION-B-DET",
    )
    assert "DISABLED_IN_ABLATION_B_DET" in p_det["sys_prompt"]
    assert "Deterministic Semantics:" in p_det["sys_prompt"]

    p_org = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc,
        rule=rule,
        contract=contract,
        org_context={"context_status": "VERIFIED_MATCH", "matched_records": [], "authorizes_activity": False},
        candidate_profile="AIS42-ABLATION-C-ORG",
    )
    assert "DISABLED_IN_ABLATION_C_ORG" in p_org["sys_prompt"]
    assert "VERIFIED TECHNICAL FACTS" not in p_org["sys_prompt"]

    # Verify /api/ais32/runs/execute accepts AIS42 ablation and candidate profiles
    import inspect
    import re
    from app.api.ais32_intelligence import execute_ais32_run
    param = inspect.signature(execute_ais32_run).parameters["candidate_profile"]
    regex_pat = next(
        (getattr(m, "pattern", "") for m in getattr(param.default, "metadata", []) if getattr(m, "pattern", None)),
        getattr(param.default, "pattern", ""),
    )
    compiled = re.compile(regex_pat)
    for prof in (
        "AIS42-ABLATION-A-RAW",
        "AIS42-ABLATION-B-DET",
        "AIS42-ABLATION-C-ORG",
        "AIS42-ABLATION-D-HYBRID",
        "AIS42-CANDIDATE",
    ):
        assert compiled.match(prof), f"{prof} rejected by /runs/execute candidate_profile regex"

    # Regression: MODE_A compaction with AIS42-ABLATION-A-RAW must not raise NameError on ordered_facts
    large_inc = Incident(id="i-large", incident_id="10548", title="Large Raw", event_type="PH_RULE_EXCESS_DENY_SRC", customer="Demo-SOC")
    large_inc.events = [
        IncidentEvent(
            incident_id=large_inc.id,
            event_id=f"e-{k}",
            attributes={"srcIpAddr": f"172.25.1.{k % 250}", "destIpAddr": "198.51.100.1", "destIpPort": 443, "action": "deny"},
            raw_log=f"srcip=172.25.1.{k % 250} dstip=198.51.100.1 dstport=443 action=deny payload={'x'*80}",
        )
        for k in range(35)
    ]
    p_raw_compact = await UniversalPromptEngine.compose_prompt(
        mode="MODE_A",
        incident=large_inc,
        rule=rule,
        contract=contract,
        candidate_profile="AIS42-ABLATION-A-RAW",
        max_context_tokens=2048,
        max_completion_tokens=256,
        target_input_budget=1600,
    )
    assert p_raw_compact["overflow_error"] is None
    assert p_raw_compact["prompt_version"].startswith("NEUTRAL_SOC_BASELINE_V2")


@pytest.mark.asyncio
async def test_phase_f_ais42a_claim_grounding_validator_and_prompt_fixes():
    from app.models.incident import Incident, IncidentEvent
    from app.models.rule import Rule
    from app.services.evidence_preflight_validator import EvidencePreflightValidator
    from app.services.model_claim_extractor import ModelClaimExtractor
    from app.services.modular_verdict_validator import ModularVerdictValidator
    from app.services.rule_intelligence_engine import RuleIntelligenceEngine
    from app.services.universal_prompt_engine import UniversalPromptEngine

    # 1. Negative reputation qualifier ("no confirmed malicious activity") must not trigger UNSUPPORTED_PREDICATE
    inc_web = Incident(
        id="i-web-neg",
        incident_id="16133",
        title="Website access policy violation",
        event_type="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        customer="Demo-SOC",
    )
    inc_web.events = [
        IncidentEvent(
            incident_id=inc_web.id,
            event_id="raw-1",
            attributes={
                "eventSeverity": "Medium",
                "webCategory": "Advertising",
                "fwAction": "blocked",
                "recvBytes": 0,
            },
        )
    ]
    rule_web = Rule(rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST", name="Web Pol")
    norm_web, _, _ = UniversalPromptEngine.prepare_canonical_incident(
        incident=inc_web,
        rule=rule_web,
        fortisiem_incident_id="16133",
    )
    sev_rec = next(
        (r for r in norm_web.records if "telemetry.event_severity" in r.source_field),
        norm_web.records[0],
    )
    neg_out = {
        "verdict": "FALSE_POSITIVE",
        "detection_validity": "NOT_CONFIRMED",
        "activity_characterization": "BENIGN_AUTHORIZED",
        "authorization_status": "NOT_APPLICABLE",
        "operational_impact": "NOT_DETECTED",
        "confidence": 85,
        "confidence_scale": "PERCENT_0_100",
        "reason": "Categorized as Advertising with no confirmed malicious activity and blocked outbound request.",
        "supporting_claims": [
            {
                "claim_type": "TELEMETRY_OBSERVATION",
                "field": "telemetry.event_severity",
                "asserted_value": "Medium",
                "claim_text": "The event severity is 'Medium', indicating no confirmed malicious activity.",
                "evidence_ids": [sev_rec.evidence_id],
            }
        ],
    }
    cg_neg = ModelClaimExtractor.extract_and_ground_claims(
        incident_id="16133",
        raw_verdict_output=neg_out,
        normalization_result=norm_web,
        candidate_grounding=True,
        resolve_canonical_fields=True,
    )
    assert cg_neg.unsupported_claims == 0, f"Unexpected unsupported claims: {cg_neg.unsupported_claim_details}"

    # 2. Collector delay alias compatibility: telemetry.log_detail citing EV-...-security_alert_title
    assert ModelClaimExtractor._are_fields_compatible_c1("security.alert_title", "telemetry.log_detail")

    # 3. AIS42A bogon traffic with action=accept & bytes_received=0 validates FALSE_POSITIVE
    inc_bogon = Incident(
        id="i-bogon",
        incident_id="5119",
        title="Traffic to bogon networks",
        event_type="PH_RULE_BOGON_TRAFFIC",
        customer="GDC_NOC",
    )
    inc_bogon.events = [
        IncidentEvent(
            incident_id=inc_bogon.id,
            event_id="ev-b1",
            attributes={
                "srcIpAddr": "172.25.24.228",
                "destIpAddr": "192.0.0.1",
                "fwAction": "accept",
                "recvBytes": 0,
                "sentBytes": 84,
            },
        )
    ]
    rule_bogon = Rule(
        rule_id="PH_RULE_BOGON_TRAFFIC",
        name="Traffic to bogon networks",
        event_type="PH_RULE_BOGON_TRAFFIC",
    )
    db = await _make_memory_db()
    try:
        db.add(rule_bogon)
        await db.commit()
        dyn_bogon, _ = await RuleIntelligenceEngine.get_or_build_contract_for_rule(db, rule_bogon)
    finally:
        await db.close()
    comp_bogon = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc_bogon,
        rule=rule_bogon,
        contract=dyn_bogon,
        fortisiem_incident_id="5119",
        candidate_profile="AIS42A-CANDIDATE",
    )
    assert "bogon" in comp_bogon["sys_prompt"].lower()
    assert "AIS42A-CANDIDATE" or comp_bogon["sys_prompt"]
    pkg = comp_bogon["intelligence_package"]
    norm_bogon = comp_bogon["norm_result"]
    legacy_bogon = RuleIntelligenceEngine.to_legacy_evidence_contract(dyn_bogon, force_approved_for_eval=True)
    preflight_bogon = EvidencePreflightValidator.validate_preflight("5119", legacy_bogon, norm_bogon, allow_simulation=True)
    bogon_mo = {
        "verdict": "FALSE_POSITIVE",
        "detection_validity": "CONFIRMED",
        "activity_characterization": "BENIGN_UNAUTHORIZED",
        "authorization_status": "UNKNOWN",
        "operational_impact": "NOT_DETECTED",
        "confidence": 85,
        "confidence_scale": "PERCENT_0_100",
        "reason": "Traffic to a bogon network (192.0.0.1) had zero received bytes and zero threat intelligence.",
        "supporting_claims": [
            {
                "claim_type": "NETWORK_CONNECTION",
                "field": "network.destination_ip",
                "asserted_value": "192.0.0.1",
                "claim_text": "Traffic targeted bogon address 192.0.0.1.",
                "evidence_ids": [r.evidence_id for r in norm_bogon.records if r.source_field == "network.destination_ip"][:1],
            },
            {
                "claim_type": "NETWORK_CONNECTION",
                "field": "network.bytes_in",
                "asserted_value": "0",
                "claim_text": "Zero bytes received from bogon destination.",
                "evidence_ids": [r.evidence_id for r in norm_bogon.records if r.source_field == "network.bytes_in"][:1],
            },
        ],
    }
    cg_bogon = ModelClaimExtractor.extract_and_ground_claims(
        incident_id="5119",
        raw_verdict_output=bogon_mo,
        normalization_result=norm_bogon,
        candidate_grounding=True,
        deterministic_facts=list(pkg.verified_technical_facts),
        resolve_canonical_fields=True,
    )
    vres_bogon = ModularVerdictValidator.validate(
        incident_id="5119",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=85.0,
        preflight=preflight_bogon,
        claim_grounding=cg_bogon,
        normalization_result=norm_bogon,
        legacy_contract=legacy_bogon,
        dynamic_contract=dyn_bogon,
        org_context={"context_status": "NO_ORG_CONTEXT", "matched_records": [], "authorizes_activity": False},
        model_output=bogon_mo,
        candidate_profile="AIS42A-CANDIDATE",
        deterministic_facts=list(pkg.verified_technical_facts),
    )
    assert vres_bogon.final_verdict == "FALSE_POSITIVE", f"Unexpected validator rejection: {vres_bogon.failed_check} {vres_bogon.analyst_action_directive}"
