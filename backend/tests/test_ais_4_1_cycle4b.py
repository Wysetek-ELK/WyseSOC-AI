"""
AIS 4.1 Cycle 4b Regression & Unit Verification Tests:
1. Dependency Semantic Verification (Section 4A/4B/4C):
   - PH_SYS_APP_DNS_SERVER reports 0 host IPs + 4 app packages separately from sibling groups in multi-group predicates.
   - PH_SYS_EVENT_PermitNetTraffic (245) vs Permit+Netflow+BiNetflow (261) vs +DenyNetTraffic (654) multi-group union reporting.
   - verify_cohort_dependency_authenticity() never falsely penalizes Group@PH_SYS_DEVICE_FSM on NOT IN predicates.
2. Telemetry Completeness & Attribute Normalization (Section 7):
   - ipProto alias + leading numeric extraction from "17 (UDP)" / "6 (TCP)" / "proto": 17.
   - Incident 11990 FortiOS attributes (reptModel, osObjName/cfgobj, configValue/cfgattr, objectPath).
   - Bounded paginated triggeringEvents retrieval (_fetch_paginated_triggering_events) + non-mutating acquire_complete_incident_events_snapshot.
3. Cycle 4b Prompt & Token Accounting (Section 10):
   - AIS41-C4B-CANDIDATE accepted, MODE_A & MODE_B compose cleanly without UnboundLocalError,
     and wire_token_audit includes dependency_intelligence_tokens, chat_template_overhead, remaining_context_capacity.
"""

from __future__ import annotations

import os
import sys
from unittest.mock import AsyncMock, MagicMock

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.schemas.dynamic_rule_contract import (  # noqa: E402
    ContractApprovalState,
    DynamicRuleContract,
)
from app.schemas.intelligence_package import NormalizedEventEvidence  # noqa: E402
from app.services.deterministic_rule_engine import (  # noqa: E402
    DeterministicRuleEngine,
    PopulationCompletenessResult,
)
from app.services.fortisiem_service import FortiSIEMService  # noqa: E402
from app.services.universal_prompt_engine import UniversalPromptEngine  # noqa: E402


def _make_norm_event(ev_id: str, raw_attrs: dict, protocol: str = None) -> NormalizedEventEvidence:
    return NormalizedEventEvidence(
        evidence_id=ev_id,
        incident_id="INC-TEST",
        raw_event_ref=ev_id,
        raw_event_hash="h-" + ev_id,
        normalized_event_type="PH_DEV_MON_NET_FLOW",
        source_ip="10.226.40.50",
        destination_ip="8.8.8.8",
        protocol=protocol,
        raw_attributes=raw_attrs,
    )


