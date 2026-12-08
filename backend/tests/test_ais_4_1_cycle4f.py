"""
AIS 4.1 Cycle 4f Unit & Operational Governance Verification Tests:
1. CONFIGURATION_MONITORING calibration (AIS41-C4F-CANDIDATE):
   - Informational external-resource object edit without APPROVED_CONFIG_CHANGE fails closed
     to REQUIRES_ATTENTION (CHANGE_AUTHORIZATION_CHECK) instead of falsely asserting TRUE_POSITIVE.
   - Core enforcement control disablement (firewall.policy / system.admin / antivirus) remains eligible for TP.
2. IndependentClaimVerifier NARR-BLOCKED-FALLACY precision:
   - Factual "No threat intel matches" alongside blocked traffic is NOT flagged as NARR-BLOCKED-FALLACY.
   - Genuine "blocked therefore no threat / proves benign" fallacy IS still flagged.
3. ModelClaimExtractor numeric+unit matching ("0 bytes" == "0" for bytes/count fields).
4. Phase E Historical Replay vs Live Operational Incident Governance Separation:
   - Historical replay (inc_ts < import_timestamp or incomplete trigger population) remains ANALYST_REVIEW.
   - Live operational incident (inc_ts >= import_timestamp, resolved deps, satisfied correlation,
     and eligible policy/context) produces ACCEPT / PUBLISHED definitive verdict via shared pipeline
     with ZERO runtime dependency on Human Ground Truth.
"""

from __future__ import annotations

import os
import sys
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.database import Base  # noqa: E402
from app.models.incident import Incident, IncidentEvent  # noqa: E402
from app.models.prompt import PromptVersion, RulePrompt  # noqa: E402
from app.models.rule import Rule  # noqa: E402
from app.models.rule_versioning import IncidentRuleMapping, RuleVersion  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.intelligence_package import GovernanceAction, GovernedClassification  # noqa: E402
from app.services.evidence_contract_service import EvidenceContractService  # noqa: E402
from app.services.evidence_normalization_service import EvidenceNormalizationService  # noqa: E402
from app.services.evidence_preflight_validator import EvidencePreflightValidator  # noqa: E402
from app.services.intelligence_package_builder import IntelligencePackageBuilder  # noqa: E402
from app.services.model_claim_extractor import ModelClaimExtractor, compare_evidence_values  # noqa: E402
from app.services.modular_verdict_validator import ModularVerdictValidator  # noqa: E402
from app.services.rule_intelligence_engine import RuleIntelligenceEngine  # noqa: E402
from app.services.universal_prompt_engine import (  # noqa: E402
    PROMPT_ENGINE_VERSION_C4F,
    UniversalPromptEngine,
)
from app.services.verdict_governance_engine import (  # noqa: E402
    IndependentClaimVerifier,
    VerdictGovernanceEngine,
)
from app.services.verdict_pipeline import run_shared_verdict_pipeline  # noqa: E402
from app.utils.datetime_utils import utc_now  # noqa: E402


def _make_incident(fid: str, rule_id: str, rule_name: str, events_data: list, customer: str = "Demo-SOC"):
    inc = Incident(
        incident_id=fid,
        title=rule_name,
        severity="MEDIUM",
        customer=customer,
        event_type=rule_id,
        raw_payload={"incidentId": fid, "rawEvents": events_data},
    )
    inc.events = [
        IncidentEvent(
            event_id=e.get("event_id", f"E-{idx}"),
            event_type=e.get("event_type", "FortiGate-event"),
            raw_log=e.get("raw_log", ""),
            attributes=e.get("attributes", {}),
        )
        for idx, e in enumerate(events_data, start=1)
    ]
    rule = Rule(
        rule_id=rule_id,
        name=rule_name,
        event_type=rule_id,
        severity="MEDIUM",
        description=rule_name,
        pattern_logic='IF eventType = "FortiGate-event" WHERE COUNT(*)>=1 GROUP BY srcIpAddr Time window: 300s',
    )
    return inc, rule


