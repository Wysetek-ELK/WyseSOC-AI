"""
Phase 1a Item 5 — Opt-in Isolated PostgreSQL & Redis Integration Tests.

STRICT INVARIANT: Never falls back to SQLite or mock Redis.
When TEST_PG_DATABASE_URL / TEST_REDIS_URL are unavailable (or not set to postgresql/redis),
tests explicitly SKIP with 'NOT EXECUTED: isolated PG/Redis required' so SQLite is never
substituted or claimed equivalent.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from urllib.parse import urlparse

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from datetime import timedelta
from app.database import Base
from app.models.ais32_intelligence import ManualActionItem, OrganizationalContextRecord
from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
from app.models.incident import Incident, IncidentEvent
from app.models.rule import Rule
from app.services.manual_action_center_service import ManualActionCenterService
from app.services.organizational_context_service import OrganizationalContextService
from app.utils.datetime_utils import utc_now

PG_URL = (os.getenv("TEST_PG_DATABASE_URL") or "").strip()
REDIS_URL = (os.getenv("TEST_REDIS_URL") or "").strip()


def _assert_isolated_pg_target(url: str) -> str:
    parsed = urlparse(url)
    db_name = (parsed.path or "").lstrip("/").lower()
    host = (parsed.hostname or "").lower()
    if db_name in ("ai_verdict", "ai_verdict_prod", "production") or (host == "172.26.41.240" and db_name == "ai_verdict"):
        raise RuntimeError(f"REFUSED: TEST_PG_DATABASE_URL targets forbidden live database '{db_name or host}'.")
    try:
        from app.config import settings
        live_raw = str(getattr(settings, "DATABASE_URL", "") or "")
        live_p = urlparse(live_raw)
        if (
            live_p.hostname
            and parsed.hostname == live_p.hostname
            and (parsed.port or 5432) == (live_p.port or 5432)
            and db_name == (live_p.path or "").lstrip("/").lower()
        ):
            raise RuntimeError("REFUSED: TEST_PG_DATABASE_URL matches configured settings.DATABASE_URL.")
    except RuntimeError:
        raise
    except Exception:
        pass
    return url


def _assert_isolated_redis_target(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    db_idx = (parsed.path or "/0").lstrip("/") or "0"
    if host == "172.26.41.240" and db_idx == "0":
        raise RuntimeError("REFUSED: TEST_REDIS_URL targets forbidden live Server 1 Redis DB 0.")
    try:
        from app.config import settings
        live_r = urlparse(str(getattr(settings, "REDIS_URL", "") or ""))
        if (
            live_r.hostname
            and parsed.hostname == live_r.hostname
            and (parsed.port or 6379) == (live_r.port or 6379)
            and db_idx == ((live_r.path or "/0").lstrip("/") or "0")
            and db_idx == "0"
        ):
            raise RuntimeError("REFUSED: TEST_REDIS_URL matches configured live settings.REDIS_URL DB 0.")
    except RuntimeError:
        raise
    except Exception:
        pass
    return url


def _require_pg_url() -> str:
    url = (os.getenv("TEST_PG_DATABASE_URL") or PG_URL or "").strip()
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgresql+psycopg2://"):
        url = url.replace("postgresql+psycopg2://", "postgresql+asyncpg://", 1)
    if not url or not url.startswith("postgresql+asyncpg://"):
        msg = "NOT EXECUTED: isolated PostgreSQL required (set TEST_PG_DATABASE_URL=postgresql+asyncpg://...)"
        if os.getenv("REQUIRE_ISOLATED_PG_REDIS") == "1":
            pytest.fail(msg)
        pytest.skip(msg)
    return _assert_isolated_pg_target(url)


def _require_redis_url() -> str:
    url = (os.getenv("TEST_REDIS_URL") or REDIS_URL or "").strip()
    if not url or not (url.startswith("redis://") or url.startswith("rediss://")):
        msg = "NOT EXECUTED: isolated Redis required (set TEST_REDIS_URL=redis://...)"
        if os.getenv("REQUIRE_ISOLATED_PG_REDIS") == "1":
            pytest.fail(msg)
        pytest.skip(msg)
    return _assert_isolated_redis_target(url)


def test_refuses_live_ai_verdict_database_and_live_redis():
    with pytest.raises(RuntimeError, match="forbidden live database"):
        _assert_isolated_pg_target("postgresql+asyncpg://user:pass@127.0.0.1:5433/ai_verdict")
    with pytest.raises(RuntimeError, match="forbidden live Server 1 Redis"):
        _assert_isolated_redis_target("redis://172.26.41.240:6379/0")


@pytest.mark.asyncio
async def test_pg_transaction_rollback_concurrency_and_tenant_isolation():
    from app.config import settings

    pg_url = _require_pg_url()
    # Force all app cache invalidation calls during PG tests onto isolated TEST_REDIS_URL when provided
    r_url = _require_redis_url()
    prev_redis_url = settings.REDIS_URL
    settings.REDIS_URL = r_url
    schema_name = f"p1a_iso_{uuid.uuid4().hex[:10]}"
    engine = create_async_engine(pg_url, echo=False)
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema_name}"'))
            await conn.execute(text(f'SET search_path TO "{schema_name}"'))
            await conn.run_sync(Base.metadata.create_all)

        sess_factory = async_sessionmaker(
            engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

        async with sess_factory() as s1:
            await s1.execute(text(f'SET search_path TO "{schema_name}"'))
            r1 = await OrganizationalContextService.create_context_record(
                s1,
                customer="PG-Tenant-A",
                context_type="AUTHORIZED_SCANNER",
                context_value="PG Scanner 1",
                match_pattern="172.26.30.10",
                metadata_json={"supporting_evidence": "CHG-PG-1"},
                created_by="creator_pg",
                auto_approve=False,
            )
            r2 = await OrganizationalContextService.create_context_record(
                s1,
                customer="PG-Tenant-A",
                context_type="AUTHORIZED_SCANNER",
                context_value="PG Scanner 2",
                match_pattern="172.26.30.11",
                metadata_json={"supporting_evidence": "CHG-PG-2"},
                created_by="creator_pg",
                auto_approve=False,
            )
            await OrganizationalContextService.approve_or_revoke_record(
                s1, record_id=r2.id, action="REVOKE", actor_username="admin_pg", is_admin=True, reason="Revoked"
            )

            # Atomic batch rollback across real PostgreSQL savepoint: r1 must remain PENDING
            cache_ver_before_fail = OrganizationalContextService.get_tenant_cache_version("PG-Tenant-A")
            with pytest.raises(ValueError, match="Cannot directly approve"):
                await OrganizationalContextService.batch_decide_records(
                    s1,
                    record_ids=[r1.id, r2.id],
                    action="APPROVE",
                    actor_username="admin_pg",
                    is_admin=True,
                    supporting_evidence="CHG-PG-BATCH",
                    attestation_confirmed=True,
                )
            assert OrganizationalContextService.get_tenant_cache_version("PG-Tenant-A") == cache_ver_before_fail
            await s1.refresh(r1)
            assert r1.approval_status == "PENDING"
            await s1.commit()

            # Concurrent optimistic version approvals across two PostgreSQL connections
            async def _approve_once():
                async with sess_factory() as sx:
                    await sx.execute(text(f'SET search_path TO "{schema_name}"'))
                    await sx.commit()
                    return await OrganizationalContextService.approve_or_revoke_record(
                        sx,
                        record_id=r1.id,
                        action="APPROVE",
                        actor_username="admin_pg",
                        is_admin=True,
                        reason="CHG-PG-1",
                        expected_record_version=1,
                        attestation_confirmed=True,
                    )

            outcomes = await asyncio.gather(_approve_once(), _approve_once(), return_exceptions=True)
            unexpected = [
                f"{type(o).__name__}(sqlstate={getattr(getattr(o, 'orig', None), 'sqlstate', None)}): {o}"
                for o in outcomes
                if isinstance(o, Exception) and not isinstance(o, ValueError)
            ]
            assert not unexpected, f"Unexpected concurrent PG exceptions: {unexpected}"
            successes = [o for o in outcomes if not isinstance(o, Exception)]
            conflicts = [o for o in outcomes if isinstance(o, ValueError)]
            assert len(successes) == 1
            assert len(conflicts) == 1
            assert int(successes[0].record_version) == 2
            assert OrganizationalContextService.get_tenant_cache_version("PG-Tenant-A") > cache_ver_before_fail

            # Concurrent conflicting decisions (APPROVE vs REVOKE on same version=1) must also fail one safely
            r_conflict = await OrganizationalContextService.create_context_record(
                s1,
                customer="PG-Tenant-A",
                context_type="AUTHORIZED_SCANNER",
                context_value="PG Conflict Scanner",
                match_pattern="172.26.30.12",
                metadata_json={"supporting_evidence": "CHG-PG-CONF"},
                created_by="creator_pg",
                auto_approve=False,
            )

            async def _decide_conflict(action_name: str):
                async with sess_factory() as sx:
                    await sx.execute(text(f'SET search_path TO "{schema_name}"'))
                    await sx.commit()
                    return await OrganizationalContextService.approve_or_revoke_record(
                        sx,
                        record_id=r_conflict.id,
                        action=action_name,
                        actor_username="admin_pg",
                        is_admin=True,
                        reason="CHG-PG-CONF",
                        expected_record_version=1,
                        attestation_confirmed=True,
                    )

            conf_outcomes = await asyncio.gather(_decide_conflict("APPROVE"), _decide_conflict("REVOKE"), return_exceptions=True)
            conf_unexpected = [
                f"{type(o).__name__}(sqlstate={getattr(getattr(o, 'orig', None), 'sqlstate', None)}): {o}"
                for o in conf_outcomes
                if isinstance(o, Exception) and not isinstance(o, ValueError)
            ]
            assert not conf_unexpected, f"Unexpected concurrent conflict exceptions: {conf_unexpected}"
            assert len([o for o in conf_outcomes if not isinstance(o, Exception)]) == 1
            assert len([o for o in conf_outcomes if isinstance(o, ValueError)]) == 1

            # Tenant isolation on PostgreSQL JSONB query
            res_other = await OrganizationalContextService.resolve_relevant_context(
                s1,
                customer="PG-Tenant-B",
                allowed_context_types=["AUTHORIZED_SCANNER"],
                observed_entities={"ips": ["172.26.30.10"]},
            )
            assert res_other["authorizes_activity"] is False

            # Revocation invalidates active authorization immediately
            await OrganizationalContextService.approve_or_revoke_record(
                s1,
                record_id=r1.id,
                action="REVOKE",
                actor_username="admin_pg",
                is_admin=True,
                reason="Revoked in PG integration test",
                expected_record_version=2,
            )
            res_revoked = await OrganizationalContextService.resolve_relevant_context(
                s1,
                customer="PG-Tenant-A",
                allowed_context_types=["AUTHORIZED_SCANNER"],
                observed_entities={"ips": ["172.26.30.10"]},
            )
            assert res_revoked["authorizes_activity"] is False

            # Expiry exclusion on PostgreSQL (valid_until < now cannot be approved or authorize)
            exp_rec = await OrganizationalContextService.create_context_record(
                s1,
                customer="PG-Tenant-A",
                context_type="AUTHORIZED_SCANNER",
                context_value="PG Expired Scanner",
                match_pattern="172.26.30.99",
                valid_until=utc_now() - timedelta(days=1),
                metadata_json={"supporting_evidence": "CHG-PG-EXP"},
                created_by="creator_pg",
                auto_approve=False,
            )
            with pytest.raises(ValueError, match="expired"):
                await OrganizationalContextService.approve_or_revoke_record(
                    s1,
                    record_id=exp_rec.id,
                    action="APPROVE",
                    actor_username="admin_pg",
                    is_admin=True,
                    reason="CHG-PG-EXP",
                    attestation_confirmed=True,
                )

            # Entity-level 7-IP gap reconciliation on PostgreSQL (1 approved -> OPEN with 6 remaining)
            rule_pg = Rule(
                rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN",
                name="Heavy TCP Host Scan",
                event_type="PH_RULE_HEAVY_TCP_HOST_SCAN",
                severity="HIGH",
                status="ENABLED",
                source_type="AUTHORITATIVE_XML",
                current_version_number=1,
                pattern_logic="IF Event Type IN (FortiGate-traffic-timeout) GROUP BY Source IP",
                organization_scope="GLOBAL",
            )
            s1.add(rule_pg)
            await s1.flush()
            cohort_pg = BenchmarkCohort(cohort_key="AIS_4_1_DEV20", name="DEV20", description="DEV20")
            s1.add(cohort_pg)
            await s1.flush()
            seven_ips = [f"172.26.31.{i}" for i in range(10, 17)]
            for idx, ip_addr in enumerate(seven_ips):
                inc_pg = Incident(
                    incident_id=f"800{idx}",
                    title=f"PG Scan {idx}",
                    event_type="PH_RULE_HEAVY_TCP_HOST_SCAN",
                    customer="PG-Tenant-A",
                    source_ip=ip_addr,
                    rule_id=rule_pg.id,
                )
                s1.add(inc_pg)
                await s1.flush()
                s1.add(
                    IncidentEvent(
                        incident_id=inc_pg.id,
                        event_id=f"EV-PG-{idx}",
                        event_type="FortiGate-traffic-timeout",
                        attributes={"srcIpAddr": ip_addr, "destIpAddr": "10.20.0.10", "destIpPort": "443"},
                    )
                )
                s1.add(
                    BenchmarkCohortItem(
                        cohort_id=cohort_pg.id,
                        incident_db_id=inc_pg.id,
                        fortisiem_incident_id=f"800{idx}",
                        rule_id="PH_RULE_HEAVY_TCP_HOST_SCAN",
                        customer="PG-Tenant-A",
                    )
                )
            await s1.commit()
            await ManualActionCenterService.reconcile_actions(s1, actor_username="admin_pg", persist=True)
            one_ok = await OrganizationalContextService.create_context_record(
                s1,
                customer="PG-Tenant-A",
                context_type="AUTHORIZED_SCANNER",
                context_value="PG Single Scanner",
                match_pattern=seven_ips[0],
                metadata_json={"supporting_evidence": "CHG-PG-7IP-1", "allowed_rules": ["PH_RULE_HEAVY_TCP_HOST_SCAN"]},
                created_by="admin_pg",
                auto_approve=True,
                is_admin=True,
                attestation_confirmed=True,
            )
            assert one_ok.approval_status == "APPROVED"
            await ManualActionCenterService.reconcile_actions(s1, actor_username="admin_pg", persist=True)
            org_rows = (
                await s1.execute(
                    text(
                        "SELECT dedup_key, status, metadata_json FROM manual_action_items "
                        "WHERE category = 'ORGANIZATIONAL_AUTHORIZATION' AND customer = 'PG-Tenant-A'"
                    )
                )
            ).fetchall()
            by_dedup = {row[0]: (row[1], row[2]) for row in org_rows}
            gap_row = by_dedup.get("ORG:AUTHORIZED_SCANNER:PG-Tenant-A")
            assert gap_row is not None and gap_row[0] == "OPEN"
            assert "observed_entities" in gap_row[1]
            assert set(gap_row[1]["observed_entities"]) == set(seven_ips[1:])
            assert gap_row[1].get("observed_entities_status", {}).get(seven_ips[0]) == "APPROVED"

            pending_row = by_dedup.get("ORG:AUTHORIZED_SCANNER:TENANT_WIDE")
            assert pending_row is not None and pending_row[0] == "OPEN"
            assert "172.26.30.99" in (pending_row[1].get("observed_entities") or [])
            assert exp_rec.id in (pending_row[1].get("record_ids") or [])

            # Phase 3: verified duplicate inspection + tenant-scoped cache invalidation
            from types import SimpleNamespace
            from app.services.cache_service import CacheService

            admin_pg = SimpleNamespace(username="admin_pg", role="Administrator", customer="DEFAULT")
            dup_insp = await ManualActionCenterService.inspect_duplicate_candidates(
                s1, current_user=admin_pg, customer="PG-Tenant-A"
            )
            assert "verified_complete_duplicates_count" in dup_insp
            v_b_before = OrganizationalContextService.get_tenant_cache_version("PG-Tenant-B")
            inv_info = CacheService.invalidate_tenant_caches("PG-Tenant-A")
            assert inv_info["other_tenants_preserved"] is True
            assert OrganizationalContextService.get_tenant_cache_version("PG-Tenant-B") == v_b_before
    finally:
        settings.REDIS_URL = prev_redis_url
        async with engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
        await engine.dispose()


def test_redis_tenant_isolated_scan_and_invalidation():
    import redis  # type: ignore

    r_url = _require_redis_url()
    ns = f"ais32:org_ctx:p1a_iso_{uuid.uuid4().hex[:8]}"
    r = redis.from_url(r_url, decode_responses=True, socket_connect_timeout=3.0, socket_timeout=3.0)
    k_a = f"{ns}_A:approved"
    k_b = f"{ns}_B:approved"
    try:
        r.setex(k_a, 60, '{"tenant":"A"}')
        r.setex(k_b, 60, '{"tenant":"B"}')
        cursor = 0
        found = []
        while True:
            cursor, batch = r.scan(cursor=cursor, match=f"{ns}*", count=50)
            found.extend(batch)
            if cursor == 0:
                break
        assert set(found) == {k_a, k_b}
        r.delete(k_a)
        assert r.get(k_a) is None
        assert r.get(k_b) == '{"tenant":"B"}'
    finally:
        r.delete(k_a, k_b)
