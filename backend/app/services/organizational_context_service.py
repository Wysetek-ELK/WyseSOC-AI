"""
AIS 3.2 — Verified Organizational Evidence Context Service.

PostgreSQL is the authoritative store (`OrganizationalContextRecord`).
Redis may cache verified tenant-scoped records with strict invalidation,
never serving as an independent source of truth.

Security & Epistemic Rules:
- Tenant-isolated by `customer`.
- Requires `verification_status == 'VERIFIED'` and `approval_status == 'APPROVED'`.
- Automatically excludes expired records (`valid_until < now`) or future records (`valid_from > now`).
- Internal IP != authorized; Public IP != malicious; Missing context -> UNKNOWN (never fabricated).
- Previous analyst verdicts MUST NEVER be imported as organizational context.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import and_, desc, or_, select, update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.ais32_intelligence import OrganizationalContextRecord
from app.models.audit import AuditLog
from app.utils.datetime_utils import utc_now

logger = logging.getLogger("ai_verdict.org_context")

SUPPORTED_CONTEXT_TYPES = (
    "AUTHORIZED_SCANNER",
    "AUTHORIZED_TESTING_WINDOW",
    "AUTHORIZED_DNS_SERVER",
    "SECURITY_ASSESSMENT_SYSTEM",
    "INTERNAL_IP_RANGE",
    "ASSET_INVENTORY",
    "CRITICAL_ASSET",
    "SERVER_CLASSIFICATION",
    "SERVICE_ACCOUNT",
    "AUTOMATED_PROCESS",
    "BACKUP_MONITORING_SYSTEM",
    "APPROVED_ADMIN_TOOL",
    "APPROVED_SOFTWARE",
    "APPROVED_SAAS_SERVICE",
    "ISP_TELECOM_INFRASTRUCTURE",
    "CUSTOMER_EXCEPTION",
    "MAINTENANCE_WINDOW",
    "APPROVED_CONFIG_CHANGE",
    "IDENTITY_INFO",
    "NETWORK_ZONE",
    "APPROVED_EXTERNAL_DESTINATION",
    "AUTHORIZED_DATA_TRANSFER",
    "AUTHORIZED_APPLICATION",
    "AUTHORIZED_SERVICE",
    "DEVICE_OWNERSHIP",
)

EXTENDED_CONTEXT_TYPES = (
    "PROHIBITED_SOFTWARE",
    "SECURITY_POLICY",
    "TRUSTED_INTEGRATION",
    "THREAT_CONTEXT",
    "TENANT_PROFILE_METADATA",
)

ALL_SUPPORTED_CONTEXT_TYPES = SUPPORTED_CONTEXT_TYPES + EXTENDED_CONTEXT_TYPES

_AUTH_ELIGIBLE_CONTEXT_TYPES = frozenset({
    "AUTHORIZED_SCANNER",
    "AUTHORIZED_TESTING_WINDOW",
    "AUTHORIZED_DNS_SERVER",
    "SECURITY_ASSESSMENT_SYSTEM",
    "BACKUP_MONITORING_SYSTEM",
    "APPROVED_ADMIN_TOOL",
    "APPROVED_SOFTWARE",
    "APPROVED_SAAS_SERVICE",
    "TRUSTED_INTEGRATION",
    "CUSTOMER_EXCEPTION",
    "MAINTENANCE_WINDOW",
    "APPROVED_CONFIG_CHANGE",
    "APPROVED_EXTERNAL_DESTINATION",
    "AUTHORIZED_DATA_TRANSFER",
    "AUTHORIZED_APPLICATION",
    "AUTHORIZED_SERVICE",
})

# Context types that represent infrastructure/ownership only (never authorize security activity on their own)
_NON_AUTHORIZING_INFRA_TYPES = frozenset({
    "INTERNAL_IP_RANGE",
    "ASSET_INVENTORY",
    "CRITICAL_ASSET",
    "SERVER_CLASSIFICATION",
    "NETWORK_ZONE",
    "DEVICE_OWNERSHIP",
    "ISP_TELECOM_INFRASTRUCTURE",
    "IDENTITY_INFO",
    "SECURITY_POLICY",
    "TENANT_PROFILE_METADATA",
})


def _match_process_name(observed_proc: str, pattern: str) -> bool:
    obs_l = observed_proc.strip().lower()
    pat_l = pattern.strip().lower()
    if not obs_l or not pat_l:
        return False
    if obs_l == pat_l:
        return True
    obs_base = obs_l.replace("\\", "/").rsplit("/", 1)[-1]
    pat_base = pat_l.replace("\\", "/").rsplit("/", 1)[-1]
    return obs_base == pat_base


def _match_domain(observed_domain: str, pattern: str) -> bool:
    obs_l = observed_domain.strip().lower().rstrip(".")
    pat_l = pattern.strip().lower().lstrip("*.").rstrip(".")
    if not obs_l or not pat_l:
        return False
    return obs_l == pat_l or obs_l.endswith("." + pat_l)


def _match_host(observed_host: str, pattern: str) -> bool:
    obs_l = observed_host.strip().lower()
    pat_l = pattern.strip().lower()
    if not obs_l or not pat_l:
        return False
    if obs_l == pat_l:
        return True
    return obs_l.split(".", 1)[0] == pat_l.split(".", 1)[0] if "." in obs_l else False


def _scope_allows_incident(
    meta: Optional[Dict[str, Any]],
    *,
    hosts: List[str],
    users: List[str],
    ips: List[str],
    ports: Optional[List[str]] = None,
    target_ips: Optional[List[str]] = None,
    rule_id: str,
    archetype: str = "",
    activity_tokens: Optional[List[str]] = None,
    incident_timestamp_utc: Optional[datetime] = None,
) -> Tuple[bool, Optional[str]]:
    """
    Deterministic scope & schedule verification for organizational context records.
    Enforces host, user, IP, target IP, port, rule, archetype, activity, and recurring schedule constraints.
    Never treats missing scope targets as blanket whitelists when restrictions are declared.
    """
    if not isinstance(meta, dict) or not meta:
        return True, None
    excluded_rules = [str(x).strip().lower() for x in (meta.get("excluded_rules") or []) if str(x).strip()]
    if excluded_rules and rule_id and rule_id in excluded_rules:
        return False, f"Rule '{rule_id}' explicitly excluded from organizational context scope"

    allowed_rules = [str(x).strip().lower() for x in (meta.get("allowed_rules") or []) if str(x).strip()]
    if not allowed_rules and meta.get("rule_id"):
        allowed_rules = [str(meta.get("rule_id")).strip().lower()]
    if allowed_rules and rule_id not in allowed_rules:
        return False, f"Rule '{rule_id}' outside allowed_rules scope"

    allowed_arch = [str(x).strip().upper() for x in (meta.get("applicable_archetypes") or []) if str(x).strip()]
    if allowed_arch and archetype and archetype.upper().strip() not in allowed_arch:
        return False, f"Archetype '{archetype}' outside applicable_archetypes scope"

    allowed_hosts = [str(x).strip().lower() for x in (meta.get("allowed_hosts") or []) if str(x).strip()]
    if allowed_hosts and (not hosts or not any(_match_host(h, ah) for h in hosts for ah in allowed_hosts)):
        return False, "Observed host outside allowed_hosts scope"

    allowed_users = [str(x).strip().lower() for x in (meta.get("allowed_users") or []) if str(x).strip()]
    if allowed_users and (not users or not any(u in allowed_users for u in users)):
        return False, "Observed user outside allowed_users scope"

    allowed_ips = [str(x).strip() for x in (meta.get("allowed_ips") or []) if str(x).strip()]
    if allowed_ips and (not ips or not any(_ip_matches_pattern(ip, aip) for ip in ips for aip in allowed_ips)):
        return False, "Observed IP outside allowed_ips scope"

    allowed_targets = [str(x).strip() for x in (meta.get("allowed_targets") or meta.get("allowed_target_ips") or []) if str(x).strip()]
    obs_targets = [str(t).strip() for t in (target_ips or []) if str(t).strip()]
    if allowed_targets:
        if not obs_targets:
            return False, "Target IP required for allowed_targets scope verification"
        if not all(any(_ip_matches_pattern(tip, at) for at in allowed_targets) for tip in obs_targets):
            return False, "Observed destination target outside allowed_targets scope"

    allowed_ports = [str(x).strip() for x in (meta.get("allowed_ports") or []) if str(x).strip()]
    obs_ports = [str(p).strip() for p in (ports or []) if str(p).strip()]
    if allowed_ports:
        if not obs_ports:
            return False, "Destination port required for allowed_ports scope verification"
        # Every observed port must fall inside approved ports (a port-80 scanner probing port 445 is NOT authorized)
        if not all(p in allowed_ports for p in obs_ports):
            return False, "Observed port outside allowed_ports scope"

    allowed_acts = [str(x).strip().lower() for x in (meta.get("allowed_activities") or []) if str(x).strip()]
    obs_acts = [str(a).strip().lower() for a in (activity_tokens or []) if str(a).strip()]
    if allowed_acts and (not obs_acts or not any(aa in oa or oa in aa for aa in allowed_acts for oa in obs_acts)):
        return False, "Observed activity outside allowed_activities scope"

    sched = meta.get("schedule_window")
    if isinstance(sched, dict) and sched and incident_timestamp_utc is not None:
        days = [int(d) for d in (sched.get("days_of_week") or []) if isinstance(d, (int, float)) or str(d).isdigit()]
        if days and incident_timestamp_utc.weekday() not in days:
            return False, "Incident occurred outside authorized days_of_week schedule"
        start_hr = sched.get("start_hour_utc")
        end_hr = sched.get("end_hour_utc")
        if start_hr is not None and end_hr is not None:
            hr = incident_timestamp_utc.hour
            s_i, e_i = int(start_hr), int(end_hr)
            in_hr = (s_i <= hr <= e_i) if s_i <= e_i else (hr >= s_i or hr <= e_i)
            if not in_hr:
                return False, "Incident occurred outside authorized UTC hour window"

    return True, None


def _compute_dedup_hash(customer: str, context_type: str, context_value: str, match_pattern: str) -> str:
    norm = f"{customer.strip().lower()}|{context_type.strip().upper()}|{context_value.strip().lower()}|{match_pattern.strip().lower()}"
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def _ip_matches_pattern(ip_str: str, pattern: str) -> bool:
    ip_clean = str(ip_str or "").strip()
    pat_clean = str(pattern or "").strip()
    if not ip_clean or not pat_clean:
        return False
    if ip_clean == pat_clean:
        return True
    try:
        ip_obj = ipaddress.ip_address(ip_clean)
        if "/" in pat_clean:
            net = ipaddress.ip_network(pat_clean, strict=False)
            return ip_obj in net
        return ip_obj == ipaddress.ip_address(pat_clean)
    except ValueError:
        return False


class OrganizationalContextService:
    """Tenant-isolated, approval-governed organizational knowledge provider."""

    _REDIS_PREFIX = "ais32:org_ctx"
    _PROFILE_REDIS_PREFIX = "ais32:tenant_profile"
    _CACHE_TTL_SECONDS = 300
    _LOCAL_TENANT_CACHE_VERSIONS: Dict[str, int] = {}
    _LOCAL_APPROVED_CTX_CACHE: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}

    _AUTHORITATIVE_SOURCE_SYSTEMS = {
        "FORTISIEM_CMDB",
        "FORTISIEM_CMDB_DEVICE_INVENTORY",
        "FORTISIEM_DOMAIN_INCLUDE_RANGE",
        "SERVICENOW_CMDB",
        "VERIFIED_CMDB_SYNC",
        "VERIFIED_SCANNER_REGISTER",
        "VERIFIED_IDENTITY_PROVIDER",
        "VERIFIED_FIREWALL_EXPORT",
    }
    _EXPLICIT_DUAL_SIGNOFF_TYPES = {
        "AUTHORIZED_DATA_TRANSFER",
        "APPROVED_DATA_TRANSFER",
        "CUSTOMER_EXCEPTION",
        "APPROVED_CONFIG_CHANGE",
        "APPROVED_EXTERNAL_DESTINATION",
    }
    _INVALID_TENANTS = {
        "",
        "DEFAULT",
        "ALL",
        "GLOBAL",
        "AMBIGUOUS_OWNERSHIP",
        "UNKNOWN",
        "UNASSIGNED",
    }
    _PLACEHOLDER_EVIDENCE = {
        "n/a",
        "na",
        "none",
        "null",
        "nil",
        "tbd",
        "test",
        "ok",
        "yes",
        "approved",
        "-",
        ".",
    }

    @classmethod
    def _enforce_actor_tenant_access(
        cls,
        *,
        is_admin: bool,
        actor_customer: Optional[str],
        target_customer: Optional[str],
        action_label: str = "organizational context access",
    ) -> None:
        """Fail-closed tenant check for service-layer callers (FND-02 / FND-16)."""
        if is_admin:
            if actor_customer:
                act_u = str(actor_customer).strip().upper()
                if act_u not in cls._INVALID_TENANTS and str(actor_customer).strip() != str(target_customer or "").strip():
                    raise PermissionError(f"Cross-tenant {action_label} denied.")
            return
        act = str(actor_customer or "").strip()
        if not act or act.upper() in cls._INVALID_TENANTS:
            raise PermissionError(
                f"Tenant isolation boundary violation: non-admin account lacks an explicit single-tenant customer for {action_label}."
            )
        if act != str(target_customer or "").strip():
            raise PermissionError(f"Cross-tenant {action_label} denied.")

    @staticmethod
    def _build_signed_audit_log(
        *,
        username: str,
        action: str,
        resource_id: Optional[str],
        details: Dict[str, Any],
        user_id: Optional[str] = None,
    ) -> AuditLog:
        from app.services.audit_service import AuditService, compute_audit_signature

        now = utc_now()
        sig = compute_audit_signature(
            user_id=user_id,
            action=action,
            resource_type="ORGANIZATIONAL_CONTEXT",
            resource_id=resource_id,
            created_at=now,
            details=details,
        )
        return AuditLog(
            user_id=user_id,
            username=username,
            action=action,
            resource_type="ORGANIZATIONAL_CONTEXT",
            resource_id=resource_id,
            details=details,
            created_at=now,
            signature=sig,
            key_id=AuditService.KEY_ID,
        )

    @classmethod
    def evaluate_dual_signoff_requirement(
        cls,
        *,
        context_type: str,
        match_pattern: str = "",
        metadata_json: Optional[Dict[str, Any]] = None,
    ) -> Tuple[bool, Optional[str]]:
        """
        Backend risk-based maker-checker policy (FND-15 / Phase 1a Sec 6B).
        Clients can escalate dual-signoff via metadata, never disable policy-mandated dual-signoff.
        """
        ctype_u = str(context_type or "").upper().strip()
        meta = dict(metadata_json or {})
        pat = str(match_pattern or "").strip()
        if ctype_u in cls._EXPLICIT_DUAL_SIGNOFF_TYPES:
            return True, f"High-risk authorization type '{ctype_u}' mandates independent dual-signoff."
        if pat == "*":
            return True, "Wildcard match_pattern '*' mandates independent dual-signoff."
        if "/" in pat:
            try:
                net = ipaddress.ip_network(pat, strict=False)
                if (net.version == 4 and net.prefixlen <= 16) or (net.version == 6 and net.prefixlen <= 48):
                    return True, f"Broad network scope '{pat}' mandates independent dual-signoff."
            except ValueError:
                pass
        if meta.get("historical_applicability") is True:
            return True, "Retroactive historical applicability mandates independent dual-signoff."
        if str(meta.get("risk_tier") or "").upper().strip() in ("HIGH", "CRITICAL"):
            return True, "High-risk tier authorization mandates independent dual-signoff."
        if bool(meta.get("requires_dual_signoff")):
            return True, "Explicitly flagged dual-signoff requirement."
        return False, None

    @classmethod
    def _extract_provenance_input(
        cls,
        *,
        metadata_json: Optional[Dict[str, Any]],
        source_system: str = "",
        reason: str = "",
        evidence_type: Optional[str] = None,
        authoritative_source: Optional[str] = None,
        evidence_reference: Optional[str] = None,
    ) -> Dict[str, str]:
        meta = dict(metadata_json or {})
        ref = (
            str(evidence_reference or "").strip()
            or str(meta.get("evidence_reference") or "").strip()
            or str(meta.get("supporting_evidence") or "").strip()
            or str(meta.get("change_ticket") or "").strip()
            or str(reason or "").strip()
        )
        ev_type = (
            str(evidence_type or "").strip()
            or str(meta.get("evidence_type") or "").strip()
        )
        auth_src = (
            str(authoritative_source or "").strip()
            or str(meta.get("authoritative_source") or "").strip()
            or str(source_system or "").strip()
        )
        return {
            "evidence_reference": ref,
            "evidence_type": ev_type,
            "authoritative_source": auth_src,
        }

    @classmethod
    async def is_method_a_authoritative_verified(
        cls,
        db: AsyncSession,
        *,
        customer: str,
        context_type: str,
        match_pattern: str,
        metadata_json: Optional[Dict[str, Any]],
        source_system: str,
        reason: str = "",
        evidence_type: Optional[str] = None,
        authoritative_source: Optional[str] = None,
        evidence_reference: Optional[str] = None,
    ) -> Tuple[bool, Optional[str]]:
        """
        Method A (Authoritative Source Verification): validates evidence against trusted
        backend integration/CMDB/dependency state rather than accepting unverified strings.
        """
        meta = dict(metadata_json or {})
        prov = cls._extract_provenance_input(
            metadata_json=meta,
            source_system=source_system,
            reason=reason,
            evidence_type=evidence_type,
            authoritative_source=authoritative_source,
            evidence_reference=evidence_reference,
        )
        ref = prov["evidence_reference"]
        auth_src_u = prov["authoritative_source"].upper().strip()
        if not cls._has_valid_evidence({"supporting_evidence": ref}, reason=ref):
            return False, None

        # Method A only converts/inherits authoritative ACTIVITY PERMISSIONS (never raw CMDB/RuleDependency/inventory identity)
        req_auth_cls = cls.classify_authorization_classification(context_type, meta)
        pat_clean = str(match_pattern or "").strip()
        if req_auth_cls == "EXPLICIT_AUTHORIZATION":
            if not pat_clean:
                return False, None
            req_rules = {str(r).strip().lower() for r in (meta.get("allowed_rules") or []) if str(r).strip()}
            parent_rows = (
                await db.execute(
                    select(OrganizationalContextRecord).where(
                        OrganizationalContextRecord.customer == customer,
                        OrganizationalContextRecord.context_type == str(context_type or "").upper().strip(),
                        OrganizationalContextRecord.approval_status == "APPROVED",
                        OrganizationalContextRecord.verification_status == "VERIFIED",
                    )
                )
            ).scalars().all()
            now_naive = utc_now().replace(tzinfo=None)
            for pr in parent_rows:
                if pr.valid_until is not None:
                    vu = pr.valid_until.replace(tzinfo=None) if getattr(pr.valid_until, "tzinfo", None) else pr.valid_until
                    if vu <= now_naive:
                        continue
                ok_prov, _ = cls.has_verified_structured_provenance(pr)
                if not ok_prov:
                    continue
                pr_meta = dict(pr.metadata_json or {})
                pr_rules = {str(r).strip().lower() for r in (pr_meta.get("allowed_rules") or []) if str(r).strip()}
                if req_rules and pr_rules and not req_rules.issubset(pr_rules):
                    continue
                if req_rules and not pr_rules:
                    continue
                pr_pat = str(pr.match_pattern or "").strip()
                if pr_pat and (
                    pat_clean.lower() == pr_pat.lower()
                    or _ip_matches_pattern(pat_clean, pr_pat)
                ):
                    return True, f"Verified explicit authorization parent '{pr.id}'"
            return False, None

        # Non-authorizing VERIFIED_INVENTORY / CONFIGURED_TECHNICAL_PERMISSION may verify identity via RuleDependency/CMDB
        if pat_clean and auth_src_u in cls._AUTHORITATIVE_SOURCE_SYSTEMS | {"FORTISIEM_DEPENDENCY", "VERIFIED_CMDB_REGISTER"}:
            from app.models.rule_versioning import RuleDependency
            dep_rows = (
                await db.execute(
                    select(RuleDependency).where(
                        RuleDependency.organization_scope.in_([customer, "GLOBAL"]),
                        RuleDependency.membership_available.is_(True),
                    )
                )
            ).scalars().all()
            dep_group_target = str(meta.get("dependency_group_name") or "").strip().lower()
            for dep in dep_rows:
                if str(getattr(dep, "resolution_status", "") or "").upper() not in ("RESOLVED", "VERIFIED", "APPROVED"):
                    if str(getattr(dep, "approval_state", "") or "").upper() not in ("APPROVED", "VERIFIED", "CERTIFIED"):
                        continue
                members = [str(m).strip() for m in (getattr(dep, "members_json", None) or []) if str(m).strip()]
                gname = str(getattr(dep, "dependency_identifier", "") or "").strip().lower()
                if dep_group_target and gname == dep_group_target and (pat_clean in members or any(_ip_matches_pattern(pat_clean, m) for m in members)):
                    return True, f"Verified RuleDependency inventory '{dep.dependency_identifier}'"
                if any(pat_clean.lower() == m.lower() or _ip_matches_pattern(pat_clean, m) for m in members):
                    return True, f"Verified RuleDependency inventory '{dep.dependency_identifier}'"

            parent_rows = (
                await db.execute(
                    select(OrganizationalContextRecord).where(
                        OrganizationalContextRecord.customer == customer,
                        OrganizationalContextRecord.approval_status == "APPROVED",
                        OrganizationalContextRecord.verification_status == "VERIFIED",
                        OrganizationalContextRecord.source_system.in_(list(cls._AUTHORITATIVE_SOURCE_SYSTEMS)),
                    )
                )
            ).scalars().all()
            for pr in parent_rows:
                pr_pat = str(pr.match_pattern or "").strip()
                if pat_clean and pr_pat and (
                    pat_clean.lower() == pr_pat.lower()
                    or _ip_matches_pattern(pat_clean, pr_pat)
                    or _ip_matches_pattern(pr_pat, pat_clean)
                ):
                    return True, f"Verified authoritative CMDB inventory parent '{pr.id}'"

        return False, None

    @classmethod
    def has_verified_structured_provenance(
        cls,
        rec: OrganizationalContextRecord,
    ) -> Tuple[bool, Optional[str]]:
        """
        Checks whether an existing record carries trusted backend-verified structured provenance
        (Method A authoritative source or Method B authorized human attestation).
        Unverified legacy APPROVED records fail safely without silent DB deletion (Phase 1a Sec 5).
        """
        meta = dict(rec.metadata_json or {})
        auth_cls = cls.classify_authorization_classification(rec.context_type, meta)
        if auth_cls != "EXPLICIT_AUTHORIZATION":
            return True, None
        prov = meta.get("evidence_provenance")
        if not isinstance(prov, dict):
            return False, "Unverified legacy authorization lacks structured evidence_provenance — requires revalidation."
        ver_status = str(prov.get("verification_status") or "").upper().strip()
        ver_method = str(prov.get("verification_method") or "").upper().strip()
        ver_by = str(prov.get("verified_by") or prov.get("attested_by") or rec.approved_by or "").strip()
        ver_ts = str(prov.get("verification_timestamp") or "").strip()
        ev_ref = str(prov.get("evidence_reference") or "").strip()
        auth_src = str(prov.get("authoritative_source") or "").strip()
        ev_type = str(prov.get("evidence_type") or "").strip()
        prov_tenant = str(prov.get("tenant_ownership") or "").strip()
        if ver_status != "VERIFIED" or ver_method not in ("AUTHORITATIVE_SOURCE", "HUMAN_ATTESTATION"):
            return False, "Authorization provenance is not backend-verified via Method A or Method B."
        if not ver_by or not ver_ts or not auth_src or not ev_type:
            return False, "Incomplete structured provenance metadata (verified_by/timestamp/source/type)."
        if not cls._has_valid_evidence(meta, reason=ev_ref):
            return False, "Missing or placeholder provenance evidence reference."
        if prov_tenant and prov_tenant != str(rec.customer or "").strip():
            return False, "Cross-tenant provenance mismatch quarantined."
        return True, None

    @staticmethod
    def _stamp_verified_provenance(
        *,
        meta: Dict[str, Any],
        customer: str,
        context_type: str,
        match_pattern: str,
        actor_username: str,
        verification_method: str,
        evidence_type: str,
        authoritative_source: str,
        evidence_reference: str,
        valid_until: Optional[datetime],
        now_utc: datetime,
        method_a_detail: Optional[str] = None,
    ) -> Dict[str, Any]:
        updated = dict(meta or {})
        rule_scope = [str(x).strip() for x in (updated.get("allowed_rules") or []) if str(x).strip()]
        if not rule_scope and updated.get("rule_id"):
            rule_scope = [str(updated["rule_id"]).strip()]
        hist_ev_ref = str(updated.get("historical_evidence_reference") or "").strip()
        hist_verified_flag = bool(
            updated.get("historical_applicability") is True
            and updated.get("historical_period_verified") is True
            and len(hist_ev_ref) >= 3
            and hist_ev_ref.lower() not in {"n/a", "na", "none", "null", "nil", "tbd", "test", "ok", "yes", "approved", "-", "."}
        )
        prov_payload = {
            "evidence_type": evidence_type,
            "authoritative_source": authoritative_source,
            "evidence_reference": evidence_reference,
            "tenant_ownership": customer,
            "verification_method": verification_method,
            "verification_status": "VERIFIED",
            "verified_by": actor_username,
            "attested_by": actor_username if verification_method == "HUMAN_ATTESTATION" else None,
            "verification_timestamp": now_utc.isoformat(),
            "applicable_scope": {
                "entity": match_pattern,
                "context_type": context_type,
                "allowed_rules": rule_scope,
            },
            "evidence_valid_until": valid_until.isoformat() if valid_until else None,
            "historical_period_verified": hist_verified_flag,
            "historical_evidence_reference": hist_ev_ref if hist_verified_flag else None,
        }
        if method_a_detail:
            prov_payload["authoritative_verification_detail"] = method_a_detail
        updated["evidence_provenance"] = prov_payload
        updated["evidence_type"] = evidence_type
        updated["authoritative_source"] = authoritative_source
        updated["evidence_reference"] = evidence_reference
        updated["supporting_evidence"] = evidence_reference
        updated["verification_method"] = verification_method
        updated["verification_timestamp"] = now_utc.isoformat()
        updated["verified_by"] = actor_username
        return updated

    @classmethod
    def _has_valid_evidence(cls, metadata_json: Optional[Dict[str, Any]], reason: str = "") -> bool:
        meta = dict(metadata_json or {})
        candidates = [
            str(reason or "").strip(),
            str(meta.get("supporting_evidence") or "").strip(),
            str(meta.get("evidence_reference") or "").strip(),
            str(meta.get("change_ticket") or "").strip(),
        ]
        return any(len(ev) >= 3 and ev.lower() not in cls._PLACEHOLDER_EVIDENCE for ev in candidates)

    @classmethod
    async def _validate_approval_readiness_async(
        cls,
        db: AsyncSession,
        *,
        context_type: str,
        customer: str,
        match_pattern: str = "",
        source_system: str = "",
        metadata_json: Optional[Dict[str, Any]],
        reason: str = "",
        is_admin: bool = False,
        actor_username: str = "",
        attestation_confirmed: bool = False,
        evidence_type: Optional[str] = None,
        authoritative_source: Optional[str] = None,
        evidence_reference: Optional[str] = None,
    ) -> Tuple[str, Dict[str, str], Optional[str]]:
        """
        Enforces fail-closed tenant ownership and structured Method A / Method B
        evidence provenance for EXPLICIT_AUTHORIZATION approvals (FND-03 / Phase 1a Sec 4).
        A valid-looking ticket string alone without Method A backing or Method B attestation is rejected.
        Returns (verification_method, normalized_prov_input, method_a_detail).
        """
        meta = dict(metadata_json or {})
        cust_u = str(customer or "").strip().upper()
        if bool(meta.get("ownership_ambiguous")) or cust_u in cls._INVALID_TENANTS:
            raise ValueError(
                "Cannot approve organizational context record with ambiguous tenant ownership or unassigned customer; assign a verified single tenant first."
            )
        prov_in = cls._extract_provenance_input(
            metadata_json=meta,
            source_system=source_system,
            reason=reason,
            evidence_type=evidence_type,
            authoritative_source=authoritative_source,
            evidence_reference=evidence_reference,
        )
        auth_cls = cls.classify_authorization_classification(context_type, meta)
        if auth_cls != "EXPLICIT_AUTHORIZATION":
            ev_t = prov_in["evidence_type"] or "INVENTORY_OR_POLICY_METADATA"
            auth_s = prov_in["authoritative_source"] or source_system or "MANUAL_ADMIN"
            ev_r = prov_in["evidence_reference"] or reason or f"{context_type}:{match_pattern}"
            return "HUMAN_ATTESTATION", {"evidence_type": ev_t, "authoritative_source": auth_s, "evidence_reference": ev_r}, None

        ref = prov_in["evidence_reference"]
        if not cls._has_valid_evidence({"supporting_evidence": ref}, reason=ref):
            raise ValueError(
                "Approving EXPLICIT_AUTHORIZATION requires a non-placeholder authoritative supporting evidence reference (minimum 3 characters)."
            )

        # Method A: Automated trusted backend source verification
        m_a_ok, m_a_detail = await cls.is_method_a_authoritative_verified(
            db,
            customer=customer,
            context_type=context_type,
            match_pattern=match_pattern,
            metadata_json=meta,
            source_system=source_system,
            reason=reason,
            evidence_type=prov_in["evidence_type"],
            authoritative_source=prov_in["authoritative_source"],
            evidence_reference=ref,
        )
        if m_a_ok:
            ev_t = prov_in["evidence_type"] or "INTEGRATION_CMDB_RECORD"
            auth_s = prov_in["authoritative_source"] or source_system or "FORTISIEM_CMDB"
            return "AUTHORITATIVE_SOURCE", {"evidence_type": ev_t, "authoritative_source": auth_s, "evidence_reference": ref}, m_a_detail

        # Method B: Controlled authorized human attestation
        attested = bool(
            attestation_confirmed
            or meta.get("human_attestation_confirmed")
            or meta.get("attestation_confirmed")
        )
        if not attested or not is_admin or not str(actor_username or "").strip():
            raise ValueError(
                f"Unverified evidence reference '{ref}' cannot grant explicit authorization: "
                "requires either Method A trusted backend integration verification or Method B explicit authorized reviewer attestation."
            )
        ev_t = prov_in["evidence_type"] or "REVIEWED_AUTHORIZATION_EVIDENCE"
        auth_s = prov_in["authoritative_source"] or "SOC_ADMIN_ATTESTATION"
        if ev_t.lower() in cls._PLACEHOLDER_EVIDENCE or auth_s.lower() in cls._PLACEHOLDER_EVIDENCE:
            raise ValueError("Method B attestation requires non-placeholder evidence_type and authoritative_source.")
        return "HUMAN_ATTESTATION", {"evidence_type": ev_t, "authoritative_source": auth_s, "evidence_reference": ref}, None

    @classmethod
    def _validate_approval_readiness(
        cls,
        *,
        context_type: str,
        customer: str,
        metadata_json: Optional[Dict[str, Any]],
        reason: str = "",
    ) -> None:
        """Legacy synchronous readiness guard retained for internal callers."""
        meta = dict(metadata_json or {})
        cust_u = str(customer or "").strip().upper()
        if bool(meta.get("ownership_ambiguous")) or cust_u in cls._INVALID_TENANTS:
            raise ValueError(
                "Cannot approve organizational context record with ambiguous tenant ownership or unassigned customer; assign a verified single tenant first."
            )
        auth_cls = cls.classify_authorization_classification(context_type, meta)
        if auth_cls == "EXPLICIT_AUTHORIZATION" and not cls._has_valid_evidence(meta, reason=reason):
            raise ValueError(
                "Approving EXPLICIT_AUTHORIZATION requires authoritative supporting evidence (minimum 3 characters, non-placeholder) regardless of source_system."
            )

    @classmethod
    def _get_redis(cls):
        try:
            import redis  # type: ignore
            return redis.from_url(settings.REDIS_URL, decode_responses=True, socket_connect_timeout=1.0)
        except Exception:
            return None

    @classmethod
    def _db_cache_key(cls, db: Optional[AsyncSession]) -> str:
        if db is None:
            return "none"
        try:
            bind = db.get_bind()
            return f"{id(bind)}:{getattr(bind, 'url', '')}"
        except Exception:
            return str(id(db))

    @classmethod
    def get_tenant_cache_version(cls, customer: Optional[str]) -> int:
        cust = (customer or "DEFAULT").strip() or "DEFAULT"
        local_v = cls._LOCAL_TENANT_CACHE_VERSIONS.get(cust, 1)
        r = cls._get_redis()
        if r is not None:
            try:
                raw = r.get(f"{cls._REDIS_PREFIX}:{cust}:ver")
                if raw is not None:
                    r_ver = int(raw)
                    if r_ver > local_v:
                        cls._LOCAL_TENANT_CACHE_VERSIONS[cust] = r_ver
                        return r_ver
            except Exception:
                pass
        cls._LOCAL_TENANT_CACHE_VERSIONS.setdefault(cust, local_v)
        return local_v

    @classmethod
    def invalidate_tenant_cache(cls, customer: str) -> int:
        cust = (customer or "DEFAULT").strip() or "DEFAULT"
        new_ver = cls._LOCAL_TENANT_CACHE_VERSIONS.get(cust, 1) + 1
        cls._LOCAL_TENANT_CACHE_VERSIONS[cust] = new_ver
        for k in [k for k in cls._LOCAL_APPROVED_CTX_CACHE if k[1] == cust]:
            cls._LOCAL_APPROVED_CTX_CACHE.pop(k, None)
        r = cls._get_redis()
        if not r:
            return new_ver
        try:
            redis_ver = int(r.incr(f"{cls._REDIS_PREFIX}:{cust}:ver"))
            if redis_ver > new_ver:
                new_ver = redis_ver
                cls._LOCAL_TENANT_CACHE_VERSIONS[cust] = new_ver
            r.delete(f"{cls._REDIS_PREFIX}:{cust}:approved")
            r.delete(f"{cls._PROFILE_REDIS_PREFIX}:{cust}:latest")
        except Exception:
            pass
        return new_ver

    @staticmethod
    def _serialize_cached_record(rec: OrganizationalContextRecord) -> Dict[str, Any]:
        return {
            "id": rec.id,
            "customer": rec.customer,
            "context_type": rec.context_type,
            "context_value": rec.context_value,
            "match_pattern": rec.match_pattern,
            "source_system": rec.source_system,
            "verification_status": rec.verification_status,
            "approval_status": rec.approval_status,
            "approved_by": rec.approved_by,
            "approved_at": rec.approved_at.isoformat() if rec.approved_at else None,
            "created_at": rec.created_at.isoformat() if getattr(rec, "created_at", None) else None,
            "updated_at": rec.updated_at.isoformat() if getattr(rec, "updated_at", None) else None,
            "valid_from": rec.valid_from.isoformat() if rec.valid_from else None,
            "valid_until": rec.valid_until.isoformat() if rec.valid_until else None,
            "record_version": int(rec.record_version or 1),
            "metadata_json": dict(rec.metadata_json or {}),
        }

    @staticmethod
    def _deserialize_cached_record(data: Dict[str, Any]) -> Any:
        from types import SimpleNamespace

        def _parse_dt(val: Optional[str]) -> Optional[datetime]:
            if not val:
                return None
            try:
                return datetime.fromisoformat(str(val).replace("Z", "+00:00"))
            except Exception:
                return None

        return SimpleNamespace(
            id=data.get("id"),
            customer=data.get("customer"),
            context_type=data.get("context_type"),
            context_value=data.get("context_value"),
            match_pattern=data.get("match_pattern"),
            source_system=data.get("source_system"),
            verification_status=data.get("verification_status"),
            approval_status=data.get("approval_status"),
            approved_by=data.get("approved_by"),
            approved_at=_parse_dt(data.get("approved_at")),
            created_at=_parse_dt(data.get("created_at")),
            updated_at=_parse_dt(data.get("updated_at")),
            valid_from=_parse_dt(data.get("valid_from")),
            valid_until=_parse_dt(data.get("valid_until")),
            record_version=int(data.get("record_version") or 1),
            metadata_json=dict(data.get("metadata_json") or {}),
        )

    @classmethod
    async def _load_approved_records_cached(
        cls,
        db: AsyncSession,
        tenant: str,
    ) -> Tuple[List[Any], int, bool]:
        """
        Tenant-aware versioned read-through cache over PostgreSQL `OrganizationalContextRecord`.
        PostgreSQL remains the sole authoritative store; Redis/in-process caches are keyed strictly
        by `(db_identity, tenant, cache_version)` and invalidated on every tenant write.
        """
        ver = cls.get_tenant_cache_version(tenant)
        db_key = cls._db_cache_key(db)
        local_key = (db_key, tenant, ver)
        cached_list = cls._LOCAL_APPROVED_CTX_CACHE.get(local_key)
        if cached_list is not None:
            return [cls._deserialize_cached_record(x) for x in cached_list], ver, True

        r = cls._get_redis()
        redis_key = f"{cls._REDIS_PREFIX}:{tenant}:v{ver}:approved"
        # Only read from shared Redis when running against the configured non-ephemeral DB
        use_redis = r is not None and ":memory:" not in db_key
        if use_redis:
            try:
                raw_json = r.get(redis_key)
                if raw_json:
                    parsed = json.loads(raw_json)
                    if isinstance(parsed, list):
                        cls._LOCAL_APPROVED_CTX_CACHE[local_key] = parsed
                        return [cls._deserialize_cached_record(x) for x in parsed], ver, True
            except Exception:
                pass

        rows = (
            await db.execute(
                select(OrganizationalContextRecord).where(
                    OrganizationalContextRecord.customer == tenant,
                    OrganizationalContextRecord.approval_status == "APPROVED",
                    OrganizationalContextRecord.verification_status == "VERIFIED",
                )
            )
        ).scalars().all()
        serialized = [cls._serialize_cached_record(rec) for rec in rows]
        if len(cls._LOCAL_APPROVED_CTX_CACHE) > 256:
            cls._LOCAL_APPROVED_CTX_CACHE.clear()
        cls._LOCAL_APPROVED_CTX_CACHE[local_key] = serialized
        if use_redis:
            try:
                r.set(redis_key, json.dumps(serialized, sort_keys=True), ex=cls._CACHE_TTL_SECONDS)
            except Exception:
                pass
        return list(rows), ver, False

    @classmethod
    async def create_context_record(
        cls,
        db: AsyncSession,
        *,
        customer: str,
        context_type: str,
        context_value: str,
        match_pattern: str = "",
        description: str = "",
        source_system: str = "MANUAL_ADMIN",
        valid_from: Optional[datetime] = None,
        valid_until: Optional[datetime] = None,
        metadata_json: Optional[Dict[str, Any]] = None,
        created_by: str = "admin",
        auto_approve: bool = False,
        is_admin: bool = True,
        verification_status: Optional[str] = None,
        attestation_confirmed: bool = False,
        evidence_type: Optional[str] = None,
        authoritative_source: Optional[str] = None,
        evidence_reference: Optional[str] = None,
    ) -> OrganizationalContextRecord:
        ctype = str(context_type or "").upper().strip()
        if ctype not in ALL_SUPPORTED_CONTEXT_TYPES:
            raise ValueError(f"Unsupported organizational context_type '{context_type}'.")
        cval = str(context_value or "").strip()
        if not cval:
            raise ValueError("context_value must not be empty.")
        # Prevent importing analyst verdicts as organizational context
        src_u = str(source_system or "").upper().strip()
        if any(bad in src_u for bad in ("ANALYST_VERDICT", "GROUND_TRUTH", "HOLDOUT", "BENCHMARK_LABEL")):
            raise ValueError("Prohibited source_system: historical analyst verdicts cannot become organizational context.")

        cust = str(customer or "DEFAULT").strip() or "DEFAULT"
        pat = str(match_pattern or cval).strip()
        dhash = _compute_dedup_hash(cust, ctype, cval, pat)

        dup = (
            await db.execute(
                select(OrganizationalContextRecord).where(
                    OrganizationalContextRecord.customer == cust,
                    OrganizationalContextRecord.context_type == ctype,
                    OrganizationalContextRecord.dedup_hash == dhash,
                )
            )
        ).scalar_one_or_none()
        if dup:
            raise ValueError(
                f"Duplicate organizational context record already exists for tenant '{cust}' ({ctype}: '{cval}')."
            )

        now = utc_now()
        meta_clean = dict(metadata_json or {})
        # Never trust client-supplied provenance or verification status badges
        meta_clean.pop("evidence_provenance", None)
        meta_clean.pop("verification_status", None)
        meta_clean.pop("verified_by", None)
        meta_clean.pop("attested_by", None)
        meta_clean.pop("verification_timestamp", None)
        policy_dual, policy_dual_reason = cls.evaluate_dual_signoff_requirement(
            context_type=ctype,
            match_pattern=pat,
            metadata_json=meta_clean,
        )
        meta_clean["requires_dual_signoff"] = policy_dual
        if policy_dual_reason:
            meta_clean["dual_signoff_policy_reason"] = policy_dual_reason

        if auto_approve:
            if not is_admin:
                raise PermissionError("Only Administrators may auto-approve organizational context records.")
            if policy_dual and cls.classify_authorization_classification(ctype, meta_clean) == "EXPLICIT_AUTHORIZATION":
                raise PermissionError(
                    f"Separation of duties violation: {policy_dual_reason or 'Dual-signoff authorization'} Cannot auto_approve by creator."
                )
            v_method, prov_in, m_a_detail = await cls._validate_approval_readiness_async(
                db,
                context_type=ctype,
                customer=cust,
                match_pattern=pat,
                source_system=source_system,
                metadata_json=meta_clean,
                reason=str(meta_clean.get("verification_reason") or ""),
                is_admin=is_admin,
                actor_username=created_by,
                attestation_confirmed=bool(
                    attestation_confirmed
                    or meta_clean.get("human_attestation_confirmed")
                    or meta_clean.get("attestation_confirmed")
                ),
                evidence_type=evidence_type,
                authoritative_source=authoritative_source,
                evidence_reference=evidence_reference,
            )
            meta_clean = cls._stamp_verified_provenance(
                meta=meta_clean,
                customer=cust,
                context_type=ctype,
                match_pattern=pat,
                actor_username=created_by,
                verification_method=v_method,
                evidence_type=prov_in["evidence_type"],
                authoritative_source=prov_in["authoritative_source"],
                evidence_reference=prov_in["evidence_reference"],
                valid_until=valid_until,
                now_utc=now,
                method_a_detail=m_a_detail,
            )
            eff_ver_status = "VERIFIED"
        else:
            eff_ver_status = (
                "PROPOSED"
                if src_u == "AUTO_DISCOVERY_PROPOSAL" or str(verification_status or "").upper().strip() == "PROPOSED"
                else "PENDING_VERIFICATION"
            )
        rec = OrganizationalContextRecord(
            customer=cust,
            context_type=ctype,
            context_value=cval,
            match_pattern=pat,
            dedup_hash=dhash,
            description=str(description or "").strip(),
            source_system=str(source_system or "MANUAL_ADMIN").strip(),
            verification_status=eff_ver_status,
            approval_status="APPROVED" if auto_approve else "PENDING",
            approved_by=created_by if auto_approve else None,
            approved_at=now if auto_approve else None,
            valid_from=valid_from,
            valid_until=valid_until,
            record_version=1,
            metadata_json=meta_clean,
            created_by=created_by,
        )
        db.add(rec)
        await db.flush()
        db.add(
            cls._build_signed_audit_log(
                username=created_by,
                action="ORG_CONTEXT_CREATED",
                resource_id=rec.id,
                details={
                    "customer": cust,
                    "context_type": ctype,
                    "context_value": cval,
                    "match_pattern": pat,
                    "approval_status": rec.approval_status,
                    "verification_status": rec.verification_status,
                    "record_version": rec.record_version,
                },
            )
        )
        await db.commit()
        await db.refresh(rec)
        cls.invalidate_tenant_cache(cust)
        return rec

    @classmethod
    async def approve_or_revoke_record(
        cls,
        db: AsyncSession,
        *,
        record_id: str,
        action: str,
        actor_username: str,
        actor_customer: Optional[str] = None,
        is_admin: bool = False,
        reason: str = "",
        expected_record_version: Optional[int] = None,
        commit: bool = True,
        attestation_confirmed: bool = False,
        evidence_type: Optional[str] = None,
        authoritative_source: Optional[str] = None,
        evidence_reference: Optional[str] = None,
    ) -> OrganizationalContextRecord:
        wrote_mutation = False
        try:
            rec = (
                await db.execute(
                    select(OrganizationalContextRecord)
                    .where(OrganizationalContextRecord.id == record_id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            ).scalar_one_or_none()
            if not rec:
                raise ValueError(f"Organizational context record '{record_id}' not found.")
            if not is_admin:
                raise PermissionError("Only Administrators may approve or revoke organizational context records.")
            cls._enforce_actor_tenant_access(
                is_admin=is_admin,
                actor_customer=actor_customer,
                target_customer=rec.customer,
                action_label="organizational context modification",
            )
            initial_version = int(rec.record_version)
            if expected_record_version is not None and initial_version != int(expected_record_version):
                raise ValueError(
                    f"Concurrent modification conflict on record '{record_id}': expected version {expected_record_version}, found {rec.record_version}."
                )

            act = str(action or "").upper().strip()
            meta_cur = dict(rec.metadata_json or {})
            prev_snapshot = {
                "approval_status": rec.approval_status,
                "verification_status": rec.verification_status,
                "record_version": initial_version,
            }
            now_utc = utc_now()
            next_version = initial_version + 1
            next_approval = rec.approval_status
            next_verification = rec.verification_status
            next_approved_by = rec.approved_by
            next_approved_at = rec.approved_at

            if act == "APPROVE":
                if str(rec.approval_status or "").upper() in ("REVOKED", "REJECTED"):
                    raise ValueError(
                        f"Cannot directly approve a {rec.approval_status} record; create a new versioned record with fresh evidence."
                    )
                if rec.valid_until is not None:
                    vu_naive = rec.valid_until.replace(tzinfo=None) if getattr(rec.valid_until, "tzinfo", None) else rec.valid_until
                    now_naive = now_utc.replace(tzinfo=None) if getattr(now_utc, "tzinfo", None) else now_utc
                    if vu_naive <= now_naive:
                        raise ValueError("Cannot approve an already expired organizational context record.")
                policy_dual, policy_dual_reason = cls.evaluate_dual_signoff_requirement(
                    context_type=rec.context_type,
                    match_pattern=rec.match_pattern,
                    metadata_json=meta_cur,
                )
                if policy_dual:
                    meta_cur["requires_dual_signoff"] = True
                    if policy_dual_reason:
                        meta_cur["dual_signoff_policy_reason"] = policy_dual_reason
                if policy_dual and rec.created_by == actor_username:
                    raise PermissionError(
                        f"Separation of duties violation: {policy_dual_reason or 'creator cannot self-approve a dual-signoff authorization.'}"
                    )
                v_method, prov_in, m_a_detail = await cls._validate_approval_readiness_async(
                    db,
                    context_type=rec.context_type,
                    customer=rec.customer,
                    match_pattern=rec.match_pattern,
                    source_system=rec.source_system,
                    metadata_json=meta_cur,
                    reason=reason,
                    is_admin=is_admin,
                    actor_username=actor_username,
                    attestation_confirmed=attestation_confirmed,
                    evidence_type=evidence_type,
                    authoritative_source=authoritative_source,
                    evidence_reference=evidence_reference,
                )
                meta_cur = cls._stamp_verified_provenance(
                    meta=meta_cur,
                    customer=rec.customer,
                    context_type=rec.context_type,
                    match_pattern=rec.match_pattern,
                    actor_username=actor_username,
                    verification_method=v_method,
                    evidence_type=prov_in["evidence_type"],
                    authoritative_source=prov_in["authoritative_source"],
                    evidence_reference=prov_in["evidence_reference"],
                    valid_until=rec.valid_until,
                    now_utc=now_utc,
                    method_a_detail=m_a_detail,
                )
                next_approval = "APPROVED"
                next_verification = "VERIFIED"
                next_approved_by = actor_username
                next_approved_at = now_utc
            elif act in ("REJECT", "REVOKE"):
                next_approval = "REVOKED" if act == "REVOKE" else "REJECTED"
                next_verification = "REVOKED" if act == "REVOKE" else "REJECTED"
                next_approved_by = actor_username
                next_approved_at = now_utc
            elif act in ("UNKNOWN", "MARK_UNKNOWN"):
                next_approval = "UNKNOWN"
                next_verification = "UNKNOWN"
                next_approved_by = actor_username
                next_approved_at = now_utc
            elif act == "REQUEST_EVIDENCE":
                if not str(reason or "").strip():
                    raise ValueError("Specify what missing supporting evidence is required when requesting evidence.")
                next_approval = "PENDING"
                next_verification = "NEEDS_EVIDENCE"
                meta_cur["evidence_requested_by"] = actor_username
                meta_cur["evidence_requested_at"] = now_utc.isoformat()
                meta_cur["evidence_requested_reason"] = str(reason).strip()
            else:
                raise ValueError(f"Unsupported approval action '{action}'.")

            if reason:
                meta_cur["verification_reason"] = str(reason).strip()

            cas_res = await db.execute(
                sa_update(OrganizationalContextRecord)
                .where(
                    OrganizationalContextRecord.id == rec.id,
                    OrganizationalContextRecord.record_version == initial_version,
                )
                .values(
                    metadata_json=meta_cur,
                    approval_status=next_approval,
                    verification_status=next_verification,
                    approved_by=next_approved_by,
                    approved_at=next_approved_at,
                    record_version=next_version,
                    updated_at=now_utc,
                )
                .execution_options(synchronize_session=False)
            )
            if (cas_res.rowcount or 0) != 1:
                raise ValueError(
                    f"Concurrent modification conflict on record '{record_id}': record version changed concurrently from {initial_version}."
                )
            wrote_mutation = True

            db.add(
                cls._build_signed_audit_log(
                    username=actor_username,
                    action=f"ORG_CONTEXT_{act}",
                    resource_id=rec.id,
                    details={
                        "customer": rec.customer,
                        "context_type": rec.context_type,
                        "context_value": rec.context_value,
                        "record_version": next_version,
                        "reason": reason,
                        "before": prev_snapshot,
                        "after": {
                            "approval_status": next_approval,
                            "verification_status": next_verification,
                            "record_version": next_version,
                        },
                        "approval_status": next_approval,
                        "verification_status": next_verification,
                    },
                )
            )
            if commit:
                await db.commit()
                await db.refresh(rec)
                cls.invalidate_tenant_cache(rec.customer)
            else:
                await db.flush()
                await db.refresh(rec)
            return rec
        except Exception:
            if commit and wrote_mutation and db.in_transaction():
                await db.rollback()
            raise

    @classmethod
    async def update_record(
        cls,
        db: AsyncSession,
        *,
        record_id: str,
        actor_username: str,
        actor_customer: Optional[str] = None,
        is_admin: bool = False,
        match_pattern: Optional[str] = None,
        description: Optional[str] = None,
        source_system: Optional[str] = None,
        valid_from: Optional[datetime] = None,
        valid_until: Optional[datetime] = None,
        metadata_json: Optional[Dict[str, Any]] = None,
        clear_validity: bool = False,
    ) -> OrganizationalContextRecord:
        """
        Updates editable verification metadata (description, supporting_evidence, scope, validity).
        If an APPROVED record is modified, reverts status to PENDING/PROPOSED to require re-verification.
        """
        started_tx_here = not db.in_transaction()
        wrote_mutation = False
        try:
            rec = (
                await db.execute(
                    select(OrganizationalContextRecord)
                    .where(OrganizationalContextRecord.id == record_id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            ).scalar_one_or_none()
            if not rec:
                raise ValueError(f"Organizational context record '{record_id}' not found.")
            if not is_admin:
                raise PermissionError("Only Administrators may update organizational context records.")
            cls._enforce_actor_tenant_access(
                is_admin=is_admin,
                actor_customer=actor_customer,
                target_customer=rec.customer,
                action_label="organizational context modification",
            )
            initial_version = int(rec.record_version)

            if match_pattern is not None and match_pattern.strip():
                rec.match_pattern = match_pattern.strip()
                rec.dedup_hash = _compute_dedup_hash(rec.customer, rec.context_type, rec.context_value, rec.match_pattern)
            if description is not None:
                rec.description = description.strip()
            if source_system is not None and source_system.strip():
                src_u = source_system.upper().strip()
                if any(bad in src_u for bad in ("ANALYST_VERDICT", "GROUND_TRUTH", "HOLDOUT", "BENCHMARK_LABEL")):
                    raise ValueError("Prohibited source_system: historical analyst verdicts cannot become organizational context.")
                rec.source_system = source_system.strip()
            if clear_validity:
                rec.valid_from = None
                rec.valid_until = None
            else:
                if valid_from is not None:
                    rec.valid_from = valid_from
                if valid_until is not None:
                    rec.valid_until = valid_until
            if metadata_json is not None:
                merged_meta = dict(rec.metadata_json or {})
                clean_patch = dict(metadata_json)
                clean_patch.pop("evidence_provenance", None)
                clean_patch.pop("verification_status", None)
                clean_patch.pop("verified_by", None)
                clean_patch.pop("attested_by", None)
                clean_patch.pop("verification_timestamp", None)
                merged_meta.update(clean_patch)
                policy_dual, policy_dual_reason = cls.evaluate_dual_signoff_requirement(
                    context_type=rec.context_type,
                    match_pattern=rec.match_pattern,
                    metadata_json=merged_meta,
                )
                merged_meta["requires_dual_signoff"] = policy_dual
                if policy_dual_reason:
                    merged_meta["dual_signoff_policy_reason"] = policy_dual_reason
                rec.metadata_json = merged_meta

            if rec.approval_status == "APPROVED":
                rec.approval_status = "PENDING"
                rec.verification_status = "PROPOSED"
                rec.approved_by = None
                rec.approved_at = None
                rev_meta = dict(rec.metadata_json or {})
                if isinstance(rev_meta.get("evidence_provenance"), dict):
                    prov_copy = dict(rev_meta["evidence_provenance"])
                    prov_copy["verification_status"] = "REVALIDATION_REQUIRED"
                    rev_meta["evidence_provenance"] = prov_copy
                    rec.metadata_json = rev_meta
            next_version = initial_version + 1
            cas_upd = await db.execute(
                sa_update(OrganizationalContextRecord)
                .where(
                    OrganizationalContextRecord.id == rec.id,
                    OrganizationalContextRecord.record_version == initial_version,
                )
                .values(record_version=next_version)
                .execution_options(synchronize_session=False)
            )
            if (cas_upd.rowcount or 0) != 1:
                raise ValueError(
                    f"Concurrent modification conflict on record '{record_id}': version changed concurrently from {initial_version}."
                )
            wrote_mutation = True
            rec.record_version = next_version

            db.add(rec)
            db.add(
                cls._build_signed_audit_log(
                    username=actor_username,
                    action="ORG_CONTEXT_UPDATED",
                    resource_id=rec.id,
                    details={
                        "customer": rec.customer,
                        "context_type": rec.context_type,
                        "context_value": rec.context_value,
                        "match_pattern": rec.match_pattern,
                        "record_version": rec.record_version,
                        "approval_status": rec.approval_status,
                        "verification_status": rec.verification_status,
                    },
                )
            )
            await db.commit()
            await db.refresh(rec)
            cls.invalidate_tenant_cache(rec.customer)
            return rec
        except Exception:
            if started_tx_here and wrote_mutation and db.in_transaction():
                await db.rollback()
            raise

    @classmethod
    async def list_records(
        cls,
        db: AsyncSession,
        *,
        customer: Optional[str] = None,
        context_type: Optional[str] = None,
        only_approved: bool = False,
    ) -> List[OrganizationalContextRecord]:
        stmt = select(OrganizationalContextRecord).order_by(desc(OrganizationalContextRecord.updated_at))
        if customer:
            stmt = stmt.where(OrganizationalContextRecord.customer == customer)
        if context_type:
            stmt = stmt.where(OrganizationalContextRecord.context_type == context_type.upper().strip())
        if only_approved:
            stmt = stmt.where(
                OrganizationalContextRecord.approval_status == "APPROVED",
                OrganizationalContextRecord.verification_status == "VERIFIED",
            )
        return list((await db.execute(stmt)).scalars().all())

    @classmethod
    async def list_available_tenants(
        cls,
        db: AsyncSession,
        *,
        user_customer: Optional[str] = None,
        is_admin: bool = False,
    ) -> List[str]:
        """Returns distinct tenant identifiers visible to the current user without cross-tenant leakage."""
        if not is_admin:
            act = str(user_customer or "").strip()
            if not act or act.upper() in cls._INVALID_TENANTS:
                return []
            return [act]

        from app.models.incident import Incident
        from app.models.rule import Rule

        tenants: set[str] = set()
        ctx_customers = (
            await db.execute(select(OrganizationalContextRecord.customer).distinct())
        ).scalars().all()
        for c in ctx_customers:
            if c and str(c).strip():
                tenants.add(str(c).strip())

        inc_customers = (await db.execute(select(Incident.customer).distinct())).scalars().all()
        for c in inc_customers:
            if c and str(c).strip():
                tenants.add(str(c).strip())

        rule_scopes = (await db.execute(select(Rule.organization_scope).distinct())).scalars().all()
        for s in rule_scopes:
            val = str(s or "").strip()
            if val and val.upper() != "GLOBAL":
                tenants.add(val)

        if not tenants:
            tenants.add("DEFAULT")
        return sorted(tenants)

    @staticmethod
    def classify_epistemic_category(
        context_type: str,
        metadata_json: Optional[Dict[str, Any]] = None,
        source_system: Optional[str] = None,
    ) -> str:
        """
        Strict 4-tier epistemic classification:
        1. OBSERVED_ACTIVITY (telemetry-only observed activity — never authorizes)
        2. VERIFIED_INVENTORY (asset/subnet/zone/ownership facts — never authorizes)
        3. CONFIGURED_TECHNICAL_PERMISSION (firewall/security policy metadata — never implies business authorization)
        4. EXPLICIT_AUTHORIZATION (explicitly approved scanner/DNS/transfer/change/window/exception)
        """
        ctype_u = str(context_type or "").upper().strip()
        meta = metadata_json if isinstance(metadata_json, dict) else {}
        src_u = str(source_system or "").upper().strip()
        if ctype_u == "SECURITY_POLICY":
            return "CONFIGURED_TECHNICAL_PERMISSION"
        if ctype_u in (
            "INTERNAL_IP_RANGE", "ASSET_INVENTORY", "CRITICAL_ASSET",
            "SERVER_CLASSIFICATION", "NETWORK_ZONE", "DEVICE_OWNERSHIP", "ISP_TELECOM_INFRASTRUCTURE",
        ):
            return "VERIFIED_INVENTORY"
        if meta.get("epistemic_category") == "OBSERVED_ACTIVITY" or src_u == "OBSERVED_ACTIVITY_ONLY":
            return "OBSERVED_ACTIVITY"
        if meta.get("grants_authorization") is False and ctype_u not in _AUTH_ELIGIBLE_CONTEXT_TYPES:
            return "VERIFIED_INVENTORY"
        if ctype_u in _AUTH_ELIGIBLE_CONTEXT_TYPES or (
            ctype_u in ("SERVICE_ACCOUNT", "AUTOMATED_PROCESS")
            and bool(meta.get("allowed_rules") or meta.get("allowed_activities"))
        ):
            return "EXPLICIT_AUTHORIZATION"
        return "OBSERVED_ACTIVITY"

    @staticmethod
    def classify_authorization_classification(
        context_type: str,
        metadata_json: Optional[Dict[str, Any]] = None,
    ) -> str:
        """
        Maintains a strict distinction between:
        - VERIFIED_INVENTORY (asset/subnet/device ownership facts — never authorize activity)
        - DESCRIPTIVE_INTELLIGENCE (policies, threat context, identity metadata)
        - EXPLICIT_AUTHORIZATION (explicitly approved activity/tool/scanner/transfer authorization)
        """
        ctype_u = str(context_type or "").upper().strip()
        meta = metadata_json if isinstance(metadata_json, dict) else {}
        if ctype_u in (
            "INTERNAL_IP_RANGE", "ASSET_INVENTORY", "CRITICAL_ASSET",
            "SERVER_CLASSIFICATION", "NETWORK_ZONE", "DEVICE_OWNERSHIP", "ISP_TELECOM_INFRASTRUCTURE",
        ):
            return "VERIFIED_INVENTORY"
        if ctype_u in ("IDENTITY_INFO", "SECURITY_POLICY", "PROHIBITED_SOFTWARE", "THREAT_CONTEXT"):
            return "DESCRIPTIVE_INTELLIGENCE"
        if meta.get("grants_authorization") is False:
            return "VERIFIED_INVENTORY"
        if ctype_u in _AUTH_ELIGIBLE_CONTEXT_TYPES or (
            ctype_u in ("SERVICE_ACCOUNT", "AUTOMATED_PROCESS")
            and bool(meta.get("allowed_rules") or meta.get("allowed_activities"))
        ):
            return "EXPLICIT_AUTHORIZATION"
        return "DESCRIPTIVE_INTELLIGENCE"

    @classmethod
    async def resolve_relevant_context(
        cls,
        db: Optional[AsyncSession],
        *,
        customer: Optional[str],
        allowed_context_types: List[str],
        observed_entities: Dict[str, Any],
        incident_timestamp: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        Queries verified, approved, non-expired organizational context strictly scoped to `customer`
        (plus global 'DEFAULT' ONLY if customer itself is 'DEFAULT' — never cross-tenant).
        Fails closed on ambiguous or invalid tenant identifiers.
        Returns `context_status: "VERIFIED_MATCH"` or `"UNKNOWN"`.
        """
        from app.services.dependency_resolution_service import is_valid_tenant_scope

        raw_cust = str(customer or "").strip()
        if raw_cust:
            norm_scope, scope_ok = is_valid_tenant_scope(raw_cust)
            if not scope_ok or norm_scope.upper() in ("AMBIGUOUS_OWNERSHIP", "UNASSIGNED"):
                return {
                    "tenant": raw_cust,
                    "context_status": "AMBIGUOUS_TENANT_QUARANTINED",
                    "authorization_state": "UNKNOWN",
                    "matched_records": [],
                    "authorization_records": [],
                    "supporting_asset_records": [],
                    "authorizes_activity": False,
                    "summary": f"Ambiguous or invalid tenant scope '{raw_cust}'; quarantined from authorization use.",
                }
        tenant = raw_cust or "DEFAULT"
        now = incident_timestamp or utc_now()

        if db is None:
            return {
                "tenant": tenant,
                "context_status": "UNKNOWN",
                "matched_records": [],
                "authorizes_activity": False,
                "summary": "Organizational context store unavailable; context status is UNKNOWN.",
            }

        # Strict tenant isolation: only query exact tenant, verified & approved (never revoked/rejected/unverified)
        rows, cache_ver, cache_hit = await cls._load_approved_records_cached(db, tenant)

        # Filter by allowed types and temporal validity
        allowed_set = {t.upper().strip() for t in allowed_context_types}
        ips = [str(x).strip() for x in (observed_entities.get("ips") or []) if x]
        has_explicit_src_ips = "src_ips" in observed_entities
        has_explicit_dst_ips = "dst_ips" in observed_entities or "target_ips" in observed_entities
        src_ips = [str(x).strip() for x in (observed_entities.get("src_ips") or []) if x]
        target_ips = [str(x).strip() for x in (observed_entities.get("dst_ips") or observed_entities.get("target_ips") or []) if x]
        domains = [str(x).strip().lower() for x in (observed_entities.get("domains") or []) if x]
        hosts = [str(x).strip().lower() for x in (observed_entities.get("hosts") or []) if x]
        users = [str(x).strip().lower() for x in (observed_entities.get("users") or []) if x]
        processes = [str(x).strip().lower() for x in (observed_entities.get("processes") or []) if x]
        ports = [str(x).strip() for x in (observed_entities.get("ports") or []) if x]
        activities = [str(x).strip().lower() for x in (observed_entities.get("activities") or []) if x]
        rule_id = str(observed_entities.get("rule_id") or "").strip().lower()
        archetype = str(observed_entities.get("archetype") or "").strip().upper()

        matched: List[Dict[str, Any]] = []
        authorizes_activity = False

        def _naive_utc(dt_val: Optional[datetime]) -> Optional[datetime]:
            if dt_val is None:
                return None
            if getattr(dt_val, "tzinfo", None) is not None:
                from datetime import timezone as _tz
                return dt_val.astimezone(_tz.utc).replace(tzinfo=None)
            return dt_val

        now_cmp = _naive_utc(now)
        for rec in rows:
            if allowed_set and rec.context_type.upper() not in allowed_set:
                continue
            vf_cmp = _naive_utc(rec.valid_from)
            vu_cmp = _naive_utc(rec.valid_until)
            if vf_cmp and now_cmp and now_cmp < vf_cmp:
                continue
            if vu_cmp and now_cmp and now_cmp > vu_cmp:
                continue

            pat = (rec.match_pattern or rec.context_value or "").strip()
            pat_l = pat.lower()
            rec_meta = rec.metadata_json if isinstance(rec.metadata_json, dict) else {}

            # Enforce explicit entity or rule/scope binding (never allow unscoped wildcard authorization)
            has_explicit_scope = bool(
                rec_meta.get("allowed_rules")
                or rec_meta.get("rule_id")
                or rec_meta.get("allowed_hosts")
                or rec_meta.get("allowed_ips")
                or rec_meta.get("allowed_users")
                or rec_meta.get("allowed_targets")
                or rec_meta.get("allowed_activities")
            )

            ctype_u = str(rec.context_type or "").upper()
            # Directional IP pool selection when caller explicitly separates src_ips vs dst_ips
            if ctype_u in ("AUTHORIZED_SCANNER", "SECURITY_ASSESSMENT_SYSTEM") and has_explicit_src_ips:
                ip_match_pool = src_ips
            elif ctype_u in ("AUTHORIZED_DNS_SERVER", "APPROVED_EXTERNAL_DESTINATION", "AUTHORIZED_DATA_TRANSFER") and has_explicit_dst_ips:
                ip_match_pool = target_ips
            else:
                ip_match_pool = ips

            hit_reason = None
            if any(_ip_matches_pattern(ip, pat) for ip in ip_match_pool):
                hit_reason = f"IP match ({pat})"
            elif any(_match_domain(d, pat) for d in domains if pat_l and pat_l != "*"):
                hit_reason = f"Domain match ({pat})"
            elif any(_match_host(h, pat) for h in hosts if pat_l and pat_l != "*"):
                hit_reason = f"Host match ({pat})"
            elif any(u == pat_l for u in users if pat_l and pat_l != "*"):
                hit_reason = f"Identity/service account match ({pat})"
            elif any(_match_process_name(p, pat) for p in processes if pat_l and pat_l != "*"):
                hit_reason = f"Software/tool match ({pat})"
            elif rec.context_type in (
                "MAINTENANCE_WINDOW",
                "AUTHORIZED_TESTING_WINDOW",
                "CUSTOMER_EXCEPTION",
                "APPROVED_CONFIG_CHANGE",
                "SECURITY_POLICY",
            ):
                meta_rule = str(rec_meta.get("rule_id") or "").strip().lower()
                if meta_rule and rule_id and meta_rule == rule_id:
                    hit_reason = f"Active {rec.context_type} for rule {rule_id}"
                elif rule_id and pat_l == rule_id:
                    hit_reason = f"Active {rec.context_type} for rule {rule_id}"
                elif pat_l == "*" and has_explicit_scope:
                    hit_reason = f"Scoped {rec.context_type}"

            if hit_reason:
                in_scope, scope_msg = _scope_allows_incident(
                    rec_meta,
                    hosts=hosts,
                    users=users,
                    ips=ips,
                    ports=ports,
                    target_ips=target_ips,
                    rule_id=rule_id,
                    archetype=archetype,
                    activity_tokens=activities,
                    incident_timestamp_utc=now_cmp,
                )
                # Infrastructure / ownership / ISP / policy / prohibitive entries NEVER grant activity authorization!
                # Quarantine records with ambiguous ownership from granting authorization.
                # SERVICE_ACCOUNT & AUTOMATED_PROCESS grant authorization ONLY if explicitly scoped to allowed_rules/allowed_activities.
                requires_ticket = bool(rec_meta.get("requires_change_ticket"))
                ownership_ambiguous = bool(rec_meta.get("ownership_ambiguous")) or str(rec.customer or "").upper() in cls._INVALID_TENANTS
                service_acct_scoped = bool(
                    ctype_u in ("SERVICE_ACCOUNT", "AUTOMATED_PROCESS")
                    and (rec_meta.get("allowed_rules") or rec_meta.get("allowed_activities"))
                    and bool(rec_meta.get("grants_authorization", True))
                )
                is_auth_candidate = (
                    (ctype_u in _AUTH_ELIGIBLE_CONTEXT_TYPES or service_acct_scoped)
                    and ctype_u not in _NON_AUTHORIZING_INFRA_TYPES
                )
                # Conservative eligibility & structured provenance guard (Sec 5) + bounded-scope + historical applicability (Sec 6A)
                has_concrete_pat = bool(pat_l and pat_l != "*")
                has_bounded_scope = bool(has_explicit_scope or has_concrete_pat)
                legacy_evidence_ok, legacy_prov_msg = cls.has_verified_structured_provenance(rec)
                if not is_auth_candidate:
                    legacy_evidence_ok, legacy_prov_msg = True, None

                hist_applies = bool(rec_meta.get("historical_applicability", False))
                approval_eff_cmp = _naive_utc(rec.approved_at) or _naive_utc(getattr(rec, "created_at", None))
                hist_ok = True
                hist_reason: Optional[str] = None
                if (
                    is_auth_candidate
                    and incident_timestamp is not None
                    and approval_eff_cmp is not None
                    and now_cmp is not None
                    and now_cmp < approval_eff_cmp
                ):
                    prov_dict = rec_meta.get("evidence_provenance") if isinstance(rec_meta.get("evidence_provenance"), dict) else {}
                    hist_ev_ref = str(prov_dict.get("historical_evidence_reference") or "").strip()
                    hist_verified = bool(
                        prov_dict.get("historical_period_verified") is True
                        and cls._has_valid_evidence(rec_meta, reason=hist_ev_ref)
                        and len(hist_ev_ref) >= 3
                    )
                    if not (hist_applies and hist_verified):
                        hist_ok = False
                        hist_reason = "Historical applicability denied: backdated valid_from without verified historical period evidence cannot retroactively authorize earlier activity."

                grants_auth = (
                    is_auth_candidate
                    and in_scope
                    and has_bounded_scope
                    and legacy_evidence_ok
                    and hist_ok
                    and not requires_ticket
                    and not ownership_ambiguous
                )
                if grants_auth:
                    authorizes_activity = True

                # Organization-wide vs rule-specific applicability metadata (without entry duplication)
                rule_scope_list = [str(x).strip() for x in (rec_meta.get("allowed_rules") or []) if str(x).strip()]
                if not rule_scope_list and rec_meta.get("rule_id"):
                    rule_scope_list = [str(rec_meta["rule_id"]).strip()]
                applicability_scope = "RULE_SPECIFIC" if rule_scope_list else "TENANT_WIDE"
                auth_class = cls.classify_authorization_classification(rec.context_type, rec_meta)
                if is_auth_candidate and not legacy_evidence_ok:
                    auth_class = "UNVERIFIED_LEGACY_REVALIDATION_REQUIRED"
                prov_dict = rec_meta.get("evidence_provenance") if isinstance(rec_meta.get("evidence_provenance"), dict) else {}

                matched.append(
                    {
                        "id": rec.id,
                        "customer": rec.customer,
                        "context_type": rec.context_type,
                        "context_value": rec.context_value,
                        "source_system": rec.source_system,
                        "authoritative_evidence_source": prov_dict.get("authoritative_source") or rec_meta.get("authoritative_evidence_source") or rec.source_system,
                        "evidence_reference": prov_dict.get("evidence_reference") or rec_meta.get("evidence_reference") or rec_meta.get("supporting_evidence") or rec.source_system,
                        "evidence_type": prov_dict.get("evidence_type") or rec_meta.get("evidence_type"),
                        "verification_method": prov_dict.get("verification_method") or rec_meta.get("verification_method"),
                        "verified_by": prov_dict.get("verified_by") or rec_meta.get("verified_by") or rec.approved_by,
                        "approving_authority": rec_meta.get("approving_authority") or rec.approved_by,
                        "approval_owner": rec_meta.get("approval_owner") or rec_meta.get("approving_authority") or rec.approved_by,
                        "verification_status": rec.verification_status,
                        "approval_status": rec.approval_status,
                        "revocation_status": "REVOKED" if rec.approval_status == "REVOKED" else "ACTIVE",
                        "record_version": rec.record_version,
                        "applicability_scope": applicability_scope,
                        "applicable_rules": rule_scope_list,
                        "in_scope": in_scope,
                        "scope_limitation": (
                            scope_msg
                            or legacy_prov_msg
                            or hist_reason
                            or ("Ambiguous ownership quarantined" if ownership_ambiguous else ("Requires verified change ticket" if requires_ticket else None))
                        ),
                        "grants_authorization": grants_auth,
                        "authorization_classification": auth_class,
                        "historical_applicability": hist_applies,
                        "verification_timestamp": prov_dict.get("verification_timestamp") or (rec.approved_at.isoformat() if rec.approved_at else (rec.updated_at.isoformat() if rec.updated_at else None)),
                        "match_reason": hit_reason,
                        "effective_date": rec.valid_from.isoformat() if rec.valid_from else None,
                        "valid_until": rec.valid_until.isoformat() if rec.valid_until else None,
                    }
                )

        ctx_version_hash = hashlib.sha256(
            json.dumps(
                [
                    {
                        "id": r.id,
                        "v": r.record_version,
                        "st": r.approval_status,
                        "vu": r.valid_until.isoformat() if r.valid_until else None,
                    }
                    for r in rows
                ],
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()

        matched_auth = [r for r in matched if bool(r.get("grants_authorization"))]
        matched_prohibitive = [
            r for r in matched if str(r.get("context_type") or "").upper() in ("PROHIBITED_SOFTWARE", "THREAT_CONTEXT")
        ]
        matched_enrichment = [
            r for r in matched if not bool(r.get("grants_authorization")) and str(r.get("context_type") or "").upper() not in ("PROHIBITED_SOFTWARE", "THREAT_CONTEXT")
        ]
        auth_state = (
            "VERIFIED_AUTHORIZED"
            if authorizes_activity
            else ("VERIFIED_UNAUTHORIZED" if matched_prohibitive else "UNKNOWN")
        )

        applied_refs = [
            {
                "id": r.get("id"),
                "record_version": int(r.get("record_version") or 1),
                "context_type": r.get("context_type"),
                "authorization_classification": r.get("authorization_classification"),
                "grants_authorization": bool(r.get("grants_authorization")),
            }
            for r in matched
        ]

        if not matched:
            return {
                "tenant": tenant,
                "context_status": "UNKNOWN",
                "authorization_state": "UNKNOWN",
                "context_version_hash": ctx_version_hash,
                "cache_version": cache_ver,
                "cache_hit": cache_hit,
                "evaluated_at": now.isoformat() if hasattr(now, "isoformat") else str(now),
                "matched_records": [],
                "applied_intelligence_refs": [],
                "authorization_records": [],
                "supporting_asset_records": [],
                "authorizes_activity": False,
                "summary": f"No verified organizational context matched for tenant '{tenant}'; authorization context is UNKNOWN.",
            }

        return {
            "tenant": tenant,
            "context_status": "VERIFIED_MATCH",
            "authorization_state": auth_state,
            "context_version_hash": ctx_version_hash,
            "cache_version": cache_ver,
            "cache_hit": cache_hit,
            "evaluated_at": now.isoformat() if hasattr(now, "isoformat") else str(now),
            "matched_records": matched,
            "applied_intelligence_refs": applied_refs,
            "authorization_records": matched_auth,
            "supporting_asset_records": matched_enrichment,
            "authorizes_activity": authorizes_activity,
            "summary": f"Matched {len(matched)} verified organizational context record(s) for tenant '{tenant}' (authorization_state={auth_state}).",
        }

    @staticmethod
    def classify_authorization_state(
        org_context: Optional[Dict[str, Any]],
        *,
        authorization_material: bool = True,
    ) -> str:
        """
        Separates organizational authorization into clean non-biasing states:
        VERIFIED_AUTHORIZED | VERIFIED_UNAUTHORIZED | UNKNOWN | NOT_APPLICABLE.
        Asset inventory / internal IP matches without authorization grants never imply VERIFIED_UNAUTHORIZED.
        """
        if not authorization_material:
            return "NOT_APPLICABLE"
        ctx = org_context or {}
        if ctx.get("authorizes_activity"):
            return "VERIFIED_AUTHORIZED"
        explicit_state = str(ctx.get("authorization_state") or "").upper().strip()
        if explicit_state in ("VERIFIED_AUTHORIZED", "VERIFIED_UNAUTHORIZED"):
            return explicit_state
        matched = ctx.get("matched_records") or []
        if any(
            isinstance(r, dict)
            and str(r.get("context_type") or "").upper() in ("PROHIBITED_SOFTWARE", "THREAT_CONTEXT")
            for r in matched
        ):
            return "VERIFIED_UNAUTHORIZED"
        return "UNKNOWN"

    @classmethod
    async def import_context_records_bulk(
        cls,
        db: AsyncSession,
        *,
        records: List[Dict[str, Any]],
        actor_username: str,
        actor_customer: Optional[str] = None,
        is_admin: bool = False,
    ) -> Dict[str, Any]:
        """
        Bulk-imports organizational context records from verified CSV/JSON template rows.
        Records start PENDING unless auto_approve=True is requested by an Administrator.
        """
        created = 0
        skipped = 0
        errors: List[str] = []
        created_ids: List[str] = []
        for idx, row in enumerate(records, start=1):
            cust = str(row.get("customer") or actor_customer or "DEFAULT").strip() or "DEFAULT"
            if not is_admin:
                try:
                    cls._enforce_actor_tenant_access(
                        is_admin=False,
                        actor_customer=actor_customer,
                        target_customer=cust,
                        action_label="import",
                    )
                except PermissionError:
                    errors.append(f"Row {idx}: cross-tenant import denied for '{cust}'")
                    continue
            auto_app = bool(row.get("auto_approve")) and is_admin
            try:
                rec = await cls.create_context_record(
                    db,
                    customer=cust,
                    context_type=str(row.get("context_type") or row.get("category") or ""),
                    context_value=str(row.get("context_value") or row.get("subject") or ""),
                    match_pattern=str(row.get("match_pattern") or row.get("scope") or row.get("context_value") or ""),
                    description=str(row.get("description") or row.get("verified_fact") or ""),
                    source_system=str(row.get("source_system") or row.get("source") or "IMPORT_TEMPLATE"),
                    valid_from=row.get("valid_from"),
                    valid_until=row.get("valid_until"),
                    metadata_json=dict(row.get("metadata_json") or {}),
                    created_by=actor_username,
                    auto_approve=auto_app,
                    is_admin=is_admin,
                    attestation_confirmed=bool(row.get("attestation_confirmed")),
                    evidence_type=row.get("evidence_type"),
                    authoritative_source=row.get("authoritative_source"),
                    evidence_reference=row.get("evidence_reference"),
                )
                created += 1
                created_ids.append(rec.id)
            except (ValueError, PermissionError) as ve:
                if "Duplicate" in str(ve):
                    skipped += 1
                else:
                    errors.append(f"Row {idx}: {ve}")
        return {
            "created_count": created,
            "skipped_duplicates": skipped,
            "error_count": len(errors),
            "created_ids": created_ids,
            "errors": errors,
        }

    @classmethod
    async def discover_proposed_context_for_cohort(
        cls,
        db: AsyncSession,
        *,
        cohort_key: str = "AIS_4_1_DEV20",
        cmdb_devices: Optional[List[Dict[str, Any]]] = None,
        domain_records: Optional[List[Dict[str, Any]]] = None,
        created_by: str = "system_discovery",
        persist: bool = True,
    ) -> Dict[str, Any]:
        """
        Automatically discovers candidate organizational context from verified existing
        incident telemetry and FortiSIEM CMDB sources for a cohort's tenants (`Demo-SOC`, `GDC_NOC`).

        Security & Epistemic Invariants:
        - Proposals are created strictly as `approval_status="PENDING"`, `verification_status="PROPOSED"`.
        - Discovered assets/subnets are NEVER auto-approved or treated as authorized.
        - Authorizations (DNS servers, scanners, external destinations, change tickets, policy exceptions)
          cannot be inferred from logs/CMDB alone and are surfaced as manual input requirements.
        """
        from sqlalchemy.orm import selectinload
        from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
        from app.models.incident import Incident

        cohort = (
            await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == cohort_key))
        ).scalar_one_or_none()
        if not cohort:
            raise ValueError(f"Cohort '{cohort_key}' not found.")

        items = (
            await db.execute(
                select(BenchmarkCohortItem)
                .where(BenchmarkCohortItem.cohort_id == cohort.id)
                .options(selectinload(BenchmarkCohortItem.incident).selectinload(Incident.events))
            )
        ).scalars().all()

        def _is_rfc1918(ip_str: str) -> bool:
            try:
                ip_obj = ipaddress.ip_address(ip_str.strip())
                return ip_obj.version == 4 and ip_obj.is_private and not ip_obj.is_loopback and not ip_obj.is_link_local
            except ValueError:
                return False

        # Aggregate verified observed inventory, LAN subnets, and manual authorization requirements strictly per tenant
        assets_by_key: Dict[Tuple[str, str], Dict[str, Any]] = {}
        lan_nets_by_key: Dict[Tuple[str, str], Dict[str, Any]] = {}
        manual_candidates: Dict[Tuple[str, str], Dict[str, Any]] = {}

        def _add_manual_candidate(cust_val: str, ctype_val: str, fid_val: str, rule_val: str, entity: str = "") -> None:
            bucket = manual_candidates.setdefault(
                (cust_val, ctype_val),
                {"customer": cust_val, "context_type": ctype_val, "incidents": set(), "rules": set(), "observed_candidates": set(), "entity_incidents": {}},
            )
            bucket["incidents"].add(fid_val)
            if rule_val:
                bucket["rules"].add(rule_val)
            if entity:
                bucket["observed_candidates"].add(entity)
                bucket["entity_incidents"].setdefault(entity, set()).add(fid_val)

        cohort_customers: set = set()
        policies_seen: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for it in items:
            cust = str(it.customer or "DEFAULT").strip() or "DEFAULT"
            cohort_customers.add(cust)
            fid = str(it.fortisiem_incident_id)
            rule_u = str(it.rule_id or "").upper()
            inc = it.incident
            if not inc:
                continue

            rep_ip_raw = str(inc.reporting_device or "").strip()
            for rep_tok in re.split(r"[,;\s]+", rep_ip_raw):
                rep_ip = re.sub(r"^HOST-", "", rep_tok.strip(), flags=re.IGNORECASE)
                if rep_ip:
                    ak = (cust, rep_ip)
                    rec_a = assets_by_key.setdefault(
                        ak,
                        {"customer": cust, "ip": rep_ip, "devnames": set(), "devids": set(), "roles": set(), "boundaries": set(), "incidents": set(), "sources": set()},
                    )
                    rec_a["incidents"].add(fid)
                    rec_a["sources"].add("VERIFIED_INCIDENT_TELEMETRY")

            for ev in (inc.events or []):
                attrs = ev.attributes if isinstance(ev.attributes, dict) else {}
                raw_txt = str(getattr(ev, "raw_log", "") or "")
                def _raw_kv(key: str) -> str:
                    m = re.search(rf'\b{key}=(?:"([^"]+)"|([^\s"]+))', raw_txt, re.IGNORECASE)
                    return str(m.group(1) or m.group(2) or "").strip() if m else ""

                devname = str(attrs.get("devname") or attrs.get("incidentRptDevName") or _raw_kv("devname") or "").strip()
                devid = str(attrs.get("devid") or _raw_kv("devid") or "").strip()
                rept_ip_raw = str(attrs.get("reptDevIpAddr") or rep_ip_raw or "").strip()
                for rep_tok in re.split(r"[,;\s]+", rept_ip_raw):
                    rept_ip = re.sub(r"^HOST-", "", rep_tok.strip(), flags=re.IGNORECASE)
                    if rept_ip:
                        ak = (cust, rept_ip)
                        rec_a = assets_by_key.setdefault(
                            ak,
                            {"customer": cust, "ip": rept_ip, "devnames": set(), "devids": set(), "roles": set(), "boundaries": set(), "incidents": set(), "sources": set()},
                        )
                        if devname:
                            rec_a["devnames"].add(devname)
                        if devid:
                            rec_a["devids"].add(devid)
                        if devid.upper().startswith("FG") or "fw" in devname.lower() or "fortigate" in devname.lower():
                            rec_a["roles"].add("FIREWALL")
                        elif "collector" in devname.lower() or "worker" in devname.lower() or "supervisor" in devname.lower():
                            rec_a["roles"].add("SIEM_COLLECTOR")
                        rec_a["incidents"].add(fid)
                        rec_a["sources"].add("VERIFIED_EVENT_ATTRIBUTES")

                src_ip = str(attrs.get("srcIpAddr") or attrs.get("srcip") or _raw_kv("srcip") or inc.source_ip or "").strip()
                dst_ip = str(attrs.get("destIpAddr") or attrs.get("dstip") or _raw_kv("dstip") or "").strip()
                src_role = str(attrs.get("srcintfrole") or _raw_kv("srcintfrole") or "").lower().strip()
                dst_role = str(attrs.get("dstintfrole") or _raw_kv("dstintfrole") or "").lower().strip()
                dst_port = str(attrs.get("destIpPort") or attrs.get("dstport") or _raw_kv("dstport") or "").strip()
                policy_id = str(attrs.get("policyid") or _raw_kv("policyid") or "").strip()
                fw_action = str(attrs.get("fwAction") or attrs.get("action") or _raw_kv("action") or "").lower().strip()

                if src_role == "lan" and src_ip and _is_rfc1918(src_ip):
                    cidr = str(ipaddress.ip_network(f"{src_ip}/24", strict=False))
                    nk = (cust, cidr)
                    nrec = lan_nets_by_key.setdefault(
                        nk,
                        {"customer": cust, "cidr": cidr, "sample_ips": set(), "boundaries": set(), "incidents": set(), "sources": set()},
                    )
                    nrec["sample_ips"].add(src_ip)
                    nrec["boundaries"].add("LAN")
                    nrec["incidents"].add(fid)
                    nrec["sources"].add("FIREWALL_LAN_INTERFACE_TELEMETRY")
                if dst_role == "lan" and dst_ip and _is_rfc1918(dst_ip):
                    cidr = str(ipaddress.ip_network(f"{dst_ip}/24", strict=False))
                    nk = (cust, cidr)
                    nrec = lan_nets_by_key.setdefault(
                        nk,
                        {"customer": cust, "cidr": cidr, "sample_ips": set(), "boundaries": set(), "incidents": set(), "sources": set()},
                    )
                    nrec["sample_ips"].add(dst_ip)
                    nrec["boundaries"].add("LAN")
                    nrec["incidents"].add(fid)
                    nrec["sources"].add("FIREWALL_LAN_INTERFACE_TELEMETRY")

                if policy_id and policy_id.isdigit() and policy_id != "0":
                    pk = (cust, f"policy:{policy_id}:{fw_action or 'unknown'}")
                    prec = policies_seen.setdefault(
                        pk,
                        {"customer": cust, "policy_id": policy_id, "action": fw_action or "unknown", "rules": set(), "incidents": set(), "ports": set()},
                    )
                    if it.rule_id:
                        prec["rules"].add(str(it.rule_id).strip())
                    prec["incidents"].add(fid)
                    if dst_port:
                        prec["ports"].add(dst_port)

                # Collect tenant-isolated observed candidates for manual authorization questions (never auto-approved or cross-tenant)
                rule_raw = str(it.rule_id or "").strip()
                if "DNS" in rule_u:
                    _add_manual_candidate(cust, "AUTHORIZED_DNS_SERVER", fid, rule_raw, src_ip)
                if "SCAN" in rule_u:
                    _add_manual_candidate(cust, "AUTHORIZED_SCANNER", fid, rule_raw, src_ip)
                if "OUTBOUND_XFER" in rule_u or "LARGE_OUTBOUND" in rule_u:
                    _add_manual_candidate(cust, "APPROVED_EXTERNAL_DESTINATION", fid, rule_raw, dst_ip)
                    _add_manual_candidate(cust, "AUTHORIZED_DATA_TRANSFER", fid, rule_raw, dst_ip)
                if "CONFIG_CHANGE" in rule_u:
                    usr = str(attrs.get("user") or "").strip()
                    _add_manual_candidate(cust, "APPROVED_CONFIG_CHANGE", fid, rule_raw, usr)
                    _add_manual_candidate(cust, "MAINTENANCE_WINDOW", fid, rule_raw)
                if "VPN" in rule_u:
                    _add_manual_candidate(cust, "MAINTENANCE_WINDOW", fid, rule_raw)
                    _add_manual_candidate(cust, "CUSTOMER_EXCEPTION", fid, rule_raw)
                if "DENY" in rule_u or "DENIED" in rule_u:
                    _add_manual_candidate(cust, "SECURITY_POLICY", fid, rule_raw)
                if "CLEARTEXT" in rule_u:
                    _add_manual_candidate(cust, "SECURITY_POLICY", fid, rule_raw, dst_port)

        # Incorporate FortiSIEM CMDB devices & Domain includeRanges (strictly matching explicit org; quarantine ambiguous/unowned)
        ambiguous_cmdb_devices: List[Dict[str, Any]] = []
        ambiguous_ips: set = set()
        for dev in (cmdb_devices or []):
            ip = str(dev.get("ip") or "").strip()
            org = str(dev.get("organization") or "").strip()
            if not ip:
                continue
            if org and org in cohort_customers:
                ak = (org, ip)
                rec_a = assets_by_key.setdefault(
                    ak,
                    {"customer": org, "ip": ip, "devnames": set(), "devids": set(), "roles": set(), "boundaries": set(), "incidents": set(), "sources": set(), "ownership_ambiguous": False},
                )
                if dev.get("name"):
                    rec_a["devnames"].add(str(dev["name"]))
                if dev.get("device_type"):
                    rec_a["roles"].add(str(dev["device_type"]))
                rec_a["sources"].add("FORTISIEM_CMDB_DEVICE_INVENTORY")
            elif org in ("", "GLOBAL", "DEFAULT", "UNKNOWN"):
                ambiguous_ips.add(ip)
                ambiguous_cmdb_devices.append({"ip": ip, "name": dev.get("name"), "raw_organization": org or "<UNSPECIFIED>"})

        # Detect cross-tenant entity collisions across existing DB records + current discovery
        existing_db_rows = (await db.execute(select(OrganizationalContextRecord))).scalars().all()
        pattern_tenants: Dict[str, set] = {}
        for er in existing_db_rows:
            ep = str(er.match_pattern or "").strip()
            if ep:
                pattern_tenants.setdefault(ep, set()).add(er.customer)
        for (c_k, ip_k) in assets_by_key.keys():
            pattern_tenants.setdefault(ip_k, set()).add(c_k)

        for dom in (domain_records or []):
            dname = str(dom.get("name") or "").strip()
            inc_r = str(dom.get("include_range") or "").strip()
            if dname in cohort_customers and inc_r:
                for token in re.split(r"[,;\s]+", inc_r):
                    tok = token.strip()
                    if tok:
                        nk = (dname, tok)
                        nrec = lan_nets_by_key.setdefault(
                            nk,
                            {"customer": dname, "cidr": tok, "sample_ips": set(), "boundaries": set(), "incidents": set(), "sources": set()},
                        )
                        nrec["sources"].add("FORTISIEM_DOMAIN_INCLUDE_RANGE")

        proposals: List[Dict[str, Any]] = []
        for (cust, ip), a in sorted(assets_by_key.items()):
            dnames = sorted(a["devnames"])
            dname_lbl = ", ".join(dnames) if dnames else f"Reporting Device {ip}"
            cross_tenants = sorted(t for t in pattern_tenants.get(ip, set()) if t != cust)
            conflicts: List[str] = []
            if ip in ambiguous_ips:
                conflicts.append("CMDB_GLOBAL_UNASSIGNED_OWNERSHIP")
            if cross_tenants:
                conflicts.append(f"MULTI_TENANT_COLLISION:{','.join(cross_tenants)}")
            proposals.append({
                "customer": cust,
                "context_type": "ASSET_INVENTORY",
                "epistemic_category": "VERIFIED_INVENTORY",
                "context_value": f"{dname_lbl} ({ip})",
                "match_pattern": ip,
                "description": (
                    f"Proposed observed device/firewall inventory ({dname_lbl}) from verified telemetry/CMDB "
                    f"for incidents {sorted(a['incidents']) or ['CMDB']}. Requires human verification; does not authorize traffic."
                ),
                "source_system": "+".join(sorted(a["sources"])),
                "source_reliability": "HIGH" if "FORTISIEM_CMDB_DEVICE_INVENTORY" in a["sources"] else "MEDIUM",
                "verification_status": "PROPOSED",
                "approval_status": "PENDING",
                "approval_eligibility": "QUARANTINED_AMBIGUOUS_TENANT" if conflicts else "NON_AUTHORIZING_INVENTORY",
                "conflict_flags": conflicts,
                "metadata_json": {
                    "auto_discovered": True,
                    "requires_human_verification": True,
                    "grants_authorization": False,
                    "epistemic_category": "VERIFIED_INVENTORY",
                    "source_reliability": "HIGH" if "FORTISIEM_CMDB_DEVICE_INVENTORY" in a["sources"] else "MEDIUM",
                    "provenance_sources": sorted(a["sources"]),
                    "observed_incident_ids": sorted(a["incidents"]),
                    "device_names": dnames,
                    "device_ids": sorted(a["devids"]),
                    "asset_roles": sorted(a.get("roles") or []),
                    "conflict_flags": conflicts,
                    "ownership_ambiguous": bool(ip in ambiguous_ips),
                },
            })

        for (cust, cidr), n in sorted(lan_nets_by_key.items()):
            proposals.append({
                "customer": cust,
                "context_type": "INTERNAL_IP_RANGE",
                "epistemic_category": "VERIFIED_INVENTORY",
                "context_value": f"Observed LAN Subnet {cidr}",
                "match_pattern": cidr,
                "description": (
                    f"Proposed RFC1918 LAN subnet {cidr} observed on srcintfrole/dstintfrole=lan "
                    f"(sample hosts: {', '.join(sorted(n['sample_ips'])[:5]) or 'N/A'}; incidents: {', '.join(sorted(n['incidents']))}). "
                    f"Requires human verification of actual subnet mask; does not authorize activity."
                ),
                "source_system": "+".join(sorted(n["sources"])),
                "source_reliability": "HIGH" if "FORTISIEM_DOMAIN_INCLUDE_RANGE" in n["sources"] else "MEDIUM",
                "verification_status": "PROPOSED",
                "approval_status": "PENDING",
                "approval_eligibility": "NON_AUTHORIZING_INVENTORY",
                "conflict_flags": [],
                "metadata_json": {
                    "auto_discovered": True,
                    "requires_human_verification": True,
                    "grants_authorization": False,
                    "epistemic_category": "VERIFIED_INVENTORY",
                    "source_reliability": "HIGH" if "FORTISIEM_DOMAIN_INCLUDE_RANGE" in n["sources"] else "MEDIUM",
                    "provenance_sources": sorted(n["sources"]),
                    "observed_incident_ids": sorted(n["incidents"]),
                    "sample_lan_ips": sorted(n["sample_ips"]),
                    "network_boundaries": sorted(n.get("boundaries") or []),
                },
            })

        for (cust, pkey), pol in sorted(policies_seen.items()):
            pid = pol["policy_id"]
            act = pol["action"]
            proposals.append({
                "customer": cust,
                "context_type": "SECURITY_POLICY",
                "epistemic_category": "CONFIGURED_TECHNICAL_PERMISSION",
                "context_value": f"Observed Firewall Policy #{pid} ({act})",
                "match_pattern": f"policyid:{pid}",
                "description": (
                    f"Configured firewall policy #{pid} (action={act}, ports={','.join(sorted(pol['ports'])[:8]) or 'any'}) "
                    f"observed in telemetry for incidents {', '.join(sorted(pol['incidents'])[:10])}. "
                    f"Configured technical permission only — does NOT imply business authorization."
                ),
                "source_system": "VERIFIED_EVENT_ATTRIBUTES",
                "source_reliability": "MEDIUM",
                "verification_status": "PROPOSED",
                "approval_status": "PENDING",
                "approval_eligibility": "TECHNICAL_PERMISSION_ONLY",
                "conflict_flags": [],
                "metadata_json": {
                    "auto_discovered": True,
                    "requires_human_verification": True,
                    "grants_authorization": False,
                    "epistemic_category": "CONFIGURED_TECHNICAL_PERMISSION",
                    "source_reliability": "MEDIUM",
                    "provenance_sources": ["VERIFIED_EVENT_ATTRIBUTES"],
                    "policy_id": pid,
                    "firewall_action": act,
                    "observed_ports": sorted(pol["ports"])[:15],
                    "observed_incident_ids": sorted(pol["incidents"]),
                    "affected_rules": sorted(pol["rules"]),
                },
            })

        created_records: List[Dict[str, Any]] = []
        skipped_duplicates = 0
        errors: List[str] = []
        if persist:
            for prop in proposals:
                try:
                    rec = await cls.create_context_record(
                        db,
                        customer=prop["customer"],
                        context_type=prop["context_type"],
                        context_value=prop["context_value"],
                        match_pattern=prop["match_pattern"],
                        description=prop["description"],
                        source_system=prop["source_system"],
                        metadata_json=prop["metadata_json"],
                        created_by=created_by,
                        auto_approve=False,
                        verification_status="PROPOSED",
                    )
                    created_records.append({
                        "id": rec.id,
                        "customer": rec.customer,
                        "context_type": rec.context_type,
                        "context_value": rec.context_value,
                        "match_pattern": rec.match_pattern,
                        "verification_status": rec.verification_status,
                        "approval_status": rec.approval_status,
                        "source_system": rec.source_system,
                    })
                except ValueError as ve:
                    if "Duplicate" in str(ve):
                        skipped_duplicates += 1
                    else:
                        errors.append(str(ve))

        missing_manual = []
        for (cust_k, ctype_k), info in sorted(manual_candidates.items()):
            if info["incidents"]:
                ep_cat = cls.classify_epistemic_category(ctype_k)
                missing_manual.append({
                    "customer": cust_k,
                    "context_type": ctype_k,
                    "epistemic_category": ep_cat,
                    "customers": [cust_k],
                    "needed_for_incidents": sorted(info["incidents"]),
                    "affected_rules": sorted(info["rules"]),
                    "observed_candidates_requiring_human_confirmation": sorted(info["observed_candidates"])[:15],
                    "entity_incidents": {
                        k: sorted(v) for k, v in (info.get("entity_incidents") or {}).items()
                    },
                    "auto_discovery_possible": False,
                    "approval_eligibility": "ELIGIBLE_WITH_EVIDENCE" if info["observed_candidates"] else "NEEDS_EVIDENCE",
                    "source_reliability": "OBSERVED_ACTIVITY_ONLY",
                })

        return {
            "cohort_key": cohort_key,
            "customers": sorted(cohort_customers),
            "proposed_count": len(proposals),
            "persisted_new_count": len(created_records),
            "skipped_duplicates": skipped_duplicates,
            "proposals": proposals,
            "created_records": created_records,
            "ambiguous_ownership_quarantined": ambiguous_cmdb_devices,
            "missing_manual_context_required": missing_manual,
            "errors": errors,
        }

    @classmethod
    async def get_record_audit_history(
        cls,
        db: AsyncSession,
        *,
        record_id: str,
        actor_customer: Optional[str] = None,
        is_admin: bool = False,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """Returns immutable AuditLog trail for an OrganizationalContextRecord with fail-closed tenant isolation (FND-16)."""
        rec = (
            await db.execute(
                select(OrganizationalContextRecord).where(OrganizationalContextRecord.id == record_id)
            )
        ).scalar_one_or_none()
        if not rec:
            raise ValueError(f"Organizational context record '{record_id}' not found.")
        cls._enforce_actor_tenant_access(
            is_admin=is_admin,
            actor_customer=actor_customer,
            target_customer=rec.customer,
            action_label="audit history access",
        )
        rows = (
            await db.execute(
                select(AuditLog)
                .where(
                    AuditLog.resource_type == "ORGANIZATIONAL_CONTEXT",
                    AuditLog.resource_id == record_id,
                )
                .order_by(desc(AuditLog.created_at))
                .limit(limit)
            )
        ).scalars().all()
        return [
            {
                "id": r.id,
                "timestamp": r.created_at.isoformat() if r.created_at else None,
                "username": r.username,
                "action": r.action,
                "details": r.details or {},
            }
            for r in rows
        ]

    @classmethod
    async def generate_manual_verification_checklist(
        cls,
        db: AsyncSession,
        *,
        cohort_key: str = "AIS_3_0_INDEPENDENT_HOLDOUT_100",
        customer: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Generates a consolidated, tenant-isolated manual verification checklist for tenant owners
        where authoritative organizational context is missing (never auto-approves or fabricates context).
        """
        discovery = await cls.discover_proposed_context_for_cohort(
            db, cohort_key=cohort_key, persist=False
        )
        approved_rows = await cls.list_records(db, customer=customer, only_approved=True)
        approved_by_cust_type: Dict[Tuple[str, str], List[str]] = {}
        for r in approved_rows:
            approved_by_cust_type.setdefault((r.customer, r.context_type), []).append(r.match_pattern or r.context_value)

        checklist: List[Dict[str, Any]] = []
        seen_pairs: set = set()
        for item in discovery.get("missing_manual_context_required") or []:
            ctype = str(item.get("context_type") or "")
            item_custs = item.get("customers") or ([item.get("customer")] if item.get("customer") else [])
            for cust in item_custs:
                if not cust or (customer and cust != customer):
                    continue
                if (cust, ctype) in seen_pairs:
                    continue
                seen_pairs.add((cust, ctype))
                existing_patterns = approved_by_cust_type.get((cust, ctype), [])
                checklist.append({
                    "tenant": cust,
                    "context_type": ctype,
                    "required_evidence_source": "Tenant Owner Confirmation + CMDB / Change Ticket / Approved Vendor Register",
                    "existing_approved_count": len(existing_patterns),
                    "affected_incident_count": len(item.get("needed_for_incidents") or []),
                    "sample_incidents": (item.get("needed_for_incidents") or [])[:10],
                    "affected_rules": (item.get("affected_rules") or [])[:15],
                    "observed_entities_to_verify": (item.get("observed_candidates_requiring_human_confirmation") or [])[:15],
                    "verification_questions": [
                        f"Confirm whether the observed entities are explicitly authorized under tenant '{cust}' for '{ctype}'.",
                        "Provide approving authority, effective/expiration dates, allowed ports/targets/rules, and authoritative evidence reference.",
                    ],
                })

        return {
            "cohort_key": cohort_key,
            "tenant_filter": customer,
            "checklist_count": len(checklist),
            "checklist": checklist,
        }

    @classmethod
    async def build_authorization_review_queue(
        cls,
        db: AsyncSession,
        *,
        customer: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Centralized Assisted Authorization Onboarding Review Queue combining:
        1. Pending / Needs-Evidence / Quarantined OrganizationalContextRecord proposals
        2. Consolidated unresolved tenant authorization gaps (excluding protected AIS_3_3_PILOT_COHORT).
        """
        from app.models.ais32_intelligence import ManualActionItem
        from app.services.manual_action_center_service import preserve_reopen_audit_history

        stmt = select(OrganizationalContextRecord).order_by(desc(OrganizationalContextRecord.updated_at))
        if customer and customer != "ALL":
            stmt = stmt.where(OrganizationalContextRecord.customer == customer)
        records = (await db.execute(stmt)).scalars().all()

        queue_items: List[Dict[str, Any]] = []
        for rec in records:
            if rec.approval_status not in ("PENDING", "UNKNOWN") and rec.verification_status not in ("PROPOSED", "NEEDS_EVIDENCE"):
                continue
            meta = rec.metadata_json if isinstance(rec.metadata_json, dict) else {}
            ep_cat = cls.classify_epistemic_category(rec.context_type, meta, rec.source_system)
            auth_cls = cls.classify_authorization_classification(rec.context_type, meta)
            has_ev = bool(
                str(meta.get("supporting_evidence") or "").strip()
                or str(meta.get("evidence_reference") or "").strip()
                or str(meta.get("authoritative_evidence_source") or "").strip()
            )
            ambig = bool(meta.get("ownership_ambiguous")) or str(rec.customer or "").upper() in ("AMBIGUOUS_OWNERSHIP", "UNKNOWN", "UNASSIGNED")
            conflicts = list(meta.get("conflict_flags") or [])
            missing_info: List[str] = []
            if ambig or conflicts:
                missing_info.append("Verified single-tenant ownership confirmation")
            if auth_cls == "EXPLICIT_AUTHORIZATION" and not has_ev:
                missing_info.append("Authoritative ticket/register/approval supporting_evidence")
            if auth_cls == "EXPLICIT_AUTHORIZATION" and not rec.valid_until:
                missing_info.append("Validity window (valid_until) recommended")
            if rec.verification_status == "NEEDS_EVIDENCE" and meta.get("evidence_requested_reason"):
                missing_info.append(f"Requested evidence: {meta.get('evidence_requested_reason')}")

            if ambig:
                elig = "QUARANTINED_AMBIGUOUS_TENANT"
            elif auth_cls == "VERIFIED_INVENTORY":
                elig = "NON_AUTHORIZING_INVENTORY"
            elif ep_cat == "CONFIGURED_TECHNICAL_PERMISSION":
                elig = "TECHNICAL_PERMISSION_ONLY"
            elif has_ev:
                elig = "ELIGIBLE_WITH_EVIDENCE"
            else:
                elig = "NEEDS_EVIDENCE"

            prop_entities = [
                str(x).strip()
                for x in (meta.get("observed_entities") or meta.get("allowed_ips") or meta.get("allowed_hosts") or ([rec.match_pattern] if rec.match_pattern else []))
                if str(x).strip()
            ]
            src_scope = list(meta.get("src_ips") or ([rec.match_pattern] if rec.context_type in ("AUTHORIZED_SCANNER", "SECURITY_ASSESSMENT_SYSTEM") and rec.match_pattern else []))
            dst_scope = list(meta.get("allowed_targets") or meta.get("dst_ips") or meta.get("target_ips") or [])
            queue_items.append({
                "queue_item_id": f"REC-{rec.id}",
                "item_kind": "PROPOSED_RECORD",
                "record_id": rec.id,
                "action_id": None,
                "tenant": rec.customer,
                "authorization_type": rec.context_type,
                "epistemic_category": ep_cat,
                "authorization_classification": auth_cls,
                "proposed_entities": prop_entities,
                "detected_activity": meta.get("detected_activity") or rec.description or f"Confirm {rec.context_type} for {', '.join(prop_entities[:4]) or rec.context_value}",
                "source_and_destination_scope": {
                    "src_ips": src_scope,
                    "dst_ips": dst_scope,
                    "allowed_ports": list(meta.get("allowed_ports") or meta.get("observed_ports") or []),
                    "schedule_window": meta.get("schedule_window"),
                },
                "available_decisions": ["YES_AUTHORIZED", "NO_NOT_AUTHORIZED", "UNKNOWN_REQUEST_EVIDENCE"],
                "validity_period": {
                    "valid_from": rec.valid_from.isoformat() if rec.valid_from else None,
                    "valid_until": rec.valid_until.isoformat() if rec.valid_until else None,
                },
                "authorization_status": rec.approval_status,
                "proposed_scope": {
                    "context_value": rec.context_value,
                    "match_pattern": rec.match_pattern,
                    "description": rec.description or "",
                    "allowed_rules": list(meta.get("allowed_rules") or []),
                    "allowed_ports": list(meta.get("allowed_ports") or meta.get("observed_ports") or []),
                    "valid_from": rec.valid_from.isoformat() if rec.valid_from else None,
                    "valid_until": rec.valid_until.isoformat() if rec.valid_until else None,
                },
                "supporting_evidence": meta.get("supporting_evidence") or meta.get("evidence_reference") or "",
                "source_system": rec.source_system,
                "source_reliability": meta.get("source_reliability") or "MEDIUM",
                "affected_incidents": list(meta.get("observed_incident_ids") or meta.get("affected_incidents") or []),
                "affected_rules": list(meta.get("allowed_rules") or meta.get("affected_rules") or []),
                "incident_impact_count": len(list(meta.get("observed_incident_ids") or meta.get("affected_incidents") or [])),
                "evidence_preview": {
                    "source_system": rec.source_system,
                    "source_reliability": meta.get("source_reliability") or "MEDIUM",
                    "supporting_evidence": meta.get("supporting_evidence") or meta.get("evidence_reference") or "",
                    "observed_ports": list(meta.get("allowed_ports") or meta.get("observed_ports") or []),
                    "observed_incident_ids": list(meta.get("observed_incident_ids") or meta.get("affected_incidents") or [])[:15],
                    "epistemic_distinction_note": (
                        "Configured firewall/technical permission ONLY — approving this record records policy visibility and NEVER automatically creates organizational authorization."
                        if ep_cat == "CONFIGURED_TECHNICAL_PERMISSION"
                        else (
                            "Verified inventory ONLY — never grants authorization."
                            if ep_cat == "VERIFIED_INVENTORY"
                            else "Explicit organizational authorization requires authoritative supporting evidence and human sign-off."
                        )
                    ),
                },
                "missing_information": missing_info,
                "recommended_resolution": (
                    "Resolve tenant ambiguity before approval."
                    if ambig
                    else (
                        "Provide supporting evidence reference and approve/reject."
                        if auth_cls == "EXPLICIT_AUTHORIZATION" and not has_ev
                        else "Verify scope and approve/reject."
                    )
                ),
                "approval_eligibility": elig,
                "batch_approvable": elig in ("ELIGIBLE_WITH_EVIDENCE", "NON_AUTHORIZING_INVENTORY", "TECHNICAL_PERMISSION_ONLY"),
                "conflict_flags": conflicts,
                "overlap_warnings": [],
                "overlap_group_key": f"{rec.customer}|{rec.context_type}|{str(rec.match_pattern or rec.context_value or '').strip().lower()}",
                "approval_status": rec.approval_status,
                "verification_status": rec.verification_status,
            })

        ma_stmt = select(ManualActionItem).where(
            ManualActionItem.category == "ORGANIZATIONAL_AUTHORIZATION",
            ManualActionItem.status == "OPEN",
        ).order_by(desc(ManualActionItem.incident_coverage_impact))
        if customer and customer != "ALL":
            ma_stmt = ma_stmt.where(ManualActionItem.customer == customer)
        for ma in (await db.execute(ma_stmt)).scalars().all():
            meta = ma.metadata_json if isinstance(ma.metadata_json, dict) else {}
            ctype = str(meta.get("context_type") or "CUSTOMER_EXCEPTION")
            ep_cat = cls.classify_epistemic_category(ctype)
            auth_cls = cls.classify_authorization_classification(ctype)
            obs_entities = list(meta.get("observed_entities") or [])
            queue_items.append({
                "queue_item_id": ma.action_id,
                "item_kind": "AUTHORIZATION_GAP",
                "record_id": None,
                "action_id": ma.action_id,
                "tenant": ma.customer,
                "authorization_type": ctype,
                "epistemic_category": ep_cat,
                "authorization_classification": auth_cls,
                "proposed_entities": obs_entities,
                "detected_activity": ma.title or f"Is {ctype} authorized for {', '.join(obs_entities[:4]) or 'this tenant activity'}?",
                "source_and_destination_scope": {
                    "src_ips": obs_entities if ctype in ("AUTHORIZED_SCANNER", "SECURITY_ASSESSMENT_SYSTEM") else [],
                    "dst_ips": obs_entities if ctype in ("AUTHORIZED_DNS_SERVER", "APPROVED_EXTERNAL_DESTINATION", "AUTHORIZED_DATA_TRANSFER") else [],
                    "allowed_ports": list(meta.get("allowed_ports") or []),
                    "schedule_window": meta.get("schedule_window"),
                },
                "available_decisions": ["YES_AUTHORIZED", "NO_NOT_AUTHORIZED", "UNKNOWN_REQUEST_EVIDENCE"],
                "validity_period": {"valid_from": None, "valid_until": None},
                "authorization_status": "UNONBOARDED",
                "proposed_scope": {
                    "observed_entities": obs_entities,
                    "allowed_rules": list(ma.affected_rules_json or []),
                    "activity_scope": meta.get("activity_scope") or "",
                },
                "supporting_evidence": "",
                "source_system": "COHORT_GAP_DISCOVERY",
                "source_reliability": "OBSERVED_ACTIVITY_ONLY",
                "affected_incidents": list(ma.affected_incidents_json or []),
                "affected_rules": list(ma.affected_rules_json or []),
                "incident_impact_count": int(ma.incident_coverage_impact or len(list(ma.affected_incidents_json or []))),
                "evidence_preview": {
                    "source_system": "COHORT_GAP_DISCOVERY",
                    "source_reliability": "OBSERVED_ACTIVITY_ONLY",
                    "supporting_evidence": "",
                    "observed_ports": [],
                    "observed_incident_ids": list(ma.affected_incidents_json or [])[:15],
                    "epistemic_distinction_note": "Observed activity gap only — requires human onboarding with authoritative supporting evidence.",
                },
                "missing_information": [
                    f"Explicit human authorization & supporting evidence for {ctype}",
                    f"Confirm authorized entities ({', '.join(obs_entities[:5]) or 'rule/window scope'})",
                ],
                "recommended_resolution": ma.recommended_resolution,
                "approval_eligibility": "GAP_REQUIRES_ONBOARDING",
                "batch_approvable": False,
                "conflict_flags": [],
                "overlap_warnings": [],
                "overlap_group_key": f"{ma.customer}|{ctype}|GAP",
                "approval_status": "UNONBOARDED",
                "verification_status": "MISSING",
            })

        # Duplicate and overlapping proposal detection across same-tenant proposals
        by_pattern_key: Dict[str, List[Dict[str, Any]]] = {}
        by_entity_key: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        for qi in queue_items:
            if qi["item_kind"] != "PROPOSED_RECORD":
                continue
            by_pattern_key.setdefault(qi["overlap_group_key"], []).append(qi)
            pat = str((qi.get("proposed_scope") or {}).get("match_pattern") or "").strip().lower()
            if pat:
                by_entity_key.setdefault((qi["tenant"], pat), []).append(qi)

        overlap_count = 0
        for g_items in by_pattern_key.values():
            if len(g_items) > 1:
                overlap_count += len(g_items)
                for qi in g_items:
                    qi["overlap_warnings"].append(
                        f"Duplicate/overlapping {qi['authorization_type']} proposal ({len(g_items)} records share pattern)"
                    )
        for (ten, pat), e_items in by_entity_key.items():
            types_set = {x["authorization_type"] for x in e_items}
            if len(types_set) > 1:
                for qi in e_items:
                    msg = f"Overlapping cross-type proposals for '{pat}' in {ten}: {', '.join(sorted(types_set))}"
                    if msg not in qi["overlap_warnings"]:
                        qi["overlap_warnings"].append(msg)
                        overlap_count += 1

        # Default sort: incident impact descending, then gaps/explicit auth first
        queue_items.sort(
            key=lambda x: (
                -int(x.get("incident_impact_count") or 0),
                0 if x.get("item_kind") == "AUTHORIZATION_GAP" else 1,
                str(x.get("tenant") or ""),
                str(x.get("authorization_type") or ""),
            )
        )

        by_epistemic: Dict[str, int] = {}
        by_type: Dict[str, int] = {}
        by_tenant: Dict[str, int] = {}
        for x in queue_items:
            ec = str(x.get("epistemic_category") or "UNKNOWN")
            at = str(x.get("authorization_type") or "UNKNOWN")
            tn = str(x.get("tenant") or "DEFAULT")
            by_epistemic[ec] = by_epistemic.get(ec, 0) + 1
            by_type[at] = by_type.get(at, 0) + 1
            by_tenant[tn] = by_tenant.get(tn, 0) + 1

        return {
            "total": len(queue_items),
            "pending_proposals": sum(1 for x in queue_items if x["item_kind"] == "PROPOSED_RECORD"),
            "unresolved_gaps": sum(1 for x in queue_items if x["item_kind"] == "AUTHORIZATION_GAP"),
            "batch_approvable_count": sum(1 for x in queue_items if x["batch_approvable"]),
            "overlap_count": overlap_count,
            "by_epistemic_category": by_epistemic,
            "by_authorization_type": by_type,
            "by_tenant": by_tenant,
            "items": queue_items,
        }

    @classmethod
    async def batch_decide_records(
        cls,
        db: AsyncSession,
        *,
        record_ids: List[str],
        action: str,
        actor_username: str,
        actor_customer: Optional[str] = None,
        is_admin: bool = False,
        reason: str = "",
        supporting_evidence: str = "",
        attestation_confirmed: bool = False,
        evidence_type: Optional[str] = None,
        authoritative_source: Optional[str] = None,
        evidence_reference: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Evidence-backed batch approval/rejection/evidence-request for compatible records within ONE tenant.
        Enforces strict same-tenant boundary, Method A/B provenance, and atomic SAVEPOINT rollback.
        """
        if not is_admin:
            raise PermissionError("Only Administrators may execute batch organizational context decisions.")
        clean_ids = list(dict.fromkeys(str(rid).strip() for rid in record_ids if str(rid).strip()))
        if not clean_ids:
            raise ValueError("record_ids must not be empty.")
        started_tx_here = not db.in_transaction()
        try:
            rows = (
                await db.execute(
                    select(OrganizationalContextRecord)
                    .where(OrganizationalContextRecord.id.in_(clean_ids))
                    .order_by(OrganizationalContextRecord.id.asc())
                )
            ).scalars().all()
            if len(rows) != len(clean_ids):
                found = {r.id for r in rows}
                missing = [x for x in clean_ids if x not in found]
                raise ValueError(f"Record(s) not found: {', '.join(missing[:5])}")
            tenants = {r.customer for r in rows}
            if len(tenants) != 1:
                raise ValueError(f"Batch decision requires single-tenant compatibility; mixed tenants found: {sorted(tenants)}")
            tenant = next(iter(tenants))
            cls._enforce_actor_tenant_access(
                is_admin=is_admin,
                actor_customer=actor_customer,
                target_customer=tenant,
                action_label="organizational context batch modification",
            )

            act_u = str(action or "").upper().strip()
            if act_u not in ("APPROVE", "REJECT", "REQUEST_EVIDENCE"):
                raise ValueError("Batch action must be APPROVE, REJECT, or REQUEST_EVIDENCE.")

            ev_text = str(evidence_reference or supporting_evidence or reason or "").strip()
            updated: List[Dict[str, Any]] = []
            async with db.begin_nested():
                for rec in rows:
                    meta = dict(rec.metadata_json or {})
                    if act_u == "APPROVE":
                        auth_cls = cls.classify_authorization_classification(rec.context_type, meta)
                        if auth_cls == "EXPLICIT_AUTHORIZATION" and not cls._has_valid_evidence(meta, reason=ev_text):
                            raise ValueError(
                                f"Record '{rec.context_value}' ({rec.context_type}) requires supporting_evidence before batch approval."
                            )
                    updated_rec = await cls.approve_or_revoke_record(
                        db,
                        record_id=rec.id,
                        action=act_u,
                        actor_username=actor_username,
                        actor_customer=actor_customer,
                        is_admin=is_admin,
                        reason=ev_text,
                        commit=False,
                        attestation_confirmed=attestation_confirmed,
                        evidence_type=evidence_type,
                        authoritative_source=authoritative_source,
                        evidence_reference=evidence_reference or ev_text or None,
                    )
                    updated.append({
                        "id": updated_rec.id,
                        "customer": updated_rec.customer,
                        "context_type": updated_rec.context_type,
                        "approval_status": updated_rec.approval_status,
                        "verification_status": updated_rec.verification_status,
                        "record_version": updated_rec.record_version,
                    })
            await db.commit()
            cls.invalidate_tenant_cache(tenant)
        except Exception:
            if started_tx_here and db.in_transaction():
                await db.rollback()
            raise

        reconcile_res = None
        try:
            from app.services.manual_action_center_service import ManualActionCenterService
            reconcile_res = await ManualActionCenterService.reconcile_actions(
                db, actor_username=actor_username, persist=True
            )
        except Exception:
            pass

        return {
            "tenant": tenant,
            "action": act_u,
            "processed_count": len(updated),
            "items": updated,
            "manual_action_reconciliation": reconcile_res,
        }

    @classmethod
    async def build_legacy_revalidation_groups(
        cls,
        db: AsyncSession,
        *,
        customer: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Groups existing APPROVED EXPLICIT_AUTHORIZATION records lacking verified structured
        provenance by (tenant, authorization_type, entity_pattern, applicable_scope) without
        mutating legacy rows or generating per-incident duplicate tasks (Phase 1a Sec 5).
        """
        stmt = select(OrganizationalContextRecord).where(
            OrganizationalContextRecord.approval_status == "APPROVED"
        )
        if customer:
            stmt = stmt.where(OrganizationalContextRecord.customer == customer)
        rows = (await db.execute(stmt)).scalars().all()
        groups: Dict[Tuple[str, str, str, str], Dict[str, Any]] = {}
        unverified_count = 0
        for r in rows:
            ok, reason = cls.has_verified_structured_provenance(r)
            if ok:
                continue
            unverified_count += 1
            meta = dict(r.metadata_json or {})
            rules = sorted(str(x).strip() for x in (meta.get("allowed_rules") or []) if str(x).strip())
            scope_key = ",".join(rules) if rules else "TENANT_WIDE"
            gkey = (str(r.customer or "DEFAULT"), str(r.context_type), str(r.match_pattern or r.context_value), scope_key)
            grp = groups.setdefault(
                gkey,
                {
                    "tenant": gkey[0],
                    "authorization_type": gkey[1],
                    "entity_pattern": gkey[2],
                    "applicable_scope": rules or ["TENANT_WIDE"],
                    "record_ids": [],
                    "reasons": set(),
                },
            )
            grp["record_ids"].append(r.id)
            if reason:
                grp["reasons"].add(reason)
        items = [
            {
                **{k: v for k, v in g.items() if k != "reasons"},
                "record_count": len(g["record_ids"]),
                "reasons": sorted(g["reasons"]),
            }
            for g in groups.values()
        ]
        return {
            "total_approved_inspected": len(rows),
            "unverified_legacy_count": unverified_count,
            "consolidated_group_count": len(items),
            "groups": items,
        }

    @classmethod
    async def decide_assisted_onboarding_proposal(
        cls,
        db: AsyncSession,
        *,
        decision: str,
        actor_username: str,
        actor_customer: Optional[str] = None,
        is_admin: bool = False,
        record_id: Optional[str] = None,
        action_id: Optional[str] = None,
        selected_entities: Optional[List[str]] = None,
        reason: str = "",
        attestation_confirmed: bool = False,
        evidence_type: Optional[str] = None,
        authoritative_source: Optional[str] = None,
        evidence_reference: Optional[str] = None,
        valid_from: Optional[datetime] = None,
        valid_until: Optional[datetime] = None,
        allowed_targets: Optional[List[str]] = None,
        allowed_ports: Optional[List[str]] = None,
        allowed_rules: Optional[List[str]] = None,
        historical_period_verified: bool = False,
    ) -> Dict[str, Any]:
        """
        Consolidated Assisted Authorization Onboarding decision handler.
        Supports:
        - YES_AUTHORIZED (requires admin + attestation_confirmed + valid supporting evidence)
        - NO_NOT_AUTHORIZED (rejects / denies authorization without auto-forcing verdicts)
        - UNKNOWN_REQUEST_EVIDENCE (marks NEEDS_EVIDENCE; never forces TP, FP, or Insufficient Data)
        Supports individual and partial multi-entity decisions via `selected_entities`.
        """
        from app.models.ais32_intelligence import ManualActionItem
        from app.services.manual_action_center_service import preserve_reopen_audit_history

        if not is_admin:
            raise PermissionError("Only Administrators may decide assisted authorization proposals.")

        dec_u = str(decision or "").upper().strip()
        dec_map = {
            "YES_AUTHORIZED": "APPROVE",
            "APPROVE": "APPROVE",
            "YES": "APPROVE",
            "NO_NOT_AUTHORIZED": "REJECT",
            "REJECT": "REJECT",
            "NO": "REJECT",
            "UNKNOWN_REQUEST_EVIDENCE": "REQUEST_EVIDENCE",
            "REQUEST_EVIDENCE": "REQUEST_EVIDENCE",
            "UNKNOWN": "REQUEST_EVIDENCE",
        }
        mapped_action = dec_map.get(dec_u)
        if not mapped_action:
            raise ValueError(
                "decision must be YES_AUTHORIZED, NO_NOT_AUTHORIZED, or UNKNOWN_REQUEST_EVIDENCE."
            )

        clean_selected = [str(e).strip() for e in (selected_entities or []) if str(e).strip()]
        ev_ref = str(evidence_reference or reason or "").strip()

        if record_id:
            rec = (
                await db.execute(
                    select(OrganizationalContextRecord).where(OrganizationalContextRecord.id == record_id)
                )
            ).scalar_one_or_none()
            if rec is None:
                raise ValueError(f"Organizational context record '{record_id}' not found.")
            cls._enforce_actor_tenant_access(
                is_admin=is_admin,
                actor_customer=actor_customer,
                target_customer=rec.customer,
                action_label="assisted authorization proposal decision",
            )
            rec_meta = dict(rec.metadata_json or {})
            all_ents = [
                str(e).strip()
                for e in (rec_meta.get("observed_entities") or rec_meta.get("allowed_ips") or ([rec.match_pattern] if rec.match_pattern else []))
                if str(e).strip()
            ]
            is_partial = bool(clean_selected and all_ents and set(clean_selected) < set(all_ents))

            if is_partial and mapped_action == "APPROVE":
                created_partial: List[Dict[str, Any]] = []
                for ent in clean_selected:
                    p_meta = dict(rec_meta)
                    p_meta["observed_entities"] = [ent]
                    p_meta["allowed_ips"] = [ent]
                    if historical_period_verified and ev_ref:
                        p_meta["historical_applicability"] = True
                        p_meta["historical_period_verified"] = True
                        p_meta["historical_evidence_reference"] = ev_ref
                    if allowed_targets is not None:
                        p_meta["allowed_targets"] = list(allowed_targets)
                    if allowed_ports is not None:
                        p_meta["allowed_ports"] = list(allowed_ports)
                    if allowed_rules is not None:
                        p_meta["allowed_rules"] = list(allowed_rules)
                    new_rec = await cls.create_context_record(
                        db,
                        customer=rec.customer,
                        context_type=rec.context_type,
                        context_value=f"{rec.context_value} [{ent}]",
                        match_pattern=ent,
                        description=rec.description,
                        source_system=authoritative_source or rec.source_system or "ASSISTED_ONBOARDING",
                        valid_from=valid_from or rec.valid_from,
                        valid_until=valid_until or rec.valid_until,
                        metadata_json=p_meta,
                        created_by=actor_username,
                        auto_approve=True,
                        is_admin=is_admin,
                        attestation_confirmed=attestation_confirmed,
                        evidence_type=evidence_type,
                        authoritative_source=authoritative_source,
                        evidence_reference=ev_ref,
                    )
                    created_partial.append({"id": new_rec.id, "entity": ent, "approval_status": new_rec.approval_status})
                remaining = [e for e in all_ents if e not in set(clean_selected)]
                rec_meta["observed_entities"] = remaining
                if "allowed_ips" in rec_meta:
                    rec_meta["allowed_ips"] = remaining
                rec.metadata_json = rec_meta
                rec.record_version += 1
                db.add(rec)
                await db.commit()
                cls.invalidate_tenant_cache(rec.customer)
                return {
                    "decision": dec_u,
                    "partial_decision": True,
                    "tenant": rec.customer,
                    "approved_entities": clean_selected,
                    "remaining_entities": remaining,
                    "created_records": created_partial,
                    "source_record_status": rec.approval_status,
                }

            if valid_from is not None or valid_until is not None or allowed_targets is not None or allowed_ports is not None or allowed_rules is not None:
                patch_meta: Dict[str, Any] = {}
                if allowed_targets is not None:
                    patch_meta["allowed_targets"] = list(allowed_targets)
                if allowed_ports is not None:
                    patch_meta["allowed_ports"] = list(allowed_ports)
                if allowed_rules is not None:
                    patch_meta["allowed_rules"] = list(allowed_rules)
                if patch_meta or valid_from is not None or valid_until is not None:
                    await cls.update_record(
                        db,
                        record_id=rec.id,
                        actor_username=actor_username,
                        actor_customer=actor_customer,
                        is_admin=is_admin,
                        valid_from=valid_from,
                        valid_until=valid_until,
                        metadata_json=patch_meta or None,
                    )
                    await db.refresh(rec)

            decided = await cls.approve_or_revoke_record(
                db,
                record_id=rec.id,
                action=mapped_action,
                actor_username=actor_username,
                actor_customer=actor_customer,
                is_admin=is_admin,
                reason=ev_ref or reason,
                attestation_confirmed=attestation_confirmed,
                evidence_type=evidence_type,
                authoritative_source=authoritative_source,
                evidence_reference=ev_ref,
            )
            return {
                "decision": dec_u,
                "partial_decision": False,
                "record_id": decided.id,
                "tenant": decided.customer,
                "approval_status": decided.approval_status,
                "verification_status": decided.verification_status,
                "record_version": decided.record_version,
            }

        if action_id:
            ma = (
                await db.execute(select(ManualActionItem).where(ManualActionItem.action_id == action_id))
            ).scalar_one_or_none()
            if ma is None:
                raise ValueError(f"Manual action '{action_id}' not found.")
            cls._enforce_actor_tenant_access(
                is_admin=is_admin,
                actor_customer=actor_customer,
                target_customer=ma.customer,
                action_label="assisted authorization gap decision",
            )
            ma_meta = dict(ma.metadata_json or {})
            ctype = str(ma_meta.get("context_type") or "CUSTOMER_EXCEPTION").upper().strip()
            all_ents = [str(e).strip() for e in (ma_meta.get("observed_entities") or []) if str(e).strip()]
            target_ents = clean_selected or all_ents
            now = utc_now()
            now_iso = now.isoformat()

            if mapped_action == "APPROVE":
                if not target_ents:
                    raise ValueError("At least one entity must be specified to approve an authorization gap.")
                created_recs: List[Dict[str, Any]] = []
                any_pending_dual = False
                for ent in target_ents:
                    rec_meta = {
                        "observed_entities": [ent],
                        "allowed_ips": [ent],
                        "allowed_rules": list(allowed_rules if allowed_rules is not None else (ma.affected_rules_json or [])),
                        "allowed_targets": list(allowed_targets or []),
                        "allowed_ports": list(allowed_ports or []),
                        "affected_incidents": list(ma.affected_incidents_json or []),
                        "from_manual_action_id": ma.action_id,
                    }
                    if historical_period_verified and ev_ref:
                        rec_meta["historical_applicability"] = True
                        rec_meta["historical_period_verified"] = True
                        rec_meta["historical_evidence_reference"] = ev_ref
                    needs_dual, _ = cls.evaluate_dual_signoff_requirement(
                        context_type=ctype,
                        match_pattern=ent,
                        metadata_json=rec_meta,
                    )
                    if needs_dual:
                        any_pending_dual = True
                        if ev_ref:
                            rec_meta["supporting_evidence"] = ev_ref
                    new_rec = await cls.create_context_record(
                        db,
                        customer=ma.customer,
                        context_type=ctype,
                        context_value=f"{ctype} ({ent})",
                        match_pattern=ent,
                        description=f"Assisted onboarding authorization for {ent} ({ma.title})",
                        source_system=authoritative_source or "ASSISTED_ONBOARDING",
                        valid_from=valid_from,
                        valid_until=valid_until,
                        metadata_json=rec_meta,
                        created_by=actor_username,
                        auto_approve=not needs_dual,
                        is_admin=is_admin,
                        attestation_confirmed=attestation_confirmed,
                        evidence_type=evidence_type,
                        authoritative_source=authoritative_source,
                        evidence_reference=ev_ref,
                    )
                    created_recs.append({"id": new_rec.id, "entity": ent, "approval_status": new_rec.approval_status})

                ent_status = dict(ma_meta.get("observed_entities_status") or {})
                hist = list(ma.audit_history_json or [])
                if any_pending_dual:
                    existing_rids = [str(x) for x in (ma_meta.get("record_ids") or []) if str(x).strip()]
                    for cr in created_recs:
                        if cr["approval_status"] == "PENDING" and cr["id"] not in existing_rids:
                            existing_rids.append(cr["id"])
                    ma_meta["record_ids"] = existing_rids
                    for ent in target_ents:
                        ent_status[ent] = "PENDING_DUAL_SIGNOFF"
                    ma_meta["observed_entities_status"] = ent_status
                    ma.metadata_json = ma_meta
                    hist.append({"timestamp": now_iso, "actor": actor_username, "event": "ASSISTED_ONBOARDING_PENDING_DUAL_SIGNOFF", "entities": target_ents})
                    remaining = all_ents
                else:
                    remaining = [e for e in all_ents if e not in set(target_ents)]
                    for ent in target_ents:
                        ent_status[ent] = "APPROVED"
                    ma_meta["observed_entities"] = remaining
                    ma_meta["observed_entities_status"] = ent_status
                    ma.metadata_json = ma_meta
                    if not remaining:
                        ma.status = "RESOLVED"
                        ma.resolved_by = actor_username
                        ma.resolved_at = now
                        ma.resolution_notes = ev_ref or f"Approved via assisted onboarding ({len(target_ents)} entity(ies))."
                        hist.append({"timestamp": now_iso, "actor": actor_username, "event": "ASSISTED_ONBOARDING_APPROVED", "entities": target_ents})
                    else:
                        hist.append({"timestamp": now_iso, "actor": actor_username, "event": "PARTIAL_MULTI_ENTITY_APPROVED", "entities": target_ents, "remaining": remaining})
                ma.audit_history_json = preserve_reopen_audit_history(hist)
                db.add(ma)
                await db.commit()
                cls.invalidate_tenant_cache(ma.customer)
                return {
                    "decision": dec_u,
                    "partial_decision": bool(remaining) and not any_pending_dual,
                    "pending_dual_signoff": any_pending_dual,
                    "tenant": ma.customer,
                    "action_id": ma.action_id,
                    "action_status": ma.status,
                    "approved_entities": [] if any_pending_dual else target_ents,
                    "remaining_entities": remaining,
                    "created_records": created_recs,
                }

            if mapped_action == "REJECT":
                ent_status = dict(ma_meta.get("observed_entities_status") or {})
                for ent in target_ents:
                    ent_status[ent] = "NOT_AUTHORIZED"
                remaining = [e for e in all_ents if e not in set(target_ents)]
                ma_meta["observed_entities"] = remaining
                ma_meta["observed_entities_status"] = ent_status
                ma_meta["denied_entities"] = sorted(set(ma_meta.get("denied_entities") or []) | set(target_ents))
                ma.metadata_json = ma_meta
                hist = list(ma.audit_history_json or [])
                if not remaining:
                    ma.status = "RESOLVED"
                    ma.resolved_by = actor_username
                    ma.resolved_at = now
                    ma.resolution_notes = reason or "Explicitly marked NOT AUTHORIZED via assisted onboarding."
                hist.append({"timestamp": now_iso, "actor": actor_username, "event": "ASSISTED_ONBOARDING_DENIED", "entities": target_ents, "reason": reason})
                ma.audit_history_json = preserve_reopen_audit_history(hist)
                db.add(ma)
                db.add(
                    cls._build_signed_audit_log(
                        username=actor_username,
                        action="ASSISTED_ONBOARDING_DENIED",
                        resource_id=ma.action_id,
                        details={"customer": ma.customer, "entities": target_ents, "reason": reason},
                    )
                )
                await db.commit()
                return {
                    "decision": dec_u,
                    "partial_decision": bool(remaining),
                    "tenant": ma.customer,
                    "action_id": ma.action_id,
                    "action_status": ma.status,
                    "denied_entities": target_ents,
                    "remaining_entities": remaining,
                }

            # UNKNOWN_REQUEST_EVIDENCE: preserve OPEN, deduplicate identical repeated requests
            eff_reason = reason or "Authoritative supporting evidence requested."
            prev_ents = sorted(str(e).strip() for e in (ma_meta.get("evidence_requested_entities") or all_ents) if str(e).strip())
            curr_ents = sorted(str(e).strip() for e in target_ents if str(e).strip())
            is_duplicate_req = (
                bool(ma_meta.get("evidence_requested"))
                and str(ma_meta.get("evidence_requested_reason") or "").strip() == eff_reason
                and prev_ents == curr_ents
            )
            if is_duplicate_req:
                return {
                    "decision": dec_u,
                    "tenant": ma.customer,
                    "action_id": ma.action_id,
                    "action_status": ma.status,
                    "verification_status": "NEEDS_EVIDENCE",
                    "remaining_entities": all_ents,
                    "idempotent_noop": True,
                    "deduplicated": True,
                }

            ma_meta["evidence_requested"] = True
            ma_meta["evidence_requested_reason"] = eff_reason
            ma_meta["evidence_requested_entities"] = target_ents
            ma_meta["evidence_requested_by"] = actor_username
            ma_meta["evidence_requested_at"] = now_iso
            ma.metadata_json = ma_meta
            hist = list(ma.audit_history_json or [])
            hist.append({"timestamp": now_iso, "actor": actor_username, "event": "EVIDENCE_REQUESTED", "entities": target_ents, "reason": eff_reason})
            ma.audit_history_json = preserve_reopen_audit_history(hist)
            db.add(ma)
            db.add(
                cls._build_signed_audit_log(
                    username=actor_username,
                    action="ASSISTED_ONBOARDING_EVIDENCE_REQUESTED",
                    resource_id=ma.action_id,
                    details={"customer": ma.customer, "entities": target_ents, "reason": eff_reason},
                )
            )
            await db.commit()
            return {
                "decision": dec_u,
                "tenant": ma.customer,
                "action_id": ma.action_id,
                "action_status": ma.status,
                "verification_status": "NEEDS_EVIDENCE",
                "remaining_entities": all_ents,
                "idempotent_noop": False,
            }

        raise ValueError("Either record_id or action_id must be provided.")
