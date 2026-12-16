import json
import re
import logging
from typing import List, Dict, Any, Optional, Tuple

from app.schemas.canonical_evidence import CanonicalEvidenceRecord, EvidenceNormalizationResult
from app.schemas.evidence_claim import ModelSupportingClaim, ClaimGroundingResult
from app.services.evidence_path_normalizer import (
    compare_paths_strict,
    find_same_event_corroboration,
    is_path_field,
    looks_like_path_value,
    normalize_executable_path,
)

logger = logging.getLogger(__name__)

# Patterns for extracting factual entities from unstructured text
HASH_SHA256_RE = re.compile(r'\b[a-fA-F0-9]{64}\b')
HASH_MD5_RE = re.compile(r'\b[a-fA-F0-9]{32}\b')
IPV4_RE = re.compile(r'\b(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\b')
PROC_RE = re.compile(r'\b([a-zA-Z0-9_\-\.]+\.(?:exe|dll|ps1|bat|sh|bin))\b', re.IGNORECASE)


def compare_evidence_values(field: str, asserted: Any, observed: Any) -> bool:
    """Type-aware, security-conscious comparison between model asserted value and observed evidence value."""
    if asserted is None or observed is None:
        return False

    raw_assert = str(asserted).strip()
    raw_obs = str(observed).strip()
    if not raw_assert or not raw_obs:
        return False

    # Exact string match
    if raw_assert == raw_obs:
        return True

    clean_field = field.strip().lower()

    # 1. IP Address Comparison (handles /32, leading/trailing whitespace, IPv4/IPv6 notation)
    if "ip" in clean_field or "source_ip" in clean_field or "destination_ip" in clean_field:
        try:
            import ipaddress
            clean_a = re.sub(r'/\d+$', '', raw_assert)
            clean_o = re.sub(r'/\d+$', '', raw_obs)
            ip_a = ipaddress.ip_address(clean_a)
            ip_o = ipaddress.ip_address(clean_o)
            return (ip_a == ip_o)
        except Exception:
            pass

    # 2. HTTP Status Code Comparison (handles 200 vs "200" vs "200 OK")
    if "status_code" in clean_field or "statuscode" in clean_field or "http_status" in clean_field:
        try:
            match_a = re.search(r'\b(\d{3})\b', raw_assert)
            match_o = re.search(r'\b(\d{3})\b', raw_obs)
            if match_a and match_o:
                return (int(match_a.group(1)) == int(match_o.group(1)))
        except Exception:
            pass

    # 3. HTTP Method Comparison (case-insensitive GET == get)
    if "method" in clean_field or clean_field == "http.method":
        return (raw_assert.upper() == raw_obs.upper())

    # 4. URL Comparison (normalize scheme/host, trailing slash on root, preserve critical path/query params)
    if "url" in clean_field or clean_field in ("http.url", "web.url"):
        try:
            from urllib.parse import urlsplit
            u_a = urlsplit(raw_assert)
            u_o = urlsplit(raw_obs)
            scheme_a = (u_a.scheme or "http").lower()
            scheme_o = (u_o.scheme or "http").lower()
            netloc_a = u_a.netloc.lower()
            netloc_o = u_o.netloc.lower()
            path_a = u_a.path.rstrip('/') or '/'
            path_o = u_o.path.rstrip('/') or '/'
            query_a = u_a.query
            query_o = u_o.query
            return (scheme_a == scheme_o and netloc_a == netloc_o and path_a == path_o and query_a == query_o)
        except Exception:
            return False

    # 5. Web Category Comparison (case-insensitive trimmed comparison)
    if "category" in clean_field or clean_field == "webcategory":
        return (raw_assert.lower() == raw_obs.lower())

    # 5b. Security Action Synonym Normalization (firewall/EDR deny<->blocked, accept<->allow)
    if clean_field in ("security.action", "action", "firewall_action", "fw_action"):
        _deny_syns = frozenset({"deny", "denied", "block", "blocked", "drop", "dropped", "reject", "rejected", "utm-blocked"})
        _permit_syns = frozenset({"accept", "accepted", "allow", "allowed", "permit", "permitted", "pass", "passed"})
        al, ol = raw_assert.lower(), raw_obs.lower()
        if al == ol:
            return True
        if al in _deny_syns and ol in _deny_syns:
            return True
        if al in _permit_syns and ol in _permit_syns:
            return True

    # 6. Timestamp Comparison (ISO-8601 vs epoch milliseconds tolerance)
    if "timestamp" in clean_field or "time" in clean_field:
        try:
            from dateutil.parser import parse as parse_date
            dt_a = parse_date(raw_assert)
            dt_o = parse_date(raw_obs)
            if abs((dt_a - dt_o).total_seconds()) < 5:
                return True
        except Exception:
            pass

    # 6b. Windows / POSIX Path Strict Comparison (prevents unsafe substring/suffix matches)
    if is_path_field(clean_field) or looks_like_path_value(raw_assert) or looks_like_path_value(raw_obs):
        ok_path, _, _, _ = compare_paths_strict(
            raw_assert,
            raw_obs,
            claim_field=clean_field,
            obs_field=clean_field,
        )
        return ok_path

    # 6c. Numeric + Unit Normalization (e.g., "0 bytes" == "0", "25 ports" == "25")
    if any(tok in clean_field for tok in ("bytes", "byte", "count", "port", "eps", "size", "duration", "pkt", "packet")):
        _num_unit_re = re.compile(
            r"^\s*([+-]?\d+(?:\.\d+)?)\s*(?:bytes?|b|packets?|pkts?|events?|ports?|ips?|seconds?|sec|s)?\s*$",
            re.IGNORECASE,
        )
        ma = _num_unit_re.match(raw_assert)
        mo = _num_unit_re.match(raw_obs)
        if ma and mo:
            try:
                if float(ma.group(1)) == float(mo.group(1)):
                    return True
            except ValueError:
                pass

    # 6d. Key=Value Summary Comparison (e.g. scan.tcp_behavior_summary, scan.destination_scope)
    if "=" in raw_obs and ("=" in raw_assert or any(tok in clean_field for tok in ("scan.", "summary", "scope"))):
        obs_kv: Dict[str, str] = {}
        for seg in re.split(r"[,;]\s*", raw_obs):
            if "=" in seg:
                k, v = seg.split("=", 1)
                obs_kv[k.strip().lower()] = v.strip().lower()
        if obs_kv and "=" in raw_assert:
            assert_pairs = [seg.split("=", 1) for seg in re.split(r"[,;]\s*", raw_assert) if "=" in seg]
            if assert_pairs and all(
                k.strip().lower() in obs_kv and obs_kv[k.strip().lower()] == v.strip().lower()
                for k, v in assert_pairs
            ):
                return True

    # 7. Substring / Case-Insensitive String Match
    assert_lower = raw_assert.lower()
    obs_lower = raw_obs.lower()
    if assert_lower == obs_lower:
        return True
    if len(assert_lower) > 4 and assert_lower in obs_lower:
        return True
    if len(obs_lower) >= 3 and obs_lower in assert_lower:
        return True

    return False


