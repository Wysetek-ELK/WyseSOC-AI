"""
Phase 2 — Continuous Tenant-Scoped Automated Organizational Context Discovery.

Reuses authoritative sources without creating a duplicate intelligence registry:
- FortiSIEM CMDB & Domain inventory (only when explicitly authorized and within API limits)
- Device inventory & existing OrganizationalContextRecord entries
- Imported Rule XML & verified RuleDependency memberships (never fabricated)
- Incident, IncidentEvent, and EvidencePreservationSnapshot metadata (excluding protected HOLDOUT/PILOT cohorts)

Security & Epistemic Invariants:
- Fail-closed tenant scope (rejects invalid/ambiguous tenants).
- Discovery NEVER grants EXPLICIT_AUTHORIZATION automatically.
- Identical private (RFC 1918) IPs across distinct tenants remain strictly isolated per tenant.
- Incremental, watermarked, idempotent, deduplicated, conflict-aware, and stale/expiry-aware.
"""

from __future__ import annotations

import ipaddress
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.ais32_intelligence import OrganizationalContextRecord
from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
from app.models.four_agent import EvidencePreservationSnapshot
from app.models.incident import Incident
from app.models.rule import Rule
from app.models.rule_versioning import RuleDependency
from app.services.dependency_resolution_service import is_valid_tenant_scope
from app.services.organizational_context_service import (
    OrganizationalContextService,
    _compute_dedup_hash,
)
from app.utils.datetime_utils import to_naive_utc, utc_now

_PROTECTED_COHORT_KEYS = frozenset({
    "AIS_3_3_PILOT_COHORT",
    "AIS_4_2_INDEPENDENT_HOLDOUT",
    "AIS_2_6E_FROZEN_20",
})


def is_protected_cohort(cohort_key: Optional[str], is_frozen: Optional[bool] = None) -> bool:
    """
    Returns True for protected HOLDOUT and PILOT benchmark cohorts that MUST NEVER
    be used for development optimization, discovery learning, or tuning.
    """
    key_u = str(cohort_key or "").upper().strip()
    if key_u in _PROTECTED_COHORT_KEYS:
        return True
    if "PILOT" in key_u or "AIS_4_2_INDEPENDENT" in key_u:
        return True
    if "HOLDOUT" in key_u and key_u != "AIS_3_0_INDEPENDENT_HOLDOUT_100":
        return True
    if is_frozen and ("HOLDOUT" in key_u and key_u != "AIS_3_0_INDEPENDENT_HOLDOUT_100"):
        return True
    return False


def _is_rfc1918(ip_str: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str.strip())
        return ip_obj.version == 4 and ip_obj.is_private and not ip_obj.is_loopback and not ip_obj.is_link_local
    except ValueError:
        return False


def _parse_network_safe(pattern: str) -> Optional[ipaddress._BaseNetwork]:
    raw = str(pattern or "").strip()
    if not raw:
        return None
    try:
        if "/" in raw:
            return ipaddress.ip_network(raw, strict=False)
        ip_obj = ipaddress.ip_address(raw)
        prefix = 32 if ip_obj.version == 4 else 128
        return ipaddress.ip_network(f"{ip_obj}/{prefix}", strict=False)
    except ValueError:
        return None


def _raw_kv(raw_txt: str, key: str) -> str:
    m = re.search(rf'\b{key}=(?:"([^"]+)"|([^\s"]+))', raw_txt, re.IGNORECASE)
    return str(m.group(1) or m.group(2) or "").strip() if m else ""


