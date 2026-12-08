from typing import Optional, List
from fastapi import Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_db
from app.config import settings
from app.models.user import User
from app.services.token_revocation_service import TokenRevocationService
from app.utils.security import decode_access_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.API_V1_STR}/auth/login", auto_error=False)


async def get_current_user(
    request: Request,
    token_header: Optional[str] = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    # 1. First check Bearer header, 2. then fallback to HttpOnly cookie
    token = token_header
    if not token:
        token = request.cookies.get(settings.COOKIE_NAME)

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(token, expected_type="access")
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid token. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication payload.",
        )

    stmt = select(User).where(User.id == user_id)
    res = await db.execute(stmt)
    user = res.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is deactivated.",
        )

    token_iat = payload.get("iat_ts") if payload.get("iat_ts") is not None else payload.get("iat")
    if await TokenRevocationService.is_token_revoked(
        db,
        jti=payload.get("jti"),
        user=user,
        iat=token_iat,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been revoked. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Stash parsed token claims on request.state for clean logout/session auditing
    try:
        request.state.auth_token_payload = payload
    except Exception:
        pass

    return user


def require_role(allowed_roles: List[str]):
    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Required role: {', '.join(allowed_roles)} (Your role: {current_user.role})"
            )
        return current_user
    return role_checker


# Shortcuts
get_admin_user = require_role(["Administrator", "SuperAdmin"])
get_adjudicator_user = require_role(["Administrator", "SuperAdmin", "SOC_Manager"])
get_analyst_user = require_role(["Administrator", "SuperAdmin", "SOC_Manager", "SOC Analyst"])
get_any_authenticated_user = require_role(["Administrator", "SuperAdmin", "SOC_Manager", "SOC Analyst", "Read-Only Viewer"])

# Common aliases
get_current_active_user = get_current_user
require_analyst = get_analyst_user
require_adjudicator = get_adjudicator_user
require_admin = get_admin_user

