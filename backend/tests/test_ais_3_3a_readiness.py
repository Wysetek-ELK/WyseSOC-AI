"""
AIS 3.3a — Targeted Readiness, XML Security, Contract Drift Invalidation,
Contract Certification Lifecycle, and Benchmark Readiness Gate Tests.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models.ais32_intelligence import OrganizationalContextRecord
from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
from app.models.incident import Incident
from app.models.rule import Rule
from app.models.user import User
from app.services.ais32_benchmark_service import AIS32BenchmarkService, AIS_3_3_PILOT_COHORT_ID
from app.services.fortisiem_service import FortiSIEMService
from app.services.rule_intelligence_engine import RuleIntelligenceEngine
from app.utils.datetime_utils import utc_now
from app.utils.security import create_access_token, get_password_hash


@pytest.mark.asyncio
async def test_xml_bundle_rejects_doctype_xxe_null_and_oversized():
    svc = FortiSIEMService(db=None)  # type: ignore[arg-type]

    xxe_payload = """<?xml version="1.0"?>
    <!DOCTYPE foo [ <!ENTITY xxe SYSTEM "file:///etc/passwd"> ]>
    <Rules><Rule id="R1"><Name>&xxe;</Name></Rule></Rules>
    """
    with pytest.raises(ValueError, match="DTD/ENTITY"):
        await svc.import_authoritative_rule_bundle(xxe_payload, format_type="XML")

    assert svc._parse_xml_rule(xxe_payload, "R1", "R1") is None

    with pytest.raises(ValueError, match="null byte"):
        svc._validate_safe_xml_payload("<Rule id='R1'>\x00</Rule>")

    with pytest.raises(ValueError, match="maximum allowed size"):
        svc._validate_safe_xml_payload("<Rule>" + ("A" * 200) + "</Rule>", max_bytes=100)


@pytest.mark.asyncio
async def test_contract_lifecycle_history_and_rule_definition_drift_invalidation():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _override_get_db():
        async with async_session() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db

    async with async_session() as db:
        adm = User(
            id="adm-33a",
            username="ais33a_admin",
            email="ais33a@example.com",
            hashed_password=get_password_hash("StrongAdminPass123!"),
            role="Administrator",
            is_active=True,
        )
        db.add(adm)
        rule = Rule(
            rule_id="PH_RULE_TEST_DRIFT",
            name="Test Drift Rule",
            event_type="PH_RULE_TEST_DRIFT",
            severity="HIGH",
            status="ACTIVE",
            pattern_logic="IF Event Type = A WHERE COUNT(Matched Events) >= 2",
            raw_rule_text="IF Event Type = A WHERE COUNT(Matched Events) >= 2",
            parsed_metadata={"source": "AUTHORITATIVE_XML_IMPORT", "definition_status": "VERIFIED"},
        )
        db.add(rule)
        await db.commit()
        tok = create_access_token({"sub": adm.id, "username": adm.username, "role": adm.role})

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Request correction -> Approve -> Verify history
        r_corr = await client.post(
            "/api/ais32/contracts/PH_RULE_TEST_DRIFT",
            json={"overrides": {}, "approve": False, "action": "REQUEST_CORRECTION", "review_notes": "Check window"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r_corr.status_code == 200
        assert r_corr.json()["approval_state"] == "CORRECTION_REQUESTED"

        r_app = await client.post(
            "/api/ais32/contracts/PH_RULE_TEST_DRIFT",
            json={"overrides": {}, "approve": True, "action": "APPROVE", "review_notes": "Verified v1"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r_app.status_code == 200
        assert r_app.json()["approval_state"] == "APPROVED"

        r_hist = await client.get(
            "/api/ais32/contracts/PH_RULE_TEST_DRIFT/history",
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r_hist.status_code == 200
        assert r_hist.json()["total"] == 2
        assert r_hist.json()["history"][0]["approval_state"] == "APPROVED"

        # 2. Mutate authoritative XML rule definition -> stale approval MUST invalidate automatically
        xml_v2 = """
        <Rules>
          <Rule id="PH_RULE_TEST_DRIFT" active="true">
            <Name>Test Drift Rule</Name>
            <IncidentDef eventType="PH_RULE_TEST_DRIFT" severity="8" />
            <PatternClause window="600">
              <SubPattern id="sp1">
                <SingleEvtConstr>Event Type = A</SingleEvtConstr>
                <GroupEvtConstr>COUNT(Matched Events) &gt;= 5</GroupEvtConstr>
                <GroupByAttr>Source IP</GroupByAttr>
              </SubPattern>
            </PatternClause>
          </Rule>
        </Rules>
        """
        r_imp = await client.post(
            "/api/fortisiem/import-rules-bundle",
            json={"bundle_text": xml_v2, "format_type": "XML"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r_imp.status_code == 200
        assert r_imp.json()["imported_count"] == 1

        r_det = await client.get(
            "/api/ais32/contracts/PH_RULE_TEST_DRIFT",
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r_det.status_code == 200
        det = r_det.json()
        assert det["approval_state"] == "PROVISIONAL"
        assert any("re-certification required" in x for x in det["detection_limitations"])
        assert "COUNT(Matched Events) >= 5" in det["authoritative_definition"]["pattern_logic"]

    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_overview_readiness_and_pilot_live_benchmark_gate():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _override_get_db():
        async with async_session() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db

    async with async_session() as db:
        adm = User(
            id="adm-gate",
            username="gate_admin",
            email="gate@example.com",
            hashed_password=get_password_hash("StrongAdminPass123!"),
            role="Administrator",
            is_active=True,
        )
        db.add(adm)
        now = utc_now()
        db.add(
            OrganizationalContextRecord(
                customer="DEFAULT",
                context_type="AUTHORIZED_SCANNER",
                context_value="10.0.0.5",
                match_pattern="10.0.0.5",
                dedup_hash="h1" * 32,
                approval_status="PENDING",
                created_by="adm",
            )
        )
        db.add(
            OrganizationalContextRecord(
                customer="DEFAULT",
                context_type="MAINTENANCE_WINDOW",
                context_value="old-mw",
                match_pattern="old-mw",
                dedup_hash="h2" * 32,
                approval_status="APPROVED",
                valid_from=now - timedelta(days=10),
                valid_until=now - timedelta(days=1),
                created_by="adm",
            )
        )
        coh = BenchmarkCohort(
            cohort_key=AIS_3_3_PILOT_COHORT_ID,
            name="Pilot",
            version="3.3",
            is_frozen=False,
        )
        db.add(coh)
        await db.commit()
        tok = create_access_token({"sub": adm.id, "username": adm.username, "role": adm.role})

        # Direct service gate check: live run MUST be blocked when cohort not frozen / GT-3 incomplete
        with pytest.raises(ValueError, match="Live AIS 3.3 benchmark blocked"):
            await AIS32BenchmarkService.execute_mode_run(
                db,
                cohort_key=AIS_3_3_PILOT_COHORT_ID,
                mode="MODE_B",
                transport_override=None,
            )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        ov_res = await client.get("/api/ais32/overview", headers={"Authorization": f"Bearer {tok}"})
        assert ov_res.status_code == 200
        ov = ov_res.json()
        assert ov["org_context_readiness"]["approved"] == 0
        assert ov["org_context_readiness"]["pending"] == 1
        assert ov["org_context_readiness"]["expired"] == 1
        assert ov["pilot_certification_readiness"]["cohort_key"] == AIS_3_3_PILOT_COHORT_ID
        assert ov["ready_for_final_benchmark"] is False
        assert len(ov["blocking_reasons"]) >= 3

    app.dependency_overrides.clear()
    await engine.dispose()