def test_multi_group_predicate_attribution_dns_server_and_event_groups():
    """
    Verifies Sections 4A & 4B:
    - Multi-group srcIpAddr NOT IN (DNS_SERVER, ACCELOPS, FSM) reports per_dependency separately:
      DNS_SERVER(host_ips=0, app_packages=4), ACCELOPS(host_ips=4), FSM(members=4), union=4.
    - Event group tuples report individual counts (245 vs 261 vs 654) cleanly.
    """
    resolved_deps = {
        "Group@PH_SYS_APP_DNS_SERVER": ["named", "dnsmasq", "unbound", "bind"],
        "Group@PH_SYS_APP_ACCELOPS": ["AccelOps-App", "10.226.40.21", "10.226.40.22", "10.226.40.23", "10.226.40.24"],
        "Group@PH_SYS_DEVICE_FSM": ["172.26.26.31", "10.226.40.21", "10.226.40.22", "10.226.40.23"],
        "Group@PH_SYS_EVENT_PermitNetTraffic": [f"PERMIT_{i}" for i in range(245)],
        "Group@PH_SYS_EVENT_NetflowTraffic": [f"NF_{i}" for i in range(4)],
        "Group@PH_SYS_EVENT_BiNetflowTraffic": [f"BNF_{i}" for i in range(12)],
        "Group@PH_SYS_EVENT_DenyNetTraffic": [f"DENY_{i}" for i in range(393)],
    }
    dep_meta = {
        "Group@PH_SYS_APP_DNS_SERVER": {
            "group_type": "APPLICATION_GROUP",
            "host_ips": [],
            "app_packages": ["named", "dnsmasq", "unbound", "bind"],
            "verification_status": "VERIFIED_COMPLETE",
        },
        "Group@PH_SYS_APP_ACCELOPS": {
            "group_type": "APPLICATION_GROUP",
            "host_ips": ["10.226.40.21", "10.226.40.22", "10.226.40.23", "10.226.40.24"],
            "app_packages": ["AccelOps-App"],
            "verification_status": "VERIFIED_COMPLETE",
        },
        "Group@PH_SYS_DEVICE_FSM": {
            "group_type": "DEVICE_GROUP",
            "verification_status": "VERIFIED_COMPLETE",
        },
        "Group@PH_SYS_EVENT_PermitNetTraffic": {"verification_status": "VERIFIED_COMPLETE"},
        "Group@PH_SYS_EVENT_NetflowTraffic": {"verification_status": "VERIFIED_COMPLETE"},
        "Group@PH_SYS_EVENT_BiNetflowTraffic": {"verification_status": "VERIFIED_COMPLETE"},
        "Group@PH_SYS_EVENT_DenyNetTraffic": {"verification_status": "VERIFIED_COMPLETE"},
    }

    rule_155 = (
        'IF (eventType IN (Group@PH_SYS_EVENT_PermitNetTraffic, '
        'Group@PH_SYS_EVENT_DenyNetTraffic, Group@PH_SYS_EVENT_NetflowTraffic, '
        'Group@PH_SYS_EVENT_BiNetflowTraffic) AND srcIpAddr NOT IN '
        '(Group@PH_SYS_APP_DNS_SERVER, Group@PH_SYS_APP_ACCELOPS, Group@PH_SYS_DEVICE_FSM) '
        'AND ipProto = 17) WHERE COUNT(*) >= 1'
    )
    ev = _make_norm_event("EV-1", {"eventType": "PERMIT_0", "IP Protocol": "17 (UDP)", "proto": 17})
    ev.normalized_event_type = "PERMIT_0"
    res = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_OUTBOUND_DNS_TEST",
        rule_version="1",
        rule_text=rule_155,
        events=[ev],
        population_completeness=PopulationCompletenessResult(
            completeness_status="COMPLETE",
            supplied_event_count=1,
            expected_min_count=1,
        ),
        resolved_dependencies=resolved_deps,
        resolved_dependency_metadata=dep_meta,
    )
    assert res.deterministic_status == "RULE_SATISFIED"
    evals = res.deterministic_summary["dependency_predicate_evaluations"]
    src_pred = next(p for p in evals if p["attribute"] in ("source_ip", "srcIpAddr"))
    assert src_pred["is_multi_group_predicate"] is True
    assert src_pred["combined_union_member_count"] == 5
    dns_entry = next(pd for pd in src_pred["per_dependency"] if pd["dependency_identifier"] == "Group@PH_SYS_APP_DNS_SERVER")
    assert dns_entry["selected_membership_type"] == "host_ips"
    assert dns_entry["resolved_member_count"] == 0
    assert dns_entry["host_ip_count"] == 0
    assert dns_entry["app_package_count"] == 4

    ev_pred = next(p for p in evals if p["attribute"] in ("normalized_event_type", "eventType"))
    assert ev_pred["is_multi_group_predicate"] is True
    assert ev_pred["combined_union_member_count"] == 654
    counts_by_gid = {pd["dependency_identifier"]: pd["resolved_member_count"] for pd in ev_pred["per_dependency"]}
    assert counts_by_gid == {
        "Group@PH_SYS_EVENT_PermitNetTraffic": 245,
        "Group@PH_SYS_EVENT_DenyNetTraffic": 393,
        "Group@PH_SYS_EVENT_NetflowTraffic": 4,
        "Group@PH_SYS_EVENT_BiNetflowTraffic": 12,
    }


