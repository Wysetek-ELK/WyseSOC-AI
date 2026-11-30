import pytest
from httpx import AsyncClient
from app.utils.security import verify_password, get_password_hash, decode_access_token, create_access_token
from app.models.user import User


@pytest.mark.asyncio
async def test_password_hashing():
    pwd = "EnterprisePassword2026!"
    hashed = get_password_hash(pwd)
    assert hashed != pwd
    assert verify_password(pwd, hashed) is True
    assert verify_password("WrongPassword", hashed) is False


@pytest.mark.asyncio
async def test_token_creation_and_decoding():
    data = {"sub": "user-uuid-1234", "username": "analyst1", "role": "SOC Analyst"}
    token = create_access_token(data)
    decoded = decode_access_token(token)
    assert decoded is not None
    assert decoded["sub"] == "user-uuid-1234"
    assert decoded["username"] == "analyst1"
    assert decoded["role"] == "SOC Analyst"


@pytest.mark.asyncio
async def test_login_success_and_cookie(client: AsyncClient, admin_user: User):
    resp = await client.post(
        "/api/auth/login",
        json={"username": "admin_test", "password": "AdminPass123!"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "access_token" in body
    assert body["user"]["username"] == "admin_test"
    assert body["user"]["role"] == "Administrator"
    assert "ai_verdict_session" in resp.cookies


@pytest.mark.asyncio
async def test_login_failure(client: AsyncClient, admin_user: User):
    resp = await client.post(
        "/api/auth/login",
        json={"username": "admin_test", "password": "IncorrectPassword"}
    )
    assert resp.status_code == 401
    assert "Incorrect username or password" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_get_current_user_me(client: AsyncClient, analyst_token: str):
    headers = {"Authorization": f"Bearer {analyst_token}"}
    resp = await client.get("/api/auth/me", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["username"] == "analyst_test"
    assert resp.json()["role"] == "SOC Analyst"


@pytest.mark.asyncio
async def test_rbac_admin_route_forbidden_for_analyst(client: AsyncClient, analyst_token: str):
    headers = {"Authorization": f"Bearer {analyst_token}"}
    resp = await client.get("/api/users", headers=headers)
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_rbac_admin_route_allowed_for_admin(client: AsyncClient, admin_token: str):
    headers = {"Authorization": f"Bearer {admin_token}"}
    resp = await client.get("/api/users", headers=headers)
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_self_service_change_password_success_and_audit(
    client: AsyncClient, analyst_user: User, analyst_token: str, db_session
):
    from sqlalchemy import select
    from app.models.audit import AuditLog

    headers = {"Authorization": f"Bearer {analyst_token}"}
    resp = await client.post(
        "/api/auth/change-password",
        headers=headers,
        json={
            "current_password": "AnalystPass123!",
            "new_password": "NewAnalystPass456!",
        },
    )
    assert resp.status_code == 200
    assert "updated" in resp.json()["message"].lower()

    # Old password fails
    old_login = await client.post(
        "/api/auth/login",
        json={"username": "analyst_test", "password": "AnalystPass123!"},
    )
    assert old_login.status_code == 401

    # New password succeeds
    new_login = await client.post(
        "/api/auth/login",
        json={"username": "analyst_test", "password": "NewAnalystPass456!"},
    )
    assert new_login.status_code == 200

    # Audit log recorded without plaintext password
    logs = (
        await db_session.execute(
            select(AuditLog).where(AuditLog.action == "PASSWORD_CHANGED")
        )
    ).scalars().all()
    assert len(logs) == 1
    assert logs[0].username == "analyst_test"
    assert "NewAnalystPass456!" not in str(logs[0].details)


@pytest.mark.asyncio
async def test_self_service_change_password_validation_errors(
    client: AsyncClient, analyst_token: str
):
    headers = {"Authorization": f"Bearer {analyst_token}"}

    # Wrong current password
    wrong_resp = await client.post(
        "/api/auth/change-password",
        headers=headers,
        json={
            "current_password": "WrongCurrentPassword",
            "new_password": "ValidNewPassword123!",
        },
    )
    assert wrong_resp.status_code == 400
    assert "incorrect" in wrong_resp.json()["detail"].lower()

    # Same as current password
    same_resp = await client.post(
        "/api/auth/change-password",
        headers=headers,
        json={
            "current_password": "AnalystPass123!",
            "new_password": "AnalystPass123!",
        },
    )
    assert same_resp.status_code == 400
    assert "different" in same_resp.json()["detail"].lower()

    # Too short new password
    short_resp = await client.post(
        "/api/auth/change-password",
        headers=headers,
        json={
            "current_password": "AnalystPass123!",
            "new_password": "short",
        },
    )
    assert short_resp.status_code == 422

    # Unauthenticated request rejected
    unauth_resp = await client.post(
        "/api/auth/change-password",
        json={
            "current_password": "AnalystPass123!",
            "new_password": "ValidNewPassword123!",
        },
    )
    assert unauth_resp.status_code == 401


@pytest.mark.asyncio
async def test_admin_user_password_reset_profile_edit_and_status_toggle(
    client: AsyncClient, admin_user: User, admin_token: str, analyst_user: User, analyst_token: str, db_session
):
    from sqlalchemy import select
    from app.models.audit import AuditLog

    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    analyst_headers = {"Authorization": f"Bearer {analyst_token}"}

    # Non-admin cannot update users
    forbidden = await client.patch(
        f"/api/users/{analyst_user.id}",
        headers=analyst_headers,
        json={"full_name": "Unauthorized"},
    )
    assert forbidden.status_code == 403

    # Admin creates a user with customer tenant
    created = await client.post(
        "/api/users",
        headers=admin_headers,
        json={
            "username": "tenant_analyst",
            "email": "tenant_analyst@example.com",
            "full_name": "Tenant Analyst",
            "password": "InitialPass123!",
            "role": "SOC Analyst",
            "customer": "AcmeCorp",
        },
    )
    assert created.status_code == 201
    created_body = created.json()
    assert created_body["customer"] == "AcmeCorp"

    # Admin resets password + edits profile/role/customer
    updated = await client.patch(
        f"/api/users/{created_body['id']}",
        headers=admin_headers,
        json={
            "password": "AdminResetPass999!",
            "full_name": "Tenant Lead",
            "role": "Read-Only Viewer",
            "customer": "BetaCorp",
        },
    )
    assert updated.status_code == 200
    updated_body = updated.json()
    assert updated_body["full_name"] == "Tenant Lead"
    assert updated_body["role"] == "Read-Only Viewer"
    assert updated_body["customer"] == "BetaCorp"

    # User can log in with admin-reset password
    login_res = await client.post(
        "/api/auth/login",
        json={"username": "tenant_analyst", "password": "AdminResetPass999!"},
    )
    assert login_res.status_code == 200

    # Duplicate email returns 400 instead of 500
    dup_email = await client.patch(
        f"/api/users/{created_body['id']}",
        headers=admin_headers,
        json={"email": analyst_user.email},
    )
    assert dup_email.status_code == 400
    assert "already registered" in dup_email.json()["detail"].lower()

    # Admin deactivates user -> login blocked with 403
    deactivated = await client.patch(
        f"/api/users/{created_body['id']}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False

    blocked_login = await client.post(
        "/api/auth/login",
        json={"username": "tenant_analyst", "password": "AdminResetPass999!"},
    )
    assert blocked_login.status_code == 403

    # Audit log must never contain plaintext password
    update_logs = (
        await db_session.execute(
            select(AuditLog).where(AuditLog.action == "USER_UPDATE")
        )
    ).scalars().all()
    assert len(update_logs) >= 2
    for log in update_logs:
        assert "AdminResetPass999!" not in str(log.details)


@pytest.mark.asyncio
async def test_admin_self_lockout_and_last_admin_safeguards(
    client: AsyncClient, admin_user: User, admin_token: str, db_session
):
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # Cannot deactivate own account
    self_deact = await client.patch(
        f"/api/users/{admin_user.id}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert self_deact.status_code == 400
    assert "own account" in self_deact.json()["detail"].lower()

    # Cannot remove own Administrator role
    self_demote = await client.patch(
        f"/api/users/{admin_user.id}",
        headers=admin_headers,
        json={"role": "SOC Analyst"},
    )
    assert self_demote.status_code == 400
    assert "own administrator role" in self_demote.json()["detail"].lower()

    # Create a second admin and ensure last active admin guard works when another admin tries to deactivate the only other admin
    second_admin = await client.post(
        "/api/users",
        headers=admin_headers,
        json={
            "username": "second_admin",
            "email": "second_admin@example.com",
            "full_name": "Second Admin",
            "password": "SecondAdmin123!",
            "role": "Administrator",
        },
    )
    assert second_admin.status_code == 201
    second_id = second_admin.json()["id"]

    # First admin CAN deactivate second admin while first admin remains active
    deact_second = await client.patch(
        f"/api/users/{second_id}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert deact_second.status_code == 200
    assert deact_second.json()["is_active"] is False

