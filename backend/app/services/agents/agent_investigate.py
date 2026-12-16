"""
AIS 4.2c Phase D — Agent 2: INVESTIGATE (Tool-Driven) & Immediate Evidence Preservation.

Responsibilities:
1. Immediate Evidence Preservation: captures an immutable, tenant-scoped, deduplicated
   EvidencePreservationSnapshot right after incident ingestion (raw events, attributes,
   rule version/hash, dependency memberships, correlation window, and org context snapshot).
2. Dynamic Investigation Planner: consumes Agent 1's InvestigationRequirementsContract and
   optional targeted EvidenceAcquisitionRequests from Agent 3 / Governance.
3. Six-State Historical Evidence Availability Classification:
   Distinguishes CONFIRMED_RETENTION_EXPIRY, INCORRECT_QUERY_SCOPE,
   CONNECTOR_OR_PERMISSION_FAILURE, EVIDENCE_NOT_RETRIEVED, GENUINE_ZERO_OBSERVED_EVENTS,
   and CONFIRMED_NON_OCCURRENCE without fabricating telemetry or prematurely blaming retention.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.four_agent import EvidencePreservationSnapshot
from app.models.incident import Incident
from app.models.rule import Rule
from app.schemas.four_agent import (
    EvidenceAcquisitionRequest,
    EvidenceAvailabilityClass,
    EvidenceProvenanceRecord,
    InvestigationEvidenceBundle,
    InvestigationRequirementsContract,
)
from app.schemas.intelligence_package import canonical_sha256
from app.services.dependency_resolution_service import (
    is_valid_tenant_scope,
    load_tenant_dependency_resolution,
    normalize_tenant_scope,
)
from app.services.intelligence_package_builder import IntelligencePackageBuilder
from app.services.organizational_context_service import OrganizationalContextService
from app.services.universal_prompt_engine import UniversalPromptEngine
from app.services.verified_semantic_retrieval_service import VerifiedSemanticRetrievalService
from app.utils.datetime_utils import utc_now

logger = logging.getLogger("ai_verdict.agent_investigate")

_SIEM_UNAVAILABLE_SOURCE_COOLDOWN: Dict[str, Dict[str, Any]] = {}
_SIEM_COOLDOWN_SECONDS = 900


def classify_evidence_diagnostic_state(
    *,
    availability_class: EvidenceAvailabilityClass,
    raw_event_count: int,
    http_status: Optional[int] = None,
    error_text: Optional[str] = None,
    authorization_required: bool = False,
    authorization_state: str = "NOT_APPLICABLE",
) -> str:
    """
    Task 3 7-state diagnostic taxonomy:
      EVIDENCE_AVAILABLE | EVIDENCE_NOT_RETRIEVED | API_CAPABILITY_LIMITATION |
      PERMISSION_FAILURE | EXPIRED_RETENTION | MISSING_ORGANIZATIONAL_AUTHORIZATION |
      GENUINE_ABSENCE_OF_EVIDENCE
    """
    err_l = str(error_text or "").lower()
    if availability_class == EvidenceAvailabilityClass.EVIDENCE_PRESENT or raw_event_count > 0:
        if authorization_required and str(authorization_state or "").upper() == "UNKNOWN":
            return "MISSING_ORGANIZATIONAL_AUTHORIZATION"
        return "EVIDENCE_AVAILABLE"
    if availability_class == EvidenceAvailabilityClass.CONFIRMED_RETENTION_EXPIRY or (
        http_status == 400 and ("invalid incident id" in err_l or "could not find this incident" in err_l)
    ):
        return "EXPIRED_RETENTION"
    if http_status in (401, 403):
        return "PERMISSION_FAILURE"
    if http_status in (404, 405, 406, 415) or availability_class == EvidenceAvailabilityClass.INCORRECT_QUERY_SCOPE:
        return "API_CAPABILITY_LIMITATION"
    if availability_class == EvidenceAvailabilityClass.CONNECTOR_OR_PERMISSION_FAILURE:
        if any(tok in err_l for tok in ("401", "403", "forbidden", "unauthorized", "permission")):
            return "PERMISSION_FAILURE"
        return "API_CAPABILITY_LIMITATION"
    if availability_class in (
        EvidenceAvailabilityClass.GENUINE_ZERO_OBSERVED_EVENTS,
        EvidenceAvailabilityClass.CONFIRMED_NON_OCCURRENCE,
    ):
        return "GENUINE_ABSENCE_OF_EVIDENCE"
    return "EVIDENCE_NOT_RETRIEVED"


def classify_recovery_subclassification(
    *,
    availability_class: EvidenceAvailabilityClass,
    local_db_event_count: int,
    retrieved_event_count: int = 0,
    has_metadata_payload: bool = False,
    http_statuses: Optional[List[int]] = None,
    event_query_status: Optional[Dict[str, Any]] = None,
) -> str:
    """Differentiates recovery outcome into explicit operational categories."""
    if availability_class == EvidenceAvailabilityClass.EVIDENCE_PRESENT and (local_db_event_count > 0 or retrieved_event_count > 0):
        return "EVIDENCE_RECOVERED"
    if availability_class == EvidenceAvailabilityClass.CONFIRMED_RETENTION_EXPIRY:
        return "UNAVAILABLE_RETENTION"
    statuses = [int(s) for s in (http_statuses or []) if s is not None]
    if event_query_status and event_query_status.get("http_status"):
        statuses.append(int(event_query_status["http_status"]))
    if any(s in (401, 403) for s in statuses):
        return "PERMISSION_DENIED"
    if availability_class == EvidenceAvailabilityClass.CONNECTOR_OR_PERMISSION_FAILURE:
        return "CONNECTOR_OR_QUERY_FAILURE"
    if local_db_event_count == 0 and retrieved_event_count == 0:
        if has_metadata_payload and (statuses or (event_query_status and event_query_status.get("attempted"))):
            return "IRRECOVERABLE_EVIDENCE"
        if has_metadata_payload:
            return "METADATA_ONLY_INCIDENT"
        return "IRRECOVERABLE_EVIDENCE"
    return availability_class.value


def classify_historical_evidence_availability(
    *,
    raw_event_count: int,
    local_db_event_count: int,
    siem_probe_result: Optional[Dict[str, Any]] = None,
    incident_timestamp_utc: Optional[str] = None,
    retention_horizon_days: Optional[int] = None,
    confirmed_non_occurrence: bool = False,
) -> Tuple[EvidenceAvailabilityClass, str]:
    """
    Phase D deterministic 6-state historical availability classification.
    NEVER classifies an empty API response as CONFIRMED_RETENTION_EXPIRY or
    CONFIRMED_NON_OCCURRENCE without corroborating evidence.
    """
    if raw_event_count > 0:
        return (
            EvidenceAvailabilityClass.EVIDENCE_PRESENT,
            f"Acquired {raw_event_count} event/telemetry record(s) for investigation.",
        )

    if confirmed_non_occurrence and siem_probe_result and siem_probe_result.get("verified_complete_query"):
        return (
            EvidenceAvailabilityClass.CONFIRMED_NON_OCCURRENCE,
            "Authoritative full-window query verified complete with confirmed non-occurrence.",
        )

    if not siem_probe_result:
        if local_db_event_count == 0:
            return (
                EvidenceAvailabilityClass.EVIDENCE_NOT_RETRIEVED,
                "Zero raw events in local store and no upstream SIEM acquisition attempt executed.",
            )
        return (
            EvidenceAvailabilityClass.GENUINE_ZERO_OBSERVED_EVENTS,
            "Local event store queried cleanly with zero observed events.",
        )

    if siem_probe_result.get("siem_reachable") is False or siem_probe_result.get("http_status") in (401, 403, 404, 406, 500, 502, 503):
        err_msg = str(siem_probe_result.get("error") or f"HTTP {siem_probe_result.get('http_status')}")
        return (
            EvidenceAvailabilityClass.CONNECTOR_OR_PERMISSION_FAILURE,
            f"Upstream SIEM connector or permission failure prevented event retrieval: {err_msg}",
        )

    if siem_probe_result.get("invalid_query_scope"):
        return (
            EvidenceAvailabilityClass.INCORRECT_QUERY_SCOPE,
            f"Upstream query scope invalid or mismatched: {siem_probe_result.get('scope_error') or 'missing/invalid time window or filter'}.",
        )

    # Empty upstream response: check whether retention expiry is actually corroborated
    retention_confirmed = bool(siem_probe_result.get("retention_horizon_confirmed"))
    if retention_confirmed:
        return (
            EvidenceAvailabilityClass.CONFIRMED_RETENTION_EXPIRY,
            "Upstream query succeeded and incident timestamp is confirmed older than verified SIEM retention horizon.",
        )

    # Check if incident age exceeds known retention horizon when horizon is explicitly configured
    if retention_horizon_days is not None and incident_timestamp_utc:
        try:
            from datetime import datetime, timezone
            inc_dt = datetime.fromisoformat(incident_timestamp_utc.replace("Z", "+00:00"))
            if inc_dt.tzinfo is None:
                inc_dt = inc_dt.replace(tzinfo=timezone.utc)
            age_days = (utc_now().replace(tzinfo=timezone.utc) - inc_dt).total_seconds() / 86400.0
            if age_days > float(retention_horizon_days) and siem_probe_result.get("event_query_succeeded"):
                return (
                    EvidenceAvailabilityClass.CONFIRMED_RETENTION_EXPIRY,
                    f"Incident age ({age_days:.1f}d) exceeds configured SIEM retention horizon ({retention_horizon_days}d) and eventQuery succeeded with 0 rows.",
                )
        except Exception:
            pass

    if siem_probe_result.get("event_query_succeeded") and not siem_probe_result.get("source_reported_count"):
        return (
            EvidenceAvailabilityClass.GENUINE_ZERO_OBSERVED_EVENTS,
            "Verified upstream eventQuery completed cleanly with 0 matching events.",
        )

    return (
        EvidenceAvailabilityClass.EVIDENCE_NOT_RETRIEVED,
        "Upstream returned 0 events without confirmed retention-horizon proof or verified non-occurrence; preserve uncertainty.",
    )


class EvidencePreservationService:
    """
    Phase D Immediate Evidence Preservation after incident ingestion.
    Deduplicates by (customer, fortisiem_incident_id, snapshot_sha256) and enforces tenant scope.
    """

    @classmethod
    async def preserve_incident_evidence(
        cls,
        db: AsyncSession,
        *,
        incident: Incident,
        rule: Optional[Rule] = None,
        raw_events: Optional[List[Dict[str, Any]]] = None,
        dependency_members: Optional[Dict[str, List[str]]] = None,
        dependency_snapshot_sha256: str = "",
        org_context_snapshot: Optional[Dict[str, Any]] = None,
        availability_status: EvidenceAvailabilityClass = EvidenceAvailabilityClass.EVIDENCE_NOT_RETRIEVED,
        genuine_event_count: Optional[int] = None,
        provenance_extra: Optional[Dict[str, Any]] = None,
        commit: bool = False,
    ) -> EvidencePreservationSnapshot:
        tenant_norm, tenant_ok = is_valid_tenant_scope(getattr(incident, "customer", None))
        if not tenant_ok:
            tenant_norm = normalize_tenant_scope(getattr(incident, "customer", None))

        if rule is None and getattr(incident, "rule_id", None):
            rule = (await db.execute(select(Rule).where(Rule.id == incident.rule_id))).scalar_one_or_none()
        if rule is None and getattr(incident, "event_type", None):
            rule = (await db.execute(select(Rule).where(Rule.event_type == incident.event_type).limit(1))).scalar_one_or_none()

        if raw_events is None:
            if getattr(incident, "id", None) is not None:
                try:
                    from sqlalchemy import inspect as sa_inspect
                    st = sa_inspect(incident)
                    if getattr(st, "persistent", False) and "events" in getattr(st, "unloaded", set()):
                        await db.refresh(incident, attribute_names=["events"])
                except Exception:
                    pass
            raw_events, _ = UniversalPromptEngine.extract_sanitized_events_and_summary(incident)

        inc_attrs = {
            "incident_id": str(getattr(incident, "incident_id", "") or ""),
            "title": getattr(incident, "title", "") or "",
            "event_type": getattr(incident, "event_type", "") or "",
            "severity": getattr(incident, "severity", "") or "",
            "customer": tenant_norm,
            "source_ip": getattr(incident, "source_ip", None),
            "destination_ip": getattr(incident, "destination_ip", None),
            "reporting_ip": getattr(incident, "reporting_ip", None),
            "reporting_device": getattr(incident, "reporting_device", None),
            "first_seen_epoch": getattr(incident, "first_seen_epoch", None),
            "last_seen_epoch": getattr(incident, "last_seen_epoch", None),
        }
        corr_window = {
            "first_seen_epoch": getattr(incident, "first_seen_epoch", None),
            "last_seen_epoch": getattr(incident, "last_seen_epoch", None),
            "count": (incident.raw_payload or {}).get("count") if isinstance(getattr(incident, "raw_payload", None), dict) else None,
        }
        rule_id_val = str(
            (getattr(rule, "rule_id", None) or getattr(rule, "event_type", None) or getattr(incident, "event_type", ""))
        )
        rule_ver_num = getattr(rule, "current_version_number", None) if rule else None
        rule_def_sha = canonical_sha256(
            (getattr(rule, "pattern_logic", "") or getattr(rule, "raw_rule_text", "") or rule_id_val)
            if rule is not None
            else rule_id_val
        )
        raw_events_sha = canonical_sha256(raw_events)
        dep_map = dependency_members or {}
        org_snap = org_context_snapshot or {}

        snap_sha = canonical_sha256({
            "customer": tenant_norm,
            "incident_id": inc_attrs["incident_id"],
            "raw_events_sha256": raw_events_sha,
            "rule_id": rule_id_val,
            "rule_definition_sha256": rule_def_sha,
            "dependency_snapshot_sha256": dependency_snapshot_sha256,
            "org_context_sha256": canonical_sha256(org_snap),
        })

        # Deduplicate immutable snapshot per tenant + incident + content hash
        existing = (
            await db.execute(
                select(EvidencePreservationSnapshot).where(
                    EvidencePreservationSnapshot.customer == tenant_norm,
                    EvidencePreservationSnapshot.fortisiem_incident_id == inc_attrs["incident_id"],
                    EvidencePreservationSnapshot.snapshot_sha256 == snap_sha,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        eff_raw_count = len(raw_events) if genuine_event_count is None else int(genuine_event_count)
        eff_avail = (
            EvidenceAvailabilityClass.EVIDENCE_PRESENT.value
            if eff_raw_count > 0
            else availability_status.value
        )
        prov_payload = {
            "source": "IMMEDIATE_POST_INGESTION_PRESERVATION",
            "collected_at_utc": utc_now().isoformat(),
            "tenant_valid": tenant_ok,
            "genuine_raw_event_count": eff_raw_count,
        }
        if isinstance(provenance_extra, dict):
            prov_payload.update(provenance_extra)

        snap = EvidencePreservationSnapshot(
            id=str(uuid.uuid4()),
            incident_db_id=getattr(incident, "id", None),
            fortisiem_incident_id=inc_attrs["incident_id"],
            customer=tenant_norm,
            snapshot_sha256=snap_sha,
            raw_events_sha256=raw_events_sha,
            rule_id=rule_id_val,
            rule_version_number=rule_ver_num,
            rule_definition_sha256=rule_def_sha,
            dependency_snapshot_sha256=dependency_snapshot_sha256,
            evidence_availability_status=eff_avail,
            preservation_status="PRESERVED",
            raw_event_count=eff_raw_count,
            incident_attributes_json=inc_attrs,
            raw_events_json=raw_events[:250],
            dependency_members_json={k: len(v) if isinstance(v, list) else 0 for k, v in dep_map.items()},
            correlation_window_json=corr_window,
            org_context_snapshot_json=org_snap,
            provenance_json=prov_payload,
        )
        db.add(snap)
        await db.flush()
        if commit:
            await db.commit()
        return snap

    @classmethod
    async def recover_cohort_evidence(
        cls,
        db: AsyncSession,
        *,
        cohort_key: Optional[str] = None,
        incident_ids: Optional[List[str]] = None,
        allow_live_siem_query: bool = False,
        max_incidents: int = 100,
    ) -> Dict[str, Any]:
        """
        Audits and recovers historical evidence completeness into immutable EvidencePreservationSnapshot
        records without modifying frozen Incident/IncidentEvent rows or fabricating telemetry.
        """
        from collections import Counter
        from sqlalchemy.orm import selectinload
        from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem

        target_incidents: List[Incident] = []
        if incident_ids:
            clean_ids = [str(x).strip() for x in incident_ids if str(x).strip()]
            target_incidents = list(
                (
                    await db.execute(
                        select(Incident)
                        .where(Incident.incident_id.in_(clean_ids))
                        .options(selectinload(Incident.events), selectinload(Incident.rule))
                        .limit(max_incidents)
                    )
                ).scalars().all()
            )
        elif cohort_key:
            cohort = (
                await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == cohort_key))
            ).scalar_one_or_none()
            if not cohort:
                raise ValueError(f"Cohort '{cohort_key}' not found.")
            c_items = (
                await db.execute(
                    select(BenchmarkCohortItem)
                    .where(BenchmarkCohortItem.cohort_id == cohort.id)
                    .limit(max_incidents)
                )
            ).scalars().all()
            fids = [str(it.fortisiem_incident_id) for it in c_items if it.fortisiem_incident_id]
            if fids:
                target_incidents = list(
                    (
                        await db.execute(
                            select(Incident)
                            .where(Incident.incident_id.in_(fids))
                            .options(selectinload(Incident.events), selectinload(Incident.rule))
                        )
                    ).scalars().all()
                )
        else:
            # Target incidents with 0 local events first
            all_incs = (
                await db.execute(
                    select(Incident)
                    .options(selectinload(Incident.events), selectinload(Incident.rule))
                    .order_by(desc(Incident.created_at))
                    .limit(max_incidents)
                )
            ).scalars().all()
            target_incidents = [i for i in all_incs if len(i.events or []) == 0] or list(all_incs[:max_incidents])

        status_counts: Counter[str] = Counter()
        subclass_counts: Counter[str] = Counter()
        recovered_count = 0
        details: List[Dict[str, Any]] = []

        for inc in target_incidents:
            local_db_cnt = len(inc.events or [])
            raw_events, _ = UniversalPromptEngine.extract_sanitized_events_and_summary(inc)
            siem_probe: Optional[Dict[str, Any]] = None
            siem_recovered_cnt = 0
            snap_res_meta: Dict[str, Any] = {}
            if allow_live_siem_query and local_db_cnt == 0:
                try:
                    from app.services.fortisiem_service import FortiSIEMService
                    fsi = FortiSIEMService(db)
                    snap_res = await fsi.acquire_complete_incident_events_snapshot(inc.incident_id, include_events=True)
                    snap_res_meta = {k: v for k, v in snap_res.items() if k != "events"}
                    siem_probe = {
                        "siem_reachable": snap_res.get("siem_reachable", False),
                        "http_status": snap_res.get("http_status"),
                        "error": snap_res.get("error"),
                        "source_reported_count": snap_res.get("source_reported_count"),
                        "event_query_succeeded": bool((snap_res.get("event_query_status") or {}).get("event_query_succeeded")),
                        "retention_horizon_confirmed": bool(snap_res.get("retention_horizon_confirmed")),
                        "invalid_query_scope": bool((snap_res.get("event_query_status") or {}).get("invalid_query_scope") or snap_res.get("invalid_query_scope")),
                    }
                    if snap_res.get("events"):
                        raw_events = list(snap_res["events"])
                        siem_recovered_cnt = len(raw_events)
                        recovered_count += 1
                except Exception as exc:
                    siem_probe = {"siem_reachable": False, "error": str(exc)[:200]}

            genuine_cnt = local_db_cnt + siem_recovered_cnt
            inc_ts_iso = None
            fs_ep = getattr(inc, "first_seen_epoch", None)
            if isinstance(fs_ep, (int, float)) and fs_ep > 0:
                from datetime import datetime, timezone
                sec = fs_ep / 1000.0 if fs_ep > 1e12 else float(fs_ep)
                inc_ts_iso = datetime.fromtimestamp(sec, tz=timezone.utc).isoformat()

            avail_cls, avail_detail = classify_historical_evidence_availability(
                raw_event_count=genuine_cnt,
                local_db_event_count=local_db_cnt,
                siem_probe_result=siem_probe,
                incident_timestamp_utc=inc_ts_iso,
            )
            has_meta_payload = bool(getattr(inc, "raw_payload", None) or getattr(inc, "detail", None))
            http_statuses = list((snap_res_meta.get("pagination_meta") or {}).get("http_error_statuses") or [])
            if snap_res_meta.get("http_status"):
                http_statuses.append(int(snap_res_meta["http_status"]))
            rec_subclass = classify_recovery_subclassification(
                availability_class=avail_cls,
                local_db_event_count=local_db_cnt,
                retrieved_event_count=siem_recovered_cnt,
                has_metadata_payload=has_meta_payload,
                http_statuses=http_statuses,
                event_query_status=snap_res_meta.get("event_query_status"),
            )
            snap = await cls.preserve_incident_evidence(
                db,
                incident=inc,
                rule=inc.rule,
                raw_events=raw_events,
                availability_status=avail_cls,
                genuine_event_count=genuine_cnt,
                provenance_extra={
                    "recovery_subclassification": rec_subclass,
                    "local_db_event_count": local_db_cnt,
                    "siem_recovered_event_count": siem_recovered_cnt,
                    "has_metadata_payload": has_meta_payload,
                    "siem_probe": siem_probe,
                },
                commit=False,
            )
            status_counts[snap.evidence_availability_status] += 1
            subclass_counts[rec_subclass] += 1
            details.append({
                "incident_id": inc.incident_id,
                "customer": snap.customer,
                "local_db_event_count": local_db_cnt,
                "preserved_event_count": snap.raw_event_count,
                "availability_status": snap.evidence_availability_status,
                "recovery_subclassification": rec_subclass,
                "snapshot_sha256": snap.snapshot_sha256,
                "detail": avail_detail,
            })

        await db.commit()
        return {
            "cohort_key": cohort_key,
            "total_evaluated": len(target_incidents),
            "recovered_or_enriched_count": recovered_count,
            "availability_breakdown": dict(status_counts),
            "subclassification_breakdown": dict(subclass_counts),
            "items": details,
        }


class AgentInvestigate:
    """
    Tool-driven Agent 2: executes dynamic investigation plan from Agent 1 requirements
    and bounded targeted EvidenceAcquisitionRequests from Agent 3 / Governance.
    """

    @classmethod
    async def run(
        cls,
        db: AsyncSession,
        *,
        incident: Incident,
        rule: Optional[Rule],
        requirements: InvestigationRequirementsContract,
        targeted_requests: Optional[List[EvidenceAcquisitionRequest]] = None,
        allow_live_siem_query: bool = False,
        existing_bundle: Optional[InvestigationEvidenceBundle] = None,
    ) -> InvestigationEvidenceBundle:
        now_iso = utc_now().isoformat()
        tenant = requirements.tenant_scope
        tools_invoked: List[str] = list(existing_bundle.tools_invoked) if existing_bundle else []
        provenance_records: List[EvidenceProvenanceRecord] = (
            list(existing_bundle.provenance_records) if existing_bundle else []
        )
        limitations: List[str] = []
        queries_executed = existing_bundle.queries_executed if existing_bundle else 0

        # Ensure incident.events is loaded if persistent and unloaded
        if getattr(incident, "id", None) is not None:
            try:
                from sqlalchemy import inspect as sa_inspect
                st = sa_inspect(incident)
                if getattr(st, "persistent", False) and "events" in getattr(st, "unloaded", set()):
                    await db.refresh(incident, attribute_names=["events"])
            except Exception:
                pass

        # 1. Extract incident attributes & local raw events (reusing canonical extraction)
        requested_targets = {
            str(getattr(r, "target_type", "") or "").upper()
            for r in (targeted_requests or [])
        }
        is_targeted_retry = existing_bundle is not None and bool(requested_targets)

        if is_targeted_retry and "RAW_EVENTS" not in requested_targets:
            raw_events = list(existing_bundle.raw_events)
            extracted_summary = dict((existing_bundle.incident_attributes or {}).get("extracted_summary") or {})
            local_db_event_count = len(incident.__dict__.get("events") or [])
            siem_probe = (
                dict(existing_bundle.historical_query_results[-1])
                if existing_bundle.historical_query_results
                else None
            )
            siem_recovered_cnt = int((existing_bundle.retrieval_metadata or {}).get("siem_recovered_count") or 0)
            avail_class = existing_bundle.evidence_availability_class
            avail_detail = existing_bundle.availability_detail
        else:
            raw_events, extracted_summary = UniversalPromptEngine.extract_sanitized_events_and_summary(incident)
            local_db_event_count = len(incident.__dict__.get("events") or [])
            if "local_event_store_reader" not in tools_invoked:
                tools_invoked.append("local_event_store_reader")
                queries_executed += 1

            siem_probe = None
            siem_recovered_cnt = 0
            prior_unavail_snap: Optional[EvidencePreservationSnapshot] = None
            if local_db_event_count == 0:
                pres_row = (
                    await db.execute(
                        select(EvidencePreservationSnapshot)
                        .where(
                            EvidencePreservationSnapshot.customer == tenant,
                            EvidencePreservationSnapshot.fortisiem_incident_id == requirements.incident_id,
                            EvidencePreservationSnapshot.raw_event_count > 0,
                        )
                        .order_by(desc(EvidencePreservationSnapshot.created_at))
                        .limit(1)
                    )
                ).scalar_one_or_none()
                if pres_row is not None and isinstance(pres_row.raw_events_json, list) and pres_row.raw_events_json:
                    raw_events = list(pres_row.raw_events_json)
                    siem_recovered_cnt = int(pres_row.raw_event_count or len(raw_events))
                    if "evidence_preservation_store_cache" not in tools_invoked:
                        tools_invoked.append("evidence_preservation_store_cache")
                elif allow_live_siem_query:
                    prior_unavail_snap = (
                        await db.execute(
                            select(EvidencePreservationSnapshot)
                            .where(
                                EvidencePreservationSnapshot.customer == tenant,
                                EvidencePreservationSnapshot.fortisiem_incident_id == requirements.incident_id,
                                EvidencePreservationSnapshot.evidence_availability_status.in_(
                                    (
                                        EvidenceAvailabilityClass.CONFIRMED_RETENTION_EXPIRY.value,
                                        EvidenceAvailabilityClass.CONNECTOR_OR_PERMISSION_FAILURE.value,
                                    )
                                ),
                            )
                            .order_by(desc(EvidencePreservationSnapshot.created_at))
                            .limit(1)
                        )
                    ).scalar_one_or_none()

            src_cooldown_key = f"SIEM_EVENT_CONNECTOR:{tenant}"
            cool_entry = _SIEM_UNAVAILABLE_SOURCE_COOLDOWN.get(src_cooldown_key)
            now_dt = utc_now()
            in_cooldown = bool(
                cool_entry
                and (now_dt - cool_entry["failed_at"]).total_seconds() < _SIEM_COOLDOWN_SECONDS
            )

            if (
                allow_live_siem_query
                and siem_recovered_cnt == 0
                and (local_db_event_count == 0 or "RAW_EVENTS" in requested_targets)
            ):
                if prior_unavail_snap is not None and prior_unavail_snap.evidence_availability_status == EvidenceAvailabilityClass.CONFIRMED_RETENTION_EXPIRY.value:
                    siem_probe = dict((prior_unavail_snap.provenance_json or {}).get("siem_probe") or {"siem_reachable": True, "retention_horizon_confirmed": True, "event_query_succeeded": True})
                    limitations.append("SKIPPED_REDUNDANT_QUERY:EXPIRED_RETENTION_PRESERVED")
                elif in_cooldown:
                    siem_probe = {"siem_reachable": False, "http_status": cool_entry.get("http_status"), "error": cool_entry.get("reason")}
                    limitations.append(f"SKIPPED_UNAVAILABLE_SOURCE_COOLDOWN:{src_cooldown_key}")
                else:
                    try:
                        from app.services.fortisiem_service import FortiSIEMService
                        fsi = FortiSIEMService(db)
                        snap_res = await fsi.acquire_complete_incident_events_snapshot(
                            requirements.incident_id,
                            include_events=True,
                        )
                        tools_invoked.append("fortisiem_paginated_event_connector")
                        queries_executed += 1
                        http_st = snap_res.get("http_status")
                        err_txt = str(snap_res.get("error") or "")
                        err_l = err_txt.lower()
                        is_purged_400 = (http_st == 400 and ("invalid incident id" in err_l or "could not find this incident" in err_l))
                        siem_probe = {
                            "siem_reachable": snap_res.get("siem_reachable", False),
                            "http_status": http_st,
                            "error": err_txt or None,
                            "source_reported_count": snap_res.get("source_reported_count"),
                            "event_query_succeeded": bool((snap_res.get("event_query_status") or {}).get("event_query_succeeded")) or is_purged_400,
                            "retention_horizon_confirmed": bool(snap_res.get("retention_horizon_confirmed")) or is_purged_400,
                            "invalid_query_scope": bool((snap_res.get("event_query_status") or {}).get("invalid_query_scope") or snap_res.get("invalid_query_scope")),
                        }
                        if snap_res.get("events"):
                            raw_events = list(snap_res["events"])
                            siem_recovered_cnt = len(raw_events)
                        elif http_st in (401, 403, 502, 503) or snap_res.get("siem_reachable") is False:
                            _SIEM_UNAVAILABLE_SOURCE_COOLDOWN[src_cooldown_key] = {
                                "failed_at": now_dt,
                                "http_status": http_st,
                                "reason": err_txt or f"HTTP {http_st}",
                            }
                    except Exception as exc:
                        siem_probe = {"siem_reachable": False, "error": str(exc)[:240]}
                        limitations.append(f"LIVE_SIEM_ACQUISITION_ERROR:{str(exc)[:160]}")

            genuine_ev_cnt = local_db_event_count + siem_recovered_cnt
            avail_class, avail_detail = classify_historical_evidence_availability(
                raw_event_count=genuine_ev_cnt,
                local_db_event_count=local_db_event_count,
                siem_probe_result=siem_probe,
                incident_timestamp_utc=requirements.incident_timestamp_utc,
            )

        genuine_ev_cnt = local_db_event_count + siem_recovered_cnt

        # 2. Load FSI Rule Context & Tenant-Scoped Dependencies (strict tenant isolation)
        if is_targeted_retry and "DEPENDENCIES" not in requested_targets:
            resolved_deps = dict(existing_bundle.resolved_dependencies)
            hist_ver_status = existing_bundle.historical_version_status or requirements.historical_version_status
            rule_provenance = dict(existing_bundle.rule_provenance)
        else:
            resolved_deps, hist_ver_status, rule_provenance = await IntelligencePackageBuilder.load_fsi_rule_context(
                db, incident, rule
            )
            if "fortisiem_dependency_resolver" not in tools_invoked:
                tools_invoked.append("fortisiem_dependency_resolver")
                queries_executed += 1

        dep_conflicts = dict(rule_provenance.get("dependency_conflicts") or {})
        unresolved_deps = [d for d in requirements.required_dependencies if d not in resolved_deps]
        if requirements.required_dependencies and not any(p.evidence_item_id == f"PROV-DEPS-{requirements.incident_id}" for p in provenance_records):
            provenance_records.append(
                EvidenceProvenanceRecord(
                    evidence_item_id=f"PROV-DEPS-{requirements.incident_id}",
                    category="DEPENDENCY",
                    tenant_scope=tenant,
                    source="RuleDependency_TenantResolver",
                    collection_time_utc=now_iso,
                    applicable_event_time_utc=requirements.incident_timestamp_utc,
                    integrity_sha256=str(rule_provenance.get("dependency_snapshot_digest") or canonical_sha256(resolved_deps)),
                    reliability_limitations=[f"UNRESOLVED:{d}" for d in unresolved_deps],
                    summary=f"Resolved {len(resolved_deps)} dependencies; unresolved={len(unresolved_deps)}.",
                )
            )

        # 3. Extract observed entities & query Tenant-Scoped Organizational Context (FND-12 parity)
        norm_result, norm_payload, _ = UniversalPromptEngine.prepare_canonical_incident(
            incident=incident,
            rule=rule,
            fortisiem_incident_id=requirements.incident_id,
            raw_events_override=(raw_events if local_db_event_count == 0 and siem_recovered_cnt > 0 else None),
        )
        observed_entities = UniversalPromptEngine.extract_observed_entities(norm_result, rule)
        for extra_ip in (
            getattr(incident, "source_ip", None),
            getattr(incident, "destination_ip", None),
            getattr(incident, "reporting_ip", None),
            extracted_summary.get("source_ip"),
            extracted_summary.get("destination_ip"),
        ):
            if extra_ip and str(extra_ip).strip() not in observed_entities["ips"]:
                observed_entities["ips"].append(str(extra_ip).strip())
        if getattr(incident, "source_ip", None) and str(incident.source_ip).strip() not in observed_entities["src_ips"]:
            observed_entities["src_ips"].append(str(incident.source_ip).strip())
        if getattr(incident, "destination_ip", None) and str(incident.destination_ip).strip() not in observed_entities["dst_ips"]:
            observed_entities["dst_ips"].append(str(incident.destination_ip).strip())
        for extra_host in (getattr(incident, "reporting_device", None), extracted_summary.get("reporting_device")):
            if extra_host and str(extra_host).strip().lower() not in [h.lower() for h in observed_entities["hosts"]]:
                observed_entities["hosts"].append(str(extra_host).strip())
        if extracted_summary.get("user") and str(extracted_summary["user"]).strip() not in observed_entities["users"]:
            observed_entities["users"].append(str(extracted_summary["user"]).strip())
        if extracted_summary.get("dest_port") and str(extracted_summary["dest_port"]).strip() not in observed_entities["ports"]:
            observed_entities["ports"].append(str(extracted_summary["dest_port"]).strip())

        inc_ts_dt = None
        if requirements.incident_timestamp_utc:
            try:
                from datetime import datetime, timezone
                dt_parsed = datetime.fromisoformat(requirements.incident_timestamp_utc.replace("Z", "+00:00"))
                inc_ts_dt = dt_parsed.astimezone(timezone.utc).replace(tzinfo=None) if dt_parsed.tzinfo else dt_parsed
            except Exception:
                inc_ts_dt = None

        observed_entities["rule_id"] = requirements.rule_id
        observed_entities["archetype"] = requirements.archetype
        org_context = await OrganizationalContextService.resolve_relevant_context(
            db,
            customer=tenant,
            allowed_context_types=requirements.organizational_context_requirements or [],
            observed_entities=observed_entities,
            incident_timestamp=inc_ts_dt,
        )
        tools_invoked.append("organizational_context_registry")
        queries_executed += 1

        tenant_env_summary: Dict[str, Any] = {
            "tenant": tenant,
            "profile_configured": bool((requirements.tenant_intelligence_requirements or {}).get("profile_configured", False)),
            "context_version_hash": org_context.get("context_version_hash"),
            "cache_version": org_context.get("cache_version"),
            "cache_hit": bool(org_context.get("cache_hit", False)),
            "applied_intelligence_refs": list(org_context.get("applied_intelligence_refs") or []),
            "matched_count": len(list(org_context.get("matched_records") or [])),
            "authorizes_activity": bool(org_context.get("authorizes_activity", False)),
        }

        matched_org = list(org_context.get("matched_records") or [])
        sec_policies = [r for r in matched_org if str(r.get("context_type") or "").upper() == "SECURITY_POLICY"]
        chg_maint = [
            r
            for r in matched_org
            if str(r.get("context_type") or "").upper() in ("APPROVED_CONFIG_CHANGE", "MAINTENANCE_WINDOW", "AUTHORIZED_TESTING_WINDOW")
        ]
        assets_cmdb = [
            r
            for r in matched_org
            if str(r.get("context_type") or "").upper() in ("ASSET_INVENTORY", "CRITICAL_ASSET", "SERVER_CLASSIFICATION", "DEVICE_OWNERSHIP")
        ]
        threat_intel_org = [
            r
            for r in matched_org
            if str(r.get("context_type") or "").upper() in ("THREAT_CONTEXT", "PROHIBITED_SOFTWARE")
        ]

        provenance_records = [p for p in provenance_records if p.evidence_item_id != f"PROV-ORG-{requirements.incident_id}"]
        provenance_records.append(
            EvidenceProvenanceRecord(
                evidence_item_id=f"PROV-ORG-{requirements.incident_id}",
                category="ORG_CONTEXT",
                tenant_scope=tenant,
                source="OrganizationalContextService",
                collection_time_utc=now_iso,
                applicable_event_time_utc=requirements.incident_timestamp_utc,
                integrity_sha256=canonical_sha256(org_context),
                reliability_limitations=(
                    ["NO_AUTHORIZING_RECORDS_APPROVED"] if not org_context.get("authorizes_activity") else []
                ),
                summary=f"status={org_context.get('context_status')}, matched={len(matched_org)}, authorizes={org_context.get('authorizes_activity')}",
            )
        )

        # 4. Tenant-scoped related incidents, historical telemetry baselines & Verified Semantic RAG precedents
        if is_targeted_retry:
            related_incidents = list(existing_bundle.related_incidents)
            rag_block = existing_bundle.rag_precedents_block
            historical_baselines = dict(existing_bundle.historical_baselines)
        else:
            related_incidents = []
            rag_block = ""
            historical_baselines = {}
            if requirements.tenant_valid:
                try:
                    rel_q = (
                        select(Incident)
                        .where(
                            Incident.customer == tenant,
                            Incident.incident_id != requirements.incident_id,
                            Incident.event_type == getattr(incident, "event_type", ""),
                        )
                        .order_by(desc(Incident.created_at))
                        .limit(5)
                    )
                    rel_rows = (await db.execute(rel_q)).scalars().all()
                    related_incidents = [
                        {
                            "incident_id": r.incident_id,
                            "event_type": r.event_type,
                            "severity": r.severity,
                            "source_ip": r.source_ip,
                            "reporting_ip": r.reporting_ip,
                        }
                        for r in rel_rows
                    ]
                    tools_invoked.append("related_incident_correlator")
                    queries_executed += 1

                    # Populate safe tenant-scoped historical telemetry baseline (strictly non-GT) for statistical rules
                    if (requirements.threshold_requirements or {}).get("statistical_baselines") and rel_rows:
                        hist_counts: List[int] = []
                        for rr in rel_rows:
                            rp = getattr(rr, "raw_payload", None)
                            if isinstance(rp, dict):
                                try:
                                    cnt_v = int(rp.get("count") or rp.get("incidentCount") or 0)
                                    if cnt_v > 0:
                                        hist_counts.append(cnt_v)
                                except (TypeError, ValueError):
                                    pass
                        historical_baselines = {
                            "same_rule_recent_incidents": len(rel_rows),
                            "observed_counts": hist_counts[:5],
                            "avg_incident_count": round(sum(hist_counts) / len(hist_counts), 2) if hist_counts else None,
                            "ground_truth_excluded": True,
                        }
                        tools_invoked.append("historical_baseline_lookup")
                except Exception:
                    pass

                if rule is not None and getattr(rule, "id", None) and requirements.incident_category in (
                    requirements.incident_category.SECURITY,
                    requirements.incident_category.POLICY,
                ):
                    try:
                        rag_res = await VerifiedSemanticRetrievalService.retrieve_verified_precedents(
                            db=db,
                            incident=incident,
                            rule_id=rule.id,
                            max_precedents=2,
                        )
                        rag_block = rag_res.formatted_rag_block or ""
                        tools_invoked.append("threat_intel_and_rag_retriever")
                        queries_executed += 1
                    except Exception:
                        pass

        # 5. Immediate Evidence Preservation snapshot (deduplicated & immutable)
        pres_snap = await EvidencePreservationService.preserve_incident_evidence(
            db,
            incident=incident,
            rule=rule,
            raw_events=raw_events,
            dependency_members=resolved_deps,
            dependency_snapshot_sha256=str(rule_provenance.get("dependency_snapshot_digest") or ""),
            org_context_snapshot={
                "context_status": org_context.get("context_status"),
                "authorizes_activity": org_context.get("authorizes_activity"),
                "matched_count": len(matched_org),
                "matched_context_refs": [
                    {
                        "id": r.get("id"),
                        "record_version": r.get("record_version"),
                        "context_type": r.get("context_type"),
                        "grants_authorization": r.get("grants_authorization"),
                    }
                    for r in matched_org
                    if isinstance(r, dict)
                ],
            },
            availability_status=avail_class,
            genuine_event_count=genuine_ev_cnt,
            commit=False,
        )
        if "evidence_preservation_store" not in tools_invoked:
            tools_invoked.append("evidence_preservation_store")

        provenance_records = [p for p in provenance_records if p.evidence_item_id != f"PROV-RAW-{requirements.incident_id}"]
        provenance_records.append(
            EvidenceProvenanceRecord(
                evidence_item_id=f"PROV-RAW-{requirements.incident_id}",
                category="RAW_EVENT",
                tenant_scope=tenant,
                source="EvidencePreservationSnapshot" if local_db_event_count > 0 else "FortiSIEM_Or_DetailSummary",
                collection_time_utc=now_iso,
                applicable_event_time_utc=requirements.incident_timestamp_utc,
                integrity_sha256=pres_snap.raw_events_sha256,
                reliability_limitations=[avail_detail] if avail_class != EvidenceAvailabilityClass.EVIDENCE_PRESENT else [],
                summary=f"events={len(raw_events)}, availability={avail_class.value}",
            )
        )

        # Build retrieval metadata cleanly without false pagination conflict when incidentDetail recovered
        auth_req_flag = bool((requirements.applicable_verdict_criteria or {}).get("requires_authorization_for_fp", True))
        diag_state = classify_evidence_diagnostic_state(
            availability_class=avail_class,
            raw_event_count=len(raw_events),
            http_status=siem_probe.get("http_status") if siem_probe else None,
            error_text=siem_probe.get("error") if siem_probe else None,
            authorization_required=auth_req_flag,
            authorization_state=str(org_context.get("authorization_state") or "UNKNOWN"),
        )
        retrieval_meta: Dict[str, Any] = {
            "retrieved_event_count": len(raw_events),
            "local_db_event_count": local_db_event_count,
            "siem_recovered_count": siem_recovered_cnt,
            "evidence_availability_class": avail_class.value,
            "evidence_diagnostic_state": diag_state,
            "upstream_retention_expired": avail_class == EvidenceAvailabilityClass.CONFIRMED_RETENTION_EXPIRY,
            "completeness_status": (
                "COMPLETE"
                if (siem_probe and siem_probe.get("event_query_succeeded") and len(raw_events) > 0)
                else ("EMPTY_UPSTREAM" if avail_class == EvidenceAvailabilityClass.CONFIRMED_RETENTION_EXPIRY else None)
            ),
        }

        inc_attrs = {
            "incident_id": requirements.incident_id,
            "customer": tenant,
            "event_type": getattr(incident, "event_type", ""),
            "severity": getattr(incident, "severity", ""),
            "title": getattr(incident, "title", ""),
            "source_ip": getattr(incident, "source_ip", None),
            "destination_ip": getattr(incident, "destination_ip", None),
            "reporting_ip": getattr(incident, "reporting_ip", None),
            "reporting_device": getattr(incident, "reporting_device", None),
            "extracted_summary": extracted_summary,
            "canonical_payload": norm_payload,
        }

        return InvestigationEvidenceBundle(
            incident_id=requirements.incident_id,
            tenant_scope=tenant,
            preservation_snapshot_id=pres_snap.id,
            preservation_snapshot_sha256=pres_snap.snapshot_sha256,
            evidence_availability_class=avail_class,
            availability_detail=avail_detail,
            raw_events=raw_events,
            incident_attributes=inc_attrs,
            historical_query_results=[siem_probe] if siem_probe else [],
            related_incidents=related_incidents,
            assets_and_cmdb=assets_cmdb,
            resolved_dependencies=resolved_deps,
            dependency_metadata=dict(rule_provenance.get("dependency_metadata") or {}),
            unresolved_dependencies=unresolved_deps,
            dependency_conflicts=dep_conflicts,
            organizational_context=org_context,
            tenant_environment_summary=tenant_env_summary,
            security_policies=sec_policies,
            change_tickets_and_maintenance=chg_maint,
            threat_intelligence=threat_intel_org,
            historical_baselines=historical_baselines,
            rule_provenance=rule_provenance,
            historical_version_status=hist_ver_status or requirements.historical_version_status,
            rag_precedents_block=rag_block,
            provenance_records=provenance_records,
            tools_invoked=list(dict.fromkeys(tools_invoked)),
            queries_executed=queries_executed,
            retrieval_metadata=retrieval_meta,
            limitations=limitations,
        )
