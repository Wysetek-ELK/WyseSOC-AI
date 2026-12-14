"""
AIS 4.2h Targeted Regression & Verification Tests:
- Workstream A: Priority Certification Queue (P0), active-filter eligible selection, hash verification
- Workstream B: Assisted Authorization Review Queue (epistemic distinction, overlap detection, impact sorting)
- Workstream C: FortiSIEM API Capability Diagnostics root-cause classification
- Workstream E: Negation-aware narrative high-risk claim check, DATA_TRANSFER multi-session byte variance,
  and domestic non-restricted denied noise (<= 14 ports)
- Workstream F: Manual Action Center 5-bucket workflow classification & completion criteria
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import Base
from app.models.ais32_intelligence import OrganizationalContextRecord
from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
from app.models.incident import Incident
from app.models.rule import Rule
from app.services.deterministic_evidence_engine import DeterministicEvidenceNormalizer, DeterministicMathEngine
from app.services.evidence_sufficiency_engine import EvidenceSufficiencyEngine
from app.services.fortisiem_service import FortiSIEMService
from app.services.manual_action_center_service import ManualActionCenterService
from app.services.organizational_context_service import OrganizationalContextService
from app.services.rule_contract_intelligence_service import RuleContractIntelligenceService
from app.services.verdict_governance_engine import _HIGH_RISK_CLAIM_PATTERNS, _is_negated_narrative_match


async def _make_db() -> AsyncSession:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return sess()


def _admin() -> SimpleNamespace:
    return SimpleNamespace(
        id="admin-42h",
        username="admin_42h",
        role="ADMIN",
        customer=None,
        organization_scope=None,
    )


@pytest.mark.asyncio
async def test_priority_certification_queue_and_active_filter_eligible_selection():
    db = await _make_db()
    try:
        r_elig = Rule(
            rule_id="PH_RULE_TEST_FW_DENY_42H",
            name="Firewall High Deny Burst 42H",
            event_type="PH_RULE_TEST_FW_DENY_42H",
            severity="MEDIUM",
            status="ENABLED",
            source_type="AUTHORITATIVE_XML",
            current_version_number=1,
            pattern_logic="IF Event Type IN (PH_DEV_MON_NET_FW_DENY) AND Action = DENY WHERE COUNT(DISTINCT Destination Port) >= 10 GROUP BY Source IP Time window: in any 5 minute time window",
            raw_rule_text="IF Event Type IN (PH_DEV_MON_NET_FW_DENY) AND Action = DENY WHERE COUNT(DISTINCT Destination Port) >= 10 GROUP BY Source IP Time window: in any 5 minute time window",
            organization_scope="GLOBAL",
        )
        r_stat = Rule(
            rule_id="PH_RULE_TEST_FW_DENY_STAT_42H",
            name="Firewall Traffic Spike Statistical Baseline",
            event_type="PH_RULE_TEST_FW_DENY_STAT_42H",
            severity="MEDIUM",
            status="ENABLED",
            source_type="AUTHORITATIVE_XML",
            current_version_number=1,
            pattern_logic="IF Event Type IN (PH_DEV_MON_NET_FW_DENY) AND Action = DENY WHERE SUM(Sent Bytes) > 3 * STAT_AVG(Sent Bytes:101) GROUP BY Source IP Time window: in any 10 minute time window",
            raw_rule_text="IF Event Type IN (PH_DEV_MON_NET_FW_DENY) AND Action = DENY WHERE SUM(Sent Bytes) > 3 * STAT_AVG(Sent Bytes:101) GROUP BY Source IP Time window: in any 10 minute time window",
            organization_scope="GLOBAL",
        )
        r_blk = Rule(
            rule_id="PH_RULE_42H_P0_BLK",
            name="P0 Blocked Missing Dep",
            event_type="PH_RULE_42H_P0_BLK",
            severity="HIGH",
            status="ENABLED",
            source_type="AUTHORITATIVE_XML",
            current_version_number=1,
            pattern_logic="IF Event Type IN (Group@PH_SYS_EVENT_MISSING_42H) WHERE COUNT(*) >= 5 GROUP BY Source IP",
            raw_rule_text="IF Event Type IN (Group@PH_SYS_EVENT_MISSING_42H) WHERE COUNT(*) >= 5 GROUP BY Source IP",
            organization_scope="GLOBAL",
        )
        db.add_all([r_elig, r_stat, r_blk])
        await db.flush()
        cohort = BenchmarkCohort(cohort_key="AIS_4_1_DEV20", name="Dev20", description="Dev20 P0 cohort")
        db.add(cohort)
        await db.flush()
        for idx, r in enumerate((r_elig, r_stat, r_blk)):
            db.add(BenchmarkCohortItem(cohort_id=cohort.id, fortisiem_incident_id=f"4200{idx}", rule_id=r.rule_id))
            db.add(
                Incident(
                    incident_id=f"4200{idx}",
                    title=f"Inc {idx}",
                    event_type=r.rule_id,
                    customer="Demo-SOC",
                    rule_id=r.id,
                )
            )
        await db.commit()

        await RuleContractIntelligenceService.reconcile_all_rule_contracts(db, actor_username="admin_42h")
        pq = await RuleContractIntelligenceService.get_priority_certification_queue(
            db, current_user=_admin(), priority_tier="P0"
        )
        assert pq["counts"]["batch_eligible"] == 1
        assert pq["counts"]["individual_review_required"] == 1
        assert pq["counts"]["blocked"] == 1
        assert pq["batch_eligible"][0]["fortisiem_rule_id"] == "PH_RULE_TEST_FW_DENY_42H"
        assert pq["individual_review_required"][0]["fortisiem_rule_id"] == "PH_RULE_TEST_FW_DENY_STAT_42H"
        assert pq["blocked"][0]["fortisiem_rule_id"] == "PH_RULE_42H_P0_BLK"

        sel = await RuleContractIntelligenceService.get_eligible_selection_for_filter(
            db, current_user=_admin(), priority_tier="P0", status_filter="PENDING_ACTION"
        )
        assert sel["total_eligible"] == 1
        assert sel["rule_ids"] == ["PH_RULE_TEST_FW_DENY_42H"]
        assert "PH_RULE_TEST_FW_DENY_42H" in sel["contract_hashes"]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_org_review_queue_overlap_detection_and_manual_action_buckets():
    db = await _make_db()
    try:
        db.add_all([
            OrganizationalContextRecord(
                id=str(uuid.uuid4()),
                customer="Demo-SOC",
                context_type="SECURITY_POLICY",
                context_value="Permit 443",
                match_pattern="10.0.0.5 -> 1.1.1.1:443",
                dedup_hash="dup-hash-1",
                approval_status="PENDING",
                verification_status="PROPOSED",
                source_system="FIREWALL_POLICY_INFERENCE",
                metadata_json={"observed_incident_ids": ["101", "102"]},
            ),
            OrganizationalContextRecord(
                id=str(uuid.uuid4()),
                customer="Demo-SOC",
                context_type="AUTHORIZED_SCANNER",
                context_value="Scanner Override",
                match_pattern="10.0.0.5 -> 1.1.1.1:443",
                dedup_hash="dup-hash-2",
                approval_status="PENDING",
                verification_status="PROPOSED",
                source_system="AUTO_DISCOVERY_PROPOSAL",
                metadata_json={"observed_incident_ids": ["101"]},
            ),
        ])
        await db.commit()

        q = await OrganizationalContextService.build_authorization_review_queue(db)
        assert q["total"] == 2
        assert q["overlap_count"] >= 1
        assert all(item["overlap_warnings"] for item in q["items"])
        assert q["items"][0]["incident_impact_count"] >= q["items"][1]["incident_impact_count"]
        assert "epistemic_distinction_note" in q["items"][0]["evidence_preview"]

        await ManualActionCenterService.reconcile_actions(db, actor_username="admin_42h", persist=True)
        ma = await ManualActionCenterService.list_actions(db, current_user=_admin(), status_filter="OPEN")
        assert "by_workflow_bucket" in ma["summary"]
        assert all("workflow_bucket" in it and "completion_criteria" in it for it in ma["items"])
    finally:
        await db.close()


def test_fortisiem_capability_classification_and_negation_and_byte_variance():
    # 1. FortiSIEM root cause distinction (not every error is permission failure)
    assert FortiSIEMService._classify_capability_probe(404, "Not Found")[0] == "INVALID_ENDPOINT"
    assert FortiSIEMService._classify_capability_probe(406, "Not Acceptable")[0] == "INVALID_QUERY_OR_FORMAT"
    assert FortiSIEMService._classify_capability_probe(400, "Bad Request")[0] == "INVALID_QUERY_OR_FORMAT"
    assert FortiSIEMService._classify_capability_probe(403, "Forbidden")[0] == "INSUFFICIENT_PERMISSION"
    assert FortiSIEMService._classify_capability_probe(401, "Unauthorized")[0] == "AUTH_FAILURE"
    assert FortiSIEMService._classify_capability_probe(200, "[]", parsed_count=0)[0] == "GENUINE_EMPTY_TELEMETRY"

    # 2. Negation-aware narrative match (AIS 4.2g #5597, #5596, #10723 pattern)
    mal_pat = next(pat for name, pat, _ in _HIGH_RISK_CLAIM_PATTERNS if name == "malicious_reputation")
    assert _is_negated_narrative_match(
        "Outbound traffic was blocked by IPS, but no confirmed malicious TI or internal compromise evidence exists.",
        mal_pat,
    ) is True
    assert _is_negated_narrative_match(
        "Outbound traffic connected to a confirmed malicious IP in threat intelligence.",
        mal_pat,
    ) is False

    # 3. DATA_TRANSFER multi-session byte variance does NOT mark telemetry CONTRADICTORY
    fake_norm = SimpleNamespace(
        evidence_by_field={
            "network.source_ip": [SimpleNamespace(observed_value="172.25.27.91")],
            "network.destination_ip": [SimpleNamespace(observed_value="172.40.20.151")],
            "network.bytes_out": [
                SimpleNamespace(observed_value="512"),
                SimpleNamespace(observed_value="2000000000"),
            ],
        }
    )
    fake_pkg = SimpleNamespace(
        verified_technical_facts=[],
        material_unknowns=[],
        correlation_execution=SimpleNamespace(deterministic_summary={"multi_event_distribution_summary": {}}),
    )
    suff = EvidenceSufficiencyEngine.assess_pre_llm_sufficiency(
        archetype="DATA_TRANSFER",
        rule_id="PH_RULE_LARGE_OUTBOUND_XFER",
        rule_name="Large Outbound Transfer",
        norm_result=fake_norm,
        intel_package=fake_pkg,
        org_context={"context_status": "UNKNOWN", "matched_records": []},
    )
    assert suff.contradictory_evidence == []

    # 4. Domestic denied non-restricted traffic (12 ports, 0 bytes) classified as DOMESTIC_INFRA_DENIED_NOISE
    raw_events = [
        {
            "event_id": f"ev-{i}",
            "event_type": "FortiGate-traffic-denied",
            "raw_log": f'srcip=202.131.120.5 dstip=45.64.199.13 dstport={2000 + i} action="deny" srccountry="India" dstcountry="India" sentbyte=0 rcvdbyte=0',
        }
        for i in range(12)
    ]
    norm_events, _, _ = DeterministicEvidenceNormalizer.normalize_events(
        incident_id="14",
        raw_events=raw_events,
    )
    det, _ = DeterministicMathEngine.compute_multi_event_distribution_summary(
        events=norm_events,
        incident_metadata={"incidentCount": 3915},
    )
    assert det["perimeter_probe_profile"] == "DOMESTIC_INFRA_DENIED_NOISE"


@pytest.mark.asyncio
async def test_preserved_snapshot_reuse_when_local_db_events_empty():
    from app.services.agents.agent_investigate import AgentInvestigate, EvidencePreservationService
    from app.services.agents.agent_understand import AgentUnderstand
    from app.services.agents.agent_verify import AgentVerify
    from app.schemas.four_agent import EvidenceAvailabilityClass
    from app.services.rule_intelligence_engine import RuleIntelligenceEngine

    db = await _make_db()
    try:
        rule = Rule(
            rule_id="PH_RULE_TEST_FW_DENY_SNAP",
            name="Firewall High Deny Burst Snap",
            event_type="PH_RULE_TEST_FW_DENY_SNAP",
            severity="MEDIUM",
            status="ENABLED",
            source_type="AUTHORITATIVE_XML",
            current_version_number=1,
            pattern_logic="IF Event Type IN (PH_DEV_MON_NET_FW_DENY) AND Action = DENY WHERE COUNT(*) >= 5 GROUP BY Source IP Time window: in any 5 minute time window",
            raw_rule_text="IF Event Type IN (PH_DEV_MON_NET_FW_DENY) AND Action = DENY WHERE COUNT(*) >= 5 GROUP BY Source IP Time window: in any 5 minute time window",
            organization_scope="GLOBAL",
        )
        db.add(rule)
        await db.flush()
        inc = Incident(
            incident_id="995540",
            title="Firewall Deny Test",
            event_type=rule.rule_id,
            customer="Demo-SOC",
            rule_id=rule.id,
        )
        db.add(inc)
        await db.flush()
        recovered = [
            {
                "eventId": f"ev-{i}",
                "eventType": "FortiGate-traffic-denied",
                "receiveTime": 1796365695000 + i * 1000,
                "rawMessage": f'srcip=10.1.1.5 dstip=8.8.8.8 dstport={2000 + i} action="deny"',
                "attribute": {"srcIpAddr": "10.1.1.5", "destIpAddr": "8.8.8.8", "destIpPort": str(2000 + i), "action": "deny", "sentBytes": "0", "recvBytes": "0"},
            }
            for i in range(6)
        ]
        await EvidencePreservationService.preserve_incident_evidence(
            db,
            incident=inc,
            rule=rule,
            raw_events=recovered,
            availability_status=EvidenceAvailabilityClass.EVIDENCE_PRESENT,
            genuine_event_count=6,
            commit=True,
        )
        reqs = await AgentUnderstand.run(db, incident=inc, rule=rule, candidate_profile="AIS42H-CANDIDATE")
        bundle = await AgentInvestigate.run(db, incident=inc, rule=rule, requirements=reqs, allow_live_siem_query=False)
        assert bundle.evidence_availability_class == EvidenceAvailabilityClass.EVIDENCE_PRESENT
        assert len(bundle.raw_events) == 6
        assert "evidence_preservation_store_cache" in bundle.tools_invoked

        dyn_contract, _ = await RuleIntelligenceEngine.get_or_build_contract_for_rule(db, rule)
        vctx = AgentVerify.run(incident=inc, rule=rule, contract=dyn_contract, requirements=reqs, bundle=bundle, allow_reinvestigation_request=False)
        pop_comp = vctx.intelligence_package_dict.get("population_completeness") or {}
        assert int(pop_comp.get("supplied_raw_event_count") or 0) == 6
        norm_ev_list = vctx.intelligence_package_dict.get("normalized_evidence") or []
        assert len(norm_ev_list) == 6
        assert any(r.get("destination_port") == 2000 for r in norm_ev_list)
    finally:
        await db.close()


def test_deterministic_high_risk_web_and_sample_cap_facts():
    ev_list = [
        {
            "event_id": f"w-{i}",
            "event_type": "FortiGate-web-ftgd-cat-blk",
            "raw_log": f'srcip=172.25.28.36 dstip=142.251.156.7 dstport=443 action="blocked" catdesc="{"Proxy Avoidance" if i == 0 else "Advertising"}" sentbyte=100 rcvdbyte=0',
        }
        for i in range(100)
    ]
    norm_events, _, _ = DeterministicEvidenceNormalizer.normalize_events(incident_id="14259", raw_events=ev_list)
    det, facts = DeterministicMathEngine.compute_multi_event_distribution_summary(
        events=norm_events,
        incident_metadata={"incidentCount": 578},
    )
    assert "Proxy Avoidance" in (det.get("high_risk_web_categories") or {})
    assert det.get("sample_cap_threshold_met") is True
    fact_ids = {f.fact_id for f in facts}
    assert "FACT-HIGH-RISK-WEB-CATEGORIES" in fact_ids
    assert "FACT-DIST-SAMPLE-CAP-TRIGGER" in fact_ids


def test_validator_web_filter_tp_and_dropped_ips_no_nameerror():
    from app.services.evidence_preflight_validator import EvidencePreflightValidator
    from app.services.model_claim_extractor import ModelClaimExtractor
    from app.services.modular_verdict_validator import ModularVerdictValidator
    from app.services.rule_intelligence_engine import RuleIntelligenceEngine
    from app.services.universal_prompt_engine import UniversalPromptEngine

    rule = Rule(
        rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        name="Website access policy violation: Same Source Same Dest",
        event_type="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        severity="MEDIUM",
        status="ENABLED",
        source_type="AUTHORITATIVE_XML",
        current_version_number=1,
        pattern_logic="IF Event Type = FortiGate-web-ftgd-cat-blk WHERE COUNT(*) >= 5 GROUP BY Source IP Time window: in any 5 minute time window",
        raw_rule_text="IF Event Type = FortiGate-web-ftgd-cat-blk WHERE COUNT(*) >= 5 GROUP BY Source IP Time window: in any 5 minute time window",
        organization_scope="GLOBAL",
    )
    inc = Incident(
        incident_id="9916135",
        title="Website access policy violation",
        event_type=rule.rule_id,
        customer="GDC_NOC",
        raw_payload={"incidentId": "9916135", "eventType": rule.rule_id},
    )
    ev_list = [
        {
            "event_id": f"wf-{i}",
            "event_type": "FortiGate-web-ftgd-cat-blk",
            "raw_log": 'srcip=172.25.28.36 dstip=142.251.156.7 dstport=443 action="blocked" catdesc="Advertising" sentbyte=100 rcvdbyte=0',
        }
        for i in range(6)
    ]
    norm_res, _, _ = UniversalPromptEngine.prepare_canonical_incident(
        incident=inc, rule=rule, fortisiem_incident_id="9916135", raw_events_override=ev_list
    )
    norm_events, _, _ = DeterministicEvidenceNormalizer.normalize_events(incident_id="9916135", raw_events=ev_list)
    _, facts = DeterministicMathEngine.compute_multi_event_distribution_summary(events=norm_events, incident_metadata={})
    dyn_contract = RuleIntelligenceEngine.build_dynamic_contract(rule=rule)
    leg_contract = RuleIntelligenceEngine.to_legacy_evidence_contract(dyn_contract, force_approved_for_eval=True)
    preflight = EvidencePreflightValidator.validate_preflight("9916135", leg_contract, norm_res, allow_simulation=True)
    act_ev_id = next(r.evidence_id for r in norm_res.records if r.source_field == "security.action")
    mo = {
        "verdict": "TRUE_POSITIVE",
        "confidence": 80,
        "detection_validity": "CONFIRMED",
        "activity_characterization": "SUSPICIOUS",
        "operational_impact": "NOT_DETECTED",
        "authorization_status": "UNKNOWN",
        "reason": "Blocked advertising access without authorization.",
        "supporting_claims": [{"field": "security.action", "asserted_value": "blocked", "evidence_ids": [act_ev_id]}],
    }
    cg = ModelClaimExtractor.extract_and_ground_claims("9916135", mo, norm_res, candidate_grounding=True, deterministic_facts=facts)
    vr = ModularVerdictValidator.validate(
        incident_id="9916135",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=80.0,
        preflight=preflight,
        claim_grounding=cg,
        normalization_result=norm_res,
        legacy_contract=leg_contract,
        dynamic_contract=dyn_contract,
        org_context={"context_status": "UNKNOWN", "matched_records": []},
        model_output=mo,
        candidate_profile="AIS42H-CANDIDATE",
        deterministic_facts=facts,
    )
    assert vr.final_verdict == "REQUIRES_ATTENTION"
    assert vr.failed_check == "WEB_FILTER_BENIGN_BLOCKED_CHECK"