def test_ipproto_and_fortios_config_change_attribute_resolution():
    """
    Verifies Section 7 attribute normalization for:
    - ipProto = 17 against "IP Protocol": "17 (UDP)" / "proto": 17 (and ipProto = 6 against "6 (TCP)")
    - Incident 11990 (PH_RULE_FGT_Config_Change): reptModel = "FortiOS", osObjName IS NOT NULL, configValue IS NOT NULL
    """
    ev_udp = _make_norm_event("EV-UDP", {"IP Protocol": "17 (UDP)", "proto": 17}, protocol="UDP")
    res_udp = DeterministicRuleEngine.execute_rule(
        rule_id="TEST_IPPROTO_UDP",
        rule_version="1",
        rule_text="ipProto = 17 WHERE COUNT(*) >= 1",
        events=[ev_udp],
        population_completeness=PopulationCompletenessResult(
            completeness_status="COMPLETE", supplied_event_count=1, expected_min_count=1
        ),
    )
    assert res_udp.deterministic_status == "RULE_SATISFIED"

    ev_tcp = _make_norm_event("EV-TCP", {"IP Protocol": "6 (TCP)"})
    res_tcp = DeterministicRuleEngine.execute_rule(
        rule_id="TEST_IPPROTO_TCP",
        rule_version="1",
        rule_text="ipProto = 6 WHERE COUNT(*) >= 1",
        events=[ev_tcp],
        population_completeness=PopulationCompletenessResult(
            completeness_status="COMPLETE", supplied_event_count=1, expected_min_count=1
        ),
    )
    assert res_tcp.deterministic_status == "RULE_SATISFIED"

    ev_cfg = NormalizedEventEvidence(
        evidence_id="EV-CFG-1",
        incident_id="11990",
        raw_event_ref="EV-CFG-1",
        raw_event_hash="h-cfg",
        normalized_event_type="PH_DEV_MON_CONFIG_CHANGE",
        raw_attributes={
            "Reporting Model": "FortiOS",
            "Object Name": "Test",
            "Config Value": "status[enable->disable]",
            "Object Path": "system.external-resource",
        },
    )
    res_cfg = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_FGT_Config_Change",
        rule_version="1",
        rule_text='reptModel = "FortiOS" AND osObjName IS NOT NULL AND configValue IS NOT NULL WHERE COUNT(*) >= 1',
        events=[ev_cfg],
        population_completeness=PopulationCompletenessResult(
            completeness_status="COMPLETE", supplied_event_count=1, expected_min_count=1
        ),
    )
    assert res_cfg.deterministic_status == "RULE_SATISFIED"


@pytest.mark.asyncio
async def test_paginated_triggering_events_deduplicates_without_db_mutation():
    """Verifies bounded pagination collects >100 events cleanly and deduplicates repeated IDs."""
    svc = FortiSIEMService(db=AsyncMock())

    page0 = [{"eventId": f"E-{i}", "msg": "ok"} for i in range(200)]
    page1 = [{"eventId": f"E-{i}", "msg": "ok"} for i in range(200, 400)]
    page2 = [{"eventId": f"E-{i}", "msg": "ok"} for i in range(395, 578)]  # 5 intentional overlaps

    responses = []
    for chunk in (page0, page1, page2):
        r = MagicMock()
        r.status_code = 200
        r.headers = {"content-type": "application/json"}
        r.text = "{}"
        r.json = MagicMock(return_value={"total": 578, "data": chunk})
        responses.append(r)

    svc._parse_events_response = MagicMock(side_effect=[page0, page1, page2])
    mock_client = MagicMock()
    mock_client.get = AsyncMock(side_effect=responses)

    events, meta = await svc._fetch_paginated_triggering_events(
        mock_client,
        "https://172.26.26.31",
        "18988",
        ("ro", "pw"),
        page_size=200,
        max_events=2000,
    )
    assert len(events) == 578
    assert meta["pages_fetched"] == 3
    assert meta["duplicate_dropped_count"] == 5
    assert meta["source_reported_total"] == 578
    assert svc.db.commit.await_count == 0


