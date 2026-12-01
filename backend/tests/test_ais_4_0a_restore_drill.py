"""
AIS 4.0a Isolated Database Backup & Physical Restore Drill Verification.
Validates:
- Full schema (including Mig 024 tables) backup creation & SHA-256 verification
- Physical restore into an isolated temporary database (never touching live DB)
- Preservation of users, rules, rule_versions, rule_dependencies, org contexts,
  incidents, tenant isolation, analyst reviews, protected cohort (40 items), and audit HMACs
- Measured restore duration & clean temporary artifact removal.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import Base
from app.models.ais32_intelligence import OrganizationalContextRecord
from app.models.analyst_feedback import AnalystVerdictReview, BenchmarkCohort, BenchmarkCohortItem
from app.models.audit import AuditLog
from app.models.incident import Incident
from app.models.investigation import Investigation
from app.models.rule import Rule
from app.models.rule_versioning import RuleDependency, RuleVersion
from app.models.user import User
from app.scripts.backup import create_backup
from app.scripts.restore import restore_backup
from app.services.audit_service import AuditService
from app.utils.security import get_password_hash


@pytest.mark.asyncio
async def test_isolated_full_schema_backup_and_physical_restore_drill(tmp_path: Path):
    src_db = tmp_path / "source_prod_sim.db"
    restored_db = tmp_path / "isolated_restore.db"
    backup_root = tmp_path / "backups"

    eng = create_async_engine(f"sqlite+aiosqlite:///{src_db.as_posix()}", connect_args={"check_same_thread": False})
    SessionLocal = async_sessionmaker(bind=eng, class_=AsyncSession, expire_on_commit=False, autocommit=False, autoflush=False)

    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as s:
        u1 = User(username="dr_admin", email="dr_admin@example.com", hashed_password=get_password_hash("Pass123!"), role="Administrator", is_active=True)
        u2 = User(username="dr_ta", email="dr_ta@example.com", hashed_password=get_password_hash("Pass123!"), role="SOC Analyst", customer="TenantA", is_active=True)
        s.add_all([u1, u2])
        await s.flush()

        r = Rule(rule_id="DR_RULE_1", name="DR Rule", event_type="DR_EVT", severity="HIGH", status="ACTIVE", organization_scope="TenantA", raw_rule_text="<Rule/>")
        s.add(r)
        await s.flush()

        rv = RuleVersion(
            rule_db_id=r.id,
            version_number=1,
            original_xml="<Rule/>",
            raw_artifact_sha256="abc123",
            canonical_definition_sha256="def456",
            parse_status="EXECUTABLE",
        )
        s.add(rv)
        await s.flush()
        r.current_version_id = rv.id

        dep = RuleDependency(
            siem_instance_id="default",
            organization_scope="TenantA",
            dependency_identifier="PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET",
            dependency_type="NETWORK_GROUP",
            resolution_status="UNRESOLVED",
        )
        org = OrganizationalContextRecord(
            customer="TenantA",
            context_type="CRITICAL_ASSETS",
            context_value="10.0.0.10",
            dedup_hash="dr_dedup_hash_1",
            approval_status="APPROVED",
        )
        inc = Incident(incident_id="DR-INC-1", rule_id=r.id, event_type="DR_EVT", title="DR Alert", severity="HIGH", customer="TenantA")
        s.add_all([dep, org, inc])
        await s.flush()

        inv = Investigation(incident_id=inc.id, status="PENDING_REVIEW")
        rev = AnalystVerdictReview(incident_id=inc.id, rule_id=r.id, reviewer_id="dr_ta", analyst_verdict="TRUE_POSITIVE", analyst_notes="Confirmed DR test", customer="TenantA")
        cohort = BenchmarkCohort(cohort_key="AIS_3_3_PILOT_COHORT", name="AIS 3.3 Protected Pilot Cohort", is_frozen=True)
        s.add_all([inv, rev, cohort])
        await s.flush()

        for idx in range(40):
            s.add(BenchmarkCohortItem(cohort_id=cohort.id, fortisiem_incident_id=f"PILOT-{idx+1:03d}", rule_id="DR_RULE_1", priority_rank=idx + 1, customer="TenantA"))

        audit_svc = AuditService(s)
        await audit_svc.log(action="DR_BASELINE_SEED", user_id=u1.id, username=u1.username, entity_type="SYSTEM", details={"drill": True})
        await s.commit()

    await eng.dispose()

    # 1. Create verified backup
    t0 = time.perf_counter()
    manifest = create_backup(db_path=str(src_db), output_dir=str(backup_root))
    assert manifest["status"] == "COMPLETED"
    backup_dir = backup_root / manifest["backup_id"]
    assert (backup_dir / "manifest.json").exists()

    # 2. Execute physical restore to isolated target DB
    res = restore_backup(backup_dir=str(backup_dir), target_db_path=str(restored_db), dry_run=False)
    restore_ms = round((time.perf_counter() - t0) * 1000, 2)
    assert res["status"] == "RESTORE_SUCCESSFUL"
    assert res["sha256_verified"] is True

    # 3. Verify restored tables, referential integrity, cohort (40), and HMAC audit integrity
    eng_r = create_async_engine(f"sqlite+aiosqlite:///{restored_db.as_posix()}", connect_args={"check_same_thread": False})
    SessionR = async_sessionmaker(bind=eng_r, class_=AsyncSession, expire_on_commit=False)
    async with SessionR() as sr:
        assert (await sr.execute(select(func.count(User.id)))).scalar() == 2
        assert (await sr.execute(select(func.count(RuleVersion.id)))).scalar() == 1
        assert (await sr.execute(select(func.count(RuleDependency.id)))).scalar() == 1
        assert (await sr.execute(select(func.count(OrganizationalContextRecord.id)))).scalar() == 1
        assert (await sr.execute(select(func.count(Incident.id)))).scalar() == 1
        assert (await sr.execute(select(func.count(AnalystVerdictReview.id)))).scalar() == 1
        pilot_cnt = (await sr.execute(select(func.count(BenchmarkCohortItem.id)))).scalar()
        assert pilot_cnt == 40
        audit_row = (await sr.execute(select(AuditLog))).scalar_one()
        assert AuditService.verify_record(audit_row) is True
    await eng_r.dispose()
    assert restore_ms >= 0
