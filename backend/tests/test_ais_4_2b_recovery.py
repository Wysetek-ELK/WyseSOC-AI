from __future__ import annotations

import json
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import Base
from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
from app.models.incident import Incident, IncidentEvent
from app.models.rule import Rule
from app.schemas.dynamic_rule_contract import (
    ContractApprovalState,
    is_certified_contract_state,
)
from app.services.deterministic_evidence_engine import EvidenceCompletenessEngine
from app.services.deterministic_rule_engine import classify_rule_support
from app.services.evidence_preflight_validator import EvidencePreflightValidator
from app.services.intelligence_package_builder import IntelligencePackageBuilder
from app.services.model_claim_extractor import ModelClaimExtractor
from app.services.modular_verdict_validator import ModularVerdictValidator
from app.services.organizational_context_service import (
    ALL_SUPPORTED_CONTEXT_TYPES,
    OrganizationalContextService,
)
from app.services.rule_intelligence_engine import RuleIntelligenceEngine
from app.services.universal_prompt_engine import UniversalPromptEngine
from app.services.verdict_governance_engine import VerdictGovernanceEngine


async def _make_memory_db() -> AsyncSession:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return sess()


async def _validate_candidate_verdict(
    db: AsyncSession,
    *,
    incident: Incident,
    rule: Rule,
    proposed_verdict: str,
    model_output: dict,
    candidate_profile: str = "AIS42B-CANDIDATE",
    confidence: float = 85.0,
):
    dyn_contract, _ = await RuleIntelligenceEngine.get_or_build_contract_for_rule(db, rule)
    comp = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=incident,
        rule=rule,
        contract=dyn_contract,
        fortisiem_incident_id=incident.incident_id,
        candidate_profile=candidate_profile,
    )
    pkg = comp["intelligence_package"]
    norm = comp["norm_result"]
    if not model_output.get("supporting_claims") and norm.records:
        model_output = dict(model_output)
        seen_f = set()
        picked = []
        for rec in norm.records:
            if rec.source_field not in seen_f:
                seen_f.add(rec.source_field)
                picked.append(rec)
            if len(picked) >= 12:
                break
        model_output["supporting_claims"] = [
            {
                "claim_type": "EVENT_OBSERVATION",
                "field": rec.source_field,
                "asserted_value": str(rec.observed_value),
                "claim_text": f"Observed {rec.source_field} equals {rec.observed_value}.",
                "evidence_ids": [rec.evidence_id],
            }
            for rec in picked
        ]
    legacy = RuleIntelligenceEngine.to_legacy_evidence_contract(
        dyn_contract, force_approved_for_eval=True
    )
    preflight = EvidencePreflightValidator.validate_preflight(
        incident.incident_id, legacy, norm, allow_simulation=True
    )
    cg = ModelClaimExtractor.extract_and_ground_claims(
        incident_id=incident.incident_id,
        raw_verdict_output=model_output,
        normalization_result=norm,
        candidate_grounding=True,
        deterministic_facts=list(pkg.verified_technical_facts),
        resolve_canonical_fields=True,
    )
    vres = ModularVerdictValidator.validate(
        incident_id=incident.incident_id,
        proposed_verdict=proposed_verdict,
        raw_model_confidence=confidence,
        preflight=preflight,
        claim_grounding=cg,
        normalization_result=norm,
        legacy_contract=legacy,
        dynamic_contract=dyn_contract,
        org_context={"context_status": "NO_ORG_CONTEXT", "matched_records": [], "authorizes_activity": False},
        model_output=model_output,
        candidate_profile=candidate_profile,
        deterministic_facts=list(pkg.verified_technical_facts),
    )
    return comp, vres


