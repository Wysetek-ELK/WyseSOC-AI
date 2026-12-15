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

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import Base
from app.models.ais32_intelligence import OrganizationalContextRecord
from app.services.organizational_context_service import OrganizationalContextService

PG_URL = (os.getenv("TEST_PG_DATABASE_URL") or "").strip()
REDIS_URL = (os.getenv("TEST_REDIS_URL") or "").strip()


def _require_pg_url() -> str:
    if not PG_URL or not PG_URL.startswith("postgresql+asyncpg://"):
        pytest.skip("NOT EXECUTED: isolated PostgreSQL required (set TEST_PG_DATABASE_URL=postgresql+asyncpg://...)")
    return PG_URL


def _require_redis_url() -> str:
    if not REDIS_URL or not (REDIS_URL.startswith("redis://") or REDIS_URL.startswith("rediss://")):
        pytest.skip("NOT EXECUTED: isolated Redis required (set TEST_REDIS_URL=redis://...)")
    return REDIS_URL


@pytest.mark.asyncio
async def test_pg_transaction_rollback_concurrency_and_tenant_isolation():
    pg_url = _require_pg_url()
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
            await s1.refresh(r1)
            assert r1.approval_status == "PENDING"

            # Concurrent optimistic version approvals across two PostgreSQL connections
            async def _approve_once():
                async with sess_factory() as sx:
                    await sx.execute(text(f'SET search_path TO "{schema_name}"'))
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
            successes = [o for o in outcomes if not isinstance(o, Exception)]
            conflicts = [o for o in outcomes if isinstance(o, ValueError)]
            assert len(successes) == 1
            assert len(conflicts) == 1

            # Tenant isolation on PostgreSQL JSONB query
            res_other = await OrganizationalContextService.resolve_relevant_context(
                s1,
                customer="PG-Tenant-B",
                allowed_context_types=["AUTHORIZED_SCANNER"],
                observed_entities={"ips": ["172.26.30.10"]},
            )
            assert res_other["authorizes_activity"] is False
    finally:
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
