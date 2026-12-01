"""
AIS 3.6a Phase A — Reproducible Regression Tests for the Three Deterministic Dependency Defects.

Defect A: Incorrect CIDR and IP-range membership evaluation in IN / NOT_IN.
Defect B: Incomplete nested Group@ expansion (1-hop only, unsound NOT IN on missing child).
Defect C: Incorrect tenant-specific RuleDependency selection & cache key isolation.
"""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.incident import Incident
from app.models.rule import Rule
from app.models.rule_versioning import RuleDependency
from app.schemas.intelligence_package import (
    FieldValueState,
    NormalizedEventEvidence,
    PopulationCompletenessResult,
    PopulationStatus,
    ThreeValuedStatus,
    canonical_sha256,
)
from app.services.deterministic_cache import DeterministicCacheService
from app.services.deterministic_rule_engine import DeterministicRuleEngine
from app.services.intelligence_package_builder import IntelligencePackageBuilder


def _ip_event(src_ip: str, event_type: str = "Net-Flow-Permit") -> NormalizedEventEvidence:
    return NormalizedEventEvidence(
        evidence_id="EV-1",
        incident_id="INC-REPRO-1",
        raw_event_ref="raw-1",
        raw_event_hash="h1",
        normalized_event_type=event_type,
        source_ip=src_ip,
        event_receive_timestamp_ms=1796000000000,
        field_availability={
            "normalized_event_type": FieldValueState.VERIFIED,
            "source_ip": FieldValueState.VERIFIED,
        },
    )


def test_repro_defect_a_cidr_and_ip_range_membership():
    """Defect A: CIDR blocks and IP ranges fail in IN and falsely satisfy NOT_IN."""
    pop = PopulationCompletenessResult(status=PopulationStatus.COMPLETE, supplied_raw_event_count=1)
    rule_text = (
        "IF srcIpAddr NOT IN (Group@PH_SYS_APP_ACCELOPS) "
        "AND srcIpAddr IN (Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET)\n"
        "WHERE COUNT(*) >= 1\n"
        "GROUP BY srcIpAddr\n"
        "Time window: 300s"
    )

    # 1. IPv4 CIDR inclusion in IN and exclusion in NOT_IN
    res_match = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_TEST_CIDR",
        rule_version="1",
        rule_text=rule_text,
        events=[_ip_event("10.20.30.40")],
        population_completeness=pop,
        resolved_dependencies={
            "Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET": ["10.0.0.0/8"],
            "Group@PH_SYS_APP_ACCELOPS": ["10.20.30.100/32"],
        },
    )
    assert res_match.supplied_event_rule_reproduction == ThreeValuedStatus.SATISFIED

    # 2. IPv4 CIDR exclusion failure (10.20.30.105 IS inside 10.20.30.104/29 -> NOT_IN must be NOT_SATISFIED)
    res_excluded = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_TEST_CIDR_EXCL",
        rule_version="1",
        rule_text=rule_text,
        events=[_ip_event("10.20.30.105")],
        population_completeness=pop,
        resolved_dependencies={
            "Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET": ["10.0.0.0/8"],
            "Group@PH_SYS_APP_ACCELOPS": ["10.20.30.104/29"],
        },
    )
    assert res_excluded.supplied_event_rule_reproduction == ThreeValuedStatus.NOT_SATISFIED

    # 3. IPv6 CIDR and inclusive IPv4 range boundaries
    res_v6_range = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_TEST_V6_RANGE",
        rule_version="1",
        rule_text=(
            "IF srcIpAddr IN (Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET)\n"
            "WHERE COUNT(*) >= 1\n"
            "GROUP BY srcIpAddr\n"
            "Time window: 300s"
        ),
        events=[_ip_event("2001:db8:1::5")],
        population_completeness=pop,
        resolved_dependencies={
            "Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET": ["2001:db8::/32", "192.168.10.10-192.168.10.50"],
        },
    )
    assert res_v6_range.supplied_event_rule_reproduction == ThreeValuedStatus.SATISFIED


