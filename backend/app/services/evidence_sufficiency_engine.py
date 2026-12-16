"""
Evidence Sufficiency Engine (AIS 2.1).
Evaluates whether available SIEM evidence is sufficient, reliable, consistent,
and fresh enough to support a defensible verdict.

Deterministic Scoring Weights:
- Required Evidence Coverage: 40%
- Evidence Integrity & Provenance: 25%
- Internal Consistency & Independent Corroboration: 20%
- Freshness & Incident Relevance: 15%
Total: 100%

Infallible Rule: A high weighted score NEVER overrides a missing mandatory field.
When mandatory evidence is missing or contradictory:
-> evidence_status = INSUFFICIENT or CONFLICTING
-> Automatic TP/FP is strictly blocked.
"""

import logging
import re
from datetime import datetime
from enum import Enum
from app.utils.datetime_utils import utc_now
from typing import Dict, Any, List, Optional, Set, Tuple

from pydantic import BaseModel, Field

from app.schemas.verdict_intelligence import (
    EvidenceStatus,
    EvidenceSufficiencyAssessmentResult,
    EvidenceFieldAudit,
)
from app.schemas.evidence_contract import RuleEvidenceContract
from app.schemas.rule_intelligence import ArchetypeId
from app.services.detection_archetype_registry import DetectionArchetypeRegistry

logger = logging.getLogger("ai_verdict.evidence_sufficiency")

_PUBLIC_RECURSIVE_DNS_IPS = frozenset({
    "8.8.8.8", "8.8.4.4", "1.1.1.1", "1.0.0.1", "9.9.9.9", "149.112.112.112", "208.67.222.222", "208.67.220.220",
})


class PreLLMEvidenceSufficiencyState(str, Enum):
    SUFFICIENT = "SUFFICIENT"
    PARTIALLY_SUFFICIENT = "PARTIALLY_SUFFICIENT"
    INSUFFICIENT = "INSUFFICIENT"
    CONTRADICTORY = "CONTRADICTORY"


class PreLLMEvidenceSufficiencyResult(BaseModel):
    sufficiency_state: PreLLMEvidenceSufficiencyState
    archetype: str
    available_evidence: List[str] = Field(default_factory=list)
    mandatory_evidence: List[str] = Field(default_factory=list)
    missing_material_evidence: List[str] = Field(default_factory=list)
    missing_non_material_evidence: List[str] = Field(default_factory=list)
    contradictory_evidence: List[str] = Field(default_factory=list)
    applicable_organizational_context: List[str] = Field(default_factory=list)
    authorization_relevant: bool = False
    authorization_state: str = "NOT_APPLICABLE"  # VERIFIED_AUTHORIZED | VERIFIED_UNAUTHORIZED | UNKNOWN | NOT_APPLICABLE
    supports_definitive_verdict: bool = True
    uncertainty_prevents_classification: bool = False
    evidence_gap_summary: str = ""
    signals: Dict[str, Any] = Field(default_factory=dict)


