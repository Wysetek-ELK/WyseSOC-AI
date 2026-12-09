"""
AIS 4.1 — Cycle 4f.1: Acceptance Threshold Approval Enablement Tests

Covers:
1. Exact preregistered Cycle 5 thresholds & frozen AIS41-C4F-CANDIDATE / Qwen3-14B-AWQ configuration hash.
2. Authorized Administrator and Global SOC_Manager (SOC Lead) approval & revocation with persistent AuditLog fields
   (timestamp, approver identity, approver role, cohort_id, threshold_hash, configuration_hash, notes).
3. Unauthorized threshold modification rejection (422 extra payload fields; 403 for SOC Analyst, Read-Only Viewer,
   and tenant-restricted non-global SOC_Manager).
4. Automatic invalidation if threshold_hash or configuration_hash mismatches stored approval.
5. Live PostgreSQL/SQLite GT-3 reconciliation for AIS_3_0_INDEPENDENT_HOLDOUT_100 with strict tenant isolation
   and blind GT label non-exposure.
6. Cycle 5 benchmark execution enforcement across AIS32 & AIS31 runners when thresholds are unapproved.
"""

from datetime import datetime, timezone
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.analyst_feedback import AnalystVerdictReview, BenchmarkCohort, BenchmarkCohortItem
from app.models.audit import AuditLog
from app.models.incident import Incident
from app.models.user import User
from app.services.ais31_benchmark_service import AIS31BenchmarkService
from app.services.ais32_benchmark_service import AIS32BenchmarkService
from app.services.blind_review_guard import AIS_3_0_HOLDOUT_COHORT_ID
from app.utils.security import create_access_token, get_password_hash