class TenantDiscoveryService:
    """
    Continuous, incremental, tenant-scoped organizational intelligence discovery
    and conflict/expiry analyzer backed by `OrganizationalContextRecord`.
    """

    SUPPORTED_DISCOVERY_SOURCES = (
        "EXISTING_ORG_CONTEXT",
        "INCIDENT_AND_EVENT_TELEMETRY",
        "EVIDENCE_PRESERVATION_SNAPSHOTS",
        "IMPORTED_RULE_XML",
        "VERIFIED_RULE_DEPENDENCIES",
        "FORTISIEM_CMDB_DEVICES",
        "FORTISIEM_DOMAIN_CONFIG",
        "FORTISIEM_REFERENCE_LISTS",
    )

    @classmethod
    async def _protected_incident_db_ids(cls, db: AsyncSession) -> Set[str]:
        """Collects incident DB IDs exclusively belonging to protected HOLDOUT/PILOT cohorts."""
        cohorts = (await db.execute(select(BenchmarkCohort))).scalars().all()
        protected_cohort_ids = [
            c.id for c in cohorts if is_protected_cohort(c.cohort_key, getattr(c, "is_frozen", None))
        ]
        if not protected_cohort_ids:
            return set()
        rows = (
            await db.execute(
                select(BenchmarkCohortItem.incident_db_id).where(
                    BenchmarkCohortItem.cohort_id.in_(protected_cohort_ids),
                    BenchmarkCohortItem.incident_db_id.is_not(None),
                )
            )
        ).scalars().all()
        return {str(r) for r in rows if r}

    @classmethod
    def detect_cidr_overlaps_and_staleness(
        cls,
        records: List[OrganizationalContextRecord],
        *,
        now: Optional[datetime] = None,
        stale_after_days: int = 30,
    ) -> Dict[str, Any]:
        """
        Inspects a tenant's `OrganizationalContextRecord` rows for:
        - Intra-tenant CIDR overlaps (`ip_network.overlaps()`)
        - Expired records (`valid_until <= now`) and expiring soon (`<= 7d`)
        - Stale auto-discovered records (`last_discovered_at < now - stale_after_days`)
        """
        now_dt = to_naive_utc(now) or to_naive_utc(utc_now())
        stale_cutoff = now_dt - timedelta(days=max(1, int(stale_after_days)))
        soon_cutoff = now_dt + timedelta(days=7)

        networks: List[Tuple[OrganizationalContextRecord, ipaddress._BaseNetwork]] = []
        expired_ids: List[str] = []
        expiring_soon_ids: List[str] = []
        stale_ids: List[str] = []
        overlaps: List[Dict[str, Any]] = []

        for rec in records:
            vu = to_naive_utc(rec.valid_until)
            if vu is not None:
                if vu <= now_dt:
                    expired_ids.append(rec.id)
                elif vu <= soon_cutoff:
                    expiring_soon_ids.append(rec.id)

            meta = rec.metadata_json if isinstance(rec.metadata_json, dict) else {}
            disc_ts_raw = meta.get("last_discovered_at") or (rec.updated_at.isoformat() if rec.updated_at else None)
            if meta.get("auto_discovered") and disc_ts_raw:
                try:
                    disc_dt = to_naive_utc(datetime.fromisoformat(str(disc_ts_raw).replace("Z", "+00:00")))
                    if disc_dt is not None and disc_dt < stale_cutoff:
                        stale_ids.append(rec.id)
                except Exception:
                    pass

            if str(rec.context_type or "").upper() in ("INTERNAL_IP_RANGE", "NETWORK_ZONE", "AUTHORIZED_SCANNER"):
                net = _parse_network_safe(rec.match_pattern or rec.context_value)
                if net is not None:
                    networks.append((rec, net))

        for i in range(len(networks)):
            r1, n1 = networks[i]
            for j in range(i + 1, len(networks)):
                r2, n2 = networks[j]
                if n1.version != n2.version:
                    continue
                if n1.overlaps(n2):
                    overlaps.append({
                        "record_a_id": r1.id,
                        "record_a_pattern": str(n1),
                        "record_a_type": r1.context_type,
                        "record_b_id": r2.id,
                        "record_b_pattern": str(n2),
                        "record_b_type": r2.context_type,
                        "detail": f"CIDR overlap within tenant '{r1.customer}': {n1} overlaps {n2}.",
                    })

        return {
            "expired_record_ids": expired_ids,
            "expiring_soon_record_ids": expiring_soon_ids,
            "stale_record_ids": stale_ids,
            "cidr_overlaps": overlaps,
        }

    @classmethod
    async def discover_tenant_environment(
        cls,
        db: AsyncSession,
        *,
        customer: str,
        since_timestamp: Optional[datetime] = None,
        allow_live_siem_poll: bool = False,
        cmdb_devices: Optional[List[Dict[str, Any]]] = None,
        domain_records: Optional[List[Dict[str, Any]]] = None,
        max_incidents: int = 250,
        max_events_per_incident: int = 50,
        max_api_requests: int = 8,
        max_proposals: int = 200,
        stale_after_days: int = 30,
        persist: bool = True,
        actor_username: str = "system_discovery",
    ) -> Dict[str, Any]:
        """
        Executes bounded, incremental, tenant-scoped discovery across authoritative sources.
        Never promotes inventory/observed/technical-permission items to EXPLICIT_AUTHORIZATION.
        """
        raw_cust = str(customer or "").strip()
        norm_scope, scope_ok = is_valid_tenant_scope(raw_cust)
        if not raw_cust or not scope_ok or norm_scope.upper() in ("GLOBAL", "DEFAULT", "ALL", "AMBIGUOUS_OWNERSHIP", "UNASSIGNED"):
            raise ValueError(f"Tenant discovery requires an explicit valid single-tenant identifier (got '{customer}').")
        tenant = raw_cust

        now = utc_now()
        now_iso = now.isoformat()
        since_cmp = to_naive_utc(since_timestamp)

        sources_used: Set[str] = set()
        api_requests_used = 0
        capability_notes: List[str] = []

        # 1. Existing tenant organizational records (reuse & preserve; never discard missing-provenance inventory)
        existing_tenant_rows = list(
            (
                await db.execute(
                    select(OrganizationalContextRecord).where(
                        OrganizationalContextRecord.customer == tenant,
                    )
                )
            ).scalars().all()
        )
        if existing_tenant_rows:
            sources_used.add("EXISTING_ORG_CONTEXT")

        # Resolve effective incremental watermark from TENANT_PROFILE_METADATA if caller omitted since_timestamp
        profile_meta_row = next(
            (r for r in existing_tenant_rows if str(r.context_type or "").upper() == "TENANT_PROFILE_METADATA"),
            None,
        )
        if since_cmp is None and profile_meta_row is not None:
            wm_raw = (profile_meta_row.metadata_json or {}).get("discovery_watermark")
            if wm_raw:
                try:
                    since_cmp = to_naive_utc(datetime.fromisoformat(str(wm_raw).replace("Z", "+00:00")))
                except Exception:
                    since_cmp = None

        # 2. Optional authorized live FortiSIEM discovery (strictly bounded by max_api_requests)
        live_cmdb = list(cmdb_devices or [])
        live_domains = list(domain_records or [])
        if live_cmdb:
            sources_used.add("FORTISIEM_CMDB_DEVICES")
        if live_domains:
            sources_used.add("FORTISIEM_DOMAIN_CONFIG")

        if allow_live_siem_poll and api_requests_used < max_api_requests:
            try:
                from app.services.fortisiem_service import FortiSIEMService
                fsi = FortiSIEMService(db)
                api_requests_used += 1
                diag = await fsi.diagnose_siem_api_capabilities(cust_id=tenant)
                working = set(diag.get("working_endpoints") or [])
                capability_notes.append(f"fortisiem_working_endpoints={len(working)}")
                if any(ep in working for ep in ("/phoenix/rest/cmdbDeviceInfo/devices", "/phoenix/rest/config/Domain", "/phoenix/rest/organization/list")):
                    if api_requests_used < max_api_requests:
                        api_requests_used += 1
                        dep_res = await fsi.acquire_dependencies_from_siem(customers=[tenant])
                        if dep_res.get("cmdb_devices"):
                            live_cmdb.extend(dep_res["cmdb_devices"])
                            sources_used.add("FORTISIEM_CMDB_DEVICES")
                        if dep_res.get("domain_records"):
                            live_domains.extend(dep_res["domain_records"])
                            sources_used.add("FORTISIEM_DOMAIN_CONFIG")
                else:
                    capability_notes.append("FortiSIEM CMDB/Domain endpoints unavailable or unauthorized; skipped safely.")
            except Exception as exc:
                capability_notes.append(f"Live FortiSIEM poll error (non-blocking): {str(exc)[:160]}")

        # 3. Tenant-scoped incidents, events & preserved snapshots (excluding protected HOLDOUT/PILOT cohorts)
        protected_ids = await cls._protected_incident_db_ids(db)
        inc_stmt = (
            select(Incident)
            .where(Incident.customer == tenant)
            .options(selectinload(Incident.events))
            .order_by(desc(Incident.updated_at))
            .limit(max(1, int(max_incidents)))
        )
        if since_cmp is not None:
            inc_stmt = inc_stmt.where(Incident.updated_at >= since_cmp)
        tenant_incidents = [
            inc for inc in (await db.execute(inc_stmt)).scalars().all()
            if str(inc.id) not in protected_ids
        ]

        snaps = (
            await db.execute(
                select(EvidencePreservationSnapshot)
                .where(EvidencePreservationSnapshot.customer == tenant)
                .order_by(desc(EvidencePreservationSnapshot.created_at))
                .limit(max(1, int(max_incidents)))
            )
        ).scalars().all()
        snap_by_fid: Dict[str, EvidencePreservationSnapshot] = {}
        for sn in snaps:
            if sn.incident_db_id and str(sn.incident_db_id) in protected_ids:
                continue
            snap_by_fid.setdefault(str(sn.fortisiem_incident_id), sn)

        if tenant_incidents or snap_by_fid:
            sources_used.add("INCIDENT_AND_EVENT_TELEMETRY")
        if snap_by_fid:
            sources_used.add("EVIDENCE_PRESERVATION_SNAPSHOTS")

        # 4. Verified RuleDependency & Imported Rule XML for tenant/global scope
        dep_rows = (
            await db.execute(
                select(RuleDependency).where(
                    RuleDependency.resolution_status == "RESOLVED",
                    RuleDependency.membership_available.is_(True),
                    RuleDependency.organization_scope.in_([tenant, "GLOBAL"]),
                )
            )
        ).scalars().all()
        if dep_rows:
            sources_used.add("VERIFIED_RULE_DEPENDENCIES")

        rule_rows = (
            await db.execute(
                select(Rule).where(Rule.organization_scope.in_([tenant, "GLOBAL"]))
            )
        ).scalars().all()
        if any(getattr(r, "raw_rule_text", None) for r in rule_rows):
            sources_used.add("IMPORTED_RULE_XML")

        assets_by_ip: Dict[str, Dict[str, Any]] = {}
        lan_nets_by_cidr: Dict[str, Dict[str, Any]] = {}
        policies_by_key: Dict[str, Dict[str, Any]] = {}
        observed_auth_candidates: Dict[Tuple[str, str], Dict[str, Any]] = {}
        ref_list_items: List[Dict[str, Any]] = []

        def _add_auth_candidate(ctype: str, entity: str, fid: str, rule_id: str, dst_ip: str = "", port: str = "") -> None:
            ent = str(entity or "").strip()
            if not ent:
                return
            b = observed_auth_candidates.setdefault(
                (ctype, ent),
                {
                    "context_type": ctype,
                    "entity": ent,
                    "incidents": set(),
                    "rules": set(),
                    "targets": set(),
                    "ports": set(),
                },
            )
            b["incidents"].add(fid)
            if rule_id:
                b["rules"].add(rule_id)
            if dst_ip:
                b["targets"].add(dst_ip)
            if port:
                b["ports"].add(port)

        for inc in tenant_incidents:
            fid = str(inc.incident_id)
            rule_s = str(inc.event_type or "").strip()
            rule_u = rule_s.upper()

            rep_raw = str(inc.reporting_device or "").strip()
            for tok in re.split(r"[,;\s]+", rep_raw):
                rip = re.sub(r"^HOST-", "", tok.strip(), flags=re.IGNORECASE)
                if rip:
                    a = assets_by_ip.setdefault(
                        rip,
                        {"ip": rip, "devnames": set(), "devids": set(), "roles": set(), "incidents": set(), "sources": set()},
                    )
                    a["incidents"].add(fid)
                    a["sources"].add("INCIDENT_AND_EVENT_TELEMETRY")

            ev_dicts: List[Dict[str, Any]] = []
            for ev in (inc.events or [])[:max_events_per_incident]:
                ev_dicts.append({
                    "attributes": ev.attributes if isinstance(ev.attributes, dict) else {},
                    "raw_log": str(getattr(ev, "raw_log", "") or ""),
                })
            if not ev_dicts and fid in snap_by_fid:
                for sev in (snap_by_fid[fid].raw_events_json or [])[:max_events_per_incident]:
                    if isinstance(sev, dict):
                        ev_dicts.append({"attributes": sev, "raw_log": str(sev.get("rawEventLog") or "")})

            for evd in ev_dicts:
                attrs = evd["attributes"]
                raw_txt = evd["raw_log"]
                devname = str(attrs.get("devname") or attrs.get("incidentRptDevName") or _raw_kv(raw_txt, "devname") or "").strip()
                devid = str(attrs.get("devid") or _raw_kv(raw_txt, "devid") or "").strip()
                rept_ip_raw = str(attrs.get("reptDevIpAddr") or rep_raw or "").strip()
                for tok in re.split(r"[,;\s]+", rept_ip_raw):
                    rip = re.sub(r"^HOST-", "", tok.strip(), flags=re.IGNORECASE)
                    if rip:
                        a = assets_by_ip.setdefault(
                            rip,
                            {"ip": rip, "devnames": set(), "devids": set(), "roles": set(), "incidents": set(), "sources": set()},
                        )
                        if devname:
                            a["devnames"].add(devname)
                        if devid:
                            a["devids"].add(devid)
                        if devid.upper().startswith("FG") or "fw" in devname.lower() or "fortigate" in devname.lower():
                            a["roles"].add("FIREWALL")
                        elif "edr" in devname.lower() or "fortiedr" in devname.lower() or "crowdstrike" in devname.lower():
                            a["roles"].add("EDR")
                        elif "collector" in devname.lower() or "supervisor" in devname.lower():
                            a["roles"].add("SIEM_COLLECTOR")
                        a["incidents"].add(fid)
                        a["sources"].add("INCIDENT_AND_EVENT_TELEMETRY")

                src_ip = str(attrs.get("srcIpAddr") or attrs.get("srcip") or _raw_kv(raw_txt, "srcip") or inc.source_ip or "").strip()
                dst_ip = str(attrs.get("destIpAddr") or attrs.get("dstip") or _raw_kv(raw_txt, "dstip") or getattr(inc, "destination_ip", None) or "").strip()
                src_role = str(attrs.get("srcintfrole") or _raw_kv(raw_txt, "srcintfrole") or "").lower().strip()
                dst_role = str(attrs.get("dstintfrole") or _raw_kv(raw_txt, "dstintfrole") or "").lower().strip()
                dst_port = str(attrs.get("destIpPort") or attrs.get("dstport") or _raw_kv(raw_txt, "dstport") or "").strip()
                policy_id = str(attrs.get("policyid") or _raw_kv(raw_txt, "policyid") or "").strip()
                fw_action = str(attrs.get("fwAction") or attrs.get("action") or _raw_kv(raw_txt, "action") or "").lower().strip()

                if src_role == "lan" and src_ip and _is_rfc1918(src_ip):
                    cidr = str(ipaddress.ip_network(f"{src_ip}/24", strict=False))
                    n = lan_nets_by_cidr.setdefault(cidr, {"cidr": cidr, "sample_ips": set(), "incidents": set(), "sources": set()})
                    n["sample_ips"].add(src_ip)
                    n["incidents"].add(fid)
                    n["sources"].add("INCIDENT_AND_EVENT_TELEMETRY")
                if dst_role == "lan" and dst_ip and _is_rfc1918(dst_ip):
                    cidr = str(ipaddress.ip_network(f"{dst_ip}/24", strict=False))
                    n = lan_nets_by_cidr.setdefault(cidr, {"cidr": cidr, "sample_ips": set(), "incidents": set(), "sources": set()})
                    n["sample_ips"].add(dst_ip)
                    n["incidents"].add(fid)
                    n["sources"].add("INCIDENT_AND_EVENT_TELEMETRY")

                if policy_id and policy_id.isdigit() and policy_id != "0":
                    pk = f"policy:{policy_id}:{fw_action or 'unknown'}"
                    p = policies_by_key.setdefault(pk, {"policy_id": policy_id, "action": fw_action or "unknown", "rules": set(), "incidents": set(), "ports": set()})
                    if rule_s:
                        p["rules"].add(rule_s)
                    p["incidents"].add(fid)
                    if dst_port:
                        p["ports"].add(dst_port)

                if "SCAN" in rule_u or "RECON" in rule_u:
                    _add_auth_candidate("AUTHORIZED_SCANNER", src_ip, fid, rule_s, dst_ip=dst_ip, port=dst_port)
                if "DNS" in rule_u:
                    _add_auth_candidate("AUTHORIZED_DNS_SERVER", dst_ip or src_ip, fid, rule_s, dst_ip=dst_ip, port=dst_port)
                if "OUTBOUND_XFER" in rule_u or "LARGE_OUTBOUND" in rule_u:
                    _add_auth_candidate("APPROVED_EXTERNAL_DESTINATION", dst_ip, fid, rule_s, dst_ip=dst_ip, port=dst_port)
                if "CONFIG_CHANGE" in rule_u:
                    usr = str(attrs.get("user") or "").strip()
                    _add_auth_candidate("APPROVED_CONFIG_CHANGE", usr or src_ip, fid, rule_s)

        # Incorporate verified CMDB devices strictly matching tenant
        ambiguous_cmdb: List[Dict[str, Any]] = []
        for dev in live_cmdb:
            ip = str(dev.get("ip") or "").strip()
            org = str(dev.get("organization") or "").strip()
            if not ip:
                continue
            if org == tenant:
                a = assets_by_ip.setdefault(
                    ip,
                    {"ip": ip, "devnames": set(), "devids": set(), "roles": set(), "incidents": set(), "sources": set()},
                )
                if dev.get("name"):
                    a["devnames"].add(str(dev["name"]))
                if dev.get("device_type"):
                    a["roles"].add(str(dev["device_type"]))
                a["sources"].add("FORTISIEM_CMDB_DEVICES")
            elif org in ("", "GLOBAL", "DEFAULT", "UNKNOWN"):
                ambiguous_cmdb.append({"ip": ip, "name": dev.get("name"), "raw_organization": org or "<UNSPECIFIED>"})

        # Incorporate Domain includeRanges strictly matching tenant
        for dom in live_domains:
            dname = str(dom.get("name") or "").strip()
            inc_r = str(dom.get("include_range") or "").strip()
            if dname == tenant and inc_r:
                for tok in re.split(r"[,;\s]+", inc_r):
                    tok_c = tok.strip()
                    if tok_c:
                        n = lan_nets_by_cidr.setdefault(tok_c, {"cidr": tok_c, "sample_ips": set(), "incidents": set(), "sources": set()})
                        n["sources"].add("FORTISIEM_DOMAIN_CONFIG")

        # Incorporate verified RuleDependency network/reference lists (explicitly tenant-scoped only)
        for dep in dep_rows:
            if str(dep.organization_scope or "") != tenant:
                continue
            members = [str(m).strip() for m in (dep.members_json or []) if str(m).strip()]
            if not members:
                continue
            if str(dep.dependency_type or "").upper() in ("NETWORK_GROUP", "REFERENCE_LIST"):
                sources_used.add("FORTISIEM_REFERENCE_LISTS")
                for mem in members[:25]:
                    if _parse_network_safe(mem) is not None:
                        n = lan_nets_by_cidr.setdefault(mem, {"cidr": mem, "sample_ips": set(), "incidents": set(), "sources": set()})
                        n["sources"].add("VERIFIED_RULE_DEPENDENCIES")
                        ref_list_items.append({"dependency": dep.dependency_identifier, "member": mem})

        # Check cross-tenant RFC1918 / pattern isolation (note shared patterns across tenants without leaking)
        other_tenant_rows = (
            await db.execute(
                select(OrganizationalContextRecord.customer, OrganizationalContextRecord.match_pattern).where(
                    OrganizationalContextRecord.customer != tenant,
                    OrganizationalContextRecord.match_pattern != "",
                )
            )
        ).all()
        other_patterns: Dict[str, Set[str]] = {}
        for ocust, opat in other_tenant_rows:
            other_patterns.setdefault(str(opat or "").strip(), set()).add(str(ocust or "").strip())

        proposals: List[Dict[str, Any]] = []

        # Build Level 1 VERIFIED_INVENTORY proposals (Assets + Internal Networks)
        for ip, a in sorted(assets_by_ip.items()):
            if len(proposals) >= max_proposals:
                break
            dnames = sorted(a["devnames"])
            lbl = ", ".join(dnames) if dnames else f"Discovered Device {ip}"
            shared_tenants = sorted(other_patterns.get(ip, set()))
            ver_cls = "AUTOMATICALLY_VERIFIABLE_FACT" if "FORTISIEM_CMDB_DEVICES" in a["sources"] else "OBSERVED_UNVERIFIED"
            proposals.append({
                "customer": tenant,
                "context_type": "ASSET_INVENTORY",
                "epistemic_category": "VERIFIED_INVENTORY",
                "discovery_verification_class": ver_cls,
                "context_value": f"{lbl} ({ip})",
                "match_pattern": ip,
                "description": f"Discovered asset {lbl} ({ip}) for tenant '{tenant}'. Inventory only — never grants activity authorization.",
                "source_system": "+".join(sorted(a["sources"])),
                "metadata_json": {
                    "auto_discovered": True,
                    "grants_authorization": False,
                    "epistemic_category": "VERIFIED_INVENTORY",
                    "discovery_verification_class": ver_cls,
                    "provenance_sources": sorted(a["sources"]),
                    "observed_incident_ids": sorted(a["incidents"])[:25],
                    "device_names": dnames,
                    "device_ids": sorted(a["devids"]),
                    "asset_roles": sorted(a["roles"]),
                    "isolated_shared_ip_tenants": shared_tenants,
                    "last_discovered_at": now_iso,
                },
            })

        for cidr, n in sorted(lan_nets_by_cidr.items()):
            if len(proposals) >= max_proposals:
                break
            ver_cls = (
                "AUTOMATICALLY_VERIFIABLE_FACT"
                if ("FORTISIEM_DOMAIN_CONFIG" in n["sources"] or "VERIFIED_RULE_DEPENDENCIES" in n["sources"])
                else "OBSERVED_UNVERIFIED"
            )
            proposals.append({
                "customer": tenant,
                "context_type": "INTERNAL_IP_RANGE",
                "epistemic_category": "VERIFIED_INVENTORY",
                "discovery_verification_class": ver_cls,
                "context_value": f"Internal Network {cidr}",
                "match_pattern": cidr,
                "description": f"Discovered internal IP range {cidr} for tenant '{tenant}'. Inventory only — never authorizes activity.",
                "source_system": "+".join(sorted(n["sources"])),
                "metadata_json": {
                    "auto_discovered": True,
                    "grants_authorization": False,
                    "epistemic_category": "VERIFIED_INVENTORY",
                    "discovery_verification_class": ver_cls,
                    "provenance_sources": sorted(n["sources"]),
                    "sample_lan_ips": sorted(n["sample_ips"])[:10],
                    "observed_incident_ids": sorted(n["incidents"])[:25],
                    "last_discovered_at": now_iso,
                },
            })

        # Build Level 3 CONFIGURED_TECHNICAL_PERMISSION proposals (Firewall Policies)
        for pkey, pol in sorted(policies_by_key.items()):
            if len(proposals) >= max_proposals:
                break
            pid = pol["policy_id"]
            act = pol["action"]
            proposals.append({
                "customer": tenant,
                "context_type": "SECURITY_POLICY",
                "epistemic_category": "CONFIGURED_TECHNICAL_PERMISSION",
                "discovery_verification_class": "OBSERVED_UNVERIFIED",
                "context_value": f"Observed Firewall Policy #{pid} ({act})",
                "match_pattern": f"policyid:{pid}",
                "description": f"Configured firewall policy #{pid} (action={act}). Technical permission only — never implies business authorization.",
                "source_system": "INCIDENT_AND_EVENT_TELEMETRY",
                "metadata_json": {
                    "auto_discovered": True,
                    "grants_authorization": False,
                    "epistemic_category": "CONFIGURED_TECHNICAL_PERMISSION",
                    "discovery_verification_class": "OBSERVED_UNVERIFIED",
                    "provenance_sources": ["INCIDENT_AND_EVENT_TELEMETRY"],
                    "policy_id": pid,
                    "firewall_action": act,
                    "observed_ports": sorted(pol["ports"])[:15],
                    "affected_rules": sorted(pol["rules"])[:20],
                    "observed_incident_ids": sorted(pol["incidents"])[:25],
                    "last_discovered_at": now_iso,
                },
            })

        # Build Level 2 OBSERVED_ACTIVITY proposals requiring human attestation (NEVER auto-approved!)
        for (ctype, ent), info in sorted(observed_auth_candidates.items()):
            if len(proposals) >= max_proposals:
                break
            proposals.append({
                "customer": tenant,
                "context_type": ctype,
                "epistemic_category": "OBSERVED_ACTIVITY",
                "discovery_verification_class": "REQUIRES_HUMAN_ATTESTATION",
                "context_value": f"Observed {ctype} Candidate ({ent})",
                "match_pattern": ent,
                "description": (
                    f"Is {ent} explicitly authorized as {ctype} for rules {', '.join(sorted(info['rules'])[:5]) or 'observed activity'}? "
                    f"Requires human attestation and supporting evidence."
                ),
                "source_system": "AUTO_DISCOVERY_PROPOSAL",
                "metadata_json": {
                    "auto_discovered": True,
                    "requires_human_verification": True,
                    "grants_authorization": False,
                    "epistemic_category": "OBSERVED_ACTIVITY",
                    "discovery_verification_class": "REQUIRES_HUMAN_ATTESTATION",
                    "observed_entities": [ent],
                    "src_ips": [ent] if ctype in ("AUTHORIZED_SCANNER", "SECURITY_ASSESSMENT_SYSTEM") else [],
                    "allowed_targets": sorted(info["targets"])[:15],
                    "allowed_ports": sorted(info["ports"])[:15],
                    "allowed_rules": sorted(info["rules"])[:20],
                    "observed_incident_ids": sorted(info["incidents"])[:25],
                    "detected_activity": f"Is {ent} authorized for {ctype} across {len(info['incidents'])} incident(s)?",
                    "last_discovered_at": now_iso,
                },
            })

        # Idempotent, deduplicated persistence (never grants EXPLICIT_AUTHORIZATION)
        existing_by_dedup: Dict[Tuple[str, str], OrganizationalContextRecord] = {
            (str(r.context_type or "").upper(), str(r.dedup_hash or "")): r
            for r in existing_tenant_rows
        }
        created_count = 0
        updated_idempotent_count = 0
        skipped_existing_count = 0

        if persist:
            for prop in proposals:
                ctype_u = str(prop["context_type"]).upper().strip()
                cval = str(prop["context_value"]).strip()
                pat = str(prop["match_pattern"]).strip()
                dhash = _compute_dedup_hash(tenant, ctype_u, cval, pat)
                existing_rec = existing_by_dedup.get((ctype_u, dhash))
                if existing_rec is not None:
                    # Idempotent merge of latest discovery observation without duplicating or elevating status
                    if existing_rec.approval_status == "PENDING" and existing_rec.verification_status in ("PROPOSED", "PENDING_VERIFICATION", "NEEDS_EVIDENCE"):
                        merged_meta = dict(existing_rec.metadata_json or {})
                        prev_incs = set(str(x) for x in (merged_meta.get("observed_incident_ids") or []))
                        new_incs = set(str(x) for x in ((prop["metadata_json"] or {}).get("observed_incident_ids") or []))
                        if new_incs - prev_incs or not merged_meta.get("last_discovered_at"):
                            merged_meta["observed_incident_ids"] = sorted(prev_incs | new_incs)[:50]
                            merged_meta["last_discovered_at"] = now_iso
                            merged_meta["discovery_refresh_count"] = int(merged_meta.get("discovery_refresh_count") or 1) + 1
                            existing_rec.metadata_json = merged_meta
                            existing_rec.record_version += 1
                            db.add(existing_rec)
                            updated_idempotent_count += 1
                        else:
                            skipped_existing_count += 1
                    else:
                        skipped_existing_count += 1
                    continue

                rec = await OrganizationalContextService.create_context_record(
                    db,
                    customer=tenant,
                    context_type=ctype_u,
                    context_value=cval,
                    match_pattern=pat,
                    description=prop["description"],
                    source_system=prop["source_system"],
                    metadata_json=prop["metadata_json"],
                    created_by=actor_username,
                    auto_approve=False,
                    is_admin=True,
                    verification_status="PROPOSED",
                )
                existing_by_dedup[(ctype_u, dhash)] = rec
                existing_tenant_rows.append(rec)
                created_count += 1

            # Update TENANT_PROFILE_METADATA watermark without creating duplicate profile records
            if profile_meta_row is not None:
                p_meta = dict(profile_meta_row.metadata_json or {})
                p_meta["last_discovery_timestamp"] = now_iso
                p_meta["discovery_watermark"] = now_iso
                p_meta["refresh_status"] = "COMPLETED"
                p_meta["last_discovery_sources"] = sorted(sources_used)
                profile_meta_row.metadata_json = p_meta
                profile_meta_row.record_version += 1
                db.add(profile_meta_row)

            await db.commit()
            OrganizationalContextService.invalidate_tenant_cache(tenant)

        health = cls.detect_cidr_overlaps_and_staleness(
            existing_tenant_rows, now=now, stale_after_days=stale_after_days
        )
        by_epistemic: Dict[str, int] = {}
        by_ver_class: Dict[str, int] = {}
        for p in proposals:
            ec = p["epistemic_category"]
            vc = p["discovery_verification_class"]
            by_epistemic[ec] = by_epistemic.get(ec, 0) + 1
            by_ver_class[vc] = by_ver_class.get(vc, 0) + 1

        return {
            "customer": tenant,
            "incremental_since": since_cmp.isoformat() if since_cmp else None,
            "discovered_at": now_iso,
            "sources_used": sorted(sources_used),
            "api_requests_used": api_requests_used,
            "api_request_limit": max_api_requests,
            "capability_notes": capability_notes,
            "protected_holdout_pilot_excluded_count": len(protected_ids),
            "ambiguous_cmdb_quarantined": ambiguous_cmdb,
            "reference_list_members_discovered": len(ref_list_items),
            "proposed_count": len(proposals),
            "created_new_count": created_count,
            "idempotent_updated_count": updated_idempotent_count,
            "skipped_duplicate_count": skipped_existing_count,
            "by_epistemic_category": by_epistemic,
            "by_verification_class": by_ver_class,
            "conflicts_and_staleness": health,
            "proposals": proposals,
        }
