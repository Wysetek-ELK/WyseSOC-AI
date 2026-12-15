"""
Phase 2 — Tenant Environment Profile Service (Facade over OrganizationalContextRecord).

Design Principles:
- Reuses `OrganizationalContextRecord` (`ais32_organizational_contexts`) as the single authoritative
  store — zero duplicate intelligence registries and zero Alembic DDL changes required.
- Supports customer onboarding BEFORE or AFTER incident ingestion.
- Only tenant identity + verified FortiSIEM organization mapping are mandatory.
- Optional intelligence domains never block investigation execution.
- Preserves existing records (including legacy inventory/policy/IP rows lacking structured provenance)
  without automatically promoting inventory into explicit organizational authorization.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ais32_intelligence import ManualActionItem, OrganizationalContextRecord
from app.models.incident import Incident
from app.services.dependency_resolution_service import is_valid_tenant_scope
from app.services.organizational_context_service import (
    OrganizationalContextService,
    _compute_dedup_hash,
)
from app.services.tenant_discovery_service import TenantDiscoveryService
from app.services.tenant_scope import effective_tenant_scope, enforce_customer_access, is_platform_admin
from app.utils.datetime_utils import to_naive_utc, utc_now

_DOMAIN_CONTEXT_TYPES: Dict[str, Tuple[str, ...]] = {
    "internal_networks": ("INTERNAL_IP_RANGE", "NETWORK_ZONE", "ISP_TELECOM_INFRASTRUCTURE"),
    "assets": ("ASSET_INVENTORY", "CRITICAL_ASSET", "SERVER_CLASSIFICATION", "DEVICE_OWNERSHIP"),
    "security_infrastructure": (
        "AUTHORIZED_SCANNER",
        "SECURITY_ASSESSMENT_SYSTEM",
        "TRUSTED_INTEGRATION",
        "SECURITY_POLICY",
        "AUTHORIZED_DNS_SERVER",
        "BACKUP_MONITORING_SYSTEM",
    ),
    "identity_and_business": (
        "IDENTITY_INFO",
        "SERVICE_ACCOUNT",
        "AUTOMATED_PROCESS",
        "AUTHORIZED_APPLICATION",
        "AUTHORIZED_SERVICE",
        "APPROVED_SOFTWARE",
        "APPROVED_SAAS_SERVICE",
        "CUSTOMER_EXCEPTION",
        "TENANT_PROFILE_METADATA",
    ),
    "approved_activities": (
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
    ),
}

_PLAIN_CATEGORY_LABELS = {
    "VERIFIED_INVENTORY": "Verified Inventory (Informational)",
    "OBSERVED_ACTIVITY": "Observed Activity (Unverified)",
    "CONFIGURED_TECHNICAL_PERMISSION": "Configured Technical Permission (Firewall / Policy)",
    "EXPLICIT_AUTHORIZATION": "Explicit Organizational Authorization",
}


class TenantEnvironmentProfileService:
    """Logical Tenant Environment Profile facade over OrganizationalContextRecord."""

    @staticmethod
    def _record_to_profile_item(rec: OrganizationalContextRecord, *, now_dt: datetime) -> Dict[str, Any]:
        meta = dict(rec.metadata_json or {})
        ep_cat = OrganizationalContextService.classify_epistemic_category(rec.context_type, meta, rec.source_system)
        auth_cls = OrganizationalContextService.classify_authorization_classification(rec.context_type, meta)
        prov_ok, prov_reason = OrganizationalContextService.has_verified_structured_provenance(rec)
        vu = to_naive_utc(rec.valid_until)
        is_expired = bool(vu is not None and vu <= now_dt)
        prov_dict = meta.get("evidence_provenance") if isinstance(meta.get("evidence_provenance"), dict) else {}
        return {
            "id": rec.id,
            "customer": rec.customer,
            "context_type": rec.context_type,
            "context_value": rec.context_value,
            "match_pattern": rec.match_pattern,
            "description": rec.description,
            "source_system": rec.source_system,
            "epistemic_category": ep_cat,
            "epistemic_label": _PLAIN_CATEGORY_LABELS.get(ep_cat, ep_cat),
            "authorization_classification": auth_cls,
            "grants_authorization": bool(
                auth_cls == "EXPLICIT_AUTHORIZATION"
                and rec.approval_status == "APPROVED"
                and rec.verification_status == "VERIFIED"
                and prov_ok
                and not is_expired
            ),
            "has_verified_provenance": prov_ok,
            "provenance_note": prov_reason,
            "verification_status": rec.verification_status,
            "approval_status": rec.approval_status,
            "approved_by": rec.approved_by,
            "approved_at": rec.approved_at.isoformat() if rec.approved_at else None,
            "valid_from": rec.valid_from.isoformat() if rec.valid_from else None,
            "valid_until": rec.valid_until.isoformat() if rec.valid_until else None,
            "is_expired": is_expired,
            "record_version": int(rec.record_version or 1),
            "evidence_reference": prov_dict.get("evidence_reference") or meta.get("evidence_reference") or meta.get("supporting_evidence") or rec.source_system,
            "asset_roles": list(meta.get("asset_roles") or []),
            "allowed_rules": list(meta.get("allowed_rules") or []),
            "allowed_targets": list(meta.get("allowed_targets") or []),
            "allowed_ports": list(meta.get("allowed_ports") or meta.get("observed_ports") or []),
            "last_discovered_at": meta.get("last_discovered_at"),
            "updated_at": rec.updated_at.isoformat() if rec.updated_at else None,
        }

    @classmethod
    async def list_tenant_profiles_summary(
        cls,
        db: AsyncSession,
        *,
        current_user: Any,
    ) -> Dict[str, Any]:
        scope = effective_tenant_scope(current_user)
        org_customers = set(
            (await db.execute(select(OrganizationalContextRecord.customer).distinct())).scalars().all()
        )
        inc_customers = set(
            (await db.execute(select(Incident.customer).distinct())).scalars().all()
        )
        all_tenants = sorted(
            {
                str(c).strip()
                for c in (org_customers | inc_customers)
                if c and str(c).strip() and str(c).strip().upper() not in ("GLOBAL", "ALL", "UNKNOWN", "UNASSIGNED", "AMBIGUOUS_OWNERSHIP")
            }
        )
        if scope is not None:
            all_tenants = [t for t in all_tenants if t == scope]

        summaries: List[Dict[str, Any]] = []
        for cust in all_tenants:
            prof = await cls.get_tenant_environment_profile(db, customer=cust, current_user=current_user)
            ov = prof["overview"]
            summaries.append({
                "customer": cust,
                "fortisiem_org_mapped": ov["mandatory_configuration"]["fortisiem_org_mapped"],
                "fortisiem_org_name": ov["mandatory_configuration"]["fortisiem_org_name"],
                "investigation_ready": ov["investigation_ready"],
                "completeness_percent": ov["profile_completeness"]["overall_percent"],
                "total_records": ov["verified_vs_observed"]["total_records"],
                "explicit_authorizations": ov["verified_vs_observed"]["explicit_authorizations_verified"],
                "pending_decisions": ov["required_administrator_decisions_count"],
                "incident_count": ov["incident_count"],
                "last_discovery_timestamp": ov["last_discovery_timestamp"],
                "refresh_status": ov["refresh_status"],
            })
        return {"total": len(summaries), "tenants": summaries}

    @classmethod
    async def upsert_tenant_profile(
        cls,
        db: AsyncSession,
        *,
        customer: str,
        fortisiem_org_name: str,
        fortisiem_org_id: Optional[str] = None,
        fortisiem_domain_verified: bool = True,
        business_hours: Optional[str] = None,
        timezone_name: Optional[str] = "UTC",
        locations: Optional[List[str]] = None,
        operational_environment: Optional[str] = None,
        internal_ip_ranges: Optional[List[str]] = None,
        network_zones: Optional[List[str]] = None,
        critical_assets: Optional[List[str]] = None,
        vulnerability_scanners: Optional[List[str]] = None,
        firewalls_and_edr: Optional[List[str]] = None,
        identity_accounts: Optional[List[str]] = None,
        business_applications: Optional[List[str]] = None,
        security_policies: Optional[List[str]] = None,
        actor_username: str = "admin",
        actor_customer: Optional[str] = None,
        is_admin: bool = True,
    ) -> Dict[str, Any]:
        """
        Creates or updates a Tenant Environment Profile before or after incident ingestion.
        Mandatory fields: tenant identity (`customer`) and verified FortiSIEM org mapping.
        Optional fields create non-authorizing inventory/pending entries in `OrganizationalContextRecord`.
        """
        raw_cust = str(customer or "").strip()
        norm_scope, scope_ok = is_valid_tenant_scope(raw_cust)
        if not raw_cust or not scope_ok or norm_scope.upper() in ("GLOBAL", "ALL", "AMBIGUOUS_OWNERSHIP", "UNASSIGNED"):
            raise ValueError(f"Invalid tenant identity '{customer}'.")
        if not str(fortisiem_org_name or "").strip():
            raise ValueError("fortisiem_org_name is mandatory for Tenant Environment Profile onboarding.")
        if not is_admin:
            raise PermissionError("Only Administrators may onboard or update Tenant Environment Profiles.")
        OrganizationalContextService._enforce_actor_tenant_access(
            is_admin=is_admin,
            actor_customer=actor_customer,
            target_customer=raw_cust,
            action_label="tenant environment profile onboarding",
        )

        now = utc_now()
        now_iso = now.isoformat()
        existing_meta = (
            await db.execute(
                select(OrganizationalContextRecord).where(
                    OrganizationalContextRecord.customer == raw_cust,
                    OrganizationalContextRecord.context_type == "TENANT_PROFILE_METADATA",
                )
            )
        ).scalar_one_or_none()

        meta_payload = dict(existing_meta.metadata_json or {}) if existing_meta else {}
        meta_payload.update({
            "grants_authorization": False,
            "epistemic_category": "VERIFIED_INVENTORY",
            "fortisiem_org_id": str(fortisiem_org_id or "").strip() or None,
            "fortisiem_org_name": str(fortisiem_org_name).strip(),
            "fortisiem_domain_verified": bool(fortisiem_domain_verified),
            "business_hours": str(business_hours or meta_payload.get("business_hours") or "08:00-18:00").strip(),
            "timezone": str(timezone_name or meta_payload.get("timezone") or "UTC").strip(),
            "locations": [str(x).strip() for x in (locations if locations is not None else (meta_payload.get("locations") or [])) if str(x).strip()],
            "operational_environment": str(operational_environment or meta_payload.get("operational_environment") or "Production").strip(),
            "last_verification_timestamp": now_iso,
            "refresh_status": meta_payload.get("refresh_status") or "READY",
        })

        if existing_meta is None:
            dhash = _compute_dedup_hash(raw_cust, "TENANT_PROFILE_METADATA", f"Tenant Profile ({raw_cust})", raw_cust)
            rec = OrganizationalContextRecord(
                customer=raw_cust,
                context_type="TENANT_PROFILE_METADATA",
                context_value=f"Tenant Profile: {raw_cust} ({fortisiem_org_name.strip()})",
                match_pattern=raw_cust,
                dedup_hash=dhash,
                description=f"Tenant Environment Profile metadata mapped to FortiSIEM org '{fortisiem_org_name.strip()}'.",
                source_system="TENANT_ENVIRONMENT_PROFILE",
                verification_status="VERIFIED",
                approval_status="APPROVED",
                approved_by=actor_username,
                approved_at=now,
                record_version=1,
                metadata_json=meta_payload,
                created_by=actor_username,
            )
            db.add(rec)
            await db.flush()
            db.add(
                OrganizationalContextService._build_signed_audit_log(
                    username=actor_username,
                    action="TENANT_PROFILE_ONBOARDED",
                    resource_id=rec.id,
                    details={"customer": raw_cust, "fortisiem_org_name": fortisiem_org_name.strip()},
                )
            )
        else:
            existing_meta.context_value = f"Tenant Profile: {raw_cust} ({fortisiem_org_name.strip()})"
            existing_meta.description = f"Tenant Environment Profile metadata mapped to FortiSIEM org '{fortisiem_org_name.strip()}'."
            existing_meta.metadata_json = meta_payload
            existing_meta.record_version += 1
            existing_meta.approved_by = actor_username
            existing_meta.approved_at = now
            db.add(existing_meta)
            db.add(
                OrganizationalContextService._build_signed_audit_log(
                    username=actor_username,
                    action="TENANT_PROFILE_UPDATED",
                    resource_id=existing_meta.id,
                    details={"customer": raw_cust, "fortisiem_org_name": fortisiem_org_name.strip(), "record_version": existing_meta.record_version},
                )
            )

        await db.commit()

        # Optionally seed non-authorizing inventory / pending tool candidates without duplicating
        optional_seeds = [
            ("INTERNAL_IP_RANGE", internal_ip_ranges or [], True, {"epistemic_category": "VERIFIED_INVENTORY", "grants_authorization": False}),
            ("NETWORK_ZONE", network_zones or [], True, {"epistemic_category": "VERIFIED_INVENTORY", "grants_authorization": False}),
            ("CRITICAL_ASSET", critical_assets or [], True, {"epistemic_category": "VERIFIED_INVENTORY", "grants_authorization": False}),
            ("ASSET_INVENTORY", firewalls_and_edr or [], True, {"epistemic_category": "VERIFIED_INVENTORY", "grants_authorization": False, "asset_roles": ["SECURITY_INFRASTRUCTURE"]}),
            ("IDENTITY_INFO", identity_accounts or [], True, {"epistemic_category": "VERIFIED_INVENTORY", "grants_authorization": False}),
            ("AUTHORIZED_APPLICATION", business_applications or [], False, {"epistemic_category": "OBSERVED_ACTIVITY", "grants_authorization": False}),
            ("SECURITY_POLICY", security_policies or [], True, {"epistemic_category": "CONFIGURED_TECHNICAL_PERMISSION", "grants_authorization": False}),
            ("AUTHORIZED_SCANNER", vulnerability_scanners or [], False, {"epistemic_category": "OBSERVED_ACTIVITY", "grants_authorization": False}),
        ]
        seeded_count = 0
        for ctype, vals, is_non_auth_inventory, extra_meta in optional_seeds:
            for val in vals:
                v_clean = str(val or "").strip()
                if not v_clean:
                    continue
                try:
                    await OrganizationalContextService.create_context_record(
                        db,
                        customer=raw_cust,
                        context_type=ctype,
                        context_value=v_clean,
                        match_pattern=v_clean,
                        description=f"Onboarded via Tenant Environment Profile for '{raw_cust}'.",
                        source_system="TENANT_ENVIRONMENT_PROFILE",
                        metadata_json=extra_meta,
                        created_by=actor_username,
                        auto_approve=is_non_auth_inventory,
                        is_admin=is_admin,
                        verification_status=None if is_non_auth_inventory else "PROPOSED",
                    )
                    seeded_count += 1
                except ValueError:
                    pass

        OrganizationalContextService.invalidate_tenant_cache(raw_cust)
        return {
            "customer": raw_cust,
            "fortisiem_org_name": fortisiem_org_name.strip(),
            "fortisiem_org_id": fortisiem_org_id,
            "fortisiem_domain_verified": bool(fortisiem_domain_verified),
            "seeded_optional_records": seeded_count,
            "status": "ONBOARDED",
        }

    @classmethod
    async def get_tenant_environment_profile(
        cls,
        db: AsyncSession,
        *,
        customer: str,
        current_user: Any,
    ) -> Dict[str, Any]:
        if not is_platform_admin(current_user):
            enforce_customer_access(current_user, customer, resource_label="tenant environment profile")
        cust = str(customer or "").strip()
        if not cust:
            raise ValueError("customer must not be empty.")

        now_dt = to_naive_utc(utc_now())
        rows = list(
            (
                await db.execute(
                    select(OrganizationalContextRecord).where(
                        OrganizationalContextRecord.customer == cust,
                    )
                )
            ).scalars().all()
        )
        inc_count = int(
            (
                await db.execute(
                    select(func.count(Incident.id)).where(Incident.customer == cust)
                )
            ).scalar()
            or 0
        )

        profile_meta_rec = next(
            (r for r in rows if str(r.context_type or "").upper() == "TENANT_PROFILE_METADATA"),
            None,
        )
        p_meta = dict(profile_meta_rec.metadata_json or {}) if profile_meta_rec else {}
        fsi_org_name = str(p_meta.get("fortisiem_org_name") or (cust if inc_count > 0 or rows else "")).strip()
        fsi_org_mapped = bool(p_meta.get("fortisiem_org_name") or (cust in ("Demo-SOC", "GDC_NOC", "Super") and rows))

        items = [cls._record_to_profile_item(r, now_dt=now_dt) for r in rows]
        non_meta_items = [it for it in items if it["context_type"] != "TENANT_PROFILE_METADATA"]

        by_epistemic = {
            "VERIFIED_INVENTORY": 0,
            "OBSERVED_ACTIVITY": 0,
            "CONFIGURED_TECHNICAL_PERMISSION": 0,
            "EXPLICIT_AUTHORIZATION": 0,
        }
        verified_count = 0
        observed_pending_count = 0
        explicit_auth_verified = 0
        legacy_revalidation_count = 0
        expired_count = 0
        sources_seen: Set[str] = set()
        last_ver_ts: Optional[str] = p_meta.get("last_verification_timestamp")
        last_disc_ts: Optional[str] = p_meta.get("last_discovery_timestamp")

        for it in non_meta_items:
            ep = it["epistemic_category"]
            by_epistemic[ep] = by_epistemic.get(ep, 0) + 1
            if it["source_system"]:
                sources_seen.add(it["source_system"])
            if it["is_expired"]:
                expired_count += 1
            if it["approval_status"] == "APPROVED" and it["verification_status"] == "VERIFIED":
                verified_count += 1
                if it["grants_authorization"]:
                    explicit_auth_verified += 1
                elif it["authorization_classification"] == "EXPLICIT_AUTHORIZATION" and not it["has_verified_provenance"]:
                    legacy_revalidation_count += 1
                if it["approved_at"] and (not last_ver_ts or it["approved_at"] > last_ver_ts):
                    last_ver_ts = it["approved_at"]
            else:
                observed_pending_count += 1
            if it["last_discovered_at"] and (not last_disc_ts or str(it["last_discovered_at"]) > last_disc_ts):
                last_disc_ts = str(it["last_discovered_at"])

        internal_networks = [it for it in non_meta_items if it["context_type"] in _DOMAIN_CONTEXT_TYPES["internal_networks"]]
        assets = [it for it in non_meta_items if it["context_type"] in _DOMAIN_CONTEXT_TYPES["assets"]]
        security_infra = [it for it in non_meta_items if it["context_type"] in _DOMAIN_CONTEXT_TYPES["security_infrastructure"]]
        identity_biz = [it for it in non_meta_items if it["context_type"] in _DOMAIN_CONTEXT_TYPES["identity_and_business"] and it["context_type"] != "TENANT_PROFILE_METADATA"]
        approved_activities = [
            it for it in non_meta_items
            if it["context_type"] in _DOMAIN_CONTEXT_TYPES["approved_activities"]
        ]

        review_queue = await OrganizationalContextService.build_authorization_review_queue(db, customer=cust)
        open_ma_rows = (
            await db.execute(
                select(ManualActionItem).where(
                    ManualActionItem.customer == cust,
                    ManualActionItem.status == "OPEN",
                )
            )
        ).scalars().all()

        health = TenantDiscoveryService.detect_cidr_overlaps_and_staleness(rows, now=now_dt)

        # Completeness calculation (mandatory + recommended + optional)
        mandatory_checks = [bool(cust), bool(fsi_org_mapped)]
        recommended_checks = [
            any(it["context_type"] == "INTERNAL_IP_RANGE" for it in internal_networks),
            any(it["context_type"] == "NETWORK_ZONE" for it in internal_networks),
        ]
        optional_checks = [
            len(assets) > 0,
            any(it["context_type"] in ("AUTHORIZED_SCANNER", "SECURITY_ASSESSMENT_SYSTEM") for it in security_infra),
            any(it["context_type"] == "SECURITY_POLICY" for it in security_infra),
            len(identity_biz) > 0,
            any(it["context_type"] in ("MAINTENANCE_WINDOW", "AUTHORIZED_TESTING_WINDOW") for it in approved_activities),
            explicit_auth_verified > 0,
        ]
        all_checks = mandatory_checks + recommended_checks + optional_checks
        overall_pct = round((sum(1 for c in all_checks if c) / len(all_checks)) * 100.0, 1)

        missing_info: List[str] = []
        if not fsi_org_mapped:
            missing_info.append("Verified FortiSIEM organization mapping not explicitly configured.")
        if not recommended_checks[0]:
            missing_info.append("Recommended: Internal IP ranges not yet configured.")
        if not recommended_checks[1]:
            missing_info.append("Recommended: Network zones not yet configured.")
        if not optional_checks[0]:
            missing_info.append("Optional: Asset inventory / critical infrastructure not populated.")
        if not optional_checks[1]:
            missing_info.append("Optional: Vulnerability scanner inventory not configured.")
        if legacy_revalidation_count > 0:
            missing_info.append(
                f"{legacy_revalidation_count} legacy authorization record(s) lack structured provenance and do not grant activity authorization."
            )

        required_decisions = review_queue.get("items") or []
        return {
            "customer": cust,
            "overview": {
                "tenant_identity": cust,
                "mandatory_configuration": {
                    "tenant_identity_valid": True,
                    "fortisiem_org_mapped": fsi_org_mapped,
                    "fortisiem_org_id": p_meta.get("fortisiem_org_id"),
                    "fortisiem_org_name": fsi_org_name or None,
                    "fortisiem_domain_verified": bool(p_meta.get("fortisiem_domain_verified", fsi_org_mapped)),
                },
                "investigation_ready": True,  # Incomplete optional fields never block investigations
                "onboarded_before_ingestion": inc_count == 0 and profile_meta_rec is not None,
                "incident_count": inc_count,
                "profile_completeness": {
                    "overall_percent": overall_pct,
                    "mandatory_complete": all(mandatory_checks),
                    "recommended_complete_count": sum(1 for c in recommended_checks if c),
                    "recommended_total": len(recommended_checks),
                    "optional_complete_count": sum(1 for c in optional_checks if c),
                    "optional_total": len(optional_checks),
                },
                "verified_vs_observed": {
                    "total_records": len(non_meta_items),
                    "verified_records": verified_count,
                    "observed_or_pending_records": observed_pending_count,
                    "explicit_authorizations_verified": explicit_auth_verified,
                    "legacy_revalidation_required": legacy_revalidation_count,
                    "expired_records": expired_count,
                    "by_epistemic_category": by_epistemic,
                },
                "source_provenance": sorted(sources_seen),
                "last_discovery_timestamp": last_disc_ts,
                "last_verification_timestamp": last_ver_ts,
                "refresh_status": p_meta.get("refresh_status") or ("DISCOVERED" if last_disc_ts else "NOT_RUN"),
                "missing_information": missing_info,
                "required_administrator_decisions_count": len(required_decisions) + len(open_ma_rows),
            },
            "internal_networks": {
                "items": internal_networks,
                "cidr_overlaps": health["cidr_overlaps"],
            },
            "assets": {
                "items": assets,
                "critical_count": sum(1 for it in assets if it["context_type"] == "CRITICAL_ASSET"),
            },
            "security_infrastructure": {
                "items": security_infra,
                "vulnerability_scanners": [it for it in security_infra if it["context_type"] in ("AUTHORIZED_SCANNER", "SECURITY_ASSESSMENT_SYSTEM")],
                "security_policies": [it for it in security_infra if it["context_type"] == "SECURITY_POLICY"],
            },
            "identity_and_business_context": {
                "business_hours": p_meta.get("business_hours") or "Not configured",
                "timezone": p_meta.get("timezone") or "UTC",
                "locations": list(p_meta.get("locations") or []),
                "operational_environment": p_meta.get("operational_environment") or "Production",
                "items": identity_biz,
            },
            "approved_activities": {
                "items": approved_activities,
                "verified_authorizing_count": sum(1 for it in approved_activities if it["grants_authorization"]),
                "maintenance_windows": [it for it in approved_activities if it["context_type"] in ("MAINTENANCE_WINDOW", "AUTHORIZED_TESTING_WINDOW")],
            },
            "discovery_and_verification": {
                "supported_sources": list(TenantDiscoveryService.SUPPORTED_DISCOVERY_SOURCES),
                "sources_used": list(p_meta.get("last_discovery_sources") or sorted(sources_seen)),
                "last_discovery_timestamp": last_disc_ts,
                "last_verification_timestamp": last_ver_ts,
                "refresh_status": p_meta.get("refresh_status") or "READY",
                "conflicts_and_staleness": health,
            },
            "required_actions": {
                "assisted_proposals": required_decisions,
                "open_manual_actions_count": len(open_ma_rows),
                "open_manual_actions": [
                    {
                        "action_id": ma.action_id,
                        "category": ma.category,
                        "priority": ma.priority,
                        "title": ma.title,
                        "incident_coverage_impact": ma.incident_coverage_impact,
                        "status": ma.status,
                    }
                    for ma in open_ma_rows[:30]
                ],
            },
        }

    @classmethod
    async def build_compact_incident_profile_context(
        cls,
        db: AsyncSession,
        *,
        customer: str,
    ) -> Dict[str, Any]:
        """
        Returns a tiny, prompt-safe Tenant Environment Profile summary for Agent 1/2
        without injecting entire customer profiles into prompts.
        """
        cust = str(customer or "").strip() or "DEFAULT"
        rows = list(
            (
                await db.execute(
                    select(OrganizationalContextRecord).where(
                        OrganizationalContextRecord.customer == cust,
                    )
                )
            ).scalars().all()
        )
        profile_meta = next((r for r in rows if r.context_type == "TENANT_PROFILE_METADATA"), None)
        p_meta = dict(profile_meta.metadata_json or {}) if profile_meta else {}
        non_meta = [r for r in rows if r.context_type != "TENANT_PROFILE_METADATA"]
        return {
            "tenant": cust,
            "profile_configured": profile_meta is not None or len(non_meta) > 0,
            "fortisiem_org_name": p_meta.get("fortisiem_org_name"),
            "timezone": p_meta.get("timezone") or "UTC",
            "inventory_count": sum(
                1 for r in non_meta
                if OrganizationalContextService.classify_epistemic_category(r.context_type, r.metadata_json, r.source_system) == "VERIFIED_INVENTORY"
            ),
            "policy_count": sum(1 for r in non_meta if r.context_type == "SECURITY_POLICY"),
            "verified_auth_count": sum(
                1 for r in non_meta
                if r.approval_status == "APPROVED"
                and r.verification_status == "VERIFIED"
                and OrganizationalContextService.classify_authorization_classification(r.context_type, r.metadata_json) == "EXPLICIT_AUTHORIZATION"
                and OrganizationalContextService.has_verified_structured_provenance(r)[0]
            ),
            "cache_version": OrganizationalContextService.get_tenant_cache_version(cust),
        }