@pytest.mark.asyncio
async def test_c4b_prompt_engine_mode_a_and_mode_b_token_breakdown():
    """Verifies MODE_A has no UnboundLocalError and MODE_B renders multi-group dep summary & token breakdown."""
    from types import SimpleNamespace

    inc = SimpleNamespace(
        incident_id="155",
        event_type="PH_RULE_OUTBOUND_DNS_TEST",
        title="Test",
        description="Test",
        detail="Test",
        severity="MEDIUM",
        event_severity="MEDIUM",
        status_name="Active",
        category="Network",
        subcategory="DNS",
        source_ip="10.226.40.50",
        destination_ip="8.8.8.8",
        reporting_device="fw-1",
        reporting_ip="172.26.31.254",
        customer="Demo-SOC",
        first_seen_epoch=1700000000000,
        last_seen_epoch=1700000060000,
        created_at_epoch=1700000000000,
        incident_first_seen=1700000000000,
        incident_last_seen=1700000060000,
        event_count=1,
        raw_attributes={},
        events=[],
    )

    rule = SimpleNamespace(
        id="r1",
        rule_id="PH_RULE_OUTBOUND_DNS_TEST",
        event_type="PH_RULE_OUTBOUND_DNS_TEST",
        name="Test Rule",
        severity="MEDIUM",
        description="Desc",
        pattern_logic="IF srcIpAddr NOT IN (Group@PH_SYS_APP_DNS_SERVER, Group@PH_SYS_APP_ACCELOPS) WHERE COUNT(*)>=1",
        raw_rule_text="IF srcIpAddr NOT IN (Group@PH_SYS_APP_DNS_SERVER, Group@PH_SYS_APP_ACCELOPS) WHERE COUNT(*)>=1",
        current_version_number=1,
        source_type="XML",
        parse_status="EXECUTABLE",
        dependency_status="RESOLVED",
        filter_expr="",
        group_by="",
        aggregation="",
        time_window="",
    )

    contract = DynamicRuleContract(
        contract_id="CTR-PH_RULE_OUTBOUND_DNS_TEST",
        fortisiem_rule_id="PH_RULE_OUTBOUND_DNS_TEST",
        rule_name="Test Rule",
        source_vendor="FortiSIEM",
        rule_archetype="DNS_TUNNELING_OR_EXFIL",
        detection_objective="Test objective",
        mandatory_evidence_fields=["network.source_ip"],
        approved_organizational_context_types=["INTERNAL_IP_RANGE"],
        approval_state=ContractApprovalState.APPROVED,
        rule_definition_hash="hash-test",
    )

    comp_a = await UniversalPromptEngine.compose_prompt(
        incident=inc,
        rule=rule,
        contract=contract,
        mode="MODE_A",
        candidate_profile="AIS41-C4B-CANDIDATE",
        fortisiem_incident_id="155",
    )
    assert comp_a["overflow_error"] is None
    assert comp_a["wire_token_audit"]["stage_token_breakdown"]["dependency_intelligence_tokens"] == 0
    assert "remaining_context_capacity" in comp_a["wire_token_audit"]["stage_token_breakdown"]

    comp_b = await UniversalPromptEngine.compose_prompt(
        incident=inc,
        rule=rule,
        contract=contract,
        mode="MODE_B",
        candidate_profile="AIS41-C4B-CANDIDATE",
        fortisiem_incident_id="155",
        resolved_dependencies={
            "Group@PH_SYS_APP_DNS_SERVER": ["named"],
            "Group@PH_SYS_APP_ACCELOPS": ["10.226.40.21"],
        },
        rule_provenance={
            "dependency_metadata": {
                "Group@PH_SYS_APP_DNS_SERVER": {
                    "group_type": "APPLICATION_GROUP",
                    "host_ips": [],
                    "app_packages": ["named"],
                    "verification_status": "VERIFIED_COMPLETE",
                },
                "Group@PH_SYS_APP_ACCELOPS": {
                    "group_type": "APPLICATION_GROUP",
                    "host_ips": ["10.226.40.21"],
                    "app_packages": ["AccelOps"],
                    "verification_status": "VERIFIED_COMPLETE",
                },
            }
        },
    )
    assert comp_b["overflow_error"] is None
    sb = comp_b["wire_token_audit"]["stage_token_breakdown"]
    assert sb["dependency_intelligence_tokens"] > 0
    assert sb["configured_context_limit"] == 8192
    assert sb["remaining_context_capacity"] >= 0
    assert "app_pkgs=1" in comp_b["sys_prompt"]


@pytest.mark.asyncio
async def test_verify_cohort_dependency_authenticity_fsm_not_in_clean():
    """
    Verifies Section 4C:
    - Group@PH_SYS_DEVICE_FSM referenced ONLY via `srcIpAddr NOT IN (...)` must report
      completeness_status == AUTHORITATIVE_COMPLETE with empty missing_cohort_reporting_devices,
      even when incident reporting devices (firewalls) are not in PH_SYS_DEVICE_FSM.
    """
    cohort_row = MagicMock()
    cohort_row.id = "c1"

    inc_obj = MagicMock()
    inc_obj.reporting_device = "172.26.31.254,OnpremDemoCollector"

    item_row = MagicMock()
    item_row.fortisiem_incident_id = "155"
    item_row.rule_id = "PH_RULE_OUTBOUND_DNS_TEST"
    item_row.customer = "Demo-SOC"
    item_row.incident = inc_obj

    rule_row = MagicMock()
    rule_row.event_type = "PH_RULE_OUTBOUND_DNS_TEST"
    rule_row.rule_id = "PH_RULE_OUTBOUND_DNS_TEST"
    rule_row.pattern_logic = "srcIpAddr NOT IN (Group@PH_SYS_DEVICE_FSM) WHERE COUNT(*)>=1"
    rule_row.raw_rule_text = ""

    dep_row = MagicMock()
    dep_row.dependency_identifier = "Group@PH_SYS_DEVICE_FSM"
    dep_row.resolution_status = "RESOLVED"
    dep_row.membership_available = True
    dep_row.organization_scope = "Demo-SOC"
    dep_row.members_json = ["172.26.26.31"]
    dep_row.metadata_json = {"verification_status": "VERIFIED_COMPLETE"}
    dep_row.source = "FORTISIEM_EXPORT"
    dep_row.source_revision = "1025"
    dep_row.provenance = "FORTISIEM_SUPERVISOR_PGSQL"

    def _res_scalar(val):
        m = MagicMock()
        m.scalar_one_or_none = MagicMock(return_value=val)
        return m

    def _res_scalars(vals):
        m = MagicMock()
        sc = MagicMock()
        sc.all = MagicMock(return_value=vals)
        m.scalars = MagicMock(return_value=sc)
        return m

    mock_db = MagicMock()
    mock_db.execute = AsyncMock(
        side_effect=[
            _res_scalar(cohort_row),
            _res_scalars([item_row]),
            _res_scalars([rule_row]),
            _res_scalars([dep_row]),
        ]
    )

    out = await FortiSIEMService.verify_cohort_dependency_authenticity(mock_db, "AIS_4_1_DEV20")
    assert out["total_required"] == 1
    assert out["unresolved_count"] == 0
    v = out["verifications"][0]
    assert v["dependency_identifier"] == "Group@PH_SYS_DEVICE_FSM"
    assert v["completeness_status"] == "AUTHORITATIVE_COMPLETE"
    assert v["missing_cohort_reporting_devices"] == []
    assert v["positive_reporting_device_match_required"] is False