@pytest.mark.asyncio
async def test_cycle4f1_preregistered_thresholds_config_hash_and_admin_soc_lead_approval(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_user: User,
    admin_token: str,
    analyst_token: str,
    viewer_token: str,
):
    soc_lead = User(
        username="soc_lead_c",
        email="soc_lead_c@example.com",
        hashed_password=get_password_hash("SocLeadPass123!"),
        full_name="SOC Lead C",
        role="SOC_Manager",
        customer="GLOBAL",
        is_active=True,
    )
    tenant_mgr = User(
        username="tenant_mgr_gdc",
        email="tenant_mgr_gdc@example.com",
        hashed_password=get_password_hash("TenantMgr123!"),
        full_name="Tenant Manager GDC",
        role="SOC_Manager",
        customer="GDC_NOC",
        is_active=True,
    )
    db_session.add_all([soc_lead, tenant_mgr])
    await db_session.commit()
    await db_session.refresh(soc_lead)
    await db_session.refresh(tenant_mgr)

    soc_lead_token = create_access_token({"sub": soc_lead.id, "username": soc_lead.username, "role": soc_lead.role})
    tenant_mgr_token = create_access_token({"sub": tenant_mgr.id, "username": tenant_mgr.username, "role": tenant_mgr.role})

    # 1. GET initial unapproved state with exact preregistered metrics & frozen config hash
    res0 = await client.get(
        f"/api/ais32/acceptance-thresholds?cohort_key={AIS_3_0_HOLDOUT_COHORT_ID}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res0.status_code == 200
    d0 = res0.json()
    assert d0["cohort_id"] == AIS_3_0_HOLDOUT_COHORT_ID
    assert d0["status"] == "PROPOSED_PENDING_OWNER_APPROVAL"
    assert d0["persisted_in_db"] is False
    assert d0["can_approve"] is True
    assert d0["frozen_intelligence_configuration"]["candidate_profile"] == "AIS41-C4F-CANDIDATE"
    assert d0["frozen_intelligence_configuration"]["prompt_version"] == "AIS41_C4F_TRUSTWORTHY_v4.1-c4f-trustworthy"
    assert d0["frozen_intelligence_configuration"]["model_identifier"] == "Qwen/Qwen3-14B-AWQ"
    assert len(d0["configuration_hash"]) == 64
    assert len(d0["threshold_hash"]) == 64
    assert d0["metrics"] == {
        "live_inference_completion_pct": {"min": 100.0},
        "selective_binary_accuracy_pct": {"min": 90.0},
        "binary_label_decision_coverage_pct": {"min": 70.0},
        "binary_label_correct_decision_yield_pct": {"min": 63.0},
        "tp_recall_all_tps_pct": {"min": 80.0},
        "fp_recall_all_fps_pct": {"min": 80.0},
        "material_unsupported_definitive_claims": {"max": 0},
        "critical_governance_induced_errors": {"max": 0},
        "ground_truth_leakage": {"max": 0},
        "unauthorized_evidence_access": {"max": 0},
        "production_benchmark_parity": {"required": "VERIFIED"},
        "inconclusive_definitive_verdict_max_pct": {"max": 0.0},
    }

    # 2. Prevent unauthorized roles & tenant-restricted non-global manager & payload tampering
    for tok in (analyst_token, viewer_token, tenant_mgr_token):
        r_forbid = await client.post(
            "/api/ais32/acceptance-thresholds/decision",
            headers={"Authorization": f"Bearer {tok}"},
            json={"decision": "APPROVE", "cohort_key": AIS_3_0_HOLDOUT_COHORT_ID},
        )
        assert r_forbid.status_code == 403

    r_tamper = await client.post(
        "/api/ais32/acceptance-thresholds/decision",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "decision": "APPROVE",
            "cohort_key": AIS_3_0_HOLDOUT_COHORT_ID,
            "metrics": {"selective_binary_accuracy_pct": {"min": 10.0}},
        },
    )
    assert r_tamper.status_code == 422

    # 3. Authorized Global SOC Lead approves with persistent AuditLog binding
    r_soc = await client.post(
        "/api/ais32/acceptance-thresholds/decision",
        headers={"Authorization": f"Bearer {soc_lead_token}"},
        json={
            "decision": "APPROVE",
            "cohort_key": AIS_3_0_HOLDOUT_COHORT_ID,
            "notes": "SOC Lead sign-off for Cycle 5",
        },
    )
    assert r_soc.status_code == 200
    ds = r_soc.json()
    assert ds["status"] == "APPROVED"
    assert ds["persisted_in_db"] is True
    assert ds["approved_by"] == "soc_lead_c"
    assert ds["approved_by_role"] == "SOC_Manager"
    assert ds["approved_at"] is not None
    assert ds["cohort_id"] == AIS_3_0_HOLDOUT_COHORT_ID
    assert ds["configuration_hash"] == d0["configuration_hash"]
    assert len(ds["audit_history"]) == 1
    assert ds["audit_history"][0]["action"] == "APPROVE_ACCEPTANCE_THRESHOLDS"
    assert ds["audit_history"][0]["configuration_hash"] == d0["configuration_hash"]

    # Verify AuditLog DB record directly
    log_row = (
        await db_session.execute(
            select(AuditLog).where(AuditLog.resource_type == "AIS33_ACCEPTANCE_THRESHOLDS")
        )
    ).scalars().first()
    assert log_row is not None
    assert log_row.details["cohort_id"] == AIS_3_0_HOLDOUT_COHORT_ID
    assert log_row.details["configuration_hash"] == d0["configuration_hash"]
    assert log_row.details["threshold_hash"] == d0["threshold_hash"]
    assert log_row.details["approver_role"] == "SOC_Manager"

    # 4. Hash tampering in stored audit record invalidates approval automatically
    log_row.details = {**log_row.details, "configuration_hash": "0" * 64}
    await db_session.commit()
    r_inv = await client.get(
        f"/api/ais32/acceptance-thresholds?cohort_key={AIS_3_0_HOLDOUT_COHORT_ID}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r_inv.status_code == 200
    assert r_inv.json()["status"] == "PROPOSED_PENDING_OWNER_APPROVAL"
    assert r_inv.json()["invalidation_reason"] == "INTELLIGENCE_CONFIG_CHANGED"

    # 5. Administrator can approve cleanly
    r_adm = await client.post(
        "/api/ais32/acceptance-thresholds/decision",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"decision": "APPROVE", "cohort_key": AIS_3_0_HOLDOUT_COHORT_ID, "notes": "Admin verified"},
    )
    assert r_adm.status_code == 200
    assert r_adm.json()["status"] == "APPROVED"
    assert r_adm.json()["approved_by"] == "admin_test"


