"""
AIS 4.2f Targeted Semantic, Validator Precision, Contract Certification, and Org Onboarding Tests.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import Base
from app.models.ais32_intelligence import (
    ManualActionItem,
    OrganizationalContextRecord,
    RuleContractRecord,
)
from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
from app.models.incident import Incident, IncidentEvent
from app.models.rule import Rule
from app.schemas.canonical_evidence import CanonicalEvidenceRecord, EvidenceNormalizationResult
from app.services.evidence_preflight_validator import EvidencePreflightValidator
from app.services.evidence_sufficiency_engine import EvidenceSufficiencyEngine
from app.services.manual_action_center_service import ManualActionCenterService
from app.services.model_claim_extractor import ModelClaimExtractor
from app.services.modular_verdict_validator import ModularVerdictValidator
from app.services.organizational_context_service import OrganizationalContextService
from app.services.reasoning_integrity_engine import ReasoningIntegrityEngine
from app.services.rule_contract_intelligence_service import RuleContractIntelligenceService
from app.services.rule_intelligence_engine import RuleIntelligenceEngine
from app.services.verdict_semantics_engine import VerdictSemanticsEngine


async def _make_db() -> AsyncSession:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return sess()


def _rec(
    inc_id: str,
    ev_id: str,
    field: str,
    val: str,
    ev_type: str = "NETWORK_CONNECTION",
    ev_src: str = "1",
) -> CanonicalEvidenceRecord:
    return CanonicalEvidenceRecord(
        evidence_id=ev_id,
        incident_id=inc_id,
        source_event_id=ev_src,
        source_field=field,
        observed_value=val,
        evidence_type=ev_type,
        availability_status="AVAILABLE",
        integrity_digest=f"digest-{ev_id}",
    )


def _norm(inc_id: str, recs: list[CanonicalEvidenceRecord]) -> EvidenceNormalizationResult:
    by_f: dict[str, list[CanonicalEvidenceRecord]] = {}
    for r in recs:
        by_f.setdefault(r.source_field, []).append(r)
    return EvidenceNormalizationResult(
        incident_id=inc_id,
        total_evidence_count=len(recs),
        available_evidence_count=len(recs),
        records=recs,
        field_status={k: "AVAILABLE" for k in by_f},
        evidence_by_field=by_f,
    )


def test_reasoning_integrity_negated_unanswered_and_denied_flows():
    norm = _norm(
        "13218",
        [
            _rec(
                "13218",
                "EV-13218-SCAN_SUMMARY-scan_tcp_behavior_summary",
                "scan.tcp_behavior_summary",
                "bidirectional_sessions=100, appctrl_pass_events=0, unanswered_probes=0, denied_flows=0, sampled_events=100",
                ev_src="SCAN_SUMMARY",
            )
        ],
    )
    res_13218 = ReasoningIntegrityEngine.evaluate_reasoning_integrity(
        incident_id="13218",
        proposed_verdict="FALSE_POSITIVE",
        model_reason="Observed 100 bidirectional HTTPS browsing sessions with no denied flows or unanswered probes observed.",
        supporting_claims=[],
        normalization_result=norm,
    )
    assert res_13218.is_valid is True
    assert not res_13218.detected_contradictions

    res_2990 = ReasoningIntegrityEngine.evaluate_reasoning_integrity(
        incident_id="2990",
        proposed_verdict="FALSE_POSITIVE",
        model_reason="Observed bidirectional HTTPS browsing with no unanswered probes or denied flows.",
        supporting_claims=[],
        normalization_result=norm,
    )
    assert res_2990.is_valid is True
    assert not res_2990.detected_contradictions


def test_ais42f_operational_monitoring_active_eps_rejects_tp_and_inconsistent_not_detected():
    recs = [
        _rec("15570", "EV-15570-1-et", "security.event_type", "PH_SYSTEM_IP_EVENTS_PER_SEC", "SECURITY_EVENT"),
        _rec("15570", "EV-15570-1-host", "endpoint.hostname", "FGT-Core", "ENDPOINT"),
        _rec(
            "15570",
            "EV-15570-PAYLOAD_DETAIL-events_per_sec",
            "telemetry.events_per_sec",
            "5.59",
            "TELEMETRY",
            ev_src="PAYLOAD_DETAIL",
        ),
        _rec(
            "15570",
            "EV-15570-PAYLOAD_DETAIL-avg",
            "telemetry.event_severity_category",
            "MEDIUM",
            "TELEMETRY",
            ev_src="PAYLOAD_DETAIL",
        ),
    ]
    norm = _norm("15570", recs)
    contract = RuleIntelligenceEngine.build_dynamic_contract(
        rule=SimpleNamespace(
            rule_id="PH_RULE_ANOMALY_DECREASING_EPS",
            name="Sudden Decrease In System Events Per Sec",
            event_type="PH_RULE_ANOMALY_DECREASING_EPS",
            severity="MEDIUM",
            pattern_logic="IF Event Type IN (PH_SYSTEM_IP_EVENTS_PER_SEC)",
        )
    )
    legacy = RuleIntelligenceEngine.to_legacy_evidence_contract(contract, force_approved_for_eval=True)
    preflight = EvidencePreflightValidator.validate_preflight("15570", legacy, norm, allow_simulation=True)

    sem_res = VerdictSemanticsEngine.evaluate_semantics(
        archetype="OPERATIONAL_MONITORING",
        rule_id="PH_RULE_ANOMALY_DECREASING_EPS",
        proposed_verdict="TRUE_POSITIVE",
        detection_validity="CONFIRMED",
        activity_characterization="SUSPICIOUS",
        authorization_status="NOT_APPLICABLE",
        operational_impact="NOT_DETECTED",
        candidate_profile="AIS42F-CANDIDATE",
    )
    assert sem_res.is_semantically_consistent is False

    bad_payload = {
        "proposed_verdict": "TRUE_POSITIVE",
        "detection_validity": "CONFIRMED",
        "activity_characterization": "OPERATIONAL_ISSUE",
        "authorization_status": "NOT_APPLICABLE",
        "operational_impact": "NOT_DETECTED",
        "reason": "EPS decreased to 5.59 with MEDIUM severity.",
        "supporting_claims": [
            {
                "field": "telemetry.events_per_sec",
                "asserted_value": "5.59",
                "claim_text": "Active EPS 5.59.",
                "evidence_ids": ["EV-15570-PAYLOAD_DETAIL-events_per_sec"],
            }
        ],
    }
    grounding = ModelClaimExtractor.extract_and_ground_claims(
        "15570", bad_payload, norm, candidate_grounding=True, resolve_canonical_fields=True
    )
    res_tp = ModularVerdictValidator.validate(
        incident_id="15570",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=85.0,
        model_output=bad_payload,
        preflight=preflight,
        claim_grounding=grounding,
        legacy_contract=legacy,
        dynamic_contract=contract,
        normalization_result=norm,
        allow_provisional_contracts=True,
        candidate_profile="AIS42F-CANDIDATE",
    )
    assert res_tp.final_verdict == "REQUIRES_ATTENTION"
    assert res_tp.validation_status in ("VERDICT_EVIDENCE_CONFLICT", "REJECTED")

    # Case 2 (#21614): Active EPS "remains above zero" -> FALSE_POSITIVE must pass validator
    fp_payload = {
        "proposed_verdict": "FALSE_POSITIVE",
        "detection_validity": "NOT_CONFIRMED",
        "activity_characterization": "BENIGN_AUTHORIZED",
        "authorization_status": "NOT_APPLICABLE",
        "operational_impact": "NOT_DETECTED",
        "reason": "Events per second (EPS) remains above zero with no evidence of device stoppage or crash.",
        "supporting_claims": [
            {
                "field": "telemetry.events_per_sec",
                "asserted_value": "5.59",
                "claim_text": "Active EPS 5.59.",
                "evidence_ids": ["EV-15570-PAYLOAD_DETAIL-events_per_sec"],
            }
        ],
    }
    res_fp = ModularVerdictValidator.validate(
        incident_id="21614",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=85.0,
        model_output=fp_payload,
        preflight=preflight,
        claim_grounding=ModelClaimExtractor.extract_and_ground_claims(
            "15570", fp_payload, norm, candidate_grounding=True, resolve_canonical_fields=True
        ),
        legacy_contract=legacy,
        dynamic_contract=contract,
        normalization_result=norm,
        allow_provisional_contracts=True,
        candidate_profile="AIS42F-CANDIDATE",
    )
    assert res_fp.final_verdict == "FALSE_POSITIVE"

    # Case 3 (#4317/#6901): Single-event log delay without crash/zero-EPS/MAINTENANCE_WINDOW blocks TP
    no_logs_contract = RuleIntelligenceEngine.build_dynamic_contract(
        rule=SimpleNamespace(
            rule_id="PH_RULE_NO_LOGS_FROM_DEVICE",
            name="No logs from a device",
            event_type="PH_RULE_NO_LOGS_FROM_DEVICE",
            severity="MEDIUM",
            pattern_logic="IF Event Type IN (PH_DEV_MON_LOG_DEVICE_DELAY_HIGH)",
        )
    )
    no_logs_legacy = RuleIntelligenceEngine.to_legacy_evidence_contract(no_logs_contract, force_approved_for_eval=True)
    nl_norm = _norm(
        "4317",
        [
            _rec("4317", "EV-4317-1-et", "security.event_type", "PH_DEV_MON_LOG_DEVICE_DELAY_HIGH", "SECURITY_EVENT"),
            _rec("4317", "EV-4317-1-host", "endpoint.hostname", "HOST-172.26.26.51", "ENDPOINT"),
            _rec("4317", "EV-4317-1-det", "telemetry.log_detail", "Log receipt delay for a single device crossed high water mark", "TELEMETRY"),
        ],
    )
    nl_pf = EvidencePreflightValidator.validate_preflight("4317", no_logs_legacy, nl_norm, allow_simulation=True)
    nl_tp = {
        "proposed_verdict": "TRUE_POSITIVE",
        "detection_validity": "CONFIRMED",
        "activity_characterization": "OPERATIONAL_ISSUE",
        "authorization_status": "NOT_APPLICABLE",
        "operational_impact": "CONFIRMED",
        "reason": "Log receipt delay for device.",
        "supporting_claims": [
            {"field": "security.event_type", "asserted_value": "PH_DEV_MON_LOG_DEVICE_DELAY_HIGH", "claim_text": "Log delay.", "evidence_ids": ["EV-4317-1-et"]}
        ],
    }
    res_nl = ModularVerdictValidator.validate(
        incident_id="4317",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=95.0,
        model_output=nl_tp,
        preflight=nl_pf,
        claim_grounding=ModelClaimExtractor.extract_and_ground_claims("4317", nl_tp, nl_norm, candidate_grounding=True, resolve_canonical_fields=True),
        legacy_contract=no_logs_legacy,
        dynamic_contract=no_logs_contract,
        normalization_result=nl_norm,
        allow_provisional_contracts=True,
        candidate_profile="AIS42F-CANDIDATE",
    )
    assert res_nl.final_verdict == "REQUIRES_ATTENTION"

    # Case 4 (#109): ipsec-tunnel-up byte variance does NOT mark sufficiency CONTRADICTORY under AIS42F
    vpn_norm = _norm(
        "109",
        [
            _rec("109", "EV-109-1-et", "security.event_type", "FortiGate-ipsec-tunnel-up", "SECURITY_EVENT", ev_src="1"),
            _rec("109", "EV-109-1-ld", "security.log_description", "IPsec connection status", "SECURITY_EVENT", ev_src="1"),
            _rec("109", "EV-109-1-src", "network.source_ip", "203.134.248.147", ev_src="1"),
            _rec("109", "EV-109-1-b1", "network.bytes_out", "0", ev_src="1"),
            _rec("109", "EV-109-2-b2", "network.bytes_out", "363262670", ev_src="2"),
        ],
    )
    vpn_suff = EvidenceSufficiencyEngine.assess_pre_llm_sufficiency(
        archetype="AUTHENTICATION_SECURITY",
        rule_id="PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY",
        rule_name="Successful VPN Logon From Outside My Country",
        norm_result=vpn_norm,
        intel_package=SimpleNamespace(verified_technical_facts=[], material_unknowns=[], correlation_execution=None),
        org_context={"context_status": "UNKNOWN", "matched_records": []},
        candidate_profile="AIS42F-CANDIDATE",
    )
    assert vpn_suff.signals["is_tunnel_vpn_mismatch"] is True
    assert not vpn_suff.contradictory_evidence


def test_ais42f_cleartext_pop3_imap_vs_ftp_port21():
    contract = RuleIntelligenceEngine.build_dynamic_contract(
        rule=SimpleNamespace(
            rule_id="PH_RULE_CLEARTEXT_PWD_OUTBOUND",
            name="Outbound Cleartext Password Traffic",
            event_type="PH_RULE_CLEARTEXT_PWD_OUTBOUND",
            severity="MEDIUM",
            pattern_logic="IF Destination Port IN (21,23,110,143)",
        )
    )
    legacy = RuleIntelligenceEngine.to_legacy_evidence_contract(contract, force_approved_for_eval=True)

    # Case 1: POP3 (110) with PAYLOAD_DETAIL only (no db_events / no bytes_sent+action) -> must reject TP
    norm_110 = _norm(
        "5558",
        [
            _rec("5558", "EV-5558-PAYLOAD_DETAIL-et", "security.event_type", "FortiGate-traffic-end-forward", "SECURITY_EVENT", ev_src="PAYLOAD_DETAIL"),
            _rec("5558", "EV-5558-PAYLOAD_DETAIL-src", "network.source_ip", "10.10.1.5", ev_src="PAYLOAD_DETAIL"),
            _rec("5558", "EV-5558-PAYLOAD_DETAIL-dst", "network.destination_ip", "103.20.234.95", ev_src="PAYLOAD_DETAIL"),
            _rec("5558", "EV-5558-PAYLOAD_DETAIL-port", "network.destination_port", "110", ev_src="PAYLOAD_DETAIL"),
        ],
    )
    pf_110 = EvidencePreflightValidator.validate_preflight("5558", legacy, norm_110, allow_simulation=True)
    p_110 = {
        "proposed_verdict": "TRUE_POSITIVE",
        "detection_validity": "CONFIRMED",
        "activity_characterization": "SUSPICIOUS",
        "authorization_status": "UNKNOWN",
        "operational_impact": "CONFIRMED",
        "reason": "Outbound POP3 port 110 cleartext traffic.",
        "supporting_claims": [
            {"field": "network.destination_port", "asserted_value": "110", "claim_text": "Port 110 POP3.", "evidence_ids": ["EV-5558-PAYLOAD_DETAIL-port"]}
        ],
    }
    g_110 = ModelClaimExtractor.extract_and_ground_claims("5558", p_110, norm_110, candidate_grounding=True, resolve_canonical_fields=True)
    r_110 = ModularVerdictValidator.validate(
        incident_id="5558",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=85.0,
        model_output=p_110,
        preflight=pf_110,
        claim_grounding=g_110,
        legacy_contract=legacy,
        dynamic_contract=contract,
        normalization_result=norm_110,
        allow_provisional_contracts=True,
        candidate_profile="AIS42F-CANDIDATE",
    )
    assert r_110.final_verdict == "REQUIRES_ATTENTION"

    # Case 2: FTP (21) with real event + security.action + bytes_out > 0 -> permitted TP
    norm_21 = _norm(
        "5018",
        [
            _rec("5018", "EV-5018-1-et", "security.event_type", "FortiGate-traffic-end-forward", "SECURITY_EVENT", ev_src="1"),
            _rec("5018", "EV-5018-1-src", "network.source_ip", "10.10.2.5", ev_src="1"),
            _rec("5018", "EV-5018-1-dst", "network.destination_ip", "172.40.30.150", ev_src="1"),
            _rec("5018", "EV-5018-1-port", "network.destination_port", "21", ev_src="1"),
            _rec("5018", "EV-5018-1-act", "security.action", "accept", ev_src="1"),
            _rec("5018", "EV-5018-1-bout", "network.bytes_out", "104", ev_src="1"),
        ],
    )
    pf_21 = EvidencePreflightValidator.validate_preflight("5018", legacy, norm_21, allow_simulation=True)
    p_21 = {
        "proposed_verdict": "TRUE_POSITIVE",
        "detection_validity": "CONFIRMED",
        "activity_characterization": "SUSPICIOUS",
        "authorization_status": "UNKNOWN",
        "operational_impact": "CONFIRMED",
        "reason": "Permitted outbound FTP port 21 traffic with 104 bytes sent without approved exemption.",
        "supporting_claims": [
            {"field": "network.destination_port", "asserted_value": "21", "claim_text": "Port 21 FTP.", "evidence_ids": ["EV-5018-1-port"]},
            {"field": "security.action", "asserted_value": "accept", "claim_text": "Accepted flow.", "evidence_ids": ["EV-5018-1-act"]},
        ],
    }
    g_21 = ModelClaimExtractor.extract_and_ground_claims("5018", p_21, norm_21, candidate_grounding=True, resolve_canonical_fields=True)
    r_21 = ModularVerdictValidator.validate(
        incident_id="5018",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=85.0,
        model_output=p_21,
        preflight=pf_21,
        claim_grounding=g_21,
        legacy_contract=legacy,
        dynamic_contract=contract,
        normalization_result=norm_21,
        allow_provisional_contracts=True,
        candidate_profile="AIS42F-CANDIDATE",
    )
    assert r_21.final_verdict == "TRUE_POSITIVE"


def test_ais42f_ips_dropped_zero_byte_blocks_tp_and_external_domestic_denied_not_auto_fp():
    ips_contract = RuleIntelligenceEngine.build_dynamic_contract(
        rule=SimpleNamespace(
            rule_id="PH_RULE_HIGH_SEV_SEC_IPS_OUT_DENY",
            name="Outbound High Severity IPS Deny",
            event_type="PH_RULE_HIGH_SEV_SEC_IPS_OUT_DENY",
            severity="HIGH",
            pattern_logic="IF Severity = High AND Action = Deny",
        )
    )
    ips_legacy = RuleIntelligenceEngine.to_legacy_evidence_contract(ips_contract, force_approved_for_eval=True)
    norm_1107 = _norm(
        "1107",
        [
            _rec("1107", "EV-1107-1-et", "security.event_type", "FortiGate-ips-signature", "SECURITY_EVENT"),
            _rec("1107", "EV-1107-1-src", "network.source_ip", "10.20.1.5"),
            _rec("1107", "EV-1107-1-dst", "network.destination_ip", "198.51.100.12"),
            _rec("1107", "EV-1107-1-act", "security.action", "dropped"),
            _rec("1107", "EV-1107-1-bout", "network.bytes_out", "0"),
        ],
    )
    pf_1107 = EvidencePreflightValidator.validate_preflight("1107", ips_legacy, norm_1107, allow_simulation=True)
    p_1107 = {
        "proposed_verdict": "TRUE_POSITIVE",
        "detection_validity": "CONFIRMED",
        "activity_characterization": "SUSPICIOUS",
        "authorization_status": "UNKNOWN",
        "operational_impact": "CONFIRMED",
        "reason": "Outbound IPS dropped event.",
        "supporting_claims": [
            {"field": "security.action", "asserted_value": "dropped", "claim_text": "Traffic was dropped.", "evidence_ids": ["EV-1107-1-act"]}
        ],
    }
    g_1107 = ModelClaimExtractor.extract_and_ground_claims("1107", p_1107, norm_1107, candidate_grounding=True, resolve_canonical_fields=True)
    r_1107 = ModularVerdictValidator.validate(
        incident_id="1107",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=85.0,
        model_output=p_1107,
        preflight=pf_1107,
        claim_grounding=g_1107,
        legacy_contract=ips_legacy,
        dynamic_contract=ips_contract,
        normalization_result=norm_1107,
        allow_provisional_contracts=True,
        candidate_profile="AIS42F-CANDIDATE",
    )
    assert r_1107.final_verdict == "REQUIRES_ATTENTION"

    # External WAN-to-WAN same country (e.g., #6700) must NOT suppress authorization_relevant via DOMESTIC_INFRA_DENIED_NOISE
    fw_norm = _norm(
        "6700",
        [
            _rec("6700", "EV-6700-1-et", "security.event_type", "FortiGate-traffic-deny", "SECURITY_EVENT"),
            _rec("6700", "EV-6700-1-src", "network.source_ip", "115.246.153.101"),
            _rec("6700", "EV-6700-1-dst", "network.destination_ip", "103.205.126.83"),
            _rec("6700", "EV-6700-1-act", "security.action", "deny"),
        ],
    )
    fake_pkg = SimpleNamespace(
        verified_technical_facts=[
            SimpleNamespace(fact_id="FACT-DIST-TRAFFIC-SCOPE", fact_type="traffic_scope_distribution", fact_value="EXTERNAL_TO_EXTERNAL:100"),
            SimpleNamespace(fact_id="FACT-DIST-FW-ACTIONS", fact_type="firewall_action_distribution", fact_value={"deny": 100}),
            SimpleNamespace(fact_id="FACT-DIST-BYTES-SENT", fact_type="BYTES_SENT_TOTAL", fact_value="0"),
            SimpleNamespace(fact_id="FACT-DIST-BYTES-RECV", fact_type="BYTES_RECEIVED_TOTAL", fact_value="0"),
            SimpleNamespace(fact_id="FACT-DIST-DEST-PORTS", fact_type="DESTINATION_PORT_DISTRIBUTION", fact_value={"9004": 100}),
        ],
        material_unknowns=[],
        correlation_execution=SimpleNamespace(
            deterministic_summary={
                "multi_event_distribution_summary": {"perimeter_probe_profile": "DOMESTIC_INFRA_DENIED_NOISE"}
            }
        ),
    )
    suff_42f = EvidenceSufficiencyEngine.assess_pre_llm_sufficiency(
        archetype="FIREWALL_SECURITY",
        rule_id="PH_RULE_ANOMALY_TRAFFIC_DENIED_INBOUND_PORT",
        rule_name="Sudden Increase In Denied Inbound Traffic",
        norm_result=fw_norm,
        intel_package=fake_pkg,
        org_context={"context_status": "UNKNOWN", "matched_records": []},
        candidate_profile="AIS42F-CANDIDATE",
    )
    assert suff_42f.signals["is_domestic_infra_noise"] is False
    assert suff_42f.signals["perimeter_probe_profile"] == "STANDARD_EXTERNAL_DENIED"
    assert suff_42f.authorization_relevant is True


@pytest.mark.asyncio
async def test_contract_hash_drift_invalidates_certification_and_batch_cert_reconciles_ma():
    db = await _make_db()
    try:
        rule = Rule(
            rule_id="PH_RULE_WEB_POL_VIOLATION_TEST_42F",
            name="Test Web Policy Violation 42F",
            event_type="PH_RULE_WEB_POL_VIOLATION_TEST_42F",
            severity="LOW",
            status="ENABLED",
            source_type="AUTHORITATIVE_XML",
            current_version_number=1,
            pattern_logic="IF Event Type IN (FortiGate-utm-webfilter-blocked) GROUP BY Source IP",
            raw_rule_text="IF Event Type IN (FortiGate-utm-webfilter-blocked) GROUP BY Source IP",
            organization_scope="GLOBAL",
        )
        db.add(rule)
        await db.flush()
        db.add(
            Incident(
                incident_id="9901",
                title="Web filter test",
                event_type="PH_RULE_WEB_POL_VIOLATION_TEST_42F",
                customer="Demo-SOC",
                source_ip="10.1.1.5",
                rule_id=rule.id,
            )
        )
        await db.commit()

        # First reconcile -> creates V1 contract + ManualActionItem via reconcile_actions
        await RuleContractIntelligenceService.reconcile_all_rule_contracts(
            db, actor_username="admin", persist=True, rule_ids=[rule.rule_id]
        )
        await ManualActionCenterService.reconcile_actions(db, actor_username="admin", persist=True)

        rec = (
            await db.execute(
                select(RuleContractRecord)
                .where(RuleContractRecord.fortisiem_rule_id == rule.rule_id, RuleContractRecord.is_active == True)  # noqa: E712
            )
        ).scalar_one()
        assert rec.approval_state == "HUMAN_APPROVAL_PENDING"
        ma_items = (
            await db.execute(
                select(ManualActionItem).where(
                    ManualActionItem.category == "RULE_CONTRACT_CERTIFICATION",
                )
            )
        ).scalars().all()
        ma = next(m for m in ma_items if rule.rule_id in (m.affected_rules_json or []))
        assert ma.status == "OPEN"

        cert_res = await RuleContractIntelligenceService.execute_batch_certification(
            db,
            rule_ids=[rule.rule_id],
            action="CERTIFY",
            review_notes="Reviewed semantic contract",
            actor_username="admin",
        )
        assert cert_res["processed_count"] == 1
        assert cert_res["processed_rule_ids"] == [rule.rule_id]

        rec_v2 = (
            await db.execute(
                select(RuleContractRecord)
                .where(RuleContractRecord.fortisiem_rule_id == rule.rule_id, RuleContractRecord.is_active == True)  # noqa: E712
            )
        ).scalar_one()
        await db.refresh(ma)
        assert rec_v2.approval_state == "CERTIFIED"
        assert rec_v2.contract_version == 2
        assert ma.status == "AUTO_RESOLVED"

        # Simulate semantic contract hash drift -> re-reconciling must mark CERTIFIED contract STALE
        rec_v2.contract_hash = "0" * 64
        await db.commit()
        drift_res = await RuleContractIntelligenceService.reconcile_all_rule_contracts(
            db, actor_username="admin", persist=True, rule_ids=[rule.rule_id]
        )
        assert drift_res["stale_invalidated"] >= 1
        await db.refresh(rec_v2)
        assert rec_v2.approval_state == "EXPIRED"
        assert rec_v2.lifecycle_state == "STALE"
        assert "SEMANTIC_CONTRACT_HASH_CHANGED" in str(rec_v2.stale_reason or "")
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_org_context_discover_surfaces_denied_and_cleartext():
    db = await _make_db()
    try:
        r1 = Rule(
            rule_id="PH_RULE_CLEARTEXT_PWD_OUTBOUND",
            name="Outbound Cleartext",
            event_type="PH_RULE_CLEARTEXT_PWD_OUTBOUND",
            severity="MEDIUM",
            status="ENABLED",
            source_type="AUTHORITATIVE_XML",
            current_version_number=1,
            organization_scope="GLOBAL",
        )
        db.add(r1)
        await db.flush()
        coh = BenchmarkCohort(
            cohort_key="TEST_COHORT",
            name="Test Cohort",
            description="Test",
        )
        db.add(coh)
        inc = Incident(
            incident_id="5018",
            title="Cleartext",
            event_type="PH_RULE_CLEARTEXT_PWD_OUTBOUND",
            customer="Demo-SOC",
            source_ip="10.10.2.5",
            rule_id=r1.id,
        )
        db.add(inc)
        await db.flush()
        db.add(
            BenchmarkCohortItem(
                cohort_id=coh.id,
                incident_db_id=inc.id,
                fortisiem_incident_id="5018",
                rule_id="PH_RULE_CLEARTEXT_PWD_OUTBOUND",
                customer="Demo-SOC",
            )
        )
        db.add(
            IncidentEvent(
                incident_id=inc.id,
                event_id="EV-1",
                event_type="FortiGate-traffic-end-forward",
                attributes={
                    "srcIpAddr": "10.10.2.5",
                    "destIpAddr": "172.40.30.150",
                    "destIpPort": 21,
                    "action": "accept",
                    "sentbyte": 104,
                },
            )
        )
        await db.commit()

        res = await OrganizationalContextService.discover_proposed_context_for_cohort(
            db, cohort_key="TEST_COHORT", persist=True, created_by="admin"
        )
        missing_manual = res["missing_manual_context_required"]
        assert any(
            m["context_type"] == "SECURITY_POLICY"
            and "5018" in m["needed_for_incidents"]
            and m["auto_discovery_possible"] is False
            for m in missing_manual
        )
        recs = (await db.execute(select(OrganizationalContextRecord))).scalars().all()
        assert all(not bool(r.grants_authorization) for r in recs)

        # Verify >128 char dedup_key bounding preserves 128-char PostgreSQL limit cleanly
        from app.services.manual_action_center_service import _bound_dedup_key, _short_action_id
        long_key = "ORG:SECURITY_POLICY:" + ",".join(f"PH_RULE_LONG_NAME_{i}" for i in range(12))
        assert len(long_key) > 128
        bounded = _bound_dedup_key(long_key)
        assert len(bounded) == 128
        assert _short_action_id("ORG", "Demo-SOC", long_key) == _short_action_id("ORG", "Demo-SOC", bounded)
    finally:
        await db.close()
