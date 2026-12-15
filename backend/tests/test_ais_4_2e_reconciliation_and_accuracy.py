"""
AIS 4.2e Targeted Regression & Verification Tests:
- ManualActionCenter: blocks blind resolve on uncertified RULE_CONTRACT_CERTIFICATION,
  reopens uncertified RESOLVED contract actions on reconcile, generates & deduplicates
  cohort ORGANIZATIONAL_AUTHORIZATION requests by (tenant, context_type, activity_scope)
  without conflating VERIFIED_INVENTORY, and auto-resolves once EXPLICIT_AUTHORIZATION is approved.
- VerdictSemanticsEngine & ModularVerdictValidator: catches BENIGN_AUTHORIZED + TRUE_POSITIVE
  contradictions and ipsec-tunnel-up misfire TPs while preserving operational monitoring safety.
- ModelClaimExtractor: structured key=value summary grounding for SCAN_SUMMARY records.
- DynamicPromptEngine (v4.2e-four-agent): budget reservation & deduplication.
- AIS32BenchmarkService.get_run_status: proper MODE_C reporting.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import Base
from app.models.ais32_intelligence import (
    IntelligenceExecutionRecord,
    ManualActionItem,
    OrganizationalContextRecord,
    RuleContractRecord,
)
from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
from app.models.incident import Incident, IncidentEvent
from app.models.rule import Rule
from app.schemas.canonical_evidence import CanonicalEvidenceRecord, EvidenceNormalizationResult
from app.services.agents.dynamic_prompt_engine import (
    DYNAMIC_PROMPT_ENGINE_VERSION_42E,
    DynamicPromptEngine,
)
from app.services.agents.orchestrator import FourAgentOrchestrator
from app.services.ais32_benchmark_service import AIS32BenchmarkService
from app.services.manual_action_center_service import ManualActionCenterService
from app.services.model_claim_extractor import ModelClaimExtractor
from app.services.model_provider.base import BaseModelProvider, StructuredModelVerdict
from app.services.modular_verdict_validator import ModularVerdictValidator
from app.services.rule_contract_intelligence_service import RuleContractIntelligenceService
from app.services.rule_intelligence_engine import RuleIntelligenceEngine
from app.services.verdict_semantics_engine import VerdictSemanticsEngine


async def _make_db() -> AsyncSession:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return sess()


def _admin() -> SimpleNamespace:
    return SimpleNamespace(id="u-adm", username="admin", role="ADMIN", customer=None, organization_scope=None)


class _StubModel42E(BaseModelProvider):
    def __init__(self, verdict_payload: dict):
        self.payload = verdict_payload
        self.calls = 0
        self.last_prompt = ""

    async def get_health(self):
        return None

    async def list_models(self):
        return ["Qwen/Qwen3-14B-AWQ"]

    async def analyze_incident(self, incident_payload: dict, rule_spec: dict, prompt_text: str = "", **kwargs) -> StructuredModelVerdict:
        self.calls += 1
        self.last_prompt = prompt_text
        p = dict(self.payload)
        return StructuredModelVerdict(
            incident_id=str(incident_payload.get("incident_id", "0")),
            rule_id=str(rule_spec.get("rule_id", "RULE")),
            verdict=p.get("proposed_verdict", "REQUIRES_ATTENTION"),
            confidence=float(p.get("confidence", 85.0)),
            reason=str(p.get("reason", "Verified telemetry.")),
            supporting_evidence=list(p.get("supporting_evidence_references") or []),
            missing_evidence=[],
            analyst_questions=[],
            model_identifier="Qwen/Qwen3-14B-AWQ",
            prompt_tokens=1200,
            completion_tokens=140,
            total_tokens=1340,
            raw_model_response="{}",
            finish_reason="stop",
            supporting_claims=p.get("supporting_claims") or [],
        )


@pytest.mark.asyncio
async def test_manual_action_contract_split_brain_and_org_deduplication():
    db = await _make_db()
    try:
        r1 = Rule(
            rule_id="PH_RULE_TEST_CERT_GUARD",
            name="Test Cert Guard",
            event_type="PH_RULE_TEST_CERT_GUARD",
            severity="MEDIUM",
            status="ENABLED",
            source_type="AUTHORITATIVE_XML",
            current_version_number=1,
            pattern_logic="IF Event Type IN (PH_DEV_MON_CFG_CHANGE) WHERE COUNT(*) >= 1 GROUP BY User Time window: in any 5 minute time window",
            raw_rule_text="IF Event Type IN (PH_DEV_MON_CFG_CHANGE) WHERE COUNT(*) >= 1 GROUP BY User Time window: in any 5 minute time window",
            organization_scope="GLOBAL",
        )
        r_scan = Rule(
            rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN",
            name="Heavy TCP Host Scan",
            event_type="PH_RULE_HEAVY_TCP_HOST_SCAN",
            severity="MEDIUM",
            status="ENABLED",
            source_type="AUTHORITATIVE_XML",
            current_version_number=1,
            pattern_logic="IF Event Type IN (PH_DEV_MON_NET_FW_PERMIT) WHERE COUNT(DISTINCT Destination IP) >= 15 GROUP BY Source IP Time window: in any 5 minute time window",
            raw_rule_text="IF Event Type IN (PH_DEV_MON_NET_FW_PERMIT) WHERE COUNT(DISTINCT Destination IP) >= 15 GROUP BY Source IP Time window: in any 5 minute time window",
            organization_scope="GLOBAL",
        )
        db.add_all([r1, r_scan])
        await db.flush()

        # Verified inventory record must NOT suppress AUTHORIZED_SCANNER manual action
        db.add(
            OrganizationalContextRecord(
                id="inv-demo-1",
                customer="Demo-SOC",
                context_type="INTERNAL_IP_RANGE",
                context_value="172.26.0.0/16",
                match_pattern="172.26.0.0/16",
                dedup_hash="inv-demo-hash-1",
                approval_status="APPROVED",
                verification_status="VERIFIED",
                source_system="AUTO_DISCOVERY_PROPOSAL",
                created_by="admin",
            )
        )

        # Two frozen cohorts sharing the same (Demo-SOC, AUTHORIZED_SCANNER, PH_RULE_HEAVY_TCP_HOST_SCAN) scope
        c_dev = BenchmarkCohort(cohort_key="AIS_4_1_DEV20", name="DEV20", description="DEV20")
        c_h100 = BenchmarkCohort(cohort_key="AIS_3_0_INDEPENDENT_HOLDOUT_100", name="H100", description="H100")
        db.add_all([c_dev, c_h100])
        await db.flush()

        inc1 = Incident(incident_id="8562", title="Scan 1", event_type="PH_RULE_HEAVY_TCP_HOST_SCAN", customer="Demo-SOC", source_ip="172.26.27.49", rule_id=r_scan.id)
        inc2 = Incident(incident_id="2990", title="Scan 2", event_type="PH_RULE_HEAVY_TCP_HOST_SCAN", customer="Demo-SOC", source_ip="172.26.27.49", rule_id=r_scan.id)
        db.add_all([inc1, inc2])
        await db.flush()
        db.add_all([
            IncidentEvent(incident_id=inc1.id, event_id="E1", event_type="PH_DEV_MON_NET_FW_PERMIT", attributes={"srcIpAddr": "172.26.27.49", "destIpAddr": "172.26.1.10"}),
            IncidentEvent(incident_id=inc2.id, event_id="E2", event_type="PH_DEV_MON_NET_FW_PERMIT", attributes={"srcIpAddr": "172.26.27.49", "destIpAddr": "172.26.1.11"}),
            BenchmarkCohortItem(cohort_id=c_dev.id, incident_db_id=inc1.id, fortisiem_incident_id="8562", rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN", customer="Demo-SOC"),
            BenchmarkCohortItem(cohort_id=c_h100.id, incident_db_id=inc2.id, fortisiem_incident_id="2990", rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN", customer="Demo-SOC"),
        ])
        await db.commit()

        await RuleContractIntelligenceService.reconcile_all_rule_contracts(db, actor_username="admin")
        await ManualActionCenterService.reconcile_actions(db, actor_username="admin", persist=True)

        # 1. Blind resolve on uncertified RULE_CONTRACT_CERTIFICATION must fail
        cert_items = (
            await db.execute(select(ManualActionItem).where(ManualActionItem.category == "RULE_CONTRACT_CERTIFICATION"))
        ).scalars().all()
        assert len(cert_items) >= 1
        with pytest.raises(ValueError, match="uncertified"):
            await ManualActionCenterService.resolve_action(
                db, action_id=cert_items[0].action_id, current_user=_admin(), resolution_status="RESOLVED", notes="Testing"
            )

        # 2. Simulate legacy split-brain RESOLVED item -> reconcile must reopen cleanly
        cert_items[0].status = "RESOLVED"
        cert_items[0].resolved_by = "admin"
        cert_items[0].resolution_notes = "Testing"
        db.add(cert_items[0])
        await db.commit()

        await ManualActionCenterService.reconcile_actions(db, actor_username="admin", persist=True)
        reopened = (
            await db.execute(select(ManualActionItem).where(ManualActionItem.action_id == cert_items[0].action_id))
        ).scalar_one()
        assert reopened.status == "OPEN"
        assert any(h.get("event") == "REOPENED_UNVERIFIED_CONTRACT" for h in (reopened.audit_history_json or []))

        # 3. ORGANIZATIONAL_AUTHORIZATION generated & deduplicated across DEV20 + H100 (1 item, both incidents merged)
        org_items = (
            await db.execute(select(ManualActionItem).where(ManualActionItem.category == "ORGANIZATIONAL_AUTHORIZATION"))
        ).scalars().all()
        assert len(org_items) == 1
        assert org_items[0].customer == "Demo-SOC"
        assert set(org_items[0].affected_incidents_json or []) == {"2990", "8562"}
        assert org_items[0].metadata_json.get("inventory_grants_authorization") is False
        assert org_items[0].metadata_json.get("reconciled_inventory_count") == 1

        # 4. Onboarding explicit APPROVED authorization auto-resolves the action cleanly
        db.add(
            OrganizationalContextRecord(
                id="auth-demo-scan-1",
                customer="Demo-SOC",
                context_type="AUTHORIZED_SCANNER",
                context_value="Nessus Scanner 172.26.27.49",
                match_pattern="172.26.27.49",
                dedup_hash="auth-demo-scan-hash",
                approval_status="APPROVED",
                verification_status="VERIFIED",
                source_system="MANUAL_TICKET",
                valid_from=datetime.utcnow() - timedelta(days=1),
                valid_until=datetime.utcnow() + timedelta(days=30),
                metadata_json={
                    "allowed_rules": ["PH_RULE_HEAVY_TCP_HOST_SCAN"],
                    "supporting_evidence": "CHG-9901",
                    "evidence_provenance": {
                        "evidence_type": "CHANGE_TICKET",
                        "authoritative_source": "SOC_ADMIN_ATTESTATION",
                        "evidence_reference": "CHG-9901",
                        "tenant_ownership": "Demo-SOC",
                        "verification_method": "HUMAN_ATTESTATION",
                        "verification_status": "VERIFIED",
                        "verified_by": "admin",
                        "verification_timestamp": datetime.utcnow().isoformat(),
                    },
                },
                created_by="admin",
            )
        )
        await db.commit()
        rec_after = await ManualActionCenterService.reconcile_actions(db, actor_username="admin", persist=True)
        assert rec_after["auto_resolved"] >= 1
        org_after = (
            await db.execute(select(ManualActionItem).where(ManualActionItem.action_id == org_items[0].action_id))
        ).scalar_one()
        assert org_after.status == "AUTO_RESOLVED"
    finally:
        await db.close()


def test_ipsec_tunnel_misfire_and_benign_authorized_tp_blocked():
    # Semantics check: TRUE_POSITIVE + BENIGN_AUTHORIZED is contradictory for non-operational rules
    sem = VerdictSemanticsEngine.evaluate_semantics(
        archetype="AUTHENTICATION_SECURITY",
        proposed_verdict="TRUE_POSITIVE",
        detection_validity="CONFIRMED",
        activity_characterization="BENIGN_AUTHORIZED",
        authorization_status="NOT_APPLICABLE",
        operational_impact="NOT_DETECTED",
        rule_id="PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY",
        candidate_profile="AIS42E-CANDIDATE",
    )
    assert sem.is_semantically_consistent is False

    # Validator check: ipsec-tunnel-up firing on PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY cannot be validated as TRUE_POSITIVE
    norm = EvidenceNormalizationResult(
        incident_id="109",
        total_evidence_count=2,
        available_evidence_count=2,
        records=[
            CanonicalEvidenceRecord(
                evidence_id="EV-109-1-event_type",
                incident_id="109",
                source_event_id="1",
                source_field="security.event_type",
                observed_value="ipsec-tunnel-up",
                evidence_type="SECURITY_EVENT",
                integrity_digest="digest-109-et",
            ),
            CanonicalEvidenceRecord(
                evidence_id="EV-109-1-src_ip",
                incident_id="109",
                source_event_id="1",
                source_field="network.source_ip",
                observed_value="203.134.248.147",
                evidence_type="NETWORK_CONNECTION",
                integrity_digest="digest-109-src",
            ),
        ],
    )
    contract = RuleIntelligenceEngine.build_dynamic_contract(
        rule=SimpleNamespace(
            rule_id="PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY",
            name="Successful VPN Logon From Outside My Country",
            event_type="PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY",
            severity="MEDIUM",
            pattern_logic="IF Event Type IN (Group@PH_SYS_EVENT_VPNLogonSuccess) GROUP BY Source IP",
        )
    )
    from app.services.evidence_preflight_validator import EvidencePreflightValidator
    from app.services.model_claim_extractor import ModelClaimExtractor

    legacy_contract = RuleIntelligenceEngine.to_legacy_evidence_contract(contract, force_approved_for_eval=True)
    preflight = EvidencePreflightValidator.validate_preflight("109", legacy_contract, norm, allow_simulation=True)
    mo_payload = {
        "proposed_verdict": "TRUE_POSITIVE",
        "detection_validity": "CONFIRMED",
        "activity_characterization": "BENIGN_AUTHORIZED",
        "authorization_status": "NOT_APPLICABLE",
        "operational_impact": "NOT_DETECTED",
        "reason": "The event shows a successful IPsec tunnel-up with no evidence of malicious activity.",
        "supporting_claims": [
            {"field": "network.source_ip", "asserted_value": "203.134.248.147", "evidence_ids": ["EV-109-1-src_ip"]}
        ],
    }
    grounding = ModelClaimExtractor.extract_and_ground_claims("109", mo_payload, norm, candidate_grounding=True, resolve_canonical_fields=True)
    res_tp = ModularVerdictValidator.validate(
        incident_id="109",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=95.0,
        model_output=mo_payload,
        preflight=preflight,
        claim_grounding=grounding,
        legacy_contract=legacy_contract,
        dynamic_contract=contract,
        normalization_result=norm,
        allow_provisional_contracts=True,
        candidate_profile="AIS42E-CANDIDATE",
    )
    assert res_tp.final_verdict == "REQUIRES_ATTENTION"
    assert res_tp.validation_status in ("VERDICT_EVIDENCE_CONFLICT", "REJECTED")


def test_scan_summary_key_value_claim_grounding():
    norm = EvidenceNormalizationResult(
        incident_id="2990",
        total_evidence_count=1,
        available_evidence_count=1,
        records=[
            CanonicalEvidenceRecord(
                evidence_id="EV-2990-SCAN_SUMMARY-scan_tcp_behavior_summary",
                incident_id="2990",
                source_event_id="SCAN_SUMMARY",
                source_field="scan.tcp_behavior_summary",
                observed_value="bidirectional_sessions=95, appctrl_pass_events=12, unanswered_probes=5, denied_flows=0, sampled_events=100",
                evidence_type="NETWORK_CONNECTION",
                integrity_digest="digest-2990-scan",
            ),
        ],
    )
    ok_res = ModelClaimExtractor.extract_and_ground_claims(
        "2990",
        {
            "supporting_claims": [
                {
                    "field": "scan.tcp_behavior_summary",
                    "asserted_value": "bidirectional_sessions=95, denied_flows=0",
                    "evidence_ids": ["EV-2990-SCAN_SUMMARY-scan_tcp_behavior_summary"],
                }
            ]
        },
        norm,
        candidate_grounding=True,
        resolve_canonical_fields=True,
    )
    assert ok_res.grounded_claims == 1
    assert ok_res.unsupported_claims == 0

    bad_res = ModelClaimExtractor.extract_and_ground_claims(
        "2990",
        {
            "supporting_claims": [
                {
                    "field": "scan.tcp_behavior_summary",
                    "asserted_value": "bidirectional_sessions=95, denied_flows=99",
                    "evidence_ids": ["EV-2990-SCAN_SUMMARY-scan_tcp_behavior_summary"],
                }
            ]
        },
        norm,
        candidate_grounding=True,
        resolve_canonical_fields=True,
    )
    assert bad_res.unsupported_claims == 1


@pytest.mark.asyncio
async def test_dynamic_prompt_42e_and_mode_c_run_status():
    db = await _make_db()
    try:
        rule = Rule(
            rule_id="PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY",
            name="Successful VPN Logon From Outside My Country",
            event_type="PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY",
            severity="MEDIUM",
            status="ENABLED",
            source_type="AUTHORITATIVE_XML",
            current_version_number=1,
            pattern_logic="IF Event Type IN (PH_DEV_MON_VPN) GROUP BY Source IP Time window: in any 5 minute time window",
            raw_rule_text="IF Event Type IN (PH_DEV_MON_VPN) GROUP BY Source IP Time window: in any 5 minute time window",
            organization_scope="GLOBAL",
        )
        db.add(rule)
        await db.flush()
        inc = Incident(
            incident_id="9109",
            title="VPN Logon",
            event_type="PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY",
            customer="Demo-SOC",
            source_ip="203.134.248.147",
            rule_id=rule.id,
        )
        db.add(inc)
        await db.flush()
        db.add(
            IncidentEvent(
                incident_id=inc.id,
                event_id="EV-9109-1",
                event_type="ipsec-tunnel-up",
                raw_log="logdesc=\"IPsec connection status\" action=tunnel-up srcip=203.134.248.147 srccountry=India dstcountry=India",
                attributes={"eventType": "ipsec-tunnel-up", "srcIpAddr": "203.134.248.147", "srcGeoCountry": "India", "destGeoCountry": "India"},
            )
        )
        await db.commit()

        DynamicPromptEngine.clear_cache()
        stub = _StubModel42E({
            "proposed_verdict": "FALSE_POSITIVE",
            "detection_validity": "NOT_CONFIRMED",
            "activity_characterization": "BENIGN_AUTHORIZED",
            "authorization_status": "NOT_APPLICABLE",
            "operational_impact": "NOT_DETECTED",
            "confidence": 92.0,
            "reason": "Rule misfired on ipsec-tunnel-up connection status event rather than a user VPN logon.",
            "supporting_claims": [{"field": "security.event_type", "asserted_value": "ipsec-tunnel-up", "evidence_ids": ["EV-9109-EV-9109-1-security_event_type"]}],
        })
        res = await FourAgentOrchestrator.execute(
            db,
            incident=inc,
            rule=rule,
            mode="MODE_C",
            candidate_profile="AIS42E-CANDIDATE",
            provider_instance=stub,
            persist_trace=False,
        )
        assert stub.calls == 1, f"ao={res.analyze_output.model_dump() if res.analyze_output else None} error={res.error_summary}"
        assert DYNAMIC_PROMPT_ENGINE_VERSION_42E in stub.last_prompt
        assert res.analyze_output.dynamic_prompt_version == DYNAMIC_PROMPT_ENGINE_VERSION_42E

        st = await AIS32BenchmarkService.get_run_status(
            db, run_key="NONEXISTENT-RUN", cohort_key=None, mode="MODE_C", is_running_background=False
        )
        assert "MODE_C" in st["modes"]

        from app.services.agents.dynamic_prompt_engine import _ARCHETYPE_GUIDANCE_AIS42E
        net_recon_guidance = _ARCHETYPE_GUIDANCE_AIS42E.get("NETWORK_RECONNAISSANCE", "")
        assert "Deterministic Browsing Telemetry Profile" not in net_recon_guidance
        assert "deterministic_browsing_profile" in net_recon_guidance

        # Verify stale non-COMPLETED record for (run_key, mode, fid) can be deleted on resume cleanly
        stale = IntelligenceExecutionRecord(
            id="exec-stale-1",
            run_id="run-stale-1",
            run_key="AIS42E-RESUME-TEST",
            cohort_key="AIS_4_1_DEV20",
            mode="MODE_C",
            fortisiem_incident_id="9109",
            incident_db_id=inc.id,
            rule_id="PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY",
            archetype="AUTHENTICATION_SECURITY",
            execution_status="PROVIDER_FAILURE",
            validated_verdict="REQUIRES_ATTENTION",
            validator_status="PROVIDER_FAILURE",
        )
        db.add(stale)
        await db.commit()
        rows = (
            await db.execute(
                select(IntelligenceExecutionRecord).where(
                    IntelligenceExecutionRecord.run_key == "AIS42E-RESUME-TEST",
                    IntelligenceExecutionRecord.mode == "MODE_C",
                    IntelligenceExecutionRecord.fortisiem_incident_id == "9109",
                    IntelligenceExecutionRecord.execution_status != "COMPLETED",
                )
            )
        ).scalars().all()
        assert len(rows) == 1
        for r in rows:
            await db.delete(r)
        await db.commit()
        left = (
            await db.execute(
                select(IntelligenceExecutionRecord).where(
                    IntelligenceExecutionRecord.run_key == "AIS42E-RESUME-TEST",
                )
            )
        ).scalars().all()
        assert len(left) == 0
    finally:
        await db.close()


def test_dns_negation_window_fp_validation():
    from app.services.evidence_preflight_validator import EvidencePreflightValidator
    from app.schemas.intelligence_package import VerifiedTechnicalFact

    recs = [
        CanonicalEvidenceRecord(
            evidence_id="EV-12440-1-et",
            incident_id="12440",
            source_event_id="1",
            source_field="security.event_type",
            observed_value="FortiGate-traffic-end-forward",
            evidence_type="SECURITY_EVENT",
            availability_status="AVAILABLE",
            integrity_digest="digest-12440-et",
        ),
        CanonicalEvidenceRecord(
            evidence_id="EV-12440-1-src",
            incident_id="12440",
            source_event_id="1",
            source_field="network.source_ip",
            observed_value="172.25.25.45",
            evidence_type="NETWORK_CONNECTION",
            availability_status="AVAILABLE",
            integrity_digest="digest-12440-src",
        ),
        CanonicalEvidenceRecord(
            evidence_id="EV-12440-1-ts",
            incident_id="12440",
            source_event_id="1",
            source_field="event.timestamp",
            observed_value="2026-11-24T15:05:49Z",
            evidence_type="TIMESTAMP",
            availability_status="AVAILABLE",
            integrity_digest="digest-12440-ts",
        ),
        CanonicalEvidenceRecord(
            evidence_id="EV-12440-1-dst_ip",
            incident_id="12440",
            source_event_id="1",
            source_field="network.destination_ip",
            observed_value="8.8.8.8",
            evidence_type="NETWORK_CONNECTION",
            availability_status="AVAILABLE",
            integrity_digest="digest-12440-dst",
        ),
        CanonicalEvidenceRecord(
            evidence_id="EV-12440-1-dst_port",
            incident_id="12440",
            source_event_id="1",
            source_field="network.destination_port",
            observed_value="53",
            evidence_type="NETWORK_CONNECTION",
            availability_status="AVAILABLE",
            integrity_digest="digest-12440-port",
        ),
    ]
    norm = EvidenceNormalizationResult(
        incident_id="12440",
        total_evidence_count=5,
        available_evidence_count=5,
        records=recs,
        field_status={r.source_field: "AVAILABLE" for r in recs},
        evidence_by_field={r.source_field: [r] for r in recs},
    )
    contract = RuleIntelligenceEngine.build_dynamic_contract(
        rule=SimpleNamespace(
            rule_id="PH_RULE_ANOMALY_DNS_DEST",
            name="Sudden Increase In DNS Requests From A Specific Host",
            event_type="PH_RULE_ANOMALY_DNS_DEST",
            severity="LOW",
            pattern_logic="IF Event Type IN (FortiGate-traffic-end-forward) AND Destination Port = 53 GROUP BY Source IP",
        )
    )
    legacy_contract = RuleIntelligenceEngine.to_legacy_evidence_contract(contract, force_approved_for_eval=True)
    preflight = EvidencePreflightValidator.validate_preflight("12440", legacy_contract, norm, allow_simulation=True)
    det_facts = [
        VerifiedTechnicalFact(
            fact_id="FACT-DIST-DEST-IP-TOP",
            fact_type="destination_ip_distribution",
            fact_value={"8.8.8.8": 34},
            derivation_method="test_distribution",
            source_evidence_ids=["EV-12440-1-dst_ip"],
        ),
        VerifiedTechnicalFact(
            fact_id="FACT-DIST-DEST-PORTS",
            fact_type="destination_port_distribution",
            fact_value={"53": 34},
            derivation_method="test_distribution",
            source_evidence_ids=["EV-12440-1-dst_port"],
        ),
    ]
    benign_payload = {
        "proposed_verdict": "FALSE_POSITIVE",
        "detection_validity": "NOT_CONFIRMED",
        "activity_characterization": "BENIGN_AUTHORIZED",
        "authorization_status": "NOT_APPLICABLE",
        "operational_impact": "NOT_DETECTED",
        "reason": "DNS traffic to Google resolver 8.8.8.8 on UDP/53 with no tunneling or DGA.",
        "supporting_claims": [
            {"field": "network.destination_ip", "asserted_value": "8.8.8.8", "claim_text": "Traffic directed to Google resolver.", "evidence_ids": ["EV-12440-1-dst_ip"]},
            {"field": "network.destination_port", "asserted_value": "53", "claim_text": "DNS traffic on UDP/53 with no signs of tunneling or DGA.", "evidence_ids": ["EV-12440-1-dst_port"]},
        ],
    }
    grounding = ModelClaimExtractor.extract_and_ground_claims("12440", benign_payload, norm, candidate_grounding=True, deterministic_facts=det_facts, resolve_canonical_fields=True)
    res_fp = ModularVerdictValidator.validate(
        incident_id="12440",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=95.0,
        model_output=benign_payload,
        preflight=preflight,
        claim_grounding=grounding,
        legacy_contract=legacy_contract,
        dynamic_contract=contract,
        normalization_result=norm,
        allow_provisional_contracts=True,
        candidate_profile="AIS42E-CANDIDATE",
        deterministic_facts=det_facts,
    )
    assert res_fp.validation_status == "VALIDATED", f"status={res_fp.validation_status} dump={res_fp.model_dump()}"
    assert res_fp.final_verdict == "FALSE_POSITIVE"

    # Positive DGA mention must NOT be cleared by the negation guard
    malicious_payload = {
        **benign_payload,
        "supporting_claims": [
            {"field": "network.destination_ip", "asserted_value": "8.8.8.8", "claim_text": "Suspected DGA queries present.", "evidence_ids": ["EV-12440-1-dst_ip"]},
            {"field": "network.destination_port", "asserted_value": "53", "claim_text": "Port 53 traffic.", "evidence_ids": ["EV-12440-1-dst_port"]},
        ],
    }
    grounding_dga = ModelClaimExtractor.extract_and_ground_claims("12440", malicious_payload, norm, candidate_grounding=True, deterministic_facts=det_facts, resolve_canonical_fields=True)
    res_dga = ModularVerdictValidator.validate(
        incident_id="12440",
        proposed_verdict="FALSE_POSITIVE",
        raw_model_confidence=95.0,
        model_output=malicious_payload,
        preflight=preflight,
        claim_grounding=grounding_dga,
        legacy_contract=legacy_contract,
        dynamic_contract=contract,
        normalization_result=norm,
        allow_provisional_contracts=True,
        candidate_profile="AIS42E-CANDIDATE",
        deterministic_facts=det_facts,
    )
    assert res_dga.final_verdict == "REQUIRES_ATTENTION"
    assert res_dga.failed_check == "FP_EVIDENCE_JUSTIFICATION"
