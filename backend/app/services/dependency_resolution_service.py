"""
AIS 3.6a — Canonical Tenant-Aware RuleDependency Resolution & Offline Validation Service.

Provides:
- Deterministic tenant-scoped RuleDependency selection (no DB query-order reliance)
- Explicit inheritance policies (TENANT_OVERRIDE, TENANT_UNION_GLOBAL, TENANT_ONLY, GLOBAL_ONLY, GLOBAL_FALLBACK)
- Fail-closed ambiguity handling when GLOBAL and tenant memberships coexist without verified policy
- Offline dependency payload validation (IP/CIDR/range, nested cycles, provenance, synthetic-fixture isolation)
- Tenant + dependency-snapshot cache identity hashing
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.rule_versioning import RuleDependency
from app.schemas.intelligence_package import canonical_sha256
from app.services.deterministic_rule_engine import (
    _GROUP_REF_RE,
    _UNSUPPORTED_GROUP_EXPR_RE,
    expand_group_dependencies,
    parse_ip_member_matcher,
)
from app.utils.datetime_utils import utc_now

VALID_SCOPE_RESOLUTION_POLICIES = frozenset({
    "UNSPECIFIED",
    "TENANT_OVERRIDE",
    "TENANT_UNION_GLOBAL",
    "TENANT_ONLY",
    "GLOBAL_ONLY",
    "GLOBAL_FALLBACK",
})

VALID_DEPENDENCY_TYPES = frozenset({
    "EVENT_GROUP",
    "DEVICE_GROUP",
    "REFERENCE_LIST",
    "REGEX_LIST_GROUP",
    "STATIC_WATCHLIST",
    "CMDB_THRESHOLD_ATTR",
    "NETWORK_GROUP",
    "APPLICATION_GROUP",
})

IP_TYPED_DEPENDENCY_HINTS = (
    "NETWORK",
    "INTERNAL_NET",
    "APP_ACCELOPS",
    "DEVICE_FSM",
    "IP",
    "CIDR",
    "SUBNET",
)

_SYNTHETIC_PROVENANCE_MARKERS = (
    "SYNTHETIC_TEST_ONLY",
    "SYNTHETIC",
    "TEST_FIXTURE",
    "FAKE_",
    "MOCK_",
    "TEMPLATE_UNRESOLVED",
)

_UNVERIFIED_PROVENANCE_MARKERS = (
    "UNVERIFIED",
    "UNKNOWN",
    "PLACEHOLDER",
    "TBD",
)

_SAFE_SCOPE_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,128}$")
_SAFE_IDENT_RE = re.compile(r"^(?:Group@[A-Za-z0-9_.\-]+|DeviceToCMDBAttr:[A-Za-z0-9_.\-]+|PH_[A-Za-z0-9_.\-]+|WATCHLIST@[A-Za-z0-9_.\-]+)$")


def normalize_tenant_scope(tenant: Optional[str]) -> str:
    """Normalizes incident/user tenant strings; empty/DEFAULT/GLOBAL map to canonical 'GLOBAL'."""
    raw = str(tenant or "").strip()
    if not raw or raw.upper() in ("DEFAULT", "GLOBAL"):
        return "GLOBAL"
    return raw


def is_synthetic_provenance(provenance: Optional[str], source: Optional[str] = None) -> bool:
    """Detects test-only / synthetic / template markers that must never enter operational state."""
    for field_val in (provenance, source):
        upper = str(field_val or "").upper().strip()
        if any(marker in upper for marker in _SYNTHETIC_PROVENANCE_MARKERS):
            return True
    return False


def is_ip_typed_dependency(
    dependency_identifier: str,
    dependency_type: str = "",
    *,
    target_attributes: Optional[Iterable[str]] = None,
) -> bool:
    """Determines whether dependency members represent IP/CIDR/IP-range values."""
    attrs = [str(a or "").lower().strip() for a in (target_attributes or [])]
    if any(a in ("srcipaddr", "destipaddr", "source_ip", "destination_ip", "reporting_ip", "reptdevipaddr") for a in attrs):
        return True
    ident_u = str(dependency_identifier or "").upper()
    dtype_u = str(dependency_type or "").upper()
    if dtype_u in ("NETWORK_GROUP", "DEVICE_GROUP", "APPLICATION_GROUP"):
        return True
    return any(h in ident_u for h in IP_TYPED_DEPENDENCY_HINTS)


@dataclass
class TenantDependencyResolutionResult:
    """Deterministic tenant-scoped dependency resolution output with snapshot digest."""

    siem_instance_id: str
    tenant_scope: str
    resolved_map: Dict[str, List[str]] = field(default_factory=dict)
    provenance_by_id: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    unresolved_conflicts: Dict[str, str] = field(default_factory=dict)
    snapshot_digest: str = ""


def resolve_tenant_dependencies_from_rows(
    rows: Iterable[RuleDependency],
    *,
    siem_instance_id: str = "default",
    tenant_scope: Optional[str] = None,
    at_time: Optional[datetime] = None,
) -> TenantDependencyResolutionResult:
    """
    Deterministically resolves RuleDependency rows for `(siem_instance_id, tenant_scope)`.

    Security & correctness invariants:
    - Never relies on database query order.
    - Never accesses or merges another tenant's rows (only 'GLOBAL' and `eff_tenant`).
    - Rejects synthetic/test-only provenance and REJECTED approval records.
    - Enforces effective date bounds (`effective_from`, `effective_until`) when present.
    - When both GLOBAL and tenant rows exist, applies explicit `scope_resolution_policy`
      (`TENANT_OVERRIDE`, `TENANT_UNION_GLOBAL`, `GLOBAL_ONLY`); if `UNSPECIFIED`,
      fails closed in `unresolved_conflicts` rather than guessing union vs replacement.
    """
    eff_siem = str(siem_instance_id or "default").strip() or "default"
    eff_tenant = normalize_tenant_scope(tenant_scope)
    allowed_scopes = {"GLOBAL"} if eff_tenant == "GLOBAL" else {"GLOBAL", eff_tenant}
    now = at_time or utc_now()

    by_ident: Dict[str, Dict[str, RuleDependency]] = {}
    unresolved_conflicts: Dict[str, str] = {}

    for row in rows:
        if (getattr(row, "siem_instance_id", None) or "default") != eff_siem:
            continue
        row_scope = normalize_tenant_scope(getattr(row, "organization_scope", "GLOBAL"))
        if row_scope not in allowed_scopes:
            continue
        if not getattr(row, "membership_available", False) or getattr(row, "members_json", None) is None:
            continue
        if str(getattr(row, "resolution_status", "") or "").upper() != "RESOLVED":
            continue
        if str(getattr(row, "approval_state", "") or "").upper() == "REJECTED":
            continue
        if is_synthetic_provenance(getattr(row, "provenance", None), getattr(row, "source", None)):
            unresolved_conflicts[row.dependency_identifier] = "SYNTHETIC_FIXTURE_REJECTED"
            continue

        eff_from = getattr(row, "effective_from", None)
        eff_until = getattr(row, "effective_until", None)
        if eff_from is not None and now < eff_from:
            unresolved_conflicts[row.dependency_identifier] = "DEPENDENCY_NOT_YET_EFFECTIVE"
            continue
        if eff_until is not None and now > eff_until:
            unresolved_conflicts[row.dependency_identifier] = "DEPENDENCY_SNAPSHOT_EXPIRED"
            continue

        by_ident.setdefault(row.dependency_identifier, {})[row_scope] = row

    resolved_map: Dict[str, List[str]] = {}
    provenance_by_id: Dict[str, Dict[str, Any]] = {}

    for dep_id in sorted(by_ident.keys()):
        scoped = by_ident[dep_id]
        g_row = scoped.get("GLOBAL")
        t_row = scoped.get(eff_tenant) if eff_tenant != "GLOBAL" else None

        chosen_members: Optional[List[str]] = None
        decision = ""
        source_rows: List[RuleDependency] = []

        if eff_tenant == "GLOBAL":
            if g_row is not None:
                chosen_members = [str(x) for x in (g_row.members_json or [])]
                decision = "GLOBAL_EXACT"
                source_rows = [g_row]
        elif t_row is not None and g_row is None:
            t_pol = str(getattr(t_row, "scope_resolution_policy", None) or "UNSPECIFIED").upper().strip()
            if t_pol == "GLOBAL_ONLY":
                unresolved_conflicts[dep_id] = "GLOBAL_ONLY_POLICY_MISSING_GLOBAL"
            else:
                chosen_members = [str(x) for x in (t_row.members_json or [])]
                decision = "TENANT_EXACT"
                source_rows = [t_row]
        elif g_row is not None and t_row is None:
            g_pol = str(getattr(g_row, "scope_resolution_policy", None) or "UNSPECIFIED").upper().strip()
            if g_pol == "TENANT_ONLY":
                unresolved_conflicts[dep_id] = f"TENANT_ONLY_POLICY_MISSING_{eff_tenant}"
            else:
                chosen_members = [str(x) for x in (g_row.members_json or [])]
                decision = "GLOBAL_FALLBACK"
                source_rows = [g_row]
        elif g_row is not None and t_row is not None:
            t_pol = str(getattr(t_row, "scope_resolution_policy", None) or "UNSPECIFIED").upper().strip()
            g_pol = str(getattr(g_row, "scope_resolution_policy", None) or "UNSPECIFIED").upper().strip()
            eff_pol = t_pol if t_pol != "UNSPECIFIED" else g_pol
            if eff_pol == "TENANT_OVERRIDE":
                chosen_members = [str(x) for x in (t_row.members_json or [])]
                decision = "TENANT_OVERRIDE"
                source_rows = [t_row]
            elif eff_pol == "GLOBAL_ONLY":
                chosen_members = [str(x) for x in (g_row.members_json or [])]
                decision = "GLOBAL_ONLY_OVERRIDE"
                source_rows = [g_row]
            elif eff_pol == "TENANT_UNION_GLOBAL":
                merged = list(dict.fromkeys([*(str(x) for x in (g_row.members_json or [])), *(str(x) for x in (t_row.members_json or []))]))
                chosen_members = merged
                decision = "TENANT_UNION_GLOBAL"
                source_rows = [g_row, t_row]
            else:
                unresolved_conflicts[dep_id] = f"AMBIGUOUS_TENANT_GLOBAL_INHERITANCE:{eff_tenant}"

        if chosen_members is not None:
            resolved_map[dep_id] = chosen_members
            unresolved_conflicts.pop(dep_id, None)
            provenance_by_id[dep_id] = {
                "decision": decision,
                "organization_scopes": [r.organization_scope for r in source_rows],
                "versions_or_snapshots": [r.version_or_snapshot for r in source_rows],
                "source_revisions": [getattr(r, "source_revision", None) for r in source_rows],
                "provenances": [r.provenance for r in source_rows],
                "scope_resolution_policies": [getattr(r, "scope_resolution_policy", "UNSPECIFIED") for r in source_rows],
                "membership_checksum": canonical_sha256(chosen_members),
            }

    snapshot_digest = canonical_sha256({
        "siem_instance_id": eff_siem,
        "tenant_scope": eff_tenant,
        "resolved": resolved_map,
        "provenance": provenance_by_id,
        "conflicts": unresolved_conflicts,
    })

    return TenantDependencyResolutionResult(
        siem_instance_id=eff_siem,
        tenant_scope=eff_tenant,
        resolved_map=resolved_map,
        provenance_by_id=provenance_by_id,
        unresolved_conflicts=unresolved_conflicts,
        snapshot_digest=snapshot_digest,
    )


async def load_tenant_dependency_resolution(
    db: AsyncSession,
    *,
    siem_instance_id: str = "default",
    tenant_scope: Optional[str] = None,
    at_time: Optional[datetime] = None,
) -> TenantDependencyResolutionResult:
    """Queries RuleDependency rows safely for `(siem_instance_id, GLOBAL + tenant_scope)` and resolves deterministically."""
    eff_siem = str(siem_instance_id or "default").strip() or "default"
    eff_tenant = normalize_tenant_scope(tenant_scope)
    allowed = ["GLOBAL"] if eff_tenant == "GLOBAL" else ["GLOBAL", eff_tenant]

    q = (
        select(RuleDependency)
        .where(
            RuleDependency.siem_instance_id == eff_siem,
            RuleDependency.organization_scope.in_(allowed),
            RuleDependency.membership_available == True,
        )
        .order_by(RuleDependency.dependency_identifier.asc(), RuleDependency.organization_scope.asc())
    )
    rows = (await db.execute(q)).scalars().all()
    return resolve_tenant_dependencies_from_rows(
        rows,
        siem_instance_id=eff_siem,
        tenant_scope=eff_tenant,
        at_time=at_time,
    )


class OfflineDependencyValidator:
    """
    Validates authoritative or offline dependency import payloads without mutating
    production data or marking unresolved records resolved.
    """

    @classmethod
    def validate_payload(
        cls,
        payload: Dict[str, Any],
        *,
        known_groups: Optional[Dict[str, Optional[List[str]]]] = None,
        authorized_scopes: Optional[Iterable[str]] = None,
        allow_synthetic: bool = False,
        strict_provenance: bool = False,
    ) -> Dict[str, Any]:
        errors: List[str] = []
        warnings: List[str] = []

        dep_id = str(payload.get("dependency_identifier") or "").strip()
        dep_type = str(payload.get("dependency_type") or "").upper().strip()
        group_type = str(payload.get("group_type") or dep_type or "").upper().strip()
        siem_id = str(payload.get("siem_instance_id") or "default").strip()
        org_scope = str(payload.get("organization_scope") or "").strip()
        scope_policy = str(payload.get("scope_resolution_policy") or "UNSPECIFIED").upper().strip()
        provenance = str(payload.get("provenance") or "").strip()
        source = str(payload.get("source") or "").strip()
        resolution_status = str(payload.get("resolution_status") or "").upper().strip()
        approval_state = str(payload.get("approval_state") or "PENDING").upper().strip()
        membership_expr = payload.get("membership_expression")
        expected_checksum = str(payload.get("membership_checksum") or "").strip()

        if not dep_id or not _SAFE_IDENT_RE.match(dep_id):
            errors.append(f"INVALID_DEPENDENCY_IDENTIFIER:{dep_id or '<empty>'}")
        if dep_type not in VALID_DEPENDENCY_TYPES:
            errors.append(f"INVALID_DEPENDENCY_TYPE:{dep_type or '<empty>'}")
        if group_type and group_type not in VALID_DEPENDENCY_TYPES:
            errors.append(f"INVALID_GROUP_TYPE:{group_type}")
        if not siem_id or not _SAFE_SCOPE_RE.match(siem_id):
            errors.append(f"INVALID_SIEM_INSTANCE_ID:{siem_id or '<empty>'}")
        if not org_scope or not _SAFE_SCOPE_RE.match(org_scope):
            errors.append(f"INVALID_TENANT_SCOPE:{org_scope or '<empty>'}")
        elif authorized_scopes is not None:
            allowed_set = {str(s).strip() for s in authorized_scopes}
            if org_scope not in allowed_set:
                errors.append(f"UNAUTHORIZED_TENANT_SCOPE:{org_scope}")

        if scope_policy not in VALID_SCOPE_RESOLUTION_POLICIES:
            errors.append(f"INVALID_SCOPE_RESOLUTION_POLICY:{scope_policy}")

        if not provenance:
            errors.append("MISSING_PROVENANCE")
        else:
            prov_u = provenance.upper()
            if not allow_synthetic and is_synthetic_provenance(provenance, source):
                errors.append(f"SYNTHETIC_TEST_DATA_REJECTED:{provenance}")
            if any(m in prov_u for m in _UNVERIFIED_PROVENANCE_MARKERS):
                errors.append(f"UNVERIFIED_PROVENANCE:{provenance}")

        if strict_provenance:
            for req_field in ("version_or_snapshot", "source_revision", "extracted_at"):
                if not str(payload.get(req_field) or "").strip():
                    errors.append(f"MISSING_PROVENANCE_FIELD:{req_field}")

        # Effective date validation
        eff_from = payload.get("effective_from")
        eff_until = payload.get("effective_until")
        if eff_from and eff_until:
            try:
                dt_from = eff_from if isinstance(eff_from, datetime) else datetime.fromisoformat(str(eff_from).replace("Z", "+00:00"))
                dt_until = eff_until if isinstance(eff_until, datetime) else datetime.fromisoformat(str(eff_until).replace("Z", "+00:00"))
                if dt_from > dt_until:
                    errors.append("INVALID_EFFECTIVE_DATE_RANGE")
            except ValueError:
                errors.append("MALFORMED_EFFECTIVE_DATES")

        if resolution_status == "UNRESOLVED":
            errors.append("TEMPLATE_OR_UNRESOLVED_DEPENDENCY_CANNOT_BE_IMPORTED_AS_RESOLVED")

        if membership_expr and _UNSUPPORTED_GROUP_EXPR_RE.search(str(membership_expr)):
            errors.append(f"UNSUPPORTED_MEMBERSHIP_EXPRESSION:{membership_expr}")

        raw_members = payload.get("members")
        if raw_members is None:
            raw_members = payload.get("members_json")

        if not isinstance(raw_members, list):
            errors.append("MISSING_OR_NON_LIST_MEMBERS")
            clean_members: List[str] = []
        else:
            seen: Set[str] = set()
            clean_members = []
            duplicates: List[str] = []
            for item in raw_members:
                if not isinstance(item, str) and not isinstance(item, (int, float)):
                    errors.append(f"INVALID_MEMBER_TYPE:{type(item).__name__}")
                    continue
                s = str(item).strip()
                if not s:
                    errors.append("EMPTY_MEMBER_ENTRY")
                    continue
                if s in seen:
                    duplicates.append(s)
                    continue
                seen.add(s)
                clean_members.append(s)
            if duplicates:
                warnings.append(f"DUPLICATE_MEMBERS_REMOVED:{len(duplicates)}")

        if isinstance(raw_members, list) and len(clean_members) == 0:
            errors.append("INCOMPLETE_EMPTY_MEMBERS_LIST")

        ip_typed = is_ip_typed_dependency(
            dep_id,
            dep_type,
            target_attributes=payload.get("target_attributes"),
        )
        nested_refs: List[str] = []

        for member in clean_members:
            if _UNSUPPORTED_GROUP_EXPR_RE.search(member):
                errors.append(f"UNSUPPORTED_MEMBER_EXPRESSION:{member}")
                continue
            gm = _GROUP_REF_RE.search(member)
            if gm:
                if gm.group(0) != member:
                    errors.append(f"MALFORMED_NESTED_GROUP_REFERENCE:{member}")
                    continue
                if member == dep_id:
                    errors.append(f"SELF_CYCLIC_GROUP:{dep_id}")
                    continue
                nested_refs.append(member)
                continue
            if ip_typed:
                _, ip_err = parse_ip_member_matcher(member)
                if ip_err is not None:
                    errors.append(f"INVALID_NETWORK_OR_IP_MEMBER:{ip_err}")
            elif dep_type == "EVENT_GROUP":
                if any(ch.isspace() for ch in member) or len(member) > 256:
                    errors.append(f"INVALID_EVENT_TYPE_IDENTIFIER:{member}")

        if nested_refs:
            combined_groups: Dict[str, Optional[List[str]]] = dict(known_groups or {})
            if dep_id:
                combined_groups[dep_id] = clean_members
            exp = expand_group_dependencies([dep_id] if dep_id else nested_refs, combined_groups)
            for cyc in exp.cycles:
                errors.append(f"CYCLIC_NESTED_GROUP:{cyc}")
            if exp.depth_exceeded:
                errors.append("MAX_GROUP_EXPANSION_DEPTH_EXCEEDED")
            if exp.member_limit_exceeded:
                errors.append("MAX_EXPANDED_GROUP_MEMBERS_EXCEEDED")
            for uexpr in exp.unsupported_expressions:
                errors.append(f"UNSUPPORTED_NESTED_EXPRESSION:{uexpr}")
            for mref in exp.missing_groups:
                if known_groups is not None:
                    errors.append(f"MISSING_CHILD_GROUP:{mref}")
                else:
                    warnings.append(f"UNVERIFIED_CHILD_GROUP_REFERENCE:{mref}")

        computed_checksum = canonical_sha256(clean_members)
        if expected_checksum and expected_checksum != computed_checksum:
            errors.append(f"MEMBERSHIP_CHECKSUM_MISMATCH:expected={expected_checksum},actual={computed_checksum}")

        valid = len(errors) == 0
        ready_for_import = bool(valid and approval_state == "APPROVED" and not is_synthetic_provenance(provenance, source))

        return {
            "valid": valid,
            "validation_status": "VALIDATED" if valid else "VALIDATION_FAILED",
            "ready_for_authoritative_import": ready_for_import,
            "approval_state": approval_state,
            "dependency_identifier": dep_id,
            "organization_scope": org_scope,
            "scope_resolution_policy": scope_policy,
            "canonical_members": clean_members,
            "members_count": len(clean_members),
            "nested_group_refs": nested_refs,
            "membership_checksum": computed_checksum,
            "errors": errors,
            "warnings": warnings,
        }
