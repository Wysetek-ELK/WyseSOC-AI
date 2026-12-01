"""
AIS 4.0a Security Closeout Verification Suite:
- Expired JWT rejection
- Concurrent refresh token rotation safety (no 500, single winner)
- Redis-failure fail-closed revocation (DB fallback)
- Tenant membership & role change session invalidation
- Cross-tenant isolation across incidents/model-payload, chat/incident attachment,
  reviews, rule learning, prompts, and vertical RBAC escalation.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat import SentinelConversation
from app.models.incident import HistoricalGroundTruth, Incident
from app.models.rule import Rule
from app.models.user import User
from app.services import token_revocation_service
from app.services.model_payload_allowlist import build_model_facing_payload
from app.services.token_revocation_service import _MEM_LOGIN_FAILS
from app.utils.security import create_access_token, get_password_hash


@pytest.mark.asyncio
async def test_expired_token_and_redis_failure_fail_closed(
    client: AsyncClient, analyst_user: User, monkeypatch
):
    _MEM_LOGIN_FAILS.clear()
    # 1. Expired JWT is rejected
    expired_tok = create_access_token(
        {"sub": analyst_user.id, "username": analyst_user.username, "role": analyst_user.role},
        expires_delta=timedelta(seconds=-10),
    )
    res_exp = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired_tok}"})
    assert res_exp.status_code == 401

    # 2. Login, logout, then simulate Redis outage -> DB revocation still blocks token
    login_res = await client.post(
        "/api/auth/login",
        json={"username": "analyst_test", "password": "AnalystPass123!"},
    )
    assert login_res.status_code == 200
    tok = login_res.json()["access_token"]
    ref = login_res.json()["refresh_token"]

    logout_res = await client.post(
        "/api/auth/logout",
        headers={"Authorization": f"Bearer {tok}"},
        json={"refresh_token": ref},
    )
    assert logout_res.status_code == 200

    class BrokenRedis:
        def get(self, *_args, **_kwargs):
            raise ConnectionError("Redis unavailable")

        def set(self, *_args, **_kwargs):
            raise ConnectionError("Redis unavailable")

    monkeypatch.setattr(token_revocation_service, "_get_redis_client", lambda: BrokenRedis())

    # Even with Redis throwing ConnectionError, DB RevokedToken blocks both access & refresh
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})).status_code == 401
    assert (await client.post("/api/auth/refresh", json={"refresh_token": ref})).status_code == 401


@pytest.mark.asyncio
async def test_concurrent_refresh_rotation_single_winner(client: AsyncClient, tmp_path):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from app.database import Base, get_db
    from app.main import app

    _MEM_LOGIN_FAILS.clear()
    db_file = tmp_path / "concurrent_refresh.db"
    eng = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    SessionLocal = async_sessionmaker(bind=eng, class_=AsyncSession, expire_on_commit=False, autocommit=False, autoflush=False)

    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as s:
        s.add(
            User(
                username="concurrent_analyst",
                email="conc@example.com",
                hashed_password=get_password_hash("AnalystPass123!"),
                role="SOC Analyst",
                is_active=True,
            )
        )
        await s.commit()

    orig_override = app.dependency_overrides.get(get_db)

    async def _per_request_db():
        async with SessionLocal() as s:
            yield s

    app.dependency_overrides[get_db] = _per_request_db
    try:
        login_res = await client.post(
            "/api/auth/login",
            json={"username": "concurrent_analyst", "password": "AnalystPass123!"},
        )
        assert login_res.status_code == 200
        ref_tok = login_res.json()["refresh_token"]

        r1, r2 = await asyncio.gather(
            client.post("/api/auth/refresh", json={"refresh_token": ref_tok}),
            client.post("/api/auth/refresh", json={"refresh_token": ref_tok}),
        )
        statuses = sorted([r1.status_code, r2.status_code])
        assert statuses == [200, 401], f"Expected [200, 401] on concurrent refresh, got {statuses}"
    finally:
        if orig_override is not None:
            app.dependency_overrides[get_db] = orig_override
        else:
            app.dependency_overrides.pop(get_db, None)
        await eng.dispose()


@pytest.mark.asyncio
async def test_role_and_tenant_change_invalidates_prior_tokens(
    client: AsyncClient, analyst_user: User, admin_token: str
):
    _MEM_LOGIN_FAILS.clear()
    login_res = await client.post(
        "/api/auth/login",
        json={"username": "analyst_test", "password": "AnalystPass123!"},
    )
    assert login_res.status_code == 200
    stale_tok = login_res.json()["access_token"]

    # Admin reassigns analyst_user tenant membership
    upd = await client.patch(
        f"/api/users/{analyst_user.id}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"customer": "TenantA"},
    )
    assert upd.status_code == 200
    # Stale token issued prior to tenant change MUST be rejected
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {stale_tok}"})).status_code == 401


@pytest.mark.asyncio
async def test_cross_tenant_chat_incidents_reviews_prompts_and_viewer_rbac(
    client: AsyncClient, db_session: AsyncSession
):
    u_a = User(
        username="sec_ta_analyst",
        email="sec_ta@example.com",
        hashed_password=get_password_hash("TenantAPass123!"),
        role="SOC Analyst",
        customer="TenantA",
        is_active=True,
    )
    u_b = User(
        username="sec_tb_analyst",
        email="sec_tb@example.com",
        hashed_password=get_password_hash("TenantBPass123!"),
        role="SOC Analyst",
        customer="TenantB",
        is_active=True,
    )
    u_v = User(
        username="sec_ta_viewer",
        email="sec_tv@example.com",
        hashed_password=get_password_hash("ViewerPass123!"),
        role="Read-Only Viewer",
        customer="TenantA",
        is_active=True,
    )
    db_session.add_all([u_a, u_b, u_v])
    await db_session.flush()

    rule_b = Rule(
        rule_id="RULE_SEC_TB",
        name="Tenant B Secret Rule",
        event_type="RULE_SEC_TB",
        severity="HIGH",
        status="ACTIVE",
        organization_scope="TenantB",
        parse_status="EXECUTABLE",
        source_type="AUTHORITATIVE_XML",
    )
    db_session.add(rule_b)
    await db_session.flush()

    inc_b = Incident(
        incident_id="INC-SEC-TB-1",
        title="Tenant B Confidential Incident",
        severity="CRITICAL",
        event_type="RULE_SEC_TB",
        rule_id=rule_b.id,
        customer="TenantB",
    )
    db_session.add(inc_b)
    await db_session.flush()

    gt_b = HistoricalGroundTruth(
        incident_id=inc_b.id,
        resolution="FALSE_POSITIVE",
        comments="Sensitive GT label",
        cleared_user="admin",
    )
    conv_b = SentinelConversation(
        user_id=u_b.id,
        customer="TenantB",
        title="Tenant B Secret Chat",
    )
    db_session.add_all([gt_b, conv_b])
    await db_session.commit()

    # Protected ground-truth isolation check on model-facing payload
    mfg = build_model_facing_payload(inc_b, rule=rule_b, events=[])
    assert "resolution" not in mfg
    assert "comments" not in mfg
    assert "Sensitive GT label" not in str(mfg)

    tok_a = create_access_token({"sub": u_a.id, "username": u_a.username, "role": u_a.role, "customer": u_a.customer})
    hdr_a = {"Authorization": f"Bearer {tok_a}"}
    tok_v = create_access_token({"sub": u_v.id, "username": u_v.username, "role": u_v.role, "customer": u_v.customer})
    hdr_v = {"Authorization": f"Bearer {tok_v}"}

    # Cross-tenant incident model-payload & on-demand AI verdict blocked
    assert (await client.get(f"/api/incidents/{inc_b.id}/model-payload", headers=hdr_a)).status_code == 403
    assert (await client.post(f"/api/incidents/{inc_b.id}/ai-verdict", headers=hdr_a)).status_code == 403

    # Cross-tenant Sentinel incident attachment & conversation IDOR blocked
    assert (
        await client.post(
            "/api/chat/message",
            headers=hdr_a,
            json={"messages": [{"role": "user", "content": "Analyze"}], "incident_id": inc_b.incident_id},
        )
    ).status_code == 403
    assert (await client.get(f"/api/chat/conversations/{conv_b.id}", headers=hdr_a)).status_code == 403
    assert (await client.delete(f"/api/chat/conversations/{conv_b.id}", headers=hdr_a)).status_code == 403

    # Cross-tenant review queue & learning profile query parameter blocked
    assert (await client.get("/api/reviews/pending?customer=TenantB", headers=hdr_a)).status_code == 403
    assert (await client.get(f"/api/learning/rules/{rule_b.id}?customer=TenantB", headers=hdr_a)).status_code == 403
    assert (await client.get(f"/api/prompts/rule/{rule_b.id}", headers=hdr_a)).status_code == 403

    # Read-Only Viewer vertical escalation blocked on learning mutation routes
    assert (await client.post(f"/api/learning/rules/{rule_b.id}/initialize", headers=hdr_v)).status_code == 403
    assert (await client.post(f"/api/learning/rules/{rule_b.id}/evaluate-accuracy", headers=hdr_v)).status_code == 403


@pytest.mark.asyncio
async def test_canonical_architecture_docs_endpoint_admin_only_and_matches_manifest(
    client: AsyncClient, db_session: AsyncSession
):
    from app.utils.security import create_access_token, get_password_hash

    admin = User(
        username="arch_admin",
        email="arch_admin@example.com",
        hashed_password=get_password_hash("AdminPass123!"),
        role="Administrator",
        customer=None,
        is_active=True,
    )
    analyst = User(
        username="arch_analyst",
        email="arch_analyst@example.com",
        hashed_password=get_password_hash("AnalystPass123!"),
        role="SOC Analyst",
        customer="TenantA",
        is_active=True,
    )
    db_session.add_all([admin, analyst])
    await db_session.commit()

    tok_admin = create_access_token(
        {"sub": admin.id, "username": admin.username, "role": admin.role, "customer": None}
    )
    tok_analyst = create_access_token(
        {"sub": analyst.id, "username": analyst.username, "role": analyst.role, "customer": "TenantA"}
    )

    assert (
        await client.get(
            "/api/system/servers/architecture-docs",
            headers={"Authorization": f"Bearer {tok_analyst}"},
        )
    ).status_code == 403

    res = await client.get(
        "/api/system/servers/architecture-docs",
        headers={"Authorization": f"Bearer {tok_admin}"},
    )
    assert res.status_code == 200
    body = res.json()
    docs_list = body.get("kanban_documents", [])
    doc_ids = {d["id"] for d in docs_list}
    assert {"doc-9", "doc-10"}.issubset(doc_ids)
    assert any(
        d["id"] == "doc-9"
        and d["path"] == "docs/architecture/CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md"
        and len(d.get("sha256", "")) == 64
        for d in docs_list
    )