class EvidenceSufficiencyEngine:
    """
    Evaluates evidence completeness, integrity, consistency, and freshness
    against detection archetypes and evidence contracts.
    """

    # Provenance reliability scores (0.0 to 1.0)
    PROVENANCE_RELIABILITY = {
        "EDR_AGENT": 1.0,
        "FIREWALL_FLOW": 0.95,
        "IDENTITY_PROVIDER": 0.95,
        "CLOUD_TRAIL": 0.90,
        "SYSLOG_APPLIANCE": 0.85,
        "SIEM_ALERT_METADATA": 0.70,
        "OBSERVED_TELEMETRY_SAMPLE": 0.65,
        "SYNTHESIZED_FALLBACK": 0.40,
        "UNKNOWN": 0.30,
    }

    @classmethod
    def evaluate_incident_sufficiency(
        cls,
        incident_payload: Dict[str, Any],
        contract: Optional[RuleEvidenceContract] = None,
        archetype_id: Optional[str] = None,
        authoritative_threshold: Optional[float] = None,
    ) -> EvidenceSufficiencyAssessmentResult:
        """
        Executes four-dimensional deterministic sufficiency assessment.
        """
        incident_id = str(incident_payload.get("incident_id") or incident_payload.get("id") or "INC-UNKNOWN")
        rule_id = str(incident_payload.get("rule_id") or "RULE-UNKNOWN")

        # Resolve archetype definition
        resolved_archetype = archetype_id or (getattr(contract, "detection_archetype", None) or "UNKNOWN")
        try:
            arch_enum = ArchetypeId(resolved_archetype)
            archetype_def = DetectionArchetypeRegistry.get_archetype_definition(arch_enum)
        except Exception:
            archetype_def = None

        # Collect observations from normalized telemetry, canonical evidence, and raw payload
        available_fields: Dict[str, Any] = {}
        field_provenance: Dict[str, str] = {}
        contradictions: List[str] = []
        notes: List[str] = []

        # 1. Harvest canonical evidence if present
        canonical_items = incident_payload.get("canonical_evidence") or incident_payload.get("canonical_evidence_records") or []
        for item in canonical_items:
            if isinstance(item, dict):
                f = item.get("source_field") or item.get("field") or ""
                v = item.get("observed_value") or item.get("value")
                prov = item.get("provenance") or "SIEM_ALERT_METADATA"
                if f and v is not None:
                    available_fields[f] = v
                    field_provenance[f] = prov

        # 2. Harvest top-level incident fields
        for k, v in incident_payload.items():
            if k not in ("events", "raw_payload", "canonical_evidence", "canonical_evidence_records") and v is not None:
                available_fields[k] = v
                if k not in field_provenance:
                    field_provenance[k] = "SIEM_ALERT_METADATA"

        # 2b. Authoritative rule threshold from RuleIntelligenceSnapshot / verified SIEM rule metadata
        if authoritative_threshold is not None:
            available_fields.setdefault("detection.threshold", authoritative_threshold)
            field_provenance.setdefault("detection.threshold", "AUTHORITATIVE_SIEM_DEFINITION")

        # 3. Harvest nested event attributes from incident events
        events = incident_payload.get("events") or []
        distinct_sources: Set[str] = set()
        bytes_sent_values: List[int] = []

        for evt in events:
            if isinstance(evt, dict):
                src = evt.get("reporting_device") or evt.get("source") or "SIEM"
                distinct_sources.add(str(src))
                attrs = evt.get("attributes") or {}
                if isinstance(attrs, dict):
                    for ak, av in attrs.items():
                        if av is not None:
                            available_fields[ak] = av
                            if ak not in field_provenance:
                                field_provenance[ak] = "FIREWALL_FLOW" if "bytes" in ak.lower() or "sent" in ak.lower() else "SIEM_ALERT_METADATA"
                            if "bytes" in ak.lower() or ak == "sentBytes64":
                                try:
                                    bytes_sent_values.append(int(av))
                                except (ValueError, TypeError):
                                    pass

                # Command line / process attributes
                if evt.get("cmdline"):
                    available_fields["process.cmdline"] = evt["cmdline"]
                    field_provenance["process.cmdline"] = "EDR_AGENT"
                if evt.get("process_name"):
                    available_fields["process.name"] = evt["process_name"]
                    field_provenance["process.name"] = "EDR_AGENT"

        # Check raw payload
        raw_payload = incident_payload.get("raw_payload") or {}
        if isinstance(raw_payload, dict):
            for rk, rv in raw_payload.items():
                if rv is not None and rk not in available_fields:
                    available_fields[rk] = rv
                    field_provenance[rk] = "OBSERVED_TELEMETRY_SAMPLE"
                    if "bytes" in rk.lower() or rk == "sentBytes64":
                        try:
                            bytes_sent_values.append(int(rv))
                        except (ValueError, TypeError):
                            pass

        # -------------------------------------------------------------
        # DIMENSION 1: Required Evidence Coverage (Weight 40%)
        # -------------------------------------------------------------
        mandatory_fields_present: List[str] = []
        mandatory_fields_missing: List[str] = []

        # Determine expected mandatory telemetry fields from contract or archetype
        expected_mandatory: List[str] = []
        if contract and hasattr(contract, "required_evidence") and contract.required_evidence:
            crit_fields = [f.field for f in contract.required_evidence if getattr(f, "critical", False)]
            expected_mandatory = crit_fields or [
                f.field
                for f in contract.required_evidence
                if getattr(f, "required_for_tp", False) and not str(f.field).startswith("detection.")
            ]
        elif archetype_def and hasattr(archetype_def, "mandatory_core_fields") and archetype_def.mandatory_core_fields:
            expected_mandatory = list(archetype_def.mandatory_core_fields[:3])
        else:
            expected_mandatory = ["source_ip", "event_type"]

        # Field matching helper with canonical alias awareness
        def _match_field(target: str) -> bool:
            clean_target = target.lower().replace("_", ".").replace("-", "").replace(" ", "")
            for k in available_fields.keys():
                clean_k = k.lower().replace("_", ".").replace("-", "").replace(" ", "")
                if clean_target == clean_k:
                    return True
                # Alias awareness
                if clean_target in ("source.ip", "srcip", "sourceip") and clean_k in ("source.ip", "srcip", "sourceip", "source_ip"):
                    return True
                if clean_target in ("destination.ip", "destip", "destinationip") and clean_k in ("destination.ip", "destip", "destinationip", "destination_ip"):
                    return True
                if clean_target in ("network.destination.port", "destination.port", "destinationport", "destport", "dstport", "dst.port", "dest.port") and clean_k in ("network.destination.port", "destination.port", "destinationport", "destport", "dstport", "dst.port", "dest.port", "destination_port", "dest_port", "dst_port"):
                    return True
                if clean_target in ("network.source.port", "source.port", "sourceport", "srcport", "src.port") and clean_k in ("network.source.port", "source.port", "sourceport", "srcport", "src.port", "source_port", "src_port"):
                    return True
                if clean_target in ("network.bytes.sent", "sentbytes64", "bytes.sent", "bytes_sent", "sentbytes") and clean_k in ("network.bytes.sent", "sentbytes64", "bytes.sent", "bytessent", "bytes_sent", "sentbytes"):
                    return True
                if clean_target in ("process.command.line", "process.cmdline", "cmdline", "commandline", "command", "process.command_line") and clean_k in ("process.command.line", "process.cmdline", "cmdline", "commandline", "command", "process.command_line"):
                    return True
                if clean_target in ("process.name", "processname", "file.name", "filename") and clean_k in ("process.name", "processname", "process_name", "file.name", "filename", "file_name"):
                    return True
                if clean_target in ("endpoint.hostname", "hostname", "host.name", "host") and clean_k in ("endpoint.hostname", "hostname", "host.name", "host", "host_name"):
                    return True
                if clean_target in ("user.name", "user", "username") and clean_k in ("user.name", "user", "username", "user_name"):
                    return True
                if clean_target in ("mitre.technique", "technique", "attacktechnique") and clean_k in ("mitre.technique", "technique", "attacktechnique", "attack_technique"):
                    return True
                if clean_target in ("endpoint.process.blocked", "process.blocked", "processblocked") and clean_k in ("endpoint.process.blocked", "process.blocked", "processblocked", "process_blocked"):
                    return True
                if clean_target in ("security.event.type", "event.type", "eventtype") and clean_k in ("security.event.type", "event.type", "eventtype", "event_type"):
                    return True
            return False

        for req in expected_mandatory:
            if _match_field(req):
                mandatory_fields_present.append(req)
            else:
                mandatory_fields_missing.append(req)

        coverage_ratio = (len(mandatory_fields_present) / len(expected_mandatory)) if expected_mandatory else 1.0
        required_coverage_score = round(coverage_ratio * 40.0, 2)

        # -------------------------------------------------------------
        # DIMENSION 2: Evidence Integrity & Provenance (Weight 25%)
        # -------------------------------------------------------------
        if mandatory_fields_present:
            provenance_scores = [
                cls.PROVENANCE_RELIABILITY.get(field_provenance.get(f, "UNKNOWN"), 0.5)
                for f in mandatory_fields_present
            ]
            avg_prov = sum(provenance_scores) / len(provenance_scores)
        else:
            avg_prov = 0.0

        integrity_provenance_score = round(avg_prov * 25.0, 2)

        # -------------------------------------------------------------
        # DIMENSION 3: Internal Consistency & Corroboration (Weight 20%)
        # -------------------------------------------------------------
        consistency_points = 20.0

        # Check for conflicting byte transfer values (e.g. 2 GB reported in one log, 50 KB in another for same flow)
        if len(bytes_sent_values) > 1:
            max_b = max(bytes_sent_values)
            min_b = min(bytes_sent_values)
            if max_b > 100_000_000 and min_b < 100_000 and (max_b / max(1, min_b)) > 1000:
                contradictions.append(
                    f"Conflicting transfer volume: Multiple telemetry records report divergent byte counts (min={min_b}, max={max_b})."
                )
                consistency_points -= 10.0

        # Check for directional contradictions (e.g. Inbound marked as Outbound exfiltration)
        direction = str(available_fields.get("direction", "")).upper()
        if "INBOUND" in direction and (resolved_archetype == "NETWORK_EXFILTRATION" or "EXFIL" in rule_id.upper()):
            contradictions.append(
                "Directional conflict: Incident event direction is marked INBOUND while detection specifies OUTBOUND exfiltration."
            )
            consistency_points -= 10.0

        # Multi-source corroboration bonus
        if len(distinct_sources) >= 2:
            notes.append(f"Multi-source corroboration present: {len(distinct_sources)} independent reporting sensors.")
        elif len(distinct_sources) == 1:
            consistency_points = max(0.0, consistency_points - 3.0)  # Single source without independent corroboration

        consistency_corroboration_score = max(0.0, round(consistency_points, 2))

        # -------------------------------------------------------------
        # DIMENSION 4: Freshness & Incident Relevance (Weight 15%)
        # -------------------------------------------------------------
        freshness_points = 15.0
        first_seen = incident_payload.get("first_seen_epoch")
        last_seen = incident_payload.get("last_seen_epoch")

        if first_seen and last_seen:
            duration_ms = abs(int(last_seen) - int(first_seen))
            # If duration is greater than 30 days for a single alert, potential stale correlation
            if duration_ms > 30 * 86400 * 1000:
                freshness_points -= 7.0
                notes.append("Telemetry spans over 30 days: potential stale correlation window.")
        elif not first_seen and not last_seen:
            freshness_points -= 5.0
            notes.append("Telemetry epoch timestamps missing; temporal freshness unverified.")

        freshness_relevance_score = max(0.0, round(freshness_points, 2))

        # -------------------------------------------------------------
        # Aggregation & Status Determination
        # -------------------------------------------------------------
        raw_sufficiency = required_coverage_score + integrity_provenance_score + consistency_corroboration_score + freshness_relevance_score
        overall_sufficiency_score = round(max(0.0, min(100.0, raw_sufficiency)), 2)

        # Infallible Rule: A high weighted score NEVER overrides missing mandatory fields or critical contradictions!
        if mandatory_fields_missing:
            overall_sufficiency_score = min(49.0, overall_sufficiency_score)
            evidence_status = EvidenceStatus.INSUFFICIENT
            notes.append(f"MANDATORY EVIDENCE ABSENT: Missing required fields ({', '.join(mandatory_fields_missing)}). Automatic decision blocked.")
        elif contradictions:
            overall_sufficiency_score = min(49.0, overall_sufficiency_score)
            evidence_status = EvidenceStatus.CONFLICTING
            notes.append(f"MATERIAL CONTRADICTION: {'; '.join(contradictions)}. Automatic decision blocked.")
        elif overall_sufficiency_score < 70.0:
            evidence_status = EvidenceStatus.INSUFFICIENT
            notes.append("Evidence sufficiency score below operational decision threshold (70.0).")
        else:
            evidence_status = EvidenceStatus.SUFFICIENT

        # Optional enrichment tracking
        optional_enrichment_present: List[str] = []
        for opt in ("threat_intel", "geo_location", "whois", "domain", "tls_sni", "destination_host"):
            if opt in available_fields or any(opt in k.lower() for k in available_fields.keys()):
                optional_enrichment_present.append(opt)

        return EvidenceSufficiencyAssessmentResult(
            incident_id=incident_id,
            rule_id=rule_id,
            archetype=resolved_archetype,
            overall_sufficiency_score=overall_sufficiency_score,
            required_coverage_score=required_coverage_score,
            integrity_provenance_score=integrity_provenance_score,
            consistency_corroboration_score=consistency_corroboration_score,
            freshness_relevance_score=freshness_relevance_score,
            evidence_status=evidence_status,
            mandatory_fields_present=mandatory_fields_present,
            mandatory_fields_missing=mandatory_fields_missing,
            conditional_fields_evaluated=[],
            optional_enrichment_present=optional_enrichment_present,
            unsupported_fields_requested=[],
            contradictions_detected=contradictions,
            notes=notes,
            evaluated_at=utc_now(),
        )

    @classmethod
    def assess_pre_llm_sufficiency(
        cls,
        *,
        archetype: str,
        rule_id: str = "",
        rule_name: str = "",
        norm_result: Any = None,
        intel_package: Any = None,
        org_context: Optional[Dict[str, Any]] = None,
        contract: Optional[Any] = None,
        candidate_profile: Optional[str] = None,
    ) -> PreLLMEvidenceSufficiencyResult:
        """
        Pre-LLM evidence sufficiency assessment separating material blockers from
        non-material gaps (e.g., unverified historical rule metadata, 100-event cap when
        flow behavior is decisive, or irrelevant organizational authorization).
        """
        from app.services.organizational_context_service import OrganizationalContextService

        canon_arch = str(archetype or "GENERIC_UNKNOWN").upper().strip()
        rid_l = f"{rule_id} {rule_name}".lower()
        by_field: Dict[str, List[Any]] = dict(getattr(norm_result, "evidence_by_field", None) or {})
        available_evidence = sorted(by_field.keys())

        def _vals(field_name: str) -> List[str]:
            out: List[str] = []
            for rec in (by_field.get(field_name) or []):
                v = getattr(rec, "observed_value", None)
                if v is not None and str(v).strip() != "":
                    out.append(str(v).strip())
            return out

        def _parse_int(val: Any) -> Optional[int]:
            try:
                return int(float(str(val).strip()))
            except Exception:
                return None

        facts_list = list(getattr(intel_package, "verified_technical_facts", None) or [])
        facts_by_type = {getattr(f, "fact_type", ""): getattr(f, "fact_value", None) for f in facts_list}
        facts_by_id = {getattr(f, "fact_id", ""): getattr(f, "fact_value", None) for f in facts_list}
        raw_unknowns = [str(u) for u in (getattr(intel_package, "material_unknowns", None) or [])]

        src_ips = set(_vals("network.source_ip"))
        dst_ips = set(_vals("network.destination_ip"))
        dist_ip_map = facts_by_id.get("FACT-DIST-DEST-IP-TOP") or facts_by_type.get("DESTINATION_IP_DISTRIBUTION")
        if isinstance(dist_ip_map, dict):
            dst_ips.update(str(ip).strip() for ip in dist_ip_map.keys() if ip)
        dst_ports: Set[int] = set()
        for pv in _vals("network.destination_port"):
            p_int = _parse_int(pv)
            if p_int is not None:
                dst_ports.add(p_int)
        dist_ports_val = facts_by_id.get("FACT-DIST-DEST-PORTS") or facts_by_type.get("DESTINATION_PORT_DISTRIBUTION") or ""
        if isinstance(dist_ports_val, dict):
            for pk in dist_ports_val.keys():
                p_int = _parse_int(pk)
                if p_int is not None:
                    dst_ports.add(p_int)
        else:
            for m in re.finditer(r"(\d+):\d+", str(dist_ports_val)):
                dst_ports.add(int(m.group(1)))

        services = {s.lower() for s in _vals("network.service")}
        svc_fact = facts_by_id.get("FACT-DIST-SERVICES") or facts_by_type.get("service_distribution")
        if isinstance(svc_fact, dict):
            services.update(str(k).strip().lower() for k in svc_fact.keys() if k)

        actions = {a.lower() for a in _vals("security.action")}
        dist_act_raw = facts_by_id.get("FACT-DIST-FW-ACTIONS") or facts_by_type.get("firewall_action_distribution") or facts_by_type.get("FIREWALL_ACTION_DISTRIBUTION")
        action_counts: Dict[str, int] = {}
        if isinstance(dist_act_raw, dict):
            for ak, av in dist_act_raw.items():
                cnt = _parse_int(av)
                if ak and cnt is not None:
                    ak_l = str(ak).strip().lower()
                    action_counts[ak_l] = cnt
                    actions.add(ak_l)
        else:
            for m in re.finditer(r"([a-z0-9_\-]+)\s*:\s*(\d+)", str(dist_act_raw or "").lower()):
                action_counts[m.group(1)] = int(m.group(2))
                actions.add(m.group(1))

        bytes_out_vals = [x for x in (_parse_int(v) for v in _vals("network.bytes_out")) if x is not None]
        bytes_in_vals = [x for x in (_parse_int(v) for v in _vals("network.bytes_in")) if x is not None]
        total_out = _parse_int(
            facts_by_id.get("FACT-DIST-BYTES-SENT")
            or facts_by_type.get("network.bytes_out_total")
            or facts_by_type.get("BYTES_SENT_TOTAL")
        )
        if total_out is None:
            total_out = sum(bytes_out_vals)
        total_in = _parse_int(
            facts_by_id.get("FACT-DIST-BYTES-RECV")
            or facts_by_type.get("network.bytes_in_total")
            or facts_by_type.get("BYTES_RECEIVED_TOTAL")
        )
        if total_in is None:
            total_in = sum(bytes_in_vals)

        event_types = {e.lower() for e in _vals("security.event_type")}
        sev_cats = {s.lower() for s in _vals("telemetry.event_severity_category")}
        eps_vals = _vals("telemetry.events_per_sec")
        eps_str = str(facts_by_id.get("FACT-DIST-EPS") or facts_by_type.get("events_per_sec_metrics") or facts_by_type.get("EVENTS_PER_SEC_METRICS") or "")
        cfg_paths = " ".join(_vals("config.object_path") + _vals("telemetry.objectpath")).lower()
        cfg_attrs = " ".join(_vals("config.change_attribute") + _vals("telemetry.cfgattr")).lower()
        cfg_objs = " ".join(_vals("config.object_name") + _vals("telemetry.cfgobj")).lower()
        log_descs = " ".join(_vals("security.log_description")).lower()
        log_details = " ".join(_vals("telemetry.log_detail")).lower()
        ti_vals = _vals("threat_intel.indicator") + _vals("threat_intel.threat_name")
        ip_dir_val = facts_by_id.get("FACT-DIST-TRAFFIC-SCOPE") or facts_by_type.get("traffic_scope_distribution") or facts_by_type.get("IP_DIRECTIONALITY") or ""
        ip_dir = str(ip_dir_val).upper()

        # Archetype-specific mandatory evidence and material authorization determination
        mandatory_map: Dict[str, List[str]] = {
            "OPERATIONAL_MONITORING": ["security.event_type", "endpoint.hostname|endpoint.ip"],
            "WEB_FILTER_POLICY": ["network.source_ip", "webCategory|website_category|http.url|network.destination_domain", "security.action"],
            "AUTHENTICATION_SECURITY": ["security.event_type", "network.source_ip|user.name"],
            "FIREWALL_SECURITY": ["network.source_ip", "network.destination_ip", "security.action"],
            "NETWORK_RECONNAISSANCE": ["network.source_ip", "network.destination_port", "network.destination_ip"],
            "DNS_SECURITY": ["network.source_ip", "network.destination_ip", "network.destination_port"],
            "DATA_TRANSFER": ["network.source_ip", "network.destination_ip", "network.bytes_out"],
            "CONFIGURATION_MONITORING": ["user.name|endpoint.hostname", "config.object_path|config.object_name|security.event_type"],
            "ENDPOINT_SECURITY": ["endpoint.hostname|endpoint.ip", "process.name|file.name|security.event_type"],
            "IPS_IDS": ["network.source_ip", "network.destination_ip", "security.event_type"],
            "THREAT_INTELLIGENCE": ["network.source_ip|network.destination_ip", "security.event_type"],
            "GENERIC_UNKNOWN": ["security.event_type"],
        }
        mandatory_spec = mandatory_map.get(canon_arch, ["security.event_type"])
        mandatory_evidence: List[str] = []
        missing_material: List[str] = []
        missing_non_material: List[str] = []
        contradictory: List[str] = []

        web_cat_fact = facts_by_id.get("FACT-DIST-WEB-CATEGORIES") or facts_by_type.get("website_category_distribution")
        for req_group in mandatory_spec:
            opts = req_group.split("|")
            present = any(bool(by_field.get(o)) for o in opts)
            if not present and "webCategory" in opts and isinstance(web_cat_fact, dict) and bool(web_cat_fact):
                present = True
            mandatory_evidence.append(req_group)
            if not present:
                missing_material.append(f"MISSING_CORE_FIELD:{req_group}")

        # Helper booleans for generic telemetry self-sufficiency
        has_deny_action = bool(actions & {"deny", "denied", "drop", "dropped", "block", "blocked"}) or any(
            k in ("deny", "denied", "drop", "dropped", "block", "blocked") and v > 0
            for k, v in action_counts.items()
        )
        timeout_cnt = sum(v for k, v in action_counts.items() if "timeout" in k)
        server_rst_cnt = sum(v for k, v in action_counts.items() if "server-rst" in k or "server_rst" in k)
        teardown_cnt = timeout_cnt + server_rst_cnt
        total_act_cnt = sum(action_counts.values())
        teardown_pct = round((100.0 * teardown_cnt) / max(1, total_act_cnt), 2) if total_act_cnt > 0 else 0.0
        non_timeout_deny = sum(v for k, v in action_counts.items() if k in ("deny", "denied", "drop", "dropped", "block", "blocked"))

        is_info_op = (
            canon_arch == "OPERATIONAL_MONITORING"
            and (bool(sev_cats & {"phl_info"}) or any("phl_info" in s for s in _vals("telemetry.event_severity")))
            and not any(err in log_details for err in ("crash", "stopped", "down", "offline", "fatal"))
        )
        is_log_stoppage_rule = (
            canon_arch == "OPERATIONAL_MONITORING"
            and not is_info_op
            and any(tok in rid_l for tok in ("no_logs_from_device", "no_logs_via_ao", "agent_down", "collector_down"))
        )
        has_active_eps = (
            canon_arch == "OPERATIONAL_MONITORING"
            and not is_log_stoppage_rule
            and (bool(eps_vals) or ("avg=" in eps_str.lower() and "avg=0.0" not in eps_str.lower()))
        )
        dst_port_counts: Dict[int, int] = {}
        for pk, pv_cnt in (dist_ports_val.items() if isinstance(dist_ports_val, dict) else []):
            p_int = _parse_int(pk)
            c_int = _parse_int(pv_cnt)
            if p_int is not None and c_int is not None:
                dst_port_counts[p_int] = c_int
        svc_counts: Dict[str, int] = {}
        if isinstance(svc_fact, dict):
            for sk, sv_cnt in svc_fact.items():
                c_int = _parse_int(sv_cnt)
                if sk and c_int is not None:
                    svc_counts[str(sk).strip().lower()] = c_int

        _RESTRICTED_PORTS = frozenset({21, 22, 23, 25, 110, 111, 135, 137, 139, 143, 445, 1433, 3306, 3389, 5900})
        _WEB_SVC_TOKENS = ("browsing", "browser", "https", "http", "ssl", "tls", "web", "dns")
        total_port_obs = sum(dst_port_counts.values())
        web_port_obs = sum(c for p, c in dst_port_counts.items() if p in (80, 443, 53, 8080, 8443))
        web_port_pct = (web_port_obs / max(1, total_port_obs)) if total_port_obs > 0 else (1.0 if dst_ports and dst_ports.issubset({80, 443, 53, 8080, 8443}) else 0.0)
        total_svc_obs = sum(svc_counts.values())
        web_svc_obs = sum(c for s, c in svc_counts.items() if any(tok in s for tok in _WEB_SVC_TOKENS))
        web_svc_present = (
            (total_svc_obs > 0 and (web_svc_obs / total_svc_obs) >= 0.90)
            or (total_svc_obs == 0 and any(any(tok in s for tok in _WEB_SVC_TOKENS) for s in services))
        )

        is_browsing_fp = (
            canon_arch == "NETWORK_RECONNAISSANCE"
            and web_svc_present
            and bool(dst_ports)
            and not (dst_ports & _RESTRICTED_PORTS)
            and web_port_pct >= 0.90
            and non_timeout_deny == 0
            and total_in >= 1024
            and (total_in > total_out or (443 in dst_ports and total_out >= 1024))
            and (total_act_cnt == 0 or (teardown_cnt / max(1, total_act_cnt)) <= 0.20)
        )

        def _is_private_or_public_dns_ip(ip_s: str) -> bool:
            if ip_s in _PUBLIC_RECURSIVE_DNS_IPS:
                return True
            try:
                import ipaddress as _ipaddr
                return bool(_ipaddr.ip_address(ip_s.strip()).is_private)
            except ValueError:
                return False

        is_public_dns_only = (
            canon_arch == "DNS_SECURITY"
            and 53 in dst_ports
            and bool(dst_ips)
            and all(_is_private_or_public_dns_ip(ip) for ip in dst_ips)
            and not ti_vals
        )
        is_internal_denied_fw = (
            canon_arch == "FIREWALL_SECURITY"
            and "INTERNAL_TO_INTERNAL" in ip_dir
            and "EXTERNAL" not in ip_dir
            and has_deny_action
            and total_out == 0
            and total_in == 0
        )
        dist_sum_pkg = (
            (getattr(getattr(intel_package, "correlation_execution", None), "deterministic_summary", None) or {}).get("multi_event_distribution_summary")
            or {}
        )
        from app.services.verdict_semantics_engine import resolve_candidate_profile_flags
        is_ais42f = resolve_candidate_profile_flags(candidate_profile)["is_ais42f"]
        perimeter_probe_profile = str(dist_sum_pkg.get("perimeter_probe_profile") or "STANDARD")
        is_foreign_perimeter_probe = (
            canon_arch == "FIREWALL_SECURITY"
            and perimeter_probe_profile == "FOREIGN_MULTI_PORT_DENIED_PROBE"
        )
        is_domestic_infra_noise = (
            canon_arch == "FIREWALL_SECURITY"
            and perimeter_probe_profile == "DOMESTIC_INFRA_DENIED_NOISE"
            and (not is_ais42f or ("EXTERNAL" not in ip_dir and "INTERNAL_TO_INTERNAL" in ip_dir))
        )
        effective_probe_profile = (
            "STANDARD_EXTERNAL_DENIED"
            if (is_ais42f and perimeter_probe_profile == "DOMESTIC_INFRA_DENIED_NOISE" and not is_domestic_infra_noise)
            else perimeter_probe_profile
        )
        is_bogon_unanswered = (
            canon_arch == "FIREWALL_SECURITY"
            and ("bogon" in rid_l or bool(dist_sum_pkg.get("bogon_destination_present")))
            and not ti_vals
            and (
                (total_in == 0 and (not has_deny_action or "timeout" in actions or "close" in actions or "deny" in actions or "INTERNAL_TO_INTERNAL" in ip_dir))
                or (bool(dst_ports) and dst_ports.issubset({53, 80, 443}) and web_svc_present)
            )
        )
        is_tunnel_vpn_mismatch = (
            canon_arch == "AUTHENTICATION_SECURITY"
            and "outside_country" in rid_l
            and (
                any(("ipsec-tunnel" in et or "tunnel-up" in et or "tunnel-down" in et) for et in event_types)
                or "ipsec connection status" in log_descs
                or "ipsec-tunnel" in log_descs
            )
            and not ti_vals
        )
        _cleartext_permitted = bool(
            actions & {"accept", "accepted", "allow", "allowed", "permit", "permitted", "pass", "passed"}
        ) or any("traffic-accept" in et or "permit" in et for et in event_types)
        _explicit_cleartext_auth = any(
            bool(r.get("grants_authorization") and r.get("in_scope", True))
            for r in ((org_context or {}).get("matched_records") or [])
            if isinstance(r, dict)
        )
        is_confirmed_cleartext_ftp_telnet = (
            canon_arch == "AUTHENTICATION_SECURITY"
            and "cleartext" in rid_l
            and bool(dst_ports & {21, 23})
            and not has_deny_action
            and (_cleartext_permitted or total_out > 0)
            and not _explicit_cleartext_auth
        )
        _hr_web_fact = facts_by_id.get("FACT-HIGH-RISK-WEB-CATEGORIES") or dist_sum_pkg.get("high_risk_web_categories") or {}
        _has_hr_web = bool(_hr_web_fact) if isinstance(_hr_web_fact, dict) else bool(str(_hr_web_fact or "").strip() not in ("", "{}", "None"))
        is_blocked_benign_web_filter = (
            canon_arch == "WEB_FILTER_POLICY"
            and non_timeout_deny > 0
            and total_in == 0
            and not _has_hr_web
            and not ti_vals
            and bool(web_cat_fact or by_field.get("webCategory") or by_field.get("website_category"))
        )
        has_security_ctrl_disable = (
            canon_arch == "CONFIGURATION_MONITORING"
            and (
                ("enable->disable" in cfg_attrs or "disable" in cfg_attrs or "delete" in " ".join(_vals("security.action")).lower())
                and any(tok in f"{cfg_paths} {cfg_objs}" for tok in ("external-resource", "firewall.policy", "system.admin", "log", "antivirus", "ips"))
            )
        )

        # Determine whether organizational activity authorization is genuinely material to the decision
        if canon_arch in ("WEB_FILTER_POLICY",):
            auth_material = False
        elif canon_arch == "OPERATIONAL_MONITORING":
            auth_material = is_log_stoppage_rule or not (is_info_op or has_active_eps)
        elif canon_arch == "AUTHENTICATION_SECURITY":
            auth_material = not (is_tunnel_vpn_mismatch or is_confirmed_cleartext_ftp_telnet)
        elif canon_arch == "FIREWALL_SECURITY":
            auth_material = not (is_internal_denied_fw or is_bogon_unanswered or is_foreign_perimeter_probe or is_domestic_infra_noise)
        elif canon_arch == "NETWORK_RECONNAISSANCE":
            auth_material = not is_browsing_fp
        elif canon_arch == "DNS_SECURITY":
            auth_material = not is_public_dns_only
        elif canon_arch in ("CONFIGURATION_MONITORING", "DATA_TRANSFER", "IPS_IDS"):
            auth_material = True
        else:
            auth_material = bool(getattr(contract, "requires_organizational_context", False))

        auth_state = OrganizationalContextService.classify_authorization_state(
            org_context,
            authorization_material=auth_material,
        )

        # Applicable org context types (keep concise, omit generic noise when auth is NOT_APPLICABLE)
        ctx = org_context or {}
        if auth_material:
            applicable_org = [
                f"{r.get('context_type')}:{r.get('context_value')} (grants_auth={r.get('grants_authorization')})"
                for r in (ctx.get("matched_records") or [])
                if isinstance(r, dict)
            ]
        else:
            applicable_org = []

        # Reclassify upstream unknowns into material vs non-material gaps
        for unk in raw_unknowns:
            unk_u = unk.upper()
            if "HISTORICAL_RULE_VERSION_UNVERIFIED" in unk_u or "RULE_PROVENANCE" in unk_u:
                missing_non_material.append(f"{unk} (publication-only governance check)")
            elif "STATISTICAL_BASELINE" in unk_u or "BASELINE_UNAVAILABLE" in unk_u or "RULE_CANNOT_BE_REPRODUCED" in unk_u:
                if is_info_op or has_active_eps or is_internal_denied_fw or is_public_dns_only or is_bogon_unanswered or is_foreign_perimeter_probe or is_domestic_infra_noise:
                    missing_non_material.append(f"{unk} (telemetry facts independently sufficient)")
                else:
                    missing_non_material.append(f"{unk} (historical baseline unavailable; rely on observed flow behavior)")
            elif any(tok in unk_u for tok in ("SAMPLE_CAPPED", "POPULATION_INCOMPLETE", "100_EVENT", "PARTIAL_SAMPLE", "EVENT_CAP")):
                if is_browsing_fp or is_internal_denied_fw or canon_arch in ("ENDPOINT_SECURITY", "WEB_FILTER_POLICY"):
                    missing_non_material.append(f"{unk} (observed event sample pattern unambiguous)")
                else:
                    missing_non_material.append(unk)
            elif "UNRESOLVED_DEPENDENCY" in unk_u or "GROUP@" in unk_u:
                if (
                    is_info_op or has_active_eps or is_internal_denied_fw or is_public_dns_only
                    or is_bogon_unanswered or is_foreign_perimeter_probe or is_domestic_infra_noise
                    or is_tunnel_vpn_mismatch or is_browsing_fp or canon_arch == "WEB_FILTER_POLICY"
                ):
                    missing_non_material.append(f"{unk} (behavioral telemetry independently sufficient)")
                else:
                    missing_non_material.append(unk)
            elif "ORG_CONTEXT" in unk_u or "AUTHORIZATION" in unk_u:
                if auth_material and auth_state == "UNKNOWN":
                    missing_material.append(unk)
                else:
                    missing_non_material.append(f"{unk} (authorization non-blocking for this incident)")
            else:
                missing_non_material.append(unk)

        # Auth-gated missing material context checks
        if auth_material and auth_state == "UNKNOWN":
            if canon_arch == "DNS_SECURITY":
                missing_material.append("AUTHORIZATION_GAP: Missing AUTHORIZED_DNS_SERVER verification for non-public/multi-target DNS destination queries.")
            elif canon_arch == "NETWORK_RECONNAISSANCE":
                missing_material.append("AUTHORIZATION_GAP: Missing AUTHORIZED_SCANNER / SECURITY_ASSESSMENT_SYSTEM record for non-browsing multi-port probing.")
            elif canon_arch == "DATA_TRANSFER":
                missing_material.append("AUTHORIZATION_GAP: Missing AUTHORIZED_DATA_TRANSFER / APPROVED_EXTERNAL_DESTINATION verification or external threat intel.")
            elif canon_arch == "CONFIGURATION_MONITORING" and not has_security_ctrl_disable:
                missing_material.append("AUTHORIZATION_GAP: Missing APPROVED_CONFIG_CHANGE / MAINTENANCE_WINDOW verification for non-control modification.")

        # Internal telemetry contradictions (from evaluate_incident_sufficiency logic;
        # exclude multi-session DATA_TRANSFER windows where small keepalive flows coexist with large transfers)
        if len(bytes_out_vals) > 1 and not is_tunnel_vpn_mismatch and canon_arch != "DATA_TRANSFER":
            max_b, min_b = max(bytes_out_vals), min(bytes_out_vals)
            if max_b > 100_000_000 and min_b < 100_000 and (max_b / max(1, min_b)) > 1000:
                contradictory.append(f"Divergent outbound byte counts across events (min={min_b}, max={max_b}).")

        # Determine final Pre-LLM Sufficiency State
        if contradictory:
            state = PreLLMEvidenceSufficiencyState.CONTRADICTORY
            supports_def = False
            uncert_blocks = True
            gap_summary = f"Contradictory telemetry detected: {'; '.join(contradictory)}"
        elif any(m.startswith("MISSING_CORE_FIELD:") for m in missing_material):
            state = PreLLMEvidenceSufficiencyState.INSUFFICIENT
            supports_def = False
            uncert_blocks = True
            gap_summary = f"Missing mandatory core telemetry: {', '.join(missing_material)}"
        elif missing_material and not has_security_ctrl_disable:
            if canon_arch == "DATA_TRANSFER" and not ti_vals and auth_state == "UNKNOWN":
                state = PreLLMEvidenceSufficiencyState.INSUFFICIENT
                supports_def = False
                uncert_blocks = True
                gap_summary = f"Cannot distinguish authorized external data transfer from exfiltration without approval or threat intel ({'; '.join(missing_material)})."
            elif canon_arch in ("DNS_SECURITY", "NETWORK_RECONNAISSANCE") and auth_state == "UNKNOWN":
                state = PreLLMEvidenceSufficiencyState.INSUFFICIENT
                supports_def = False
                uncert_blocks = True
                gap_summary = "; ".join(missing_material)
            else:
                state = PreLLMEvidenceSufficiencyState.PARTIALLY_SUFFICIENT
                supports_def = True
                uncert_blocks = False
                gap_summary = f"Core telemetry supports provisional assessment; contextual gap: {'; '.join(missing_material)}"
        elif missing_non_material:
            state = PreLLMEvidenceSufficiencyState.SUFFICIENT
            supports_def = True
            uncert_blocks = False
            gap_summary = (
                "Mandatory telemetry is sufficient for analytical evaluation; non-material gaps "
                f"({len(missing_non_material)}) do not prevent classification."
            )
        else:
            state = PreLLMEvidenceSufficiencyState.SUFFICIENT
            supports_def = True
            uncert_blocks = False
            gap_summary = "All mandatory telemetry and applicable context checks satisfied."

        return PreLLMEvidenceSufficiencyResult(
            sufficiency_state=state,
            archetype=canon_arch,
            available_evidence=available_evidence,
            mandatory_evidence=mandatory_evidence,
            missing_material_evidence=missing_material,
            missing_non_material_evidence=missing_non_material,
            contradictory_evidence=contradictory,
            applicable_organizational_context=applicable_org,
            authorization_relevant=auth_material,
            authorization_state=auth_state,
            supports_definitive_verdict=supports_def,
            uncertainty_prevents_classification=uncert_blocks,
            evidence_gap_summary=gap_summary,
            signals={
                "is_info_op": is_info_op,
                "is_log_stoppage_rule": is_log_stoppage_rule,
                "has_active_eps": has_active_eps,
                "is_browsing_fp": is_browsing_fp,
                "is_public_dns_only": is_public_dns_only,
                "is_internal_denied_fw": is_internal_denied_fw,
                "is_foreign_perimeter_probe": is_foreign_perimeter_probe,
                "is_domestic_infra_noise": is_domestic_infra_noise,
                "perimeter_probe_profile": effective_probe_profile,
                "is_bogon_unanswered": is_bogon_unanswered,
                "is_tunnel_vpn_mismatch": is_tunnel_vpn_mismatch,
                "is_confirmed_cleartext_ftp_telnet": is_confirmed_cleartext_ftp_telnet,
                "is_blocked_benign_web_filter": is_blocked_benign_web_filter,
                "has_security_ctrl_disable": has_security_ctrl_disable,
                "total_out_bytes": total_out,
                "total_in_bytes": total_in,
                "bytes_in_out_ratio": round(total_in / max(1, total_out), 2),
                "denied_flow_count": non_timeout_deny,
                "transient_teardown_count": teardown_cnt,
                "transient_teardown_pct": teardown_pct,
                "services": sorted(services),
                "dst_ports": sorted(dst_ports),
                "dst_ips_count": len(dst_ips),
            },
        )

    @classmethod
    def evaluate_sufficiency(
        cls,
        incident_telemetry: Optional[Dict[str, Any]] = None,
        incident_payload: Optional[Dict[str, Any]] = None,
        contract: Optional[RuleEvidenceContract] = None,
        archetype: Optional[Any] = None,
        archetype_id: Optional[str] = None,
        **kwargs
    ) -> EvidenceSufficiencyAssessmentResult:
        payload = incident_telemetry or incident_payload or {}
        arch = archetype_id or (archetype.value if hasattr(archetype, "value") else str(archetype or ""))
        return cls.evaluate_incident_sufficiency(
            incident_payload=payload,
            contract=contract,
            archetype_id=arch,
            **kwargs
        )
