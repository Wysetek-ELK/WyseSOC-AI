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

from sqlalchemy import and_, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.ais32_intelligence import OrganizationalContextRecord
from app.models.audit import AuditLog
from app.utils.datetime_utils import utc_now

logger = logging.getLogger("ai_verdict.org_context")

SUPPORTED_CONTEXT_TYPES = (
    "AUTHORIZED_SCANNER",
    "AUTHORIZED_DNS_SERVER",
    "SECURITY_ASSESSMENT_SYSTEM",
    "INTERNAL_IP_RANGE",
    "ASSET_INVENTORY",
    "CRITICAL_ASSET",
    "SERVER_CLASSIFICATION",
    "SERVICE_ACCOUNT",
    "APPROVED_ADMIN_TOOL",
    "APPROVED_SOFTWARE",
    "CUSTOMER_EXCEPTION",
    "MAINTENANCE_WINDOW",
    "APPROVED_CONFIG_CHANGE",
    "IDENTITY_INFO",
    "NETWORK_ZONE",
    "APPROVED_EXTERNAL_DESTINATION",
    "AUTHORIZED_DATA_TRANSFER",
    "DEVICE_OWNERSHIP",
)

EXTENDED_CONTEXT_TYPES = (
    "PROHIBITED_SOFTWARE",
    "SECURITY_POLICY",
    "TRUSTED_INTEGRATION",
    "THREAT_CONTEXT",
)

ALL_SUPPORTED_CONTEXT_TYPES = SUPPORTED_CONTEXT_TYPES + EXTENDED_CONTEXT_TYPES

