"""
Phase 2 — Synthetic Isolated Validation Suite for:
- Tenant Environment Profile (pre- and post-ingestion onboarding, completeness, non-blocking)
- Existing Context Reuse (legacy inventory/policy/IP preservation without authorization grant)
- Automated Tenant Discovery (incremental, idempotent, deduplicated, conflict/stale-aware, HOLDOUT-excluded)
- Cross-Tenant Identical Private IP Isolation
- Multi-Entity Assisted Authorization Onboarding (Yes / No / Unknown + partial selection)
- Versioned Cache Invalidation (FND-13)
- Four-Agent Intelligence Integration & Compact Prompt Control
- Manual Action Workload Optimization, Safe Recovery, Non-Closure & Historical 29-Gap Reconciliation
"""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.ais32_intelligence import ManualActionItem, OrganizationalContextRecord
from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
from app.models.audit import AuditLog
from app.models.four_agent import EvidencePreservationSnapshot, FourAgentInvestigationTrace
from app.models.incident import Incident, IncidentEvent
from app.models.rule import Rule
from app.models.rule_versioning import RuleDependency
from app.services.agents.orchestrator import FourAgentOrchestrator
from app.services.audit_service import AuditService
from app.services.manual_action_center_service import ManualActionCenterService
from app.services.organizational_context_service import OrganizationalContextService
from app.services.tenant_discovery_service import TenantDiscoveryService, is_protected_cohort
from app.services.tenant_environment_profile_service import TenantEnvironmentProfileService
from app.utils.datetime_utils import utc_now


async def _make_session():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return engine, session_factory


def _admin_user(username: str = "soc_admin"):
    return SimpleNamespace(id="u-admin-1", username=username, role="Administrator", customer="DEFAULT", is_active=True)


def _tenant_user(customer: str, username: str = "tenant_analyst"):
    return SimpleNamespace(id="u-ten-1", username=username, role="SOC Analyst", customer=customer, is_active=True)


