"""
AIS 4.1 Cycle 4e.1 Verification Suite:
1. RBAC Enforcement: SOC_Manager can adjudicate conflicts and read GT cohorts while blocked from User Admin;
   SOC Analyst cannot adjudicate conflicts (403).
2. Reviewer Independence: Conflicting Round-1 reviewers cannot adjudicate their own conflicts (403).
3. Blind Adjudication: While CONFLICT_PENDING_ADJUDICATION is active, GET /detail returns conflict_reviews=[],
   adjudication_result=None, prior_conflict_verdicts_hidden=True, and post-certification comparison is 403.
4. Full 9-Field Adjudication & Audit Preservation: Preserves both Round-1 reviews intact, writes round-2
   adjudication review + AnalystReviewAdjudication + AuditLog, rejects INSUFFICIENT+binary verdict (400),
   records INCONCLUSIVE as CERTIFIED_INCONCLUSIVE, updates progress counters immediately, and writes 0 LearningRecords.
5. Tenant Isolation: Tenant-scoped SOC_Manager sees only own tenant items and gets 403 on cross-tenant items.
6. Benchmark Counter Retention: A newer partial 6-incident repeatability run preserves 20/20 benchmark_executed/completed.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ais32_intelligence import IntelligenceExecutionRecord
from app.models.analyst_feedback import (
    AnalystReviewAdjudication,
    AnalystVerdictReview,
    BenchmarkCohort,
    BenchmarkCohortItem,
)
from app.models.audit import AuditLog
from app.models.incident import Incident
from app.models.learning import LearningRecord
from app.models.user import User
from app.utils.security import create_access_token, get_password_hash


async def _mk_user(
    db: AsyncSession,
    username: str,
    role: str,
    customer: str | None = None,
) -> tuple[User, str]:
    u = User(
        username=username,
        email=f"{username}@verdictum.test",
        hashed_password=get_password_hash("TestPass123!"),
        full_name=username,
        role=role,
        is_active=True,
        customer=customer,
    )
    db.add(u)
    await db.flush()
    tok = create_access_token(
        data={"sub": str(u.id), "username": u.username, "role": u.role, "customer": u.customer}
    )
    return u, tok


async def _seed_conflict_cohort(db: AsyncSession) -> BenchmarkCohort:
    cohort = BenchmarkCohort(
        cohort_key="AIS_4_1_C4E1_SYNTH",
        name="Synthetic Conflict Adjudication Test Cohort",
        description="Isolated synthetic test fixture",
        version="4.1e1",
        is_frozen=True,
        required_reviewers=2,
        excluded_from_learning=True,
    )
    db.add(cohort)
    await db.flush()

    inc1 = Incident(
        incident_id="SYNTH-C1",
        title="Synthetic Conflict 1",
        severity="MEDIUM",
        customer="Demo-SOC",
        event_type="PH_RULE_TEST_1",
    )
    inc2 = Incident(
        incident_id="SYNTH-C2",
        title="Synthetic Conflict 2 (Inconclusive)",
        severity="MEDIUM",
        customer="TenantB",
        event_type="PH_RULE_TEST_2",
    )
    db.add_all([inc1, inc2])
    await db.flush()

    it1 = BenchmarkCohortItem(
        cohort_id=cohort.id,
        incident_db_id=inc1.id,
        fortisiem_incident_id="SYNTH-C1",
        rule_id="PH_RULE_TEST_1",
        rule_name="Synthetic Rule 1",
        customer="Demo-SOC",
        is_priority=True,
        priority_rank=1,
        certification_status="CONFLICT_PENDING_ADJUDICATION",
        assigned_reviewer_1="admin_r1",
        assigned_reviewer_2="analyst_r2",
    )
    it2 = BenchmarkCohortItem(
        cohort_id=cohort.id,
        incident_db_id=inc2.id,
        fortisiem_incident_id="SYNTH-C2",
        rule_id="PH_RULE_TEST_2",
        rule_name="Synthetic Rule 2",
        customer="TenantB",
        is_priority=False,
        priority_rank=2,
        certification_status="CONFLICT_PENDING_ADJUDICATION",
        assigned_reviewer_1="admin_r1",
        assigned_reviewer_2="analyst_r2",
    )
    db.add_all([it1, it2])
    await db.flush()

    for inc, fid in ((inc1, "SYNTH-C1"), (inc2, "SYNTH-C2")):
        db.add_all([
            AnalystVerdictReview(
                incident_id=inc.id,
                rule_id=inc.event_type,
                customer=inc.customer,
                reviewer_id="admin_r1",
                analyst_verdict="FALSE_POSITIVE",
                analyst_notes="Round 1 confirmed normal HTTPS browsing.",
                detection_correctness="MATCHED",
                authorization_context="UNKNOWN",
                confidence_level="HIGH",
                evidence_sufficiency_status="SUFFICIENT",
                ground_truth_status="CONFLICT",
                benchmark_cohort_id=cohort.cohort_key,
                certification_round=1,
                review_mode="BENCHMARK_CERTIFICATION",
                is_locked=True,
                is_draft=False,
                excluded_from_learning=True,
            ),
            AnalystVerdictReview(
                incident_id=inc.id,
                rule_id=inc.event_type,
                customer=inc.customer,
                reviewer_id="analyst_r2",
                analyst_verdict="TRUE_POSITIVE",
                analyst_notes="Round 2 flagged suspicious connection.",
                detection_correctness="MATCHED",
                authorization_context="UNAUTHORIZED",
                confidence_level="MEDIUM",
                evidence_sufficiency_status="SUFFICIENT",
                ground_truth_status="CONFLICT",
                benchmark_cohort_id=cohort.cohort_key,
                certification_round=1,
                review_mode="BENCHMARK_CERTIFICATION",
                is_locked=True,
                is_draft=False,
                excluded_from_learning=True,
            ),
        ])
    await db.commit()
    return cohort


@pytest.mark.asyncio
async def test_cycle4e1_rbac_blind_adjudication_independence_and_isolation(
    client: AsyncClient, db_session: AsyncSession
):
    cohort = await _seed_conflict_cohort(db_session)
    _, r1_tok = await _mk_user(db_session, "admin_r1", "Administrator", customer=None)
    _, r2_tok = await _mk_user(db_session, "analyst_r2", "SOC Analyst", customer=None)
    _, mgr_tok = await _mk_user(db_session, "analyst_c", "SOC_Manager", customer=None)
    _, tenant_mgr_tok = await _mk_user(db_session, "mgr_demo", "SOC_Manager", customer="Demo-SOC")
    await db_session.commit()

    # 1. Least privilege: SOC_Manager cannot administer users (/api/users -> 403)
    users_res = await client.get("/api/users", headers={"Authorization": f"Bearer {mgr_tok}"})
    assert users_res.status_code == 403

    # 2. SOC Analyst cannot adjudicate conflicts (403)
    bad_role_adj = await client.post(
        f"/api/ground-truth/cohorts/{cohort.cohort_key}/incidents/SYNTH-C1/adjudicate",
        json={
            "final_verdict": "FALSE_POSITIVE",
            "rationale": "Analyst trying to adjudicate without SOC_Manager authority.",
            "detection_correctness": "MATCHED",
            "authorization_context": "NOT_APPLICABLE",
            "confidence_level": "HIGH",
            "evidence_sufficiency_status": "SUFFICIENT",
            "evidence_references": ["event_id: 1"],
        },
        headers={"Authorization": f"Bearer {r2_tok}"},
    )
    assert bad_role_adj.status_code == 403

    # 3. Independence: R1 Administrator cannot adjudicate their own conflicting review (403 + can_adjudicate=False)
    r1_det = await client.get(
        f"/api/ground-truth/cohorts/{cohort.cohort_key}/incidents/SYNTH-C1",
        headers={"Authorization": f"Bearer {r1_tok}"},
    )
    assert r1_det.status_code == 200
    assert r1_det.json()["can_adjudicate"] is False
    assert "independent" in (r1_det.json()["adjudication_blocked_reason"] or "").lower()

    self_adj = await client.post(
        f"/api/ground-truth/cohorts/{cohort.cohort_key}/incidents/SYNTH-C1/adjudicate",
        json={
            "final_verdict": "FALSE_POSITIVE",
            "rationale": "Attempt by Reviewer 1 to self-adjudicate conflict.",
            "evidence_sufficiency_status": "SUFFICIENT",
        },
        headers={"Authorization": f"Bearer {r1_tok}"},
    )
    assert self_adj.status_code == 403

    # 4. Blind Adjudication for independent third reviewer analyst_c (SOC_Manager):
    #    can_adjudicate=True, prior verdicts hidden (conflict_reviews=[]), post-cert comparison blocked (403)
    mgr_det = await client.get(
        f"/api/ground-truth/cohorts/{cohort.cohort_key}/incidents/SYNTH-C1",
        headers={"Authorization": f"Bearer {mgr_tok}"},
    )
    assert mgr_det.status_code == 200
    djson = mgr_det.json()
    assert djson["can_adjudicate"] is True
    assert djson["conflict_reviews"] == []
    assert djson["adjudication_result"] is None
    assert djson["certified_result"] is None
    assert djson["blind_review_guarantees"]["prior_conflict_verdicts_hidden"] is True
    assert djson["blind_review_guarantees"]["sibling_reviewer_verdict_hidden"] is True

    post_comp_pre = await client.get(
        f"/api/ground-truth/cohorts/{cohort.cohort_key}/incidents/SYNTH-C1/post-certification-comparison",
        headers={"Authorization": f"Bearer {mgr_tok}"},
    )
    assert post_comp_pre.status_code == 403

    # 5. Governed Certification Safety: Reject binary verdict when evidence_sufficiency_status is INSUFFICIENT
    insuff_adj = await client.post(
        f"/api/ground-truth/cohorts/{cohort.cohort_key}/incidents/SYNTH-C1/adjudicate",
        json={
            "final_verdict": "FALSE_POSITIVE",
            "rationale": "Attempting binary certification despite insufficient evidence.",
            "evidence_sufficiency_status": "INSUFFICIENT",
        },
        headers={"Authorization": f"Bearer {mgr_tok}"},
    )
    assert insuff_adj.status_code == 400

    # 6. Tenant isolation: Demo-SOC scoped SOC_Manager cannot view/adjudicate TenantB incident
    q_scoped = await client.get(
        f"/api/ground-truth/cohorts/{cohort.cohort_key}/queue",
        headers={"Authorization": f"Bearer {tenant_mgr_tok}"},
    )
    assert q_scoped.status_code == 200
    assert [it["fortisiem_incident_id"] for it in q_scoped.json()["items"]] == ["SYNTH-C1"]
    assert q_scoped.json()["cohort"]["progress"]["total"] == 1

    cross_det = await client.get(
        f"/api/ground-truth/cohorts/{cohort.cohort_key}/incidents/SYNTH-C2",
        headers={"Authorization": f"Bearer {tenant_mgr_tok}"},
    )
    assert cross_det.status_code == 403

    cross_adj = await client.post(
        f"/api/ground-truth/cohorts/{cohort.cohort_key}/incidents/SYNTH-C2/adjudicate",
        json={
            "final_verdict": "INCONCLUSIVE",
            "rationale": "Cross-tenant adjudication attempt must fail closed.",
            "evidence_sufficiency_status": "INSUFFICIENT",
        },
        headers={"Authorization": f"Bearer {tenant_mgr_tok}"},
    )
    assert cross_adj.status_code == 403

    # 7. Valid 9-field binding adjudication by analyst_c -> GT3_CERTIFIED & immediate counter updates
    adj_ok = await client.post(
        f"/api/ground-truth/cohorts/{cohort.cohort_key}/incidents/SYNTH-C1/adjudicate",
        json={
            "final_verdict": "FALSE_POSITIVE",
            "rationale": "Verified deterministic HTTPS browsing telemetry over port 443 with 0 denied flows.",
            "detection_correctness": "NOT_MATCHED",
            "authorization_context": "NOT_APPLICABLE",
            "confidence_level": "HIGH",
            "evidence_sufficiency_status": "SUFFICIENT",
            "evidence_references": ["event_id: 991", "service: Browsing"],
        },
        headers={"Authorization": f"Bearer {mgr_tok}"},
    )
    assert adj_ok.status_code == 200
    assert adj_ok.json()["certification_status"] == "GT3_CERTIFIED"
    assert adj_ok.json()["certified_verdict"] == "FALSE_POSITIVE"
    assert adj_ok.json()["prior_reviewers_preserved"] == 2
    assert adj_ok.json()["excluded_from_learning"] is True

    # Post-adjudication reveal unlocks original reviews + round-2 adjudication + updated counters
    mgr_post = await client.get(
        f"/api/ground-truth/cohorts/{cohort.cohort_key}/incidents/SYNTH-C1",
        headers={"Authorization": f"Bearer {mgr_tok}"},
    )
    assert mgr_post.status_code == 200
    pjson = mgr_post.json()
    assert len(pjson["conflict_reviews"]) == 2
    assert {r["reviewer_id"]: r["analyst_verdict"] for r in pjson["conflict_reviews"]} == {
        "admin_r1": "FALSE_POSITIVE",
        "analyst_r2": "TRUE_POSITIVE",
    }
    assert pjson["adjudication_result"] is not None
    assert pjson["adjudication_result"]["reviewer_id"] == "analyst_c"
    assert pjson["adjudication_result"]["confidence_level"] == "HIGH"
    assert pjson["adjudication_result"]["evidence_sufficiency_status"] == "SUFFICIENT"
    assert pjson["certified_result"]["certified_verdict"] == "FALSE_POSITIVE"

    # INCONCLUSIVE adjudication on SYNTH-C2 -> CERTIFIED_INCONCLUSIVE
    adj_inc = await client.post(
        f"/api/ground-truth/cohorts/{cohort.cohort_key}/incidents/SYNTH-C2/adjudicate",
        json={
            "final_verdict": "INCONCLUSIVE",
            "rationale": "Insufficient transfer authorization evidence to issue binary classification.",
            "detection_correctness": "MATCHED",
            "authorization_context": "UNKNOWN",
            "confidence_level": "MEDIUM",
            "evidence_sufficiency_status": "INSUFFICIENT",
            "evidence_references": ["bytes_out: 69.9MB"],
        },
        headers={"Authorization": f"Bearer {mgr_tok}"},
    )
    assert adj_inc.status_code == 200
    assert adj_inc.json()["certification_status"] == "CERTIFIED_INCONCLUSIVE"

    # Queue counters immediately reconciled
    q_after = await client.get(
        f"/api/ground-truth/cohorts/{cohort.cohort_key}/queue",
        headers={"Authorization": f"Bearer {mgr_tok}"},
    )
    prog = q_after.json()["cohort"]["progress"]
    assert prog["conflict_pending_adjudication"] == 0
    assert prog["gt3_certified"] == 1
    assert prog["certified_inconclusive"] == 1
    assert prog["gt3_certified_total_count"] == 2
    assert prog["certified_accuracy_eligible_count"] == 2

    # Immutable audit log + zero learning records
    auds = (
        await db_session.execute(
            select(AuditLog).where(AuditLog.action == "BENCHMARK_GT_CONFLICT_ADJUDICATED")
        )
    ).scalars().all()
    assert len(auds) == 2
    lrs = (await db_session.execute(select(LearningRecord))).scalars().all()
    assert len(lrs) == 0
    adjs = (await db_session.execute(select(AnalystReviewAdjudication))).scalars().all()
    assert len(adjs) == 2


@pytest.mark.asyncio
async def test_cycle4e1_benchmark_progress_retains_20_after_6_repeat_run(
    client: AsyncClient, db_session: AsyncSession
):
    _, mgr_tok = await _mk_user(db_session, "analyst_c_cnt", "SOC_Manager", customer=None)
    cohort = BenchmarkCohort(
        cohort_key="AIS_4_1_CNT_TEST",
        name="Counter Regression Test",
        description="Verifies 20-incident run is not overwritten by 6-incident repeat run",
        version="4.1e1",
        is_frozen=True,
        required_reviewers=2,
        excluded_from_learning=True,
    )
    db_session.add(cohort)
    await db_session.flush()

    t0 = datetime(2026, 12, 8, 13, 0, 0)
    for i in range(1, 21):
        fid = f"F{i}"
        db_session.add(
            BenchmarkCohortItem(
                cohort_id=cohort.id,
                fortisiem_incident_id=fid,
                rule_id="R1",
                rule_name="Rule",
                customer="Demo-SOC",
                certification_status="GT3_CERTIFIED",
                certified_verdict="FALSE_POSITIVE",
            )
        )
        db_session.add(
            IntelligenceExecutionRecord(
                run_id="run-full-20",
                run_key="AIS41-FULL-20",
                cohort_key=cohort.cohort_key,
                mode="MODE_B",
                fortisiem_incident_id=fid,
                rule_id="R1",
                archetype="FIREWALL_SECURITY",
                contract_id="C1",
                contract_hash="ch1",
                policy_hash="ph1",
                wire_prompt_sha256="wp1",
                model_identifier="Qwen/Qwen3-14B-AWQ",
                execution_status="COMPLETED",
                raw_llm_verdict="FALSE_POSITIVE",
                validated_verdict="FALSE_POSITIVE",
                effective_operational_verdict="ANALYST_REVIEW",
                validator_status="VALIDATED",
                grounding_ratio=1.0,
                created_at=t0 + timedelta(seconds=i),
            )
        )
    # Later 6-incident repeatability run on first 6 items
    t1 = t0 + timedelta(minutes=30)
    for i in range(1, 7):
        db_session.add(
            IntelligenceExecutionRecord(
                run_id="run-repeat-6",
                run_key="AIS41-REPEAT-6",
                cohort_key=cohort.cohort_key,
                mode="MODE_B",
                fortisiem_incident_id=f"F{i}",
                rule_id="R1",
                archetype="FIREWALL_SECURITY",
                contract_id="C1",
                contract_hash="ch1",
                policy_hash="ph1",
                wire_prompt_sha256="wp1",
                model_identifier="Qwen/Qwen3-14B-AWQ",
                execution_status="COMPLETED",
                raw_llm_verdict="FALSE_POSITIVE",
                validated_verdict="FALSE_POSITIVE",
                effective_operational_verdict="ANALYST_REVIEW",
                validator_status="VALIDATED",
                grounding_ratio=1.0,
                created_at=t1 + timedelta(seconds=i),
            )
        )
    await db_session.commit()

    q_res = await client.get(
        f"/api/ground-truth/cohorts/{cohort.cohort_key}/queue",
        headers={"Authorization": f"Bearer {mgr_tok}"},
    )
    assert q_res.status_code == 200
    prog = q_res.json()["cohort"]["progress"]
    assert prog["benchmark_executed_count"] == 20
    assert prog["benchmark_completed_count"] == 20
