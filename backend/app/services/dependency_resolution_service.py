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
from app.utils.datetime_utils import to_naive_utc, utc_now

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
    "COUNTRY_GROUP",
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

VALID_VERIFICATION_STATUSES = frozenset({
    "VERIFIED_COMPLETE",
    "VERIFIED_EMPTY",
})

_VERIFIED_EMPTY_DISALLOWED_STATUSES = frozenset({
    "MISSING",
    "INACCESSIBLE",
    "PARTIALLY_ACQUIRED",
    "ACCESS_BLOCKED",
    "NOT_FOUND",
    "UNRESOLVED",
    "STALE",
    "INCOMPLETE",
})

_SAFE_SCOPE_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,128}$")
_AMBIGUOUS_TENANT_TOKENS = frozenset({"UNKNOWN", "AMBIGUOUS", "NONE", "NULL", "UNSPECIFIED", "ALL"})
_SAFE_IDENT_RE = re.compile(r"^(?:Group@[A-Za-z0-9_.\-]+|DeviceToCMDBAttr:[A-Za-z0-9_.\-]+|PH_[A-Za-z0-9_.\-]+|WATCHLIST@[A-Za-z0-9_.\-]+)$")


def normalize_tenant_scope(tenant: Optional[str]) -> str:
    """Normalizes incident/user tenant strings; empty/DEFAULT/GLOBAL map to canonical 'GLOBAL'.

    Note: FortiSIEM 'Super' (cust_org_id=1) is preserved verbatim as 'Super' and is NEVER
    treated as interchangeable with 'GLOBAL'.
    """
    raw = str(tenant or "").strip()
    if not raw or raw.upper() in ("DEFAULT", "GLOBAL"):
        return "GLOBAL"
    return raw


def is_valid_tenant_scope(tenant: Optional[str]) -> Tuple[str, bool]:
    """Validates tenant scope string and fails closed on empty/ambiguous/malformed tokens when explicitly supplied."""
    if tenant is None or str(tenant).strip() == "":
        return "GLOBAL", True
    norm = normalize_tenant_scope(tenant)
    if norm == "GLOBAL":
        return "GLOBAL", True
    if not _SAFE_SCOPE_RE.match(norm) or norm.upper() in _AMBIGUOUS_TENANT_TOKENS:
        return norm, False
    return norm, True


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
    metadata_by_id: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    unresolved_conflicts: Dict[str, str] = field(default_factory=dict)
    snapshot_digest: str = ""