@pytest.mark.asyncio
async def test_phase2_tenant_profile_onboarding_before_and_after_ingestion():
    engine, sf = await _make_session()
    admin = _admin_user()
    try:
        async with sf() as db:
            # 1. Onboarding BEFORE ingestion
            res_pre = await TenantEnvironmentProfileService.upsert_tenant_profile(
                db,
                customer="Acme-Pre",
                fortisiem_org_name="Acme-Pre-Org",
                fortisiem_org_id="2001",
                internal_ip_ranges=["10.20.0.0/16"],
                network_zones=["Corp-LAN"],
                vulnerability_scanners=["10.20.5.10"],
                actor_username=admin.username,
                is_admin=True,
            )
            assert res_pre["status"] == "ONBOARDED"
            prof_pre = await TenantEnvironmentProfileService.get_tenant_environment_profile(
                db, customer="Acme-Pre", current_user=admin
            )
            assert prof_pre["overview"]["onboarded_before_ingestion"] is True
            assert prof_pre["overview"]["investigation_ready"] is True
            assert prof_pre["overview"]["mandatory_configuration"]["fortisiem_org_mapped"] is True
            # Scanner seeded as non-authorizing observation, never auto-approved!
            assert prof_pre["overview"]["verified_vs_observed"]["explicit_authorizations_verified"] == 0

            # 2. Onboarding AFTER ingestion
            inc = Incident(
                id=str(uuid.uuid4()),
                incident_id="INC-POST-1",
                customer="Acme-Post",
                event_type="PH_RULE_PORT_SCAN",
                title="Port Scan Post Ingestion",
                severity="MEDIUM",
                source_ip="10.30.5.9",
                reporting_ip="10.30.1.20",
            )
            db.add(inc)
            await db.commit()

            await TenantEnvironmentProfileService.upsert_tenant_profile(
                db,
                customer="Acme-Post",
                fortisiem_org_name="Acme-Post-Org",
                actor_username=admin.username,
                is_admin=True,
            )
            prof_post = await TenantEnvironmentProfileService.get_tenant_environment_profile(
                db, customer="Acme-Post", current_user=admin
            )
            assert prof_post["overview"]["onboarded_before_ingestion"] is False
            assert prof_post["overview"]["incident_count"] == 1
            assert prof_post["overview"]["investigation_ready"] is True
            assert len(prof_post["overview"]["missing_information"]) >= 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_phase2_discovery_incremental_idempotent_protected_holdout_and_conflicts():
    engine, sf = await _make_session()
    admin = _admin_user()
    try:
        async with sf() as db:
            now = utc_now()
            # Existing legacy record without structured provenance is reused/preserved
            legacy_inv = OrganizationalContextRecord(
                customer="Tenant-Disc",
                context_type="ASSET_INVENTORY",
                context_value="Core FW (10.50.0.1)",
                match_pattern="10.50.0.1",
                dedup_hash="legacy-hash-1",
                source_system="LEGACY_IMPORT",
                verification_status="VERIFIED",
                approval_status="APPROVED",
                metadata_json={},
                created_by="legacy",
            )
            # Overlapping CIDR + expired + stale records
            net_a = OrganizationalContextRecord(
                customer="Tenant-Disc",
                context_type="INTERNAL_IP_RANGE",
                context_value="Corp Net A",
                match_pattern="10.50.0.0/16",
                dedup_hash="net-a",
                source_system="MANUAL_ADMIN",
                verification_status="VERIFIED",
                approval_status="APPROVED",
                metadata_json={"auto_discovered": True, "last_discovered_at": (now - timedelta(days=45)).isoformat()},
                valid_until=now - timedelta(days=1),
                created_by="admin",
            )
            net_b = OrganizationalContextRecord(
                customer="Tenant-Disc",
                context_type="INTERNAL_IP_RANGE",
                context_value="Subnet B",
                match_pattern="10.50.10.0/24",
                dedup_hash="net-b",
                source_system="MANUAL_ADMIN",
                verification_status="VERIFIED",
                approval_status="APPROVED",
                metadata_json={},
                created_by="admin",
            )
            db.add_all([legacy_inv, net_a, net_b])

            # Verified RuleDependency (never fabricated)
            dep = RuleDependency(
                siem_instance_id="fsi-1",
                organization_scope="Tenant-Disc",
                dependency_identifier="Group@Corp_Subnets",
                dependency_type="NETWORK_GROUP",
                resolution_status="RESOLVED",
                membership_available=True,
                members_json=["10.50.20.0/24"],
            )
            db.add(dep)

            # Operational incident + Protected HOLDOUT incident (must be excluded!)
            op_inc_id = str(uuid.uuid4())
            holdout_inc_id = str(uuid.uuid4())
            op_inc = Incident(
                id=op_inc_id,
                incident_id="INC-DISC-101",
                customer="Tenant-Disc",
                event_type="PH_RULE_VULN_SCAN",
                title="Scanner activity",
                severity="LOW",
                source_ip="10.50.5.50",
                reporting_ip="10.50.20.10",
                reporting_device="10.50.0.2",
                updated_at=now,
            )
            op_ev = IncidentEvent(
                incident_id=op_inc_id,
                event_id="EV-1",
                raw_log='devname="FG-Edge" devid="FG100F" srcip=10.50.5.50 dstip=10.50.20.10 srcintfrole="lan" dstport=443 policyid=42 action=accept',
                attributes={"srcIpAddr": "10.50.5.50", "destIpAddr": "10.50.20.10", "srcintfrole": "lan", "policyid": "42", "fwAction": "accept"},
            )
            hold_inc = Incident(
                id=holdout_inc_id,
                incident_id="INC-HOLDOUT-999",
                customer="Tenant-Disc",
                event_type="PH_RULE_VULN_SCAN",
                title="Protected Holdout Incident",
                severity="HIGH",
                source_ip="10.99.99.99",
                reporting_ip="10.50.20.11",
                updated_at=now,
            )
            hold_cohort = BenchmarkCohort(
                cohort_key="AIS_4_2_INDEPENDENT_HOLDOUT",
                name="Protected Holdout",
                is_frozen=True,
            )
            db.add_all([op_inc, op_ev, hold_inc, hold_cohort])
            await db.flush()
            db.add(
                BenchmarkCohortItem(
                    cohort_id=hold_cohort.id,
                    incident_db_id=holdout_inc_id,
                    fortisiem_incident_id="INC-HOLDOUT-999",
                    customer="Tenant-Disc",
                    rule_id="PH_RULE_VULN_SCAN",
                )
            )
            await db.commit()

            assert is_protected_cohort("AIS_4_2_INDEPENDENT_HOLDOUT", True) is True
            assert is_protected_cohort("AIS_3_3_PILOT_COHORT", False) is True

            disc1 = await TenantDiscoveryService.discover_tenant_environment(
                db,
                customer="Tenant-Disc",
                cmdb_devices=[
                    {"ip": "10.50.0.10", "name": "Tenant-AD-01", "organization": "Tenant-Disc", "device_type": "AD_SERVER"},
                    {"ip": "10.50.0.99", "name": "Unowned-Device", "organization": "GLOBAL", "device_type": "UNKNOWN"},
                ],
                persist=True,
                actor_username=admin.username,
            )
            assert disc1["protected_holdout_pilot_excluded_count"] == 1
            assert len(disc1["ambiguous_cmdb_quarantined"]) == 1
            assert disc1["created_new_count"] >= 4
            assert len(disc1["conflicts_and_staleness"]["cidr_overlaps"]) >= 1
            assert net_a.id in disc1["conflicts_and_staleness"]["expired_record_ids"]
            assert net_a.id in disc1["conflicts_and_staleness"]["stale_record_ids"]

            # Holdout IP 10.99.99.99 MUST NOT appear in proposals
            prop_patterns = {p["match_pattern"] for p in disc1["proposals"]}
            assert "10.99.99.99" not in prop_patterns
            assert "10.50.5.50" in prop_patterns
            assert "10.50.20.0/24" in prop_patterns

            # Discovery NEVER auto-grants explicit authorization
            auth_rows = (
                await db.execute(
                    select(OrganizationalContextRecord).where(
                        OrganizationalContextRecord.customer == "Tenant-Disc",
                        OrganizationalContextRecord.context_type == "AUTHORIZED_SCANNER",
                    )
                )
            ).scalars().all()
            assert len(auth_rows) == 1
            assert auth_rows[0].approval_status == "PENDING"
            assert auth_rows[0].verification_status == "PROPOSED"

            # Re-running discovery is idempotent (0 duplicates created)
            disc2 = await TenantDiscoveryService.discover_tenant_environment(
                db, customer="Tenant-Disc", persist=True, actor_username=admin.username
            )
            assert disc2["created_new_count"] == 0

            # Incremental watermark in the future returns 0 incident proposals
            disc3 = await TenantDiscoveryService.discover_tenant_environment(
                db,
                customer="Tenant-Disc",
                since_timestamp=now + timedelta(hours=1),
                persist=False,
            )
            assert "10.50.5.50" not in {p["match_pattern"] for p in disc3["proposals"]}
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_phase2_identical_private_ips_isolated_and_cache_invalidated():
    engine, sf = await _make_session()
    try:
        async with sf() as db:
            # Same RFC 1918 IP 10.10.10.50 across Tenant-Alpha and Tenant-Beta
            rec_a = await OrganizationalContextService.create_context_record(
                db,
                customer="Tenant-Alpha",
                context_type="AUTHORIZED_SCANNER",
                context_value="Alpha Nessus",
                match_pattern="10.10.10.50",
                source_system="VERIFIED_SCANNER_REGISTER",
                metadata_json={"allowed_rules": ["PH_RULE_SCAN"], "src_ips": ["10.10.10.50"]},
                created_by="admin_creator",
                auto_approve=True,
                is_admin=True,
                attestation_confirmed=True,
                evidence_type="SCANNER_REGISTER",
                authoritative_source="CMDB",
                evidence_reference="CHG-ALPHA-100",
            )
            # Tenant-Beta only has an inventory record for the same IP 10.10.10.50
            await OrganizationalContextService.create_context_record(
                db,
                customer="Tenant-Beta",
                context_type="ASSET_INVENTORY",
                context_value="Beta Server",
                match_pattern="10.10.10.50",
                source_system="TENANT_ENVIRONMENT_PROFILE",
                created_by="admin_creator",
                auto_approve=True,
                is_admin=True,
            )

            # First lookup populates versioned cache; second lookup hits cache
            v_before = OrganizationalContextService.get_tenant_cache_version("Tenant-Alpha")
            ctx_a1 = await OrganizationalContextService.resolve_relevant_context(
                db,
                customer="Tenant-Alpha",
                allowed_context_types=["AUTHORIZED_SCANNER", "ASSET_INVENTORY"],
                observed_entities={"ips": ["10.10.10.50"], "src_ips": ["10.10.10.50"], "dst_ips": ["10.10.20.10"], "rule_id": "PH_RULE_SCAN"},
            )
            ctx_a2 = await OrganizationalContextService.resolve_relevant_context(
                db,
                customer="Tenant-Alpha",
                allowed_context_types=["AUTHORIZED_SCANNER", "ASSET_INVENTORY"],
                observed_entities={"ips": ["10.10.10.50"], "src_ips": ["10.10.10.50"], "dst_ips": ["10.10.20.10"], "rule_id": "PH_RULE_SCAN"},
            )
            assert ctx_a1["authorizes_activity"] is True
            assert ctx_a2["cache_hit"] is True
            assert ctx_a2["cache_version"] == v_before
            assert ctx_a2["applied_intelligence_refs"][0]["id"] == rec_a.id

            # Directional scope check: if 10.10.10.50 is ONLY dst_ip, AUTHORIZED_SCANNER must NOT match src_ips!
            ctx_wrong_dir = await OrganizationalContextService.resolve_relevant_context(
                db,
                customer="Tenant-Alpha",
                allowed_context_types=["AUTHORIZED_SCANNER"],
                observed_entities={"ips": ["10.10.10.50"], "src_ips": ["192.168.1.9"], "dst_ips": ["10.10.10.50"], "rule_id": "PH_RULE_SCAN"},
            )
            assert ctx_wrong_dir["authorizes_activity"] is False

            # Tenant-Beta with identical private IP 10.10.10.50 must NEVER inherit Tenant-Alpha authorization
            ctx_b = await OrganizationalContextService.resolve_relevant_context(
                db,
                customer="Tenant-Beta",
                allowed_context_types=["AUTHORIZED_SCANNER", "ASSET_INVENTORY"],
                observed_entities={"ips": ["10.10.10.50"], "src_ips": ["10.10.10.50"], "rule_id": "PH_RULE_SCAN"},
            )
            assert ctx_b["authorizes_activity"] is False
            assert ctx_b["context_status"] == "VERIFIED_MATCH"

            # Revoking Tenant-Alpha invalidates versioned cache immediately
            await OrganizationalContextService.approve_or_revoke_record(
                db,
                record_id=rec_a.id,
                action="REVOKE",
                actor_username="sec_reviewer",
                is_admin=True,
                reason="Scanner decommissioned",
            )
            v_after = OrganizationalContextService.get_tenant_cache_version("Tenant-Alpha")
            assert v_after > v_before
            ctx_a3 = await OrganizationalContextService.resolve_relevant_context(
                db,
                customer="Tenant-Alpha",
                allowed_context_types=["AUTHORIZED_SCANNER"],
                observed_entities={"ips": ["10.10.10.50"], "src_ips": ["10.10.10.50"], "rule_id": "PH_RULE_SCAN"},
            )
            assert ctx_a3["authorizes_activity"] is False
            assert ctx_a3["cache_hit"] is False
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_phase2_assisted_onboarding_multi_entity_and_partial_decisions():
    engine, sf = await _make_session()
    try:
        async with sf() as db:
            gap = ManualActionItem(
                action_id="ORG-MULTI-1",
                category="ORGANIZATIONAL_AUTHORIZATION",
                priority="P0",
                customer="Tenant-Multi",
                dedup_key="ORG:AUTHORIZED_SCANNER:Tenant-Multi",
                title="[Tenant-Multi] Confirm scanners",
                affected_rules_json=["PH_RULE_PORT_SCAN"],
                affected_incidents_json=["INC-1", "INC-2"],
                incident_coverage_impact=2,
                metadata_json={
                    "context_type": "AUTHORIZED_SCANNER",
                    "observed_entities": ["10.1.1.10", "10.1.1.11", "10.1.1.12"],
                    "observed_entities_status": {
                        "10.1.1.10": "UNONBOARDED",
                        "10.1.1.11": "UNONBOARDED",
                        "10.1.1.12": "UNONBOARDED",
                    },
                },
                status="OPEN",
            )
            db.add(gap)
            await db.commit()

            # 1. Unknown / Request Evidence leaves gap OPEN
            res_unk = await OrganizationalContextService.decide_assisted_onboarding_proposal(
                db,
                decision="UNKNOWN_REQUEST_EVIDENCE",
                action_id="ORG-MULTI-1",
                actor_username="soc_lead",
                is_admin=True,
                reason="Awaiting scanner owner confirmation",
            )
            assert res_unk["action_status"] == "OPEN"
            assert res_unk["verification_status"] == "NEEDS_EVIDENCE"

            # 2. Partial multi-entity YES_AUTHORIZED for 2 of 3 entities keeps 3rd entity OPEN!
            res_part = await OrganizationalContextService.decide_assisted_onboarding_proposal(
                db,
                decision="YES_AUTHORIZED",
                action_id="ORG-MULTI-1",
                selected_entities=["10.1.1.10", "10.1.1.11"],
                actor_username="soc_lead",
                is_admin=True,
                attestation_confirmed=True,
                evidence_type="SCANNER_REGISTER",
                authoritative_source="CMDB",
                evidence_reference="CHG-2026-889",
            )
            assert res_part["partial_decision"] is True
            assert res_part["action_status"] == "OPEN"
            assert res_part["remaining_entities"] == ["10.1.1.12"]
            assert len(res_part["created_records"]) == 2

            # 3. Deny remaining 3rd entity with NO_NOT_AUTHORIZED
            res_no = await OrganizationalContextService.decide_assisted_onboarding_proposal(
                db,
                decision="NO_NOT_AUTHORIZED",
                action_id="ORG-MULTI-1",
                selected_entities=["10.1.1.12"],
                actor_username="soc_lead",
                is_admin=True,
                reason="Rogue scanner IP",
            )
            assert res_no["action_status"] == "RESOLVED"
            assert res_no["denied_entities"] == ["10.1.1.12"]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_phase2_four_agent_integration_compact_prompt_and_workload_reconciliation():
    engine, sf = await _make_session()
    admin = _admin_user()
    try:
        async with sf() as db:
            # Seed tenant profile + 15 inventory records (prompt must stay compact <= 12 matched) + 1 authorized scanner
            await TenantEnvironmentProfileService.upsert_tenant_profile(
                db,
                customer="Tenant-4A",
                fortisiem_org_name="Tenant-4A-Org",
                actor_username="admin",
                is_admin=True,
            )
            for idx in range(15):
                await OrganizationalContextService.create_context_record(
                    db,
                    customer="Tenant-4A",
                    context_type="ASSET_INVENTORY",
                    context_value=f"Host-{idx}",
                    match_pattern=f"10.77.0.{idx + 1}",
                    source_system="TENANT_ENVIRONMENT_PROFILE",
                    created_by="admin",
                    auto_approve=True,
                    is_admin=True,
                )
            scanner = await OrganizationalContextService.create_context_record(
                db,
                customer="Tenant-4A",
                context_type="AUTHORIZED_SCANNER",
                context_value="Tenant-4A Nessus",
                match_pattern="10.77.5.20",
                source_system="VERIFIED_SCANNER_REGISTER",
                metadata_json={"allowed_rules": ["PH_RULE_SCAN_TEST"], "src_ips": ["10.77.5.20"]},
                created_by="admin",
                auto_approve=True,
                is_admin=True,
                attestation_confirmed=True,
                evidence_type="SCANNER_REGISTER",
                authoritative_source="CMDB",
                evidence_reference="CHG-4A-901",
            )

            rule_obj = Rule(
                id="rule-scan-1",
                rule_id="PH_RULE_SCAN_TEST",
                event_type="PH_RULE_SCAN_TEST",
                name="Port Scan Detection",
                severity="MEDIUM",
                organization_scope="Tenant-4A",
                pattern_logic='eventType = "PH_RULE_SCAN_TEST" AND srcIpAddr != NULL',
            )
            inc_id = str(uuid.uuid4())
            inc_obj = Incident(
                id=inc_id,
                incident_id="INC-4A-1",
                customer="Tenant-4A",
                rule_id="rule-scan-1",
                event_type="PH_RULE_SCAN_TEST",
                title="Scanner detected",
                severity="MEDIUM",
                source_ip="10.77.5.20",
                reporting_ip="10.77.0.5",
                created_at=utc_now(),
            )
            ev_obj = IncidentEvent(
                incident_id=inc_id,
                event_id="EV-4A-1",
                raw_log="srcip=10.77.5.20 dstip=10.77.0.5 dstport=443 action=accept",
                attributes={"eventType": "PH_RULE_SCAN_TEST", "srcIpAddr": "10.77.5.20", "destIpAddr": "10.77.0.5", "destIpPort": "443"},
            )
            db.add_all([rule_obj, inc_obj, ev_obj])
            await db.commit()

            payload_json = {
                "verdict": "FALSE_POSITIVE",
                "proposed_verdict": "FALSE_POSITIVE",
                "confidence": 0.91,
                "reasoning": "Authorized scanner 10.77.5.20 observed.",
                "supporting_evidence_references": ["EV-1"],
                "supporting_claims": [{"claim": "Authorized scanner", "evidence_ids": ["EV-1"]}],
            }
            fake_provider = SimpleNamespace(
                model_name="Qwen/Qwen3-14B-AWQ",
                analyze_incident=AsyncMock(
                    return_value=SimpleNamespace(
                        raw_model_response=json.dumps(payload_json),
                        finish_reason="stop",
                        prompt_tokens=1200,
                        completion_tokens=120,
                        model_dump=lambda mode="json": dict(payload_json),
                    )
                ),
            )

            wf_res = await FourAgentOrchestrator.execute(
                db,
                incident=inc_obj,
                rule=rule_obj,
                provider_type="MOCK",
                provider_instance=fake_provider,
                candidate_profile="AIS42H-CANDIDATE",
                enforce_approved_contract=False,
                persist_trace=True,
            )
            assert wf_res.requirements_contract is not None
            assert wf_res.requirements_contract.tenant_intelligence_requirements["profile_configured"] is True
            assert wf_res.evidence_bundle is not None
            assert wf_res.evidence_bundle.tenant_environment_summary["matched_count"] >= 1
            assert any(r["id"] == scanner.id and r["record_version"] == 1 for r in wf_res.applied_intelligence_refs)
            assert wf_res.closure_eligibility["auto_closure_enabled"] is False
            assert wf_res.operational_publication_enabled is False

            # Check trace persisted applied_intelligence_refs & closure_eligibility
            trace = (
                await db.execute(select(FourAgentInvestigationTrace).where(FourAgentInvestigationTrace.trace_id == wf_res.trace_id))
            ).scalar_one()
            assert len(trace.governance_output_json["applied_intelligence_refs"]) >= 1
            assert trace.governance_output_json["closure_eligibility"]["auto_closure_enabled"] is False

            # Check prompt injection payload bounded (<= 12 matched records)
            call_kwargs = fake_provider.analyze_incident.call_args.kwargs
            org_in_prompt = (call_kwargs["incident_payload"] or {}).get("organizational_context") or {}
            assert len(org_in_prompt.get("matched_records") or []) <= 12

            # Manual action non-closure + workload optimization + 29-gap reconciliation
            unresolved_gap = ManualActionItem(
                action_id="ORG-KEEP-OPEN",
                category="ORGANIZATIONAL_AUTHORIZATION",
                priority="P0",
                customer="Tenant-4A",
                dedup_key="ORG:CUSTOMER_EXCEPTION:Tenant-4A:MISSING_FROM_DISCOVERY",
                title="Keep open when absent from discovery",
                affected_rules_json=["PH_RULE_LEGACY"],
                metadata_json={"context_type": "CUSTOMER_EXCEPTION", "observed_entities": ["10.77.9.9"]},
                status="OPEN",
            )
            # Historical AUTO_RESOLVED gaps across the 4 buckets
            hist_valid = ManualActionItem(
                action_id="HIST-VALID-1",
                category="ORGANIZATIONAL_AUTHORIZATION",
                priority="P0",
                customer="Tenant-4A",
                dedup_key="ORG:HIST_VALID",
                title="Covered by scanner",
                affected_rules_json=["PH_RULE_SCAN_TEST"],
                metadata_json={"context_type": "AUTHORIZED_SCANNER", "observed_entities": ["10.77.5.20"]},
                status="AUTO_RESOLVED",
            )
            hist_still_open = ManualActionItem(
                action_id="HIST-UNRES-1",
                category="ORGANIZATIONAL_AUTHORIZATION",
                priority="P0",
                customer="Tenant-4A",
                dedup_key="ORG:HIST_UNRES",
                title="Still unresolved scanner",
                affected_rules_json=["PH_RULE_SCAN_TEST"],
                affected_incidents_json=["INC-900"],
                metadata_json={"context_type": "AUTHORIZED_SCANNER", "observed_entities": ["10.77.5.99"]},
                status="AUTO_RESOLVED",
            )
            hist_insuff = ManualActionItem(
                action_id="HIST-INSUFF-1",
                category="ORGANIZATIONAL_AUTHORIZATION",
                priority="P1",
                customer="Tenant-4A",
                dedup_key="ORG:HIST_INSUFF",
                title="Empty entity metadata",
                affected_rules_json=[],
                affected_incidents_json=[],
                metadata_json={"observed_entities": []},
                status="AUTO_RESOLVED",
            )
            dep_resolved_gap = ManualActionItem(
                action_id="DEP-REC-1",
                category="FORTISIEM_DEPENDENCY_GAP",
                priority="P1",
                customer="Tenant-4A",
                dedup_key="DEP:fsi-1:Group@Resolved_List",
                title="Resolve Group@Resolved_List",
                metadata_json={"dependency_identifier": "Group@Resolved_List", "dependency_type": "NETWORK_GROUP"},
                status="OPEN",
            )
            dep_obj = RuleDependency(
                siem_instance_id="fsi-1",
                organization_scope="Tenant-4A",
                dependency_identifier="Group@Resolved_List",
                dependency_type="NETWORK_GROUP",
                resolution_status="UNRESOLVED",
                membership_available=False,
                members_json=[],
            )
            db.add(dep_obj)
            db.add_all([unresolved_gap, hist_valid, hist_still_open, hist_insuff, dep_resolved_gap])
            await db.commit()

            rec_out = await ManualActionCenterService.reconcile_actions(db, actor_username="reconciler", persist=True)
            assert rec_out["preserved_open"] >= 1
            await db.refresh(unresolved_gap)
            assert unresolved_gap.status == "OPEN"  # NEVER closed simply because absent from discovery!

            # Resolve RuleDependency in authoritative DB, then run safe targeted recovery
            dep_obj.resolution_status = "RESOLVED"
            dep_obj.membership_available = True
            dep_obj.members_json = ["10.77.1.0/24"]
            db.add(dep_obj)
            await db.commit()

            safe_rec = await ManualActionCenterService.execute_safe_targeted_recovery(
                db, current_user=admin, customer="Tenant-4A", dry_run=False
            )
            assert safe_rec["recovered_count"] == 1
            await db.refresh(dep_resolved_gap)
            assert dep_resolved_gap.status == "AUTO_RESOLVED"

            work_sum = await ManualActionCenterService.get_workload_optimization_summary(
                db, current_user=admin, customer="Tenant-4A"
            )
            assert "actual_workload_reduction" in work_sum
            assert "grouping_and_deduplication" in work_sum

            hist_cls = await ManualActionCenterService.classify_historical_auto_resolved_org_gaps(
                db, current_user=admin, customer="Tenant-4A"
            )
            assert hist_cls["auto_modified"] is False
            assert hist_cls["classification_counts"]["VALID_RESOLUTION"] == 1
            assert hist_cls["classification_counts"]["STILL_UNRESOLVED"] == 1
            assert hist_cls["classification_counts"]["INSUFFICIENT_HISTORICAL_EVIDENCE"] == 1
            assert hist_cls["disposition_counts"]["VALID_RESOLUTION"] == 1
            assert hist_cls["disposition_counts"]["REOPEN_REQUIRED"] == 1
            assert hist_cls["disposition_counts"]["INSUFFICIENT_EVIDENCE"] == 1
            assert len(hist_cls["tenant_groups"]) >= 3

            reopen_res = await ManualActionCenterService.reopen_selected_org_gaps(
                db,
                action_ids=hist_cls["selective_reopen_candidates"],
                current_user=admin,
                approval_reason="Admin approved reopening unresolved historical gap",
            )
            assert reopen_res["reopened_action_ids"] == ["HIST-UNRES-1"]
            await db.refresh(hist_still_open)
            assert hist_still_open.status == "OPEN"

            # Unsupported AUTO_RESOLVED must NOT automatically recur on subsequent reconcile_actions()
            await ManualActionCenterService.reconcile_actions(db, actor_username="admin", persist=True)
            await db.refresh(hist_still_open)
            assert hist_still_open.status == "OPEN"

            # Complete duplicate validation keeps partial-entity/incident overlap OPEN instead of DUPLICATE_OR_OBSOLETE
            part_hist = ManualActionItem(
                id=str(uuid.uuid4()),
                action_id="HIST-PARTIAL-DUP-1",
                category="ORGANIZATIONAL_AUTHORIZATION",
                priority="P0",
                customer="Tenant-4A",
                dedup_key="HIST-PARTIAL-DUP-1",
                title="Partial overlap historical gap",
                blocking_reason="Missing auth for IP .99",
                required_evidence="Ticket",
                recommended_resolution="Onboard",
                responsible_role="Administrator",
                navigation_path="/agent-intelligence-studio",
                affected_rules_json=["PH_RULE_SCAN_TEST"],
                affected_incidents_json=["9001"],
                status="AUTO_RESOLVED",
                metadata_json={"context_type": "AUTHORIZED_SCANNER", "observed_entities": ["10.77.2.99"]},
            )
            smaller_open = ManualActionItem(
                id=str(uuid.uuid4()),
                action_id="OPEN-SMALLER-1",
                category="ORGANIZATIONAL_AUTHORIZATION",
                priority="P0",
                customer="Tenant-4A",
                dedup_key="OPEN-SMALLER-1",
                title="Smaller open gap",
                affected_rules_json=["PH_RULE_SCAN_TEST"],
                affected_incidents_json=["9002"],
                status="OPEN",
                metadata_json={"context_type": "AUTHORIZED_SCANNER", "observed_entities": ["10.77.2.1"]},
            )
            db.add_all([part_hist, smaller_open])
            await db.commit()
            part_res = await ManualActionCenterService.classify_historical_auto_resolved_org_gaps(
                db, current_user=admin, customer="Tenant-4A"
            )
            part_entry = next(i for i in part_res["items"] if i["action_id"] == "HIST-PARTIAL-DUP-1")
            assert part_entry["disposition"] == "REOPEN_REQUIRED"

            # Verify signed AuditLog entries exist and validate
            audits = (await db.execute(select(AuditLog))).scalars().all()
            assert len(audits) >= 2
            for a in audits:
                assert AuditService.verify_record(a) is True
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_phase2a_concurrency_cas_duplicate_rollback_and_cache_consistency():
    engine, sf = await _make_session()
    try:
        async with sf() as db:
            rec = await OrganizationalContextService.create_context_record(
                db,
                customer="Tenant-CAS",
                context_type="AUTHORIZED_SCANNER",
                context_value="CAS Scanner",
                match_pattern="10.88.1.5",
                metadata_json={"supporting_evidence": "CHG-CAS-1", "allowed_rules": ["PH_RULE_SCAN"]},
                created_by="creator_cas",
                auto_approve=False,
            )
            rec_id = str(rec.id)
            # Duplicate prevention
            with pytest.raises(ValueError, match="Duplicate"):
                await OrganizationalContextService.create_context_record(
                    db,
                    customer="Tenant-CAS",
                    context_type="AUTHORIZED_SCANNER",
                    context_value="CAS Scanner",
                    match_pattern="10.88.1.5",
                    created_by="creator_cas",
                )
            if db.in_transaction():
                await db.rollback()

            # Winning REVOKE on version 1 increments version -> 2 and bumps cache
            ver_before_win = OrganizationalContextService.get_tenant_cache_version("Tenant-CAS")
            async with sf() as s_win:
                won = await OrganizationalContextService.approve_or_revoke_record(
                    s_win,
                    record_id=rec_id,
                    action="REVOKE",
                    actor_username="admin_cas",
                    is_admin=True,
                    reason="CHG-CAS-1",
                    expected_record_version=1,
                    attestation_confirmed=True,
                )
            assert won.record_version == 2
            assert won.approval_status == "REVOKED"
            ver_after_win = OrganizationalContextService.get_tenant_cache_version("Tenant-CAS")
            assert ver_after_win > ver_before_win

            # Failed transaction (stale expected_record_version=1) MUST raise conflict and NOT invalidate cache
            with pytest.raises(ValueError, match="Concurrent modification conflict"):
                await OrganizationalContextService.approve_or_revoke_record(
                    db,
                    record_id=rec_id,
                    action="APPROVE",
                    actor_username="admin_cas",
                    is_admin=True,
                    reason="CHG-CAS-STALE",
                    expected_record_version=1,
                    attestation_confirmed=True,
                )
            assert OrganizationalContextService.get_tenant_cache_version("Tenant-CAS") == ver_after_win

            # Failed batch rollback MUST NOT invalidate cache
            r_batch = await OrganizationalContextService.create_context_record(
                db,
                customer="Tenant-CAS",
                context_type="AUTHORIZED_SCANNER",
                context_value="CAS Batch Scanner",
                match_pattern="10.88.1.6",
                metadata_json={"supporting_evidence": "CHG-CAS-2"},
                created_by="creator_cas",
                auto_approve=False,
            )
            ver_before_batch = OrganizationalContextService.get_tenant_cache_version("Tenant-CAS")
            with pytest.raises(ValueError):
                await OrganizationalContextService.batch_decide_records(
                    db,
                    record_ids=[r_batch.id, "missing-id-cas"],
                    action="APPROVE",
                    actor_username="admin_cas",
                    is_admin=True,
                    supporting_evidence="CHG-CAS-2",
                    attestation_confirmed=True,
                )
            assert OrganizationalContextService.get_tenant_cache_version("Tenant-CAS") == ver_before_batch

            # Cache consistency reflects winning state cleanly
            rec = (
                await db.execute(select(OrganizationalContextRecord).where(OrganizationalContextRecord.id == rec_id))
            ).scalar_one()
            ctx = await OrganizationalContextService.resolve_relevant_context(
                db,
                customer="Tenant-CAS",
                allowed_context_types=["AUTHORIZED_SCANNER"],
                observed_entities={"ips": ["10.88.1.5"], "rule_id": "PH_RULE_SCAN"},
            )
            assert ctx["authorizes_activity"] is (rec.approval_status == "APPROVED")
    finally:
        await engine.dispose()