_AUTH_ELIGIBLE_CONTEXT_TYPES = frozenset({
    "AUTHORIZED_SCANNER",
    "AUTHORIZED_DNS_SERVER",
    "SECURITY_ASSESSMENT_SYSTEM",
    "APPROVED_ADMIN_TOOL",
    "APPROVED_SOFTWARE",
    "TRUSTED_INTEGRATION",
    "CUSTOMER_EXCEPTION",
    "MAINTENANCE_WINDOW",
    "APPROVED_CONFIG_CHANGE",
    "APPROVED_EXTERNAL_DESTINATION",
    "AUTHORIZED_DATA_TRANSFER",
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
    rule_id: str,
) -> Tuple[bool, Optional[str]]:
    """Enforces optional host/user/rule/IP/port scope restrictions in metadata_json (never blanket whitelists)."""
    if not isinstance(meta, dict) or not meta:
        return True, None
    allowed_hosts = [str(x).strip().lower() for x in (meta.get("allowed_hosts") or []) if str(x).strip()]
    if allowed_hosts and not any(_match_host(h, ah) for h in hosts for ah in allowed_hosts):
        return False, "Observed host outside allowed_hosts scope"
    allowed_users = [str(x).strip().lower() for x in (meta.get("allowed_users") or []) if str(x).strip()]
    if allowed_users and not any(u in allowed_users for u in users):
        return False, "Observed user outside allowed_users scope"
    allowed_rules = [str(x).strip().lower() for x in (meta.get("allowed_rules") or []) if str(x).strip()]
    if allowed_rules and rule_id not in allowed_rules:
        return False, f"Rule '{rule_id}' outside allowed_rules scope"
    allowed_ips = [str(x).strip() for x in (meta.get("allowed_ips") or []) if str(x).strip()]
    if allowed_ips and not any(_ip_matches_pattern(ip, aip) for ip in ips for aip in allowed_ips):
        return False, "Observed IP outside allowed_ips scope"
    allowed_ports = [str(x).strip() for x in (meta.get("allowed_ports") or []) if str(x).strip()]
    obs_ports = [str(p).strip() for p in (ports or []) if str(p).strip()]
    if allowed_ports and obs_ports and not any(p in allowed_ports for p in obs_ports):
        return False, "Observed port outside allowed_ports scope"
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

    @classmethod
    def _get_redis(cls):
        try:
            import redis  # type: ignore
            return redis.from_url(settings.REDIS_URL, decode_responses=True, socket_connect_timeout=1.0)
        except Exception:
            return None

    @classmethod
    def invalidate_tenant_cache(cls, customer: str) -> None:
        r = cls._get_redis()
        if not r:
            return
        try:
            cust = (customer or "DEFAULT").strip()
            r.delete(f"{cls._REDIS_PREFIX}:{cust}:approved")
        except Exception:
            pass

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
        verification_status: Optional[str] = None,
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
        eff_ver_status = (
            "VERIFIED"
            if auto_approve
            else (str(verification_status or "VERIFIED").upper().strip() or "VERIFIED")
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
            metadata_json=dict(metadata_json or {}),
            created_by=created_by,
        )
        db.add(rec)
        await db.flush()
        db.add(
            AuditLog(
                username=created_by,
                action="ORG_CONTEXT_CREATED",
                resource_type="ORGANIZATIONAL_CONTEXT",
                resource_id=rec.id,
                details={
                    "customer": cust,
                    "context_type": ctype,
                    "context_value": cval,
                    "approval_status": rec.approval_status,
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
    ) -> OrganizationalContextRecord:
        rec = (
            await db.execute(
                select(OrganizationalContextRecord).where(OrganizationalContextRecord.id == record_id)
            )
        ).scalar_one_or_none()
        if not rec:
            raise ValueError(f"Organizational context record '{record_id}' not found.")
        if not is_admin:
            raise PermissionError("Only Administrators may approve or revoke organizational context records.")
        if actor_customer and actor_customer != "DEFAULT" and rec.customer != actor_customer:
            raise PermissionError("Cross-tenant organizational context modification denied.")

        act = str(action or "").upper().strip()
        if act == "APPROVE":
            rec.approval_status = "APPROVED"
            rec.verification_status = "VERIFIED"
            rec.approved_by = actor_username
            rec.approved_at = utc_now()
            rec.record_version += 1
        elif act in ("REJECT", "REVOKE"):
            rec.approval_status = "REVOKED" if act == "REVOKE" else "REJECTED"
            rec.verification_status = "REJECTED" if act == "REJECT" else rec.verification_status
            rec.approved_by = actor_username
            rec.approved_at = utc_now()
            rec.record_version += 1
        elif act in ("UNKNOWN", "MARK_UNKNOWN"):
            rec.approval_status = "UNKNOWN"
            rec.verification_status = "UNKNOWN"
            rec.approved_by = actor_username
            rec.approved_at = utc_now()
            rec.record_version += 1
        else:
            raise ValueError(f"Unsupported approval action '{action}'.")

        if reason:
            meta = dict(rec.metadata_json or {})
            meta["verification_reason"] = str(reason).strip()
            rec.metadata_json = meta

        db.add(rec)
        db.add(
            AuditLog(
                username=actor_username,
                action=f"ORG_CONTEXT_{act}",
                resource_type="ORGANIZATIONAL_CONTEXT",
                resource_id=rec.id,
                details={
                    "customer": rec.customer,
                    "context_type": rec.context_type,
                    "context_value": rec.context_value,
                    "record_version": rec.record_version,
                    "reason": reason,
                    "approval_status": rec.approval_status,
                    "verification_status": rec.verification_status,
                },
            )
        )
        await db.commit()
        await db.refresh(rec)
        cls.invalidate_tenant_cache(rec.customer)
        return rec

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
        rec = (
            await db.execute(
                select(OrganizationalContextRecord).where(OrganizationalContextRecord.id == record_id)
            )
        ).scalar_one_or_none()
        if not rec:
            raise ValueError(f"Organizational context record '{record_id}' not found.")
        if not is_admin:
            raise PermissionError("Only Administrators may update organizational context records.")
        if actor_customer and actor_customer != "DEFAULT" and rec.customer != actor_customer:
            raise PermissionError("Cross-tenant organizational context modification denied.")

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
            merged_meta.update(metadata_json)
            rec.metadata_json = merged_meta

        if rec.approval_status == "APPROVED":
            rec.approval_status = "PENDING"
            rec.verification_status = "PROPOSED"
            rec.approved_by = None
            rec.approved_at = None
        rec.record_version += 1

        db.add(rec)
        db.add(
            AuditLog(
                username=actor_username,
                action="ORG_CONTEXT_UPDATED",
                resource_type="ORGANIZATIONAL_CONTEXT",
                resource_id=rec.id,
                details={
                    "customer": rec.customer,
                    "context_type": rec.context_type,
                    "context_value": rec.context_value,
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
        if not is_admin and user_customer and user_customer != "DEFAULT":
            return [user_customer]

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
        Returns `context_status: "VERIFIED_MATCH"` or `"UNKNOWN"`.
        """
        tenant = str(customer or "DEFAULT").strip() or "DEFAULT"
        now = incident_timestamp or utc_now()

        if db is None:
            return {
                "tenant": tenant,
                "context_status": "UNKNOWN",
                "matched_records": [],
                "authorizes_activity": False,
                "summary": "Organizational context store unavailable; context status is UNKNOWN.",
            }

        # Strict tenant isolation: only query exact tenant
        rows = (
            await db.execute(
                select(OrganizationalContextRecord).where(
                    OrganizationalContextRecord.customer == tenant,
                    OrganizationalContextRecord.approval_status == "APPROVED",
                    OrganizationalContextRecord.verification_status == "VERIFIED",
                )
            )
        ).scalars().all()

        # Filter by allowed types and temporal validity
        allowed_set = {t.upper().strip() for t in allowed_context_types}
        ips = [str(x).strip() for x in (observed_entities.get("ips") or []) if x]
        domains = [str(x).strip().lower() for x in (observed_entities.get("domains") or []) if x]
        hosts = [str(x).strip().lower() for x in (observed_entities.get("hosts") or []) if x]
        users = [str(x).strip().lower() for x in (observed_entities.get("users") or []) if x]
        processes = [str(x).strip().lower() for x in (observed_entities.get("processes") or []) if x]
        ports = [str(x).strip() for x in (observed_entities.get("ports") or []) if x]
        rule_id = str(observed_entities.get("rule_id") or "").strip().lower()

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

            hit_reason = None
            if any(_ip_matches_pattern(ip, pat) for ip in ips):
                hit_reason = f"IP match ({pat})"
            elif any(_match_domain(d, pat) for d in domains if pat_l):
                hit_reason = f"Domain match ({pat})"
            elif any(_match_host(h, pat) for h in hosts if pat_l):
                hit_reason = f"Host match ({pat})"
            elif any(u == pat_l for u in users if pat_l):
                hit_reason = f"Identity/service account match ({pat})"
            elif any(_match_process_name(p, pat) for p in processes if pat_l):
                hit_reason = f"Software/tool match ({pat})"
            elif rec.context_type in ("MAINTENANCE_WINDOW", "CUSTOMER_EXCEPTION", "APPROVED_CONFIG_CHANGE", "SECURITY_POLICY"):
                meta_rule = str((rec.metadata_json or {}).get("rule_id") or "").strip().lower()
                if meta_rule and rule_id and meta_rule == rule_id:
                    hit_reason = f"Active {rec.context_type} for rule {rule_id}"
                elif pat_l == "*" or (rule_id and pat_l == rule_id):
                    hit_reason = f"Active {rec.context_type}"

            if hit_reason:
                rec_meta = rec.metadata_json if isinstance(rec.metadata_json, dict) else {}
                in_scope, scope_msg = _scope_allows_incident(
                    rec_meta, hosts=hosts, users=users, ips=ips, ports=ports, rule_id=rule_id
                )
                # INTERNAL_IP_RANGE, ASSET_INVENTORY, CRITICAL_ASSET, NETWORK_ZONE, PROHIBITED_SOFTWARE,
                # THREAT_CONTEXT, and SECURITY_POLICY provide enrichment, NOT automatic benign authorization!
                # Also, scoped records outside scope or requiring a change ticket do not blindly authorize.
                requires_ticket = bool(rec_meta.get("requires_change_ticket"))
                grants_auth = (
                    rec.context_type in _AUTH_ELIGIBLE_CONTEXT_TYPES
                    and in_scope
                    and not requires_ticket
                )
                if grants_auth:
                    authorizes_activity = True
                matched.append(
                    {
                        "id": rec.id,
                        "customer": rec.customer,
                        "context_type": rec.context_type,
                        "context_value": rec.context_value,
                        "source_system": rec.source_system,
                        "verification_status": rec.verification_status,
                        "approval_status": rec.approval_status,
                        "record_version": rec.record_version,
                        "in_scope": in_scope,
                        "scope_limitation": scope_msg or ("Requires verified change ticket" if requires_ticket else None),
                        "grants_authorization": grants_auth,
                        "match_reason": hit_reason,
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

        if not matched:
            return {
                "tenant": tenant,
                "context_status": "UNKNOWN",
                "authorization_state": "UNKNOWN",
                "context_version_hash": ctx_version_hash,
                "evaluated_at": now.isoformat() if hasattr(now, "isoformat") else str(now),
                "matched_records": [],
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
            "evaluated_at": now.isoformat() if hasattr(now, "isoformat") else str(now),
            "matched_records": matched,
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
            if not is_admin and actor_customer and actor_customer != "DEFAULT" and cust != actor_customer:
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
                )
                created += 1
                created_ids.append(rec.id)
            except ValueError as ve:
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

        # Aggregate verified observed inventory & LAN subnets per customer
        assets_by_key: Dict[Tuple[str, str], Dict[str, Any]] = {}
        lan_nets_by_key: Dict[Tuple[str, str], Dict[str, Any]] = {}
        manual_candidates: Dict[str, Dict[str, Any]] = {
            "AUTHORIZED_DNS_SERVER": {"customers": set(), "incidents": set(), "observed_candidates": set()},
            "AUTHORIZED_SCANNER": {"customers": set(), "incidents": set(), "observed_candidates": set()},
            "APPROVED_EXTERNAL_DESTINATION": {"customers": set(), "incidents": set(), "observed_candidates": set()},
            "AUTHORIZED_DATA_TRANSFER": {"customers": set(), "incidents": set(), "observed_candidates": set()},
            "APPROVED_CONFIG_CHANGE": {"customers": set(), "incidents": set(), "observed_candidates": set()},
            "MAINTENANCE_WINDOW": {"customers": set(), "incidents": set(), "observed_candidates": set()},
            "CUSTOMER_EXCEPTION": {"customers": set(), "incidents": set(), "observed_candidates": set()},
            "SECURITY_POLICY": {"customers": set(), "incidents": set(), "observed_candidates": set()},
        }

        cohort_customers: set = set()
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
                        {"customer": cust, "ip": rep_ip, "devnames": set(), "devids": set(), "incidents": set(), "sources": set()},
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
                            {"customer": cust, "ip": rept_ip, "devnames": set(), "devids": set(), "incidents": set(), "sources": set()},
                        )
                        if devname:
                            rec_a["devnames"].add(devname)
                        if devid:
                            rec_a["devids"].add(devid)
                        rec_a["incidents"].add(fid)
                        rec_a["sources"].add("VERIFIED_EVENT_ATTRIBUTES")

                src_ip = str(attrs.get("srcIpAddr") or attrs.get("srcip") or _raw_kv("srcip") or inc.source_ip or "").strip()
                dst_ip = str(attrs.get("destIpAddr") or attrs.get("dstip") or _raw_kv("dstip") or "").strip()
                src_role = str(attrs.get("srcintfrole") or _raw_kv("srcintfrole") or "").lower().strip()
                dst_role = str(attrs.get("dstintfrole") or _raw_kv("dstintfrole") or "").lower().strip()
                dst_port = str(attrs.get("destIpPort") or attrs.get("dstport") or _raw_kv("dstport") or "").strip()

                if src_role == "lan" and src_ip and _is_rfc1918(src_ip):
                    cidr = str(ipaddress.ip_network(f"{src_ip}/24", strict=False))
                    nk = (cust, cidr)
                    nrec = lan_nets_by_key.setdefault(
                        nk,
                        {"customer": cust, "cidr": cidr, "sample_ips": set(), "incidents": set(), "sources": set()},
                    )
                    nrec["sample_ips"].add(src_ip)
                    nrec["incidents"].add(fid)
                    nrec["sources"].add("FIREWALL_LAN_INTERFACE_TELEMETRY")
                if dst_role == "lan" and dst_ip and _is_rfc1918(dst_ip):
                    cidr = str(ipaddress.ip_network(f"{dst_ip}/24", strict=False))
                    nk = (cust, cidr)
                    nrec = lan_nets_by_key.setdefault(
                        nk,
                        {"customer": cust, "cidr": cidr, "sample_ips": set(), "incidents": set(), "sources": set()},
                    )
                    nrec["sample_ips"].add(dst_ip)
                    nrec["incidents"].add(fid)
                    nrec["sources"].add("FIREWALL_LAN_INTERFACE_TELEMETRY")

                # Collect observed candidates for manual authorization questions (never auto-approved)
                if "DNS" in rule_u or dst_port == "53":
                    manual_candidates["AUTHORIZED_DNS_SERVER"]["customers"].add(cust)
                    manual_candidates["AUTHORIZED_DNS_SERVER"]["incidents"].add(fid)
                    if src_ip:
                        manual_candidates["AUTHORIZED_DNS_SERVER"]["observed_candidates"].add(src_ip)
                if "SCAN" in rule_u:
                    manual_candidates["AUTHORIZED_SCANNER"]["customers"].add(cust)
                    manual_candidates["AUTHORIZED_SCANNER"]["incidents"].add(fid)
                    if src_ip:
                        manual_candidates["AUTHORIZED_SCANNER"]["observed_candidates"].add(src_ip)
                if "OUTBOUND_XFER" in rule_u or "LARGE_OUTBOUND" in rule_u:
                    manual_candidates["APPROVED_EXTERNAL_DESTINATION"]["customers"].add(cust)
                    manual_candidates["APPROVED_EXTERNAL_DESTINATION"]["incidents"].add(fid)
                    manual_candidates["AUTHORIZED_DATA_TRANSFER"]["customers"].add(cust)
                    manual_candidates["AUTHORIZED_DATA_TRANSFER"]["incidents"].add(fid)
                    if dst_ip:
                        manual_candidates["APPROVED_EXTERNAL_DESTINATION"]["observed_candidates"].add(dst_ip)
                        manual_candidates["AUTHORIZED_DATA_TRANSFER"]["observed_candidates"].add(dst_ip)
                if "CONFIG_CHANGE" in rule_u:
                    manual_candidates["APPROVED_CONFIG_CHANGE"]["customers"].add(cust)
                    manual_candidates["APPROVED_CONFIG_CHANGE"]["incidents"].add(fid)
                    manual_candidates["MAINTENANCE_WINDOW"]["customers"].add(cust)
                    manual_candidates["MAINTENANCE_WINDOW"]["incidents"].add(fid)
                    usr = str(attrs.get("user") or "").strip()
                    if usr:
                        manual_candidates["APPROVED_CONFIG_CHANGE"]["observed_candidates"].add(usr)
                if "VPN" in rule_u:
                    manual_candidates["MAINTENANCE_WINDOW"]["customers"].add(cust)
                    manual_candidates["MAINTENANCE_WINDOW"]["incidents"].add(fid)
                    manual_candidates["CUSTOMER_EXCEPTION"]["customers"].add(cust)
                    manual_candidates["CUSTOMER_EXCEPTION"]["incidents"].add(fid)
                if "DENY" in rule_u:
                    manual_candidates["SECURITY_POLICY"]["customers"].add(cust)
                    manual_candidates["SECURITY_POLICY"]["incidents"].add(fid)

        # Incorporate FortiSIEM CMDB devices & Domain includeRanges (if provided)
        for dev in (cmdb_devices or []):
            ip = str(dev.get("ip") or "").strip()
            org = str(dev.get("organization") or "").strip()
            if not ip:
                continue
            target_custs = [org] if (org and org in cohort_customers) else (sorted(cohort_customers) if org in ("", "GLOBAL", "DEFAULT") else [])
            for cust in target_custs:
                ak = (cust, ip)
                rec_a = assets_by_key.setdefault(
                    ak,
                    {"customer": cust, "ip": ip, "devnames": set(), "devids": set(), "incidents": set(), "sources": set()},
                )
                if dev.get("name"):
                    rec_a["devnames"].add(str(dev["name"]))
                rec_a["sources"].add("FORTISIEM_CMDB_DEVICE_INVENTORY")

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
                            {"customer": dname, "cidr": tok, "sample_ips": set(), "incidents": set(), "sources": set()},
                        )
                        nrec["sources"].add("FORTISIEM_DOMAIN_INCLUDE_RANGE")

        proposals: List[Dict[str, Any]] = []
        for (cust, ip), a in sorted(assets_by_key.items()):
            dnames = sorted(a["devnames"])
            dname_lbl = ", ".join(dnames) if dnames else f"Reporting Device {ip}"
            proposals.append({
                "customer": cust,
                "context_type": "ASSET_INVENTORY",
                "context_value": f"{dname_lbl} ({ip})",
                "match_pattern": ip,
                "description": (
                    f"Proposed observed device/firewall inventory ({dname_lbl}) from verified telemetry/CMDB "
                    f"for incidents {sorted(a['incidents']) or ['CMDB']}. Requires human verification; does not authorize traffic."
                ),
                "source_system": "+".join(sorted(a["sources"])),
                "verification_status": "PROPOSED",
                "approval_status": "PENDING",
                "metadata_json": {
                    "auto_discovered": True,
                    "requires_human_verification": True,
                    "grants_authorization": False,
                    "provenance_sources": sorted(a["sources"]),
                    "observed_incident_ids": sorted(a["incidents"]),
                    "device_names": dnames,
                    "device_ids": sorted(a["devids"]),
                },
            })

        for (cust, cidr), n in sorted(lan_nets_by_key.items()):
            proposals.append({
                "customer": cust,
                "context_type": "INTERNAL_IP_RANGE",
                "context_value": f"Observed LAN Subnet {cidr}",
                "match_pattern": cidr,
                "description": (
                    f"Proposed RFC1918 LAN subnet {cidr} observed on srcintfrole/dstintfrole=lan "
                    f"(sample hosts: {', '.join(sorted(n['sample_ips'])[:5]) or 'N/A'}; incidents: {', '.join(sorted(n['incidents']))}). "
                    f"Requires human verification of actual subnet mask; does not authorize activity."
                ),
                "source_system": "+".join(sorted(n["sources"])),
                "verification_status": "PROPOSED",
                "approval_status": "PENDING",
                "metadata_json": {
                    "auto_discovered": True,
                    "requires_human_verification": True,
                    "grants_authorization": False,
                    "provenance_sources": sorted(n["sources"]),
                    "observed_incident_ids": sorted(n["incidents"]),
                    "sample_lan_ips": sorted(n["sample_ips"]),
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
        for ctype, info in manual_candidates.items():
            if info["incidents"]:
                missing_manual.append({
                    "context_type": ctype,
                    "customers": sorted(info["customers"]),
                    "needed_for_incidents": sorted(info["incidents"]),
                    "observed_candidates_requiring_human_confirmation": sorted(info["observed_candidates"])[:15],
                    "auto_discovery_possible": False,
                })

        return {
            "cohort_key": cohort_key,
            "customers": sorted(cohort_customers),
            "proposed_count": len(proposals),
            "persisted_new_count": len(created_records),
            "skipped_duplicates": skipped_duplicates,
            "proposals": proposals,
            "created_records": created_records,
            "missing_manual_context_required": missing_manual,
            "errors": errors,
        }
