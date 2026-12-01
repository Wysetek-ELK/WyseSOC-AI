from datetime import datetime, timezone
from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

from app.api.deps import get_current_user
from app.config import settings
from app.database import get_db
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    RefreshTokenRequest,
    Token,
    UserResponse,
)
from app.services.audit_service import AuditService
from app.services.token_revocation_service import TokenRevocationService
from app.utils.security import (
    create_access_token,
    create_refresh_token,
    decode_access_token,
    get_password_hash,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    response.set_cookie(
        key=settings.COOKIE_NAME,
        value=access_token,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path="/",
    )
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_MINUTES * 60,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    for cookie_key in (settings.COOKIE_NAME, settings.REFRESH_COOKIE_NAME):
        response.delete_cookie(
            key=cookie_key,
            path="/",
            secure=settings.COOKIE_SECURE,
            httponly=True,
            samesite=settings.COOKIE_SAMESITE,
        )


def _issue_token_pair(user: User) -> tuple[str, str]:
    token_data = {
        "sub": user.id,
        "username": user.username,
        "role": user.role,
        "customer": getattr(user, "customer", None),
    }
    return create_access_token(token_data), create_refresh_token(token_data)


@router.post("/login", response_model=Token)
async def login(
    login_data: LoginRequest,
    response: Response,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    client_ip = request.client.host if request.client else None
    audit_svc = AuditService(db)

    is_locked, retry_after = TokenRevocationService.check_login_lockout(login_data.username, client_ip)
    if is_locked:
        await audit_svc.log(
            username=login_data.username,
            action="LOGIN_LOCKED",
            entity_type="USER",
            entity_id=login_data.username,
            details={"reason": "Brute-force lockout active", "retry_after_seconds": retry_after},
            ip_address=client_ip,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed login attempts. Try again in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

    stmt = select(User).where(User.username == login_data.username)
    res = await db.execute(stmt)
    user = res.scalar_one_or_none()

    if not user or not verify_password(login_data.password, user.hashed_password):
        attempts = TokenRevocationService.record_failed_login(login_data.username, client_ip)
        await audit_svc.log(
            username=login_data.username,
            action="LOGIN_FAILED",
            entity_type="USER",
            entity_id=login_data.username,
            details={"reason": "Invalid credentials", "failed_attempts": attempts},
            ip_address=client_ip,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        await audit_svc.log(
            user_id=user.id,
            username=user.username,
            action="LOGIN_BLOCKED_INACTIVE",
            entity_type="USER",
            entity_id=user.id,
            details={"reason": "User account is deactivated"},
            ip_address=client_ip,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is deactivated. Contact an administrator.",
        )

    TokenRevocationService.clear_failed_login(login_data.username, client_ip)
    access_token, refresh_token = _issue_token_pair(user)
    _set_auth_cookies(response, access_token, refresh_token)

    await audit_svc.log(
        user_id=user.id,
        username=user.username,
        action="LOGIN_SUCCESS",
        entity_type="USER",
        entity_id=user.id,
        details={"role": user.role, "customer": getattr(user, "customer", None)},
        ip_address=client_ip,
    )

    return Token(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserResponse.model_validate(user),
    )


@router.post("/refresh", response_model=Token)
async def refresh_session(
    response: Response,
    request: Request,
    payload: Optional[RefreshTokenRequest] = Body(default=None),
    db: AsyncSession = Depends(get_db),
):
    """Sliding session refresh with single-use refresh token rotation (VAI-7)."""
    raw_refresh = (payload.refresh_token if payload else None) or request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token missing. Please log in again.",
        )

    decoded = decode_access_token(raw_refresh, expected_type="refresh")
    if not decoded or not decoded.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        )

    user = (await db.execute(select(User).where(User.id == decoded["sub"]))).scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User inactive or not found.",
        )

    token_iat = decoded.get("iat_ts") if decoded.get("iat_ts") is not None else decoded.get("iat")
    if await TokenRevocationService.is_token_revoked(
        db,
        jti=decoded.get("jti"),
        user=user,
        iat=token_iat,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has been revoked.",
        )

    exp_ts = decoded.get("exp")
    exp_dt = datetime.fromtimestamp(exp_ts, tz=timezone.utc).replace(tzinfo=None) if exp_ts else None
    newly_revoked = await TokenRevocationService.revoke_token(
        db,
        jti=decoded.get("jti"),
        user_id=user.id,
        expires_at=exp_dt,
        token_type="refresh",
        reason="ROTATED",
    )
    if not newly_revoked:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has already been used or revoked.",
        )

    access_token, new_refresh = _issue_token_pair(user)
    _set_auth_cookies(response, access_token, new_refresh)

    audit_svc = AuditService(db)
    await audit_svc.log(
        user_id=user.id,
        username=user.username,
        action="TOKEN_REFRESHED",
        entity_type="USER",
        entity_id=user.id,
        details={"role": user.role},
        ip_address=request.client.host if request.client else None,
    )

    return Token(
        access_token=access_token,
        refresh_token=new_refresh,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserResponse.model_validate(user),
    )