@pytest.mark.asyncio
async def test_cycle4f_config_monitoring_abstains_without_approval_and_allows_core_tampering():
    inc_ext, rule_cfg = _make_incident(
        fid="11990",
        rule_id="PH_RULE_FGT_Config_Change",
        rule_name="FortiGate: Config Change Detected",
        events_data=[
            {
                "event_id": "3211488746824329077",
                "event_type": "FortiGate-event-config-objattr",
                "attributes": {
                    "user": "rohitp",
                    "ui": "GUI(172.26.27.51)",
                    "action": "Edit",
                    "cfgpath": "system.external-resource",
                    "cfgobj": "Test",
                    "cfgattr": "status[enable->disable]",
                    "level": "information",
                },
            }
        ],
    )
    leg = EvidenceContractService.get_contract_for_rule(rule_cfg)
    dyn = RuleIntelligenceEngine.build_dynamic_contract(rule=rule_cfg)
    norm = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_ext, events=inc_ext.events)
    pf = EvidencePreflightValidator.validate_preflight("11990", leg, norm, allow_simulation=True)
    gr = ModelClaimExtractor.extract_and_ground_claims(
        "11990",
        {
            "supporting_claims": [
                {
                    "field": "config.change_attribute",
                    "asserted_value": "status[enable->disable]",
                    "claim_text": "Disabled system.external-resource Test",
                    "evidence_ids": [norm.evidence_by_field["config.change_attribute"][0].evidence_id],
                }
            ]
        },
        norm,
        candidate_grounding=True,
    )

    # Under AIS41-C4F-CANDIDATE, unverified GUI edit of system.external-resource Test must NOT become TRUE_POSITIVE
    v_c4f = ModularVerdictValidator.validate(
        incident_id="11990",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=85.0,
        preflight=pf,
        claim_grounding=gr,
        normalization_result=norm,
        legacy_contract=leg,
        dynamic_contract=dyn,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False},
        model_output={
            "activity_characterization": "SUSPICIOUS",
            "detection_validity": "CONFIRMED",
            "authorization_status": "UNKNOWN",
            "operational_impact": "POSSIBLE",
            "reason": "Configuration change disabling system.external-resource Test lacks approved change ticket.",
        },
        candidate_profile="AIS41-C4F-CANDIDATE",
    )
    assert v_c4f.final_verdict == "REQUIRES_ATTENTION"
    assert v_c4f.failed_check == "CHANGE_AUTHORIZATION_CHECK"

    # Prompt composition under AIS41-C4F-CANDIDATE emits C4F version tag & calibrated guidance
    composed = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc_ext,
        rule=rule_cfg,
        contract=dyn,
        org_context={"context_status": "UNKNOWN", "matched_records": [], "authorizes_activity": False},
        fortisiem_incident_id="11990",
        candidate_profile="AIS41-C4F-CANDIDATE",
    )
    assert composed["prompt_version"] == f"AIS41_C4F_TRUSTWORTHY_{PROMPT_ENGINE_VERSION_C4F}"
    assert "system.external-resource" in composed["sys_prompt"]
    assert "MUST be `REQUIRES_ATTENTION`" in composed["sys_prompt"]

    # Core enforcement control disablement (firewall.policy) still permits TRUE_POSITIVE
    inc_fw, _ = _make_incident(
        fid="11999",
        rule_id="PH_RULE_FGT_Config_Change",
        rule_name="FortiGate: Config Change Detected",
        events_data=[
            {
                "event_id": "99990001",
                "event_type": "FortiGate-event-config-objattr",
                "attributes": {
                    "user": "unknown_ext",
                    "action": "Edit",
                    "cfgpath": "firewall.policy",
                    "cfgobj": "Perimeter-Block",
                    "cfgattr": "status[enable->disable]",
                },
            }
        ],
    )
    norm_fw = EvidenceNormalizationService.normalize_incident_evidence(incident=inc_fw, events=inc_fw.events)
    pf_fw = EvidencePreflightValidator.validate_preflight("11999", leg, norm_fw, allow_simulation=True)
    gr_fw = ModelClaimExtractor.extract_and_ground_claims(
        "11999",
        {
            "supporting_claims": [
                {
                    "field": "config.change_attribute",
                    "asserted_value": "status[enable->disable]",
                    "claim_text": "Disabled firewall.policy Perimeter-Block",
                    "evidence_ids": [norm_fw.evidence_by_field["config.change_attribute"][0].evidence_id],
                }
            ]
        },
        norm_fw,
        candidate_grounding=True,
    )
    v_fw = ModularVerdictValidator.validate(
        incident_id="11999",
        proposed_verdict="TRUE_POSITIVE",
        raw_model_confidence=90.0,
        preflight=pf_fw,
        claim_grounding=gr_fw,
        normalization_result=norm_fw,
        legacy_contract=leg,
        dynamic_contract=dyn,
        org_context={"context_status": "UNKNOWN", "authorizes_activity": False},
        model_output={
            "activity_characterization": "SUSPICIOUS",
            "detection_validity": "CONFIRMED",
            "authorization_status": "UNKNOWN",
            "operational_impact": "POSSIBLE",
            "reason": "Critical firewall.policy rule was disabled without approved change ticket.",
        },
        candidate_profile="AIS41-C4F-CANDIDATE",
    )
    assert v_fw.final_verdict == "TRUE_POSITIVE"