@pytest.mark.asyncio
async def test_cycle4f1_gt3_db_reconciliation_with_tenant_isolation_and_cycle5_gate(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_user: User,
    admin_token: str,
):
    tenant_analyst = User(
        username="analyst_gdc",
        email="analyst_gdc@example.com",
        hashed_password=get_password_hash("GdcPass123!"),
        full_name="GDC Analyst",
        role="SOC Analyst",
        customer="GDC_NOC",
        is_active=True,
    )
    db_session.add(tenant_analyst)
    await db_session.flush()

    cohort = BenchmarkCohort(
        cohort_key=AIS_3_0_HOLDOUT_COHORT_ID,
        name="Independent Holdout 100",
        version="3.0",
        is_frozen=True,
        required_reviewers=2,
        excluded_from_learning=True,
    )
    db_session.add(cohort)
    await db_session.flush()

    # Seed 2 Demo-SOC (1 GT3, 1 conflict) and 1 GDC_NOC (1 GT2)
    items_spec = [
        ("FID-DEMO-1", "Demo-SOC", "GT3_CERTIFIED", "FALSE_POSITIVE"),
        ("FID-DEMO-2", "Demo-SOC", "CONFLICT_PENDING_ADJUDICATION", None),
        ("FID-GDC-1", "GDC_NOC", "GT2_SINGLE_REVIEW", None),
    ]
    for fid, cust, status_val, gt_v in items_spec:
        inc = Incident(
            incident_id=fid,
            customer=cust,
            event_type="PH_RULE_TEST",
            title=f"Incident {fid}",
            severity=5,
        )
        db_session.add(inc)
        await db_session.flush()
        db_session.add(
            BenchmarkCohortItem(
                cohort_id=cohort.id,
                incident_db_id=inc.id,
                fortisiem_incident_id=fid,
                rule_id="PH_RULE_TEST",
                customer=cust,
                certification_status=status_val,
                certified_verdict=gt_v,
                raw_evidence_sha256="a" * 64,
                rule_definition_sha256="b" * 64,
            )
        )
        # Reconcile locked AnalystVerdictReview rows in DB
        db_session.add(
            AnalystVerdictReview(
                incident_id=inc.id,
                rule_id="PH_RULE_TEST",
                customer=cust,
                reviewer_id="rev1",
                analyst_verdict="FALSE_POSITIVE",
                review_mode="BENCHMARK_CERTIFICATION",
                certification_round=1,
                is_locked=True,
                excluded_from_learning=True,
            )
        )
        if status_val in ("GT3_CERTIFIED", "CONFLICT_PENDING_ADJUDICATION"):
            db_session.add(
                AnalystVerdictReview(
                    incident_id=inc.id,
                    rule_id="PH_RULE_TEST",
                    customer=cust,
                    reviewer_id="rev2",
                    analyst_verdict="FALSE_POSITIVE" if status_val == "GT3_CERTIFIED" else "TRUE_POSITIVE",
                    review_mode="BENCHMARK_CERTIFICATION",
                    certification_round=1,
                    is_locked=True,
                    excluded_from_learning=True,
                )
            )
    await db_session.commit()

    tenant_tok = create_access_token(
        {"sub": tenant_analyst.id, "username": tenant_analyst.username, "role": tenant_analyst.role}
    )

    # Global admin sees full 3 items reconciled across Demo-SOC (2) & GDC_NOC (1)
    r_glob = await client.get(
        f"/api/ais32/acceptance-thresholds?cohort_key={AIS_3_0_HOLDOUT_COHORT_ID}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r_glob.status_code == 200
    g_gt3 = r_glob.json()["cohort_gt3_status"]
    assert g_gt3["total"] == 3
    assert g_gt3["gt3_certified"] == 1
    assert g_gt3["gt2_single_review"] == 1
    assert g_gt3["conflict_pending_adjudication"] == 1
    assert g_gt3["first_reviews_completed_count"] == 3
    assert g_gt3["second_reviews_completed_count"] == 2
    assert g_gt3["tenant_distribution"] == {"Demo-SOC": 2, "GDC_NOC": 1}
    assert g_gt3["db_reconciliation"]["status"] == "RECONCILED"
    assert g_gt3["db_reconciliation"]["counter_mismatch_count"] == 0
    assert "certified_verdict" not in str(g_gt3)

    # Tenant-scoped GDC_NOC user ONLY sees GDC_NOC=1 (strictly isolated from Demo-SOC)
    r_ten = await client.get(
        f"/api/ais32/acceptance-thresholds?cohort_key={AIS_3_0_HOLDOUT_COHORT_ID}",
        headers={"Authorization": f"Bearer {tenant_tok}"},
    )
    assert r_ten.status_code == 200
    t_data = r_ten.json()
    assert t_data["can_approve"] is False
    t_gt3 = t_data["cohort_gt3_status"]
    assert t_gt3["is_tenant_isolated"] is True
    assert t_gt3["tenant_scope"] == "GDC_NOC"
    assert t_gt3["total"] == 1
    assert t_gt3["gt2_single_review"] == 1
    assert t_gt3["gt3_certified"] == 0
    assert t_gt3["conflict_pending_adjudication"] == 0
    assert t_gt3["tenant_distribution"] == {"GDC_NOC": 1}
    assert "Demo-SOC" not in str(t_gt3)

    # Enforce threshold approval BEFORE Cycle 5 execution (AIS32 API, AIS32 service, AIS31 service, AIS31 API)
    r_exec_api = await client.post(
        f"/api/ais32/runs/execute?cohort_key={AIS_3_0_HOLDOUT_COHORT_ID}&mode=MODE_B&background=false",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r_exec_api.status_code == 409
    assert "acceptance thresholds awaiting" in r_exec_api.json()["detail"].lower()

    with pytest.raises(PermissionError, match="acceptance thresholds awaiting"):
        await AIS32BenchmarkService.execute_mode_run(
            db_session,
            cohort_key=AIS_3_0_HOLDOUT_COHORT_ID,
            mode="MODE_B",
            transport_override=None,
        )

    with pytest.raises(PermissionError, match="acceptance thresholds awaiting"):
        await AIS31BenchmarkService.create_or_resume_run(
            db_session,
            cohort_key=AIS_3_0_HOLDOUT_COHORT_ID,
            transport_override=None,
        )

    r_ais31_api = await client.post(
        f"/api/ground-truth/ais31/cohorts/{AIS_3_0_HOLDOUT_COHORT_ID}/runs",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r_ais31_api.status_code == 409
    assert "acceptance thresholds awaiting" in r_ais31_api.json()["detail"].lower()