def test_repro_defect_b_nested_group_expansion():
    """Defect B: Nested Group@ references are only expanded 1 hop and missing children cause unsafe NOT_IN."""
    pop = PopulationCompletenessResult(status=PopulationStatus.COMPLETE, supplied_raw_event_count=1)

    # 1. Nested 2-level group IN evaluation
    res_nested = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_TEST_NESTED",
        rule_version="1",
        rule_text="IF eventType IN (Group@PH_SYS_EVENT_Parent)\nWHERE COUNT(*) >= 1\nGROUP BY srcIpAddr\nTime window: 300s",
        events=[_ip_event("10.0.0.1", event_type="FortiGate-webfilter-block")],
        population_completeness=pop,
        resolved_dependencies={
            "Group@PH_SYS_EVENT_Parent": ["Group@PH_SYS_EVENT_Child"],
            "Group@PH_SYS_EVENT_Child": ["FortiGate-webfilter-block"],
        },
    )
    assert res_nested.supplied_event_rule_reproduction == ThreeValuedStatus.SATISFIED

    # 2. Missing nested child in NOT_IN MUST fail closed to UNKNOWN, never SATISFIED!
    res_missing_child = DeterministicRuleEngine.execute_rule(
        rule_id="PH_RULE_TEST_NESTED_MISSING",
        rule_version="1",
        rule_text="IF eventType NOT IN (Group@PH_SYS_EVENT_Parent)\nWHERE COUNT(*) >= 1\nGROUP BY srcIpAddr\nTime window: 300s",
        events=[_ip_event("10.0.0.1", event_type="FortiGate-webfilter-block")],
        population_completeness=pop,
        resolved_dependencies={
            "Group@PH_SYS_EVENT_Parent": ["Group@PH_SYS_EVENT_MissingChild"],
        },
    )
    assert res_missing_child.supplied_event_rule_reproduction == ThreeValuedStatus.UNKNOWN
    assert res_missing_child.deterministic_status == "UNRESOLVED_DEPENDENCY"


@pytest.mark.asyncio
async def test_repro_defect_c_tenant_dependency_and_cache_isolation(db_session: AsyncSession):
    """Defect C: load_fsi_rule_context ignores incident.customer for GLOBAL rules & cache ignores member/tenant changes."""
    rule = Rule(
        id="rule-global-scan",
        rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT",
        name="Heavy TCP Scan",
        event_type="PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT",
        severity="HIGH",
        status="ACTIVE",
        source_type="AUTHORITATIVE_XML",
        siem_instance_id="default",
        organization_scope="GLOBAL",
        pattern_logic="IF srcIpAddr IN (Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET)",
    )
    inc_gdc = Incident(
        id="inc-gdc-1",
        incident_id="1001",
        rule_id=rule.id,
        event_type="PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT",
        customer="GDC_NOC",
    )
    dep_gdc = RuleDependency(
        id="dep-gdc-net",
        dependency_identifier="Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET",
        dependency_type="REFERENCE_LIST",
        siem_instance_id="default",
        organization_scope="GDC_NOC",
        membership_available=True,
        members_json=["10.50.0.0/16"],
        version_or_snapshot="snap-gdc-1",
        provenance="ADMIN_VERIFIED_EXPORT",
        resolution_status="RESOLVED",
    )
    dep_demo = RuleDependency(
        id="dep-demo-net",
        dependency_identifier="Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET",
        dependency_type="REFERENCE_LIST",
        siem_instance_id="default",
        organization_scope="Demo-SOC",
        membership_available=True,
        members_json=["172.20.0.0/16"],
        version_or_snapshot="snap-demo-1",
        provenance="ADMIN_VERIFIED_EXPORT",
        resolution_status="RESOLVED",
    )
    db_session.add_all([rule, inc_gdc, dep_gdc, dep_demo])
    await db_session.commit()

    resolved_deps, _, _ = await IntelligencePackageBuilder.load_fsi_rule_context(db_session, inc_gdc, rule)
    assert resolved_deps.get("Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET") == ["10.50.0.0/16"]

    # Cache key MUST differ when tenant scope or dependency snapshot/members differ
    k_gdc = DeterministicCacheService.build_cache_key(
        incident_id="1001",
        evidence_hash="e1",
        rule_definition_hash="r1",
        normalization_version="3.2a.1",
        evaluator_version="3.6.0",
        context_version=canonical_sha256({"tenant": "GDC_NOC", "deps": resolved_deps}),
        governance_policy_version="3.5.0",
        tenant_scope="GDC_NOC",
        dependency_snapshot_hash=canonical_sha256(resolved_deps),
    )
    k_demo = DeterministicCacheService.build_cache_key(
        incident_id="1001",
        evidence_hash="e1",
        rule_definition_hash="r1",
        normalization_version="3.2a.1",
        evaluator_version="3.6.0",
        context_version=canonical_sha256({"tenant": "Demo-SOC", "deps": {"Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET": ["172.20.0.0/16"]}}),
        governance_policy_version="3.5.0",
        tenant_scope="Demo-SOC",
        dependency_snapshot_hash=canonical_sha256({"Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET": ["172.20.0.0/16"]}),
    )
    assert k_gdc != k_demo
