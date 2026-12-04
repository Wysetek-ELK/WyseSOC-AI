"""
FSD 1.1 — Authoritative FortiSIEM Dependency Integration, Compatibility,
Tenant Isolation, Transactional Batch Import, Rollback & Prompt Safety Tests.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import Base  # noqa: E402
from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem  # noqa: E402
from app.models.audit import AuditLog  # noqa: E402
from app.models.rule import Rule  # noqa: E402
from app.models.rule_versioning import RuleDependency  # noqa: E402
from app.schemas.intelligence_package import (  # noqa: E402
    NormalizedEventEvidence,
    PopulationCompletenessResult,
    PopulationStatus,
    ThreeValuedStatus,
)
from app.services.dependency_resolution_service import (  # noqa: E402
    OfflineDependencyValidator,
    is_valid_tenant_scope,
    normalize_tenant_scope,
    resolve_tenant_dependencies_from_rows,
)
from app.services.deterministic_rule_engine import (  # noqa: E402
    DeterministicRuleEngine,
    expand_group_dependencies,
)
from app.services.fortisiem_service import FortiSIEMService  # noqa: E402
from app.services.intelligence_package_builder import IntelligencePackageBuilder  # noqa: E402
from app.services.universal_prompt_engine import UniversalPromptEngine  # noqa: E402

FSD10_DIR = Path(__file__).resolve().parents[2] / "docs" / "FSD_1_0"


def _load_fsd10_export() -> dict:
    return json.loads((FSD10_DIR / "FORTISIEM_DEPENDENCY_EXPORT.json").read_text(encoding="utf-8"))


def _ev(
    evidence_id: str = "ev-1",
    *,
    normalized_event_type: str = "PH_DEV_MON_PERF_MEM",
    source_ip: str = "10.0.0.5",
    destination_ip: str = "192.168.10.20",
    destination_country: str | None = None,
    raw_attributes: dict | None = None,
) -> NormalizedEventEvidence:
    return NormalizedEventEvidence(
        evidence_id=evidence_id,
        incident_id="inc-test",
        raw_event_ref=f"raw:{evidence_id}",
        raw_event_hash=f"hash-{evidence_id}",
        normalized_event_type=normalized_event_type,
        source_ip=source_ip,
        destination_ip=destination_ip,
        destination_country=destination_country,
        raw_attributes=raw_attributes or {},
    )


def test_fsd10_all_25_scoped_items_pass_offline_validator():
    """All 25 authoritative FSD 1.0 scoped import items must validate without error."""
    export = _load_fsd10_export()
    items = export["verdictum_import_items"]
    assert len(items) == 25

    for item in items:
        res = OfflineDependencyValidator.validate_payload(
            {
                **item,
                "source": "FORTISIEM_BATCH_IMPORT",
                "approval_state": "APPROVED",
            },
            allow_synthetic=False,
            strict_provenance=True,
        )
        assert res["valid"] is True, f"Failed {item['dependency_identifier']} ({item['organization_scope']}): {res['errors']}"
        assert res["ready_for_authoritative_import"] is True


def test_verified_empty_vs_incomplete_missing_stale_distinction():
    """VERIFIED_EMPTY is accepted ONLY with full authoritative provenance; missing/stale/incomplete reject."""
    empty_valid = OfflineDependencyValidator.validate_payload(
        {
            "dependency_identifier": "Group@PH_COUNTRY_GROUP_MYHOME",
            "dependency_type": "REFERENCE_LIST",
            "organization_scope": "GLOBAL",
            "scope_resolution_policy": "GLOBAL_FALLBACK",
            "provenance": "FORTISIEM_SUPERVISOR_READONLY_PGSQL",
            "source_revision": "ph_group_version:1025",
            "version_or_snapshot": "fortisiem-7.6.1-gv1025",
            "extracted_at": "2026-12-04T13:33:23+00:00",
            "verification_status": "VERIFIED_EMPTY",
            "members": [],
            "approval_state": "APPROVED",
        },
        strict_provenance=True,
    )
    assert empty_valid["valid"] is True
    assert empty_valid["verification_status"] == "VERIFIED_EMPTY"

    # Without explicit VERIFIED_EMPTY -> still rejected as incomplete
    missing_flag = OfflineDependencyValidator.validate_payload(
        {
            "dependency_identifier": "Group@PH_COUNTRY_GROUP_MYHOME",
            "dependency_type": "REFERENCE_LIST",
            "organization_scope": "GLOBAL",
            "scope_resolution_policy": "GLOBAL_FALLBACK",
            "provenance": "FORTISIEM_SUPERVISOR_READONLY_PGSQL",
            "source_revision": "ph_group_version:1025",
            "version_or_snapshot": "fortisiem-7.6.1-gv1025",
            "extracted_at": "2026-12-04T13:33:23+00:00",
            "members": [],
            "approval_state": "APPROVED",
        },
        strict_provenance=True,
    )
    assert missing_flag["valid"] is False
    assert "INCOMPLETE_EMPTY_MEMBERS_LIST" in missing_flag["errors"]

    for bad_status in ("PARTIALLY_ACQUIRED", "ACCESS_BLOCKED", "NOT_FOUND", "UNRESOLVED", "STALE", "INCOMPLETE"):
        bad_res = OfflineDependencyValidator.validate_payload(
            {
                "dependency_identifier": "Group@PH_SYS_NETWORK_GUEST",
                "dependency_type": "NETWORK_GROUP",
                "organization_scope": "GLOBAL",
                "provenance": "FORTISIEM_SUPERVISOR_READONLY_PGSQL",
                "source_revision": "ph_group_version:1025",
                "version_or_snapshot": "fortisiem-7.6.1-gv1025",
                "extracted_at": "2026-12-04T13:33:23+00:00",
                "verification_status": bad_status,
                "members": [],
                "approval_state": "APPROVED",
            },
            strict_provenance=True,
        )
        assert bad_res["valid"] is False
        assert f"AUTHORITATIVE_VERIFICATION_FAILED:{bad_status}" in bad_res["errors"]


def test_verified_empty_3vl_predicates_vs_missing_unknown():
    """Positive and negative predicates evaluate deterministically on VERIFIED_EMPTY, and UNKNOWN on missing."""
    ev = _ev("ev-1", destination_country="US")
    pop = PopulationCompletenessResult(status=PopulationStatus.COMPLETE, supplied_raw_event_count=1)

    res_in = DeterministicRuleEngine.execute_rule(
        rule_id="R-COUNTRY",
        rule_version="1",
        rule_text='IF destGeoCountry IN Group@PH_COUNTRY_GROUP_MYHOME GROUP BY destIpAddr Time window: 5m',
        events=[ev],
        population_completeness=pop,
        resolved_dependencies={"Group@PH_COUNTRY_GROUP_MYHOME": []},
        resolved_dependency_metadata={"Group@PH_COUNTRY_GROUP_MYHOME": {"verification_status": "VERIFIED_EMPTY"}},
    )
    assert res_in.confirmed_normalized_event_filter == ThreeValuedStatus.NOT_SATISFIED

    res_not_in = DeterministicRuleEngine.execute_rule(
        rule_id="R-GUEST",
        rule_version="1",
        rule_text='IF destIpAddr NOT IN Group@PH_SYS_NETWORK_GUEST GROUP BY destIpAddr Time window: 5m',
        events=[ev],
        population_completeness=pop,
        resolved_dependencies={"Group@PH_SYS_NETWORK_GUEST": []},
        resolved_dependency_metadata={"Group@PH_SYS_NETWORK_GUEST": {"verification_status": "VERIFIED_EMPTY"}},
    )
    assert res_not_in.confirmed_normalized_event_filter == ThreeValuedStatus.SATISFIED

    res_missing = DeterministicRuleEngine.execute_rule(
        rule_id="R-MISSING",
        rule_version="1",
        rule_text='IF destIpAddr NOT IN Group@PH_SYS_NETWORK_GUEST GROUP BY destIpAddr Time window: 5m',
        events=[ev],
        population_completeness=pop,
        resolved_dependencies={},
    )
    assert res_missing.deterministic_status == "UNRESOLVED_DEPENDENCY"
    assert "Group@PH_SYS_NETWORK_GUEST" in res_missing.unresolved_dependencies


def test_application_group_packages_and_host_ips_typed_selection():
    """PH_SYS_APP_DNS_SERVER preserves 4 app packages + 0 host IPs without marking the group empty."""
    dns_payload = {
        "dependency_identifier": "Group@PH_SYS_APP_DNS_SERVER",
        "dependency_type": "REFERENCE_LIST",
        "group_type": "APPLICATION_GROUP",
        "organization_scope": "GLOBAL",
        "scope_resolution_policy": "GLOBAL_FALLBACK",
        "provenance": "FORTISIEM_SUPERVISOR_READONLY_PGSQL",
        "source_revision": "ph_group_version:1025",
        "version_or_snapshot": "fortisiem-7.6.1-gv1025",
        "extracted_at": "2026-12-04T13:33:23+00:00",
        "verification_status": "VERIFIED_COMPLETE",
        "members": [],
        "app_packages": ["Microsoft DNS", "Bind DNS", "DNS Forwarder", "InfoBlox NiOS"],
        "approval_state": "APPROVED",
    }
    v = OfflineDependencyValidator.validate_payload(dns_payload, strict_provenance=True)
    assert v["valid"] is True
    assert v["verification_status"] == "VERIFIED_COMPLETE"
    assert v["app_packages"] == ["Microsoft DNS", "Bind DNS", "DNS Forwarder", "InfoBlox NiOS"]
    assert v["host_ips"] == []

    meta_map = {
        "Group@PH_SYS_APP_DNS_SERVER": {
            "group_type": "APPLICATION_GROUP",
            "verification_status": "VERIFIED_COMPLETE",
            "app_packages": v["app_packages"],
            "host_ips": [],
        }
    }
    ev_pkg = _ev(
        "ev-pkg",
        normalized_event_type="PH_DEV_MON_APP_DOWN",
        source_ip="10.0.0.10",
        raw_attributes={"appName": "Bind DNS"},
    )
    pop = PopulationCompletenessResult(status=PopulationStatus.COMPLETE, supplied_raw_event_count=1)
    r_pkg = DeterministicRuleEngine.execute_rule(
        rule_id="R-APP-PKG",
        rule_version="1",
        rule_text="IF appName IN Group@PH_SYS_APP_DNS_SERVER GROUP BY srcIpAddr Time window: 5m",
        events=[ev_pkg],
        population_completeness=pop,
        resolved_dependencies={"Group@PH_SYS_APP_DNS_SERVER": []},
        resolved_dependency_metadata=meta_map,
    )
    assert r_pkg.confirmed_normalized_event_filter == ThreeValuedStatus.SATISFIED
    assert r_pkg.deterministic_summary["dependency_predicate_evaluations"][0]["selected_membership_type"] == "app_packages"

    ev_ip = _ev(
        "ev-ip",
        normalized_event_type="PH_DEV_MON_APP_DOWN",
        source_ip="10.0.0.10",
        destination_ip="8.8.8.8",
    )
    r_ip = DeterministicRuleEngine.execute_rule(
        rule_id="R-APP-IP",
        rule_version="1",
        rule_text="IF destIpAddr IN Group@PH_SYS_APP_DNS_SERVER GROUP BY srcIpAddr Time window: 5m",
        events=[ev_ip],
        population_completeness=pop,
        resolved_dependencies={"Group@PH_SYS_APP_DNS_SERVER": []},
        resolved_dependency_metadata=meta_map,
    )
    assert r_ip.confirmed_normalized_event_filter == ThreeValuedStatus.NOT_SATISFIED
    assert r_ip.deterministic_summary["dependency_predicate_evaluations"][0]["selected_membership_type"] == "host_ips"


def test_config_change_20359_and_nested_19_descendants_resolution():
    """ConfigChange nested hierarchy resolves 19 descendants -> 20,359 event types cleanly & quickly."""
    ev_groups = json.loads((FSD10_DIR / "EVENT_GROUP_MEMBERSHIPS.json").read_text(encoding="utf-8"))["event_groups"]
    cc = ev_groups["Group@PH_SYS_EVENT_ConfigChange"]
    assert len(cc["nested_child_groups"]) == 19
    assert cc["direct_member_count"] == 18988
    assert cc["nested_only_member_count"] == 1371
    assert cc["total_unique_member_count"] == 20359
    assert len(cc["nested_group_memberships"]) == 19

    # Build true nested Group@ hierarchy (root -> 9 depth-1 children -> 10 depth-2 grandchildren)
    nested_map = {
        "Group@PH_SYS_EVENT_ConfigChange": [
            *[m["event_type"] for m in cc["direct_members"]],
            *[
                k
                for k, v in cc["nested_group_memberships"].items()
                if v.get("depth") == 1
            ],
        ]
    }
    id_to_key = {v["group_id"]: k for k, v in cc["nested_group_memberships"].items()}
    for k, v in cc["nested_group_memberships"].items():
        child_refs = [
            ck
            for ck, cv in cc["nested_group_memberships"].items()
            if cv.get("parent_group_id") == v["group_id"]
        ]
        nested_map[k] = [
            *[m["event_type"] for m in v["members"]],
            *child_refs,
        ]

    t0 = time.perf_counter()
    exp_nested = expand_group_dependencies(["Group@PH_SYS_EVENT_ConfigChange"], nested_map)
    assert exp_nested.is_complete is True
    assert len(exp_nested.members) == 20359
    assert set(exp_nested.members) == set(cc["effective_event_types"])
    assert (time.perf_counter() - t0) < 1.5

    # Also verify direct flat export expansion and rule execution performance
    exp_full = expand_group_dependencies(
        ["Group@PH_SYS_EVENT_ConfigChange"],
        {"Group@PH_SYS_EVENT_ConfigChange": cc["effective_event_types"]},
    )
    assert exp_full.is_complete is True
    assert len(exp_full.members) == 20359

    # Evaluate rule using ConfigChange with multiple events
    ev_hit = _ev(
        "ev-cc-1",
        normalized_event_type=cc["effective_event_types"][-1],
        source_ip="172.26.26.50",
    )
    ev_miss = _ev(
        "ev-cc-2",
        normalized_event_type="NonExistent-Custom-Event-XYZ",
        source_ip="172.26.26.51",
    )
    pop = PopulationCompletenessResult(status=PopulationStatus.COMPLETE, supplied_raw_event_count=2)
    res_hit = DeterministicRuleEngine.execute_rule(
        rule_id="R-CC",
        rule_version="1",
        rule_text="IF eventType IN Group@PH_SYS_EVENT_ConfigChange GROUP BY srcIpAddr Time window: 5m",
        events=[ev_hit],
        population_completeness=pop,
        resolved_dependencies={"Group@PH_SYS_EVENT_ConfigChange": cc["effective_event_types"]},
    )
    assert res_hit.confirmed_normalized_event_filter == ThreeValuedStatus.SATISFIED

    res_miss = DeterministicRuleEngine.execute_rule(
        rule_id="R-CC",
        rule_version="1",
        rule_text="IF eventType IN Group@PH_SYS_EVENT_ConfigChange GROUP BY srcIpAddr Time window: 5m",
        events=[ev_miss],
        population_completeness=pop,
        resolved_dependencies={"Group@PH_SYS_EVENT_ConfigChange": cc["effective_event_types"]},
    )
    assert res_miss.confirmed_normalized_event_filter == ThreeValuedStatus.NOT_SATISFIED


def test_tenant_super_vs_global_and_fail_closed_isolation():
    """Super != GLOBAL, Tenant A never sees Tenant B, and invalid/ambiguous tenants fail closed."""
    assert normalize_tenant_scope("Super") == "Super"
    assert normalize_tenant_scope("GLOBAL") == "GLOBAL"
    assert normalize_tenant_scope("DEFAULT") == "GLOBAL"
    assert is_valid_tenant_scope("UNKNOWN") == ("UNKNOWN", False)
    assert is_valid_tenant_scope("Demo-SOC,GDC_NOC")[1] is False

    rows = [
        SimpleNamespace(
            siem_instance_id="default",
            dependency_identifier="Group@PH_SYS_DEVICE_FIREWALL",
            organization_scope="Demo-SOC",
            scope_resolution_policy="TENANT_UNION_GLOBAL",
            membership_available=True,
            members_json=["172.26.31.254", "172.27.31.254"],
            resolution_status="RESOLVED",
            approval_state="APPROVED",
            provenance="FORTISIEM_SUPERVISOR_READONLY_PGSQL",
            source="FORTISIEM_BATCH_IMPORT",
            source_revision="ph_group_version:1025",
            version_or_snapshot="v1025",
            metadata_json={"verification_status": "VERIFIED_COMPLETE"},
        ),
        SimpleNamespace(
            siem_instance_id="default",
            dependency_identifier="Group@PH_SYS_DEVICE_FIREWALL",
            organization_scope="GDC_NOC",
            scope_resolution_policy="TENANT_UNION_GLOBAL",
            membership_available=True,
            members_json=["45.64.199.219"],
            resolution_status="RESOLVED",
            approval_state="APPROVED",
            provenance="FORTISIEM_SUPERVISOR_READONLY_PGSQL",
            source="FORTISIEM_BATCH_IMPORT",
            source_revision="ph_group_version:1025",
            version_or_snapshot="v1025",
            metadata_json={"verification_status": "VERIFIED_COMPLETE"},
        ),
        SimpleNamespace(
            siem_instance_id="default",
            dependency_identifier="Group@PH_SYS_DEVICE_FSM",
            organization_scope="Super",
            scope_resolution_policy="TENANT_ONLY",
            membership_available=True,
            members_json=["172.26.26.31", "172.26.26.41", "172.26.26.42"],
            resolution_status="RESOLVED",
            approval_state="APPROVED",
            provenance="FORTISIEM_SUPERVISOR_READONLY_PGSQL",
            source="FORTISIEM_BATCH_IMPORT",
            source_revision="ph_group_version:1025",
            version_or_snapshot="v1025",
            metadata_json={"verification_status": "VERIFIED_COMPLETE", "source_org_name": "Super"},
        ),
    ]

    demo_res = resolve_tenant_dependencies_from_rows(rows, siem_instance_id="default", tenant_scope="Demo-SOC")
    assert demo_res.resolved_map["Group@PH_SYS_DEVICE_FIREWALL"] == ["172.26.31.254", "172.27.31.254"]
    assert "45.64.199.219" not in str(demo_res.resolved_map)
    assert "Group@PH_SYS_DEVICE_FSM" not in demo_res.resolved_map  # Super did not leak into Demo-SOC

    super_res = resolve_tenant_dependencies_from_rows(rows, siem_instance_id="default", tenant_scope="Super")
    assert super_res.resolved_map["Group@PH_SYS_DEVICE_FSM"] == ["172.26.26.31", "172.26.26.41", "172.26.26.42"]

    global_res = resolve_tenant_dependencies_from_rows(rows, siem_instance_id="default", tenant_scope="GLOBAL")
    assert "Group@PH_SYS_DEVICE_FIREWALL" not in global_res.resolved_map
    assert "Group@PH_SYS_DEVICE_FSM" not in global_res.resolved_map

    ambig_res = resolve_tenant_dependencies_from_rows(rows, siem_instance_id="default", tenant_scope="Demo-SOC,GDC_NOC")
    assert ambig_res.resolved_map == {}
    assert "__TENANT_SCOPE__" in ambig_res.unresolved_conflicts

    siem_b_res = resolve_tenant_dependencies_from_rows(rows, siem_instance_id="siem-b", tenant_scope="Demo-SOC")
    assert siem_b_res.resolved_map == {}


@pytest.mark.asyncio
async def test_prompt_never_injects_large_dependency_member_lists():
    """Prompt construction for 20,359-member ConfigChange stays compact and never dumps the raw list."""
    from app.schemas.dynamic_rule_contract import DynamicRuleContract

    export = _load_fsd10_export()
    cc_item = next(i for i in export["verdictum_import_items"] if i["dependency_identifier"] == "Group@PH_SYS_EVENT_ConfigChange")
    pub_dns_item = next(i for i in export["verdictum_import_items"] if i["dependency_identifier"] == "Group@PH_SYS_NETWORK_PUBLIC_DNS")

    from app.models.incident import Incident

    rule = Rule(
        id="rule-cc",
        rule_id="PH_RULE_CC",
        name="Config Change Test",
        event_type="PH_RULE_CC",
        severity="MEDIUM",
        status="ACTIVE",
        source_type="AUTHORITATIVE_XML",
        parse_status="EXECUTABLE",
        dependency_status="RESOLVED",
        current_version_number=1,
        pattern_logic="IF eventType IN Group@PH_SYS_EVENT_ConfigChange AND destIpAddr NOT IN Group@PH_SYS_NETWORK_PUBLIC_DNS GROUP BY srcIpAddr Time window: 5m",
        raw_rule_text="",
        description="Test ConfigChange",
        remediation="Investigate",
    )
    raw_evs = [
        {"eventType": cc_item["members"][0], "srcIpAddr": "10.1.1.5", "destIpAddr": "10.2.2.2", "eventReceiveTimestamp": 1730000000000},
    ]
    inc = Incident(
        incident_id="999001",
        title="Test ConfigChange",
        customer="Demo-SOC",
        event_type="PH_RULE_CC",
        severity="MEDIUM",
        reporting_ip="172.26.26.50",
        first_seen_epoch=1730000000,
        last_seen_epoch=1730000000,
        source_ip="10.1.1.5",
        raw_payload={"events": raw_evs, "incidentCount": 1, "receiveTime": 1730000000000},
    )
    inc.events = []
    resolved_deps = {
        "Group@PH_SYS_EVENT_ConfigChange": cc_item["members"],
        "Group@PH_SYS_NETWORK_PUBLIC_DNS": pub_dns_item["members"],
    }
    contract = DynamicRuleContract(
        contract_id="DRC-PH_RULE_CC",
        fortisiem_rule_id="PH_RULE_CC",
        rule_name="Config Change Test",
        rule_definition_hash="abc123",
        rule_archetype="GENERIC_UNKNOWN",
        detection_objective="Detect unauthorized configuration change.",
        contract_hash="ch-123",
    )
    pkg = IntelligencePackageBuilder.build_package(
        incident_id="999001",
        incident_metadata={"incident_id": "999001", "customer": "Demo-SOC", "incidentCount": 1},
        raw_events=raw_evs,
        rule_id="PH_RULE_CC",
        rule_name="Config Change Test",
        rule_version="1",
        rule_text=rule.pattern_logic,
        dynamic_contract=contract,
        resolved_dependencies=resolved_deps,
    )
    assert pkg.correlation_execution.deterministic_summary.get("dependency_predicate_evaluations")

    composed = await UniversalPromptEngine.compose_prompt(
        mode="MODE_B",
        incident=inc,
        rule=rule,
        contract=contract,
        resolved_dependencies=resolved_deps,
        prebuilt_intel_package=pkg,
        candidate_profile="AIS41-C4-CANDIDATE",
    )
    prompt_blob = composed["sys_prompt"] + "\n" + composed["user_content"]
    assert len(prompt_blob) < 40_000
    assert cc_item["members"][1000] not in prompt_blob
    assert pub_dns_item["members"][500] not in prompt_blob
    assert "Group@PH_SYS_EVENT_ConfigChange" in prompt_blob
    assert "Dependency Predicate Evaluations" in composed["sys_prompt"]


@pytest.mark.asyncio
async def test_batch_import_idempotency_atomic_rollback_and_snapshot_rollback():
    """Tests transactional atomic rollback, idempotent batch import, snapshot rollback, and cohort audit."""
    from fastapi import HTTPException
    from starlette.requests import Request
    from app.api.rules import (
        DependencyBatchImportRequest,
        DependencyBatchItem,
        DependencyRollbackRequest,
        import_rule_dependencies_batch,
        rollback_rule_dependency,
    )

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    admin_user = SimpleNamespace(
        id="admin-1",
        username="fsd11-admin",
        role="Administrator",
        customer=None,
        organization_scope=None,
    )
    fake_req = Request({"type": "http", "client": ("127.0.0.1", 0), "headers": []})

    export = _load_fsd10_export()
    all_items = [DependencyBatchItem(**it) for it in export["verdictum_import_items"]]

    async with session_maker() as db:
        # 1. Atomic rollback when an invalid item is present in batch
        bad_item = DependencyBatchItem(
            dependency_identifier="Group@PH_SYS_NETWORK_BAD",
            dependency_type="NETWORK_GROUP",
            organization_scope="GLOBAL",
            scope_resolution_policy="GLOBAL_FALLBACK",
            provenance="FORTISIEM_SUPERVISOR_READONLY_PGSQL",
            source_revision="ph_group_version:1025",
            version_or_snapshot="fortisiem-7.6.1-gv1025",
            members=["not-an-ip-address"],
        )
        with pytest.raises(HTTPException) as exc_info:
            await import_rule_dependencies_batch(
                DependencyBatchImportRequest(items=[all_items[0], bad_item], atomic=True),
                fake_req,
                current_user=admin_user,
                db=db,
            )
        assert exc_info.value.status_code == 400
        assert (await db.execute(select(RuleDependency))).scalars().all() == []

        # 2. Full 25-record authoritative batch import
        res1 = await import_rule_dependencies_batch(
            DependencyBatchImportRequest(items=all_items, atomic=True),
            fake_req,
            current_user=admin_user,
            db=db,
        )
        assert res1["resolved_count"] == 25
        assert res1["error_count"] == 0
        assert res1["rolled_back"] is False

        # Verify timezone-aware ISO timestamps were normalized to naive UTC for PostgreSQL compatibility
        any_dep = (await db.execute(select(RuleDependency).where(RuleDependency.dependency_identifier == "Group@PH_SYS_EVENT_BiNetflowTraffic"))).scalar_one()
        assert any_dep.extracted_at is not None and any_dep.extracted_at.tzinfo is None

        # 3. Idempotent re-import produces unchanged_count == 25
        res2 = await import_rule_dependencies_batch(
            DependencyBatchImportRequest(items=all_items, atomic=True),
            fake_req,
            current_user=admin_user,
            db=db,
        )
        assert res2["resolved_count"] == 25
        assert res2["unchanged_count"] == 25

        # 4. Update & rollback snapshot version test
        fw_demo_v2 = DependencyBatchItem(
            dependency_identifier="Group@PH_SYS_DEVICE_FIREWALL",
            dependency_type="DEVICE_GROUP",
            organization_scope="Demo-SOC",
            scope_resolution_policy="TENANT_UNION_GLOBAL",
            provenance="FORTISIEM_SUPERVISOR_READONLY_PGSQL",
            source_revision="ph_group_version:1026",
            version_or_snapshot="fortisiem-7.6.1-gv1026",
            members=["172.26.31.254"],
        )
        await import_rule_dependencies_batch(
            DependencyBatchImportRequest(items=[fw_demo_v2], atomic=True),
            fake_req,
            current_user=admin_user,
            db=db,
        )
        fw_row = (
            await db.execute(
                select(RuleDependency).where(
                    RuleDependency.dependency_identifier == "Group@PH_SYS_DEVICE_FIREWALL",
                    RuleDependency.organization_scope == "Demo-SOC",
                )
            )
        ).scalar_one()
        assert fw_row.members_json == ["172.26.31.254"]

        rb = await rollback_rule_dependency(
            fw_row.id,
            fake_req,
            req=DependencyRollbackRequest(),
            current_user=admin_user,
            db=db,
        )
        assert rb["success"] is True
        assert rb["members_count"] == 2

        # 5. Audit logs exist
        audits = (await db.execute(select(AuditLog))).scalars().all()
        actions = {a.action for a in audits}
        assert "RULE_DEPENDENCY_BATCH_IMPORT_ROLLED_BACK" in actions
        assert "RULE_DEPENDENCY_BATCH_IMPORT" in actions
        assert "RULE_DEPENDENCY_ROLLED_BACK" in actions

        # 6. Verify cohort authenticity recognizes authoritative PGSQL provenance & VERIFIED_EMPTY
        cohort = BenchmarkCohort(
            id="c1",
            cohort_key="AIS_4_1_DEV20",
            name="DEV20",
            version="4.1",
            is_frozen=True,
            required_reviewers=1,
            excluded_from_learning=True,
        )
        db.add(cohort)
        rule = Rule(
            id="r1",
            rule_id="R-TEST-DNS",
            event_type="R-TEST-DNS",
            name="DNS + Empty + CC",
            pattern_logic="IF eventType IN Group@PH_SYS_EVENT_ConfigChange AND destIpAddr NOT IN Group@PH_SYS_NETWORK_GUEST AND appName IN Group@PH_SYS_APP_DNS_SERVER GROUP BY srcIpAddr",
            source_type="AUTHORITATIVE_XML",
        )
        db.add(rule)
        db.add(
            BenchmarkCohortItem(
                id="ci1",
                cohort_id="c1",
                fortisiem_incident_id="1001",
                rule_id="R-TEST-DNS",
                customer="Demo-SOC",
            )
        )
        await db.commit()

        audit = await FortiSIEMService.verify_cohort_dependency_authenticity(db, "AIS_4_1_DEV20")
        assert audit["total_required"] == 3
        assert audit["unresolved_count"] == 0
        assert audit["authoritative_group_count"] == 3
        by_id = {v["dependency_identifier"]: v for v in audit["verifications"]}
        assert by_id["Group@PH_SYS_NETWORK_GUEST"]["completeness_status"] == "AUTHORITATIVE_VERIFIED_EMPTY"
        assert by_id["Group@PH_SYS_APP_DNS_SERVER"]["completeness_status"] == "AUTHORITATIVE_COMPLETE"

    await engine.dispose()
