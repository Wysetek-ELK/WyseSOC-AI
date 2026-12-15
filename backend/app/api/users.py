from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_db
from app.models.user import User
from app.models.audit import AuditLog
from app.schemas.auth import UserCreate, UserResponse, UserUpdate
from app.services.audit_service import AuditService, compute_audit_signature
from app.utils.datetime_utils import utc_now
from app.utils.security import get_password_hash
from app.api.deps import get_admin_user

router = APIRouter(prefix="/users", tags=["User Administration"])


def _build_signed_user_audit(
    actor: User,
    *,
    action: str,
    target_username: str,
    details: Dict[str, Any],
) -> AuditLog:
    """Builds an HMAC-signed AuditLog entry for User Administration mutations."""
    now = utc_now()
    sig = compute_audit_signature(
        user_id=actor.id,
        action=action,
        resource_type="USER",
        resource_id=target_username,
        created_at=now,
        details=details,
    )
    return AuditLog(
        user_id=actor.id,
        username=actor.username,
        action=action,
        resource_type="USER",
        resource_id=target_username,
        details=details,
        created_at=now,
        signature=sig,
        key_id=AuditService.KEY_ID,
    )


@router.get("", response_model=List[UserResponse])
async def list_users(
    current_admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(User).order_by(User.created_at)
    res = await db.execute(stmt)
    return [UserResponse.model_validate(u) for u in res.scalars().all()]


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    user_in: UserCreate,
    current_admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    # Check if username exists
    stmt = select(User).where(User.username == user_in.username)
    res = await db.execute(stmt)
    if res.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Username already registered")

    # Check email
    stmt = select(User).where(User.email == user_in.email)
    res = await db.execute(stmt)
    if res.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Email already registered")

    customer_val = user_in.customer.strip() if user_in.customer else None
    if customer_val == "":
        customer_val = None

    new_user = User(
        username=user_in.username,
        email=user_in.email,
        hashed_password=get_password_hash(user_in.password),
        full_name=user_in.full_name or "",
        role=user_in.role,
        customer=customer_val,
        is_active=True,
    )
    db.add(new_user)

    # Audit
    audit_details = {"role": new_user.role, "email": new_user.email}
    if customer_val:
        audit_details["customer"] = customer_val

    audit = _build_signed_user_audit(
        current_admin,
        action="USER_CREATE",
        target_username=new_user.username,
        details=audit_details,
    )
    db.add(audit)

    await db.commit()
    await db.refresh(new_user)
    return UserResponse.model_validate(new_user)


@router.patch("/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: str,
    user_update: UserUpdate,
    current_admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(User).where(User.id == user_id)
    res = await db.execute(stmt)
    user = res.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    fields_set = user_update.model_fields_set

    # Self-lockout safeguards
    if user.id == current_admin.id:
        if "is_active" in fields_set and user_update.is_active is False:
            raise HTTPException(
                status_code=400,
                detail="You cannot deactivate your own account",
            )
        if "role" in fields_set and user_update.role is not None and user_update.role != "Administrator":
            raise HTTPException(
                status_code=400,
                detail="You cannot remove your own Administrator role",
            )

    # Last active Administrator safeguard
    demoting_admin = "role" in fields_set and user_update.role is not None and user_update.role != "Administrator"
    deactivating_admin = "is_active" in fields_set and user_update.is_active is False
    if (demoting_admin or deactivating_admin) and user.role == "Administrator" and user.is_active:
        other_admins_stmt = select(User.id).where(
            User.role == "Administrator",
            User.is_active.is_(True),
            User.id != user.id,
        )
        other_admins = (await db.execute(other_admins_stmt)).scalars().all()
        if not other_admins:
            raise HTTPException(
                status_code=400,
                detail="Cannot deactivate or demote the last active Administrator",
            )

    # Email uniqueness check
    if "email" in fields_set and user_update.email is not None and user_update.email != user.email:
        email_stmt = select(User.id).where(User.email == user_update.email, User.id != user.id)
        if (await db.execute(email_stmt)).scalar_one_or_none():
            raise HTTPException(status_code=400, detail="Email already registered")
        user.email = user_update.email

    if "full_name" in fields_set and user_update.full_name is not None:
        user.full_name = user_update.full_name
    if "role" in fields_set and user_update.role is not None:
        user.role = user_update.role
    if "customer" in fields_set:
        customer_val = user_update.customer.strip() if user_update.customer else None
        user.customer = customer_val or None
    if "is_active" in fields_set and user_update.is_active is not None:
        user.is_active = user_update.is_active
    if "password" in fields_set and user_update.password is not None:
        user.hashed_password = get_password_hash(user_update.password)

    if any(k in fields_set for k in ("role", "customer", "is_active", "password")):
        from app.services.token_revocation_service import TokenRevocationService
        await TokenRevocationService.invalidate_user_sessions(db, user)

    updated_fields = sorted(fields_set)
    audit = _build_signed_user_audit(
        current_admin,
        action="USER_UPDATE",
        target_username=user.username,
        details={
            "updated_fields": updated_fields,
            **({"password_reset_by_admin": True} if "password" in fields_set and user_update.password is not None else {}),
        },
    )
    db.add(audit)
    await db.commit()
    await db.refresh(user)
    return UserResponse.model_validate(user)
