"""
AIS 4.2g Unit & Regression Tests:
- 4-tier epistemic classification & security policy discovery
- Assisted authorization review queue & same-tenant evidence-backed batch approval
- Manual action reconciliation (stale MA-CERT, duplicate MA-ORG, PH_DYNLIST exclusion, coverage impact)
- Evidence recovery subclassification (metadata-only vs permission denied vs recovered)
- VPN/IPsec tunnel misfire (#14270/#6826/#6834) & internal-to-external timeout scan (#5590)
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
from app.models.four_agent import EvidencePreservationSnapshot
from app.models.incident import Incident, IncidentEvent
from app.models.rule import Rule
from app.models.rule_versioning import RuleDependency
from app.schemas.canonical_evidence import CanonicalEvidenceRecord, EvidenceNormalizationResult
from app.schemas.four_agent import EvidenceAvailabilityClass
from app.services.agents.agent_investigate import (
    EvidencePreservationService,
    classify_recovery_subclassification,
)
from app.services.evidence_preflight_validator import EvidencePreflightValidator
from app.services.evidence_sufficiency_engine import EvidenceSufficiencyEngine
from app.services.manual_action_center_service import ManualActionCenterService
from app.services.model_claim_extractor import ModelClaimExtractor
from app.services.modular_verdict_validator import ModularVerdictValidator
from app.services.organizational_context_service import OrganizationalContextService
from app.services.rule_contract_intelligence_service import RuleContractIntelligenceService
from app.services.rule_intelligence_engine import RuleIntelligenceEngine


async def _make_db() -> AsyncSession:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return sess()


def _rec(inc_id: str, ev_id: str, field: str, val: str, ev_type: str = "NETWORK_CONNECTION", ev_src: str = "1") -> CanonicalEvidenceRecord:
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


def test_epistemic_four_tier_classification():
    assert OrganizationalContextService.classify_epistemic_category("ASSET_INVENTORY") == "VERIFIED_INVENTORY"
    assert OrganizationalContextService.classify_epistemic_category("SECURITY_POLICY") == "CONFIGURED_TECHNICAL_PERMISSION"
    assert OrganizationalContextService.classify_epistemic_category("AUTHORIZED_SCANNER") == "EXPLICIT_AUTHORIZATION"
    assert OrganizationalContextService.classify_epistemic_category("SERVICE_ACCOUNT", {}) == "OBSERVED_ACTIVITY"
    assert (
        OrganizationalContextService.classify_epistemic_category(
            "SERVICE_ACCOUNT", {"allowed_rules": ["PH_RULE_FGT_Config_Change"]}
        )
        == "EXPLICIT_AUTHORIZATION"
    )


@pytest.mark.asyncio
async def test_assisted_onboarding_review_queue_and_batch_guards():
    db = await _make_db()
    try:
        r1 = await OrganizationalContextService.create_context_record(
            db,
            customer="Demo-SOC",
            context_type="AUTHORIZED_SCANNER",
            context_value="Scanner A",
            match_pattern="172.26.27.49",
            source_system="AUTO_DISCOVERY_PROPOSAL",
            created_by="admin",
            verification_status="PROPOSED",
        )
        r2 = await OrganizationalContextService.create_context_record(
            db,
            customer="Demo-SOC",
            context_type="AUTHORIZED_DNS_SERVER",
            context_value="DNS A",
            match_pattern="172.27.29.100",
            source_system="AUTO_DISCOVERY_PROPOSAL",
            created_by="admin",
            verification_status="PROPOSED",
        )
        r_other = await OrganizationalContextService.create_context_record(
            db,
            customer="GDC_NOC",
            context_type="AUTHORIZED_SCANNER",
            context_value="Scanner B",
            match_pattern="172.25.25.56",
            source_system="AUTO_DISCOVERY_PROPOSAL",
            created_by="admin",
            verification_status="PROPOSED",
        )

        # Cross-tenant batch must fail
        with pytest.raises(ValueError, match="single-tenant"):
            await OrganizationalContextService.batch_decide_records(
                db,
                record_ids=[r1.id, r_other.id],
                action="APPROVE",
                actor_username="admin",
                is_admin=True,
                supporting_evidence="CHG-100",
            )

        # Unsupported explicit authorization batch approval must fail
        with pytest.raises(ValueError, match="supporting_evidence"):
            await OrganizationalContextService.batch_decide_records(
                db,
                record_ids=[r1.id, r2.id],
                action="APPROVE",
                actor_username="admin",
                is_admin=True,
            )

        # Request evidence updates verification_status=NEEDS_EVIDENCE
        req_res = await OrganizationalContextService.batch_decide_records(
            db,
            record_ids=[r1.id],
            action="REQUEST_EVIDENCE",
            actor_username="admin",
            is_admin=True,
            reason="Need VAPT change ticket",
        )
        assert req_res["processed_count"] == 1
        await db.refresh(r1)
        assert r1.verification_status == "NEEDS_EVIDENCE"

        # Evidence-backed same-tenant batch approval succeeds
        app_res = await OrganizationalContextService.batch_decide_records(
            db,
            record_ids=[r1.id, r2.id],
            action="APPROVE",
            actor_username="admin",
            is_admin=True,
            supporting_evidence="CHG-4201-APPROVED",
            attestation_confirmed=True,
        )
        assert app_res["processed_count"] == 2
        await db.refresh(r1)
        await db.refresh(r2)
        assert r1.approval_status == "APPROVED"
        assert r2.approval_status == "APPROVED"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_manual_action_reconciliation_dedup_dynlist_and_coverage():
    db = await _make_db()
    try:
        r_scan = Rule(
            rule_id="PH_RULE_HEAVY_TCP_PORT_SCAN",
            name="Heavy TCP Port Scan",
            event_type="PH_RULE_HEAVY_TCP_PORT_SCAN",
            severity="HIGH",
            status="ENABLED",
            source_type="AUTHORITATIVE_XML",
            current_version_number=1,
            pattern_logic="IF srcIpAddr NOT IN (PH_DYNLIST_PORT_SCANNER)",
            organization_scope="GLOBAL",
        )
        db.add(r_scan)
        await db.flush()

        c_dev = BenchmarkCohort(cohort_key="AIS_4_1_DEV20", name="DEV20", description="DEV20")
        c_h100 = BenchmarkCohort(cohort_key="AIS_3_0_INDEPENDENT_HOLDOUT_100", name="H100", description="H100")
        c_pil = BenchmarkCohort(cohort_key="AIS_3_3_PILOT_COHORT", name="PILOT", description="PILOT")
        db.add_all([c_dev, c_h100, c_pil])
        await db.flush()

        inc1 = Incident(incident_id="12331", title="Scan 1", event_type="PH_RULE_HEAVY_TCP_PORT_SCAN", customer="Demo-SOC", source_ip="172.27.29.50", rule_id=r_scan.id)
        inc2 = Incident(incident_id="5590", title="Scan 2", event_type="PH_RULE_HEAVY_TCP_PORT_SCAN", customer="Demo-SOC", source_ip="172.26.41.163", rule_id=r_scan.id)
        inc_p = Incident(incident_id="22251", title="Pilot Scan", event_type="PH_RULE_HEAVY_TCP_PORT_SCAN", customer="GDC_NOC", source_ip="172.25.25.56", rule_id=r_scan.id)
        db.add_all([inc1, inc2, inc_p])
        await db.flush()
        db.add_all([
            IncidentEvent(incident_id=inc1.id, event_id="E1", event_type="FortiGate-traffic-timeout", attributes={"srcIpAddr": "172.27.29.50", "destIpPort": "53"}),
            IncidentEvent(incident_id=inc2.id, event_id="E2", event_type="FortiGate-traffic-timeout", attributes={"srcIpAddr": "172.26.41.163"}),
            IncidentEvent(incident_id=inc_p.id, event_id="EP", event_type="FortiGate-traffic-timeout", attributes={"srcIpAddr": "172.25.25.56"}),
            BenchmarkCohortItem(cohort_id=c_dev.id, incident_db_id=inc1.id, fortisiem_incident_id="12331", rule_id="PH_RULE_HEAVY_TCP_PORT_SCAN", customer="Demo-SOC"),
            BenchmarkCohortItem(cohort_id=c_h100.id, incident_db_id=inc2.id, fortisiem_incident_id="5590", rule_id="PH_RULE_HEAVY_TCP_PORT_SCAN", customer="Demo-SOC"),
            BenchmarkCohortItem(cohort_id=c_pil.id, incident_db_id=inc_p.id, fortisiem_incident_id="22251", rule_id="PH_RULE_HEAVY_TCP_PORT_SCAN", customer="GDC_NOC"),
            RuleDependency(
                dependency_identifier="PH_DYNLIST_PORT_SCANNER",
                dependency_type="STATIC_WATCHLIST",
                siem_instance_id="default",
                organization_scope="GLOBAL",
                resolution_status="UNRESOLVED",
                membership_available=False,
                referencing_rule_count=1,
                referencing_event_types_json=["PH_RULE_HEAVY_TCP_PORT_SCAN"],
            ),
        ])
        await db.commit()

        await RuleContractIntelligenceService.reconcile_all_rule_contracts(db, actor_username="admin")
        await ManualActionCenterService.reconcile_actions(db, actor_username="admin", persist=True)

        items = (await db.execute(select(ManualActionItem))).scalars().all()
        org_open = [x for x in items if x.category == "ORGANIZATIONAL_AUTHORIZATION" and x.status == "OPEN"]
        dep_open = [x for x in items if x.category == "FORTISIEM_DEPENDENCY_GAP" and x.status == "OPEN"]
        # 1) Port-53 scan must NOT create AUTHORIZED_DNS_SERVER; 2) Pilot GDC_NOC must NOT leak; 3) Single deduplicated Demo-SOC AUTHORIZED_SCANNER
        assert len(org_open) == 1
        assert org_open[0].customer == "Demo-SOC"
        assert org_open[0].metadata_json["context_type"] == "AUTHORIZED_SCANNER"
        assert set(org_open[0].affected_incidents_json or []) == {"12331", "5590"}
        # Runtime PH_DYNLIST_* must NOT generate an OPEN dependency gap
        assert len(dep_open) == 0
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_evidence_recovery_metadata_only_not_marked_present():
    db = await _make_db()
    try:
        inc = Incident(
            incident_id="5558",
            title="Cleartext outbound",
            event_type="PH_RULE_CLEARTEXT_PWD_OUTBOUND",
            customer="Demo-SOC",
            raw_payload={"incidentDetailJson": {"ipProto": 6}, "count": 1},
        )
        db.add(inc)
        await db.commit()

        res = await EvidencePreservationService.recover_cohort_evidence(
            db, incident_ids=["5558"], allow_live_siem_query=False
        )
        assert res["availability_breakdown"].get("EVIDENCE_PRESENT", 0) == 0
        assert res["subclassification_breakdown"].get("METADATA_ONLY_INCIDENT", 0) == 1
        snap = (
            await db.execute(select(EvidencePreservationSnapshot).where(EvidencePreservationSnapshot.fortisiem_incident_id == "5558"))
        ).scalar_one()
        assert snap.raw_event_count == 0
        assert snap.evidence_availability_status == EvidenceAvailabilityClass.EVIDENCE_NOT_RETRIEVED.value

        assert (
            classify_recovery_subclassification(
                availability_class=EvidenceAvailabilityClass.CONNECTOR_OR_PERMISSION_FAILURE,
                local_db_event_count=0,
                retrieved_event_count=0,
                has_metadata_payload=True,
                http_statuses=[400, 403],
            )
            == "PERMISSION_DENIED"
        )
    finally:
        await db.close()


def test_ipsec_tunnel_misfire_14270_6826_and_5590_timeout_scan():
    # 1. #14270: multi-event ipsec-tunnel-up/down with cumulative sentbyte=76MB vs 0B must be SUFFICIENT & NOT_APPLICABLE
    recs_14270 = [
        _rec("14270", "EV-14270-1-et", "security.event_type", "FortiGate-ipsec-tunnel-down", "SECURITY_EVENT", ev_src="1"),
        _rec("14270", "EV-14270-1-act", "security.action", "tunnel-down", "SECURITY_EVENT", ev_src="1"),
        _rec("14270", "EV-14270-1-bo", "network.bytes_out", "76016150", "NETWORK_CONNECTION", ev_src="1"),
        _rec("14270", "EV-14270-2-et", "security.event_type", "FortiGate-ipsec-tunnel-up", "SECURITY_EVENT", ev_src="2"),
        _rec("14270", "EV-14270-2-act", "security.action", "tunnel-up", "SECURITY_EVENT", ev_src="2"),
        _rec("14270", "EV-14270-2-bo", "network.bytes_out", "0", "NETWORK_CONNECTION", ev_src="2"),
    ]
    norm_14270 = _norm("14270", recs_14270)
    contract_vpn = RuleIntelligenceEngine.build_dynamic_contract(
        rule=SimpleNamespace(
            rule_id="PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY",
            name="Successful VPN Logon From Outside My Country",
            event_type="PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY",
            severity="MEDIUM",
            pattern_logic="IF Event Type IN (Group@PH_SYS_EVENT_VPNLogonSuccess)",
        )
    )
    suff = EvidenceSufficiencyEngine.assess_pre_llm_sufficiency(
        archetype="AUTHENTICATION_SECURITY",
        rule_id="PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY",
        rule_name="Successful VPN Logon From Outside My Country",
        norm_result=norm_14270,
        intel_package=SimpleNamespace(correlation_execution=SimpleNamespace(deterministic_summary={})),
        org_context={"authorization_state": "UNKNOWN", "matched_records": []},
        contract=contract_vpn,
    )
    assert suff.signals["is_tunnel_vpn_mismatch"] is True
    assert suff.authorization_state == "NOT_APPLICABLE"
    assert not suff.contradictory_evidence

    # Validator must accept FALSE_POSITIVE even when supporting_claims cite security.action="tunnel-down"
    legacy_vpn = RuleIntelligenceEngine.to_legacy_evidence_contract(contract_vpn, force_approved_for_eval=True)
    preflight_vpn = EvidencePreflightValidator.validate_preflight("14270", legacy_vpn, norm_14270, allow_simulation=True)
    mo_vpn = {
        "proposed_verdict": "FALSE_POSITIVE",
        "detection_validity": "NOT_CONFIRMED",
        "activity_characterization": "BENIGN_AUTHORIZED",
        "authorization_status": "NOT_APPLICABLE",
        "operational_impact": "NOT_DETECTED",
        "confidence": 95,
        "reason": "The event shows an IPsec tunnel-down status change rather than a user VPN logon.",
        "supporting_claims": [
            {"field": "security.action", "asserted_value": "tunnel-down", "claim_text": "Tunnel down action.", "evidence_ids": ["EV-14270-1-act"]}
        ],
    }
    g_vpn = ModelClaimExtractor.extract_and_ground_claims("14270", mo_vpn, norm_14270, candidate_grounding=True, resolve_canonical_fields=True)
    val_vpn = ModularVerdictValidator.validate(
        incident_id="14270",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=95.0,
        model_output=mo_vpn,
        preflight=preflight_vpn,
        claim_grounding=g_vpn,
        legacy_contract=legacy_vpn,
        dynamic_contract=contract_vpn,
        normalization_result=norm_14270,
        allow_provisional_contracts=True,
        candidate_profile="AIS42F-CANDIDATE",
    )
    assert val_vpn.final_verdict == "FALSE_POSITIVE"

    # 1b. #6826/#6834: incident-level TOP event_type="PH_RULE_..." alongside FortiGate-ipsec-tunnel-up
    # and bytes-only supporting_claims must still validate as FALSE_POSITIVE.
    recs_6826 = [
        _rec("6826", "EV-6826-TOP-et", "security.event_type", "PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY", "SECURITY_EVENT", ev_src="TOP"),
        _rec("6826", "EV-6826-1-et", "security.event_type", "FortiGate-ipsec-tunnel-up", "SECURITY_EVENT", ev_src="1"),
        _rec("6826", "EV-6826-1-act", "security.action", "tunnel-up", "SECURITY_EVENT", ev_src="1"),
        _rec("6826", "EV-6826-1-bi", "network.bytes_in", "0", "NETWORK_CONNECTION", ev_src="1"),
        _rec("6826", "EV-6826-1-bo", "network.bytes_out", "0", "NETWORK_CONNECTION", ev_src="1"),
    ]
    norm_6826 = _norm("6826", recs_6826)
    preflight_6826 = EvidencePreflightValidator.validate_preflight("6826", legacy_vpn, norm_6826, allow_simulation=True)
    mo_6826 = {
        "proposed_verdict": "FALSE_POSITIVE",
        "detection_validity": "NOT_CONFIRMED",
        "activity_characterization": "BENIGN_AUTHORIZED",
        "authorization_status": "NOT_APPLICABLE",
        "operational_impact": "NOT_DETECTED",
        "confidence": 95,
        "reason": "The event is an IPsec tunnel-up from India to India with 0 bytes transferred; tunnel-misfire exception applies.",
        "supporting_claims": [
            {"field": "network.bytes_in", "asserted_value": "0", "claim_text": "No bytes received.", "evidence_ids": ["EV-6826-1-bi"]},
            {"field": "network.bytes_out", "asserted_value": "0", "claim_text": "No bytes sent.", "evidence_ids": ["EV-6826-1-bo"]},
        ],
    }
    g_6826 = ModelClaimExtractor.extract_and_ground_claims("6826", mo_6826, norm_6826, candidate_grounding=True, resolve_canonical_fields=True)
    val_6826 = ModularVerdictValidator.validate(
        incident_id="6826",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=95.0,
        model_output=mo_6826,
        preflight=preflight_6826,
        claim_grounding=g_6826,
        legacy_contract=legacy_vpn,
        dynamic_contract=contract_vpn,
        normalization_result=norm_6826,
        allow_provisional_contracts=True,
        candidate_profile="AIS42F-CANDIDATE",
    )
    assert val_6826.final_verdict == "FALSE_POSITIVE"

    # 2. #5590: INTERNAL_TO_EXTERNAL unanswered timeout scan without AUTHORIZED_SCANNER or TI -> REQUIRES_ATTENTION
    recs_5590 = [
        _rec("5590", "EV-5590-1-et", "security.event_type", "FortiGate-traffic-end-forward-timeout", "SECURITY_EVENT", ev_src="1"),
        _rec("5590", "EV-5590-1-ts", "event.timestamp", "2026-11-20T12:37:00Z", "TELEMETRY", ev_src="1"),
        _rec("5590", "EV-5590-1-src", "network.source_ip", "172.26.41.163", ev_src="1"),
        _rec("5590", "EV-5590-1-dst", "network.destination_ip", "103.20.234.95", ev_src="1"),
        _rec("5590", "EV-5590-1-port", "network.destination_port", "3920", ev_src="1"),
        _rec("5590", "EV-5590-1-act", "security.action", "timeout", "SECURITY_EVENT", ev_src="1"),
        _rec("5590", "EV-5590-1-bi", "network.bytes_in", "0", ev_src="1"),
        _rec("5590", "EV-5590-FACT-SCOPE", "derived.fact", "INTERNAL_TO_EXTERNAL", ev_src="FACT-DIST-TRAFFIC-SCOPE"),
    ]
    norm_5590 = _norm("5590", recs_5590)
    contract_scan = RuleIntelligenceEngine.build_dynamic_contract(
        rule=SimpleNamespace(
            rule_id="PH_RULE_HEAVY_TCP_PORT_SCAN",
            name="Heavy TCP Port Scan",
            event_type="PH_RULE_HEAVY_TCP_PORT_SCAN",
            severity="MEDIUM",
            pattern_logic="IF COUNT(*) >= 15",
        )
    )
    legacy_scan = RuleIntelligenceEngine.to_legacy_evidence_contract(contract_scan, force_approved_for_eval=True)
    preflight_scan = EvidencePreflightValidator.validate_preflight("5590", legacy_scan, norm_5590, allow_simulation=True)
    mo_scan = {
        "proposed_verdict": "TRUE_POSITIVE",
        "detection_validity": "CONFIRMED",
        "activity_characterization": "SUSPICIOUS",
        "authorization_status": "UNKNOWN",
        "operational_impact": "NOT_DETECTED",
        "confidence": 90,
        "reason": "Internal host scanned external ports with timeout and 0 bytes received.",
        "supporting_claims": [
            {"field": "network.destination_port", "asserted_value": "3920", "claim_text": "Port 3920 scanned.", "evidence_ids": ["EV-5590-1-port"]},
            {"field": "network.bytes_in", "asserted_value": "0", "claim_text": "0 bytes received.", "evidence_ids": ["EV-5590-1-bi"]},
        ],
    }
    g_scan = ModelClaimExtractor.extract_and_ground_claims("5590", mo_scan, norm_5590, candidate_grounding=True, resolve_canonical_fields=True)
    val_scan = ModularVerdictValidator.validate(
        incident_id="5590",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=90.0,
        model_output=mo_scan,
        preflight=preflight_scan,
        claim_grounding=g_scan,
        legacy_contract=legacy_scan,
        dynamic_contract=contract_scan,
        normalization_result=norm_5590,
        allow_provisional_contracts=True,
        deterministic_facts=[
            SimpleNamespace(fact_id="FACT-DIST-TRAFFIC-SCOPE", fact_value={"INTERNAL_TO_EXTERNAL": 100}),
            SimpleNamespace(fact_id="FACT-DIST-FW-ACTIONS", fact_value={"timeout": 100}),
            SimpleNamespace(fact_id="FACT-DIST-BYTES-RECV", fact_value=0),
            SimpleNamespace(fact_id="FACT-DIST-DEST-PORTS", fact_value={"3920": 10}),
        ],
        candidate_profile="AIS42F-CANDIDATE",
    )
    assert val_scan.final_verdict == "REQUIRES_ATTENTION"
    assert val_scan.failed_check == "SCAN_AUTHORIZATION_CHECK"