def _extract_typed_row_metadata(row: RuleDependency) -> Dict[str, Any]:
    """Extracts typed dependency metadata (app packages, host IPs, verification status, nested children)."""
    raw_meta = getattr(row, "metadata_json", None)
    meta = dict(raw_meta) if isinstance(raw_meta, dict) else {}
    members = [str(x) for x in (getattr(row, "members_json", None) or [])]
    ver_status = str(meta.get("verification_status") or "").upper().strip()
    app_pkgs = [str(x).strip() for x in (meta.get("app_packages") or []) if str(x).strip()]
    app_pkg_records = list(meta.get("app_package_records") or [])
    app_instances = list(meta.get("app_instances") or [])
    raw_host_ips = meta.get("host_ips")
    if isinstance(raw_host_ips, list):
        host_ips = [str(x).strip() for x in raw_host_ips if str(x).strip()]
    else:
        dtype_u = str(getattr(row, "group_type", None) or getattr(row, "dependency_type", "") or "").upper()
        if dtype_u in ("APPLICATION_GROUP", "DEVICE_GROUP", "NETWORK_GROUP") or "APP_" in str(row.dependency_identifier).upper():
            host_ips = list(members)
        else:
            host_ips = []
    if not ver_status:
        ver_status = "VERIFIED_COMPLETE" if (members or app_pkgs) else "UNVERIFIED"
    return {
        "dependency_type": str(getattr(row, "dependency_type", "") or ""),
        "group_type": str(getattr(row, "group_type", None) or getattr(row, "dependency_type", "") or ""),
        "verification_status": ver_status,
        "app_packages": app_pkgs,
        "app_package_records": app_pkg_records,
        "app_instances": app_instances,
        "host_ips": host_ips,
        "nested_children": list(meta.get("nested_children") or []),
        "source_org_id": meta.get("source_org_id"),
        "source_org_name": meta.get("source_org_name"),
    }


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
    - Rejects ambiguous/malformed tenant scopes (fails closed).
    - Rejects synthetic/test-only provenance and REJECTED approval records.
    - Enforces effective date bounds (`effective_from`, `effective_until`) when present.
    - Preserves typed intelligence (`app_packages`, `host_ips`, `verification_status`).
    - When both GLOBAL and tenant rows exist, applies explicit `scope_resolution_policy`
      (`TENANT_OVERRIDE`, `TENANT_UNION_GLOBAL`, `GLOBAL_ONLY`); if `UNSPECIFIED`,
      fails closed in `unresolved_conflicts` rather than guessing union vs replacement.
    """
    eff_siem = str(siem_instance_id or "default").strip() or "default"
    eff_tenant, scope_valid = is_valid_tenant_scope(tenant_scope)
    if not scope_valid:
        return TenantDependencyResolutionResult(
            siem_instance_id=eff_siem,
            tenant_scope=eff_tenant,
            resolved_map={},
            provenance_by_id={},
            metadata_by_id={},
            unresolved_conflicts={"__TENANT_SCOPE__": f"AMBIGUOUS_OR_INVALID_TENANT_SCOPE:{eff_tenant}"},
            snapshot_digest=canonical_sha256({"siem_instance_id": eff_siem, "tenant_scope": eff_tenant, "error": "INVALID_TENANT_SCOPE"}),
        )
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

        row_meta = getattr(row, "metadata_json", None) or {}
        row_ver_status = str(row_meta.get("verification_status") or "").upper().strip() if isinstance(row_meta, dict) else ""
        if row_ver_status in _VERIFIED_EMPTY_DISALLOWED_STATUSES:
            unresolved_conflicts[row.dependency_identifier] = f"AUTHORITATIVE_VERIFICATION_INCOMPLETE:{row_ver_status}"
            continue

        eff_from = to_naive_utc(getattr(row, "effective_from", None))
        eff_until = to_naive_utc(getattr(row, "effective_until", None))
        if eff_from is not None and now < eff_from:
            unresolved_conflicts[row.dependency_identifier] = "DEPENDENCY_NOT_YET_EFFECTIVE"
            continue
        if eff_until is not None and now > eff_until:
            unresolved_conflicts[row.dependency_identifier] = "DEPENDENCY_SNAPSHOT_EXPIRED"
            continue

        by_ident.setdefault(row.dependency_identifier, {})[row_scope] = row

    resolved_map: Dict[str, List[str]] = {}
    provenance_by_id: Dict[str, Dict[str, Any]] = {}
    metadata_by_id: Dict[str, Dict[str, Any]] = {}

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
            merged_pkgs: List[str] = []
            merged_pkg_records: List[Any] = []
            merged_instances: List[Any] = []
            merged_host_ips: List[str] = []
            merged_nested: List[Any] = []
            ver_statuses: List[str] = []
            src_org_names: List[str] = []
            for sr in source_rows:
                tm = _extract_typed_row_metadata(sr)
                for p in tm["app_packages"]:
                    if p not in merged_pkgs:
                        merged_pkgs.append(p)
                for pr in tm["app_package_records"]:
                    if pr not in merged_pkg_records:
                        merged_pkg_records.append(pr)
                for ai in tm["app_instances"]:
                    if ai not in merged_instances:
                        merged_instances.append(ai)
                for hip in tm["host_ips"]:
                    if hip not in merged_host_ips:
                        merged_host_ips.append(hip)
                for nc in tm["nested_children"]:
                    if nc not in merged_nested:
                        merged_nested.append(nc)
                if tm["verification_status"]:
                    ver_statuses.append(tm["verification_status"])
                if tm.get("source_org_name"):
                    src_org_names.append(str(tm["source_org_name"]))

            if chosen_members or merged_pkgs or ("VERIFIED_COMPLETE" in ver_statuses):
                eff_ver_status = "VERIFIED_COMPLETE"
            elif "VERIFIED_EMPTY" in ver_statuses:
                eff_ver_status = "VERIFIED_EMPTY"
            else:
                eff_ver_status = "UNVERIFIED"

            primary_row = source_rows[-1]
            metadata_by_id[dep_id] = {
                "dependency_type": str(getattr(primary_row, "dependency_type", "") or ""),
                "group_type": str(getattr(primary_row, "group_type", None) or getattr(primary_row, "dependency_type", "") or ""),
                "verification_status": eff_ver_status,
                "app_packages": merged_pkgs,
                "app_package_records": merged_pkg_records,
                "app_instances": merged_instances,
                "host_ips": merged_host_ips,
                "nested_children": merged_nested,
                "source_org_names": src_org_names,
            }
            provenance_by_id[dep_id] = {
                "decision": decision,
                "organization_scopes": [r.organization_scope for r in source_rows],
                "versions_or_snapshots": [r.version_or_snapshot for r in source_rows],
                "source_revisions": [getattr(r, "source_revision", None) for r in source_rows],
                "provenances": [r.provenance for r in source_rows],
                "scope_resolution_policies": [getattr(r, "scope_resolution_policy", "UNSPECIFIED") for r in source_rows],
                "verification_status": eff_ver_status,
                "source_org_names": src_org_names,
                "membership_checksum": canonical_sha256(chosen_members),
            }

    snapshot_digest = canonical_sha256({
        "siem_instance_id": eff_siem,
        "tenant_scope": eff_tenant,
        "resolved": resolved_map,
        "provenance": provenance_by_id,
        "metadata": metadata_by_id,
        "conflicts": unresolved_conflicts,
    })

    return TenantDependencyResolutionResult(
        siem_instance_id=eff_siem,
        tenant_scope=eff_tenant,
        resolved_map=resolved_map,
        provenance_by_id=provenance_by_id,
        metadata_by_id=metadata_by_id,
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
    eff_tenant, scope_valid = is_valid_tenant_scope(tenant_scope)
    if not scope_valid:
        return TenantDependencyResolutionResult(
            siem_instance_id=eff_siem,
            tenant_scope=eff_tenant,
            unresolved_conflicts={"__TENANT_SCOPE__": f"AMBIGUOUS_OR_INVALID_TENANT_SCOPE:{eff_tenant}"},
            snapshot_digest=canonical_sha256({"siem_instance_id": eff_siem, "tenant_scope": eff_tenant, "error": "INVALID_TENANT_SCOPE"}),
        )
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
        verification_status = str(
            payload.get("verification_status") or payload.get("acquisition_status") or ""
        ).upper().strip()
        membership_expr = payload.get("membership_expression")
        expected_checksum = str(payload.get("membership_checksum") or "").strip()

        raw_app_packages = payload.get("app_packages")
        clean_app_packages: List[str] = []
        clean_app_package_records: List[Dict[str, Any]] = []
        if raw_app_packages is not None:
            if not isinstance(raw_app_packages, list):
                errors.append("INVALID_APP_PACKAGES_CONTAINER")
            else:
                seen_pkgs: Set[str] = set()
                for pkg_item in raw_app_packages:
                    if isinstance(pkg_item, str):
                        pkg_name = pkg_item.strip()
                        pkg_rec: Dict[str, Any] = {"package_name": pkg_name}
                    elif isinstance(pkg_item, dict):
                        pkg_name = str(
                            pkg_item.get("package_name")
                            or pkg_item.get("name")
                            or pkg_item.get("natural_id")
                            or ""
                        ).strip()
                        pkg_rec = dict(pkg_item)
                        if pkg_name and "package_name" not in pkg_rec:
                            pkg_rec["package_name"] = pkg_name
                    else:
                        errors.append(f"INVALID_APP_PACKAGE_TYPE:{type(pkg_item).__name__}")
                        continue
                    if not pkg_name:
                        errors.append("EMPTY_APP_PACKAGE_ENTRY")
                        continue
                    if pkg_name not in seen_pkgs:
                        seen_pkgs.add(pkg_name)
                        clean_app_packages.append(pkg_name)
                        clean_app_package_records.append(pkg_rec)

        raw_app_instances = payload.get("app_instances")
        clean_app_instances: List[Any] = list(raw_app_instances) if isinstance(raw_app_instances, list) else []

        raw_host_ips = payload.get("host_ips")
        clean_host_ips: Optional[List[str]] = None
        if raw_host_ips is not None:
            if not isinstance(raw_host_ips, list):
                errors.append("INVALID_HOST_IPS_CONTAINER")
                clean_host_ips = []
            else:
                clean_host_ips = []
                for hip in raw_host_ips:
                    hs = str(hip).strip()
                    if not hs:
                        errors.append("EMPTY_HOST_IP_ENTRY")
                        continue
                    _, hip_err = parse_ip_member_matcher(hs)
                    if hip_err is not None:
                        errors.append(f"INVALID_HOST_IP_MEMBER:{hip_err}")
                        continue
                    if hs not in clean_host_ips:
                        clean_host_ips.append(hs)

        if not dep_id or not _SAFE_IDENT_RE.match(dep_id):
            errors.append(f"INVALID_DEPENDENCY_IDENTIFIER:{dep_id or '<empty>'}")
        if dep_type not in VALID_DEPENDENCY_TYPES:
            errors.append(f"INVALID_DEPENDENCY_TYPE:{dep_type or '<empty>'}")
        if group_type and group_type not in VALID_DEPENDENCY_TYPES:
            errors.append(f"INVALID_GROUP_TYPE:{group_type}")
        if not siem_id or not _SAFE_SCOPE_RE.match(siem_id):
            errors.append(f"INVALID_SIEM_INSTANCE_ID:{siem_id or '<empty>'}")
        if not org_scope or not _SAFE_SCOPE_RE.match(org_scope) or org_scope.upper() in _AMBIGUOUS_TENANT_TOKENS:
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
                dt_from = to_naive_utc(
                    eff_from if isinstance(eff_from, datetime) else datetime.fromisoformat(str(eff_from).replace("Z", "+00:00"))
                )
                dt_until = to_naive_utc(
                    eff_until if isinstance(eff_until, datetime) else datetime.fromisoformat(str(eff_until).replace("Z", "+00:00"))
                )
                if dt_from is not None and dt_until is not None and dt_from > dt_until:
                    errors.append("INVALID_EFFECTIVE_DATE_RANGE")
            except ValueError:
                errors.append("MALFORMED_EFFECTIVE_DATES")

        if verification_status in _VERIFIED_EMPTY_DISALLOWED_STATUSES:
            errors.append(f"AUTHORITATIVE_VERIFICATION_FAILED:{verification_status}")
        elif verification_status and verification_status not in VALID_VERIFICATION_STATUSES:
            errors.append(f"INVALID_VERIFICATION_STATUS:{verification_status}")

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

        is_app_group = (group_type == "APPLICATION_GROUP" or "APP_" in dep_id.upper())
        has_app_packages = len(clean_app_packages) > 0

        if isinstance(raw_members, list):
            if verification_status == "VERIFIED_EMPTY":
                if len(clean_members) > 0:
                    errors.append("VERIFIED_EMPTY_WITH_NON_EMPTY_MEMBERS")
                elif has_app_packages or (clean_host_ips and len(clean_host_ips) > 0):
                    errors.append("VERIFIED_EMPTY_CONFLICTS_WITH_APP_PACKAGES")
                elif not str(payload.get("source_revision") or "").strip() or not payload.get("extracted_at"):
                    errors.append("VERIFIED_EMPTY_REQUIRES_SOURCE_REVISION_AND_EXTRACTED_AT")
                elif provenance and not is_synthetic_provenance(provenance, source) and not any(
                    m in provenance.upper() for m in _UNVERIFIED_PROVENANCE_MARKERS
                ):
                    warnings.append("AUTHORITATIVE_VERIFIED_EMPTY_GROUP")
            elif len(clean_members) == 0:
                if has_app_packages and is_app_group:
                    warnings.append("APPLICATION_PACKAGES_WITH_ZERO_DISCOVERED_HOST_IPS")
                else:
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
                if any(ch in ("\r", "\n", "\t", "\x00") for ch in member) or len(member) > 256:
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

        eff_host_ips = list(clean_host_ips) if clean_host_ips is not None else (
            [m for m in clean_members if not _GROUP_REF_RE.search(m)] if ip_typed else []
        )
        eff_verification_status = (
            "VERIFIED_EMPTY"
            if (len(clean_members) == 0 and not has_app_packages and verification_status == "VERIFIED_EMPTY")
            else ("VERIFIED_COMPLETE" if (len(clean_members) > 0 or has_app_packages) else (verification_status or "UNVERIFIED"))
        )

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
            "verification_status": eff_verification_status,
            "canonical_members": clean_members,
            "members_count": len(clean_members),
            "app_packages": clean_app_packages,
            "app_package_records": clean_app_package_records,
            "app_instances": clean_app_instances,
            "host_ips": eff_host_ips,
            "nested_group_refs": nested_refs,
            "membership_checksum": computed_checksum,
            "errors": errors,
            "warnings": warnings,
        }
