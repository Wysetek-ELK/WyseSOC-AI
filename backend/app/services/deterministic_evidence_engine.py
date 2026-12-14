"""
AIS 3.2a — Deterministic Evidence Normalization, Provenance, Mathematics & Completeness Engine.

Guarantees:
- Preserves original raw events unchanged with SHA-256 content hashes.
- Distinguishes MISSING, EXPLICIT_NULL, EMPTY, ZERO, INVALID, UNVERIFIED, CONFLICTING, VERIFIED.
- Never treats missing numeric values as zero.
- Never invents normalized FortiSIEM event types from raw vendor event types without an explicit verified map.
- Uses exact integer arithmetic for nanosecond timestamps (no floating-point precision loss).
- Separates supplied, retrieved, original-triggering, and independently verified complete populations.
"""

from __future__ import annotations

import ipaddress
import re
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Set, Tuple

from app.schemas.intelligence_package import (
    FieldValueState,
    NormalizedEventEvidence,
    PopulationCompletenessResult,
    PopulationStatus,
    VerifiedTechnicalFact,
    canonical_sha256,
)
from app.services.evidence_normalization_service import parse_key_value_string
from app.services.model_payload_allowlist import FORBIDDEN_GROUND_TRUTH_KEYS

ENGINE_VERSION = "3.2a.1"

_TZ_OFFSET_RE = re.compile(r"^([+-])(\d{2}):?(\d{2})$")


def _parse_tz_offset(tz_str: Optional[str]) -> Optional[timezone]:
    if not tz_str:
        return None
    s = str(tz_str).strip()
    if s.upper() in ("Z", "UTC", "GMT"):
        return timezone.utc
    m = _TZ_OFFSET_RE.match(s)
    if not m:
        return None
    sign = 1 if m.group(1) == "+" else -1
    hours = int(m.group(2))
    minutes = int(m.group(3))
    if hours > 23 or minutes > 59:
        return None
    return timezone(timedelta(seconds=sign * (hours * 3600 + minutes * 60)))


def _parse_device_timestamp_ns(
    date_val: Any,
    time_val: Any,
    tz_val: Any,
    combined_ts: Any = None,
) -> Tuple[Optional[str], Optional[int], Optional[str], Optional[str]]:
    """
    Parses device date/time/timezone or combined ISO timestamp into exact integer nanoseconds.
    Returns (formatted_iso_or_raw, epoch_ns, tz_str, error_msg).
    """
    tz_str = str(tz_val).strip() if tz_val not in (None, "") else None
    tz_obj = _parse_tz_offset(tz_str) if tz_str else None

    if combined_ts not in (None, ""):
        raw_s = str(combined_ts).strip()
        try:
            iso_s = raw_s.replace("Z", "+00:00")
            dt = datetime.fromisoformat(iso_s)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=tz_obj or timezone.utc)
            epoch_s = int(dt.timestamp())
            ns = epoch_s * 1_000_000_000 + dt.microsecond * 1_000
            return raw_s, ns, tz_str or (dt.tzinfo.tzname(dt) if dt.tzinfo else None), None
        except Exception as exc:
            return raw_s, None, tz_str, f"Invalid combined device timestamp '{raw_s}': {exc}"

    if date_val in (None, "") and time_val in (None, ""):
        return None, None, tz_str, None

    if date_val in (None, "") or time_val in (None, ""):
        return f"{date_val or ''} {time_val or ''}".strip(), None, tz_str, "Incomplete device date/time pair"

    d_str = str(date_val).strip()
    t_str = str(time_val).strip()
    raw_combined = f"{d_str}T{t_str}{tz_str or ''}"
    try:
        # Handle fractional seconds if present
        if "." in t_str:
            base_t, frac_t = t_str.split(".", 1)
            frac_digits = "".join(ch for ch in frac_t if ch.isdigit())[:9].ljust(9, "0")
            extra_ns = int(frac_digits)
        else:
            base_t = t_str
            extra_ns = 0
        dt = datetime.strptime(f"{d_str} {base_t}", "%Y-%m-%d %H:%M:%S")
        if tz_str and tz_obj is None:
            return raw_combined, None, tz_str, f"Invalid timezone offset '{tz_str}'"
        dt = dt.replace(tzinfo=tz_obj or timezone.utc)
        # Exact integer seconds from Unix epoch (avoid float timestamp() rounding)
        epoch_dt = datetime(1970, 1, 1, tzinfo=timezone.utc)
        delta = dt.astimezone(timezone.utc) - epoch_dt
        total_sec = delta.days * 86400 + delta.seconds
        ns = total_sec * 1_000_000_000 + extra_ns
        return raw_combined, ns, tz_str, None
    except Exception as exc:
        return raw_combined, None, tz_str, f"Invalid device date/time '{raw_combined}': {exc}"


def _extract_attr_state(
    sources: List[Dict[str, Any]],
    candidate_keys: Tuple[str, ...],
    *,
    kind: str = "str",
) -> Tuple[Any, FieldValueState, Optional[str]]:
    """
    Extracts attribute across candidate raw dictionaries & keys while distinguishing
    MISSING, EXPLICIT_NULL, EMPTY, ZERO, INVALID, CONFLICTING, and VERIFIED.
    """
    present_raw: List[Tuple[str, Any]] = []
    saw_explicit_null = False
    saw_empty = False

    lowered_maps: List[Dict[str, Tuple[str, Any]]] = []
    for src in sources:
        if not isinstance(src, dict):
            continue
        lm: Dict[str, Tuple[str, Any]] = {}
        for k, v in src.items():
            kl = str(k).strip().lower()
            if kl in FORBIDDEN_GROUND_TRUTH_KEYS:
                continue
            lm[kl] = (str(k), v)
        lowered_maps.append(lm)

    for ck in candidate_keys:
        ck_l = ck.lower()
        for lm in lowered_maps:
            if ck_l in lm:
                orig_k, val = lm[ck_l]
                if val is None:
                    saw_explicit_null = True
                elif isinstance(val, str) and val.strip() == "":
                    saw_empty = True
                else:
                    present_raw.append((orig_k, val))

    if not present_raw:
        if saw_explicit_null:
            return None, FieldValueState.EXPLICIT_NULL, None
        if saw_empty:
            return None, FieldValueState.EMPTY, None
        return None, FieldValueState.MISSING, None

    parsed_vals: List[Any] = []
    for _, rv in present_raw:
        if kind == "int":
            try:
                if isinstance(rv, bool):
                    return None, FieldValueState.INVALID, f"Boolean not valid int: {rv}"
                s = str(rv).strip()
                iv = int(s)
                parsed_vals.append(iv)
            except (ValueError, TypeError):
                return None, FieldValueState.INVALID, f"Invalid integer value '{rv}'"
        else:
            parsed_vals.append(str(rv).strip())

    distinct = list(dict.fromkeys(parsed_vals))
    if len(distinct) > 1:
        return distinct[0], FieldValueState.CONFLICTING, f"Conflicting values observed: {distinct}"

    val = distinct[0]
    if kind == "int" and val == 0:
        return 0, FieldValueState.ZERO, None
    return val, FieldValueState.VERIFIED, None