@pytest.mark.asyncio
async def test_phase_bc_tenant_isolation_quarantine_and_classification():
    db = await _make_memory_db()
    try:
        assert "AUTHORIZED_APPLICATION" in ALL_SUPPORTED_CONTEXT_TYPES
        assert "AUTHORIZED_SERVICE" in ALL_SUPPORTED_CONTEXT_TYPES
        assert OrganizationalContextService.classify_authorization_classification("AUTHORIZED_APPLICATION") == "EXPLICIT_AUTHORIZATION"
        assert OrganizationalContextService.classify_authorization_classification("ISP_TELECOM_INFRASTRUCTURE") == "VERIFIED_INVENTORY"

        # Approve AUTHORIZED_SCANNER strictly for Demo-SOC
        rec_demo = await OrganizationalContextService.create_context_record(
            db,
            customer="Demo-SOC",
            context_type="AUTHORIZED_SCANNER",
            context_value="Demo Internal Scanner",
            match_pattern="10.20.30.40",
            source_system="OWNER_TICKET",
            metadata_json={"supporting_evidence": "CHG-1001", "approval_owner": "demo_owner"},
            auto_approve=True,
            attestation_confirmed=True,
        )
        assert rec_demo.approval_status == "APPROVED"

        # Resolve inside Demo-SOC -> authorizes
        res_demo = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="Demo-SOC",
            allowed_context_types=["AUTHORIZED_SCANNER"],
            observed_entities={"ips": ["10.20.30.40"]},
        )
        assert res_demo["authorizes_activity"] is True
        assert res_demo["matched_records"][0]["authorization_classification"] == "EXPLICIT_AUTHORIZATION"

        # Resolve same IP inside GDC_NOC -> MUST NOT authorize or leak cross-tenant
        res_gdc = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="GDC_NOC",
            allowed_context_types=["AUTHORIZED_SCANNER"],
            observed_entities={"ips": ["10.20.30.40"]},
        )
        assert res_gdc["authorizes_activity"] is False
        assert res_gdc["matched_records"] == []

        # Ambiguous/invalid tenant scope fails closed
        res_ambig = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="ALL",
            allowed_context_types=["AUTHORIZED_SCANNER"],
            observed_entities={"ips": ["10.20.30.40"]},
        )
        assert res_ambig["context_status"] == "AMBIGUOUS_TENANT_QUARANTINED"
        assert res_ambig["authorizes_activity"] is False

        # Ambiguous ownership record cannot be approved
        ambig_rec = await OrganizationalContextService.create_context_record(
            db,
            customer="AMBIGUOUS_OWNERSHIP",
            context_type="AUTHORIZED_SCANNER",
            context_value="Untagged CMDB Device",
            match_pattern="172.16.99.9",
            metadata_json={"ownership_ambiguous": True},
            auto_approve=False,
        )
        with pytest.raises(ValueError, match="ambiguous tenant ownership"):
            await OrganizationalContextService.approve_or_revoke_record(
                db,
                record_id=ambig_rec.id,
                action="APPROVE",
                actor_username="admin",
                is_admin=True,
            )

        # Discovery separates per-tenant candidates and quarantines GLOBAL untagged CMDB devices
        cohort = BenchmarkCohort(
            cohort_key="AIS_4_2B_TEST_COHORT",
            name="Test Isolation",
        )
        db.add(cohort)
        await db.flush()
        i1 = Incident(
            incident_id="90001",
            title="Heavy TCP Scan",
            event_type="PH_RULE_HEAVY_TCP_HOST_SCAN",
            customer="Demo-SOC",
            source_ip="172.26.1.10",
            events=[IncidentEvent(event_id="ev-90001-1", attributes={"srcIpAddr": "172.26.1.10", "destIpPort": 445})],
        )
        i2 = Incident(
            incident_id="90002",
            title="Excess Failed Logon",
            event_type="PH_RULE_EXCESS_FAILED_LOGON",
            customer="GDC_NOC",
            source_ip="172.25.1.10",
            events=[IncidentEvent(event_id="ev-90002-1", attributes={"srcIpAddr": "172.25.1.10", "user": "alice"})],
        )
        db.add_all([i1, i2])
        await db.flush()
        db.add_all(
            [
                BenchmarkCohortItem(
                    cohort_id=cohort.id,
                    incident_db_id=i1.id,
                    fortisiem_incident_id="90001",
                    rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN",
                    customer="Demo-SOC",
                ),
                BenchmarkCohortItem(
                    cohort_id=cohort.id,
                    incident_db_id=i2.id,
                    fortisiem_incident_id="90002",
                    rule_id="PH_RULE_EXCESS_FAILED_LOGON",
                    customer="GDC_NOC",
                ),
            ]
        )
        await db.commit()

        disc = await OrganizationalContextService.discover_proposed_context_for_cohort(
            db,
            cohort_key="AIS_4_2B_TEST_COHORT",
            cmdb_devices=[{"name": "untagged-box", "ip": "192.168.50.5", "organization": "GLOBAL"}],
            persist=False,
        )
        assert len(disc["ambiguous_ownership_quarantined"]) == 1
        by_tenant = {(m["customer"], m["context_type"]): m for m in disc["missing_manual_context_required"]}
        assert ("Demo-SOC", "AUTHORIZED_SCANNER") in by_tenant
        assert ("GDC_NOC", "AUTHORIZED_SCANNER") not in by_tenant
        assert by_tenant[("Demo-SOC", "AUTHORIZED_SCANNER")]["needed_for_incidents"] == ["90001"]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_phase_d_rule_contract_certification_and_cross_subpattern():
    db = await _make_memory_db()
    try:
        # Rule with cross-subpattern join semantics
        rule = Rule(
            rule_id="PH_RULE_EXCESS_DNS_QUERY",
            name="Excessive DNS Queries",
            event_type="PH_RULE_EXCESS_DNS_QUERY",
            pattern_logic=(
                'SubPattern SubA: IF (eventType IN Group@PH_SYS_EVENT_DNS)\n'
                'WHERE COUNT(Matched Events) >= 50 GROUP BY srcIpAddr\n'
                'OPERATOR AND\n'
                'SubPattern SubB: IF (destIpPort = 53)\n'
                'GlobalConstr: SubA.srcIpAddr = SubB.srcIpAddr\n'
                'Time window: 300 seconds'
            ),
            raw_rule_text='<Rule><Name>Excessive DNS Queries</Name></Rule>',
            organization_scope="GLOBAL",
            source_type="AUTHORITATIVE_XML",
            current_version_number=1,
        )
        db.add(rule)
        await db.commit()

        # Verify unresolved Group@ dependency produces structured blockers (never 500s on dict dependency_refs)
        v_blocked = await RuleIntelligenceEngine.verify_contract_technically(
            db, rule=rule, actor_username="verifier", persist=False
        )
        assert v_blocked["technically_verified"] is False
        assert "Group@PH_SYS_EVENT_DNS" in v_blocked["missing_dependencies"]

        # Without unresolved dependencies, cross-subpattern rule passes verification
        rule.pattern_logic = (
            'SubPattern SubA: IF (eventType = "PH_DEV_DNS")\n'
            'WHERE COUNT(Matched Events) >= 50 GROUP BY srcIpAddr\n'
            'OPERATOR AND\n'
            'SubPattern SubB: IF (destIpPort = 53)\n'
            'GlobalConstr: SubA.srcIpAddr = SubB.srcIpAddr\n'
            'Time window: 300 seconds'
        )
        await db.commit()

        sup = classify_rule_support(rule, contract_approval_state="PROVISIONAL", resolved_dependencies={})
        assert sup["executable"] is True

        # Technical verification moves PROVISIONAL -> HUMAN_APPROVAL_PENDING (NEVER auto-certifies)
        v_res = await RuleIntelligenceEngine.verify_contract_technically(
            db, rule=rule, actor_username="verifier", persist=True
        )
        assert v_res["technically_verified"] is True
        assert v_res["approval_state"] == ContractApprovalState.HUMAN_APPROVAL_PENDING.value
        assert is_certified_contract_state(v_res["approval_state"]) is False

        # Explicit human certification transitions to CERTIFIED
        cert_contract, _ = await RuleIntelligenceEngine.save_contract_version(
            db,
            rule=rule,
            overrides={},
            created_by="sec_owner",
            action="CERTIFY",
            reviewer="sec_owner",
            review_notes="Verified and certified against FortiSIEM XML",
        )
        assert cert_contract.approval_state == ContractApprovalState.CERTIFIED
        assert is_certified_contract_state(cert_contract.approval_state) is True

        # Governance recognizes CERTIFIED as approved operational contract
        inc_dns = Incident(
            id="i-dns",
            incident_id="99901",
            title="Excessive DNS Queries",
            event_type="PH_RULE_EXCESS_DNS_QUERY",
            customer="Demo-SOC",
        )
        inc_dns.events = [
            IncidentEvent(
                incident_id=inc_dns.id,
                event_id="ev-dns1",
                attributes={"srcIpAddr": "172.26.1.50", "destIpPort": 53, "eventType": "PH_DEV_DNS"},
            )
        ]
        comp_dns = await UniversalPromptEngine.compose_prompt(
            mode="MODE_B",
            incident=inc_dns,
            rule=rule,
            contract=cert_contract,
            fortisiem_incident_id="99901",
            candidate_profile="AIS42B-CANDIDATE",
        )
        gov_res = VerdictGovernanceEngine.govern(
            package=comp_dns["intelligence_package"],
            llm_response={"verdict": "FALSE_POSITIVE", "confidence": 95},
            enforce_approved_contract=True,
            candidate_profile="AIS42B-CANDIDATE",
        )
        assert "UNAPPROVED_RULE_CONTRACT_FOR_AUTOMATION" not in gov_res.governance_reason_codes
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_phase_e_evidence_completeness_five_states_and_detail_recovery():
    # 1. Retention expired vs not retrieved vs confirmed non-occurrence vs zero observed
    c_ret = EvidenceCompletenessEngine.assess_completeness(
        supplied_events=[],
        retrieval_metadata={"retrieved_event_count": 0, "upstream_retention_expired": True},
    )
    assert any("EVIDENCE_UNAVAILABLE_RETENTION" in l for l in c_ret.limitations)

    c_non = EvidenceCompletenessEngine.assess_completeness(
        supplied_events=[],
        retrieval_metadata={
            "retrieved_event_count": 0,
            "pagination_complete": True,
            "confirmed_non_occurrence": True,
        },
    )
    assert any("CONFIRMED_NON_OCCURRENCE" in n for n in c_non.provenance_notes)

    c_not = EvidenceCompletenessEngine.assess_completeness(
        supplied_events=[],
        retrieval_metadata={},
    )
    assert any("EVIDENCE_NOT_RETRIEVED" in l for l in c_not.limitations)

    # 2. Recover incidentDetail JSON into attribute dict for retention-expired 0-event incidents
    inc_zero = Incident(
        id="i-zero",
        incident_id="18988",
        title="Excessive Denied Firewall Traffic from Outside",
        event_type="PH_RULE_EXCESS_DENY_EXT_COUNTRY",
        customer="Demo-SOC",
        source_ip="45.140.17.12",
        raw_payload={
            "incidentDetail": json.dumps(
                {
                    "incidentSrc": "srcIpAddr:45.140.17.12,srcGeoCountry:Netherlands",
                    "incidentTarget": "destIpAddr:103.50.10.2,destGeoCountry:India",
                    "count": 28,
                }
            )
        },
    )
    inc_zero.events = []
    sanitized, _ = UniversalPromptEngine.extract_sanitized_events_and_summary(inc_zero)
    assert sanitized, "Expected incidentDetail summary record when raw events empty"
    assert sanitized[0]["attribute"].get("srcGeoCountry") == "Netherlands"
    assert sanitized[0]["attribute"].get("destGeoCountry") == "India"