def test_stage_d_claim_grounding_and_governance_fact_dist_refs():
    """
    Verifies Stage D fixes:
    1. ModelClaimExtractor resolves network.destination_ip_distribution cited with bare EV-{inc_id}-...
       via stripped-prefix FACT-DIST fallback, and matches single-country string against FACT-DIST-DEST-COUNTRIES.
    2. IndependentClaimVerifier accepts FACT-DIST-* IDs inside claim evidence_ids.
    """
    from app.schemas.canonical_evidence import EvidenceNormalizationResult
    from app.schemas.intelligence_package import VerifiedTechnicalFact
    from app.services.model_claim_extractor import ModelClaimExtractor, ModelSupportingClaim
    from app.services.verdict_governance_engine import IndependentClaimVerifier

    norm = EvidenceNormalizationResult(
        incident_id="155",
        total_evidence_count=0,
        available_evidence_count=0,
        records=[],
    )
    facts = [
        VerifiedTechnicalFact(
            fact_id="FACT-DIST-DEST-IP-TOP",
            fact_type="destination_ip_distribution",
            fact_value={"205.251.199.25": 7, "199.7.91.13": 4},
            unit="events",
            derivation_method="DETERMINISTIC_AGGREGATE",
            computation_operation="value_counts",
            evidence_references=["EV-155-1"],
        ),
        VerifiedTechnicalFact(
            fact_id="FACT-DIST-DEST-COUNTRIES",
            fact_type="destination_country_distribution",
            fact_value={"United States": 18},
            unit="events",
            derivation_method="DETERMINISTIC_AGGREGATE",
            computation_operation="value_counts",
            evidence_references=["EV-155-1"],
        ),
    ]
    res = ModelClaimExtractor.ground_claims(
        "155",
        [
            ModelSupportingClaim(
                claim_type="TELEMETRY_OBSERVATION",
                field="network.destination_ip_distribution",
                asserted_value="205.251.199.25:7, 199.7.91.13:4",
                claim_text="DNS queries sent to 205.251.199.25 and 199.7.91.13",
                evidence_ids=["EV-155-3211488746793885528"],
            ),
            ModelSupportingClaim(
                claim_type="TELEMETRY_OBSERVATION",
                field="network.destination_country",
                asserted_value="United States",
                claim_text="Destination country is United States.",
                evidence_ids=["FACT-DIST-DEST-COUNTRIES"],
            ),
        ],
        norm,
        candidate_grounding=True,
        deterministic_facts=facts,
        resolve_canonical_fields=True,
    )
    assert res.grounded_claims == 2
    assert res.unsupported_claims == 0

    pkg = MagicMock()
    pkg.incident_reference = {"incident_id": "155"}
    pkg.normalized_evidence = []
    pkg.verified_technical_facts = facts
    pkg.verified_security_intelligence = {}
    gov_chk = IndependentClaimVerifier.verify(
        package=pkg,
        llm_response={
            "supporting_claims": [
                {
                    "claim_type": "TELEMETRY_OBSERVATION",
                    "field": "network.destination_country",
                    "asserted_value": "United States",
                    "evidence_ids": ["FACT-DIST-DEST-COUNTRIES"],
                }
            ]
        },
        valid_canonical_evidence_ids={"EV-155-ONLY"},
    )
    assert not gov_chk["unsupported_claims"]