def _parse_eventtime_ns(raw_val: Any) -> Tuple[Optional[int], FieldValueState, Optional[str]]:
    if raw_val is None:
        return None, FieldValueState.EXPLICIT_NULL, None
    if isinstance(raw_val, str) and raw_val.strip() == "":
        return None, FieldValueState.EMPTY, None
    if isinstance(raw_val, bool):
        return None, FieldValueState.INVALID, "Boolean is not a valid nanosecond eventtime"
    try:
        s = str(raw_val).strip()
        iv = int(s)
        if iv < 0:
            return None, FieldValueState.INVALID, f"Negative timestamp '{iv}'"
        # Heuristic safety check: if epoch seconds (10 digits), ms (13 digits), us (16 digits), ns (19 digits)
        if iv == 0:
            return 0, FieldValueState.ZERO, None
        if iv < 10_000_000_000:
            return iv * 1_000_000_000, FieldValueState.VERIFIED, None
        if iv < 10_000_000_000_000:
            return iv * 1_000_000, FieldValueState.VERIFIED, None
        if iv < 10_000_000_000_000_000:
            return iv * 1_000, FieldValueState.VERIFIED, None
        return iv, FieldValueState.VERIFIED, None
    except (ValueError, TypeError):
        return None, FieldValueState.INVALID, f"Malformed integer timestamp '{raw_val}'"


def format_ns_as_decimal_seconds(diff_ns: int) -> str:
    """Exact integer nanosecond difference formatted as seconds without float rounding."""
    sign = "-" if diff_ns < 0 else ""
    abs_ns = abs(int(diff_ns))
    secs = abs_ns // 1_000_000_000
    rem = abs_ns % 1_000_000_000
    return f"{sign}{secs}.{rem:09d}"


class DeterministicEvidenceNormalizer:
    """
    Produces canonical NormalizedEventEvidence records preserving original raw events unchanged
    and tracking explicit field availability states without inventing normalized event types.
    """

    @classmethod
    def normalize_events(
        cls,
        *,
        incident_id: str,
        raw_events: List[Dict[str, Any]],
        verified_event_type_map: Optional[Dict[str, str]] = None,
        source_system: str = "FortiSIEM",
    ) -> Tuple[List[NormalizedEventEvidence], List[str], List[str]]:
        """
        Normalizes a list of raw event dicts into NormalizedEventEvidence items.
        Returns (normalized_events, input_conflicts, material_unknowns).
        """
        vmap = verified_event_type_map or {}
        normalized: List[NormalizedEventEvidence] = []
        conflicts: List[str] = []
        unknowns: Set[str] = set()

        for idx, raw_evt in enumerate(raw_events, start=1):
            if not isinstance(raw_evt, dict):
                continue

            # Cross-incident isolation check
            evt_inc_id = raw_evt.get("incident_id") or raw_evt.get("incidentId")
            if evt_inc_id is not None and str(evt_inc_id).strip() and str(evt_inc_id).strip() != str(incident_id).strip():
                conflicts.append(
                    f"CROSS_INCIDENT_EVIDENCE_REJECTED: Event {idx} belongs to incident '{evt_inc_id}', expected '{incident_id}'."
                )
                continue

            ev_id = str(raw_evt.get("evidence_id") or raw_evt.get("eventId") or raw_evt.get("event_id") or f"E{idx}")
            raw_hash = canonical_sha256(raw_evt)

            attrs = dict(raw_evt.get("attribute") or raw_evt.get("attributes") or {})
            raw_msg = str(
                raw_evt.get("rawMessage")
                or raw_evt.get("raw_log")
                or raw_evt.get("rawEventLog")
                or raw_evt.get("Raw Event Log")
                or attrs.get("rawMessage")
                or attrs.get("raw_log")
                or attrs.get("Raw Event Log")
                or ""
            )
            kv_parsed = parse_key_value_string(raw_msg) if raw_msg else {}
            sources = [raw_evt, attrs, kv_parsed]

            field_states: Dict[str, FieldValueState] = {}
            limitations: List[str] = []

            def _get(keys: Tuple[str, ...], fname: str, kind: str = "str") -> Any:
                val, st, note = _extract_attr_state(sources, keys, kind=kind)
                field_states[fname] = st
                if st == FieldValueState.CONFLICTING and note:
                    conflicts.append(f"Event {ev_id} field '{fname}': {note}")
                elif st == FieldValueState.INVALID and note:
                    limitations.append(f"Event {ev_id} field '{fname}': {note}")
                return val

            device_id = _get(("device", "devname", "reportingDevice", "incidentRptDevName"), "device_identity")
            if device_id is None:
                device_id = _get(("hostname", "hostName"), "device_identity")
            # Separate vendor raw subtype/logid from FortiSIEM Event Type column so hierarchical
            # pairs (e.g. Prisma SASE Subtype='file' + eventType='PaloAltoPrismaSASE-THREAT-file')
            # do not trigger false intra-event conflicts.
            raw_ev_type = _get(("raw_event_type", "subtype", "logid_type", "rawEventType"), "raw_event_type")
            if raw_ev_type is None:
                raw_ev_type = _get(("eventType",), "raw_event_type")
            norm_ev_type = _get(("normalized_event_type", "fortisiem_event_type", "normalizedEventType"), "normalized_event_type")

            mapping_prov = "UNMAPPED_RAW_ONLY"
            if norm_ev_type is not None:
                mapping_prov = "EXPLICIT_VERIFIED_MAPPING"
            elif raw_ev_type and str(raw_ev_type) in vmap:
                norm_ev_type = vmap[str(raw_ev_type)]
                field_states["normalized_event_type"] = FieldValueState.VERIFIED
                mapping_prov = "VERIFIED_EVENT_TYPE_TAXONOMY"
            elif (
                attrs.get("Event Type")
                and (
                    str(attrs.get("Event Parse Status") or "").strip() == "1"
                    or bool(str(attrs.get("Event Parser Name") or "").strip())
                )
            ):
                # FortiSIEM parser explicitly recorded a parsed Event Type (e.g. CrowdStrike/Prisma SASE)
                norm_ev_type = str(attrs["Event Type"]).strip()
                field_states["normalized_event_type"] = FieldValueState.VERIFIED
                mapping_prov = "FORTISIEM_PARSED_EVENT_TYPE"
            else:
                # Never invent a normalized FortiSIEM event type solely from a raw vendor event type
                field_states["normalized_event_type"] = FieldValueState.UNVERIFIED
                unknowns.add("normalized_fortisiem_event_type")
                limitations.append(
                    f"Raw event type '{raw_ev_type}' has no verified normalized FortiSIEM event-type mapping."
                )

            src_ip = _get(("source_ip", "srcip", "srcIpAddr", "src", "sourceIp", "Source IP"), "source_ip")
            dst_ip = _get(("destination_ip", "dstip", "destIpAddr", "dst", "destIp", "destinationIp", "Destination IP"), "destination_ip")
            src_port = _get(("source_port", "srcport", "srcIpPort", "srcPort", "Source TCP/UDP Port", "Source Port"), "source_port", kind="int")
            dst_port = _get(("destination_port", "dstport", "destIpPort", "destPort", "Destination TCP/UDP Port", "Destination Port"), "destination_port", kind="int")
            proto = _get(("protocol", "proto", "ipProtocol", "IP Protocol"), "protocol")
            dst_country = _get(("destination_country", "dstcountry", "destCountry", "country", "Destination Country"), "destination_country")
            dst_host = _get(("destination_hostname", "hostname", "destName", "destDomain", "domain", "Destination Host Name", "Domain Name"), "destination_hostname")
            web_cat = _get(("website_category", "webCategory", "catdesc", "category_name"), "website_category")
            web_cat_id = _get(("website_category_id", "cat", "webCategoryId"), "website_category_id")
            fw_action = _get(("action", "firewall_action", "firewallAction", "fwAction", "Firewall Action"), "firewall_action")
            direction = _get(("direction", "trafficDirection"), "direction")
            policy_id = _get(("firewall_policy_id", "policyid", "policyId", "Firewall Rule"), "firewall_policy_id")
            profile = _get(("profile", "utmprofile", "securityProfile", "Profile Details"), "profile")
            bytes_sent = _get(("bytes_sent", "sent_bytes", "sentbyte", "sentBytes64", "sentBytes", "Sent Bytes64", "Sent Bytes"), "bytes_sent", kind="int")
            bytes_recv = _get(("bytes_received", "received_bytes", "rcvdbyte", "recvBytes64", "rcvdBytes", "recvBytes", "Received Bytes64", "Received Bytes"), "bytes_received", kind="int")

            # Timestamps
            tz_val = _get(("timezone", "tz"), "timezone")
            date_val = raw_evt.get("date") or attrs.get("date") or kv_parsed.get("date")
            time_val = raw_evt.get("device_time") or raw_evt.get("time") or attrs.get("device_time") or attrs.get("time") or kv_parsed.get("time")
            combined_dev_ts = raw_evt.get("device_timestamp") or attrs.get("device_timestamp")
            dev_ts_str, dev_ts_ns, resolved_tz, dev_ts_err = _parse_device_timestamp_ns(
                date_val, time_val, tz_val, combined_ts=combined_dev_ts
            )
            if dev_ts_err:
                field_states["device_timestamp"] = FieldValueState.INVALID
                limitations.append(dev_ts_err)
            elif dev_ts_ns is not None:
                field_states["device_timestamp"] = FieldValueState.VERIFIED
            else:
                field_states["device_timestamp"] = FieldValueState.MISSING

            raw_et = None
            has_et = False
            for et_k in ("eventtime", "eventTime", "eventTimeNano"):
                for src_d in (raw_evt, attrs, kv_parsed):
                    if et_k in src_d:
                        raw_et = src_d.get(et_k)
                        has_et = True
                        break
                if has_et:
                    break
            if not has_et:
                et_ns, et_state, et_err = None, FieldValueState.MISSING, None
            else:
                et_ns, et_state, et_err = _parse_eventtime_ns(raw_et)
            field_states["original_eventtime"] = et_state
            if et_err:
                limitations.append(f"Event {ev_id} eventtime error: {et_err}")

            rx_raw = raw_evt.get("event_receive_time") or raw_evt.get("receiveTime") or attrs.get("receiveTime")
            if rx_raw in (None, ""):
                rx_ms = None
                field_states["event_receive_timestamp"] = (
                    FieldValueState.EXPLICIT_NULL if "receiveTime" in raw_evt or "event_receive_time" in raw_evt else FieldValueState.MISSING
                )
            else:
                try:
                    rx_ms = int(str(rx_raw).strip())
                    field_states["event_receive_timestamp"] = FieldValueState.VERIFIED
                except (ValueError, TypeError):
                    rx_ms = None
                    field_states["event_receive_timestamp"] = FieldValueState.INVALID
                    limitations.append(f"Event {ev_id} invalid event_receive_timestamp '{rx_raw}'")

            if any(st in (FieldValueState.INVALID, FieldValueState.CONFLICTING) for st in field_states.values()):
                p_status = "PARTIAL_WITH_ERRORS"
            elif dev_ts_ns is None and et_ns is None:
                p_status = "PARTIAL"
            else:
                p_status = "PARSED_OK"

            normalized.append(
                NormalizedEventEvidence(
                    evidence_id=ev_id,
                    incident_id=str(incident_id),
                    raw_event_ref=f"raw:{incident_id}:{ev_id}",
                    raw_event_hash=raw_hash,
                    source_system=source_system,
                    device_identity=device_id,
                    raw_event_type=raw_ev_type,
                    normalized_event_type=norm_ev_type,
                    normalization_mapping_provenance=mapping_prov,
                    source_ip=src_ip,
                    destination_ip=dst_ip,
                    source_port=src_port,
                    destination_port=dst_port,
                    protocol=proto,
                    destination_country=dst_country,
                    destination_hostname=dst_host,
                    website_category=web_cat,
                    website_category_id=web_cat_id,
                    firewall_action=fw_action,
                    direction=direction,
                    firewall_policy_id=policy_id,
                    profile=profile,
                    bytes_sent=bytes_sent,
                    bytes_received=bytes_recv,
                    device_timestamp=dev_ts_str,
                    device_timestamp_epoch_ns=dev_ts_ns,
                    original_eventtime_ns=et_ns,
                    event_receive_timestamp_ms=rx_ms,
                    timezone=resolved_tz or tz_val,
                    parsing_status=p_status,
                    field_availability=field_states,
                    evidence_provenance="SOURCE_RECORDED",
                    evidence_limitations=limitations,
                    raw_attributes={
                        **{k: v for k, v in kv_parsed.items() if str(k).lower() not in FORBIDDEN_GROUND_TRUTH_KEYS},
                        **{k: v for k, v in attrs.items() if str(k).lower() not in FORBIDDEN_GROUND_TRUTH_KEYS},
                    },
                )
            )

        return normalized, conflicts, sorted(unknowns)