@pytest.mark.asyncio
async def test_phase_f_validator_precision_regressions_and_protections():
    db = await _make_memory_db()
    try:
        # 1. 15570 Operational Health: "normal operational variance" & "remains active" passes FALSE_POSITIVE
        r_eps = Rule(rule_id="PH_RULE_ANOMALY_DECREASING_EPS", name="Decreasing EPS", event_type="PH_RULE_ANOMALY_DECREASING_EPS")
        inc_15570 = Incident(
            id="i-15570",
            incident_id="15570",
            title="Decreasing EPS from Collector",
            event_type="PH_RULE_ANOMALY_DECREASING_EPS",
            customer="Demo-SOC",
        )
        inc_15570.events = [
            IncidentEvent(incident_id=inc_15570.id, event_id="ev-eps1", attributes={"reptDevIpAddr": "172.26.1.5", "eps": "12", "avgEps": "45"})
        ]
        db.add(r_eps)
        await db.commit()
        _, vr_15570 = await _validate_candidate_verdict(
            db,
            incident=inc_15570,
            rule=r_eps,
            proposed_verdict="FALSE_POSITIVE",
            model_output={
                "verdict": "FALSE_POSITIVE",
                "confidence": 82,
                "reason": "The collector remains active and the reduced EPS reflects normal operational variance rather than an ingestion outage.",
                "supporting_claims": [],
            },
        )
        assert vr_15570.final_verdict == "FALSE_POSITIVE"

        # 2. 7515 Account Lockout with OPERATIONAL_ISSUE + TRUE_POSITIVE passes semantics compatibility
        r_lock = Rule(rule_id="PH_RULE_ACCOUNT_LOCKOUT_SYSTEM", name="Account Lockout", event_type="PH_RULE_ACCOUNT_LOCKOUT_SYSTEM")
        inc_7515 = Incident(
            id="i-7515",
            incident_id="7515",
            title="Account Lockout",
            event_type="PH_RULE_ACCOUNT_LOCKOUT_SYSTEM",
            customer="Demo-SOC",
        )
        inc_7515.events = [
            IncidentEvent(incident_id=inc_7515.id, event_id="ev-l1", attributes={"user": "jdoe", "hostName": "dc01", "eventType": "Security_Account_Lockout"})
        ]
        db.add(r_lock)
        await db.commit()
        _, vr_7515 = await _validate_candidate_verdict(
            db,
            incident=inc_7515,
            rule=r_lock,
            proposed_verdict="TRUE_POSITIVE",
            model_output={
                "verdict": "TRUE_POSITIVE",
                "detection_validity": "CONFIRMED",
                "activity_characterization": "OPERATIONAL_ISSUE",
                "confidence": 85,
                "reason": "Account lockout legitimately occurred for user jdoe on dc01.",
                "supporting_claims": [],
            },
        )
        assert vr_7515.final_verdict == "TRUE_POSITIVE"

        # 3. 5119/12609 Bogon DNS/Browsing with non-zero rcvdbyte passes FALSE_POSITIVE under AIS42B-CANDIDATE
        r_bogon = Rule(rule_id="PH_RULE_BOGON_TRAFFIC", name="Traffic to bogon networks", event_type="PH_RULE_BOGON_TRAFFIC")
        inc_12609 = Incident(
            id="i-12609",
            incident_id="12609",
            title="Traffic to bogon networks",
            event_type="PH_RULE_BOGON_TRAFFIC",
            customer="Demo-SOC",
        )
        inc_12609.events = [
            IncidentEvent(
                incident_id=inc_12609.id,
                event_id="ev-bg1",
                attributes={"srcIpAddr": "172.26.4.15", "destIpAddr": "192.0.2.1", "destIpPort": 53, "serviceName": "Browsing", "fwAction": "accept", "sentBytes": 92, "recvBytes": 268},
            )
        ]
        db.add(r_bogon)
        await db.commit()
        _, vr_12609 = await _validate_candidate_verdict(
            db,
            incident=inc_12609,
            rule=r_bogon,
            proposed_verdict="FALSE_POSITIVE",
            model_output={
                "verdict": "FALSE_POSITIVE",
                "confidence": 84,
                "reason": "Internal host DNS lookup on port 53 to 192.0.2.1 returned small DNS/browsing response with zero threat intelligence.",
                "supporting_claims": [],
            },
        )
        assert vr_12609.final_verdict == "FALSE_POSITIVE"

        # 4. 6552 Anomaly Successful Logon without failures/TI rejects TRUE_POSITIVE -> INCONCLUSIVE
        r_succ = Rule(rule_id="PH_RULE_ANOMALY_SUCCESSFUL_LOGON", name="Anomaly Successful Logon", event_type="PH_RULE_ANOMALY_SUCCESSFUL_LOGON")
        inc_6552 = Incident(
            id="i-6552",
            incident_id="6552",
            title="Anomaly Successful Logon",
            event_type="PH_RULE_ANOMALY_SUCCESSFUL_LOGON",
            customer="Demo-SOC",
        )
        inc_6552.events = [
            IncidentEvent(
                incident_id=inc_6552.id,
                event_id="ev-s1",
                attributes={"user": "svc_app", "srcIpAddr": "172.26.2.10", "destIpAddr": "172.26.2.20", "eventType": "Win-Security-4624"},
            )
        ]
        db.add(r_succ)
        await db.commit()
        _, vr_6552 = await _validate_candidate_verdict(
            db,
            incident=inc_6552,
            rule=r_succ,
            proposed_verdict="TRUE_POSITIVE",
            model_output={
                "verdict": "TRUE_POSITIVE",
                "confidence": 78,
                "reason": "User logged in unusually.",
                "supporting_claims": [],
            },
        )
        assert vr_6552.final_verdict == "REQUIRES_ATTENTION"
        assert vr_6552.validation_status in ("REJECTED", "INSUFFICIENT_EVIDENCE")

        # 5. 10723 Single non-restricted port zero-byte outbound denied TP without TI -> rejected (REQUIRES_ATTENTION)
        r_deny = Rule(rule_id="PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT", name="Anomaly Denied Outbound Port", event_type="PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT")
        inc_10723 = Incident(
            id="i-10723",
            incident_id="10723",
            title="Outbound Denied Port 5228",
            event_type="PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT",
            customer="Demo-SOC",
        )
        inc_10723.events = [
            IncidentEvent(
                incident_id=inc_10723.id,
                event_id="ev-d1",
                attributes={"srcIpAddr": "172.26.3.20", "destIpAddr": "142.250.193.188", "destIpPort": 5228, "fwAction": "deny", "sentBytes": 0, "recvBytes": 0},
            )
        ]
        db.add(r_deny)
        await db.commit()
        _, vr_10723 = await _validate_candidate_verdict(
            db,
            incident=inc_10723,
            rule=r_deny,
            proposed_verdict="TRUE_POSITIVE",
            model_output={
                "verdict": "TRUE_POSITIVE",
                "confidence": 80,
                "reason": "Firewall denied outbound port 5228 connection.",
                "supporting_claims": [],
            },
        )
        assert vr_10723.final_verdict == "REQUIRES_ATTENTION"
        assert vr_10723.validation_status in ("REJECTED", "INSUFFICIENT_EVIDENCE")

        # 6. 11068 / 15482 Collector Delay prompt protection: no blanket FALSE_POSITIVE shortcut in AIS42B-CANDIDATE
        r_delay = Rule(rule_id="PH_DEV_MON_LOG_DEVICE_DELAY_HIGH", name="Log Device Delay High", event_type="PH_DEV_MON_LOG_DEVICE_DELAY_HIGH")
        inc_15482 = Incident(
            id="i-15482",
            incident_id="15482",
            title="Log Device Delay High",
            event_type="PH_DEV_MON_LOG_DEVICE_DELAY_HIGH",
            customer="GDC_NOC",
        )
        inc_15482.events = [
            IncidentEvent(
                incident_id=inc_15482.id,
                event_id="ev-del1",
                attributes={"hostName": "fw-01", "eventParsedOk": "1"},
            )
        ]
        db.add(r_delay)
        await db.commit()
        comp_15482, vr_15482 = await _validate_candidate_verdict(
            db,
            incident=inc_15482,
            rule=r_delay,
            proposed_verdict="TRUE_POSITIVE",
            model_output={
                "verdict": "TRUE_POSITIVE",
                "confidence": 80,
                "reason": "Collector logging delay threshold breached on fw-01.",
                "supporting_claims": [],
            },
        )
        assert "automatically classify as false_positive" not in comp_15482["sys_prompt"].lower()
        assert vr_15482.final_verdict == "TRUE_POSITIVE"

        # 7. 4470 Heavy TCP Scan browsing profile validates FALSE_POSITIVE cleanly
        r_scan = Rule(rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN", name="Heavy TCP Scan", event_type="PH_RULE_HEAVY_TCP_HOST_SCAN")
        inc_4470 = Incident(
            id="i-4470",
            incident_id="4470",
            title="Heavy TCP Port Scan",
            event_type="PH_RULE_HEAVY_TCP_HOST_SCAN",
            customer="GDC_NOC",
        )
        inc_4470.events = [
            IncidentEvent(
                incident_id=inc_4470.id,
                event_id=f"ev-web{i}",
                attributes={
                    "srcIpAddr": "172.25.25.10",
                    "destIpAddr": f"104.16.1.{i}",
                    "destIpPort": 443 if i < 9 else 80,
                    "serviceName": "HTTPS",
                    "fwAction": "accept",
                    "sentBytes": 512,
                    "recvBytes": 1280,
                },
            )
            for i in range(10)
        ]
        db.add(r_scan)
        await db.commit()
        _, vr_4470 = await _validate_candidate_verdict(
            db,
            incident=inc_4470,
            rule=r_scan,
            proposed_verdict="FALSE_POSITIVE",
            model_output={
                "verdict": "FALSE_POSITIVE",
                "confidence": 88,
                "reason": "All 10 connections target web ports 443/80 with accepted bidirectional HTTPS traffic and zero restricted ports.",
                "supporting_claims": [],
            },
        )
        assert vr_4470.final_verdict == "FALSE_POSITIVE"

        # 8. 8531 Bogon zero-byte timeout TP without TI -> rejected (REQUIRES_ATTENTION)
        inc_8531 = Incident(
            id="i-8531",
            incident_id="8531",
            title="Traffic to bogon networks",
            event_type="PH_RULE_BOGON_TRAFFIC",
            customer="Demo-SOC",
        )
        inc_8531.events = [
            IncidentEvent(
                incident_id=inc_8531.id,
                event_id="ev-8531-1",
                attributes={"srcIpAddr": "172.26.27.50", "destIpAddr": "192.0.2.50", "destIpPort": 8000, "fwAction": "timeout", "sentBytes": 0, "recvBytes": 0},
            )
        ]
        _, vr_8531 = await _validate_candidate_verdict(
            db,
            incident=inc_8531,
            rule=r_bogon,
            proposed_verdict="TRUE_POSITIVE",
            model_output={
                "verdict": "TRUE_POSITIVE",
                "confidence": 80,
                "reason": "Traffic to bogon IP 192.0.2.50 timed out with zero received bytes.",
                "supporting_claims": [],
            },
        )
        assert vr_8531.final_verdict == "REQUIRES_ATTENTION"
        assert vr_8531.validation_status == "REJECTED"

        # 9. 21614 Decreasing EPS with active non-zero EPS & PHL_INFO -> rejects TRUE_POSITIVE
        inc_21614 = Incident(
            id="i-21614",
            incident_id="21614",
            title="Decreasing EPS from Host",
            event_type="PH_RULE_ANOMALY_DECREASING_EPS",
            customer="GDC_NOC",
        )
        inc_21614.events = [
            IncidentEvent(
                incident_id=inc_21614.id,
                event_id="ev-21614-1",
                attributes={"reptDevIpAddr": "45.64.199.219", "eventsPerSec": "6.96", "eventSeverity": "PHL_INFO"},
            )
        ]
        _, vr_21614 = await _validate_candidate_verdict(
            db,
            incident=inc_21614,
            rule=r_eps,
            proposed_verdict="TRUE_POSITIVE",
            model_output={
                "verdict": "TRUE_POSITIVE",
                "confidence": 80,
                "reason": "EPS decreased on host 45.64.199.219.",
                "supporting_claims": [],
            },
        )
        assert vr_21614.final_verdict == "REQUIRES_ATTENTION"
        assert vr_21614.validation_status == "REJECTED"

        # 10. 13445 Internal-to-internal port 7680 denied zero-byte -> prompt keeps internal FP rule
        inc_13445 = Incident(
            id="i-13445",
            incident_id="13445",
            title="Outbound Denied Port 7680",
            event_type="PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT",
            customer="Demo-SOC",
        )
        inc_13445.events = [
            IncidentEvent(
                incident_id=inc_13445.id,
                event_id="ev-13445-1",
                attributes={"srcIpAddr": "172.26.27.10", "destIpAddr": "172.26.27.20", "destIpPort": 7680, "fwAction": "deny", "sentBytes": 0, "recvBytes": 0},
            )
        ]
        comp_13445, vr_13445 = await _validate_candidate_verdict(
            db,
            incident=inc_13445,
            rule=r_deny,
            proposed_verdict="FALSE_POSITIVE",
            model_output={
                "verdict": "FALSE_POSITIVE",
                "confidence": 85,
                "reason": "Traffic is strictly internal-to-internal on port 7680 with zero bytes sent or received and denied by policy.",
                "supporting_claims": [],
            },
        )
        assert vr_13445.final_verdict == "FALSE_POSITIVE"
        assert "7680" in comp_13445["sys_prompt"]
    finally:
        await db.close()
