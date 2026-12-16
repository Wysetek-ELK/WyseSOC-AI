"""
Phase 4 Targeted Intelligence Optimization & Safety Hardening Verification Tests:
- Task 2: Rule-specific Agent 1 contract & profile capability alignment (AIS42G/H, PHASE4)
- Task 3: Agent 2 7-state diagnostics, cooldown/snapshot short-circuit, targeted loop, Safe Recovery escalation breakdown
- Task 4: Agent 3 & Validator precision (>25 CDN browsing FP recovery without relaxing restricted-scan guards, IPsec tunnel misfire)
- Task 5: DynamicPromptEngine compact rule-specific prompt & token reduction
- Task 7: Repeated identical EVIDENCE_REQUESTED deduplication, REOPENED_APPROVED_BY_ADMIN preservation past 30+ events, signed Safe Recovery AuditLogs
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.ais32_intelligence import ManualActionItem, OrganizationalContextRecord
from app.models.audit import AuditLog
from app.models.four_agent import EvidencePreservationSnapshot
from app.models.incident import Incident, IncidentEvent
from app.models.rule import Rule
from app.models.rule_versioning import RuleDependency
from app.schemas.four_agent import EvidenceAvailabilityClass
from app.services.agents.agent_investigate import (
    _SIEM_UNAVAILABLE_SOURCE_COOLDOWN,
    AgentInvestigate,
    EvidencePreservationService,
    classify_evidence_diagnostic_state,
)
from app.services.agents.agent_understand import AgentUnderstand
from app.services.agents.agent_verify import AgentVerify
from app.services.agents.dynamic_prompt_engine import DynamicPromptEngine
from app.services.agents.orchestrator import FourAgentOrchestrator
from app.services.audit_service import compute_audit_signature
from app.services.deterministic_evidence_engine import DeterministicEvidenceNormalizer, DeterministicMathEngine
from app.services.evidence_preflight_validator import EvidencePreflightValidator
from app.services.evidence_sufficiency_engine import EvidenceSufficiencyEngine
from app.services.manual_action_center_service import (
    ManualActionCenterService,
    _last_reopen_timestamp,
    preserve_reopen_audit_history,
)
from app.services.model_claim_extractor import ModelClaimExtractor
from app.services.model_provider.base import BaseModelProvider, StructuredModelVerdict
from app.services.modular_verdict_validator import ModularVerdictValidator
from app.services.organizational_context_service import OrganizationalContextService
from app.services.rule_intelligence_engine import RuleIntelligenceEngine
from app.services.universal_prompt_engine import UniversalPromptEngine
from app.services.verdict_semantics_engine import VerdictSemanticsEngine


async def _make_session():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return engine, sf


def _admin(username: str = "admin_p4"):
    return SimpleNamespace(
        id=str(uuid.uuid4()),
        username=username,
        role="Administrator",
        customer="DEFAULT",
        is_active=True,
    )


class _ControlledMockProvider(BaseModelProvider):
    def __init__(self, payload: dict):
        self.payload = payload
        self.calls = 0
        self.last_system_prompt = ""
        self.last_payload = {}

    async def get_health(self):
        return None

    async def list_models(self):
        return ["Qwen/Qwen3-14B-AWQ"]

    async def analyze_incident(
        self,
        incident_payload: dict,
        rule_spec: dict,
        prompt_text: str = "",
        prompt_version_number: int = 1,
        **kwargs,
    ) -> StructuredModelVerdict:
        self.calls += 1
        self.last_system_prompt = prompt_text
        self.last_payload = incident_payload
        p = dict(self.payload)
        return StructuredModelVerdict(
            incident_id=str(incident_payload.get("incident_id", "0")),
            rule_id=str(rule_spec.get("rule_id", "RULE")),
            verdict=p.get("proposed_verdict") or "REQUIRES_ATTENTION",
            confidence=float(p.get("confidence", 90.0)),
            reason=str(p.get("reason", "Verified telemetry.")),
            supporting_evidence=list(p.get("supporting_evidence_references") or []),
            missing_evidence=list(p.get("missing_material_evidence") or []),
            analyst_questions=list(p.get("recommended_analyst_actions") or []),
            model_identifier="Qwen/Qwen3-14B-AWQ",
            prompt_tokens=1500,
            completion_tokens=200,
            total_tokens=1700,
            raw_model_response=json.dumps(p),
            finish_reason="stop",
            supporting_claims=p.get("supporting_claims") or [],
        )


@pytest.mark.asyncio
async def test_task2_agent1_rule_specific_contract_and_profile_inheritance():
    engine, sf = await _make_session()
    try:
        async with sf() as db:
            web_rule = Rule(
                rule_id="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST",
                name="Website access policy violation: Many Src Same Dest",
                event_type="PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST",
                description="Detects blocked or policy-violating web requests.",
                pattern_logic=(
                    "IF Event Type IN (FortiGate-web-ftgd-cat-blk) AND Action = blocked "
                    "WHERE COUNT(DISTINCT Source IP) >= 5 GROUP BY Destination IP Time window: in any 5 minute time window"
                ),
            )
            db.add(web_rule)
            await db.flush()
            inc = Incident(
                incident_id="6562",
                title="Website access policy violation",
                event_type=web_rule.rule_id,
                customer="Demo-SOC",
                source_ip="10.10.1.5",
                rule_id=web_rule.id,
            )
            db.add(inc)
            await db.commit()

            # Both AIS42H-CANDIDATE and PHASE4-CANDIDATE resolve WEB_FILTER_POLICY semantics consistently
            sem_42h = VerdictSemanticsEngine.get_mapping_rule(
                "POLICY_VIOLATION", rule_id=web_rule.rule_id, candidate_profile="AIS42H-CANDIDATE"
            )
            assert sem_42h.archetype == "WEB_FILTER_POLICY"
            assert sem_42h.requires_authorization_for_fp is False

            reqs = await AgentUnderstand.run(db, incident=inc, rule=web_rule, candidate_profile="PHASE4-CANDIDATE")
            assert reqs.archetype == "WEB_FILTER_POLICY"
            assert reqs.rule_specific_intelligence_available is True
            assert "security.action" in reqs.mandatory_evidence_requirements
            assert "network.source_ip" in reqs.mandatory_evidence_requirements
            assert "AUTHORIZED_SCANNER" not in reqs.organizational_context_requirements
            assert "GROUP BY" in reqs.correlation_summary
            assert "requires_authorization_for_fp=False" in reqs.detection_vs_authorization_boundary
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_task3_agent2_diagnostics_cooldown_and_no_redundant_siem_calls():
    assert classify_evidence_diagnostic_state(
        availability_class=EvidenceAvailabilityClass.EVIDENCE_PRESENT,
        raw_event_count=5,
        authorization_required=True,
        authorization_state="UNKNOWN",
    ) == "MISSING_ORGANIZATIONAL_AUTHORIZATION"
    assert classify_evidence_diagnostic_state(
        availability_class=EvidenceAvailabilityClass.CONNECTOR_OR_PERMISSION_FAILURE,
        raw_event_count=0,
        http_status=403,
        error_text="Forbidden",
    ) == "PERMISSION_FAILURE"
    assert classify_evidence_diagnostic_state(
        availability_class=EvidenceAvailabilityClass.CONNECTOR_OR_PERMISSION_FAILURE,
        raw_event_count=0,
        http_status=406,
        error_text="Not Acceptable",
    ) == "API_CAPABILITY_LIMITATION"
    assert classify_evidence_diagnostic_state(
        availability_class=EvidenceAvailabilityClass.CONFIRMED_RETENTION_EXPIRY,
        raw_event_count=0,
        http_status=400,
        error_text="Invalid Incident Id",
    ) == "EXPIRED_RETENTION"

    engine, sf = await _make_session()
    _SIEM_UNAVAILABLE_SOURCE_COOLDOWN.clear()
    try:
        async with sf() as db:
            rule = Rule(
                rule_id="PH_RULE_EXCESS_DENY_SRC",
                name="Excessive Firewall Denies",
                event_type="PH_RULE_EXCESS_DENY_SRC",
                pattern_logic="IF Event Type = FortiGate-traffic-denied WHERE COUNT(*) >= 5 GROUP BY Source IP",
            )
            db.add(rule)
            await db.flush()
            inc = Incident(
                incident_id="9915554",
                title="Firewall Deny",
                event_type=rule.rule_id,
                customer="GDC_NOC",
                source_ip="10.1.1.5",
                rule_id=rule.id,
            )
            db.add(inc)
            await db.flush()
            # Pre-existing CONFIRMED_RETENTION_EXPIRY snapshot must prevent repeated FortiSIEM query
            await EvidencePreservationService.preserve_incident_evidence(
                db,
                incident=inc,
                rule=rule,
                raw_events=[],
                availability_status=EvidenceAvailabilityClass.CONFIRMED_RETENTION_EXPIRY,
                genuine_event_count=0,
                provenance_extra={"siem_probe": {"siem_reachable": True, "http_status": 400, "retention_horizon_confirmed": True}},
                commit=True,
            )
            reqs = await AgentUnderstand.run(db, incident=inc, rule=rule, candidate_profile="PHASE4-CANDIDATE")
            with patch("app.services.fortisiem_service.FortiSIEMService.acquire_complete_incident_events_snapshot", new=AsyncMock()) as mock_siem:
                bundle = await AgentInvestigate.run(
                    db, incident=inc, rule=rule, requirements=reqs, allow_live_siem_query=True
                )
                assert mock_siem.call_count == 0
                assert bundle.evidence_availability_class == EvidenceAvailabilityClass.CONFIRMED_RETENTION_EXPIRY
                assert bundle.retrieval_metadata["evidence_diagnostic_state"] == "EXPIRED_RETENTION"
                assert any("SKIPPED_REDUNDANT_QUERY" in lim for lim in bundle.limitations)
    finally:
        _SIEM_UNAVAILABLE_SOURCE_COOLDOWN.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_task4_and_task5_recon_high_fanout_browsing_fp_and_compact_prompt():
    engine, sf = await _make_session()
    try:
        async with sf() as db:
            rule = Rule(
                rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN",
                name="Heavy TCP Host Scan",
                event_type="PH_RULE_HEAVY_TCP_HOST_SCAN",
                pattern_logic=(
                    "IF Event Type IN (PH_DEV_MON_NET_FLOW) "
                    "WHERE COUNT(DISTINCT Destination IP) >= 15 GROUP BY Source IP Time window: in any 5 minute time window"
                ),
            )
            db.add(rule)
            await db.flush()
            # Simulate >25 destination IPs (35 CDN IPs) all on ports 443/53, service=Browsing, 0 denies, bytes_in > 0
            events = [
                IncidentEvent(
                    incident_id=None,
                    event_id=f"ev-8562-{i}",
                    event_type="FortiGate-traffic-accept",
                    attributes={
                        "srcIpAddr": "172.25.27.50",
                        "destIpAddr": f"104.18.1.{10 + i}",
                        "destIpPort": 443 if i % 5 != 0 else 53,
                        "service": "Browsing" if i % 5 != 0 else "DNS",
                        "action": "accept",
                        "sentBytes64": 512,
                        "recvBytes64": 4096,
                    },
                )
                for i in range(35)
            ]
            inc = Incident(
                incident_id="8562",
                title="Heavy TCP Host Scan",
                event_type=rule.rule_id,
                customer="Demo-SOC",
                source_ip="172.25.27.50",
                rule_id=rule.id,
                events=events,
            )
            db.add(inc)
            await db.commit()

            # Build real Agent 1-3 + validator pipeline with grounded browsing FP response
            reqs = await AgentUnderstand.run(db, incident=inc, rule=rule, candidate_profile="PHASE4-CANDIDATE")
            bundle = await AgentInvestigate.run(db, incident=inc, rule=rule, requirements=reqs, allow_live_siem_query=False)
            dyn_contract, _ = await RuleIntelligenceEngine.get_or_build_contract_for_rule(db, rule)
            vctx = AgentVerify.run(
                incident=inc,
                rule=rule,
                contract=dyn_contract,
                requirements=reqs,
                bundle=bundle,
                allow_reinvestigation_request=False,
            )
            assert vctx.supports_definitive_verdict is True
            assert vctx.authorization_state == "NOT_APPLICABLE"

            from app.schemas.intelligence_package import VerifiedIntelligencePackage
            pkg = VerifiedIntelligencePackage.model_validate(vctx.intelligence_package_dict)
            composed = await DynamicPromptEngine.assemble_prompt(
                incident=inc,
                rule=rule,
                contract=dyn_contract,
                requirements=reqs,
                evidence_bundle=bundle,
                verified_context=vctx,
                prebuilt_intel_package=pkg,
                candidate_profile="PHASE4-CANDIDATE",
            )
            assert "Correlation Logic:" in composed["sys_prompt"]
            assert "<UNTRUSTED_INCIDENT_DATA>" in composed["user_content"]
            # Compact 1 representative event is retained when canonical_evidence + deterministic_event_summary exist
            assert len(composed["budgeted_payload"].get("events") or []) == 1

            provider = _ControlledMockProvider({
                "proposed_verdict": "FALSE_POSITIVE",
                "incident_classification": "BENIGN_AUTHORIZED",
                "detection_validity": "NOT_CONFIRMED",
                "activity_characterization": "BENIGN_AUTHORIZED",
                "operational_impact": "NOT_DETECTED",
                "authorization_status": "NOT_APPLICABLE",
                "confidence": 92,
                "reason": "Observed 35 HTTPS/DNS Browsing destinations on ports 443 and 53 with bidirectional bytes and zero denied flows.",
                "supporting_evidence_references": ["FACT-DIST-DEST-PORTS", "FACT-DIST-BYTES-RECV"],
                "supporting_claims": [
                    {
                        "field": "destination_port_distribution",
                        "asserted_value": "443:28, 53:7",
                        "evidence_ids": ["FACT-DIST-DEST-PORTS"],
                        "claim_text": "Only ports 443 and 53 observed.",
                    },
                    {
                        "field": "bytes_received_total",
                        "asserted_value": "143360",
                        "evidence_ids": ["FACT-DIST-BYTES-RECV"],
                        "claim_text": "Substantial bidirectional bytes received.",
                    },
                ],
            })
            wf = await FourAgentOrchestrator.execute(
                db,
                incident=inc,
                rule=rule,
                provider_type="MOCK",
                provider_instance=provider,
                candidate_profile="PHASE4-CANDIDATE",
            )
            assert wf.final_verdict == "FALSE_POSITIVE"
            assert wf.validator_summary["validation_status"] == "VALIDATED"

            # Verify unanswered restricted-port scan (port 22/445, 0 bytes_in, deny) STILL fails closed
            scan_evs = [
                {
                    "event_id": f"ev-scan-{i}",
                    "event_type": "FortiGate-traffic-denied",
                    "attributes": {
                        "srcIpAddr": "10.10.5.9",
                        "destIpAddr": "10.10.6.20",
                        "destIpPort": p,
                        "action": "deny",
                        "sentBytes64": 0,
                        "recvBytes64": 0,
                    },
                }
                for i, p in enumerate((22, 445, 3389, 135, 139))
            ]
            scan_inc = Incident(
                incident_id="9912331",
                title="Heavy TCP Port Scan",
                event_type="PH_RULE_HEAVY_TCP_PORT_SCAN",
                customer="Demo-SOC",
                source_ip="10.10.5.9",
                events=[IncidentEvent(event_id=e["event_id"], event_type=e["event_type"], attributes=e["attributes"]) for e in scan_evs],
            )
            norm_s, _, _ = UniversalPromptEngine.prepare_canonical_incident(incident=scan_inc, rule=rule, fortisiem_incident_id="9912331")
            ne_s, _, _ = DeterministicEvidenceNormalizer.normalize_events(incident_id="9912331", raw_events=scan_evs)
            _, facts_s = DeterministicMathEngine.compute_multi_event_distribution_summary(events=ne_s, incident_metadata={})
            leg_c = RuleIntelligenceEngine.to_legacy_evidence_contract(dyn_contract, force_approved_for_eval=True)
            pf_s = EvidencePreflightValidator.validate_preflight("9912331", leg_c, norm_s, allow_simulation=True)
            mo_s = {
                "verdict": "TRUE_POSITIVE",
                "confidence": 85,
                "authorization_status": "UNKNOWN",
                "reason": "Port scan against restricted ports 22, 445, 3389.",
                "supporting_claims": [{"field": "network.destination_port", "asserted_value": "22", "evidence_ids": [norm_s.records[0].evidence_id]}],
            }
            cg_s = ModelClaimExtractor.extract_and_ground_claims("9912331", mo_s, norm_s, candidate_grounding=True, deterministic_facts=facts_s)
            vr_s = ModularVerdictValidator.validate(
                incident_id="9912331",
                proposed_verdict="TRUE_POSITIVE",
                raw_model_confidence=85.0,
                preflight=pf_s,
                claim_grounding=cg_s,
                normalization_result=norm_s,
                legacy_contract=leg_c,
                dynamic_contract=dyn_contract,
                org_context={"context_status": "UNKNOWN", "matched_records": []},
                model_output=mo_s,
                candidate_profile="PHASE4-CANDIDATE",
                deterministic_facts=facts_s,
            )
            assert vr_s.final_verdict == "REQUIRES_ATTENTION"
            assert vr_s.failed_check == "SCAN_AUTHORIZATION_CHECK"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_task7_safety_hardening_idempotent_evidence_request_reopen_preservation_and_safe_recovery_audit():
    # 1. Verify preserve_reopen_audit_history retains REOPENED_APPROVED_BY_ADMIN past >35 subsequent events
    hist = [{"timestamp": "2026-12-10T00:00:00Z", "actor": "admin1", "event": "REOPENED_APPROVED_BY_ADMIN", "reason": "Reopen"}]
    for i in range(40):
        hist.append({"timestamp": f"2026-12-11T00:{i:02d}:00Z", "actor": "admin1", "event": "EVIDENCE_REQUESTED", "reason": f"r{i}"})
    bounded = preserve_reopen_audit_history(hist, limit=30)
    assert len(bounded) == 30
    assert any(ev.get("event") == "REOPENED_APPROVED_BY_ADMIN" for ev in bounded)
    assert _last_reopen_timestamp(bounded) is not None

    engine, sf = await _make_session()
    try:
        async with sf() as db:
            admin = _admin()
            ma_org = ManualActionItem(
                id=str(uuid.uuid4()),
                action_id="MA-ORG-IDEMP-1",
                category="ORGANIZATIONAL_AUTHORIZATION",
                priority="P0",
                customer="Demo-SOC",
                dedup_key="ORG:AUTHORIZED_SCANNER:Demo-SOC",
                title="[Demo-SOC] Onboard AUTHORIZED_SCANNER",
                affected_rules_json=["PH_RULE_HEAVY_TCP_PORT_SCAN"],
                affected_incidents_json=["12331"],
                incident_coverage_impact=1,
                status="OPEN",
                metadata_json={"context_type": "AUTHORIZED_SCANNER", "observed_entities": ["10.10.5.9"]},
                audit_history_json=[
                    {"timestamp": "2026-12-10T00:00:00Z", "actor": "admin_p4", "event": "REOPENED_APPROVED_BY_ADMIN", "reason": "Missing ticket"}
                ],
            )
            ma_dep = ManualActionItem(
                id=str(uuid.uuid4()),
                action_id="MA-DEP-RECOV-1",
                category="FORTISIEM_DEPENDENCY_GAP",
                priority="P1",
                customer="Demo-SOC",
                dedup_key="DEP:default:Group@PH_SYS_DEVICE_FIREWALL",
                title="Resolve Group@PH_SYS_DEVICE_FIREWALL",
                affected_rules_json=["PH_RULE_EXCESS_DENY_SRC"],
                affected_incidents_json=["100"],
                incident_coverage_impact=1,
                status="OPEN",
                metadata_json={"dependency_identifier": "Group@PH_SYS_DEVICE_FIREWALL"},
            )
            ma_p3 = ManualActionItem(
                id=str(uuid.uuid4()),
                action_id="MA-CERT-P3-DORMANT",
                category="RULE_CONTRACT_CERTIFICATION",
                priority="P3",
                customer="GLOBAL",
                dedup_key="CERT:P3:PH_RULE_DORMANT",
                title="Certify dormant P3 rule",
                affected_rules_json=["PH_RULE_DORMANT"],
                affected_incidents_json=[],
                incident_coverage_impact=0,
                status="OPEN",
                metadata_json={},
            )
            dep = RuleDependency(
                id=str(uuid.uuid4()),
                dependency_identifier="Group@PH_SYS_DEVICE_FIREWALL",
                dependency_type="DEVICE_GROUP",
                siem_instance_id="default",
                organization_scope="GLOBAL",
                resolution_status="RESOLVED",
                membership_available=True,
                members_json=["10.1.1.1"],
            )
            inv = OrganizationalContextRecord(
                id=str(uuid.uuid4()),
                customer="Demo-SOC",
                context_type="ASSET_INVENTORY",
                context_value="10.10.5.9",
                match_pattern="10.10.5.9",
                dedup_hash="inv-10-10-5-9",
                approval_status="APPROVED",
                verification_status="VERIFIED",
            )
            db.add_all([ma_org, ma_dep, ma_p3, dep, inv])
            await db.commit()

            # Repeated identical UNKNOWN_REQUEST_EVIDENCE deduplicates cleanly
            r1 = await OrganizationalContextService.decide_assisted_onboarding_proposal(
                db,
                decision="UNKNOWN_REQUEST_EVIDENCE",
                actor_username="admin_p4",
                is_admin=True,
                action_id="MA-ORG-IDEMP-1",
                reason="Need ITSM scanner ticket",
            )
            r2 = await OrganizationalContextService.decide_assisted_onboarding_proposal(
                db,
                decision="UNKNOWN_REQUEST_EVIDENCE",
                actor_username="admin_p4",
                is_admin=True,
                action_id="MA-ORG-IDEMP-1",
                reason="Need ITSM scanner ticket",
            )
            assert r1["idempotent_noop"] is False
            assert r2["idempotent_noop"] is True
            assert r2["deduplicated"] is True

            audits_req = (
                await db.execute(select(AuditLog).where(AuditLog.action == "ASSISTED_ONBOARDING_EVIDENCE_REQUESTED"))
            ).scalars().all()
            assert len(audits_req) == 1

            # Safe Recovery resolves ma_dep, enriches ma_org, escalates ma_p3 + ma_org with signed AuditLogs
            rec_res = await ManualActionCenterService.execute_safe_targeted_recovery(
                db,
                current_user=admin,
                dry_run=False,
            )
            assert rec_res["recovered_count"] == 1
            assert rec_res["enriched_count"] == 1
            assert rec_res["escalated_count"] == 2
            assert rec_res["escalation_breakdown"]["by_root_cause"]["DORMANT_P3_RULE_CONTRACT"] == 1
            assert rec_res["escalation_breakdown"]["by_root_cause"]["MISSING_HUMAN_ORG_AUTHORIZATION"] == 1

            all_audits = (await db.execute(select(AuditLog))).scalars().all()
            actions_logged = {a.action for a in all_audits}
            assert "MANUAL_ACTION_SAFE_RECOVERY_RESOLVED" in actions_logged
            assert "MANUAL_ACTION_SAFE_RECOVERY_ENRICHED" in actions_logged
            assert "MANUAL_ACTION_SAFE_RECOVERY_EXECUTED" in actions_logged
            for a in all_audits:
                assert a.key_id
                assert a.signature == compute_audit_signature(
                    user_id=a.user_id,
                    action=a.action,
                    resource_type=a.resource_type,
                    resource_id=a.resource_id,
                    created_at=a.created_at,
                    details=a.details,
                )
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_task6_error_driven_regression_fixes_grounding_action_synonyms_and_cleartext():
    """Verify Task 6 fixes: blocked<->deny normalization, PHASE4 flags, cleartext sufficiency, and representative event preservation."""
    from types import SimpleNamespace
    from app.services.model_claim_extractor import ModelClaimExtractor, compare_evidence_values
    from app.services.verdict_semantics_engine import resolve_candidate_profile_flags
    from app.services.universal_prompt_engine import UniversalPromptEngine
    from app.services.rule_intelligence_engine import RuleIntelligenceEngine

    # 1. Security action synonym comparison (22284 blocked vs deny)
    assert compare_evidence_values("security.action", "blocked", "deny") is True
    assert compare_evidence_values("security.action", "allow", "accept") is True
    assert compare_evidence_values("security.action", "timeout", "deny") is False

    # 2. Candidate grounding with FACT-DIST fallback (8562) works when resolve_candidate_profile_flags resolves PHASE4-
    flags = resolve_candidate_profile_flags("PHASE4-CANDIDATE")
    assert flags["is_c3"] is True and flags["is_ais42f"] is True and flags["is_four_agent"] is True
    rec_scan = SimpleNamespace(
        incident_id="8562",
        evidence_id="EV-8562-SCAN_SUMMARY-scan_tcp_behavior_summary",
        source_field="scan.tcp_behavior_summary",
        observed_value="bidirectional_sessions=99, unanswered_probes=0, denied_flows=0",
        evidence_type="NETWORK_CONNECTION",
        source_event_id="SCAN_SUMMARY",
    )
    fact_ports = SimpleNamespace(fact_id="FACT-DIST-DEST-PORTS", fact_value={"443": 99, "53": 1}, fact_type="destination_port_distribution")
    res_g = ModelClaimExtractor.extract_and_ground_claims(
        incident_id="8562",
        raw_verdict_output={
            "supporting_claims": [
                {
                    "claim_type": "NETWORK_CONNECTION",
                    "field": "network.destination_port_distribution",
                    "asserted_value": "443:99, 53:1",
                    "claim_text": "Traffic uses standard web/DNS ports.",
                    "evidence_ids": ["EV-8562-SCAN_SUMMARY-scan_tcp_behavior_summary"],
                }
            ]
        },
        normalization_result=SimpleNamespace(records=[rec_scan], evidence_by_field={"scan.tcp_behavior_summary": [rec_scan]}),
        candidate_grounding=True,
        deterministic_facts=[fact_ports],
        resolve_canonical_fields=True,
    )
    assert res_g.grounding_ratio == 1.0

    # 2b. Uncited Case B aggregate claims (evidence_ids omitted) match FACT-DIST-* deterministically (8562)
    fact_recv = SimpleNamespace(fact_id="FACT-DIST-BYTES-RECV", fact_value=18451401, fact_type="network.bytes_in_total")
    res_case_b = ModelClaimExtractor.extract_and_ground_claims(
        incident_id="8562",
        raw_verdict_output={
            "supporting_claims": [
                {
                    "claim_type": "NETWORK_CONNECTION",
                    "field": "network.destination_port_distribution",
                    "asserted_value": "443:99, 53:1",
                    "claim_text": "Standard web/DNS ports used.",
                },
                {
                    "claim_type": "NETWORK_CONNECTION",
                    "field": "network.bytes_in_total",
                    "asserted_value": "18451401",
                    "claim_text": "Bidirectional bytes received.",
                },
            ]
        },
        normalization_result=SimpleNamespace(records=[rec_scan], evidence_by_field={"scan.tcp_behavior_summary": [rec_scan]}),
        candidate_grounding=True,
        deterministic_facts=[fact_ports, fact_recv],
        resolve_canonical_fields=True,
    )
    assert res_case_b.grounding_ratio == 1.0

    # 3. Cleartext FTP (5594) marks auth non-blocking even when netflow lacks action=accept (bytes_out>0), keeps 1 representative event
    rule5594 = SimpleNamespace(
        id="PH_RULE_CLEARTEXT_PWD_OUTBOUND",
        rule_id="PH_RULE_CLEARTEXT_PWD_OUTBOUND",
        fortisiem_rule_id="PH_RULE_CLEARTEXT_PWD_OUTBOUND",
        name="Outbound insecure protocol traffic from non guest network detected",
        event_type="PH_RULE_CLEARTEXT_PWD_OUTBOUND",
        severity="MEDIUM",
        description="Detects outbound usage of clear text passwords",
        enabled=True,
        pattern_logic="IF destination_port IN 21,23",
        raw_xml=None,
        trigger_logic=None,
        group_by_fields=["source_ip"],
        time_window="10m",
        aggregation_logic=None,
        condition_ast=None,
    )
    evs5594 = [
        {
            "event_id": "3211488746799212148",
            "source_ip": "172.26.41.163",
            "destination_ip": "195.144.107.198",
            "destination_port": "21",
            "service": "FTP",
            "action": "accept",
            "bytes_in": 1000,
            "bytes_out": 500,
            "source_country": "India",
            "destination_country": "France",
            "event_type": "FortiGate-traffic-accept",
        },
        {
            "event_id": "3211488746799212149",
            "source_ip": "172.26.41.163",
            "destination_ip": "195.144.107.198",
            "destination_port": "21",
            "service": "FTP",
            "action": "accept",
            "bytes_in": 800,
            "bytes_out": 400,
            "event_type": "FortiGate-traffic-accept",
        },
    ]
    inc5594 = SimpleNamespace(
        id="5594",
        fortisiem_incident_id="5594",
        customer="Demo-SOC",
        event_type="PH_RULE_CLEARTEXT_PWD_OUTBOUND",
        title=rule5594.name,
        description="",
        detail="",
        severity="5",
        category="Security",
        subcategory="",
        source_ip="172.26.41.163",
        destination_ip="195.144.107.198",
        reporting_device="",
        reporting_ip="172.26.41.1",
        first_seen_epoch=None,
        last_seen_epoch=None,
        created_at_epoch=None,
        raw_payload={"incidentTitle": rule5594.name, "incidentEvents": evs5594},
        incident_events=evs5594,
    )
    contract5594 = RuleIntelligenceEngine.build_dynamic_contract(rule=rule5594)
    composed = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc5594,
        rule=rule5594,
        contract=contract5594,
        fortisiem_incident_id="5594",
        max_context_tokens=8192,
        max_completion_tokens=768,
        verify_remote_tokenize=False,
        candidate_profile="PHASE4-CANDIDATE",
    )
    assert "Verified Outbound Cleartext Protocol Exposure" in composed["sys_prompt"]
    assert "Material Gaps: None" in composed["sys_prompt"]
    assert len(composed["budgeted_payload"].get("events") or []) == 1
