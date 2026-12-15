"""
AIS 4.1 Cycle 4a — Dependency Authenticity Verification, Org Context Discovery Proposals,
Blind GT-3 Sealing, Sequential GPU Execution Control, and Metric/Retry Integrity Tests.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base
from app.models.analyst_feedback import (
    AnalystVerdictReview,
    BenchmarkCohort,
    BenchmarkCohortItem,
    BenchmarkReviewRevision,
)
from app.models.incident import Incident, IncidentEvent
from app.models.rule import Rule
from app.models.rule_versioning import RuleDependency
from app.services.ais27_benchmark_runner import AIS27BenchmarkRunner
from app.services.ais32_benchmark_service import AIS32BenchmarkService
from app.services.fortisiem_service import FortiSIEMService
from app.services.ground_truth_certification_service import GroundTruthCertificationService
from app.services.organizational_context_service import OrganizationalContextService


@pytest.mark.asyncio
async def test_fortisiem_cmdb_does_not_fabricate_app_accelops_and_flags_non_authoritative():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    async with session_maker() as db:
        rule = Rule(
            id="rule-bog",
            rule_id="PH_RULE_BOGON_TRAFFIC",
            event_type="PH_RULE_BOGON_TRAFFIC",
            name="Traffic to bogon networks",
            severity="MEDIUM",
            status="ACTIVE",
            pattern_logic=(
                "IF reptDevIpAddr IN (Group@PH_SYS_DEVICE_FIREWALL) "
                "AND srcIpAddr NOT IN (Group@PH_SYS_APP_ACCELOPS)"
            ),
            raw_rule_text="Group@PH_SYS_DEVICE_FIREWALL Group@PH_SYS_APP_ACCELOPS",
        )
        inc = Incident(
            id="inc-8531",
            incident_id="8531",
            title="Traffic to bogon networks",
            event_type="PH_RULE_BOGON_TRAFFIC",
            customer="Demo-SOC",
            reporting_device="172.26.31.254",
            rule_id="rule-bog",
        )
        cohort = BenchmarkCohort(
            id="coh-1",
            cohort_key="AIS_4_1_DEV20",
            name="AIS 4.1 Dev 20",
            version="4.1",
            is_frozen=True,
            required_reviewers=1,
            excluded_from_learning=True,
        )
        db.add_all([
            rule,
            inc,
            cohort,
            BenchmarkCohortItem(
                id="item-8531",
                cohort_id="coh-1",
                incident_db_id="inc-8531",
                fortisiem_incident_id="8531",
                rule_id="PH_RULE_BOGON_TRAFFIC",
                rule_name="Traffic to bogon networks",
                customer="Demo-SOC",
                priority_rank=1,
                eligibility_status="ELIGIBLE",
                certification_status="GT2_SINGLE_REVIEW",
            ),
            RuleDependency(
                dependency_identifier="Group@PH_SYS_DEVICE_FIREWALL",
                dependency_type="DEVICE_GROUP",
                organization_scope="GLOBAL",
                resolution_status="UNRESOLVED",
            ),
            RuleDependency(
                dependency_identifier="Group@PH_SYS_APP_ACCELOPS",
                dependency_type="REFERENCE_LIST",
                organization_scope="GLOBAL",
                resolution_status="UNRESOLVED",
            ),
            RuleDependency(
                dependency_identifier="Group@PH_SYS_DEVICE_FSM",
                dependency_type="DEVICE_GROUP",
                organization_scope="GLOBAL",
                resolution_status="UNRESOLVED",
            ),
        ])
        await db.commit()

        class _Resp:
            def __init__(self, status_code=200, text=""):
                self.status_code = status_code
                self.text = text
                self.content = text.encode("utf-8")

        async def _fake_get(self_client, url, **kwargs):
            if "cmdbDeviceInfo" in url:
                return _Resp(
                    200,
                    "<devices>"
                    "<device><name>FSM-Super</name><accessIp>172.26.26.31</accessIp>"
                    "<deviceType><vendor>Fortinet</vendor><model>FortiSIEM</model></deviceType></device>"
                    "<device><name>FW-Lab</name><accessIp>10.1.1.1</accessIp>"
                    "<deviceType><vendor>Fortinet</vendor><model>FortiGate-100F</model></deviceType></device>"
                    "</devices>",
                )
            return _Resp(404, "not found")

        svc = FortiSIEMService(db)
        with patch.object(
            FortiSIEMService,
            "check_supervisor_connectivity",
            new=AsyncMock(return_value={"supervisor_available": True, "latency_ms": 15}),
        ), patch("httpx.AsyncClient.get", new=_fake_get):
            out = await svc.acquire_dependencies_from_siem(
                dependency_identifiers=[
                    "Group@PH_SYS_DEVICE_FIREWALL",
                    "Group@PH_SYS_DEVICE_FSM",
                    "Group@PH_SYS_APP_ACCELOPS",
                ]
            )

        resolved_ids = {r["dependency_identifier"] for r in out["resolved"]}
        assert "Group@PH_SYS_DEVICE_FIREWALL" in resolved_ids
        assert "Group@PH_SYS_DEVICE_FSM" in resolved_ids
        # Never fabricate Group@PH_SYS_APP_ACCELOPS from FSM CMDB nodes
        assert "Group@PH_SYS_APP_ACCELOPS" not in resolved_ids
        assert "Group@PH_SYS_APP_ACCELOPS" in out["unresolved"]
        assert all(r["authoritative_group_membership"] is False for r in out["resolved"])

        from sqlalchemy import select
        fw_row = (
            await db.execute(select(RuleDependency).where(RuleDependency.dependency_identifier == "Group@PH_SYS_DEVICE_FIREWALL"))
        ).scalar_one()
        assert len(fw_row.approval_state) <= 32
        assert fw_row.approval_state == "PENDING_REVIEW"

        audit = await FortiSIEMService.verify_cohort_dependency_authenticity(db, "AIS_4_1_DEV20")
        assert audit["authoritative_group_count"] == 0
        assert audit["cmdb_inferred_count"] == 1
        assert audit["unresolved_count"] == 1
        fw_ver = next(v for v in audit["verifications"] if v["dependency_identifier"] == "Group@PH_SYS_DEVICE_FIREWALL")
        assert fw_ver["authoritative_group_membership"] is False
        assert "172.26.31.254" in fw_ver["missing_cohort_reporting_devices"]
        assert fw_ver["completeness_status"] == "CMDB_HEURISTIC_NOT_AUTHORITATIVE_GROUP"

    await engine.dispose()


@pytest.mark.asyncio
async def test_org_context_auto_discovery_proposes_pending_only_never_authorizes():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    async with session_maker() as db:
        cohort = BenchmarkCohort(
            id="coh-1",
            cohort_key="AIS_4_1_DEV20",
            name="AIS 4.1 Dev 20",
            version="4.1",
            is_frozen=True,
            required_reviewers=1,
            excluded_from_learning=True,
        )
        inc = Incident(
            id="inc-8531",
            incident_id="8531",
            title="Traffic to bogon networks",
            event_type="PH_RULE_BOGON_TRAFFIC",
            customer="Demo-SOC",
            reporting_device="172.26.31.254",
            source_ip="172.26.27.50",
        )
        ev = IncidentEvent(
            id="ev-1",
            incident_id="inc-8531",
            event_id="E1",
            event_type="FortiGate-traffic",
            raw_log="srcip=172.26.27.50",
            attributes={
                "devname": "GDC-MSSP-FW2",
                "devid": "FG120GTK26016257",
                "reptDevIpAddr": "172.26.31.254",
                "srcIpAddr": "172.26.27.50",
                "srcintfrole": "lan",
                "destIpAddr": "192.0.2.50",
                "dstintfrole": "wan",
            },
        )
        db.add_all([
            cohort,
            inc,
            ev,
            BenchmarkCohortItem(
                id="item-8531",
                cohort_id="coh-1",
                incident_db_id="inc-8531",
                fortisiem_incident_id="8531",
                rule_id="PH_RULE_BOGON_TRAFFIC",
                rule_name="Traffic to bogon networks",
                customer="Demo-SOC",
                priority_rank=1,
                eligibility_status="ELIGIBLE",
                certification_status="GT2_SINGLE_REVIEW",
            ),
        ])
        await db.commit()

        disc = await OrganizationalContextService.discover_proposed_context_for_cohort(
            db,
            cohort_key="AIS_4_1_DEV20",
            persist=True,
        )
        assert disc["proposed_count"] >= 2
        assert disc["persisted_new_count"] >= 2
        assert all(r["approval_status"] == "PENDING" for r in disc["created_records"])
        assert all(r["verification_status"] == "PROPOSED" for r in disc["created_records"])

        # Proposed (PENDING) records MUST NOT authorize or even match resolve_relevant_context before human approval
        resolved_before = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="Demo-SOC",
            allowed_context_types=["INTERNAL_IP_RANGE", "ASSET_INVENTORY"],
            observed_entities={"ips": ["172.26.27.50", "172.26.31.254"]},
        )
        assert resolved_before["context_status"] == "UNKNOWN"
        assert resolved_before["authorizes_activity"] is False

        # Human approval promotes to APPROVED + VERIFIED, while ASSET_INVENTORY / INTERNAL_IP_RANGE still never grant auth
        net_rec = next(r for r in disc["created_records"] if r["context_type"] == "INTERNAL_IP_RANGE")
        await OrganizationalContextService.approve_or_revoke_record(
            db,
            record_id=net_rec["id"],
            action="APPROVE",
            actor_username="admin",
            is_admin=True,
        )
        resolved_after = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer="Demo-SOC",
            allowed_context_types=["INTERNAL_IP_RANGE"],
            observed_entities={"ips": ["172.26.27.50"]},
        )
        assert resolved_after["context_status"] == "VERIFIED_MATCH"
        assert resolved_after["authorizes_activity"] is False

    await engine.dispose()


@pytest.mark.asyncio
async def test_blind_review_seals_sibling_revisions_and_reconciliation_package():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    async with session_maker() as db:
        cohort = BenchmarkCohort(
            id="coh-1",
            cohort_key="AIS_4_1_DEV20",
            name="AIS 4.1 Dev 20",
            version="4.1",
            is_frozen=True,
            required_reviewers=1,
            excluded_from_learning=True,
        )
        rule = Rule(
            id="rule-1",
            rule_id="PH_RULE_BOGON_TRAFFIC",
            event_type="PH_RULE_BOGON_TRAFFIC",
            name="Traffic to bogon networks",
            severity="MEDIUM",
            status="ACTIVE",
            pattern_logic="IF destIpAddr IN (Group@PH_SYS_NETWORK_BOGON_NET)",
            source_type="AUTHORITATIVE_XML",
        )
        inc = Incident(
            id="inc-8531",
            incident_id="8531",
            title="Traffic to bogon networks",
            event_type="PH_RULE_BOGON_TRAFFIC",
            customer="Demo-SOC",
            rule_id="rule-1",
        )
        rev1 = AnalystVerdictReview(
            id="rev-admin-1",
            incident_id="inc-8531",
            rule_id="PH_RULE_BOGON_TRAFFIC",
            customer="Demo-SOC",
            reviewer_id="admin",
            analyst_verdict="FALSE_POSITIVE",
            analyst_notes="Prior GT-2 review",
            is_locked=True,
            is_draft=False,
            certification_round=1,
            review_mode="BENCHMARK_CERTIFICATION",
        )
        hist_rev = BenchmarkReviewRevision(
            id="hist-1",
            review_id="rev-admin-1",
            incident_id="inc-8531",
            previous_verdict="TRUE_POSITIVE",
            new_verdict="FALSE_POSITIVE",
            revised_by_user_id="admin",
            revision_reason="Updated earlier",
        )
        db.add_all([
            cohort,
            rule,
            inc,
            BenchmarkCohortItem(
                id="item-8531",
                cohort_id="coh-1",
                incident_db_id="inc-8531",
                fortisiem_incident_id="8531",
                rule_id="PH_RULE_BOGON_TRAFFIC",
                rule_name="Traffic to bogon networks",
                customer="Demo-SOC",
                priority_rank=1,
                eligibility_status="ELIGIBLE",
                certification_status="GT2_SINGLE_REVIEW",
            ),
            rev1,
            hist_rev,
        ])
        await db.commit()

        # Second independent reviewer MUST NOT see sibling reviewer's revision verdict history
        second_user = SimpleNamespace(id="u2", username="analyst_2", role="SOC Analyst", customer="Demo-SOC", is_superuser=False)
        detail = await GroundTruthCertificationService.get_incident_detail(
            db, "AIS_4_1_DEV20", "8531", second_user
        )
        assert detail.my_review is None
        assert detail.revisions == []
        assert detail.blind_review_guarantees["sibling_reviewer_verdict_hidden"] is True

        # Reconciliation package seals prior human labels when seal_prior_human_labels=True even for admin
        admin_user = SimpleNamespace(id="u1", username="admin", role="Administrator", is_superuser=True)
        pkg = await GroundTruthCertificationService.get_reconciliation_package(
            db, "AIS_4_1_DEV20", incident_ids=["8531"], current_user=admin_user, seal_prior_human_labels=True
        )
        assert pkg["prior_human_labels_sealed"] is True
        assert pkg["items"][0]["current_review"] is None
        assert pkg["items"][0]["prior_human_labels_sealed"] is True

    await engine.dispose()


@pytest.mark.asyncio
async def test_sequential_gpu_lock_prevents_concurrent_overlap_and_metric_na_handling():
    # 1. Verify sequential GPU lock serializes overlapping tasks cleanly
    active = 0
    max_active = 0
    order = []

    async def _worker(tag: str):
        nonlocal active, max_active
        async with AIS32BenchmarkService.acquire_sequential_gpu_slot(
            run_key=tag, mode="MODE_B", use_redis_lock=False
        ):
            active += 1
            max_active = max(max_active, active)
            order.append(f"start:{tag}")
            await asyncio.sleep(0.02)
            order.append(f"end:{tag}")
            active -= 1

    await asyncio.gather(_worker("run1"), _worker("run2"))
    assert max_active == 1
    assert order in (
        ["start:run1", "end:run1", "start:run2", "end:run2"],
        ["start:run2", "end:run2", "start:run1", "end:run1"],
    )

    # 2. Verify selective accuracy = None / N/A when 0 binary verdicts produced, and failed retries reconciled
    rows = [
        {
            "fortisiem_incident_id": "8562",
            "rule_id": "R1",
            "archetype": "NETWORK_RECONNAISSANCE",
            "execution_status": "FAILED",
            "human_gt_verdict": "FALSE_POSITIVE",
            "raw_llm_verdict": None,
            "validated_verdict": "REQUIRES_ATTENTION",
            "effective_operational_verdict": "REQUIRES_ATTENTION",
            "validator_status": "PROVIDER_FAILURE",
            "grounding_ratio": 0.0,
            "latency_ms": 180000.0,
            "attempts": 2,
            "retry_count": 1,
            "prompt_tokens": 7100,
            "completion_tokens": 0,
            "attempt_audit": {"first_attempt_prompt_tokens": 7100, "attempt_usage": [{"prompt_tokens": 7100}, {"prompt_tokens": 7100}]},
            "token_audit": {"max_single_request_prompt_tokens": 7100},
        },
        {
            "fortisiem_incident_id": "13445",
            "rule_id": "R2",
            "archetype": "FIREWALL_SECURITY",
            "execution_status": "COMPLETED",
            "human_gt_verdict": "FALSE_POSITIVE",
            "raw_llm_verdict": "REQUIRES_ATTENTION",
            "validated_verdict": "REQUIRES_ATTENTION",
            "effective_operational_verdict": "NOT_ISSUED",
            "validator_status": "VALIDATED",
            "grounding_ratio": 1.0,
            "latency_ms": 90000.0,
            "attempts": 1,
            "retry_count": 0,
            "prompt_tokens": 7300,
            "completion_tokens": 400,
            "attempt_audit": {"first_attempt_prompt_tokens": 7300, "attempt_usage": [{"prompt_tokens": 7300}]},
            "token_audit": {"max_single_request_prompt_tokens": 7300},
        },
    ]
    m = AIS32BenchmarkService.compute_full_metrics(rows, "validated_verdict")
    assert m["binary_gt_incidents"] == 2
    assert m["conclusive_decisions"] == 0
    assert m["selective_accuracy_pct"] is None
    assert m["selective_binary_accuracy_pct"] is None
    assert m["selective_accuracy_display"] == "N/A"
    assert m["denominator_labels"]["selective_binary_accuracy"] == "N/A"
    assert m["total_gpu_requests"] == 3
    assert m["failed_gpu_requests"] == 2
    assert m["total_retries"] == 1
    assert m["total_prompt_tokens"] == 14400
    assert m["total_completion_tokens"] == 400
    assert m["cumulative_tokens"] == 14800
    assert m["max_single_request_prompt_tokens"] == 7300
    assert m["concurrent_benchmark_executions"] == 0
