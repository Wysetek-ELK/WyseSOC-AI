"""
AIS 3.6a Phase I — Mandatory Regression Test Matrix.

Covers:
A. Typed IPv4/IPv6, CIDR, IP-Range, and String Membership Tests
B. Bounded Nested Group@ Expansion & Safety Limits
C. Tenant-Specific Dependency Selection, Policy Precedence & Isolation
D. Offline Dependency Validation, Import Rejection & Synthetic Fixture Isolation
E. Readiness vs Runtime Consistency Across APIs and Engine
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.incident import Incident
from app.models.rule import Rule
from app.models.rule_versioning import RuleDependency, RuleVersion
from app.models.user import User
from app.schemas.intelligence_package import (
    FieldValueState,
    NormalizedEventEvidence,
    PopulationCompletenessResult,
    PopulationStatus,
    ThreeValuedStatus,
    canonical_sha256,
)
from app.services.dependency_resolution_service import (
    OfflineDependencyValidator,
    resolve_tenant_dependencies_from_rows,
)
from app.services.deterministic_cache import DeterministicCacheService
from app.services.deterministic_rule_engine import (
    BoolNode,
    DeterministicRuleEngine,
    RuleExpressionParser,
    classify_rule_support,
    eval_ast_3vl,
    expand_group_dependencies,
)
from app.services.intelligence_package_builder import IntelligencePackageBuilder
from app.utils.security import create_access_token, get_password_hash

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "ais_3_6a_synthetic_dependencies.json"


def _ev(
    *,
    src_ip: str | None = "10.0.0.1",
    event_type: str = "Net-Flow-Permit",
    extra_attrs: dict | None = None,
) -> NormalizedEventEvidence:
    fa = {"normalized_event_type": FieldValueState.VERIFIED}
    if src_ip is not None:
        fa["source_ip"] = FieldValueState.VERIFIED
    return NormalizedEventEvidence(
        evidence_id="EV-1",
        incident_id="INC-MATRIX-1",
        raw_event_ref="raw-1",
        raw_event_hash="h1",
        normalized_event_type=event_type,
        source_ip=src_ip,
        event_receive_timestamp_ms=1796000000000,
        field_availability=fa,
        raw_attributes=extra_attrs or {},
    )


def _eval_pred(attr: str, op: str, values: list[str], ev: NormalizedEventEvidence, deps: dict | None = None) -> ThreeValuedStatus:
    node = BoolNode(
        op="PREDICATE",
        attribute=attr,
        operator=op,
        values=values,
        dependency_ref=next((v for v in values if str(v).startswith("Group@")), None),
    )
    return eval_ast_3vl(node, ev, resolved_dependencies=deps)


# =============================================================================
# A. IP MEMBERSHIP TESTS
# =============================================================================


def test_ip_membership_ipv4_ipv6_cidr_ranges_and_boundaries():
    # Exact IPv4 match & non-match
    assert _eval_pred("source_ip", "IN", ["10.1.2.3", "10.1.2.4"], _ev(src_ip="10.1.2.3")) == ThreeValuedStatus.SATISFIED
    assert _eval_pred("source_ip", "IN", ["10.1.2.3", "10.1.2.4"], _ev(src_ip="10.1.2.5")) == ThreeValuedStatus.NOT_SATISFIED
    assert _eval_pred("source_ip", "NOT_IN", ["10.1.2.3"], _ev(src_ip="10.1.2.3")) == ThreeValuedStatus.NOT_SATISFIED
    assert _eval_pred("source_ip", "NOT_IN", ["10.1.2.3"], _ev(src_ip="10.1.2.5")) == ThreeValuedStatus.SATISFIED

    # Exact IPv6 canonical equivalence
    assert _eval_pred("source_ip", "IN", ["2001:db8::1"], _ev(src_ip="2001:0db8:0000:0000:0000:0000:0000:0001")) == ThreeValuedStatus.SATISFIED
    assert _eval_pred("source_ip", "EQUALS", ["2001:db8::1"], _ev(src_ip="2001:0db8::0:1")) == ThreeValuedStatus.SATISFIED

    # IPv4 CIDR inclusion, exclusion, and network/broadcast boundary addresses
    assert _eval_pred("source_ip", "IN", ["10.0.1.0/24"], _ev(src_ip="10.0.1.0")) == ThreeValuedStatus.SATISFIED
    assert _eval_pred("source_ip", "IN", ["10.0.1.0/24"], _ev(src_ip="10.0.1.255")) == ThreeValuedStatus.SATISFIED
    assert _eval_pred("source_ip", "IN", ["10.0.1.0/24"], _ev(src_ip="10.0.0.255")) == ThreeValuedStatus.NOT_SATISFIED
    assert _eval_pred("source_ip", "IN", ["10.0.1.0/24"], _ev(src_ip="10.0.2.0")) == ThreeValuedStatus.NOT_SATISFIED

    # IPv6 CIDR inclusion & exclusion
    assert _eval_pred("source_ip", "IN", ["2001:db8::/32"], _ev(src_ip="2001:db8:ffff::1")) == ThreeValuedStatus.SATISFIED
    assert _eval_pred("source_ip", "IN", ["2001:db8::/32"], _ev(src_ip="2001:db9::1")) == ThreeValuedStatus.NOT_SATISFIED

    # Single-address networks (/32 and /128)
    assert _eval_pred("source_ip", "IN", ["10.5.5.5/32"], _ev(src_ip="10.5.5.5")) == ThreeValuedStatus.SATISFIED
    assert _eval_pred("source_ip", "IN", ["10.5.5.5/32"], _ev(src_ip="10.5.5.6")) == ThreeValuedStatus.NOT_SATISFIED
    assert _eval_pred("source_ip", "IN", ["2001:db8::5/128"], _ev(src_ip="2001:db8::5")) == ThreeValuedStatus.SATISFIED

    # Inclusive IP-range boundaries
    rng = ["192.168.10.10-192.168.10.50"]
    assert _eval_pred("source_ip", "IN", rng, _ev(src_ip="192.168.10.10")) == ThreeValuedStatus.SATISFIED
    assert _eval_pred("source_ip", "IN", rng, _ev(src_ip="192.168.10.50")) == ThreeValuedStatus.SATISFIED
    assert _eval_pred("source_ip", "IN", rng, _ev(src_ip="192.168.10.9")) == ThreeValuedStatus.NOT_SATISFIED
    assert _eval_pred("source_ip", "IN", rng, _ev(src_ip="192.168.10.51")) == ThreeValuedStatus.NOT_SATISFIED
    assert _eval_pred("source_ip", "IN", ["10.0.0.1 TO 10.0.0.5"], _ev(src_ip="10.0.0.3")) == ThreeValuedStatus.SATISFIED

    # Mixed IPv4 + IPv6 valid list
    mixed = ["10.0.0.0/8", "2001:db8::/32", "192.168.5.5"]
    assert _eval_pred("source_ip", "IN", mixed, _ev(src_ip="2001:db8::42")) == ThreeValuedStatus.SATISFIED
    assert _eval_pred("source_ip", "IN", mixed, _ev(src_ip="172.16.0.1")) == ThreeValuedStatus.NOT_SATISFIED


def test_ip_membership_invalid_reversed_empty_missing_and_string_compat():
    # Reversed range -> UNKNOWN for both IN and NOT_IN and RANGE/NOT_RANGE
    assert _eval_pred("source_ip", "IN", ["192.168.10.50-192.168.10.10"], _ev(src_ip="192.168.10.20")) == ThreeValuedStatus.UNKNOWN
    assert _eval_pred("source_ip", "NOT_IN", ["192.168.10.50-192.168.10.10"], _ev(src_ip="192.168.10.20")) == ThreeValuedStatus.UNKNOWN
    assert _eval_pred("source_ip", "RANGE", ["192.168.10.50", "192.168.10.10"], _ev(src_ip="192.168.10.20")) == ThreeValuedStatus.UNKNOWN
    assert _eval_pred("source_ip", "NOT_RANGE", ["192.168.10.50", "192.168.10.10"], _ev(src_ip="192.168.10.20")) == ThreeValuedStatus.UNKNOWN

    # Invalid observed IP -> UNKNOWN for IN and NOT_IN
    assert _eval_pred("source_ip", "IN", ["10.0.0.0/8"], _ev(src_ip="not-an-ip")) == ThreeValuedStatus.UNKNOWN
    assert _eval_pred("source_ip", "NOT_IN", ["10.0.0.0/8"], _ev(src_ip="not-an-ip")) == ThreeValuedStatus.UNKNOWN

    # Invalid CIDRs (host bits set / out-of-range prefix) & mixed-family range -> UNKNOWN
    assert _eval_pred("source_ip", "IN", ["10.20.30.100/29"], _ev(src_ip="10.20.30.105")) == ThreeValuedStatus.UNKNOWN
    assert _eval_pred("source_ip", "NOT_IN", ["10.0.0.0/33"], _ev(src_ip="10.0.0.1")) == ThreeValuedStatus.UNKNOWN
    assert _eval_pred("source_ip", "IN", ["10.0.0.1-2001:db8::1"], _ev(src_ip="10.0.0.2")) == ThreeValuedStatus.UNKNOWN

    # Sound partial match: match on valid CIDR even if sibling entry is malformed -> SATISFIED (IN) / NOT_SATISFIED (NOT_IN)
    assert _eval_pred("source_ip", "IN", ["10.0.0.0/8", "bad-cidr/99"], _ev(src_ip="10.1.1.1")) == ThreeValuedStatus.SATISFIED
    assert _eval_pred("source_ip", "NOT_IN", ["10.0.0.0/8", "bad-cidr/99"], _ev(src_ip="10.1.1.1")) == ThreeValuedStatus.NOT_SATISFIED
    assert _eval_pred("source_ip", "NOT_IN", ["10.0.0.0/8", "bad-cidr/99"], _ev(src_ip="192.168.1.1")) == ThreeValuedStatus.UNKNOWN

    # Empty verified list vs missing Group@ membership
    assert _eval_pred("source_ip", "IN", ["Group@PH_SYS_EMPTY"], _ev(src_ip="10.0.0.1"), {"Group@PH_SYS_EMPTY": []}) == ThreeValuedStatus.NOT_SATISFIED
    assert _eval_pred("source_ip", "NOT_IN", ["Group@PH_SYS_EMPTY"], _ev(src_ip="10.0.0.1"), {"Group@PH_SYS_EMPTY": []}) == ThreeValuedStatus.SATISFIED
    assert _eval_pred("source_ip", "IN", ["Group@PH_SYS_MISSING"], _ev(src_ip="10.0.0.1"), {}) == ThreeValuedStatus.UNKNOWN
    assert _eval_pred("source_ip", "NOT_IN", ["Group@PH_SYS_MISSING"], _ev(src_ip="10.0.0.1"), {}) == ThreeValuedStatus.UNKNOWN

    # Ordinary non-IP string attribute compatibility (must NOT treat string like IP/CIDR)
    ev_str = _ev(extra_attrs={"appName": "10.0.0.5", "deviceName": "fw-01"})
    assert _eval_pred("appname", "IN", ["10.0.0.0/8"], ev_str) == ThreeValuedStatus.NOT_SATISFIED
    assert _eval_pred("appname", "IN", ["10.0.0.5"], ev_str) == ThreeValuedStatus.SATISFIED
    assert _eval_pred("devicename", "IN", ["FW-01"], ev_str) == ThreeValuedStatus.SATISFIED


# =============================================================================
# B. NESTED GROUP TESTS
# =============================================================================


def test_nested_group_expansion_levels_cycles_bounds_and_expressions():
    # Direct + 3-level + duplicate elimination + deterministic ordering + diamond DAG
    deps = {
        "Group@PH_SYS_ROOT": ["10.0.0.1", "Group@PH_SYS_L1A", "Group@PH_SYS_L1B"],
        "Group@PH_SYS_L1A": ["Group@PH_SYS_L2", "10.0.0.2"],
        "Group@PH_SYS_L1B": ["Group@PH_SYS_L2", "10.0.0.1"],  # duplicate leaf + diamond to L2
        "Group@PH_SYS_L2": ["10.0.0.3", "10.0.0.2"],
    }
    res1 = expand_group_dependencies(["Group@PH_SYS_ROOT"], deps)
    res2 = expand_group_dependencies(["Group@PH_SYS_ROOT"], deps)
    assert res1.is_complete is True
    assert res1.members == ["10.0.0.1", "10.0.0.3", "10.0.0.2"]
    assert res1.members == res2.members

    # Missing child group detected in both parser and evaluator
    deps_missing = {"Group@PH_SYS_ROOT": ["Group@PH_SYS_MISSING_CHILD", "10.0.0.1"]}
    ast_missing = RuleExpressionParser.parse("R1", "IF srcIpAddr NOT IN (Group@PH_SYS_ROOT)", resolved_dependencies=deps_missing)
    assert "Group@PH_SYS_MISSING_CHILD" in ast_missing.unresolved_dependencies
    assert _eval_pred("source_ip", "NOT_IN", ["Group@PH_SYS_ROOT"], _ev(src_ip="192.168.1.1"), deps_missing) == ThreeValuedStatus.UNKNOWN

    # Cyclic references (A -> B -> A)
    deps_cycle = {
        "Group@PH_SYS_A": ["Group@PH_SYS_B"],
        "Group@PH_SYS_B": ["Group@PH_SYS_A"],
    }
    exp_cyc = expand_group_dependencies(["Group@PH_SYS_A"], deps_cycle)
    assert exp_cyc.is_complete is False
    assert exp_cyc.cycles
    ast_cyc = RuleExpressionParser.parse("R2", "IF srcIpAddr IN (Group@PH_SYS_A)", resolved_dependencies=deps_cycle)
    assert "Group@PH_SYS_A" in ast_cyc.unresolved_dependencies

    # Maximum recursion depth exceeded
    deep = {f"Group@PH_SYS_D{i}": [f"Group@PH_SYS_D{i+1}"] for i in range(15)}
    deep["Group@PH_SYS_D15"] = ["10.0.0.1"]
    exp_deep = expand_group_dependencies(["Group@PH_SYS_D0"], deep, max_depth=5)
    assert exp_deep.depth_exceeded is True
    assert exp_deep.is_complete is False

    # Maximum expanded member limit exceeded
    big = {"Group@PH_SYS_BIG": [f"10.0.{i // 250}.{i % 250}" for i in range(50)]}
    exp_big = expand_group_dependencies(["Group@PH_SYS_BIG"], big, max_members=10)
    assert exp_big.member_limit_exceeded is True
    assert exp_big.is_complete is False

    # Unsupported inclusion/exclusion expressions
    deps_unsup = {"Group@PH_SYS_EXPR": ["NOT Group@PH_SYS_OTHER"]}
    exp_unsup = expand_group_dependencies(["Group@PH_SYS_EXPR"], deps_unsup)
    assert exp_unsup.is_complete is False
    assert exp_unsup.unsupported_expressions
    assert _eval_pred("source_ip", "IN", ["Group@PH_SYS_EXPR"], _ev(src_ip="10.0.0.1"), deps_unsup) == ThreeValuedStatus.UNKNOWN


# =============================================================================
# C. TENANT ISOLATION TESTS
# =============================================================================


def test_tenant_scope_resolution_precedence_and_unknown_inheritance():
    def _row(scope: str, members: list[str], policy: str = "UNSPECIFIED", dep_id: str = "Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET") -> RuleDependency:
        return RuleDependency(
            id=f"id-{scope}-{dep_id}",
            dependency_identifier=dep_id,
            dependency_type="REFERENCE_LIST",
            siem_instance_id="default",
            organization_scope=scope,
            scope_resolution_policy=policy,
            membership_available=True,
            members_json=members,
            version_or_snapshot=f"snap-{scope}",
            provenance="ADMIN_VERIFIED_EXPORT",
            resolution_status="RESOLVED",
            approval_state="APPROVED",
        )

    # 1. Verified GLOBAL fallback when only GLOBAL row exists
    only_global = [_row("GLOBAL", ["10.0.0.0/8"], policy="GLOBAL_FALLBACK")]
    assert resolve_tenant_dependencies_from_rows(only_global, tenant_scope="GDC_NOC").resolved_map["Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET"] == ["10.0.0.0/8"]

    # 2. Unknown inheritance when BOTH GLOBAL and tenant exist with UNSPECIFIED policy -> fail closed!
    both_unspec = [_row("GDC_NOC", ["10.50.0.0/16"]), _row("GLOBAL", ["10.0.0.0/8"])]
    res_ambig = resolve_tenant_dependencies_from_rows(both_unspec, tenant_scope="GDC_NOC")
    assert "Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET" not in res_ambig.resolved_map
    assert "AMBIGUOUS_TENANT_GLOBAL_INHERITANCE" in res_ambig.unresolved_conflicts["Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET"]

    # 3. Deterministic TENANT_OVERRIDE independent of input row order
    both_override_1 = [_row("GLOBAL", ["10.0.0.0/8"]), _row("GDC_NOC", ["10.50.0.0/16"], policy="TENANT_OVERRIDE")]
    both_override_2 = list(reversed(both_override_1))
    r1 = resolve_tenant_dependencies_from_rows(both_override_1, tenant_scope="GDC_NOC")
    r2 = resolve_tenant_dependencies_from_rows(both_override_2, tenant_scope="GDC_NOC")
    assert r1.resolved_map == r2.resolved_map == {"Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET": ["10.50.0.0/16"]}

    # 4. Deterministic TENANT_UNION_GLOBAL
    both_union = [_row("Demo-SOC", ["172.20.0.0/16"], policy="TENANT_UNION_GLOBAL"), _row("GLOBAL", ["10.0.0.0/8"])]
    r_union = resolve_tenant_dependencies_from_rows(both_union, tenant_scope="Demo-SOC")
    assert r_union.resolved_map["Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET"] == ["10.0.0.0/8", "172.20.0.0/16"]

    # 5. Cross-tenant isolation: GDC_NOC never sees Demo-SOC (including nested child)
    cross_rows = [
        _row("GDC_NOC", ["Group@PH_SYS_CHILD_DEMO"], dep_id="Group@PH_SYS_PARENT"),
        _row("Demo-SOC", ["172.20.0.1"], dep_id="Group@PH_SYS_CHILD_DEMO"),
    ]
    gdc_map = resolve_tenant_dependencies_from_rows(cross_rows, tenant_scope="GDC_NOC").resolved_map
    assert "Group@PH_SYS_CHILD_DEMO" not in gdc_map
    assert _eval_pred("source_ip", "IN", ["Group@PH_SYS_PARENT"], _ev(src_ip="172.20.0.1"), gdc_map) == ThreeValuedStatus.UNKNOWN

    # 6. Cache-key tenant & snapshot isolation
    k_gdc = DeterministicCacheService.build_cache_key(
        incident_id="INC-1", evidence_hash="eh", rule_definition_hash="rh",
        normalization_version="3.2a.1", evaluator_version="3.6.0", context_version="cv1",
        governance_policy_version="3.5.0", tenant_scope="GDC_NOC", dependency_snapshot_hash=r1.snapshot_digest,
    )
    k_demo = DeterministicCacheService.build_cache_key(
        incident_id="INC-1", evidence_hash="eh", rule_definition_hash="rh",
        normalization_version="3.2a.1", evaluator_version="3.6.0", context_version="cv1",
        governance_policy_version="3.5.0", tenant_scope="Demo-SOC", dependency_snapshot_hash=r_union.snapshot_digest,
    )
    assert k_gdc != k_demo


@pytest.mark.asyncio
async def test_api_tenant_isolation_and_readiness_consistency(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_token: str,
):
    # Create tenant-scoped GDC_NOC admin & analyst users
    gdc_admin = User(
        id="u-gdc-admin",
        username="gdc_admin",
        email="gdc_admin@example.com",
        hashed_password=get_password_hash("Pass123!"),
        role="Administrator",
        customer="GDC_NOC",
        is_active=True,
    )
    db_session.add(gdc_admin)
    rule = Rule(
        id="r-global-scan",
        rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT",
        name="Heavy TCP Scan",
        event_type="PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT",
        severity="HIGH",
        status="ACTIVE",
        source_type="AUTHORITATIVE_XML",
        parse_status="DEPENDENCY_REQUIRED",
        dependency_status="UNRESOLVED_DEPENDENCIES",
        execution_eligibility="BLOCKED_MISSING_DEPENDENCY",
        siem_instance_id="default",
        organization_scope="GLOBAL",
        pattern_logic="IF srcIpAddr IN (Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET)\nWHERE COUNT(*)>=1\nGROUP BY srcIpAddr\nTime window: 300s",
    )
    rv = RuleVersion(
        id="rv-global-1",
        rule_db_id=rule.id,
        version_number=1,
        original_xml="<Rule/>",
        raw_artifact_sha256="a" * 64,
        canonical_definition_sha256="b" * 64,
        parse_status="DEPENDENCY_REQUIRED",
        dependency_status="UNRESOLVED_DEPENDENCIES",
        execution_eligibility="BLOCKED_MISSING_DEPENDENCY",
        is_active=True,
    )
    dep_gdc = RuleDependency(
        id="dep-gdc-1",
        dependency_identifier="Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET",
        dependency_type="REFERENCE_LIST",
        siem_instance_id="default",
        organization_scope="GDC_NOC",
        membership_available=False,
        resolution_status="UNRESOLVED",
        referencing_rule_count=1,
        referencing_event_types_json=["PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT"],
    )
    dep_demo = RuleDependency(
        id="dep-demo-1",
        dependency_identifier="Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET",
        dependency_type="REFERENCE_LIST",
        siem_instance_id="default",
        organization_scope="Demo-SOC",
        membership_available=True,
        members_json=["172.20.0.0/16"],
        version_or_snapshot="snap-demo-1",
        provenance="ADMIN_VERIFIED_EXPORT",
        resolution_status="RESOLVED",
        approval_state="APPROVED",
        referencing_rule_count=1,
        referencing_event_types_json=["PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT"],
    )
    inc_gdc = Incident(
        id="inc-gdc-tenant",
        incident_id="INC-GDC-10",
        rule_id=rule.id,
        event_type="PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT",
        customer="GDC_NOC",
    )
    inc_demo = Incident(
        id="inc-demo-tenant",
        incident_id="INC-DEMO-10",
        rule_id=rule.id,
        event_type="PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT",
        customer="Demo-SOC",
    )
    db_session.add_all([rule, rv, dep_gdc, dep_demo, inc_gdc, inc_demo])
    await db_session.flush()
    rule.current_version_id = rv.id
    await db_session.commit()

    gdc_token = create_access_token({"sub": gdc_admin.id, "username": gdc_admin.username, "role": gdc_admin.role})
    gdc_headers = {"Authorization": f"Bearer {gdc_token}"}

    # GDC_NOC user cannot list Demo-SOC dependency or see it in rule detail
    deps_res = await client.get("/api/rules/dependencies", headers=gdc_headers)
    assert deps_res.status_code == 200
    assert all(it["organization_scope"] != "Demo-SOC" for it in deps_res.json()["items"])

    det_res = await client.get(f"/api/rules/{rule.event_type}", headers=gdc_headers)
    assert det_res.status_code == 200
    assert all(d["organization_scope"] != "Demo-SOC" for d in det_res.json()["dependencies"])

    # Cross-tenant resolve MUST return 403
    cross_resolve = await client.post(
        "/api/rules/dependencies/dep-demo-1/resolve",
        json={"members": ["172.20.0.0/16"]},
        headers=gdc_headers,
    )
    assert cross_resolve.status_code == 403

    # GDC_NOC resolves its own tenant dependency -> global rule MUST remain DEPENDENCY_REQUIRED globally
    ok_resolve = await client.post(
        "/api/rules/dependencies/dep-gdc-1/resolve",
        json={"members": ["10.50.0.0/16"], "scope_resolution_policy": "TENANT_OVERRIDE"},
        headers=gdc_headers,
    )
    assert ok_resolve.status_code == 200
    await db_session.refresh(rule)
    await db_session.refresh(rv)
    assert rule.parse_status == "DEPENDENCY_REQUIRED"  # Not falsely promoted globally!
    assert rv.parse_status == "DEPENDENCY_REQUIRED"  # Immutable version untouched!

    # Runtime tenant context loads GDC_NOC for inc_gdc and Demo-SOC for inc_demo
    d_gdc, _, _ = await IntelligencePackageBuilder.load_fsi_rule_context(db_session, inc_gdc, rule)
    d_demo, _, _ = await IntelligencePackageBuilder.load_fsi_rule_context(db_session, inc_demo, rule)
    assert d_gdc == {"Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET": ["10.50.0.0/16"]}
    assert d_demo == {"Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET": ["172.20.0.0/16"]}

    # Readiness parity between /api/rules/stats and /api/ais32/overview
    stats_res = await client.get("/api/rules/stats", headers={"Authorization": f"Bearer {admin_token}"})
    ov_res = await client.get("/api/ais32/overview", headers={"Authorization": f"Bearer {admin_token}"})
    assert stats_res.status_code == 200 and ov_res.status_code == 200
    assert stats_res.json()["dependency_blocked_rules"] == 1
    assert ov_res.json()["readiness_dimensions"]["dependency_blocked_rules"] == 1


# =============================================================================
# D. DEPENDENCY IMPORT & OFFLINE VALIDATION TESTS
# =============================================================================


@pytest.mark.asyncio
async def test_offline_dependency_validation_synthetic_rejection_and_rollback(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_token: str,
):
    fixtures = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))["fixtures"]
    headers = {"Authorization": f"Bearer {admin_token}"}

    # 1. Synthetic fixture MUST work in explicit allow_synthetic=True offline unit mode
    net_fx = fixtures["network_group_membership"]
    ok_offline = OfflineDependencyValidator.validate_payload(net_fx, allow_synthetic=True, strict_provenance=True)
    assert ok_offline["valid"] is True

    # 2. Production validation MUST reject SYNTHETIC_TEST_ONLY fixtures
    prod_rej = OfflineDependencyValidator.validate_payload(net_fx, allow_synthetic=False, strict_provenance=True)
    assert prod_rej["valid"] is False
    assert any("SYNTHETIC_TEST_DATA_REJECTED" in e for e in prod_rej["errors"])

    # 3. Invalid network fixture detected cleanly
    inv_res = OfflineDependencyValidator.validate_payload(fixtures["invalid_values_fixture"], allow_synthetic=True)
    assert inv_res["valid"] is False
    assert len(inv_res["errors"]) >= 4

    # 4. Missing provenance, bad member types, checksum mismatch, cyclic groups rejected
    bad_prov = OfflineDependencyValidator.validate_payload({
        "dependency_identifier": "Group@PH_SYS_EVENT_TEST",
        "dependency_type": "EVENT_GROUP",
        "organization_scope": "GLOBAL",
        "provenance": "",
        "members": ["Evt-1"],
    })
    assert bad_prov["valid"] is False
    assert "MISSING_PROVENANCE" in bad_prov["errors"]

    bad_type = OfflineDependencyValidator.validate_payload({
        "dependency_identifier": "Group@PH_SYS_EVENT_TEST",
        "dependency_type": "EVENT_GROUP",
        "organization_scope": "GLOBAL",
        "provenance": "ADMIN_VERIFIED_EXPORT",
        "members": [{"bad": "dict"}],
    })
    assert bad_type["valid"] is False
    assert any("INVALID_MEMBER_TYPE" in e for e in bad_type["errors"])

    bad_sum = OfflineDependencyValidator.validate_payload({
        "dependency_identifier": "Group@PH_SYS_EVENT_TEST",
        "dependency_type": "EVENT_GROUP",
        "organization_scope": "GLOBAL",
        "provenance": "ADMIN_VERIFIED_EXPORT",
        "members": ["Evt-1"],
        "membership_checksum": "0" * 64,
    })
    assert bad_sum["valid"] is False
    assert any("MEMBERSHIP_CHECKSUM_MISMATCH" in e for e in bad_sum["errors"])

    # 5. Live API endpoints: /validate-offline never persists; /resolve rejects synthetic & rolls back
    dep = RuleDependency(
        id="dep-rollback-1",
        dependency_identifier="Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET",
        dependency_type="REFERENCE_LIST",
        siem_instance_id="default",
        organization_scope="GLOBAL",
        membership_available=False,
        resolution_status="UNRESOLVED",
    )
    db_session.add(dep)
    await db_session.commit()

    val_api = await client.post(
        "/api/rules/dependencies/validate-offline",
        json={
            "dependency_identifier": "Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET",
            "dependency_type": "REFERENCE_LIST",
            "organization_scope": "GLOBAL",
            "provenance": "ADMIN_VERIFIED_EXPORT",
            "members": ["10.0.0.0/8"],
        },
        headers=headers,
    )
    assert val_api.status_code == 200
    assert val_api.json()["valid"] is True
    assert val_api.json()["persisted"] is False
    assert val_api.json()["resolution_status"] == "UNRESOLVED"

    # Reject synthetic import via /resolve and verify DB unchanged
    synth_res = await client.post(
        f"/api/rules/dependencies/{dep.id}/resolve",
        json={"members": ["192.0.2.0/24"], "provenance": "SYNTHETIC_TEST_ONLY"},
        headers=headers,
    )
    assert synth_res.status_code == 400
    await db_session.refresh(dep)
    assert dep.membership_available is False
    assert dep.resolution_status == "UNRESOLVED"
    assert dep.members_json is None

    # Stage-only validation via /resolve leaves resolution_status == UNRESOLVED
    stage_res = await client.post(
        f"/api/rules/dependencies/{dep.id}/resolve",
        json={"members": ["10.0.0.0/8"], "provenance": "ADMIN_VERIFIED_EXPORT", "stage_only": True},
        headers=headers,
    )
    assert stage_res.status_code == 200
    assert stage_res.json()["resolution_status"] == "UNRESOLVED"
    await db_session.refresh(dep)
    assert dep.membership_available is False
    assert dep.validation_status == "VALIDATED"

    # Synthetic data injected into row list is ALSO ignored by runtime resolver
    synth_row = SimpleNamespace(
        dependency_identifier="Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET",
        siem_instance_id="default",
        organization_scope="GLOBAL",
        membership_available=True,
        members_json=["192.0.2.0/24"],
        resolution_status="RESOLVED",
        approval_state="APPROVED",
        provenance="SYNTHETIC_TEST_ONLY",
        source="SYNTHETIC_TEST_ONLY_FIXTURE",
        effective_from=None,
        effective_until=None,
        scope_resolution_policy="GLOBAL_FALLBACK",
        version_or_snapshot="synth",
        source_revision="synth",
    )
    res_synth = resolve_tenant_dependencies_from_rows([synth_row], tenant_scope="GLOBAL")
    assert res_synth.resolved_map == {}
    assert res_synth.unresolved_conflicts["Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET"] == "SYNTHETIC_FIXTURE_REJECTED"
