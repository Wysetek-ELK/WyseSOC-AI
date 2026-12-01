"""
AIS 4.0 Database Performance, Indexing, Bulk Query, Cache Namespacing, and Non-Destructive Migration 024 Suite.
"""

from __future__ import annotations

import os
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.rule import Rule
from app.services.cache_service import CacheService
from app.services.rule_intelligence_engine import RuleIntelligenceEngine


def test_alembic_024_upgrade_downgrade_non_destructive(tmp_path, monkeypatch):
    from app.config import settings

    db_file = tmp_path / "ais40_mig_test.db"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    sync_url = f"sqlite:///{db_file.as_posix()}"

    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    cfg = Config(os.path.join(backend_dir, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(backend_dir, "alembic"))
    cfg.set_main_option("sqlalchemy.url", async_url)

    monkeypatch.setattr(settings, "DATABASE_URL", async_url)
    monkeypatch.setattr(settings, "SYNC_DATABASE_URL", sync_url)

    command.upgrade(cfg, "023_ais36a_dependency_governance_fields")
    eng = create_engine(sync_url)
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO rule_dependencies (id, siem_instance_id, organization_scope, dependency_identifier, dependency_type, source, provenance, resolution_status, membership_available, referencing_rule_count, referencing_event_types_json, approval_state, validation_status, scope_resolution_policy, created_at, updated_at) "
                "VALUES ('dep-1', 'default', 'GLOBAL', 'PH_SYS_TEST', 'EVENT_GROUP', 'SYS', 'UNVERIFIED_EXTERNAL_REFERENCE', 'UNRESOLVED', 0, 1, '[]', 'PENDING', 'UNVALIDATED', 'UNSPECIFIED', '2026-12-01 00:00:00', '2026-12-01 00:00:00')"
            )
        )

    command.upgrade(cfg, "024_ais40_perf_and_aaa_indexes")
    insp = inspect(eng)
    tables = set(insp.get_table_names())
    assert "revoked_tokens" in tables
    user_cols = {c["name"] for c in insp.get_columns("users")}
    assert "token_invalid_before" in user_cols
    inc_idxs = {idx["name"] for idx in insp.get_indexes("incidents")}
    assert "ix_incidents_customer_created_at" in inc_idxs
    assert "ix_incidents_rule_severity" in inc_idxs

    with eng.connect() as conn:
        row = conn.execute(text("SELECT dependency_identifier, resolution_status FROM rule_dependencies WHERE id='dep-1'")).fetchone()
        assert row == ("PH_SYS_TEST", "UNRESOLVED")

    command.downgrade(cfg, "023_ais36a_dependency_governance_fields")
    insp2 = inspect(create_engine(sync_url))
    assert "revoked_tokens" not in set(insp2.get_table_names())

    command.upgrade(cfg, "head")


@pytest.mark.asyncio
async def test_bulk_contracts_prefetch_eliminates_n_plus_1_queries(db_session: AsyncSession):
    rules = []
    for i in range(25):
        r = Rule(
            rule_id=f"PH_RULE_BULK_{i}",
            name=f"Bulk Rule {i}",
            event_type=f"EVT_BULK_{i}",
            severity="MEDIUM",
            status="ACTIVE",
            organization_scope="GLOBAL",
            parse_status="EXECUTABLE",
            source_type="AUTHORITATIVE_XML",
        )
        rules.append(r)
    db_session.add_all(rules)
    await db_session.commit()

    query_count = 0
    sync_engine = db_session.bind.sync_engine

    def _count_sql(conn, cursor, statement, parameters, context, executemany):
        nonlocal query_count
        if str(statement).lstrip().upper().startswith("SELECT"):
            query_count += 1

    event.listen(sync_engine, "before_cursor_execute", _count_sql)
    try:
        result = await RuleIntelligenceEngine.get_or_build_contracts_bulk(db_session, rules)
    finally:
        event.remove(sync_engine, "before_cursor_execute", _count_sql)

    assert len(result) == 25
    assert query_count == 2, f"Expected exactly 2 bulk SELECT queries for 25 rules, got {query_count}"


def test_cache_service_tenant_key_isolation():
    k_a = CacheService.build_key(CacheService.NS_DASHBOARD, "GDC NOC")
    k_b = CacheService.build_key(CacheService.NS_DASHBOARD, "Demo-SOC")
    k_g = CacheService.build_key(CacheService.NS_DASHBOARD, None)
    assert k_a == "ais40:cache:dashboard:GDC_NOC"
    assert k_b == "ais40:cache:dashboard:Demo-SOC"
    assert k_g == "ais40:cache:dashboard:GLOBAL"
    assert k_a != k_b != k_g