def test_cycle4f_narr_blocked_fallacy_precision_and_numeric_unit_matching():
    inc_web, rule_web = _make_incident(
        fid="22284",
        rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        rule_name="Web Policy Violation",
        events_data=[
            {
                "event_id": "E1",
                "event_type": "FortiGate-webfilter-blocked",
                "attributes": {
                    "srcip": "172.25.25.10",
                    "dstip": "142.250.190.46",
                    "action": "blocked",
                    "catdesc": "Streaming Media and Download",
                    "rcvdbyte": "0",
                },
            }
        ],
    )
    dyn_web = RuleIntelligenceEngine.build_dynamic_contract(rule=rule_web)
    pkg_web = IntelligencePackageBuilder.build_package(
        incident_id="22284",
        incident_metadata={"incidentId": "22284", "title": "Web Filter"},
        raw_events=[
            {
                "event_id": "E1",
                "event_type": "FortiGate-webfilter-blocked",
                "srcip": "172.25.25.10",
                "dstip": "142.250.190.46",
                "action": "blocked",
                "catdesc": "Streaming Media and Download",
                "rcvdbyte": 0,
            }
        ],
        rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
        rule_name="Web Filter",
        rule_version="1",
        rule_text='IF action = "blocked" WHERE COUNT(*)>=1 GROUP BY srcIpAddr Time window: 300s',
        dynamic_contract=dyn_web,
        organizational_context={"context_status": "UNKNOWN", "matched_records": [], "authorizes_activity": False},
    )

    # Factual "No threat intel matches" alongside blocked traffic must NOT trigger NARR-BLOCKED-FALLACY
    chk_ok = IndependentClaimVerifier.verify(
        package=pkg_web,
        llm_response={
            "supporting_claims": [],
            "verdict_justification": (
                "The event involves blocked web traffic to a Streaming Media and Download category. "
                "No threat intel matches and no operational impact detected."
            ),
        },
    )
    assert chk_ok["contradicted_claims"] == []
    assert chk_ok["unsupported_claims"] == []

    # Genuine blocked-is-harmless fallacy MUST still trigger NARR-BLOCKED-FALLACY
    chk_fallacy = IndependentClaimVerifier.verify(
        package=pkg_web,
        llm_response={
            "supporting_claims": [],
            "verdict_justification": "Traffic was blocked by the firewall, so there is no threat.",
        },
    )
    assert any(c["claim_id"] == "NARR-BLOCKED-FALLACY" for c in chk_fallacy["contradicted_claims"])

    # Numeric + unit matching ("0 bytes" == "0") fixes 12331 claim grounding gap without loosening mismatches
    assert compare_evidence_values("network.bytes_in_total", "0 bytes", "0") is True
    assert compare_evidence_values("network.bytes_in_total", "0 bytes", "1024") is False
    assert compare_evidence_values("network.destination_port_distribution", "25 ports", "25") is True


