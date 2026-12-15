"""
AIS 4.0 Centralized Tenant Scope & RBAC Authorization Helpers.

Guarantees consistent fail-closed multi-tenant isolation across all tenant-bearing APIs:
- Platform `Administrator` role (`_is_admin`) has global cross-tenant administrative visibility
  unless an explicit tenant filter is requested.
- Non-admin users (`SOC Analyst`, `Read-Only Viewer`) with `user.customer` assigned are restricted
  strictly to their own tenant (plus shared `"GLOBAL"` catalog definitions where applicable).
"""

from __future__ import annotations

from typing import Any, List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy import or_

from app.models.user import User


UNASSIGNED_TENANT_SENTINEL = "__UNASSIGNED_TENANT_BLOCKED__"
_INVALID_NON_ADMIN_CUSTOMERS = {
    "",
    "ALL",
    "GLOBAL",
    "AMBIGUOUS_OWNERSHIP",
    "UNKNOWN",
    "UNASSIGNED",
}


def is_platform_admin(user: Optional[User]) -> bool:
    if not user:
        return False
    return str(getattr(user, "role", "") or "").strip() in ("Administrator", "SuperAdmin")


def has_explicit_single_tenant(user: Optional[User], *, allow_default: bool = False) -> bool:
    """Returns True if a non-admin user holds an explicit single-tenant customer binding."""
    if is_platform_admin(user):
        return True
    if not user:
        return False
    cust = str(getattr(user, "customer", "") or "").strip()
    disallowed = _INVALID_NON_ADMIN_CUSTOMERS if allow_default else (_INVALID_NON_ADMIN_CUSTOMERS | {"DEFAULT"})
    return cust.upper() not in disallowed


def require_explicit_single_tenant(user: Optional[User], *, allow_default: bool = False) -> Optional[str]:
    """
    Returns None for platform admins (Administrator/SuperAdmin), or the validated single-tenant
    customer string for non-admins. Raises HTTP 403 fail-closed when non-admin lacks a valid binding.
    """
    if is_platform_admin(user):
        return None
    if not has_explicit_single_tenant(user, allow_default=allow_default):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenant isolation boundary violation: non-admin account requires an explicit single-tenant customer binding.",
        )
    return str(getattr(user, "customer", "") or "").strip()


def effective_tenant_scope(user: Optional[User]) -> Optional[str]:
    """
    Returns None ONLY for unrestricted platform Administrators/SuperAdmins, or the sanitized
    customer string for tenant-scoped users. Non-admin accounts with missing/empty/invalid
    customer fail closed to UNASSIGNED_TENANT_SENTINEL rather than acting as global admins.
    """
    if is_platform_admin(user):
        return None
    if not user:
        return UNASSIGNED_TENANT_SENTINEL
    cust = str(getattr(user, "customer", "") or "").strip()
    if not cust or cust.upper() in _INVALID_NON_ADMIN_CUSTOMERS:
        return UNASSIGNED_TENANT_SENTINEL
    return cust


def apply_customer_filter(stmt: Any, column: Any, user: Optional[User]) -> Any:
    """Applies strict SQL `customer` filter on `Incident.customer`-like columns for scoped users."""
    scope = effective_tenant_scope(user)
    if not scope:
        return stmt
    if scope.upper() == "DEFAULT":
        return stmt.where(or_(column == "DEFAULT", column == "", column.is_(None)))
    return stmt.where(column == scope)


def allowed_rule_org_scopes(user: Optional[User]) -> Optional[List[str]]:
    """
    Rules belong either to `'GLOBAL'` (vendor/platform library) or to a specific tenant scope.
    Tenant-scoped users may read `'GLOBAL'`, `'DEFAULT'`, and their own `customer` scope.
    """
    scope = effective_tenant_scope(user)
    if not scope:
        return None
    scopes = {"GLOBAL", scope}
    if scope.upper() == "DEFAULT":
        scopes.add("DEFAULT")
    return sorted(scopes)


def apply_rule_org_filter(stmt: Any, column: Any, user: Optional[User]) -> Any:
    allowed = allowed_rule_org_scopes(user)
    if allowed is None:
        return stmt
    return stmt.where(or_(column.in_(allowed), column.is_(None), column == ""))


def is_customer_accessible(user: Optional[User], record_customer: Optional[str]) -> bool:
    scope = effective_tenant_scope(user)
    if not scope:
        return True
    norm_rec = str(record_customer or "").strip()
    if scope.upper() == "DEFAULT":
        return norm_rec in ("", "DEFAULT")
    return norm_rec == scope


def enforce_customer_access(
    user: Optional[User],
    record_customer: Optional[str],
    *,
    resource_label: str = "resource",
) -> None:
    if not is_customer_accessible(user, record_customer):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Tenant isolation boundary violation: access to {resource_label} denied.",
        )


def enforce_scope_parameter(
    user: Optional[User],
    requested_scope: Optional[str],
) -> Optional[str]:
    """
    Validates an optional `?customer=` or `?organization_scope=` query parameter against
    the caller's tenant scope.
    """
    scope = effective_tenant_scope(user)
    req = str(requested_scope or "").strip() or None
    if not scope:
        return req
    if req and req.upper() not in {s.upper() for s in (allowed_rule_org_scopes(user) or [])}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Tenant isolation boundary violation: organization scope '{req}' denied.",
        )
    return req or scope