@router.post("/logout")
async def logout(
    response: Response,
    request: Request,
    payload_body: Optional[RefreshTokenRequest] = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    payload = getattr(request.state, "auth_token_payload", None) or {}
    exp_ts = payload.get("exp")
    exp_dt = datetime.fromtimestamp(exp_ts, tz=timezone.utc).replace(tzinfo=None) if exp_ts else None
    await TokenRevocationService.revoke_token(
        db,
        jti=payload.get("jti"),
        user_id=current_user.id,
        expires_at=exp_dt,
        token_type="access",
        reason="LOGOUT",
    )

    raw_refresh = (payload_body.refresh_token if payload_body else None) or request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if raw_refresh:
        ref_dec = decode_access_token(raw_refresh, expected_type="refresh")
        if ref_dec:
            r_exp = ref_dec.get("exp")
            r_dt = datetime.fromtimestamp(r_exp, tz=timezone.utc).replace(tzinfo=None) if r_exp else None
            await TokenRevocationService.revoke_token(
                db,
                jti=ref_dec.get("jti"),
                user_id=current_user.id,
                expires_at=r_dt,
                token_type="refresh",
                reason="LOGOUT",
            )

    _clear_auth_cookies(response)

    audit_svc = AuditService(db)
    await audit_svc.log(
        user_id=current_user.id,
        username=current_user.username,
        action="LOGOUT",
        entity_type="USER",
        entity_id=current_user.id,
        ip_address=request.client.host if request.client else None,
    )

    return {"message": "Successfully logged out"}


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    return UserResponse.model_validate(current_user)


@router.post("/change-password")
async def change_my_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Allow an authenticated user to change their own password and revoke all prior sessions."""
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )

    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from current password",
        )

    current_user.hashed_password = get_password_hash(payload.new_password)

    # Revoke active token and invalidate all prior sessions for this user
    tok_payload = getattr(request.state, "auth_token_payload", None) or {}
    exp_ts = tok_payload.get("exp")
    exp_dt = datetime.fromtimestamp(exp_ts, tz=timezone.utc).replace(tzinfo=None) if exp_ts else None
    await TokenRevocationService.revoke_token(
        db,
        jti=tok_payload.get("jti"),
        user_id=current_user.id,
        expires_at=exp_dt,
        token_type="access",
        reason="PASSWORD_CHANGED",
    )
    await TokenRevocationService.invalidate_user_sessions(db, current_user)
    _clear_auth_cookies(response)

    audit_svc = AuditService(db)
    await audit_svc.log(
        user_id=current_user.id,
        username=current_user.username,
        action="PASSWORD_CHANGED",
        entity_type="USER",
        entity_id=current_user.id,
        details={"self_service": True, "sessions_invalidated": True},
        ip_address=request.client.host if request.client else None,
    )

    return {"message": "Password updated successfully"}