@pytest.mark.asyncio
async def test_cycle4f_phase_e_historical_replay_vs_live_operational_governance():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    now = utc_now()
    rule_import_ts = now - timedelta(days=5)
    hist_inc_ts = now - timedelta(days=14)
    live_inc_ts = now - timedelta(hours=1)

    async with Session() as db:
        usr = User(username="ops_admin", email="ops@example.com", hashed_password="x", role="admin", is_active=True)
        db.add(usr)
        await db.flush()

        rule = Rule(
            rule_id="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
            name="Web Policy Violation",
            event_type="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
            severity="MEDIUM",
            source_type="AUTHORITATIVE_XML",
            parse_status="EXECUTABLE",
            dependency_status="NONE_REQUIRED",
            current_version_number=1,
            pattern_logic='IF eventType = "FortiGate-webfilter-blocked" WHERE COUNT(*) >= 1 GROUP BY srcIpAddr Time window: 300s',
            description="Web filter policy violation",
        )
        db.add(rule)
        await db.flush()

        rv = RuleVersion(
            rule_db_id=rule.id,
            version_number=1,
            original_xml="<DataRequest/>",
            raw_artifact_sha256="a" * 64,
            canonical_definition_sha256="b" * 64,
            source_provenance="AUTHORITATIVE_XML_IMPORT",
            parse_status="EXECUTABLE",
            dependency_status="NONE_REQUIRED",
            import_timestamp=rule_import_ts,
            imported_by="ops_admin",
        )
        db.add(rv)
        await db.flush()
        rule.current_version_id = rv.id

        rp = RulePrompt(rule_id=rule.id, title="Web Policy Prompt")
        db.add(rp)
        await db.flush()
        pv = PromptVersion(
            prompt_id=rp.id,
            version_number=1,
            status="APPROVED",
            is_template_draft=False,
            was_ever_approved=True,
            quality_status="VERIFIED",
            common_prompt="Evaluate web filter telemetry.",
            created_by_user_id=usr.id,
            approved_by_user_id=usr.id,
        )
        db.add(pv)
        await db.flush()
        rp.active_version_id = pv.id

        # 1. Historical replay incident (occurred BEFORE XML import -> HISTORICAL_RULE_VERSION_UNVERIFIED)
        hist_inc = Incident(
            incident_id="HIST-9001",
            title="Web Policy Violation",
            event_type="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
            severity="MEDIUM",
            customer="GDC_NOC",
            rule_id=rule.id,
            first_seen_epoch=int(hist_inc_ts.timestamp() * 1000),
            raw_payload={
                "incidentId": "HIST-9001",
                "rawEvents": [
                    {
                        "eventId": "H-E1",
                        "eventType": "FortiGate-webfilter-blocked",
                        "srcIpAddr": "172.25.25.10",
                        "destIpAddr": "142.250.190.46",
                        "action": "blocked",
                        "catdesc": "Advertising",
                        "rcvdbyte": "0",
                    }
                ],
            },
        )
        db.add(hist_inc)
        await db.flush()
        db.add(
            IncidentEvent(
                incident_id=hist_inc.id,
                event_id="H-E1",
                event_type="FortiGate-webfilter-blocked",
                attributes={"srcIpAddr": "172.25.25.10", "destIpAddr": "142.250.190.46", "action": "blocked", "catdesc": "Advertising", "rcvdbyte": "0"},
            )
        )
        db.add(
            IncidentRuleMapping(
                incident_db_id=hist_inc.id,
                fortisiem_incident_id="HIST-9001",
                organization_scope="GDC_NOC",
                incident_event_type="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
                resolved_rule_db_id=rule.id,
                resolved_rule_version_id=rv.id,
                resolved_rule_version_number=1,
                mapping_status="HISTORICAL_VERSION_UNVERIFIED",
                historical_version_status="HISTORICAL_RULE_VERSION_UNVERIFIED",
            )
        )

        # 2. Live operational incident (occurred AFTER XML import -> VERIFIED_EFFECTIVE, satisfied correlation, zero GT)
        live_inc = Incident(
            incident_id="LIVE-9002",
            title="Web Policy Violation",
            event_type="PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST",
            severity="MEDIUM",
            customer="GDC_NOC",
            rule_id=rule.id,
            first_seen_epoch=int(live_inc_ts.timestamp() * 1000),
            raw_payload={
                "incidentId": "LIVE-9002",
                "rawEvents": [
                    {
                        "eventId": "L-E1",
                        "eventType": "FortiGate-webfilter-blocked",
                        "srcIpAddr": "172.25.25.10",
                        "destIpAddr": "142.250.190.46",
                        "action": "blocked",
                        "catdesc": "Advertising",
                        "rcvdbyte": "0",
                    }
                ],
            },
        )
        db.add(live_inc)
        await db.flush()
        db.add(
            IncidentEvent(
                incident_id=live_inc.id,
                event_id="L-E1",
                event_type="FortiGate-webfilter-blocked",
                attributes={"srcIpAddr": "172.25.25.10", "destIpAddr": "142.250.190.46", "action": "blocked", "catdesc": "Advertising", "rcvdbyte": "0"},
            )
        )
        await db.commit()

        hist_loaded = (await db.execute(select(Incident).options(selectinload(Incident.events)).where(Incident.id == hist_inc.id))).scalar_one()
        live_loaded = (await db.execute(select(Incident).options(selectinload(Incident.events)).where(Incident.id == live_inc.id))).scalar_one()

        def _fake_fp(fid_str: str, ev_id_prefix: str):
            return SimpleNamespace(
                verdict="FALSE_POSITIVE",
                confidence=92.0,
                reason="Blocked outbound web traffic to Advertising category with zero bytes received and no threat intel matches.",
                supporting_evidence=["Advertising"],
                missing_evidence=[],
                analyst_questions=[],
                latency_ms=12.0,
                model_identifier="Qwen/Qwen3-14B-AWQ",
                prompt_tokens=400,
                completion_tokens=90,
                total_tokens=490,
                is_simulated=False,
                confidence_scale="PERCENT_0_100",
                confidence_interpretation="Percent",
                normalized_confidence_percent=92.0,
                finish_reason="stop",
                requested_max_tokens=768,
                prompt_capture_id=f"CAP-{fid_str}",
                prompt_request_sha256="c" * 64,
                prompt_integrity_status="VERIFIED",
                raw_model_output='{"verdict": "FALSE_POSITIVE"}',
                parse_status="PARSED_JSON",
                truncated_output=False,
                validation_status="VALID",
                supporting_claims=[
                    {
                        "claim_type": "POLICY_ENFORCEMENT",
                        "field": "webCategory",
                        "asserted_value": "Advertising",
                        "claim_text": "Blocked Advertising web request",
                        "evidence_ids": [f"EV-{fid_str}-{ev_id_prefix}-webCategory"],
                    }
                ],
                contradictory_evidence=[],
            )

        mock_prov_hist = AsyncMock()
        mock_prov_hist.provider_name = "LOCAL_QWEN"
        mock_prov_hist.analyze_incident = AsyncMock(return_value=_fake_fp("HIST-9001", "H-E1"))
        with patch("app.services.verdict_pipeline.get_model_provider", return_value=mock_prov_hist):
            res_hist = await run_shared_verdict_pipeline(
                db=db,
                incident=hist_loaded,
                rule=rule,
                prompt_version=pv,
                active_approved_version=pv,
                model_provider_type="OPENAI_COMPATIBLE",
                username="ops_admin",
                is_simulation=False,
                provider_factory=lambda *a, **kw: mock_prov_hist,
                candidate_profile="AIS41-C4F-CANDIDATE",
            )
        # Historical replay MUST remain ANALYST_REVIEW due to HISTORICAL_RULE_VERSION_UNVERIFIED
        assert res_hist.verdict_data["verdict"] == "REQUIRES_ATTENTION"
        assert res_hist.verdict_data["governed_verdict"] == "ANALYST_REVIEW"
        assert res_hist.verdict_data["governance_action"] == GovernanceAction.REPLACE.value
        assert "HISTORICAL_RULE_VERSION_UNVERIFIED" in res_hist.verdict_data["governance_reason_codes"]

        mock_prov_live = AsyncMock()
        mock_prov_live.provider_name = "LOCAL_QWEN"
        mock_prov_live.analyze_incident = AsyncMock(return_value=_fake_fp("LIVE-9002", "L-E1"))
        with patch("app.services.verdict_pipeline.get_model_provider", return_value=mock_prov_live):
            res_live = await run_shared_verdict_pipeline(
                db=db,
                incident=live_loaded,
                rule=rule,
                prompt_version=pv,
                active_approved_version=pv,
                model_provider_type="OPENAI_COMPATIBLE",
                username="ops_admin",
                is_simulation=False,
                provider_factory=lambda *a, **kw: mock_prov_live,
                candidate_profile="AIS41-C4F-CANDIDATE",
            )
        # Live operational incident (post-import effective rule, satisfied correlation, eligible policy, 0 GT)
        # MUST achieve ACCEPT / PUBLISHED / FALSE_POSITIVE!
        assert res_live.verdict_data["verdict"] == "FALSE_POSITIVE"
        assert res_live.verdict_data["governed_verdict"] == GovernedClassification.FALSE_POSITIVE.value
        assert res_live.verdict_data["governance_action"] == GovernanceAction.ACCEPT.value
        assert res_live.verdict_data["publication_status"] == "PUBLISHED"
        assert res_live.verdict_data["governance_audit"]["unsupported_claims"] == []

        # Incomplete population threshold mismatch MUST fail closed even on live incident
        pkg_inc = IntelligencePackageBuilder.build_package(
            incident_id="LIVE-INC-POP",
            incident_metadata={"incidentId": "LIVE-INC-POP", "title": "Scan", "incidentCount": 250},
            raw_events=[{"event_id": "E1", "event_type": "FortiGate-traffic", "srcip": "10.0.0.1"}],
            rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN",
            rule_name="Host Scan",
            rule_version="1",
            rule_text='IF eventType = "FortiGate-traffic" WHERE COUNT(DISTINCT srcIpAddr) >= 100 GROUP BY dstIpAddr Time window: 300s',
            organizational_context={"context_status": "UNKNOWN", "matched_records": [], "authorizes_activity": False},
        )
        gov_inc = VerdictGovernanceEngine.govern(
            package=pkg_inc,
            llm_response={"proposed_verdict": "FALSE_POSITIVE", "verdict_justification": "Browsing"},
            candidate_profile="AIS41-C4F-CANDIDATE",
        )
        assert gov_inc.governed_verdict == GovernedClassification.ANALYST_REVIEW
        assert "INCOMPLETE_OR_UNKNOWN_POPULATION_TRIGGER_UNRESOLVED" in gov_inc.governance_reason_codes

    await engine.dispose()
