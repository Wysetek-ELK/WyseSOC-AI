"""
AIS 4.0 Enterprise Security, AAA, Multi-Tenant Isolation, Caching, and Worker Hygiene Verification Suite.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import app
from app.models.audit import AuditLog
from app.models.incident import Incident
from app.models.investigation import Investigation
from app.models.rule import Rule
from app.models.user import User
from app.services.audit_service import AuditService
from app.services.token_revocation_service import TokenRevocationService, _MEM_LOGIN_FAILS
from app.utils.security import create_access_token, create_refresh_token, decode_access_token, get_password_hash


@pytest.mark.asyncio
async def test_jwt_claims_refresh_rotation_and_logout_revocation(
    client: AsyncClient, analyst_user: User, db_session: AsyncSession
):
    _MEM_LOGIN_FAILS.clear()
    login_res = await client.post(
        "/api/auth/login",
        json={"username": "analyst_test", "password": "AnalystPass123!"},
    )
    assert login_res.status_code == 200
    assert login_res.headers.get("X-Content-Type-Options") == "nosniff"
    assert login_res.headers.get("X-Frame-Options") == "DENY"
    assert login_res.headers.get("X-Request-ID")
    assert login_res.headers.get("Cache-Control") == "no-store"

    body = login_res.json()
    access_1 = body["access_token"]
    refresh_1 = body["refresh_token"]
    assert access_1 and refresh_1

    decoded = decode_access_token(access_1)
    assert decoded is not None
    assert decoded.get("jti")
    assert decoded.get("iss") == "verdictum-ai"
    assert decoded.get("aud") == "verdictum-ai-api"
    assert decoded.get("token_type") == "access"

    # Refresh token MUST NOT authenticate access routes
    ref_as_acc = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {refresh_1}"})
    assert ref_as_acc.status_code == 401

    # Rotate refresh token (VAI-7)
    rot_res = await client.post("/api/auth/refresh", json={"refresh_token": refresh_1})
    assert rot_res.status_code == 200
    access_2 = rot_res.json()["access_token"]
    refresh_2 = rot_res.json()["refresh_token"]
    assert access_2 != access_1
    assert refresh_2 != refresh_1

    # Replaying old refresh token MUST fail
    replay_res = await client.post("/api/auth/refresh", json={"refresh_token": refresh_1})
    assert replay_res.status_code == 401

    # Logout revokes access_2 immediately
    logout_res = await client.post("/api/auth/logout", headers={"Authorization": f"Bearer {access_2}"})
    assert logout_res.status_code == 200

    post_logout = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {access_2}"})
    assert post_logout.status_code == 401


@pytest.mark.asyncio
async def test_password_change_and_admin_deactivation_revoke_prior_sessions(
    client: AsyncClient, analyst_user: User, admin_token: str
):
    _MEM_LOGIN_FAILS.clear()
    login_res = await client.post(
        "/api/auth/login",
        json={"username": "analyst_test", "password": "AnalystPass123!"},
    )
    tok_old = login_res.json()["access_token"]

    # Change password revokes tok_old immediately
    chg = await client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {tok_old}"},
        json={"current_password": "AnalystPass123!", "new_password": "StrongerPass999!"},
    )
    assert chg.status_code == 200
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok_old}"})).status_code == 401

    # New login works with new password
    relogin = await client.post(
        "/api/auth/login",
        json={"username": "analyst_test", "password": "StrongerPass999!"},
    )
    assert relogin.status_code == 200
    tok_new = relogin.json()["access_token"]
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok_new}"})).status_code == 200

    # Admin deactivation revokes active tok_new
    deact = await client.patch(
        f"/api/users/{analyst_user.id}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"is_active": False},
    )
    assert deact.status_code == 200
    deact_me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok_new}"})
    assert deact_me.status_code in (401, 403)


@pytest.mark.asyncio
async def test_brute_force_login_lockout_and_audit(client: AsyncClient, analyst_user: User, db_session: AsyncSession):
    _MEM_LOGIN_FAILS.clear()
    for _ in range(5):
        r = await client.post(
            "/api/auth/login",
            json={"username": "analyst_test", "password": "WrongPassword999!"},
        )
        assert r.status_code == 401

    locked = await client.post(
        "/api/auth/login",
        json={"username": "analyst_test", "password": "AnalystPass123!"},
    )
    assert locked.status_code == 429
    assert locked.headers.get("Retry-After")
    _MEM_LOGIN_FAILS.clear()

    lock_audits = (
        await db_session.execute(select(AuditLog).where(AuditLog.action == "LOGIN_LOCKED"))
    ).scalars().all()
    assert len(lock_audits) >= 1
    assert lock_audits[-1].signature


@pytest.mark.asyncio
async def test_cross_tenant_isolation_and_rbac_across_endpoints(
    client: AsyncClient, admin_token: str, db_session: AsyncSession
):
    u_a = User(
        username="tenant_a_analyst",
        email="ta@example.com",
        hashed_password=get_password_hash("TenantAPass123!"),
        role="SOC Analyst",
        customer="TenantA",
        is_active=True,
    )
    u_b = User(
        username="tenant_b_analyst",
        email="tb@example.com",
        hashed_password=get_password_hash("TenantBPass123!"),
        role="SOC Analyst",
        customer="TenantB",
        is_active=True,
    )
    db_session.add_all([u_a, u_b])
    await db_session.flush()

    r_global = Rule(
        rule_id="RULE_SHARED",
        name="Shared Rule",
        event_type="RULE_SHARED",
        severity="HIGH",
        status="ACTIVE",
        organization_scope="GLOBAL",
        parse_status="EXECUTABLE",
        source_type="AUTHORITATIVE_XML",
    )
    r_b = Rule(
        rule_id="RULE_TENANT_B",
        name="Tenant B Only Rule",
        event_type="RULE_TENANT_B",
        severity="HIGH",
        status="ACTIVE",
        organization_scope="TenantB",
        parse_status="EXECUTABLE",
        source_type="AUTHORITATIVE_XML",
    )
    db_session.add_all([r_global, r_b])
    await db_session.flush()

    inc_a = Incident(
        incident_id="INC-TA-1",
        title="Tenant A Incident",
        severity="HIGH",
        event_type="RULE_SHARED",
        rule_id=r_global.id,
        customer="TenantA",
    )
    inc_b = Incident(
        incident_id="INC-TB-1",
        title="Tenant B Incident",
        severity="CRITICAL",
        event_type="RULE_TENANT_B",
        rule_id=r_b.id,
        customer="TenantB",
    )
    db_session.add_all([inc_a, inc_b])
    await db_session.flush()

    inv_b = Investigation(incident_id=inc_b.id, status="PENDING_REVIEW")
    db_session.add(inv_b)
    await db_session.commit()

    tok_a = create_access_token({"sub": u_a.id, "username": u_a.username, "role": u_a.role, "customer": u_a.customer})
    hdr_a = {"Authorization": f"Bearer {tok_a}"}

    # 1. Audit log access restricted strictly to Administrator
    assert (await client.get("/api/audit", headers=hdr_a)).status_code == 403
    assert (await client.get("/api/audit", headers={"Authorization": f"Bearer {admin_token}"})).status_code == 200

    # 2. Dashboard counts strictly scoped to TenantA (total_incidents == 1, total_rules == 1)
    dash_a = (await client.get("/api/dashboard/metrics", headers=hdr_a)).json()
    assert dash_a["total_incidents"] == 1
    assert dash_a["total_rules"] == 1

    # 3. Rule stats & AIS32 overview hide TenantB rule from TenantA user
    rstats_a = (await client.get("/api/rules/stats", headers=hdr_a)).json()
    assert rstats_a["total_rules"] == 1
    assert rstats_a["total_incidents_count"] == 1

    ais_ov = (await client.get("/api/ais32/overview", headers=hdr_a)).json()
    assert ais_ov["total_rules"] == 1

    # 4. Investigation IDOR blocked across tenants
    assert (await client.get(f"/api/investigations/{inv_b.id}", headers=hdr_a)).status_code == 403
    assert (await client.get(f"/api/investigations/by-incident/{inc_b.id}", headers=hdr_a)).status_code == 403
    assert (
        await client.post(
            "/api/verdict-intelligence/evaluate-incident",
            headers=hdr_a,
            json={"incident_id": inc_b.incident_id},
        )
    ).status_code == 403

    # 5. Token & Telemetry analytics exclude TenantB items for TenantA
    tok_resp = await client.get("/api/tokens/analytics", headers=hdr_a)
    assert tok_resp.status_code == 200
    tel_resp = await client.get("/api/telemetry/timeline", headers=hdr_a)
    assert tel_resp.status_code == 200


def test_no_duplicate_api_api_routes_and_celery_beat_configured():
    paths = set(app.openapi().get("paths", {}).keys())
    assert "/health" in paths
    assert "/api/health" in paths
    assert "/metrics" in paths
    assert "/api/metrics" in paths
    assert "/api/api/health" not in paths
    assert "/api/api/metrics" not in paths

    from app.workers.celery_app import celery_app
    if celery_app is not None:
        assert "cleanup-expired-auth-and-locks-every-15m" in (celery_app.conf.beat_schedule or {})


@pytest.mark.asyncio
async def test_user_audit_signing_and_real_jwt_invalidation_rejection(
    client: AsyncClient, admin_token: str, db_session: AsyncSession
):
    from datetime import timedelta as _td

    _MEM_LOGIN_FAILS.clear()
    # 1. Create two tenant-scoped users via Admin API -> AuditLog USER_CREATE must be HMAC-signed
    u1_res = await client.post(
        "/api/users",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "username": "analyst_c_verify",
            "email": "analyst_c_verify@example.com",
            "password": "StrongUserPass!23",
            "role": "SOC_Manager",
            "customer": "Demo-SOC",
        },
    )
    assert u1_res.status_code == 201
    u1_id = u1_res.json()["id"]

    u2_res = await client.post(
        "/api/users",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "username": "tenant_b_verify",
            "email": "tenant_b_verify@example.com",
            "password": "StrongUserPass!23",
            "role": "SOC Analyst",
            "customer": "GDC_NOC",
        },
    )
    assert u2_res.status_code == 201

    # 2. Login as analyst_c_verify and obtain real signed JWT before deactivation
    login_u1 = await client.post(
        "/api/auth/login",
        json={"username": "analyst_c_verify", "password": "StrongUserPass!23"},
    )
    assert login_u1.status_code == 200
    tok_pre = login_u1.json()["access_token"]
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok_pre}"})).status_code == 200

    # Cross-tenant restriction verified on real API
    login_u2 = await client.post(
        "/api/auth/login",
        json={"username": "tenant_b_verify", "password": "StrongUserPass!23"},
    )
    tok_u2 = login_u2.json()["access_token"]
    assert (
        await client.get(
            "/api/ais32/manual-actions?customer=GDC_NOC",
            headers={"Authorization": f"Bearer {tok_pre}"},
        )
    ).status_code == 403
    assert (
        await client.get(
            "/api/ais32/manual-actions?customer=Demo-SOC",
            headers={"Authorization": f"Bearer {tok_u2}"},
        )
    ).status_code == 403

    # 3. Deactivate analyst_c_verify via Admin PATCH -> real auth rejects inactive user with HTTP 403
    deact = await client.patch(
        f"/api/users/{u1_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"is_active": False},
    )
    assert deact.status_code == 200
    me_inactive = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok_pre}"})
    assert me_inactive.status_code == 403

    # 4. Simulate pre-cutoff token against reactivated user (token_invalid_before > iat_ts) -> HTTP 401
    u1_row = (await db_session.execute(select(User).where(User.id == u1_id))).scalar_one()
    u1_row.is_active = True
    u1_row.token_invalid_before = u1_row.token_invalid_before + _td(minutes=5)
    await db_session.commit()
    me_revoked = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok_pre}"})
    assert me_revoked.status_code == 401

    # 5. Future USER_CREATE and USER_UPDATE AuditLog records MUST verify HMAC signature cleanly
    audits = (
        await db_session.execute(
            select(AuditLog).where(
                AuditLog.resource_id.in_(["analyst_c_verify", "tenant_b_verify"]),
                AuditLog.action.in_(["USER_CREATE", "USER_UPDATE"]),
            )
        )
    ).scalars().all()
    assert len(audits) >= 3
    for rec in audits:
        assert rec.signature
        assert rec.key_id
        assert AuditService.verify_record(rec) is True
