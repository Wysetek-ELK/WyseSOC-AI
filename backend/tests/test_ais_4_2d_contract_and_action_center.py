"""
AIS 4.2d Comprehensive Tests:
- Alembic migration 026 non-destructive upgrade/downgrade
- Automated Rule Contract Intelligence (16-point deterministic verification, statistical baseline handling,
  certified preservation & STALE drift detection, semantic equivalence keys)
- Incident-weighted rule prioritization (P0..P3) and coverage report
- Risk-based batch human certification (8 prerequisites, exclusions, stale hash rejection, rejection
  notes requirement, individual RuleContractRecord + AuditLog + ContractBatchCertification entries)
- Server-side paginated contracts listing, filters, and export (JSON & CSV)
- Centralized Manual Action Center (7 categories, tenant isolation, deduplication, AUTO_RESOLVED)
- Historical evidence recovery snapshots (without telemetry fabrication)
- Organizational authorization gate blocking unverified auto-discovery EXPLICIT_AUTHORIZATION approvals
- Dynamic Prompt Engine v4.2d, AIS42D-CANDIDATE validator & FourAgentOrchestrator trace persistence
"""

from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect as sa_inspect, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models.ais32_intelligence import (
    ContractBatchCertification,
    ManualActionItem,
    OrganizationalContextRecord,
    RuleContractRecord,
)
from app.models.analyst_feedback import (
    AnalystReviewAdjudication,
    AnalystVerdictReview,
    BenchmarkCohort,
    BenchmarkCohortItem,
)
from app.models.audit import AuditLog
from app.database import Base
from app.models.four_agent import EvidencePreservationSnapshot, FourAgentInvestigationTrace
from app.models.incident import Incident, IncidentEvent
from app.models.rule import Rule
from app.services.agents.agent_investigate import EvidencePreservationService
from app.services.agents.dynamic_prompt_engine import DYNAMIC_PROMPT_ENGINE_VERSION_42D
from app.services.agents.orchestrator import FourAgentOrchestrator
from app.services.deterministic_rule_engine import classify_rule_support
from app.services.model_provider.base import BaseModelProvider, StructuredModelVerdict
from app.services.manual_action_center_service import ManualActionCenterService
from app.services.organizational_context_service import OrganizationalContextService
from app.services.rule_contract_intelligence_service import RuleContractIntelligenceService


class _FakeModelBackend42D(BaseModelProvider):
    def __init__(self, verdict_payload: dict):
        self._payload = verdict_payload
        self.calls = 0
        self.last_system_prompt = ""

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
        p = dict(self._payload)
        return StructuredModelVerdict(
            incident_id=str(incident_payload.get("incident_id", "0")),
            rule_id=str(rule_spec.get("rule_id", "RULE")),
            verdict=p.get("proposed_verdict") or p.get("verdict") or "TRUE_POSITIVE",
            confidence=float(p.get("confidence", 86.0)),
            reason=str(p.get("reason", "Verified telemetry confirms rule condition.")),
            supporting_evidence=list(p.get("supporting_evidence_references") or []),
            missing_evidence=list(p.get("missing_material_evidence") or []),
            analyst_questions=list(p.get("recommended_analyst_actions") or []),
            model_identifier="Qwen/Qwen3-14B-AWQ",
            prompt_tokens=950,
            completion_tokens=160,
            total_tokens=1110,
            raw_model_response="{}",
            finish_reason="stop",
            supporting_claims=p.get("supporting_claims") or [],
        )


async def _make_memory_db() -> AsyncSession:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return sess()


def _admin_user(username: str = "admin_sec") -> SimpleNamespace:
    return SimpleNamespace(
        id="user-admin-1",
        username=username,
        role="ADMIN",
        customer=None,
        organization_scope=None,
    )


def _tenant_user(username: str, customer: str) -> SimpleNamespace:
    return SimpleNamespace(
        id=f"user-{customer}",
        username=username,
        role="ANALYST",
        customer=customer,
        organization_scope=customer,
    )