class DeterministicMathEngine:
    """
    Exact Python arithmetic for counts, distinct values, summations, min/max/avg,
    exact integer nanosecond timestamp differences, and window membership.
    """

    @staticmethod
    def compute_event_facts(
        *,
        events: List[NormalizedEventEvidence],
        rule_version: str = "1",
    ) -> Tuple[List[VerifiedTechnicalFact], Dict[str, Any]]:
        facts: List[VerifiedTechnicalFact] = []
        ev_refs = [e.evidence_id for e in events]

        supplied_count = len(events)
        facts.append(
            VerifiedTechnicalFact(
                fact_id="FACT-SUPPLIED-EVENT-COUNT",
                fact_type="supplied_event_count",
                fact_value=supplied_count,
                unit="events",
                evidence_references=ev_refs,
                derivation_method="len(normalized_events)",
                verification_status="VERIFIED",
                parser_version=ENGINE_VERSION,
                rule_version=rule_version,
            )
        )

        # Distinct sources (only verified non-null source IPs)
        distinct_srcs = sorted({e.source_ip for e in events if e.source_ip is not None})
        facts.append(
            VerifiedTechnicalFact(
                fact_id="FACT-OBSERVED-DISTINCT-SRC",
                fact_type="observed_distinct_source_count",
                fact_value=len(distinct_srcs),
                unit="distinct_ips",
                evidence_references=[e.evidence_id for e in events if e.source_ip is not None],
                derivation_method="count(distinct non-null source_ip)",
                verification_status="VERIFIED" if distinct_srcs or supplied_count == 0 else "UNKNOWN",
                parser_version=ENGINE_VERSION,
                rule_version=rule_version,
            )
        )

        # Bytes sent / received — never treat missing as zero!
        valid_sent = [e.bytes_sent for e in events if e.bytes_sent is not None]
        valid_recv = [e.bytes_received for e in events if e.bytes_received is not None]
        total_sent = sum(valid_sent) if valid_sent else None
        total_recv = sum(valid_recv) if valid_recv else None

        facts.append(
            VerifiedTechnicalFact(
                fact_id="FACT-TOTAL-SENT-BYTES",
                fact_type="total_sent_bytes",
                fact_value=total_sent,
                unit="bytes",
                evidence_references=[e.evidence_id for e in events if e.bytes_sent is not None],
                derivation_method="sum(non-null bytes_sent)",
                verification_status="VERIFIED" if total_sent is not None else "UNKNOWN",
                parser_version=ENGINE_VERSION,
                rule_version=rule_version,
            )
        )
        facts.append(
            VerifiedTechnicalFact(
                fact_id="FACT-TOTAL-RECEIVED-BYTES",
                fact_type="total_received_bytes",
                fact_value=total_recv,
                unit="bytes",
                evidence_references=[e.evidence_id for e in events if e.bytes_received is not None],
                derivation_method="sum(non-null bytes_received)",
                verification_status="VERIFIED" if total_recv is not None else "UNKNOWN",
                parser_version=ENGINE_VERSION,
                rule_version=rule_version,
            )
        )

        # Exact integer nanosecond eventtime span
        et_vals = [e.original_eventtime_ns for e in events if e.original_eventtime_ns is not None]
        et_diff_ns: Optional[int] = None
        et_dur_str: Optional[str] = None
        if len(et_vals) >= 2:
            et_diff_ns = max(et_vals) - min(et_vals)
            et_dur_str = format_ns_as_decimal_seconds(et_diff_ns)
            facts.append(
                VerifiedTechnicalFact(
                    fact_id="FACT-EVENTTIME-DIFF-NS",
                    fact_type="eventtime_difference_nanoseconds",
                    fact_value=et_diff_ns,
                    unit="nanoseconds",
                    evidence_references=[e.evidence_id for e in events if e.original_eventtime_ns is not None],
                    derivation_method="max(original_eventtime_ns) - min(original_eventtime_ns)",
                    verification_status="VERIFIED",
                    parser_version=ENGINE_VERSION,
                    rule_version=rule_version,
                )
            )
            facts.append(
                VerifiedTechnicalFact(
                    fact_id="FACT-EVENTTIME-DURATION-SEC",
                    fact_type="eventtime_duration_seconds",
                    fact_value=et_dur_str,
                    unit="seconds",
                    evidence_references=[e.evidence_id for e in events if e.original_eventtime_ns is not None],
                    derivation_method="exact_decimal(eventtime_difference_nanoseconds / 1e9)",
                    verification_status="VERIFIED",
                    parser_version=ENGINE_VERSION,
                    rule_version=rule_version,
                )
            )

        # Device timestamp span (exact integer seconds)
        dev_vals_ns = [e.device_timestamp_epoch_ns for e in events if e.device_timestamp_epoch_ns is not None]
        dev_dur_sec: Optional[int] = None
        if len(dev_vals_ns) >= 2:
            dev_span_ns = max(dev_vals_ns) - min(dev_vals_ns)
            dev_dur_sec = dev_span_ns // 1_000_000_000
            facts.append(
                VerifiedTechnicalFact(
                    fact_id="FACT-DEVICE-TIMESTAMP-DURATION-SEC",
                    fact_type="device_timestamp_duration_seconds",
                    fact_value=dev_dur_sec,
                    unit="seconds",
                    evidence_references=[e.evidence_id for e in events if e.device_timestamp_epoch_ns is not None],
                    derivation_method="(max(device_timestamp_ns) - min(device_timestamp_ns)) // 1_000_000_000",
                    verification_status="VERIFIED",
                    parser_version=ENGINE_VERSION,
                    rule_version=rule_version,
                )
            )

        summary = {
            "supplied_event_count": supplied_count,
            "observed_distinct_source_count": len(distinct_srcs),
            "distinct_sources": distinct_srcs,
            "total_sent_bytes": total_sent,
            "total_received_bytes": total_recv,
            "min_sent_bytes": min(valid_sent) if valid_sent else None,
            "max_sent_bytes": max(valid_sent) if valid_sent else None,
            "avg_sent_bytes": (sum(valid_sent) / len(valid_sent)) if valid_sent else None,
            "device_timestamp_duration_seconds": dev_dur_sec,
            "eventtime_difference_nanoseconds": et_diff_ns,
            "eventtime_duration_seconds": et_dur_str,
        }
        return facts, summary

    @staticmethod
    def compute_multi_event_distribution_summary(
        *,
        events: List[NormalizedEventEvidence],
        population_completeness: Optional[PopulationCompletenessResult] = None,
        incident_metadata: Optional[Dict[str, Any]] = None,
        rule_version: str = "1",
    ) -> Tuple[Dict[str, Any], List[VerifiedTechnicalFact]]:
        """
        AIS 4.1 Cycle 1 deterministic multi-event aggregation over deduplicated raw events.
        Preserves distinct source/destination/port/protocol/action/domain/category/user distributions,
        time window, and explicit population completeness status without summing cumulative counters.
        """
        from collections import Counter

        im = incident_metadata or {}
        supplied_count = len(events)

        # Deduplicate strictly by event identity in case duplicate wrapper objects appear
        seen_ev_keys: Set[str] = set()
        dedup_events: List[NormalizedEventEvidence] = []
        for idx, ev in enumerate(events):
            dedup_k = f"{ev.evidence_id}:{ev.raw_event_hash or idx}"
            if dedup_k in seen_ev_keys:
                continue
            seen_ev_keys.add(dedup_k)
            dedup_events.append(ev)

        observed_count = len(dedup_events)
        orig_trig = population_completeness.original_triggering_count if population_completeness else None
        if orig_trig is None:
            raw_ic = im.get("incidentCount") or im.get("original_trigger_count")
            try:
                orig_trig = int(raw_ic) if raw_ic is not None else None
            except (ValueError, TypeError):
                orig_trig = None

        pop_status = population_completeness.status if population_completeness else PopulationStatus.UNKNOWN
        if pop_status == PopulationStatus.COMPLETE:
            comp_label = "COMPLETE_OBSERVED_POPULATION"
        elif (
            pop_status == PopulationStatus.INCOMPLETE
            or (orig_trig is not None and orig_trig > observed_count)
            or observed_count == 100
        ):
            comp_label = "PARTIAL_OBSERVED_SAMPLE"
        else:
            comp_label = "SOURCE_POPULATION_UNKNOWN"

        def _attr_val(ev: NormalizedEventEvidence, keys: Tuple[str, ...]) -> Optional[str]:
            attrs_l = {str(k).strip().lower(): v for k, v in (ev.raw_attributes or {}).items()}
            for k in keys:
                val = attrs_l.get(k.lower())
                if val not in (None, "", "null"):
                    return str(val).strip()
            return None

        src_ips: Counter[str] = Counter()
        dst_ips: Counter[str] = Counter()
        src_ports: Counter[int] = Counter()
        dst_ports: Counter[int] = Counter()
        protos: Counter[str] = Counter()
        actions: Counter[str] = Counter()
        ev_types: Counter[str] = Counter()
        dst_hosts: Counter[str] = Counter()
        web_cats: Counter[str] = Counter()
        src_countries: Counter[str] = Counter()
        dst_countries: Counter[str] = Counter()
        services: Counter[str] = Counter()
        severities: Counter[str] = Counter()
        users: Counter[str] = Counter()
        policies: Counter[str] = Counter()
        directions: Counter[str] = Counter()
        dst_orgs: Counter[str] = Counter()
        traffic_scopes: Counter[str] = Counter()

        def _is_rfc1918_or_private(ip_s: Optional[str]) -> Optional[bool]:
            if not ip_s:
                return None
            try:
                addr = ipaddress.ip_address(str(ip_s).strip())
                return bool(addr.is_private)
            except ValueError:
                return None

        _SPECIAL_USE_NETS = (
            ipaddress.ip_network("192.0.0.0/24"),
            ipaddress.ip_network("192.0.2.0/24"),
            ipaddress.ip_network("198.51.100.0/24"),
            ipaddress.ip_network("203.0.113.0/24"),
            ipaddress.ip_network("100.64.0.0/10"),
            ipaddress.ip_network("169.254.0.0/16"),
            ipaddress.ip_network("224.0.0.0/4"),
            ipaddress.ip_network("240.0.0.0/4"),
            ipaddress.ip_network("0.0.0.0/8"),
        )
        _RESTRICTED_SVC_PORTS = frozenset({21, 22, 23, 25, 110, 111, 135, 137, 139, 143, 445, 1433, 3306, 3389, 5900})

        def _classify_ip_space(ip_s: Optional[str]) -> str:
            if not ip_s:
                return "UNKNOWN"
            try:
                addr = ipaddress.ip_address(str(ip_s).strip())
                if any(addr in net for net in _SPECIAL_USE_NETS) or addr.is_loopback or addr.is_link_local or addr.is_multicast:
                    return "BOGON_OR_SPECIAL_USE"
                if addr.is_private:
                    return "RFC1918_PRIVATE"
                return "PUBLIC_ROUTABLE"
            except ValueError:
                return "UNKNOWN"

        ts_iso_pairs: List[Tuple[int, str]] = []
        sent_vals: List[int] = []
        recv_vals: List[int] = []
        eps_vals: List[Tuple[int, float]] = []
        ip_spaces: Counter[str] = Counter()

        for ev in dedup_events:
            if ev.source_ip:
                src_ips[ev.source_ip] += 1
                ip_spaces[f"src:{_classify_ip_space(ev.source_ip)}"] += 1
            if ev.destination_ip:
                dst_ips[ev.destination_ip] += 1
                ip_spaces[f"dst:{_classify_ip_space(ev.destination_ip)}"] += 1
            src_priv = _is_rfc1918_or_private(ev.source_ip)
            dst_priv = _is_rfc1918_or_private(ev.destination_ip)
            if src_priv is not None and dst_priv is not None:
                if src_priv and dst_priv:
                    traffic_scopes["INTERNAL_TO_INTERNAL"] += 1
                elif src_priv and not dst_priv:
                    traffic_scopes["INTERNAL_TO_EXTERNAL"] += 1
                elif (not src_priv) and dst_priv:
                    traffic_scopes["EXTERNAL_TO_INTERNAL"] += 1
                else:
                    traffic_scopes["EXTERNAL_TO_EXTERNAL"] += 1
            if ev.source_port is not None:
                src_ports[ev.source_port] += 1
            if ev.destination_port is not None:
                dst_ports[ev.destination_port] += 1
            if ev.protocol:
                protos[ev.protocol] += 1
            if ev.firewall_action:
                actions[ev.firewall_action] += 1
            et_lbl = ev.normalized_event_type or ev.raw_event_type
            if et_lbl:
                ev_types[et_lbl] += 1
            if ev.destination_hostname:
                dst_hosts[ev.destination_hostname] += 1
            if ev.website_category:
                web_cats[ev.website_category] += 1
            if ev.destination_country:
                dst_countries[ev.destination_country] += 1
            if ev.direction:
                directions[ev.direction] += 1
            if ev.bytes_sent is not None:
                sent_vals.append(ev.bytes_sent)
            if ev.bytes_received is not None:
                recv_vals.append(ev.bytes_received)

            sc = _attr_val(ev, ("srccountry", "source_country", "srcGeoCountry", "sourceCountry", "Source Country"))
            if sc:
                src_countries[sc] += 1
            svc = _attr_val(ev, ("service", "serviceName", "Service Name", "service_name", "network.service", "app", "appcat"))
            if svc:
                services[svc] += 1
            esv = _attr_val(ev, ("eventSeverity", "Event Severity", "event_severity", "severity"))
            if esv:
                severities[esv] += 1
            u = _attr_val(ev, ("user", "srcuser", "username", "xauthuser", "userName", "User"))
            if u:
                users[u] += 1
            pol = _attr_val(ev, ("policyname", "policy_name", "policyid", "policyId", "Firewall Rule"))
            if pol:
                policies[pol] += 1
            dorg = _attr_val(ev, ("dstorg", "destOrg", "destination_org", "dstOwner", "org", "Destination Organization"))
            if dorg:
                dst_orgs[dorg] += 1

            ev_ts_ns = (
                ev.device_timestamp_epoch_ns
                if ev.device_timestamp_epoch_ns is not None
                else (ev.original_eventtime_ns if ev.original_eventtime_ns is not None else ((ev.event_receive_timestamp_ms * 1_000_000) if ev.event_receive_timestamp_ms is not None else 0))
            )
            eps_raw = _attr_val(ev, ("eventsPerSec", "events_per_sec"))
            if eps_raw is not None:
                try:
                    eps_vals.append((int(ev_ts_ns), float(eps_raw)))
                except ValueError:
                    pass

            if ev.device_timestamp_epoch_ns is not None:
                ts_iso_pairs.append((ev.device_timestamp_epoch_ns, ev.device_timestamp or str(ev.device_timestamp_epoch_ns)))
            elif ev.original_eventtime_ns is not None:
                ts_iso_pairs.append((ev.original_eventtime_ns, str(ev.original_eventtime_ns)))
            elif ev.event_receive_timestamp_ms is not None:
                ts_iso_pairs.append((ev.event_receive_timestamp_ms * 1_000_000, str(ev.event_receive_timestamp_ms)))

        ts_iso_pairs.sort(key=lambda x: x[0])
        earliest_ts = ts_iso_pairs[0][1] if ts_iso_pairs else None
        latest_ts = ts_iso_pairs[-1][1] if ts_iso_pairs else None
        span_sec = ((ts_iso_pairs[-1][0] - ts_iso_pairs[0][0]) // 1_000_000_000) if len(ts_iso_pairs) >= 2 else (0 if len(ts_iso_pairs) == 1 else None)

        def _top_map(counter: Counter[Any], limit: int = 12) -> Dict[str, int]:
            return {str(k): int(v) for k, v in counter.most_common(limit)}

        time_window_obj = {
            "earliest": earliest_ts,
            "latest": latest_ts,
            "observed_span_seconds": span_sec,
        }

        act_keys_l = {str(k).strip().lower() for k in actions.keys() if k}
        deny_tokens = {"deny", "denied", "block", "blocked", "drop", "dropped", "timeout"}
        permit_tokens = {"accept", "allow", "allowed", "permit", "permitted", "pass"}
        teardown_tokens = {"close", "client-rst", "server-rst", "timeout"}
        if act_keys_l and act_keys_l.issubset(deny_tokens):
            fw_semantics = "ALL_BLOCKED_OR_DENIED"
        elif act_keys_l and act_keys_l.issubset(permit_tokens):
            fw_semantics = "ALL_PERMITTED"
        elif act_keys_l and (act_keys_l & deny_tokens) and (act_keys_l & permit_tokens):
            fw_semantics = "MIXED_PERMIT_AND_DENY"
        elif act_keys_l and act_keys_l.issubset(permit_tokens | teardown_tokens):
            fw_semantics = "PERMITTED_OR_LIFECYCLE"
        elif act_keys_l:
            fw_semantics = "MIXED_OR_OTHER"
        else:
            fw_semantics = "UNKNOWN"

        obs_ports_set = {int(p) for p in dst_ports.keys() if isinstance(p, int) or str(p).isdigit()}
        if not obs_ports_set:
            port_profile = "UNKNOWN"
        elif obs_ports_set.issubset({80, 443, 53}):
            port_profile = "WEB_DNS_ONLY"
        elif obs_ports_set & _RESTRICTED_SVC_PORTS:
            port_profile = "CONTAINS_RESTRICTED_SERVICE_PORTS"
        elif len(obs_ports_set) == 1:
            port_profile = "SINGLE_PORT"
        else:
            port_profile = "MULTI_PORT_NON_RESTRICTED"

        bogon_dst_present = any(k == "dst:BOGON_OR_SPECIAL_USE" and v > 0 for k, v in ip_spaces.items())
        total_sent = sum(sent_vals) if sent_vals else 0
        total_recv = sum(recv_vals) if recv_vals else 0
        bidirectional_confirmed = bool(total_sent > 0 and total_recv > 0 and fw_semantics != "ALL_BLOCKED_OR_DENIED")
        has_restricted_ports = bool(obs_ports_set & _RESTRICTED_SVC_PORTS)
        total_port_evts = sum(int(v) for v in dst_ports.values())
        web_port_evts = sum(int(v) for p, v in dst_ports.items() if str(p).strip() in ("80", "443", "53"))
        dominant_web_port_pct = round((100.0 * web_port_evts) / max(1, total_port_evts), 2) if total_port_evts > 0 else 0.0

        src_c_clean = {str(k).strip().lower() for k in src_countries.keys() if str(k).strip().lower() not in ("", "reserved", "unknown", "n/a")}
        dst_c_clean = {str(k).strip().lower() for k in dst_countries.keys() if str(k).strip().lower() not in ("", "reserved", "unknown", "n/a")}
        foreign_to_perimeter = bool(src_c_clean and dst_c_clean and not (src_c_clean & dst_c_clean))
        domestic_only_countries = bool(src_c_clean and dst_c_clean and src_c_clean == dst_c_clean)
        if fw_semantics == "ALL_BLOCKED_OR_DENIED" and total_recv == 0 and len(obs_ports_set) >= 15 and foreign_to_perimeter:
            perimeter_probe_profile = "FOREIGN_MULTI_PORT_DENIED_PROBE"
        elif fw_semantics == "ALL_BLOCKED_OR_DENIED" and total_recv == 0 and domestic_only_countries and not has_restricted_ports and len(obs_ports_set) <= 14:
            perimeter_probe_profile = "DOMESTIC_INFRA_DENIED_NOISE"
        else:
            perimeter_probe_profile = "STANDARD"

        high_risk_web_cats = {
            str(k): int(v)
            for k, v in web_cats.items()
            if any(
                tok in str(k).lower()
                for tok in (
                    "proxy avoidance",
                    "anonymizer",
                    "phishing",
                    "malicious",
                    "botnet",
                    "command and control",
                    "hacking",
                    "cryptomining",
                    "dynamic dns",
                )
            )
        }
        sample_cap_trigger = bool(observed_count == 100 and orig_trig is not None and int(orig_trig) > observed_count)

        summary: Dict[str, Any] = {
            "total_observed_events": observed_count,
            "supplied_input_events": supplied_count,
            "original_trigger_count": orig_trig,
            "completeness_status": comp_label,
            "sample_cap_100_detected": bool(observed_count == 100 and comp_label != "COMPLETE_OBSERVED_POPULATION"),
            "sample_cap_threshold_met": sample_cap_trigger,
            "high_risk_web_categories": high_risk_web_cats,
            "distinct_source_ip_count": len(src_ips),
            "source_ip_distribution": _top_map(src_ips, 10),
            "distinct_destination_ip_count": len(dst_ips),
            "destination_ip_distribution": _top_map(dst_ips, 12),
            "distinct_source_port_count": len(src_ports),
            "source_port_distribution": _top_map(src_ports, 8),
            "distinct_destination_port_count": len(dst_ports),
            "destination_port_distribution": _top_map(dst_ports, 10),
            "protocol_distribution": _top_map(protos, 8),
            "firewall_action_distribution": _top_map(actions, 8),
            "firewall_action_semantics": fw_semantics,
            "port_profile": port_profile,
            "has_restricted_ports": has_restricted_ports,
            "dominant_web_port_pct": dominant_web_port_pct,
            "perimeter_probe_profile": perimeter_probe_profile,
            "bogon_destination_present": bogon_dst_present,
            "bidirectional_session_established": bidirectional_confirmed,
            "ip_boundary_distribution": _top_map(ip_spaces, 8),
            "event_type_distribution": _top_map(ev_types, 8),
            "destination_hostname_distribution": _top_map(dst_hosts, 12),
            "website_category_distribution": _top_map(web_cats, 10),
            "source_country_distribution": _top_map(src_countries, 10),
            "destination_country_distribution": _top_map(dst_countries, 10),
            "destination_org_distribution": _top_map(dst_orgs, 10),
            "service_distribution": _top_map(services, 10),
            "event_severity_distribution": _top_map(severities, 6),
            "user_distribution": _top_map(users, 8),
            "policy_distribution": _top_map(policies, 8),
            "transfer_direction_distribution": _top_map(directions, 6),
            "traffic_scope_distribution": _top_map(traffic_scopes, 6),
            "events_per_sec_metrics": (
                {
                    "count": len(eps_vals),
                    "min": round(min(v for _, v in eps_vals), 2),
                    "max": round(max(v for _, v in eps_vals), 2),
                    "avg": round(sum(v for _, v in eps_vals) / len(eps_vals), 2),
                    "first": round(sorted(eps_vals, key=lambda x: x[0])[0][1], 2),
                    "last": round(sorted(eps_vals, key=lambda x: x[0])[-1][1], 2),
                }
                if eps_vals
                else None
            ),
            "bytes_sent": (
                {
                    "total": sum(sent_vals),
                    "min": min(sent_vals),
                    "max": max(sent_vals),
                    "events_with_bytes_sent": len(sent_vals),
                }
                if sent_vals
                else None
            ),
            "bytes_received": (
                {
                    "total": sum(recv_vals),
                    "min": min(recv_vals),
                    "max": max(recv_vals),
                    "events_with_bytes_received": len(recv_vals),
                }
                if recv_vals
                else None
            ),
            "time_window": time_window_obj,
        }

        summary["verified_fact_ids"] = {
            "completeness_status": "FACT-DIST-POPULATION-STATUS",
            "total_observed_events": "FACT-DIST-OBSERVED-EVENTS",
            "distinct_source_ip_count": "FACT-DIST-SRC-IPS",
            "source_ip_distribution": "FACT-DIST-SRC-IP-TOP",
            "distinct_destination_ip_count": "FACT-DIST-DEST-IPS",
            "destination_ip_distribution": "FACT-DIST-DEST-IP-TOP",
            "distinct_destination_port_count": "FACT-DIST-DEST-PORT-COUNT",
            "destination_port_distribution": "FACT-DIST-DEST-PORTS",
            "protocol_distribution": "FACT-DIST-PROTOCOLS",
            "firewall_action_distribution": "FACT-DIST-FW-ACTIONS",
            "traffic_scope_distribution": "FACT-DIST-TRAFFIC-SCOPE",
            "event_type_distribution": "FACT-DIST-EVENT-TYPES",
            "destination_hostname_distribution": "FACT-DIST-DEST-DOMAINS",
            "website_category_distribution": "FACT-DIST-WEB-CATEGORIES",
            "source_country_distribution": "FACT-DIST-SRC-COUNTRIES",
            "destination_country_distribution": "FACT-DIST-DEST-COUNTRIES",
            "destination_org_distribution": "FACT-DIST-DEST-ORGS",
            "service_distribution": "FACT-DIST-SERVICES",
            "policy_distribution": "FACT-DIST-POLICIES",
            "event_severity_distribution": "FACT-DIST-SEVERITIES",
            "events_per_sec_metrics": "FACT-DIST-EPS",
            "bytes_sent_total": "FACT-DIST-BYTES-SENT",
            "bytes_received_total": "FACT-DIST-BYTES-RECV",
        }

        rep_refs = [e.evidence_id for e in dedup_events[:10]]
        dist_facts: List[VerifiedTechnicalFact] = []
        fact_specs: List[Tuple[str, str, Any, str, str, str]] = [
            ("FACT-DIST-POPULATION-STATUS", "population_completeness_classification", comp_label, "status", "completeness_classification", f"observed={observed_count}, orig_trigger={orig_trig}"),
            ("FACT-DIST-OBSERVED-EVENTS", "total_observed_events", observed_count, "events", "count(events)", ""),
            ("FACT-DIST-SRC-IPS", "distinct_source_ip_count", len(src_ips), "distinct_ips", "count_distinct(source_ip)", f"top={_top_map(src_ips, 6)}"),
            ("FACT-DIST-SRC-IP-TOP", "source_ip_distribution", _top_map(src_ips, 6), "events_by_src_ip", "value_counts(source_ip)", ""),
            ("FACT-DIST-DEST-IPS", "distinct_destination_ip_count", len(dst_ips), "distinct_ips", "count_distinct(destination_ip)", f"top={_top_map(dst_ips, 6)}"),
            ("FACT-DIST-DEST-IP-TOP", "destination_ip_distribution", _top_map(dst_ips, 6), "events_by_dst_ip", "value_counts(destination_ip)", ""),
            ("FACT-DIST-DEST-PORT-COUNT", "distinct_destination_port_count", len(dst_ports), "distinct_ports", "count_distinct(destination_port)", f"top={_top_map(dst_ports, 8)}"),
            ("FACT-DIST-DEST-PORTS", "destination_port_distribution", _top_map(dst_ports, 8), "events_by_port", "value_counts(destination_port)", ""),
            ("FACT-DIST-TRAFFIC-SCOPE", "traffic_scope_distribution", _top_map(traffic_scopes, 6), "events_by_scope", "classify_rfc1918_scope(source_ip,destination_ip)", ""),
            ("FACT-DIST-PROTOCOLS", "protocol_distribution", _top_map(protos, 8), "events_by_protocol", "value_counts(protocol)", ""),
            ("FACT-DIST-FW-ACTIONS", "firewall_action_distribution", _top_map(actions, 8), "events_by_action", "value_counts(firewall_action)", ""),
            ("FACT-DIST-EVENT-TYPES", "event_type_distribution", _top_map(ev_types, 8), "events_by_type", "value_counts(event_type)", ""),
            ("FACT-DIST-DEST-DOMAINS", "destination_hostname_distribution", _top_map(dst_hosts, 8), "events_by_domain", "value_counts(destination_hostname)", ""),
            ("FACT-DIST-WEB-CATEGORIES", "website_category_distribution", _top_map(web_cats, 8), "events_by_category", "value_counts(website_category)", ""),
        ]
        if high_risk_web_cats:
            fact_specs.append(("FACT-HIGH-RISK-WEB-CATEGORIES", "high_risk_web_categories", high_risk_web_cats, "events", "filter(high_risk_web_category)", ""))
        if sample_cap_trigger:
            fact_specs.append((
                "FACT-DIST-SAMPLE-CAP-TRIGGER",
                "sample_cap_threshold_met",
                f"Sample capped at {observed_count} events from original_trigger_count={orig_trig}; rule trigger count already met at source.",
                "trigger_status",
                "sample_cap_check(observed,orig_trigger)",
                "",
            ))
        fact_specs.extend([
            ("FACT-DIST-SRC-COUNTRIES", "source_country_distribution", _top_map(src_countries, 8), "events_by_src_country", "value_counts(source_country)", ""),
            ("FACT-DIST-DEST-COUNTRIES", "destination_country_distribution", _top_map(dst_countries, 8), "events_by_country", "value_counts(destination_country)", ""),
            ("FACT-DIST-DEST-ORGS", "destination_org_distribution", _top_map(dst_orgs, 8), "events_by_org", "value_counts(destination_org)", ""),
            ("FACT-DIST-SERVICES", "service_distribution", _top_map(services, 8), "events_by_service", "value_counts(service)", ""),
            ("FACT-DIST-POLICIES", "policy_distribution", _top_map(policies, 8), "events_by_policy", "value_counts(policy_name)", ""),
            ("FACT-DIST-SEVERITIES", "event_severity_distribution", _top_map(severities, 6), "events_by_severity", "value_counts(eventSeverity)", ""),
        ])
        if sent_vals:
            fact_specs.append(("FACT-DIST-BYTES-SENT", "network.bytes_out_total", sum(sent_vals), "bytes", "sum(bytes_sent)", ""))
        if recv_vals:
            fact_specs.append(("FACT-DIST-BYTES-RECV", "network.bytes_in_total", sum(recv_vals), "bytes", "sum(bytes_received)", ""))
        if eps_vals:
            fact_specs.append(("FACT-DIST-EPS", "events_per_sec_metrics", summary["events_per_sec_metrics"], "eps", "summary(eventsPerSec)", ""))
        for fid_t, ftype, fval, unit, op_name, _note in fact_specs:
            if isinstance(fval, dict) and not fval:
                continue
            dist_facts.append(
                VerifiedTechnicalFact(
                    fact_id=fid_t,
                    fact_type=ftype,
                    fact_value=fval,
                    unit=unit,
                    evidence_references=rep_refs,
                    derivation_method=f"{op_name} | pop_n={observed_count} | status={comp_label} | window={earliest_ts}..{latest_ts}",
                    verification_status="VERIFIED",
                    parser_version=ENGINE_VERSION,
                    rule_version=rule_version,
                )
            )
        return summary, dist_facts


class EvidenceCompletenessEngine:
    """
    Distinguishes supplied raw events, retrieved investigation events, original FortiSIEM
    triggering population, and independently verified complete correlation population.
    """

    @classmethod
    def assess_completeness(
        cls,
        *,
        supplied_events: List[NormalizedEventEvidence],
        retrieval_metadata: Optional[Dict[str, Any]] = None,
        incident_metadata: Optional[Dict[str, Any]] = None,
    ) -> PopulationCompletenessResult:
        rm = retrieval_metadata or {}
        im = incident_metadata or {}
        supplied_cnt = len(supplied_events)

        retrieved_cnt = rm.get("retrieved_event_count")
        total_available = rm.get("total_available_events") or rm.get("total_matched")
        pagination_complete = rm.get("pagination_complete")
        truncated = bool(rm.get("truncated", False))
        missing_pages = list(rm.get("missing_pages") or [])
        retrieval_errors = list(rm.get("retrieval_errors") or [])
        verified_complete_flag = rm.get("independently_verified_complete")

        orig_trig_cnt = im.get("incidentCount") or im.get("original_trigger_count")
        if orig_trig_cnt is not None:
            try:
                orig_trig_cnt = int(orig_trig_cnt)
            except (ValueError, TypeError):
                orig_trig_cnt = None

        limitations: List[str] = []
        notes: List[str] = []

        # Detect conflicts between reported counts
        if retrieved_cnt is not None and int(retrieved_cnt) != supplied_cnt and pagination_complete is True:
            return PopulationCompletenessResult(
                status=PopulationStatus.CONFLICTING,
                supplied_raw_event_count=supplied_cnt,
                retrieved_investigation_event_count=int(retrieved_cnt),
                original_triggering_count=orig_trig_cnt,
                pagination_complete=pagination_complete,
                truncated=truncated,
                missing_pages=missing_pages,
                retrieval_errors=retrieval_errors,
                limitations=["Supplied event count conflicts with claimed complete retrieved count."],
                provenance_notes=["Population counts disagree across provenance layers."],
            )

        if orig_trig_cnt is not None and orig_trig_cnt > supplied_cnt:
            limitations.append(
                f"Supplied events ({supplied_cnt}) are fewer than original SIEM trigger count ({orig_trig_cnt})."
            )
            return PopulationCompletenessResult(
                status=PopulationStatus.INCOMPLETE,
                supplied_raw_event_count=supplied_cnt,
                retrieved_investigation_event_count=retrieved_cnt,
                original_triggering_count=orig_trig_cnt,
                pagination_complete=False,
                truncated=True,
                missing_pages=missing_pages,
                retrieval_errors=retrieval_errors,
                limitations=limitations,
                provenance_notes=["Supplied raw population is a strict subset of original FortiSIEM trigger count."],
            )

        if truncated or missing_pages or retrieval_errors or pagination_complete is False:
            if truncated:
                limitations.append("Event retrieval was truncated by result limit or sampling.")
            if missing_pages:
                limitations.append(f"Missing retrieval pages: {missing_pages}")
            if retrieval_errors:
                limitations.append(f"Retrieval errors encountered: {retrieval_errors}")
            return PopulationCompletenessResult(
                status=PopulationStatus.INCOMPLETE,
                supplied_raw_event_count=supplied_cnt,
                retrieved_investigation_event_count=retrieved_cnt,
                original_triggering_count=orig_trig_cnt,
                pagination_complete=False,
                truncated=truncated,
                missing_pages=missing_pages,
                retrieval_errors=retrieval_errors,
                limitations=limitations,
                provenance_notes=["Correlation population is incomplete due to pagination/truncation/retrieval limits."],
            )

        if total_available is not None and int(total_available) > supplied_cnt:
            limitations.append(f"Total matched events ({total_available}) exceeds supplied sample ({supplied_cnt}).")
            return PopulationCompletenessResult(
                status=PopulationStatus.INCOMPLETE,
                supplied_raw_event_count=supplied_cnt,
                retrieved_investigation_event_count=retrieved_cnt,
                original_triggering_count=orig_trig_cnt,
                pagination_complete=False,
                truncated=True,
                missing_pages=missing_pages,
                retrieval_errors=retrieval_errors,
                limitations=limitations,
                provenance_notes=["Supplied sample does not cover total matched events."],
            )

        if verified_complete_flag is True or (pagination_complete is True and not truncated and not missing_pages and not retrieval_errors):
            if supplied_cnt == 0 and bool(rm.get("confirmed_non_occurrence")):
                notes.append("Evidence confirms the target event did not occur within the verified window (CONFIRMED_NON_OCCURRENCE).")
            elif supplied_cnt == 0:
                notes.append("Complete query window returned zero observed events (ZERO_OBSERVED_EVENTS).")
            else:
                notes.append("Full correlation window population independently verified complete without truncation.")
            return PopulationCompletenessResult(
                status=PopulationStatus.COMPLETE,
                supplied_raw_event_count=supplied_cnt,
                retrieved_investigation_event_count=retrieved_cnt if retrieved_cnt is not None else supplied_cnt,
                original_triggering_count=orig_trig_cnt,
                pagination_complete=True,
                truncated=False,
                missing_pages=[],
                retrieval_errors=[],
                limitations=[],
                provenance_notes=notes,
            )

        upstream_empty = bool(rm.get("upstream_retention_expired") or rm.get("completeness_status") == "EMPTY_UPSTREAM")
        if supplied_cnt == 0 and upstream_empty:
            limitations.append(
                "EVIDENCE_UNAVAILABLE_RETENTION: Zero events in local store and upstream SIEM returned empty due to retention expiry."
            )
            prov_note = "Evidence unavailable because of upstream retention expiry (EVIDENCE_UNAVAILABLE_RETENTION)."
        elif supplied_cnt == 0 and retrieved_cnt is None:
            limitations.append(
                "EVIDENCE_NOT_RETRIEVED: Raw contributing events were not retrieved into the local evidence store."
            )
            prov_note = "Raw contributing events not retrieved (EVIDENCE_NOT_RETRIEVED); evaluate summary metadata or acquire events."
        elif supplied_cnt == 0:
            limitations.append("ZERO_OBSERVED_EVENTS: Zero raw contributing events supplied.")
            prov_note = "Zero observed events supplied (ZERO_OBSERVED_EVENTS)."
        else:
            limitations.append(
                "No authoritative retrieval pagination or full-window completeness proof supplied; original FortiSIEM triggering population completeness is UNKNOWN."
            )
            prov_note = "Do not infer population completeness from fixed event count alone (INSUFFICIENT_EVIDENCE)."
        return PopulationCompletenessResult(
            status=PopulationStatus.UNKNOWN,
            supplied_raw_event_count=supplied_cnt,
            retrieved_investigation_event_count=retrieved_cnt,
            original_triggering_count=orig_trig_cnt,
            pagination_complete=pagination_complete,
            truncated=truncated,
            missing_pages=missing_pages,
            retrieval_errors=retrieval_errors,
            limitations=limitations,
            provenance_notes=[prov_note],
        )
