"""
Phase 3 Focused Validation — Unified Action Center, Intelligent Prioritization,
Verified Duplicate Consolidation, Assisted Org Intelligence, Automated Evidence Recovery,
Targeted Cache Invalidation, and Four-Agent Verdict Impact Integration.
"""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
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
from app.services.audit_service import AuditService
from app.services.cache_service import CacheService
from app.services.manual_action_center_service import ManualActionCenterService
from app.services.organizational_context_service import OrganizationalContextService
from app.utils.datetime_utils import utc_now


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


def _admin(username: str = "admin_p3"):
    return SimpleNamespace(id=str(uuid.uuid4()), username=username, role="Administrator", customer="DEFAULT", is_active=True)


def _analyst(username: str, customer: str):
    return SimpleNamespace(id=str(uuid.uuid4()), username=username, role="SOC Analyst", customer=customer, is_active=True)


@pytest.mark.asyncio
async def test_phase3_rbac_deployment_gate_and_tenant_isolation():
    engine, sf = await _make_session()
    try:
        async with sf() as db:
            admin = _admin()
            ta_user = _analyst("analyst_a", "TenantA")
            tb_user = _analyst("analyst_b", "TenantB")

            db.add_all([
                ManualActionItem(
                    id=str(uuid.uuid4()),
                    action_id="MA-ORG-TA",
                    category="ORGANIZATIONAL_AUTHORIZATION",
                    priority="P0",
                    customer="TenantA",
                    dedup_key="ORG:AUTHORIZED_SCANNER:TenantA",
                    title="[TenantA] Onboard scanner",
                    affected_rules_json=["PH_SCAN"],
                    affected_incidents_json=["INC-A1"],
                    incident_coverage_impact=3,
                    status="OPEN",
                    metadata_json={"context_type": "AUTHORIZED_SCANNER", "observed_entities": ["10.10.1.5"]},
                ),
                ManualActionItem(
                    id=str(uuid.uuid4()),
                    action_id="MA-ORG-TB",
                    category="ORGANIZATIONAL_AUTHORIZATION",
                    priority="P1",
                    customer="TenantB",
                    dedup_key="ORG:AUTHORIZED_SCANNER:TenantB",
                    title="[TenantB] Onboard scanner",
                    affected_rules_json=["PH_SCAN"],
                    affected_incidents_json=["INC-B1"],
                    incident_coverage_impact=1,
                    status="OPEN",
                    metadata_json={"context_type": "AUTHORIZED_SCANNER", "observed_entities": ["10.20.1.5"]},
                ),
                ManualActionItem(
                    id=str(uuid.uuid4()),
                    action_id="MA-DEPLOY-1",
                    category="DEPLOYMENT_APPROVAL",
                    priority="P1",
                    customer="GLOBAL",
                    dedup_key="DEPLOY:ACCEPTANCE_THRESHOLDS",
                    title="Approve acceptance thresholds",
                    status="OPEN",
                    metadata_json={},
                ),
            ])
            await db.commit()

            # Tenant isolation on list_actions, duplicate inspection, and re-evaluation
            ta_res = await ManualActionCenterService.list_actions(db, current_user=ta_user)
            assert all(it["tenant"] in ("TenantA", "GLOBAL") for it in ta_res["items"])
            assert not any(it["tenant"] == "TenantB" for it in ta_res["items"])

            with pytest.raises(PermissionError):
                await ManualActionCenterService.list_actions(db, current_user=ta_user, customer="TenantB")
            with pytest.raises(PermissionError):
                await ManualActionCenterService.inspect_duplicate_candidates(db, current_user=ta_user, customer="TenantB")
            with pytest.raises((PermissionError, HTTPException)):
                await ManualActionCenterService.re_evaluate_affected_incidents(
                    db, current_user=tb_user, action_id="MA-ORG-TA", dry_run=True
                )

            # Deployment approval requires separate explicit confirmation & admin privileges, never batch-approved
            with pytest.raises(PermissionError):
                await ManualActionCenterService.resolve_action(
                    db, action_id="MA-DEPLOY-1", current_user=ta_user, resolution_status="RESOLVED", notes="Attempt"
                )
            with pytest.raises(ValueError, match="deployment_approval_confirmed"):
                await ManualActionCenterService.resolve_action(
                    db, action_id="MA-DEPLOY-1", current_user=admin, resolution_status="RESOLVED", notes="Approve gate"
                )
            with pytest.raises(PermissionError, match="cannot be batch-approved"):
                await ManualActionCenterService.safe_batch_approve_actions(
                    db, current_user=admin, action_ids=["MA-DEPLOY-1"], reason="Try batch deploy"
                )

            dep_ok = await ManualActionCenterService.resolve_action(
                db,
                action_id="MA-DEPLOY-1",
                current_user=admin,
                resolution_status="RESOLVED",
                notes="Explicit Gate 1/2 threshold approval",
                deployment_approval_confirmed=True,
            )
            assert dep_ok["status"] == "RESOLVED"
            assert dep_ok["approval_domain"] == "DEPLOYMENT_AND_SECURITY"

            # Verify signed AuditLog
            audits = (await db.execute(select(AuditLog))).scalars().all()
            assert any(a.action == "DEPLOYMENT_APPROVAL_RESOLVED" and AuditService.verify_record(a) for a in audits)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_phase3_complete_duplicate_consolidation_preserves_evidence_and_keeps_uncertain_open():
    engine, sf = await _make_session()
    try:
        async with sf() as db:
            admin = _admin()
            now_iso = utc_now().isoformat()

            # 1. Verified complete duplicate (reopened historical candidate superseded 100% by active OPEN item)
            sup_open = ManualActionItem(
                id=str(uuid.uuid4()),
                action_id="MA-ORG-SUP",
                category="ORGANIZATIONAL_AUTHORIZATION",
                priority="P0",
                customer="TenantX",
                dedup_key="ORG:AUTHORIZED_SCANNER:TenantX",
                title="[TenantX] Active scanner authorization",
                affected_rules_json=["PH_SCAN_1", "PH_SCAN_2"],
                affected_incidents_json=["INC-1", "INC-2", "INC-3"],
                incident_coverage_impact=3,
                status="OPEN",
                metadata_json={
                    "context_type": "AUTHORIZED_SCANNER",
                    "activity_scope": "PH_SCAN_1,PH_SCAN_2",
                    "observed_entities": ["10.1.1.10", "10.1.1.11"],
                },
                audit_history_json=[{"timestamp": now_iso, "actor": "system", "event": "CREATED"}],
            )
            exact_dup = ManualActionItem(
                id=str(uuid.uuid4()),
                action_id="MA-ORG-DUP1",
                category="ORGANIZATIONAL_AUTHORIZATION",
                priority="P0",
                customer="TenantX",
                dedup_key="ORG:HIST_DUP_1",
                title="[TenantX] Reopened historical scanner dup",
                affected_rules_json=["PH_SCAN_1"],
                affected_incidents_json=["INC-1", "INC-2"],
                incident_coverage_impact=2,
                resolution_notes="Legacy note preserved",
                status="OPEN",
                metadata_json={
                    "context_type": "AUTHORIZED_SCANNER",
                    "activity_scope": "PH_SCAN_1",
                    "observed_entities": ["10.1.1.10"],
                },
                audit_history_json=[
                    {"timestamp": now_iso, "actor": "admin", "event": "REOPENED_APPROVED_BY_ADMIN", "reason": "Reopened"}
                ],
            )
            # 2. Partial overlap MUST stay OPEN
            partial_dup = ManualActionItem(
                id=str(uuid.uuid4()),
                action_id="MA-ORG-PARTIAL",
                category="ORGANIZATIONAL_AUTHORIZATION",
                priority="P0",
                customer="TenantX",
                dedup_key="ORG:HIST_PARTIAL",
                title="[TenantX] Partial overlap entity .99",
                affected_rules_json=["PH_SCAN_1"],
                affected_incidents_json=["INC-1"],
                incident_coverage_impact=1,
                status="OPEN",
                metadata_json={
                    "context_type": "AUTHORIZED_SCANNER",
                    "activity_scope": "PH_SCAN_1",
                    "observed_entities": ["10.1.1.99"],
                },
                audit_history_json=[
                    {"timestamp": now_iso, "actor": "admin", "event": "REOPENED_APPROVED_BY_ADMIN", "reason": "Reopened"}
                ],
            )
            # 3. Uncertain record (missing entities while superseding tracks entities) MUST stay OPEN
            uncertain_dup = ManualActionItem(
                id=str(uuid.uuid4()),
                action_id="MA-ORG-UNCERTAIN",
                category="ORGANIZATIONAL_AUTHORIZATION",
                priority="P1",
                customer="TenantX",
                dedup_key="ORG:HIST_UNCERTAIN",
                title="[TenantX] Uncertain missing entity list",
                affected_rules_json=["PH_SCAN_1"],
                affected_incidents_json=["INC-1"],
                incident_coverage_impact=1,
                status="OPEN",
                metadata_json={
                    "context_type": "AUTHORIZED_SCANNER",
                    "activity_scope": "PH_SCAN_1",
                    "observed_entities": [],
                },
                audit_history_json=[
                    {"timestamp": now_iso, "actor": "admin", "event": "REOPENED_APPROVED_BY_ADMIN", "reason": "Reopened"}
                ],
            )
            db.add_all([sup_open, exact_dup, partial_dup, uncertain_dup])
            await db.commit()

            insp = await ManualActionCenterService.inspect_duplicate_candidates(db, current_user=admin, customer="TenantX")
            assert insp["verified_complete_duplicates_count"] == 1
            assert insp["verified_duplicates"][0]["action_id"] == "MA-ORG-DUP1"
            assert insp["partial_overlap_kept_open_count"] >= 1
            assert insp["uncertain_kept_open_count"] >= 1

            # Refuses forcing consolidation on partial/uncertain item
            with pytest.raises(ValueError, match="Uncertain records remain OPEN"):
                await ManualActionCenterService.consolidate_verified_duplicates(
                    db, current_user=admin, action_ids=["MA-ORG-PARTIAL"], notes="Try partial", dry_run=False
                )
            with pytest.raises(ValueError, match="Uncertain records remain OPEN"):
                await ManualActionCenterService.consolidate_verified_duplicates(
                    db, current_user=admin, action_ids=["MA-ORG-UNCERTAIN"], notes="Try uncertain", dry_run=False
                )

            # Consolidates ONLY verified complete duplicate and preserves evidence + audit history
            cons = await ManualActionCenterService.consolidate_verified_duplicates(
                db, current_user=admin, customer="TenantX", notes="Verified 100% coverage", dry_run=False
            )
            assert cons["consolidated_count"] == 1
            assert cons["consolidated_actions"][0]["action_id"] == "MA-ORG-DUP1"

            await db.refresh(exact_dup)
            await db.refresh(sup_open)
            await db.refresh(partial_dup)
            await db.refresh(uncertain_dup)
            assert exact_dup.status == "RESOLVED"
            assert exact_dup.metadata_json["consolidation_status"] == "CONSOLIDATED_DUPLICATE"
            assert partial_dup.status == "OPEN"
            assert uncertain_dup.status == "OPEN"

            preserved = sup_open.metadata_json.get("consolidated_duplicates") or []
            assert len(preserved) == 1
            assert preserved[0]["action_id"] == "MA-ORG-DUP1"
            assert preserved[0]["preserved_resolution_notes"] == "Legacy note preserved"
            assert len(preserved[0]["preserved_audit_history"]) == 1

            # Idempotent replay does not duplicate metadata
            cons2 = await ManualActionCenterService.consolidate_verified_duplicates(
                db, current_user=admin, action_ids=["MA-ORG-DUP1"], customer="TenantX", notes="Retry same", dry_run=False
            )
            assert cons2["consolidated_count"] == 0

            audits = (await db.execute(select(AuditLog))).scalars().all()
            assert all(AuditService.verify_record(a) for a in audits)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_phase3_safe_batch_approval_idempotency_and_reopened_gap_recovery_guard():
    engine, sf = await _make_session()
    try:
        async with sf() as db:
            admin = _admin()
            ManualActionCenterService.reset_source_cooldown()
            reopen_time = (utc_now() - timedelta(minutes=10)).isoformat()

            # Reopened gap with an OLDER approved record (created before reopen) MUST NOT auto-resolve!
            old_auth = OrganizationalContextRecord(
                id="old-auth-1",
                customer="TenantB",
                context_type="AUTHORIZED_SCANNER",
                context_value="Old Scanner",
                match_pattern="10.90.1.5",
                dedup_hash="old-hash-1",
                source_system="ITSM_CMDB",
                approval_status="APPROVED",
                verification_status="VERIFIED",
                approved_at=utc_now() - timedelta(days=5),
                valid_until=utc_now() + timedelta(days=30),
                metadata_json={"evidence_type": "SCANNER_REGISTER", "authoritative_source": "CMDB", "evidence_reference": "CHG-OLD"},
                created_by="admin",
            )
            inv_rec = OrganizationalContextRecord(
                id="inv-1",
                customer="TenantB",
                context_type="ASSET_INVENTORY",
                context_value="10.90.1.5",
                match_pattern="10.90.1.5",
                dedup_hash="inv-hash-1",
                source_system="TENANT_ENVIRONMENT_PROFILE",
                approval_status="APPROVED",
                verification_status="VERIFIED",
                created_by="admin",
            )
            reopened_gap = ManualActionItem(
                id=str(uuid.uuid4()),
                action_id="MA-REOPENED-GUARD",
                category="ORGANIZATIONAL_AUTHORIZATION",
                priority="P0",
                customer="TenantB",
                dedup_key="ORG:AUTHORIZED_SCANNER:TenantB:REOPENED",
                title="[TenantB] Reopened scanner authorization",
                affected_rules_json=["PH_SCAN_TEST"],
                affected_incidents_json=["INC-901"],
                incident_coverage_impact=2,
                status="OPEN",
                metadata_json={
                    "context_type": "AUTHORIZED_SCANNER",
                    "activity_scope": "PH_SCAN_TEST",
                    "observed_entities": ["10.90.1.5"],
                },
                audit_history_json=[
                    {"timestamp": reopen_time, "actor": "admin", "event": "REOPENED_APPROVED_BY_ADMIN", "reason": "Phase 2d.1 reopen"}
                ],
            )
            # Equivalent open action for batch test
            batch_gap_1 = ManualActionItem(
                id=str(uuid.uuid4()),
                action_id="MA-BATCH-1",
                category="ORGANIZATIONAL_AUTHORIZATION",
                priority="P0",
                customer="TenantB",
                dedup_key="ORG:BATCH_1",
                title="[TenantB] Scanner auth 1",
                affected_rules_json=["PH_SCAN_TEST"],
                status="OPEN",
                metadata_json={"context_type": "AUTHORIZED_SCANNER", "activity_scope": "PH_SCAN_TEST", "observed_entities": ["10.90.2.1"]},
            )
            batch_gap_2 = ManualActionItem(
                id=str(uuid.uuid4()),
                action_id="MA-BATCH-2",
                category="ORGANIZATIONAL_AUTHORIZATION",
                priority="P0",
                customer="TenantB",
                dedup_key="ORG:BATCH_2",
                title="[TenantB] Scanner auth 2",
                affected_rules_json=["PH_SCAN_TEST"],
                status="OPEN",
                metadata_json={"context_type": "AUTHORIZED_SCANNER", "activity_scope": "PH_SCAN_TEST", "observed_entities": ["10.90.2.2"]},
            )
            # Dependency gap ready for safe read-only recovery
            dep_item = RuleDependency(
                siem_instance_id="fsi-p3",
                organization_scope="TenantB",
                dependency_identifier="Group@P3_Net",
                dependency_type="NETWORK_GROUP",
                resolution_status="RESOLVED",
                membership_available=True,
                members_json=["10.90.0.0/16"],
            )
            dep_gap = ManualActionItem(
                id=str(uuid.uuid4()),
                action_id="MA-DEP-P3",
                category="FORTISIEM_DEPENDENCY_GAP",
                priority="P1",
                customer="TenantB",
                dedup_key="DEP:fsi-p3:Group@P3_Net",
                title="Resolve Group@P3_Net",
                status="OPEN",
                metadata_json={"dependency_identifier": "Group@P3_Net", "dependency_type": "NETWORK_GROUP"},
            )
            db.add_all([old_auth, inv_rec, reopened_gap, batch_gap_1, batch_gap_2, dep_item, dep_gap])
            await db.commit()

            # Safe recovery: resolves dep_gap, enriches reopened_gap with inventory context, NEVER auto-resolves reopened_gap!
            rec_out = await ManualActionCenterService.execute_safe_targeted_recovery(
                db, current_user=admin, customer="TenantB", dry_run=False
            )
            assert rec_out["recovered_count"] == 1
            assert rec_out["enriched_count"] >= 1
            await db.refresh(reopened_gap)
            await db.refresh(dep_gap)
            assert dep_gap.status == "AUTO_RESOLVED"
            assert reopened_gap.status == "OPEN"
            assert reopened_gap.metadata_json["recovery_provenance"]["escalated_to_human"] is True
            assert "ASSET_AND_NETWORK_INVENTORY" in reopened_gap.metadata_json["recovery_provenance"]["sources_succeeded"]

            # Reconcile also preserves reopened gap OPEN
            await ManualActionCenterService.reconcile_actions(db, actor_username="admin", persist=True)
            await db.refresh(reopened_gap)
            assert reopened_gap.status == "OPEN"

            # Safe batch approval blocks incident observation source and unattested requests
            with pytest.raises(ValueError, match="attestation_confirmed"):
                await ManualActionCenterService.safe_batch_approve_actions(
                    db,
                    current_user=admin,
                    action_ids=["MA-BATCH-1", "MA-BATCH-2"],
                    reason="Missing attest",
                    attestation_confirmed=False,
                )
            with pytest.raises(ValueError, match="Incident observations alone"):
                await ManualActionCenterService.safe_batch_approve_actions(
                    db,
                    current_user=admin,
                    action_ids=["MA-BATCH-1", "MA-BATCH-2"],
                    reason="Observation only",
                    attestation_confirmed=True,
                    evidence_type="ITSM_CHANGE_TICKET",
                    authoritative_source="INCIDENT_OBSERVATION",
                    evidence_reference="OBS-1",
                )

            # Valid equivalent batch approval + idempotency replay
            fut_until = utc_now() + timedelta(days=90)
            b_ok = await ManualActionCenterService.safe_batch_approve_actions(
                db,
                current_user=admin,
                action_ids=["MA-BATCH-1", "MA-BATCH-2"],
                reason="Verified scanner change ticket",
                attestation_confirmed=True,
                evidence_type="SCANNER_REGISTER",
                authoritative_source="ServiceNow_CMDB",
                evidence_reference="CHG-P3-100",
                valid_until=fut_until,
                idempotency_key="idem-p3-batch-1",
            )
            assert b_ok["idempotent_replay"] is False
            assert b_ok["approved_count"] == 2
            replay = await ManualActionCenterService.safe_batch_approve_actions(
                db,
                current_user=admin,
                action_ids=["MA-BATCH-1", "MA-BATCH-2"],
                reason="Verified scanner change ticket",
                attestation_confirmed=True,
                evidence_type="SCANNER_REGISTER",
                authoritative_source="ServiceNow_CMDB",
                evidence_reference="CHG-P3-100",
                valid_until=fut_until,
                idempotency_key="idem-p3-batch-1",
            )
            assert replay["idempotent_replay"] is True
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_phase3_targeted_cache_invalidation_and_four_agent_verdict_impact(monkeypatch):
    engine, sf = await _make_session()
    try:
        async with sf() as db:
            admin = _admin()
            # Track tenant-scoped cache invalidation vs other tenant preservation
            v_a_before = OrganizationalContextService.get_tenant_cache_version("TenantImpactA")
            v_b_before = OrganizationalContextService.get_tenant_cache_version("TenantImpactB")
            deleted_prefixes = []
            monkeypatch.setattr(CacheService, "invalidate_prefix", classmethod(lambda cls, p: deleted_prefixes.append(p) or 1))

            rule = Rule(
                id="rule-p3-scan",
                rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN",
                event_type="PH_RULE_HEAVY_TCP_HOST_SCAN",
                name="Port Scan Detection",
                severity="MEDIUM",
                organization_scope="TenantImpactA",
                pattern_logic='eventType = "PH_RULE_HEAVY_TCP_HOST_SCAN" AND srcIpAddr != NULL',
            )
            inc_op = Incident(
                id="inc-op-1",
                incident_id="INC-OP-1",
                customer="TenantImpactA",
                rule_id="rule-p3-scan",
                event_type="PH_RULE_HEAVY_TCP_HOST_SCAN",
                title="Scanner traffic",
                severity="MEDIUM",
                source_ip="10.55.1.10",
                reporting_ip="10.55.0.5",
                created_at=utc_now(),
            )
            ev_op = IncidentEvent(
                incident_id="inc-op-1",
                event_id="EV-OP-1",
                event_type="PH_RULE_HEAVY_TCP_HOST_SCAN",
                raw_log="srcip=10.55.1.10 dstip=10.55.0.5 dstport=443 action=accept",
                attributes={"eventType": "PH_RULE_HEAVY_TCP_HOST_SCAN", "srcIpAddr": "10.55.1.10", "destIpAddr": "10.55.0.5", "destIpPort": "443"},
            )
            # Protected holdout incident MUST be skipped and never mutated
            inc_hold = Incident(
                id="inc-hold-1",
                incident_id="INC-HOLD-1",
                customer="TenantImpactA",
                rule_id="rule-p3-scan",
                event_type="PH_RULE_HEAVY_TCP_HOST_SCAN",
                title="Holdout incident",
                severity="MEDIUM",
                source_ip="10.55.1.10",
                created_at=utc_now(),
            )
            hold_cohort = BenchmarkCohort(
                id="coh-hold-1",
                cohort_key="AIS_4_2_INDEPENDENT_HOLDOUT",
                name="Protected Holdout",
                description="Protected Holdout",
                is_frozen=True,
            )
            hold_item = BenchmarkCohortItem(
                id="coh-item-1",
                cohort_id="coh-hold-1",
                incident_db_id="inc-hold-1",
                fortisiem_incident_id="INC-HOLD-1",
                customer="TenantImpactA",
                rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN",
                certification_status="GT3_CERTIFIED",
            )
            # Prior insufficient trace for INC-OP-1
            prior_trace = FourAgentInvestigationTrace(
                id=str(uuid.uuid4()),
                trace_id="TRACE-BEFORE-1",
                incident_db_id="inc-op-1",
                fortisiem_incident_id="INC-OP-1",
                customer="TenantImpactA",
                workflow_state="ESCALATED",
                execution_status="ESCALATED",
                final_verdict="ANALYST_REVIEW",
                publication_status="NOT_ISSUED",
                verify_context_json={"sufficiency_state": "INSUFFICIENT", "supports_definitive_verdict": False},
            )
            action_row = ManualActionItem(
                id=str(uuid.uuid4()),
                action_id="MA-IMPACT-1",
                category="ORGANIZATIONAL_AUTHORIZATION",
                priority="P0",
                customer="TenantImpactA",
                dedup_key="ORG:AUTHORIZED_SCANNER:TenantImpactA",
                title="[TenantImpactA] Authorize scanner 10.55.1.10",
                affected_rules_json=["PH_RULE_HEAVY_TCP_HOST_SCAN"],
                affected_incidents_json=["INC-OP-1", "INC-HOLD-1"],
                incident_coverage_impact=2,
                status="OPEN",
                metadata_json={"context_type": "AUTHORIZED_SCANNER", "observed_entities": ["10.55.1.10"]},
            )
            db.add_all([rule, inc_op, ev_op, inc_hold, hold_cohort, hold_item, prior_trace, action_row])
            await db.commit()

            # Check deterministic prioritization + estimate vs measured separation before resolution
            listed = await ManualActionCenterService.list_actions(db, current_user=admin, customer="TenantImpactA")
            item_before = listed["items"][0]
            assert item_before["priority_score"] > 0
            assert "security_risk_score" in item_before["score_breakdown"]
            assert item_before["estimated_benefiting_incidents"] == 2
            assert item_before["impact_basis"] == "ESTIMATE_FROM_SCOPE"
            assert item_before["measured_improvement"] is None

            # Approve authoritative organizational context (historical period requires independent dual-signoff)
            assisted_res = await OrganizationalContextService.decide_assisted_onboarding_proposal(
                db,
                decision="YES_AUTHORIZED",
                actor_username=admin.username,
                is_admin=True,
                action_id="MA-IMPACT-1",
                reason="Verified Nessus change ticket CHG-55",
                attestation_confirmed=True,
                evidence_type="SCANNER_REGISTER",
                authoritative_source="CMDB",
                evidence_reference="CHG-55",
                valid_until=utc_now() + timedelta(days=90),
                historical_period_verified=True,
            )
            assert assisted_res["pending_dual_signoff"] is True
            rec_id = assisted_res["created_records"][0]["id"]
            # Creator cannot self-approve dual-signoff record
            with pytest.raises(PermissionError, match="Separation of duties"):
                await OrganizationalContextService.decide_assisted_onboarding_proposal(
                    db,
                    decision="YES_AUTHORIZED",
                    actor_username=admin.username,
                    is_admin=True,
                    record_id=rec_id,
                    reason="Self-approve attempt",
                    attestation_confirmed=True,
                    evidence_type="SCANNER_REGISTER",
                    authoritative_source="CMDB",
                    evidence_reference="CHG-55",
                )
            # Independent second Administrator completes dual-signoff approval
            second_admin = _admin("admin_second_reviewer")
            final_dec = await OrganizationalContextService.decide_assisted_onboarding_proposal(
                db,
                decision="YES_AUTHORIZED",
                actor_username=second_admin.username,
                is_admin=True,
                record_id=rec_id,
                reason="Independent second-admin verification of CHG-55",
                attestation_confirmed=True,
                evidence_type="SCANNER_REGISTER",
                authoritative_source="CMDB",
                evidence_reference="CHG-55",
            )
            assert final_dec["approval_status"] == "APPROVED"

            # Re-evaluate eligible affected incidents through 4-agent pipeline
            payload_json = {
                "verdict": "FALSE_POSITIVE",
                "proposed_verdict": "FALSE_POSITIVE",
                "confidence": 92,
                "reasoning": "Authorized scanner 10.55.1.10 verified against CMDB CHG-55.",
            }
            fake_provider = SimpleNamespace(
                model_name="Qwen/Qwen3-14B-AWQ",
                analyze_incident=AsyncMock(
                    return_value=SimpleNamespace(
                        raw_model_response=json.dumps(payload_json),
                        finish_reason="stop",
                        prompt_tokens=800,
                        completion_tokens=90,
                        model_dump=lambda mode="json": dict(payload_json),
                    )
                ),
            )
            # Re-evaluation invokes FourAgentOrchestrator via ManualActionCenterService
            from app.services.agents.orchestrator import FourAgentOrchestrator
            orig_exec = FourAgentOrchestrator.execute

            async def _wrapped_exec(cls, sess, **kwargs):
                kwargs["provider_type"] = "MOCK"
                kwargs["provider_instance"] = fake_provider
                return await orig_exec(sess, **kwargs)

            monkeypatch.setattr(FourAgentOrchestrator, "execute", classmethod(_wrapped_exec))

            re_eval = await ManualActionCenterService.re_evaluate_affected_incidents(
                db,
                current_user=admin,
                action_id="MA-IMPACT-1",
                provider_type="SIMULATED",
                max_incidents=10,
                dry_run=False,
            )

            # Only TenantImpactA cache invalidated; TenantImpactB untouched
            assert OrganizationalContextService.get_tenant_cache_version("TenantImpactA") > v_a_before
            assert OrganizationalContextService.get_tenant_cache_version("TenantImpactB") == v_b_before
            assert all("TenantImpactA" in p for p in deleted_prefixes)
            assert not any("TenantImpactB" in p for p in deleted_prefixes)

            # Holdout skipped and untouched; eligible incident re-evaluated with preserved prior trace
            mi = re_eval["measured_impact"]
            assert mi["protected_holdout_skipped"] == 1, (mi, re_eval["incidents"])
            assert mi["re_evaluated_count"] == 1, (mi, re_eval["incidents"])
            assert mi["evidence_sufficiency_delta"] == 1, (mi, re_eval["incidents"])
            assert mi["definitive_verdict_coverage_delta"] == 1, (mi, re_eval["incidents"])
            assert mi["operational_publication_enabled"] is False
            assert mi["auto_closure_enabled"] is False

            traces = (
                await db.execute(
                    select(FourAgentInvestigationTrace).where(FourAgentInvestigationTrace.fortisiem_incident_id == "INC-OP-1")
                )
            ).scalars().all()
            assert len(traces) == 2  # Prior trace preserved alongside new trace

            await db.refresh(hold_item)
            assert hold_item.certification_status == "GT3_CERTIFIED"

            # Workload summary reports measured improvement separately from estimates
            ws = await ManualActionCenterService.get_workload_optimization_summary(
                db, current_user=admin, customer="TenantImpactA"
            )
            assert ws["measured_verdict_impact"]["re_evaluated_incidents"] == 1
            assert ws["measured_verdict_impact"]["definitive_verdict_coverage_delta"] == 1
    finally:
        await engine.dispose()