class ModelClaimExtractor:
    """
    P2-REQ-04: Structured Model Claim Extractor & Grounding Verifier.
    Extracts explicit or unstructured claims from model output and
    independently checks them against canonical evidence records.
    """

    @classmethod
    def _match_candidate_aggregate_fact(
        cls,
        claim: ModelSupportingClaim,
        facts_by_id: Dict[str, Any],
    ) -> Optional[Tuple[str, str]]:
        """Matches a claim asserting a deterministic_event_summary / FACT-DIST-* aggregate against verified facts."""
        if not facts_by_id:
            return None
        dist_field_map = {
            "distinct_source_ip_count": ("FACT-DIST-SRC-IPS",),
            "source_ip_distribution": ("FACT-DIST-SRC-IP-TOP",),
            "network_source_ip": ("FACT-DIST-SRC-IPS", "FACT-DIST-SRC-IP-TOP"),
            "distinct_destination_ip_count": ("FACT-DIST-DEST-IPS",),
            "destination_ip_distribution": ("FACT-DIST-DEST-IP-TOP", "FACT-DIST-DEST-IPS"),
            "network_destination_ip_distribution": ("FACT-DIST-DEST-IP-TOP", "FACT-DIST-DEST-IPS"),
            "network_destination_ip": ("FACT-DIST-DEST-IPS", "FACT-DIST-DEST-IP-TOP"),
            "destination_port_distribution": ("FACT-DIST-DEST-PORTS",),
            "network_destination_port": ("FACT-DIST-DEST-PORTS",),
            "protocol_distribution": ("FACT-DIST-PROTOCOLS",),
            "firewall_action_distribution": ("FACT-DIST-FW-ACTIONS",),
            "traffic_scope_distribution": ("FACT-DIST-TRAFFIC-SCOPE",),
            "network_traffic_scope": ("FACT-DIST-TRAFFIC-SCOPE",),
            "event_type_distribution": ("FACT-DIST-EVENT-TYPES",),
            "destination_hostname_distribution": ("FACT-DIST-DEST-DOMAINS",),
            "website_category_distribution": ("FACT-DIST-WEB-CATEGORIES",),
            "source_country_distribution": ("FACT-DIST-SRC-COUNTRIES",),
            "destination_country_distribution": ("FACT-DIST-DEST-COUNTRIES",),
            "destination_org_distribution": ("FACT-DIST-DEST-ORGS",),
            "service_distribution": ("FACT-DIST-SERVICES",),
            "policy_distribution": ("FACT-DIST-POLICIES",),
            "event_severity_distribution": ("FACT-DIST-SEVERITIES",),
            "events_per_sec_metrics": ("FACT-DIST-EPS",),
            "telemetry_events_per_sec": ("FACT-DIST-EPS",),
            "network_bytes_out": ("FACT-DIST-BYTES-SENT",),
            "bytes_sent": ("FACT-DIST-BYTES-SENT",),
            "bytes_sent_total": ("FACT-DIST-BYTES-SENT",),
            "bytes_out_total": ("FACT-DIST-BYTES-SENT",),
            "bytes_out": ("FACT-DIST-BYTES-SENT",),
            "total_bytes_out": ("FACT-DIST-BYTES-SENT",),
            "network_bytes_in": ("FACT-DIST-BYTES-RECV",),
            "bytes_received": ("FACT-DIST-BYTES-RECV",),
            "bytes_received_total": ("FACT-DIST-BYTES-RECV",),
            "bytes_in_total": ("FACT-DIST-BYTES-RECV",),
            "bytes_in": ("FACT-DIST-BYTES-RECV",),
            "total_bytes_in": ("FACT-DIST-BYTES-RECV",),
            "total_observed_events": ("FACT-DIST-OBSERVED-EVENTS",),
        }
        norm_cf = cls._norm_field_key(claim.field)
        stripped_cf = re.sub(r"^(?:network|security|telemetry|endpoint|scan)_", "", norm_cf)
        cand_fids = (
            dist_field_map.get(norm_cf)
            or dist_field_map.get(stripped_cf)
            or dist_field_map.get(str(claim.field or "").lower())
        )
        if not cand_fids:
            return None
        for fid_c in cand_fids:
            f_obj = facts_by_id.get(fid_c)
            if f_obj is None:
                continue
            fval = getattr(f_obj, "fact_value", None) if not isinstance(f_obj, dict) else f_obj.get("fact_value")
            if cls._match_deterministic_fact_value(claim.field, claim.asserted_value, fval):
                return fid_c, str(fval)
        return None

    @classmethod
    def extract_and_ground_claims(
        cls,
        incident_id: str,
        raw_verdict_output: Dict[str, Any],
        normalization_result: EvidenceNormalizationResult,
        *,
        candidate_grounding: bool = False,
        deterministic_facts: Optional[List[Any]] = None,
        resolve_canonical_fields: bool = False,
    ) -> ClaimGroundingResult:
        """
        Parses claims from the model verdict and grounds each against canonical evidence.
        """
        evidence_by_id: Dict[str, CanonicalEvidenceRecord] = {r.evidence_id: r for r in normalization_result.records}
        evidence_by_field: Dict[str, List[CanonicalEvidenceRecord]] = normalization_result.evidence_by_field

        claims: List[ModelSupportingClaim] = []

        # 1. Parse Explicit Structured Claims if provided (supports P2 and PolicyCompiler V3 formats)
        has_explicit_claims_key = ("supporting_claims" in raw_verdict_output) or ("claims" in raw_verdict_output)
        structured_claims = raw_verdict_output.get("supporting_claims") or raw_verdict_output.get("claims")
        if isinstance(structured_claims, list) and structured_claims:
            for item in structured_claims:
                if isinstance(item, dict):
                    raw_ids = item.get("cited_evidence_ids") if item.get("cited_evidence_ids") is not None else item.get("evidence_ids", [])
                    ev_ids = [str(e) for e in raw_ids] if isinstance(raw_ids, list) else []
                    has_explicit_asserted = "asserted_value" in item and item.get("asserted_value") not in (None, "")
                    asserted = item.get("asserted_value") if has_explicit_asserted else (item.get("claim_text") or item.get("claim") or "")
                    field_name = str(item.get("field") or "unknown")
                    if field_name == "unknown" and ev_ids and ev_ids[0] in evidence_by_id:
                        field_name = evidence_by_id[ev_ids[0]].source_field
                    claim_text_val = str(item.get("claim_text") or item.get("claim") or "")
                    claim = ModelSupportingClaim(
                        claim_type=str(item.get("claim_type", "OBSERVED_FACT")),
                        evidence_ids=ev_ids,
                        cited_evidence_ids=ev_ids,
                        field=field_name,
                        asserted_value=asserted,
                        claim_text=claim_text_val,
                    )
                    claims.append(claim)

        # 2. Extract Claims from Legacy Free-Text supporting_evidence / reason ONLY IF no structured claims field was present
        # If the model explicitly provided supporting_claims=[] or claims=[], respect the empty list and do not synthesize.
        if not claims and not has_explicit_claims_key:
            free_text_items = raw_verdict_output.get("supporting_evidence", [])
            reason_text = str(raw_verdict_output.get("reason", ""))
            combined_text = "\n".join(str(s) for s in free_text_items) + "\n" + reason_text

            # Extract SHA256 Hashes
            for h in set(HASH_SHA256_RE.findall(combined_text)):
                claims.append(ModelSupportingClaim(
                    claim_type="FILE_HASH",
                    evidence_ids=[],
                    field="file.hash_sha256",
                    asserted_value=h.lower(),
                    claim_text=f"Observed SHA-256 hash {h.lower()}",
                ))

            # Extract MD5 Hashes
            for h in set(HASH_MD5_RE.findall(combined_text)):
                claims.append(ModelSupportingClaim(
                    claim_type="FILE_HASH",
                    evidence_ids=[],
                    field="file.hash_md5",
                    asserted_value=h.lower(),
                    claim_text=f"Observed MD5 hash {h.lower()}",
                ))

            # Extract IP Addresses
            for ip in set(IPV4_RE.findall(combined_text)):
                claims.append(ModelSupportingClaim(
                    claim_type="NETWORK_CONNECTION",
                    evidence_ids=[],
                    field="network.destination_ip",
                    asserted_value=ip,
                    claim_text=f"Observed network connection to {ip}",
                ))

            # Extract Process Names
            for proc in set(PROC_RE.findall(combined_text)):
                claims.append(ModelSupportingClaim(
                    claim_type="PROCESS_EXECUTION",
                    evidence_ids=[],
                    field="process.name",
                    asserted_value=proc.lower(),
                    claim_text=f"Observed process execution of {proc.lower()}",
                ))

        return cls.ground_claims(
            incident_id,
            claims,
            normalization_result,
            candidate_grounding=candidate_grounding,
            deterministic_facts=deterministic_facts,
            resolve_canonical_fields=resolve_canonical_fields,
        )

    FACT_ID_TO_CANONICAL_FIELD: Dict[str, str] = {
        "FACT-DIST-POPULATION-STATUS": "completeness_status",
        "FACT-DIST-OBSERVED-EVENTS": "total_observed_events",
        "FACT-DIST-SRC-IPS": "distinct_source_ip_count",
        "FACT-DIST-SRC-IP-TOP": "source_ip_distribution",
        "FACT-DIST-DEST-IPS": "distinct_destination_ip_count",
        "FACT-DIST-DEST-IP-TOP": "destination_ip_distribution",
        "FACT-DIST-DEST-PORT-COUNT": "distinct_destination_port_count",
        "FACT-DIST-DEST-PORTS": "destination_port_distribution",
        "FACT-DIST-TRAFFIC-SCOPE": "traffic_scope_distribution",
        "FACT-DIST-PROTOCOLS": "protocol_distribution",
        "FACT-DIST-FW-ACTIONS": "firewall_action_distribution",
        "FACT-DIST-EVENT-TYPES": "event_type_distribution",
        "FACT-DIST-DEST-DOMAINS": "destination_hostname_distribution",
        "FACT-DIST-WEB-CATEGORIES": "website_category_distribution",
        "FACT-DIST-SRC-COUNTRIES": "source_country_distribution",
        "FACT-DIST-DEST-COUNTRIES": "destination_country_distribution",
        "FACT-DIST-DEST-ORGS": "destination_org_distribution",
        "FACT-DIST-SERVICES": "service_distribution",
        "FACT-DIST-POLICIES": "policy_distribution",
        "FACT-DIST-SEVERITIES": "event_severity_distribution",
        "FACT-DIST-EPS": "events_per_sec_metrics",
        "FACT-DIST-BYTES-SENT": "bytes_sent_total",
        "FACT-DIST-BYTES-RECV": "bytes_received_total",
        "FACT-SUPPLIED-EVENT-COUNT": "supplied_event_count",
        "FACT-OBSERVED-DISTINCT-SRC": "observed_distinct_source_count",
        "FACT-TOTAL-SENT-BYTES": "total_sent_bytes",
        "FACT-TOTAL-RECEIVED-BYTES": "total_received_bytes",
    }

    FACT_TYPE_TO_CANONICAL_FIELD: Dict[str, str] = {
        "population_completeness_classification": "completeness_status",
        "network.bytes_out_total": "bytes_sent_total",
        "network.bytes_in_total": "bytes_received_total",
    }

    @classmethod
    def resolve_canonical_field_for_claim(
        cls,
        *,
        incident_id: str,
        claim: ModelSupportingClaim,
        evidence_by_id: Dict[str, CanonicalEvidenceRecord],
        facts_by_id: Dict[str, Any],
        claim_ref_id: str,
    ) -> Tuple[bool, str, Optional[str], Optional[Dict[str, Any]]]:
        """
        Deterministically resolves a FACT-* or EV-* identifier erroneously placed in `claim.field`
        using only existing canonical metadata of the current incident.
        Rejects unknown, cross-incident, or conflicting field-to-evidence mappings.
        """
        orig_field = str(claim.field or "").strip()
        if not orig_field:
            return True, "UNCHANGED", None, None

        # Case 1: Model placed a FACT-* ID in the structured `field` attribute
        if orig_field.upper().startswith("FACT-"):
            fact_id_key = orig_field.upper()
            f_obj = facts_by_id.get(fact_id_key)
            if f_obj is None:
                return (
                    False,
                    "EVIDENCE_REFERENCE_NOT_FOUND",
                    f"Canonical field identifier '{orig_field}' does not exist in incident facts.",
                    None,
                )
            f_type = str(getattr(f_obj, "fact_type", "") if not isinstance(f_obj, dict) else f_obj.get("fact_type", "")).strip()
            resolved = cls.FACT_ID_TO_CANONICAL_FIELD.get(fact_id_key) or cls.FACT_TYPE_TO_CANONICAL_FIELD.get(f_type) or f_type
            if not resolved:
                return (
                    False,
                    "FIELD_MAPPING_CONFLICT",
                    f"Canonical field identifier '{orig_field}' has no unambiguous canonical field mapping.",
                    None,
                )
            if claim.evidence_ids:
                # Reject if cited evidence_ids do not include orig_field or cite an unrelated fact/EV record
                if fact_id_key not in [str(e).strip().upper() for e in claim.evidence_ids]:
                    return (
                        False,
                        "FIELD_MAPPING_CONFLICT",
                        f"Field identifier '{orig_field}' conflicts with cited evidence_ids {claim.evidence_ids}.",
                        None,
                    )
                byte_fact_pair = {"FACT-DIST-BYTES-SENT", "FACT-DIST-BYTES-RECV", "FACT-TOTAL-SENT-BYTES", "FACT-TOTAL-RECEIVED-BYTES"}
                for eid in claim.evidence_ids:
                    eid_u = str(eid).strip().upper()
                    if eid_u == fact_id_key:
                        continue
                    if fact_id_key in byte_fact_pair and eid_u in byte_fact_pair:
                        continue
                    return (
                        False,
                        "FIELD_MAPPING_CONFLICT",
                        f"Field identifier '{orig_field}' conflicts with cited evidence ID '{eid}'.",
                        None,
                    )
            audit = {
                "claim_id": claim_ref_id,
                "original_field": orig_field,
                "normalized_field": resolved,
                "evidence_ids": list(claim.evidence_ids),
                "comparison_method": "CANONICAL_FACT_FIELD_RESOLUTION",
                "alias_provenance": "DeterministicMathEngine.verified_fact_ids",
                "validation_status": "NORMALIZED",
                "validation_reason": f"Resolved canonical field '{orig_field}' -> '{resolved}' via current-incident fact metadata.",
            }
            return True, "RESOLVED", resolved, audit

        # Case 2: Model placed an EV-* ID in the structured `field` attribute
        if orig_field.upper().startswith("EV-"):
            if not orig_field.startswith(f"EV-{incident_id}-") and orig_field not in evidence_by_id:
                return (
                    False,
                    "EVIDENCE_REFERENCE_NOT_FOUND",
                    f"Field identifier '{orig_field}' does not belong to current incident '{incident_id}'.",
                    None,
                )
            rec = evidence_by_id.get(orig_field)
            if rec is None or str(rec.incident_id) != str(incident_id):
                return (
                    False,
                    "EVIDENCE_REFERENCE_NOT_FOUND",
                    f"Field identifier '{orig_field}' does not exist in current incident telemetry.",
                    None,
                )
            if claim.evidence_ids and any(str(eid).strip() != orig_field for eid in claim.evidence_ids):
                return (
                    False,
                    "FIELD_MAPPING_CONFLICT",
                    f"Field identifier '{orig_field}' conflicts with cited evidence_ids {claim.evidence_ids}.",
                    None,
                )
            resolved = rec.source_field
            audit = {
                "claim_id": claim_ref_id,
                "original_field": orig_field,
                "normalized_field": resolved,
                "evidence_ids": list(claim.evidence_ids),
                "comparison_method": "CANONICAL_EV_FIELD_RESOLUTION",
                "alias_provenance": f"CanonicalEvidenceRecord({orig_field})",
                "validation_status": "NORMALIZED",
                "validation_reason": f"Resolved canonical field '{orig_field}' -> '{resolved}' via current-incident evidence record.",
            }
            return True, "RESOLVED", resolved, audit

        return True, "UNCHANGED", None, None

    @staticmethod
    def _norm_field_key(field_name: str) -> str:
        return re.sub(r"[\s.\-]+", "_", str(field_name or "").lower().strip())

    @classmethod
    def _are_fields_compatible_c1(cls, rec_field: str, claim_field: str) -> bool:
        if rec_field == claim_field or claim_field == "unknown":
            return True
        nr = cls._norm_field_key(rec_field)
        nc = cls._norm_field_key(claim_field)
        if nr == nc or nr.replace("_", "") == nc.replace("_", ""):
            return True
        alias_groups = (
            {"process_name", "process_file_name", "process"},
            {"file_name", "filename", "file_path", "target_filename"},
            {"process_file_path", "process_image_path", "process_executable_path", "process_command_line"},
            {"process_parent_name", "parent_name", "parent_file_name", "parent_process"},
            {"file_hash_sha256", "file_sha256", "sha256"},
            {"telemetry_xauthuser", "user_name", "xauthuser"},
            {"telemetry_user_group", "user_group", "telemetry_usergroup"},
            {"telemetry_host_ip", "endpoint_ip", "network_source_ip"},
            {"telemetry_object_path", "telemetry_objectpath", "config_object", "config_object_path", "cfgpath"},
            {"config_object_name", "cfgobj"},
            {"config_change_attribute", "cfgattr", "config_value"},
            {"config_interface", "ui"},
            {"event_severity", "telemetry_event_severity", "security_severity", "telemetry_event_severity_category"},
            {"events_per_sec_metrics", "telemetry_events_per_sec", "events_per_sec"},
            {"bytes_sent_total", "network_bytes_out_total", "network_bytes_out"},
            {"bytes_received_total", "network_bytes_in_total", "network_bytes_in"},
            {"destination_country", "destination_country_distribution", "network_destination_country", "network_destination_country_distribution"},
            {"source_country", "source_country_distribution", "network_source_country", "network_source_country_distribution"},
            {"destination_ip", "destination_ip_distribution", "network_destination_ip", "network_destination_ip_distribution", "distinct_destination_ip_count"},
            {"destination_port", "destination_port_distribution", "network_destination_port", "network_destination_port_distribution", "distinct_destination_port_count"},
            {"telemetry_log_detail", "security_alert_title", "telemetry_description", "security_message"},
        )
        return any(nr in g and nc in g for g in alias_groups)

    @classmethod
    def verify_semantic_predicate(
        cls,
        claim: ModelSupportingClaim,
        matched_rec: CanonicalEvidenceRecord,
        all_records: List[CanonicalEvidenceRecord],
        *,
        candidate_grounding: bool = False,
    ) -> Tuple[bool, str, str]:
        """
        Validates that cited evidence supports the COMPLETE factual predicate asserted in the claim,
        not merely containing a matching filename, IP address, or string.
        Enforces predicate validation, evidence type compatibility, and explicit proof requirements
        for signature, reputation, authorization, execution, and security-action assertions.
        """
        claim_text = str(claim.claim_text or "").strip()
        asserted_val = str(claim.asserted_value or "").strip()
        claim_corpus = f"{claim_text} {asserted_val}".lower()
        rec_field = matched_rec.source_field.lower()
        rec_val = str(matched_rec.observed_value or "").strip().lower()

        # 1. Digital Signature Predicate
        sig_keywords = (
            "not signed", "unsigned", "is signed", "valid signature", "signed by",
            "signature status", "code signing", "signature is valid", "unverified signature",
            "digital signature", "valid digital", "signature verified", "signature invalid"
        )
        if any(kw in claim_corpus for kw in sig_keywords):
            sig_fields = (
                "file.signature_status", "code_signature.status", "signature.status",
                "signature.valid", "file.is_signed", "code_signing.status",
                "file.signature", "digital_signature.status", "digital_signature"
            )
            has_sig_field = any(rec_field.startswith(sf) or rec_field == sf for sf in sig_fields)
            if not has_sig_field:
                return (
                    False,
                    "UNSUPPORTED_PREDICATE",
                    f"Claim asserts signature status ('{claim_text or asserted_val}'), but cited evidence '{matched_rec.source_field}' only provides a file/process identifier, not authentic signature telemetry."
                )
            # Direct value verification: check for value-level contradiction
            if any(kw in claim_corpus for kw in ("not signed", "unsigned", "invalid signature", "unverified signature", "signature invalid")):
                if any(pos in rec_val for pos in ("signed", "valid", "verified", "trusted")):
                    return (
                        False,
                        "UNSUPPORTED_PREDICATE",
                        f"Claim asserts binary is unsigned ('{claim_text or asserted_val}'), but cited evidence '{matched_rec.source_field}' confirms value is '{matched_rec.observed_value}' (direct contradiction)."
                    )
            elif any(kw in claim_corpus for kw in ("is signed", "valid signature", "signed by", "signature is valid", "signature verified")):
                if any(neg in rec_val for neg in ("unsigned", "not signed", "invalid", "unverified", "revoked", "failed")):
                    return (
                        False,
                        "UNSUPPORTED_PREDICATE",
                        f"Claim asserts binary is signed ('{claim_text or asserted_val}'), but cited evidence '{matched_rec.source_field}' confirms value is '{matched_rec.observed_value}' (direct contradiction)."
                    )

        # 2a. Trusted / Benign Reputation Predicate (Filename alone does not prove trusted reputation)
        trusted_keywords = (
            "known benign", "benign software", "legitimate tool", "trusted software",
            "standard windows binary", "harmless", "safe application", "benign application",
            "standard administrative software", "trusted", "known legitimate", "legitimate program",
            "legitimate application", "trusted program", "trusted utility", "trusted binary",
            "trusted reputation"
        )
        if any(kw in claim_corpus for kw in trusted_keywords):
            if rec_field in ("process.name", "process.file_name", "file.name", "filename"):
                return (
                    False,
                    "UNSUPPORTED_PREDICATE",
                    f"Claim asserts trusted/benign reputation ('{claim_text or asserted_val}'), but cited evidence is only a file/process name ('{matched_rec.source_field}'). Filename alone does not prove trusted reputation."
                )

        # 2b. Threat Intel / Malware / Reputation Predicate
        # Confirmed malicious behavior may be supported by:
        # A) Threat intel / reputation feeds (threat_intel.*, reputation.*, etc.)
        # B) Direct forensic evidence (process.command_line, process.parent_command_line, LOLBin abuse)
        # BUT a control action block alone or bare filename alone must NOT establish malicious execution!
        reputation_keywords = (
            "known malware", "malicious hash", "blacklisted", "threat intel", "reputation",
            "ioc match", "malicious domain", "malicious ip", "c2 ip", "malware family",
            "trojan", "ransomware", "malicious binary", "known attack tool", "malicious execution",
            "malicious process", "malicious activity"
        )
        neg_terms = ("not malicious", "non-malicious", "no malware", "clean reputation", "benign reputation", "safe reputation", "clean")
        if candidate_grounding:
            neg_terms = neg_terms + (
                "no malicious", "no external malicious", "not a malicious",
                "without malicious", "non malicious", "no indication of malicious",
                "no threat intel", "no threat-intel", "without threat intel",
                "zero threat intel", "no ioc", "no indicator", "not a threat",
            )
        has_neg_reputation = any(neg in claim_corpus for neg in neg_terms) or (
            candidate_grounding
            and bool(re.search(
                r"\b(?:no|not|without|zero|none|absent|lack(?:s|ing)?)\s+"
                r"(?:(?:confirmed|verified|observed|corroborating|clear|direct|evidence\s+of|signs?\s+of|indication\s+of)\s+){0,2}"
                r"(?:threat[- ]?intel|ioc|malicious|malware|bypass)\b",
                claim_corpus,
            ))
        )
        if any(kw in claim_corpus for kw in reputation_keywords) and not has_neg_reputation:
            if rec_field in ("security.action", "endpoint.process_blocked", "endpoint.file_quarantined", "action"):
                return (
                    False,
                    "UNSUPPORTED_PREDICATE",
                    f"Claim asserts malicious activity ('{claim_text or asserted_val}'), but cited evidence is only a security control action ('{matched_rec.source_field}'). A blocked process alone does not establish malicious execution."
                )
            if rec_field in ("process.name", "file.name", "filename") and not any(k in rec_val for k in ("mimikatz", "cobaltstrike", "meterpreter")):
                return (
                    False,
                    "UNSUPPORTED_PREDICATE",
                    f"Claim asserts malicious activity ('{claim_text or asserted_val}'), but cited evidence is only a filename ('{matched_rec.source_field}'). Filename alone does not prove malice without forensic or reputation evidence."
                )
            ti_fields = (
                "threat_intel.", "reputation.", "antivirus.", "virustotal.", "ioc.",
                "security_event.threat_name", "mitre."
            )
            direct_forensic_fields = (
                "process.command_line", "process.parent_command_line", "event.raw_log",
                "file.hash_sha256", "file.hash_md5"
            )
            has_ti = any(rec_field.startswith(tf) or tf in rec_field for tf in ti_fields)
            has_forensic = any(rec_field.startswith(df) or rec_field == df for df in direct_forensic_fields)
            if not has_ti and not has_forensic and candidate_grounding:
                # Generalized TI feed / same-event IOC corroboration (e.g. MISP/IOC indicator record on same event)
                same_ev_recs = (
                    [r for r in all_records if r.source_event_id in (matched_rec.source_event_id, "TOP")]
                    if matched_rec.source_event_id
                    else all_records
                )
                has_ti = any(
                    any(str(r.source_field or "").lower().startswith(tf) or tf in str(r.source_field or "").lower() for tf in ti_fields)
                    or (
                        str(r.source_field or "").lower() in ("security.event_type", "threat_intel.indicator", "threat_intel.threat_name")
                        and any(tok in str(r.observed_value or "").lower() for tok in ("misp", "malwareip", "threat_intel", "ioc"))
                    )
                    for r in same_ev_recs
                )
            if not has_ti and not has_forensic:
                return (
                    False,
                    "UNSUPPORTED_PREDICATE",
                    f"Claim asserts malware/reputation status ('{claim_text or asserted_val}'), but cited evidence '{matched_rec.source_field}' only records an entity identifier without threat intelligence or direct forensic corroboration."
                )

        # 3. Authorization / Maintenance Predicate
        auth_patterns = (
            r"\b(?:authorized|approved)\s+(?:activity|maintenance|ticket|request|access|execution|scan|user|process)\b",
            r"\b(?:maintenance\s+window|scheduled\s+task|change\s+ticket|change\s+request|approved\s+maintenance)\b",
            r"\b(?:under\s+change\s+control|under\s+approved\s+cr)\b"
        )
        is_auth_claim = claim.claim_type in ("AUTHORIZATION", "ADMINISTRATIVE_APPROVAL") or (
            claim_text and any(re.search(p, claim_text.lower()) for p in auth_patterns)
        )
        if is_auth_claim and not any(neg in claim_corpus for neg in ("not authorized", "unauthorized", "unapproved", "no change", "without approved", "absence of")):
            auth_fields = (
                "authorization.", "itsm.", "change.", "maintenance.", "asset.scanner_role",
                "asset.is_authorized_scanner", "policy.approved", "domain.allowlist",
                "policy.approved_domain", "policy.approved_baseline"
            )
            if not any(rec_field.startswith(af) or af in rec_field for af in auth_fields):
                return (
                    False,
                    "UNSUPPORTED_PREDICATE",
                    f"Claim asserts administrative authorization ('{claim_text or asserted_val}'), but cited evidence '{matched_rec.source_field}' lacks authoritative ITSM/change telemetry."
                )

        # 4. Security Action Predicate (Blocked, Quarantined, Terminated)
        sec_action_keywords = ("blocked", "quarantined", "terminated", "dropped", "prevented")
        # Distinguish rate/volume decreases ("EPS dropped from X to Y") from firewall/EDR packet/process "dropped"
        is_metric_drop_only = (
            "dropped" in claim_corpus
            and not any(k in claim_corpus for k in ("blocked", "quarantined", "terminated", "prevented"))
            and (
                rec_field.startswith("telemetry.")
                or "events_per_sec" in rec_field
                or (
                    bool(re.search(r"\b(?:eps|rate|events?(?:\s+per\s+sec(?:ond)?)?|volume|throughput|count)\s+(?:has\s+|have\s+|suddenly\s+)?dropped\b", claim_corpus))
                    and not bool(re.search(r"\b(?:packet|connection|session|firewall|edr|request)\b", claim_corpus))
                )
            )
        )
        if not is_metric_drop_only and any(kw in claim_corpus for kw in sec_action_keywords) and not any(neg in claim_corpus for neg in ("not blocked", "unblocked", "not quarantined")):
            action_fields = ("security.action", "endpoint.process_blocked", "endpoint.file_quarantined", "action", "security.event_type")
            has_action_field = any(rec_field.startswith(af) or af == rec_field for af in action_fields)
            if not has_action_field and candidate_grounding:
                if rec_field == "security.message" and any(tok in rec_val for tok in ("denied", "blocked", "drop", "quarantined")):
                    has_action_field = True
                elif matched_rec.source_event_id:
                    same_ev_action = any(
                        r.source_event_id == matched_rec.source_event_id
                        and any(r.source_field.lower().startswith(af) or af == r.source_field.lower() for af in action_fields)
                        and any(tok in str(r.observed_value or "").lower() for tok in ("block", "deny", "denied", "drop", "quarantine", "terminat"))
                        for r in all_records
                    )
                    if same_ev_action:
                        has_action_field = True
                elif str(getattr(matched_rec, "evidence_id", "") or "").startswith("FACT-"):
                    # Aggregate FACT-DIST-* citations may describe blocked traffic when all observed actions confirm block/deny
                    obs_acts = [
                        str(r.observed_value or "").lower()
                        for r in all_records
                        if any(r.source_field.lower().startswith(af) or af == r.source_field.lower() for af in action_fields)
                    ]
                    if obs_acts and all(any(tok in av for tok in ("block", "deny", "denied", "drop", "quarantine", "terminat")) for av in obs_acts):
                        has_action_field = True
            if not has_action_field:
                return (
                    False,
                    "UNSUPPORTED_PREDICATE",
                    f"Claim asserts security action ('{claim_text or asserted_val}'), but cited evidence '{matched_rec.source_field}' does not record an EDR/firewall action."
                )

        # 5. Evidence Type & Field Category Compatibility
        # 5a. Network file download cannot be interpreted as OS process execution
        if claim.claim_type == "PROCESS_EXECUTION" or any(kw in claim_corpus for kw in ("process executed", "executed process", "binary executed", "operating system process")):
            if matched_rec.evidence_type in ("NETWORK_CONNECTION", "DNS_QUERY", "NETWORK_FILE_DOWNLOAD"):
                return (
                    False,
                    "INCOMPATIBLE_EVIDENCE_TYPE",
                    f"Claim asserts OS process execution ('{claim_text or asserted_val}'), but cited evidence is '{matched_rec.evidence_type}'. Network file downloads must not be interpreted as operating-system process execution."
                )
            if "download" in rec_field or "url" in rec_field or "http" in rec_field:
                return (
                    False,
                    "INCOMPATIBLE_EVIDENCE_TYPE",
                    f"Claim asserts OS process execution ('{claim_text or asserted_val}'), but cited evidence '{matched_rec.source_field}' represents web download telemetry, not process execution."
                )

        if claim.claim_type == "FILE_HASH" and "hash" not in rec_field:
            return (
                False,
                "INCOMPATIBLE_EVIDENCE_TYPE",
                f"Claim type is FILE_HASH, but cited field '{matched_rec.source_field}' is not a hash."
            )

        if claim.claim_type == "NETWORK_CONNECTION" and matched_rec.evidence_type in ("PROCESS_EXECUTION", "USER_CONTEXT", "FILE_HASH"):
            return (
                False,
                "INCOMPATIBLE_EVIDENCE_TYPE",
                f"Claim type is NETWORK_CONNECTION, but cited evidence is '{matched_rec.evidence_type}'."
            )

        # 6. False Successful Connection / Data Exfiltration Predicate
        succ_conn_keywords = (
            "successful connection", "connection succeeded", "established session",
            "allowed connection", "permitted connection", "data exfiltrated", "bidirectional exchange",
        )
        if any(kw in claim_corpus for kw in succ_conn_keywords) and not any(
            neg in claim_corpus for neg in ("no successful", "unsuccessful", "not established", "denied", "blocked", "timeout", "zero bytes", "no data")
        ):
            deny_tokens = ("deny", "denied", "block", "blocked", "drop", "dropped", "timeout")
            is_denied_rec = (
                rec_field in ("security.action", "action", "security.event_type")
                and any(dt in rec_val for dt in deny_tokens)
            )
            same_ev_denied = bool(
                matched_rec.source_event_id
                and any(
                    r.source_event_id == matched_rec.source_event_id
                    and r.source_field.lower() in ("security.action", "action")
                    and any(dt in str(r.observed_value or "").lower() for dt in deny_tokens)
                    for r in all_records
                )
            )
            if is_denied_rec or same_ev_denied:
                return (
                    False,
                    "UNSUPPORTED_PREDICATE",
                    f"Claim asserts successful/allowed connection ('{claim_text or asserted_val}'), but telemetry confirms denied/blocked/timeout action."
                )

        return (True, "GROUNDED", "")

    @staticmethod
    def _parse_distribution_pairs(asserted_raw: str) -> Optional[Tuple[Dict[str, Optional[int]], bool]]:
        """
        Parses semantic distribution strings across equivalent human/model formats:
          - "Advertising:25, Shopping:3, Society and Lifestyles:2"
          - "Advertising (25), Shopping (3)"
          - "Advertising=25, Shopping=3"
          - "{'Advertising': 25, 'Shopping': 3}" / JSON dict
          - "Advertising, Shopping" (keys-only subset)
        Returns `(parsed_map, has_duplicate_or_conflict)`.
        """
        a_str = str(asserted_raw or "").strip()
        if not a_str:
            return None

        # Try dict/JSON object first
        if a_str.startswith("{") and a_str.endswith("}"):
            import ast
            try:
                obj = json.loads(a_str)
            except Exception:
                try:
                    obj = ast.literal_eval(a_str)
                except Exception:
                    obj = None
            if isinstance(obj, dict) and obj:
                parsed: Dict[str, Optional[int]] = {}
                for k, v in obj.items():
                    k_n = str(k).strip().lower()
                    if not k_n:
                        return None
                    try:
                        iv = int(v) if v is not None else None
                    except (TypeError, ValueError):
                        return None
                    if k_n in parsed:
                        return None, True
                    parsed[k_n] = iv
                return parsed, False

        # Try explicit key (count) | key:count | key=count tokens across comma/semicolon-separated segments
        segments = [s.strip() for s in re.split(r"[,;\n]+", a_str) if s.strip()]
        if not segments:
            return None
        parsed_seg: Dict[str, Optional[int]] = {}
        has_counts = False
        has_bare = False
        for seg in segments:
            m_paren = re.match(r"^(.+?)\s*\((\d+)\)$", seg)
            m_kv = re.match(r"^(.+?)\s*[:=]\s*(\d+)$", seg)
            m = m_paren or m_kv
            if m:
                has_counts = True
                k_n = m.group(1).strip().strip("'\"").lower()
                iv = int(m.group(2))
                if not k_n or k_n in parsed_seg:
                    return ({}, True)
                parsed_seg[k_n] = iv
            else:
                has_bare = True
                k_n = seg.strip().strip("'\"").lower()
                if not k_n or k_n in parsed_seg:
                    return ({}, True)
                parsed_seg[k_n] = None
        if has_counts and has_bare:
            # Mixed formatted counts & trailing fragment — disallow ambiguous partial parsing
            return None
        return parsed_seg, False

    @classmethod
    def _match_deterministic_fact_value(cls, claim_field: str, asserted_raw: Any, fval: Any) -> bool:
        if isinstance(asserted_raw, dict):
            a_str = json.dumps(asserted_raw, sort_keys=True, ensure_ascii=False)
        else:
            a_str = str(asserted_raw or "").strip()
        f_str = str(fval).strip()
        if not a_str:
            return False
        if a_str.lower() == f_str.lower() or compare_evidence_values(claim_field, a_str, f_str):
            return True
        if isinstance(fval, (int, float)) and not isinstance(fval, bool):
            # Support human byte units ONLY when field is a byte metric and unit is explicit (KB/MB/GB/TB)
            field_l = str(claim_field or "").lower()
            if "bytes" in field_l:
                m_unit = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(b|bytes|kb|kib|mb|mib|gb|gib|tb|tib)\b", a_str, re.IGNORECASE)
                if m_unit:
                    qty = float(m_unit.group(1))
                    unit = m_unit.group(2).lower()
                    mult = {
                        "b": 1, "bytes": 1,
                        "kb": 1000, "kib": 1024,
                        "mb": 1000**2, "mib": 1024**2,
                        "gb": 1000**3, "gib": 1024**3,
                        "tb": 1000**4, "tib": 1024**4,
                    }[unit]
                    est_bytes = qty * mult
                    f_num = float(fval)
                    if f_num > 0 and abs(est_bytes - f_num) / f_num <= 0.025:
                        return True
                    # Also check base-2 vs base-10 if model displayed GiB with GB label (within 8% when integer prefix >= 1e6)
                    if unit in ("gb", "mb") and f_num >= 1_000_000:
                        alt_mult = 1024**3 if unit == "gb" else 1024**2
                        if abs(qty * alt_mult - f_num) / f_num <= 0.025:
                            return True
            nums = re.findall(r"\b\d+\b", a_str)
            if len(nums) == 1 and int(nums[0]) == int(fval):
                return True
        if isinstance(fval, dict) and fval:
            fmap_lower = {
                str(k).strip().lower(): (int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v)
                for k, v in fval.items()
            }
            parsed_info = cls._parse_distribution_pairs(a_str)
            if parsed_info is not None:
                pmap, has_dup_err = parsed_info
                if has_dup_err or not pmap:
                    return False
                for k_n, cnt_opt in pmap.items():
                    if k_n not in fmap_lower:
                        return False
                    if cnt_opt is not None and str(fmap_lower[k_n]) != str(int(cnt_opt)):
                        return False
                return True
            if a_str.lower() in fmap_lower and (len(fmap_lower) == 1 or "country" in str(claim_field or "").lower()):
                return True
        return False

    @classmethod
    def ground_claims(
        cls,
        incident_id: str,
        claims: List[ModelSupportingClaim],
        normalization_result: EvidenceNormalizationResult,
        *,
        candidate_grounding: bool = False,
        deterministic_facts: Optional[List[Any]] = None,
        resolve_canonical_fields: bool = False,
    ) -> ClaimGroundingResult:
        """
        Grounds parsed or structured claims directly against canonical evidence.
        """
        evidence_by_id: Dict[str, CanonicalEvidenceRecord] = {r.evidence_id: r for r in normalization_result.records}
        evidence_by_field: Dict[str, List[CanonicalEvidenceRecord]] = normalization_result.evidence_by_field
        facts_by_id: Dict[str, Any] = {}
        for f_obj in (deterministic_facts or []):
            fid_k = getattr(f_obj, "fact_id", None) if not isinstance(f_obj, dict) else f_obj.get("fact_id")
            if fid_k:
                facts_by_id[str(fid_k)] = f_obj

        # 3. Ground Each Claim against Canonical Evidence
        grounded_count = 0
        unsupported_count = 0
        unsupported_details: List[Dict[str, Any]] = []
        validation_audit_trail: List[Dict[str, Any]] = []

        for idx, claim in enumerate(claims, start=1):
            claim_ref_id = f"CLM-{idx:02d}-{claim.field}"
            is_grounded = False
            status = "CLAIM_NOT_VERIFIABLE"
            reason_diag = ""
            matched_id = None
            actual_val = None
            audit_entry: Optional[Dict[str, Any]] = None

            if resolve_canonical_fields:
                ok_res, res_status, res_val, res_audit = cls.resolve_canonical_field_for_claim(
                    incident_id=incident_id,
                    claim=claim,
                    evidence_by_id=evidence_by_id,
                    facts_by_id=facts_by_id,
                    claim_ref_id=claim_ref_id,
                )
                if not ok_res:
                    claim.is_grounded = False
                    claim.grounding_status = res_status
                    claim.reason = res_val or "Canonical field resolution rejected."
                    unsupported_count += 1
                    unsupported_details.append({
                        "claim_type": claim.claim_type,
                        "field": claim.field,
                        "asserted_value": claim.asserted_value,
                        "grounding_status": res_status,
                        "reason": claim.reason,
                    })
                    continue
                if res_val:
                    claim.field = res_val
                    claim_ref_id = f"CLM-{idx:02d}-{claim.field}"
                if res_audit:
                    validation_audit_trail.append(res_audit)

            # Enforce strict cross-incident EV-* rejection across all branches
            cross_inc_eids = []
            for eid in (claim.evidence_ids or []):
                eid_s = str(eid)
                if eid_s.startswith("EV-"):
                    rec_c = evidence_by_id.get(eid_s)
                    if rec_c is not None:
                        if str(rec_c.incident_id) != str(incident_id):
                            cross_inc_eids.append(eid_s)
                    elif not eid_s.startswith(f"EV-{incident_id}-"):
                        cross_inc_eids.append(eid_s)
            if cross_inc_eids:
                claim.is_grounded = False
                claim.grounding_status = "EVIDENCE_REFERENCE_NOT_FOUND"
                claim.reason = f"Cross-incident evidence ID(s) rejected: {', '.join(cross_inc_eids)} (expected incident '{incident_id}')."
                unsupported_count += 1
                unsupported_details.append({
                    "claim_type": claim.claim_type,
                    "field": claim.field,
                    "asserted_value": claim.asserted_value,
                    "grounding_status": "EVIDENCE_REFERENCE_NOT_FOUND",
                    "reason": claim.reason,
                })
                continue

            # Case A: Model explicitly cited evidence ID(s)
            if claim.evidence_ids:
                # Candidate deterministic FACT-* citation grounding (exact / verified aggregate match)
                if candidate_grounding and facts_by_id and all(str(eid).startswith("FACT-") for eid in claim.evidence_ids):
                    fact_matched = False
                    for eid in claim.evidence_ids:
                        f_obj = facts_by_id.get(str(eid))
                        if f_obj is None:
                            status = "EVIDENCE_REFERENCE_NOT_FOUND"
                            reason_diag = f"Cited deterministic fact '{eid}' does not exist."
                            fact_matched = False
                            break
                        if resolve_canonical_fields:
                            expected_f = cls.FACT_ID_TO_CANONICAL_FIELD.get(str(eid).upper())
                            if expected_f and not cls._are_fields_compatible_c1(expected_f, claim.field):
                                byte_pair = {"bytes_sent_total", "bytes_received_total"}
                                if not (expected_f in byte_pair and cls._norm_field_key(claim.field) in byte_pair):
                                    status = "EVIDENCE_VALUE_MISMATCH"
                                    reason_diag = f"Cited deterministic fact '{eid}' maps to '{expected_f}', not '{claim.field}'."
                                    fact_matched = False
                                    break
                        fval = getattr(f_obj, "fact_value", None) if not isinstance(f_obj, dict) else f_obj.get("fact_value")
                        f_str = str(fval)
                        if cls._match_deterministic_fact_value(claim.field, claim.asserted_value, fval):
                            fact_matched = True
                            matched_id = str(eid)
                            actual_val = f_str
                        else:
                            status = "EVIDENCE_VALUE_MISMATCH"
                            reason_diag = f"Deterministic fact '{eid}' value is '{f_str}', not '{claim.asserted_value}'."
                            fact_matched = False
                            break
                    if fact_matched:
                        is_grounded = True
                        status = "GROUNDED"
                        reason_diag = f"Grounded via deterministic fact '{matched_id}'."
                    claim.is_grounded = is_grounded
                    claim.grounding_status = status
                    claim.reason = reason_diag
                    claim.matched_evidence_id = matched_id
                    claim.actual_observed_value = actual_val
                    if is_grounded:
                        grounded_count += 1
                    else:
                        unsupported_count += 1
                        unsupported_details.append({
                            "claim_type": claim.claim_type,
                            "field": claim.field,
                            "asserted_value": claim.asserted_value,
                            "grounding_status": status,
                            "reason": reason_diag,
                        })
                    continue

                # Candidate aggregate/distribution fallback: if model cited incident-scoped EV-{incident_id}-*
                # for a deterministic_event_summary field or aggregate summary value, verify against FACT-DIST-*.
                inc_prefix = f"EV-{incident_id}-"
                if candidate_grounding and facts_by_id and all(str(eid).startswith(inc_prefix) for eid in claim.evidence_ids):
                    agg_match = cls._match_candidate_aggregate_fact(claim, facts_by_id)
                    if agg_match:
                        matched_fact_id, matched_fact_val = agg_match
                        claim.is_grounded = True
                        claim.grounding_status = "GROUNDED"
                        claim.reason = f"Grounded via deterministic aggregate '{matched_fact_id}'."
                        claim.matched_evidence_id = matched_fact_id
                        claim.actual_observed_value = matched_fact_val
                        grounded_count += 1
                        continue

                all_ids_valid = True
                any_eid_value_matched = False
                first_mismatch_diag = ""
                for eid in claim.evidence_ids:
                    rec = evidence_by_id.get(eid)
                    if not rec:
                        # Resilient alias lookup: check if model referenced an evidence alias or slight field variant
                        clean_eid_field = str(eid).lower().replace(".", "_")
                        for r_cand in normalization_result.records:
                            if compare_evidence_values(r_cand.source_field, claim.asserted_value, r_cand.observed_value):
                                clean_cf = r_cand.source_field.lower().replace(".", "_")
                                if (
                                    clean_cf in clean_eid_field
                                    or (clean_cf in ("process_file_name", "process_name") and any(k in clean_eid_field for k in ("process_name", "process_file_name", "process")))
                                    or (clean_cf in ("file_name", "filename") and any(k in clean_eid_field for k in ("file_name", "filename", "file_path")))
                                    or (clean_cf in ("process_parent_name", "parent_name") and any(k in clean_eid_field for k in ("parent", "parent_file_name")))
                                ):
                                    rec = r_cand
                                    break
                    if not rec:
                        all_ids_valid = False
                        status = "EVIDENCE_REFERENCE_NOT_FOUND"
                        reason_diag = f"Cited evidence ID '{eid}' does not exist in incident telemetry."
                        break
                    if rec.incident_id != incident_id:
                        all_ids_valid = False
                        status = "EVIDENCE_REFERENCE_NOT_FOUND"
                        reason_diag = f"Cited evidence ID '{eid}' belongs to different incident '{rec.incident_id}'."
                        break

                    actual_val_now = str(rec.observed_value)

                    # Check type-aware value match and field alias compatibility
                    if candidate_grounding:
                        fields_compatible = cls._are_fields_compatible_c1(rec.source_field, claim.field)
                    else:
                        clean_rec_f = rec.source_field.lower().replace(".", "_")
                        clean_claim_f = claim.field.lower().replace(".", "_")
                        fields_compatible = (
                            rec.source_field == claim.field
                            or claim.field == "unknown"
                            or clean_rec_f == clean_claim_f
                            or (clean_rec_f in ("process_name", "process_file_name", "process") and clean_claim_f in ("process_name", "process_file_name", "process"))
                            or (clean_rec_f in ("file_name", "filename", "file_path", "target_filename") and clean_claim_f in ("file_name", "filename", "file_path", "target_filename"))
                            or (clean_rec_f in ("process_file_path", "process_image_path", "process_executable_path", "process_command_line") and clean_claim_f in ("process_file_path", "process_image_path", "process_executable_path", "process_command_line"))
                            or (clean_rec_f in ("process_parent_name", "parent_name", "parent_file_name", "parent_process") and clean_claim_f in ("process_parent_name", "parent_name", "parent_file_name", "parent_process"))
                            or (clean_rec_f in ("file_hash_sha256", "file_sha256", "sha256") and clean_claim_f in ("file_hash_sha256", "file_sha256", "sha256"))
                        )

                    path_check_needed = is_path_field(claim.field) or is_path_field(rec.source_field) or looks_like_path_value(claim.asserted_value)
                    this_eid_matched = False
                    if fields_compatible and path_check_needed:
                        ok_direct, method, na, no = compare_paths_strict(
                            claim.asserted_value,
                            actual_val_now,
                            claim_field=claim.field,
                            obs_field=rec.source_field,
                        )
                        if ok_direct:
                            this_eid_matched = True
                            audit_entry = {
                                "claim_id": claim_ref_id,
                                "source_event_id": rec.source_event_id,
                                "source_field": rec.source_field,
                                "original_value": actual_val_now,
                                "normalized_value": no.normalized if no else actual_val_now,
                                "comparison_method": method,
                                "alias_provenance": None,
                                "validation_status": "GROUNDED",
                                "validation_reason": "Typed path normalization matched cited telemetry.",
                            }
                        else:
                            corrob = find_same_event_corroboration(
                                claim_id=claim_ref_id,
                                asserted_raw=claim.asserted_value,
                                claim_field=claim.field,
                                cited_rec=rec,
                                all_records=normalization_result.records,
                            )
                            if corrob:
                                this_eid_matched = True
                                audit_entry = corrob
                            else:
                                local_diag = (
                                    f"Path mismatch ({method}) for '{claim.field}': claimed '{claim.asserted_value}', "
                                    f"actual is '{actual_val_now}'."
                                )
                                if not candidate_grounding or len(claim.evidence_ids) == 1:
                                    all_ids_valid = False
                                    status = "EVIDENCE_VALUE_MISMATCH"
                                    reason_diag = local_diag
                                    audit_entry = {
                                        "claim_id": claim_ref_id,
                                        "source_event_id": rec.source_event_id,
                                        "source_field": rec.source_field,
                                        "original_value": actual_val_now,
                                        "normalized_value": no.normalized if no else actual_val_now,
                                        "comparison_method": method,
                                        "alias_provenance": None,
                                        "validation_status": "EVIDENCE_VALUE_MISMATCH",
                                        "validation_reason": reason_diag,
                                    }
                                    break
                                if not first_mismatch_diag:
                                    first_mismatch_diag = local_diag
                    elif compare_evidence_values(claim.field, claim.asserted_value, actual_val_now) and fields_compatible:
                        this_eid_matched = True
                    else:
                        if not fields_compatible and claim.field != "unknown":
                            local_diag = f"Evidence ID '{eid}' records '{rec.source_field}' ('{actual_val_now}'), not '{claim.field}' ('{claim.asserted_value}')."
                        else:
                            local_diag = f"Value mismatch for '{claim.field}': claimed '{claim.asserted_value}', actual is '{actual_val_now}'."
                        if not candidate_grounding or len(claim.evidence_ids) == 1:
                            all_ids_valid = False
                            status = "EVIDENCE_VALUE_MISMATCH"
                            reason_diag = local_diag
                            break
                        if not first_mismatch_diag:
                            first_mismatch_diag = local_diag

                    if this_eid_matched:
                        any_eid_value_matched = True
                        matched_id = rec.evidence_id
                        actual_val = actual_val_now
                    elif matched_id is None:
                        matched_id = rec.evidence_id
                        actual_val = actual_val_now

                if all_ids_valid and not any_eid_value_matched:
                    all_ids_valid = False
                    status = "EVIDENCE_VALUE_MISMATCH"
                    reason_diag = first_mismatch_diag or "None of the cited evidence IDs matched the asserted field/value."

                if all_ids_valid and matched_id and any_eid_value_matched:
                    is_grounded = True
                    status = "GROUNDED"
                    reason_diag = (
                        audit_entry["validation_reason"]
                        if audit_entry
                        else f"Grounded via cited evidence ID '{matched_id}'."
                    )

            # Case B: Model did not cite evidence ID (unstructured / legacy claim)
            else:
                target_field = claim.field
                candidates = evidence_by_field.get(target_field, [])

                # Search matching field candidates using type-aware comparison
                for cand in candidates:
                    if compare_evidence_values(target_field, claim.asserted_value, cand.observed_value):
                        is_grounded = True
                        status = "GROUNDED"
                        matched_id = cand.evidence_id
                        actual_val = str(cand.observed_value)
                        reason_diag = f"Grounded against source field '{target_field}' ({cand.evidence_id})."
                        if is_path_field(target_field):
                            no = normalize_executable_path(actual_val, from_cmdline="command_line" in target_field.lower())
                            audit_entry = {
                                "claim_id": claim_ref_id,
                                "source_event_id": cand.source_event_id,
                                "source_field": cand.source_field,
                                "original_value": actual_val,
                                "normalized_value": no.normalized if no else actual_val,
                                "comparison_method": "TYPED_FIELD_NORMALIZED",
                                "alias_provenance": None,
                                "validation_status": "GROUNDED",
                                "validation_reason": reason_diag,
                            }
                        break

                # Same-event NT-device / DOS corroboration for uncited path claims on matching field
                if not is_grounded and is_path_field(target_field):
                    for cand in candidates:
                        corrob = find_same_event_corroboration(
                            claim_id=claim_ref_id,
                            asserted_raw=claim.asserted_value,
                            claim_field=target_field,
                            cited_rec=cand,
                            all_records=normalization_result.records,
                        )
                        if corrob:
                            is_grounded = True
                            status = "GROUNDED"
                            matched_id = cand.evidence_id
                            actual_val = str(cand.observed_value)
                            reason_diag = corrob["validation_reason"]
                            audit_entry = corrob
                            break

                # Candidate aggregate/distribution fallback for uncited claims referencing FACT-DIST-* summaries
                if not is_grounded and candidate_grounding and facts_by_id:
                    agg_match = cls._match_candidate_aggregate_fact(claim, facts_by_id)
                    if agg_match:
                        matched_fact_id, matched_fact_val = agg_match
                        is_grounded = True
                        status = "GROUNDED"
                        matched_id = matched_fact_id
                        actual_val = matched_fact_val
                        reason_diag = f"Grounded via deterministic aggregate '{matched_fact_id}'."

                # If not found in target field, check if it was present anywhere in incident telemetry
                if not is_grounded:
                    found_anywhere = False
                    for any_rec in normalization_result.records:
                        if compare_evidence_values(any_rec.source_field, claim.asserted_value, any_rec.observed_value):
                            found_anywhere = True
                            status = "EVIDENCE_VALUE_MISMATCH"
                            reason_diag = f"Value '{claim.asserted_value}' observed in '{any_rec.source_field}', not '{target_field}'."
                            actual_val = str(any_rec.observed_value)
                            matched_id = any_rec.evidence_id
                            break

                    if not found_anywhere:
                        status = "CLAIM_NOT_VERIFIABLE"
                        reason_diag = f"Fabricated claim: Value '{claim.asserted_value}' for field '{target_field}' was never observed in incident telemetry."

            if audit_entry is not None:
                validation_audit_trail.append(audit_entry)

            # Semantic Predicate Validation (Complete Factual Claim Grounding)
            if is_grounded and matched_id:
                matched_rec = evidence_by_id.get(matched_id)
                if matched_rec:
                    pred_valid, pred_status, pred_reason = cls.verify_semantic_predicate(
                        claim=claim,
                        matched_rec=matched_rec,
                        all_records=normalization_result.records,
                        candidate_grounding=candidate_grounding,
                    )
                    if not pred_valid:
                        is_grounded = False
                        status = pred_status
                        reason_diag = pred_reason

            claim.is_grounded = is_grounded
            claim.grounding_status = status
            claim.reason = reason_diag
            claim.matched_evidence_id = matched_id
            claim.actual_observed_value = actual_val

            if is_grounded:
                grounded_count += 1
            else:
                unsupported_count += 1
                unsupported_details.append({
                    "claim_type": claim.claim_type,
                    "field": claim.field,
                    "asserted_value": claim.asserted_value,
                    "grounding_status": status,
                    "reason": reason_diag,
                })

        total = len(claims)
        ratio = (grounded_count / total) if total > 0 else 1.0

        return ClaimGroundingResult(
            incident_id=incident_id,
            total_claims=total,
            grounded_claims=grounded_count,
            unsupported_claims=unsupported_count,
            grounding_ratio=round(ratio, 3),
            claims=claims,
            unsupported_claim_details=unsupported_details,
            validation_audit_trail=validation_audit_trail,
            has_hallucinations=(unsupported_count > 0),
        )