def _seed_rule_with_xml(
    *,
    rule_id: str,
    name: str,
    pattern_logic: str,
    source_type: str = "AUTHORITATIVE_XML",
    status: str = "ENABLED",
) -> Rule:
    return Rule(
        rule_id=rule_id,
        name=name,
        event_type=rule_id,
        severity="MEDIUM",
        status=status,
        source_type=source_type,
        current_version_number=1,
        pattern_logic=pattern_logic,
        raw_rule_text=pattern_logic,
        organization_scope="GLOBAL",
    )


def test_alembic_026_upgrade_downgrade_non_destructive(tmp_path, monkeypatch):
    from app.config import settings

    db_file = tmp_path / "ais42d_mig_test.db"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    sync_url = f"sqlite:///{db_file.as_posix()}"
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    cfg = Config(os.path.join(backend_dir, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(backend_dir, "alembic"))
    cfg.set_main_option("version_locations", os.path.join(backend_dir, "alembic", "versions"))
    cfg.set_main_option("sqlalchemy.url", async_url)

    monkeypatch.setattr(settings, "DATABASE_URL", async_url)
    monkeypatch.setattr(settings, "SYNC_DATABASE_URL", sync_url)

    command.upgrade(cfg, "025_ais42c_four_agent_and_evidence_preservation")
    command.upgrade(cfg, "head")

    engine = create_engine(sync_url)
    with engine.connect() as conn:
        tables = sa_inspect(conn).get_table_names()
        assert "contract_batch_certifications" in tables
        assert "manual_action_items" in tables
        rc_cols = [x["name"] for x in sa_inspect(conn).get_columns("ais32_rule_contracts")]
        for col in (
            "lifecycle_state",
            "risk_tier",
            "priority_tier",
            "incident_count",
            "dependency_status",
            "batch_eligible",
            "equivalence_group_key",
            "verification_summary_json",
            "stale_reason",
        ):
            assert col in rc_cols, f"Missing column {col} in ais32_rule_contracts"

    command.downgrade(cfg, "025_ais42c_four_agent_and_evidence_preservation")
    with engine.connect() as conn:
        tables_after = sa_inspect(conn).get_table_names()
        assert "contract_batch_certifications" not in tables_after
        assert "manual_action_items" not in tables_after
        rc_cols_after = [x["name"] for x in sa_inspect(conn).get_columns("ais32_rule_contracts")]
        assert "lifecycle_state" not in rc_cols_after

    command.upgrade(cfg, "head")
    engine.dispose()


@pytest.mark.asyncio
async def test_reconcile_inventory_16_checks_statistical_rules_and_stale_drift():
    db = await _make_memory_db()
    try:
        # 1. Clean rule with full XML & no missing dependencies -> HUMAN_APPROVAL_PENDING & batch_eligible=True
        r_clean_a = _seed_rule_with_xml(
            rule_id="PH_RULE_TEST_FW_DENY_A",
            name="Firewall High Deny Burst A",
            pattern_logic=(
                "IF Event Type IN (PH_DEV_MON_NET_FW_DENY) AND Action = DENY "
                "WHERE COUNT(DISTINCT Destination Port) >= 10 "
                "GROUP BY Source IP Time window: in any 5 minute time window"
            ),
        )
        # 2. Structurally equivalent rule -> should receive identical equivalence_group_key
        r_clean_b = _seed_rule_with_xml(
            rule_id="PH_RULE_TEST_FW_DENY_B",
            name="Firewall High Deny Burst B (Completely Different Name)",
            pattern_logic=(
                "IF Event Type IN (PH_DEV_MON_NET_FW_DENY) AND Action = DENY "
                "WHERE COUNT(DISTINCT Destination Port) >= 20 "
                "GROUP BY Source IP Time window: in any 5 minute time window"
            ),
        )
        # 3. Statistical baseline rule -> classify_rule_support remains executable=False,
        #    yet AST parses statistically without batch auto-eligibility
        r_stat = _seed_rule_with_xml(
            rule_id="PH_RULE_TEST_STAT_BASELINE",
            name="Anomalous Bytes Out Baseline",
            pattern_logic=(
                "IF Event Type = PH_DEV_MON_NET_FLOW "
                "WHERE AVG(Sent Bytes) > STAT_AVG(Sent Bytes) + 3 * STAT_STDDEV(Sent Bytes) "
                "GROUP BY Source IP Time window: in any 10 minute time window"
            ),
        )
        # 4. Dependency blocked rule -> lifecycle BLOCKED
        r_dep_gap = _seed_rule_with_xml(
            rule_id="PH_RULE_TEST_DEP_GAP",
            name="Restricted Admin Asset Access",
            pattern_logic=(
                "IF Event Type IN (Group@PH_SYS_EVENT_MISSING_EVG) "
                "WHERE COUNT(*) >= 3 GROUP BY Destination IP Time window: in any 5 minute time window"
            ),
        )
        # 5. Missing XML rule -> lifecycle BLOCKED
        r_no_xml = _seed_rule_with_xml(
            rule_id="PH_RULE_TEST_NO_XML",
            name="Unimported Placeholder Rule",
            pattern_logic="IF Event Type = TEST WHERE COUNT(*) >= 2 GROUP BY Source IP Time window: in any 5 minute time window",
            source_type="METADATA_ONLY",
        )
        db.add_all([r_clean_a, r_clean_b, r_stat, r_dep_gap, r_no_xml])
        await db.flush()

        # Verify AIS 3.5 invariant preserved on statistical rule
        stat_sup = classify_rule_support(r_stat)
        assert stat_sup["executable"] is False
        assert "STATISTICAL_BASELINE_FUNCTION" in (stat_sup.get("unsupported_operators") or [])

        # Add P0 cohort + P1 incidents
        cohort = BenchmarkCohort(cohort_key="AIS_4_1_DEV20", name="Dev20", description="Dev cohort")
        db.add(cohort)
        await db.flush()
        db.add(
            BenchmarkCohortItem(
                cohort_id=cohort.id,
                fortisiem_incident_id="9001",
                rule_id="PH_RULE_TEST_FW_DENY_A",
            )
        )
        for i in range(6):
            db.add(
                Incident(
                    incident_id=f"900{i+1}",
                    title="Incident",
                    event_type="PH_RULE_TEST_FW_DENY_A" if i < 4 else "PH_RULE_TEST_DEP_GAP",
                    customer="TenantA",
                    rule_id=r_clean_a.id if i < 4 else r_dep_gap.id,
                )
            )
        await db.commit()

        res = await RuleContractIntelligenceService.reconcile_all_rule_contracts(db, actor_username="tester")
        assert res["total_rules"] == 5
        assert res["created"] == 5

        recs = {
            r.fortisiem_rule_id: r
            for r in (await db.execute(select(RuleContractRecord).where(RuleContractRecord.is_active.is_(True)))).scalars().all()
        }

        # Clean rules must be machine verified / human approval pending & batch eligible with identical equiv key
        assert recs["PH_RULE_TEST_FW_DENY_A"].lifecycle_state == "HUMAN_APPROVAL_PENDING"
        assert recs["PH_RULE_TEST_FW_DENY_A"].batch_eligible is True
        assert recs["PH_RULE_TEST_FW_DENY_A"].priority_tier == "P0"
        assert recs["PH_RULE_TEST_FW_DENY_A"].incident_count == 4
        assert recs["PH_RULE_TEST_FW_DENY_B"].batch_eligible is True
        assert recs["PH_RULE_TEST_FW_DENY_A"].equivalence_group_key is not None
        assert recs["PH_RULE_TEST_FW_DENY_A"].equivalence_group_key == recs["PH_RULE_TEST_FW_DENY_B"].equivalence_group_key

        # Missing dependency & missing XML rules must be BLOCKED
        assert recs["PH_RULE_TEST_DEP_GAP"].lifecycle_state == "BLOCKED"
        assert recs["PH_RULE_TEST_DEP_GAP"].dependency_status == "MISSING"
        assert recs["PH_RULE_TEST_DEP_GAP"].batch_eligible is False

        assert recs["PH_RULE_TEST_NO_XML"].lifecycle_state == "BLOCKED"
        assert recs["PH_RULE_TEST_NO_XML"].batch_eligible is False

        # Batch certify clean rules -> CERTIFIED + AuditLog + ContractBatchCertification
        cert_res = await RuleContractIntelligenceService.execute_batch_certification(
            db,
            rule_ids=["PH_RULE_TEST_FW_DENY_A", "PH_RULE_TEST_FW_DENY_B", "PH_RULE_TEST_DEP_GAP"],
            excluded_rule_ids=["PH_RULE_TEST_FW_DENY_B"],
            expected_contract_hashes={
                "PH_RULE_TEST_FW_DENY_A": recs["PH_RULE_TEST_FW_DENY_A"].contract_hash,
            },
            action="CERTIFY",
            review_notes="Verified AST & dependencies for firewall deny burst group.",
            actor_username="admin_sec",
            actor_user_id="user-admin-1",
            equivalence_group_key=recs["PH_RULE_TEST_FW_DENY_A"].equivalence_group_key,
        )
        assert cert_res["processed_rule_ids"] == ["PH_RULE_TEST_FW_DENY_A"]
        assert len(cert_res["skipped_ineligible"]) == 1
        assert cert_res["skipped_ineligible"][0]["rule_id"] == "PH_RULE_TEST_DEP_GAP"

        batches = (await db.execute(select(ContractBatchCertification))).scalars().all()
        assert len(batches) == 1
        assert batches[0].batch_id == cert_res["batch_id"]

        audits = (
            await db.execute(select(AuditLog).where(AuditLog.action == "RULE_CONTRACT_BATCH_CERTIFY"))
        ).scalars().all()
        assert len(audits) == 1

        # Re-reconcile preserves CERTIFIED when unchanged
        res_pres = await RuleContractIntelligenceService.reconcile_all_rule_contracts(db, actor_username="tester")
        assert res_pres["preserved_certified"] == 1

        # Simulate rule XML drift on certified rule -> marks STALE cleanly
        r_clean_a.pattern_logic = (
            "IF Event Type IN (PH_DEV_MON_NET_FW_DENY) AND Action = DENY "
            "WHERE COUNT(DISTINCT Destination Port) >= 99 "
            "GROUP BY Source IP Time window: in any 5 minute time window"
        )
        db.add(r_clean_a)
        await db.commit()

        res_stale = await RuleContractIntelligenceService.reconcile_all_rule_contracts(db, actor_username="tester")
        assert res_stale["stale_invalidated"] == 1

        stale_rec = (
            await db.execute(
                select(RuleContractRecord).where(
                    RuleContractRecord.fortisiem_rule_id == "PH_RULE_TEST_FW_DENY_A",
                    RuleContractRecord.is_active.is_(True),
                )
            )
        ).scalar_one()
        assert stale_rec.lifecycle_state == "STALE"
        assert stale_rec.stale_reason == "RULE_DEFINITION_HASH_CHANGED"

        # Stale contract cannot be batch-certified using stale hash
        with pytest.raises(ValueError):
            await RuleContractIntelligenceService.execute_batch_certification(
                db,
                rule_ids=["PH_RULE_TEST_FW_DENY_A"],
                expected_contract_hashes={"PH_RULE_TEST_FW_DENY_A": "deadbeef"},
                action="CERTIFY",
                review_notes="Should fail",
                actor_username="admin_sec",
            )
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_batch_reject_requires_notes_and_paginated_coverage_export():
    db = await _make_memory_db()
    try:
        r1 = _seed_rule_with_xml(
            rule_id="PH_RULE_BATCH_REJ_1",
            name="SSH Brute Force",
            pattern_logic=(
                "IF Event Type IN (PH_DEV_MON_LOGON_FAIL) "
                "WHERE COUNT(*) >= 10 GROUP BY Source IP Time window: in any 5 minute time window"
            ),
        )
        db.add(r1)
        await db.commit()

        await RuleContractIntelligenceService.reconcile_all_rule_contracts(db)
        with pytest.raises(ValueError, match="review_notes is required"):
            await RuleContractIntelligenceService.execute_batch_certification(
                db,
                rule_ids=["PH_RULE_BATCH_REJ_1"],
                action="REJECT",
                review_notes="",
                actor_username="admin_sec",
            )

        res_rej = await RuleContractIntelligenceService.execute_batch_certification(
            db,
            rule_ids=["PH_RULE_BATCH_REJ_1"],
            action="REJECT",
            review_notes="Needs explicit service account allowlist scope.",
            actor_username="admin_sec",
        )
        assert res_rej["action"] == "REJECT"
        assert res_rej["processed_rule_ids"] == ["PH_RULE_BATCH_REJ_1"]

        paginated = await RuleContractIntelligenceService.list_contracts_paginated(
            db, current_user=_admin_user(), page=1, page_size=10, status_filter="ALL", pending_only=False
        )
        assert paginated["total"] == 1
        assert paginated["items"][0]["lifecycle_state"] == "REJECTED"

        cov = await RuleContractIntelligenceService.get_incident_weighted_coverage_report(
            db, current_user=_admin_user()
        )
        assert cov["total_rule_count"] == 1
        assert "priority_breakdown" in cov

        csv_body, csv_mime = await RuleContractIntelligenceService.export_inventory(
            db, current_user=_admin_user(), fmt="csv"
        )
        assert csv_mime == "text/csv"
        assert "PH_RULE_BATCH_REJ_1" in csv_body
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_manual_action_center_7_domains_tenant_isolation_and_auto_resolve():
    db = await _make_memory_db()
    try:
        # 1. Dependency gap & unsupported rule
        r_dep = _seed_rule_with_xml(
            rule_id="PH_RULE_MA_DEP",
            name="MA Dep Gap",
            pattern_logic="IF Event Type IN (Group@PH_SYS_EVENT_UNKNOWN_Z) WHERE COUNT(*) >= 2 GROUP BY Source IP Time window: in any 5 minute time window",
        )
        # 2. Eligible contract for certification
        r_cert = _seed_rule_with_xml(
            rule_id="PH_RULE_MA_CERT",
            name="MA Eligible Rule",
            pattern_logic="IF Event Type IN (PH_DEV_MON_FW_ALLOW) WHERE COUNT(*) >= 5 GROUP BY Source IP Time window: in any 5 minute time window",
        )
        db.add_all([r_dep, r_cert])
        await db.flush()

        # Org context pending for TenantA and TenantB
        db.add_all([
            OrganizationalContextRecord(
                id="org-ta-1",
                customer="TenantA",
                context_type="AUTHORIZED_SCANNER",
                context_value="10.10.1.5",
                match_pattern="10.10.1.5",
                dedup_hash="hash-ta-1",
                approval_status="PENDING",
                verification_status="UNVERIFIED",
                source_system="AUTO_DISCOVERY_PROPOSAL",
                created_by="system",
            ),
            OrganizationalContextRecord(
                id="org-tb-1",
                customer="TenantB",
                context_type="AUTHORIZED_SCANNER",
                context_value="10.20.2.5",
                match_pattern="10.20.2.5",
                dedup_hash="hash-tb-1",
                approval_status="PENDING",
                verification_status="UNVERIFIED",
                source_system="MANUAL_UPLOAD",
                created_by="system",
            ),
        ])
        # Missing authoritative evidence snapshot for TenantA
        db.add(
            EvidencePreservationSnapshot(
                id="snap-ta-1",
                fortisiem_incident_id="77001",
                customer="TenantA",
                snapshot_sha256="a" * 64,
                raw_events_sha256="b" * 64,
                rule_id="PH_RULE_MA_CERT",
                evidence_availability_status="EVIDENCE_NOT_RETRIEVED",
                preservation_status="PRESERVED",
                raw_event_count=0,
            )
        )
        # Ground truth conflict (disputed review awaiting adjudication)
        inc_gt = Incident(incident_id="77002", title="GT Conflict", event_type="PH_RULE_MA_CERT", customer="TenantA")
        db.add(inc_gt)
        await db.flush()
        rev1 = AnalystVerdictReview(
            id="rev-gt-1",
            incident_id=inc_gt.id,
            rule_id="PH_RULE_MA_CERT",
            customer="TenantA",
            reviewer_id="rev1",
            analyst_verdict="TRUE_POSITIVE",
            ground_truth_status="DISPUTED",
        )
        db.add(rev1)
        await db.commit()

        await RuleContractIntelligenceService.reconcile_all_rule_contracts(db)
        rec_res = await ManualActionCenterService.reconcile_actions(db, actor_username="admin_sec", persist=True)
        assert rec_res["opened"] >= 4

        # TenantA analyst sees TenantA + GLOBAL actions ONLY, never TenantB
        ta_list = await ManualActionCenterService.list_actions(db, current_user=_tenant_user("alice_ta", "TenantA"))
        assert all(it["tenant"] in ("TenantA", "GLOBAL") for it in ta_list["items"])
        assert not any(it["tenant"] == "TenantB" for it in ta_list["items"])

        # Cross-tenant customer query is rejected with PermissionError
        with pytest.raises(PermissionError):
            await ManualActionCenterService.list_actions(
                db, current_user=_tenant_user("alice_ta", "TenantA"), customer="TenantB"
            )

        # Auto-discovery EXPLICIT_AUTHORIZATION record cannot be approved without supporting evidence/reason
        with pytest.raises(ValueError, match="supporting evidence"):
            await OrganizationalContextService.approve_or_revoke_record(
                db,
                record_id="org-ta-1",
                action="APPROVE",
                actor_username="admin_sec",
                is_admin=True,
                reason="",
            )

        # Resolve GT conflict by adjudicating, resolve missing evidence snapshot, then re-reconcile -> AUTO_RESOLVED
        db.add(
            AnalystReviewAdjudication(
                review_id="rev-gt-1",
                incident_id=inc_gt.id,
                adjudicator_user_id="lead_soc",
                final_verdict="TRUE_POSITIVE",
                adjudication_rationale="Resolved by senior analyst review",
            )
        )
        snap = (
            await db.execute(select(EvidencePreservationSnapshot).where(EvidencePreservationSnapshot.id == "snap-ta-1"))
        ).scalar_one()
        snap.evidence_availability_status = "EVIDENCE_PRESENT"
        snap.raw_event_count = 3
        db.add(snap)
        await db.commit()

        rec_res2 = await ManualActionCenterService.reconcile_actions(db, actor_username="admin_sec", persist=True)
        assert rec_res2["auto_resolved"] >= 2

        auto_rows = (
            await db.execute(select(ManualActionItem).where(ManualActionItem.status == "AUTO_RESOLVED"))
        ).scalars().all()
        assert len(auto_rows) >= 2
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_evidence_recovery_and_ais42d_four_agent_trace_persistence():
    db = await _make_memory_db()
    try:
        rule = _seed_rule_with_xml(
            rule_id="PH_RULE_42D_SCAN_TEST",
            name="Heavy TCP Host Scan",
            pattern_logic=(
                "IF Event Type IN (PH_DEV_MON_NET_FW_PERMIT) "
                "WHERE COUNT(DISTINCT Destination IP) >= 15 "
                "GROUP BY Source IP Time window: in any 5 minute time window"
            ),
        )
        db.add(rule)
        await db.flush()

        inc_empty = Incident(
            incident_id="88001",
            title="Empty Historical Scan",
            event_type="PH_RULE_42D_SCAN_TEST",
            customer="Demo-SOC",
            source_ip="10.99.1.50",
            rule_id=rule.id,
        )
        inc_full = Incident(
            incident_id="88002",
            title="Heavy TCP Host Scan From Unknown Host",
            event_type="PH_RULE_42D_SCAN_TEST",
            customer="Demo-SOC",
            source_ip="203.0.113.77",
            severity="HIGH",
            rule_id=rule.id,
            raw_payload={"count": 24, "customer": "Demo-SOC", "destIpAddr": "172.26.20.10"},
        )
        db.add_all([inc_empty, inc_full])
        await db.flush()
        db.add(
            IncidentEvent(
                incident_id=inc_full.id,
                event_id="EV-88002-1",
                event_type="PH_DEV_MON_NET_FW_PERMIT",
                raw_log="PERMIT src=203.0.113.77 dst=172.26.20.10 dpt=443",
                attributes={"srcIpAddr": "203.0.113.77", "destIpAddr": "172.26.20.10", "destPort": 443, "count": 24},
            )
        )
        await db.commit()

        # Recover historical evidence without live SIEM -> classifies explicit unavailability, never fabricates
        rec_cov = await EvidencePreservationService.recover_cohort_evidence(
            db, incident_ids=["88001", "88002"], allow_live_siem_query=False
        )
        assert rec_cov["total_evaluated"] == 2
        assert rec_cov["availability_breakdown"].get("EVIDENCE_PRESENT", 0) >= 1
        assert rec_cov["availability_breakdown"].get("EVIDENCE_NOT_RETRIEVED", 0) >= 1

        # Verify AIS42D dynamic prompt version constant & FourAgentOrchestrator end-to-end trace persistence
        fake_backend = _FakeModelBackend42D({
            "proposed_verdict": "TRUE_POSITIVE",
            "confidence": 88.0,
            "reason": "External source 203.0.113.77 scanned multiple destinations with count 24 and no authorized scanner exception.",
            "supporting_claims": [
                {
                    "claim": "External IP 203.0.113.77 generated 24 connection events exceeding scan threshold >= 15.",
                    "evidence_ref": "raw_events[0].srcIpAddr=203.0.113.77",
                    "evidence_source": "raw_events",
                }
            ],
        })

        res = await FourAgentOrchestrator.execute(
            db,
            incident=inc_full,
            rule=rule,
            mode="MODE_C",
            candidate_profile="AIS42D-CANDIDATE",
            provider_instance=fake_backend,
            allow_live_siem_query=False,
            verify_remote_tokenize=False,
            persist_trace=True,
        )
        await db.commit()

        assert fake_backend.calls == 1
        assert "AIS42" in fake_backend.last_system_prompt or DYNAMIC_PROMPT_ENGINE_VERSION_42D in fake_backend.last_system_prompt
        assert "FACT-DIST-" in fake_backend.last_system_prompt or "DYNAMIC PROMPT ENGINE (v4.2d-four-agent)" in fake_backend.last_system_prompt
        assert res.analyze_output is not None
        assert res.analyze_output.dynamic_prompt_version == DYNAMIC_PROMPT_ENGINE_VERSION_42D
        assert res.operational_publication_enabled is False
        assert res.publication_status == "NOT_ISSUED"

        trace = (
            await db.execute(
                select(FourAgentInvestigationTrace).where(FourAgentInvestigationTrace.fortisiem_incident_id == "88002")
            )
        ).scalar_one()
        assert trace.candidate_profile == "AIS42D-CANDIDATE"
        assert trace.dynamic_prompt_version == DYNAMIC_PROMPT_ENGINE_VERSION_42D
    finally:
        await db.close()
