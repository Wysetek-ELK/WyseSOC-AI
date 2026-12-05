"""
FSI 1.0 — Consolidated Secure FortiSIEM XML Importer, Canonicalizer,
Immutable Versioning Engine, and External Dependency Registry Manager.

Reused by FortiSIEMService (import_authoritative_rule_bundle,
import_authoritative_rule_definition, _parse_xml_rule) to guarantee a single
authoritative XML parsing and persistence pipeline.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
import xml.etree.ElementTree as StdET
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.rule import Rule
from app.models.rule_versioning import (
    RuleDependency,
    RuleImportBatch,
    RuleImportStaging,
    RuleVersion,
)
from app.services.audit_service import AuditService
from app.services.deterministic_rule_engine import (
    RuleExpressionParser,
    classify_dependency_identifier,
    classify_rule_support,
    extract_rule_dependencies,
)
from app.utils.datetime_utils import utc_now

try:
    from defusedxml import ElementTree as DefusedET
    from defusedxml.common import DefusedXmlException
except ImportError:  # pragma: no cover - fallback if defusedxml unavailable
    DefusedET = None  # type: ignore[assignment]
    DefusedXmlException = Exception  # type: ignore[assignment, misc]

logger = logging.getLogger("ai_verdict.fortisiem_xml_importer")

PARSER_VERSION = "fsi1.0.0"
SUPPORTED_ROOT_TAGS = frozenset({"rules", "datarequest", "rule"})
_ALLOWED_ENCODINGS = ("utf-8-sig", "utf-8", "utf-16", "iso-8859-1", "ascii")
_UNSAFE_XML_DECL_RE = re.compile(
    r"<!\s*(?:DOCTYPE|ENTITY|ELEMENT|ATTLIST|NOTATION)\b",
    re.IGNORECASE,
)


def _normalize_ws(text: Optional[str]) -> str:
    """Normalizes surrounding whitespace while preserving operator order and string literals."""
    if not text:
        return ""
    lines = [ln.strip() for ln in str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return "\n".join(ln for ln in lines if ln != "").strip()


def _map_fortisiem_severity(raw_sev: Optional[str]) -> str:
    s = str(raw_sev or "MEDIUM").strip().upper()
    if s.isdigit():
        num = int(s)
        if num >= 9:
            return "CRITICAL"
        if num >= 7:
            return "HIGH"
        if num >= 4:
            return "MEDIUM"
        return "LOW"
    if "CRIT" in s:
        return "CRITICAL"
    if "HIGH" in s:
        return "HIGH"
    if "LOW" in s or "INFO" in s:
        return "LOW"
    return "MEDIUM"


def decode_and_validate_xml(
    payload: bytes | str,
    *,
    max_bytes: Optional[int] = None,
    max_elements: Optional[int] = None,
    max_depth: Optional[int] = None,
) -> Tuple[str, str]:
    """
    Safely decodes and validates XML payload against XXE, DTD, entity expansion,
    null bytes, unsupported encodings, oversized inputs, excessive nesting,
    excessive element counts, and unsupported document roots.
    Returns (decoded_xml_str, sha256_hex).
    """
    limit_bytes = max_bytes if max_bytes is not None else int(getattr(settings, "XML_IMPORT_MAX_BYTES", 10_485_760))
    limit_elems = max_elements if max_elements is not None else int(getattr(settings, "XML_IMPORT_MAX_ELEMENTS", 100_000))
    limit_depth = max_depth if max_depth is not None else int(getattr(settings, "XML_IMPORT_MAX_DEPTH", 32))

    if isinstance(payload, bytes):
        if len(payload) == 0:
            raise ValueError("Empty XML payload provided.")
        if len(payload) > limit_bytes:
            raise ValueError(f"XML payload exceeds maximum allowed size of {limit_bytes} bytes.")
        if b"\x00" in payload and not payload.startswith((b"\xff\xfe", b"\xfe\xff")):
            raise ValueError("Unsafe XML payload: null byte detected.")
        # Check declared encoding if present
        head = payload[:256].decode("ascii", errors="ignore")
        enc_m = re.search(r'encoding=["\']([^"\']+)["\']', head, re.IGNORECASE)
        if enc_m:
            decl_enc = enc_m.group(1).strip().lower()
            if decl_enc not in ("utf-8", "utf8", "utf-16", "utf16", "iso-8859-1", "latin-1", "latin1", "us-ascii", "ascii"):
                raise ValueError(f"Unsupported XML encoding '{decl_enc}'.")
        decoded = None
        for enc in _ALLOWED_ENCODINGS:
            try:
                decoded = payload.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if decoded is None:
            raise ValueError("Unable to safely decode XML payload using supported character encodings.")
        sha256_hex = hashlib.sha256(payload).hexdigest()
        raw_xml = decoded.strip()
    else:
        raw_str = str(payload or "")
        raw_xml = raw_str.strip()
        if not raw_xml:
            raise ValueError("Empty XML payload provided.")
        if "\x00" in raw_xml:
            raise ValueError("Unsafe XML payload: null byte detected.")
        if len(raw_xml.encode("utf-8", errors="ignore")) > limit_bytes:
            raise ValueError(f"XML payload exceeds maximum allowed size of {limit_bytes} bytes.")
        enc_m = re.search(r'encoding=["\']([^"\']+)["\']', raw_xml[:256], re.IGNORECASE)
        if enc_m:
            decl_enc = enc_m.group(1).strip().lower()
            if decl_enc not in ("utf-8", "utf8", "utf-16", "utf16", "iso-8859-1", "latin-1", "latin1", "us-ascii", "ascii"):
                raise ValueError(f"Unsupported XML encoding '{decl_enc}'.")
        sha256_hex = hashlib.sha256(raw_xml.encode("utf-8")).hexdigest()

    if _UNSAFE_XML_DECL_RE.search(raw_xml):
        raise ValueError("Unsafe XML payload: DTD/ENTITY declarations are strictly prohibited.")

    if DefusedET is not None:
        try:
            root = DefusedET.fromstring(
                raw_xml.encode("utf-8"),
                forbid_dtd=True,
                forbid_entities=True,
                forbid_external=True,
            )
        except DefusedXmlException as exc:
            raise ValueError(f"Unsafe XML rejected by hardened parser: {exc}") from exc
        except StdET.ParseError as exc:
            raise ValueError(f"Malformed XML: {exc}") from exc
    else:  # pragma: no cover
        try:
            root = StdET.fromstring(raw_xml)
        except StdET.ParseError as exc:
            raise ValueError(f"Malformed XML: {exc}") from exc

    root_tag_l = root.tag.split("}")[-1].lower()
    if root_tag_l not in SUPPORTED_ROOT_TAGS:
        raise ValueError(
            f"Unsupported XML root element '<{root.tag}>'. Expected <rules>, <DataRequest>, or <Rule>."
        )

    # Iterative element count & nesting depth enforcement (DoS guard)
    stack: List[Tuple[Any, int]] = [(root, 1)]
    elem_count = 0
    while stack:
        node, depth = stack.pop()
        elem_count += 1
        if elem_count > limit_elems:
            raise ValueError(f"XML payload exceeds maximum allowed element count ({limit_elems}).")
        if depth > limit_depth:
            raise ValueError(f"XML payload exceeds maximum allowed nesting depth ({limit_depth}).")
        for child in node:
            stack.append((child, depth + 1))

    return raw_xml, sha256_hex


def extract_rule_elements(raw_xml: str) -> List[Tuple[str, StdET.Element]]:
    """
    Extracts individual rule XML elements (<DataRequest> or <Rule>/<rule>)
    from a validated single-rule or multi-rule bundle without descending into <ClearCondition>.
    """
    if DefusedET is not None:
        root = DefusedET.fromstring(
            raw_xml.encode("utf-8"),
            forbid_dtd=True,
            forbid_entities=True,
            forbid_external=True,
        )
    else:  # pragma: no cover
        root = StdET.fromstring(raw_xml)

    root_tag_l = root.tag.split("}")[-1].lower()
    elems: List[StdET.Element] = []
    if root_tag_l in ("datarequest", "rule"):
        elems = [root]
    elif root_tag_l == "rules":
        # Prefer direct children to avoid picking up nested tags; fallback one level if wrapped
        for ch in list(root):
            ch_l = ch.tag.split("}")[-1].lower()
            if ch_l in ("datarequest", "rule"):
                elems.append(ch)
        if not elems:
            elems = root.findall(".//DataRequest") or root.findall(".//Rule") or root.findall(".//rule")

    if not elems:
        raise ValueError("No <DataRequest> or <Rule> definitions found in XML document.")

    results: List[Tuple[str, StdET.Element]] = []
    for elem in elems:
        elem_xml = StdET.tostring(elem, encoding="unicode")
        results.append((elem_xml, elem))
    return results


def parse_rule_element(
    elem_xml: str,
    elem: Optional[StdET.Element] = None,
    *,
    fallback_id: str = "",
    fallback_name: str = "",
    resolved_dependencies: Optional[Dict[str, List[str]]] = None,
) -> Dict[str, Any]:
    """
    Parses a single validated <DataRequest> or <Rule> element into full structured
    provenance, separated trigger vs clear conditions, MITRE mappings, dependencies,
    canonical definition hash, and AST parse status.
    """
    if elem is None:
        _, _ = decode_and_validate_xml(elem_xml)
        elem = DefusedET.fromstring(elem_xml.encode("utf-8"), forbid_dtd=True, forbid_entities=True, forbid_external=True) if DefusedET else StdET.fromstring(elem_xml)

    inc_def = elem.find("IncidentDef")
    inc_attrs = dict(inc_def.attrib) if inc_def is not None else {}

    # Rule identity: IncidentDef.eventType is the principal mapping key
    event_type = (
        inc_attrs.get("eventType")
        or elem.findtext("eventType")
        or elem.findtext("ruleId")
        or elem.findtext("id")
        or elem.attrib.get("id")
        or fallback_id
        or ""
    ).strip()
    native_rule_id = (
        elem.attrib.get("ruleId")
        or elem.attrib.get("id")
        or elem.findtext("ruleId")
        or elem.findtext("id")
    )
    if native_rule_id:
        native_rule_id = native_rule_id.strip()

    name = (
        elem.findtext("Name")
        or elem.findtext("name")
        or elem.findtext("ruleName")
        or elem.attrib.get("name")
        or fallback_name
        or event_type
    ).strip()

    desc = (
        elem.findtext("Description")
        or elem.findtext("description")
        or elem.findtext("ruleDescription")
        or ""
    ).strip()

    remediation = (elem.findtext("Remediation") or elem.findtext("remediation") or "").strip()
    incident_title = (elem.findtext("IncidentTitle") or "").strip()
    data_source = (elem.findtext("DataSource") or elem.findtext("dataSource") or "FortiSIEM").strip()
    detection_tech = (elem.findtext("DetectionTechnology") or elem.findtext("subCategory") or "Correlation").strip()
    mode = (elem.attrib.get("mode") or elem.findtext("EvaluationMode") or "Streaming").strip()
    function_category = (
        elem.attrib.get("functionCategory")
        or elem.findtext("category")
        or elem.findtext("phIncidentCategory")
        or "Security"
    ).strip()
    tags_raw = (elem.findtext("Tag") or "").strip()
    tags = [t.strip() for t in tags_raw.split(",") if t.strip()]

    raw_sev = (
        inc_attrs.get("severity")
        or elem.findtext("Severity")
        or elem.findtext("severity")
        or elem.findtext("eventSeverityCat")
        or "MEDIUM"
    )
    severity = _map_fortisiem_severity(raw_sev)

    # MITRE ATT&CK attributes on <DataRequest> or child tags
    tactic = (elem.attrib.get("tactic") or elem.findtext("attackTactic") or elem.findtext("mitreTactic") or "").strip()
    technique = (elem.attrib.get("technique") or elem.findtext("attackTechnique") or elem.findtext("mitreTechnique") or "").strip()
    technique_name = (elem.attrib.get("techniqueName") or "").strip()
    mitre_mappings = {
        "tactics": [t.strip() for t in tactic.split(",") if t.strip()] if tactic else [],
        "techniques": [t.strip() for t in technique.split(",") if t.strip()] if technique else [],
        "technique_name": technique_name or None,
    }

    # TriggerEventDisplay
    trig_attr_text = (elem.findtext("TriggerEventDisplay/AttrList") or "").strip()
    triggered_attrs = [a.strip() for a in trig_attr_text.split(",") if a.strip()]

    # IncidentDef ArgList
    arg_list_text = _normalize_ws(inc_def.findtext("ArgList") if inc_def is not None else "")

    # Direct Trigger PatternClause ONLY (NEVER descend into ClearCondition/PatternClause!)
    pattern_clause = elem.find("PatternClause")
    cond_elem = elem.find("condition")

    correlation_window_seconds: Optional[int] = None
    subpatterns_list: List[Dict[str, Any]] = []
    correlation_operators: List[Dict[str, Any]] = []
    global_constr: Optional[str] = None
    mandatory_filters: List[Dict[str, Any]] = []
    agg_conditions: List[Dict[str, Any]] = []
    grouping_attrs: List[str] = []

    if pattern_clause is not None:
        win_raw = (pattern_clause.attrib.get("window") or pattern_clause.findtext("Window") or "").strip()
        if win_raw.isdigit():
            correlation_window_seconds = int(win_raw)
        global_constr = _normalize_ws(pattern_clause.findtext("GlobalConstr")) or None
        for op_el in pattern_clause.findall("Operator"):
            correlation_operators.append({
                "rank": op_el.attrib.get("rank"),
                "type": (op_el.attrib.get("type") or op_el.text or "").strip(),
            })

        for sp in pattern_clause.findall("SubPattern"):
            sp_id = sp.attrib.get("id")
            sp_name = (sp.attrib.get("name") or "").strip()
            sc = _normalize_ws(sp.findtext("SingleEvtConstr"))
            gc = _normalize_ws(sp.findtext("GroupEvtConstr"))
            gb = _normalize_ws(sp.findtext("GroupByAttr"))
            gb_list = [g.strip() for g in gb.split(",") if g.strip()] if gb else []
            for g in gb_list:
                if g not in grouping_attrs:
                    grouping_attrs.append(g)
            if sc:
                mandatory_filters.append({"subpattern": sp_name or sp_id or "default", "expression": sc})
            if gc:
                agg_conditions.append({"subpattern": sp_name or sp_id or "default", "expression": gc})
            subpatterns_list.append({
                "id": sp_id,
                "name": sp_name,
                "single_evt_constr": sc,
                "group_evt_constr": gc,
                "group_by_attr": gb_list,
            })

        # Construct readable, semantically faithful pattern_logic
        pat_lines: List[str] = []
        if len(subpatterns_list) == 1:
            sp0 = subpatterns_list[0]
            if sp0["single_evt_constr"]:
                pat_lines.append("IF\n" + sp0["single_evt_constr"])
            if sp0["group_evt_constr"]:
                pat_lines.append("WHERE\n" + sp0["group_evt_constr"])
            if grouping_attrs:
                pat_lines.append("GROUP BY\n" + ", ".join(grouping_attrs))
        elif len(subpatterns_list) > 1:
            # Preserve exact subpattern blocks, temporal/boolean operators, and GlobalConstr
            # NEVER collapse multi-subpattern FOLLOWED_BY / OR into AND!
            for idx_sp, sp_item in enumerate(subpatterns_list):
                label = sp_item["name"] or sp_item["id"] or f"SubPattern_{idx_sp + 1}"
                pat_lines.append(f"SubPattern {label}:")
                if sp_item["single_evt_constr"]:
                    pat_lines.append(f"  IF {sp_item['single_evt_constr']}")
                if sp_item["group_evt_constr"]:
                    pat_lines.append(f"  WHERE {sp_item['group_evt_constr']}")
                if sp_item["group_by_attr"]:
                    pat_lines.append(f"  GROUP BY {', '.join(sp_item['group_by_attr'])}")
                if idx_sp < len(correlation_operators):
                    pat_lines.append(f"OPERATOR {correlation_operators[idx_sp]['type']}")
            if global_constr:
                pat_lines.append(f"GlobalConstr: {global_constr}")

        if correlation_window_seconds is not None:
            pat_lines.append(f"Time window: {correlation_window_seconds}s")
        elif win_raw:
            pat_lines.append(f"Time window: {win_raw}")
        if not pat_lines and global_constr:
            pat_lines.append(f"GlobalConstr: {global_constr}")
        pattern_logic = "\n".join(pat_lines).strip()
    elif cond_elem is not None:
        win_raw = (cond_elem.findtext("window") or "").strip()
        if win_raw.isdigit():
            correlation_window_seconds = int(win_raw)
        gb_raw = (cond_elem.findtext("groupBy") or "").strip()
        if gb_raw:
            grouping_attrs = [g.strip() for g in gb_raw.split(",") if g.strip()]
        expr = _normalize_ws(cond_elem.findtext("expression") or cond_elem.text)
        parts = []
        if expr:
            mandatory_filters.append({"subpattern": "default", "expression": expr})
            parts.append(f"Expression: {expr}")
        if win_raw:
            parts.append(f"Window: {win_raw}s" if win_raw.isdigit() else f"Window: {win_raw}")
        if gb_raw:
            parts.append(f"GroupBy: {gb_raw}")
        pattern_logic = "\n".join(parts).strip()
    else:
        pattern_logic = _normalize_ws(elem.findtext("pattern") or elem.findtext("expression") or elem.findtext("condition"))

    # ClearCondition (strictly separated from trigger logic)
    clear_el = elem.find("ClearCondition")
    clear_conditions: Optional[Dict[str, Any]] = None
    if clear_el is not None:
        clear_pc = clear_el.find("PatternClause")
        clear_inc = clear_el.find("ClearIncidentDef")
        clear_conditions = {
            "method": clear_el.attrib.get("method"),
            "type": clear_el.attrib.get("type"),
            "quiet_period_seconds": int(clear_el.findtext("QuietPeriod")) if (clear_el.findtext("QuietPeriod") or "").strip().isdigit() else clear_el.findtext("QuietPeriod"),
            "clear_incident_name": clear_inc.attrib.get("name") if clear_inc is not None else None,
            "clear_arg_list": _normalize_ws(clear_inc.findtext("ArgList")) if clear_inc is not None else None,
            "clear_constraints": [
                {
                    "subpattern": csp.attrib.get("name") or csp.attrib.get("id"),
                    "single_evt_constr": _normalize_ws(csp.findtext("SingleEvtConstr")),
                    "group_evt_constr": _normalize_ws(csp.findtext("GroupEvtConstr")),
                    "clear_constr": _normalize_ws(csp.findtext("ClearConstr")),
                    "group_by_attr": _normalize_ws(csp.findtext("GroupByAttr")),
                }
                for csp in (clear_pc.findall("SubPattern") if clear_pc is not None else [])
            ],
        }

    # DynWatchLists (output actions, NOT trigger input dependencies)
    dyn_watchlists: List[Dict[str, str]] = []
    dwl_el = elem.find("DynWatchLists")
    if dwl_el is not None:
        for ddef in dwl_el.findall("DynWatchListDef"):
            wl_name = (ddef.findtext("WatchList") or "").strip()
            wl_attr = (ddef.attrib.get("attr") or "").strip()
            if wl_name:
                dyn_watchlists.append({"attr": wl_attr, "watchlist": wl_name})

    # Input Dependencies extracted strictly from trigger conditions
    trigger_dep_text = "\n".join(
        [m["expression"] for m in mandatory_filters]
        + [a["expression"] for a in agg_conditions]
        + ([global_constr] if global_constr else [])
    )
    input_dependencies = extract_rule_dependencies(trigger_dep_text)

    # Parse AST & classify execution eligibility
    ast = RuleExpressionParser.parse(
        rule_id=event_type,
        rule_text=pattern_logic,
        resolved_dependencies=resolved_dependencies,
    )
    ast_dict = RuleExpressionParser.to_ast_dict(ast)

    if not event_type or not pattern_logic:
        parse_status = "INVALID" if not event_type else "METADATA_ONLY"
        dep_status = "UNKNOWN"
        exec_eligibility = "METADATA_ONLY" if event_type else "NOT_ELIGIBLE"
    elif ast.unsupported_operators or (ast.parse_errors and not (ast.if_root or ast.where_aggs)):
        parse_status = "PARTIALLY_SUPPORTED" if (ast.if_root or ast.where_aggs) and ast.unsupported_operators else "UNSUPPORTED"
        dep_status = "UNRESOLVED_DEPENDENCIES" if ast.unresolved_dependencies else ("NONE_REQUIRED" if not input_dependencies else "RESOLVED")
        exec_eligibility = "BLOCKED_UNSUPPORTED_SYNTAX"
    elif ast.parse_errors:
        parse_status = "INVALID"
        dep_status = "UNRESOLVED_DEPENDENCIES" if ast.unresolved_dependencies else "NONE_REQUIRED"
        exec_eligibility = "NOT_ELIGIBLE"
    elif ast.unresolved_dependencies:
        parse_status = "DEPENDENCY_REQUIRED"
        dep_status = "UNRESOLVED_DEPENDENCIES"
        exec_eligibility = "BLOCKED_MISSING_DEPENDENCY"
    else:
        parse_status = "EXECUTABLE"
        dep_status = "RESOLVED" if input_dependencies else "NONE_REQUIRED"
        exec_eligibility = "ELIGIBLE"

    # Optional customer/org scope & SIEM rule metadata timestamps if present in XML
    xml_org_scope = (
        elem.findtext("customer")
        or elem.attrib.get("customer")
        or elem.attrib.get("organization")
        or ""
    ).strip()
    xml_effective_timestamp: Optional[datetime] = None
    for raw_ts_val in (
        elem.attrib.get("effectiveFrom"),
        elem.attrib.get("creationTime"),
        elem.attrib.get("lastModified"),
        elem.findtext("EffectiveFrom"),
        elem.findtext("CreationTime"),
        elem.findtext("creationTime"),
        elem.findtext("LastModified"),
        elem.findtext("lastModified"),
    ):
        cand_ts_str = str(raw_ts_val or "").strip()
        if not cand_ts_str:
            continue
        try:
            if cand_ts_str.isdigit():
                epoch_v = int(cand_ts_str)
                sec_v = epoch_v / 1000.0 if epoch_v > 10_000_000_000 else float(epoch_v)
                xml_effective_timestamp = datetime.fromtimestamp(sec_v, tz=timezone.utc).replace(tzinfo=None)
                break
            iso_v = cand_ts_str[:-1] + "+00:00" if cand_ts_str.endswith("Z") else cand_ts_str
            parsed_dt = datetime.fromisoformat(iso_v)
            xml_effective_timestamp = (
                parsed_dt.astimezone(timezone.utc).replace(tzinfo=None)
                if parsed_dt.tzinfo
                else parsed_dt
            )
            break
        except Exception:
            continue

    canonical_obj = {
        "event_type": event_type,
        "name": name,
        "description": _normalize_ws(desc),
        "remediation": _normalize_ws(remediation),
        "incident_title": _normalize_ws(incident_title),
        "severity": severity,
        "native_severity": str(raw_sev),
        "mode": mode,
        "function_category": function_category,
        "data_source": data_source,
        "detection_tech": detection_tech,
        "correlation_window_seconds": correlation_window_seconds,
        "subpatterns": subpatterns_list,
        "correlation_operators": correlation_operators,
        "global_constraints": global_constr,
        "arg_list": arg_list_text,
        "clear_conditions": clear_conditions,
        "dyn_watchlists": dyn_watchlists,
        "mitre_mappings": mitre_mappings,
        "triggered_attributes": triggered_attrs,
        "tags": tags,
        "incident_def_attrs": inc_attrs,
        "xml_org_scope": xml_org_scope,
    }
    canonical_sha256 = hashlib.sha256(
        json.dumps(canonical_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    raw_sha256 = hashlib.sha256(elem_xml.encode("utf-8")).hexdigest()

    active_flag = elem.attrib.get("active") or elem.findtext("Active") or elem.findtext("status") or "ACTIVE"

    return {
        "rule_id": event_type,
        "event_type": event_type,
        "native_rule_id": native_rule_id,
        "name": name,
        "description": desc or f"Detection rule '{name}' ({function_category} / {detection_tech}) imported from authoritative XML.",
        "remediation": remediation,
        "severity": severity,
        "category": function_category,
        "sub_category": detection_tech,
        "data_source": data_source,
        "evaluation_mode": mode,
        "pattern_logic": pattern_logic,
        "raw_rule_text": elem_xml,
        "raw_artifact_sha256": raw_sha256,
        "canonical_definition_sha256": canonical_sha256,
        "parsed_representation": canonical_obj,
        "executable_ast": ast_dict,
        "correlation_window_seconds": correlation_window_seconds,
        "mandatory_event_filters": mandatory_filters,
        "aggregation_conditions": agg_conditions,
        "grouping_attributes": grouping_attrs,
        "correlation_operators": correlation_operators,
        "global_constraints": global_constr,
        "clear_conditions": clear_conditions,
        "mitre_mappings": mitre_mappings,
        "input_dependencies": input_dependencies,
        "unresolved_dependencies": list(ast.unresolved_dependencies),
        "dyn_watchlist_outputs": dyn_watchlists,
        "parse_status": parse_status,
        "dependency_status": dep_status,
        "execution_eligibility": exec_eligibility,
        "xml_org_scope": xml_org_scope,
        "xml_effective_timestamp": xml_effective_timestamp,
        "metadata": {
            "source": "AUTHORITATIVE_XML_IMPORT",
            "definition_status": "VERIFIED" if pattern_logic else "INCOMPLETE",
            "rule_definition_hash": canonical_sha256,
            "raw_artifact_sha256": raw_sha256,
            "activation_status": str(active_flag),
            "category": function_category,
            "subCategory": detection_tech,
            "attackTactic": tactic or None,
            "attackTechnique": technique or None,
            "attackTechniqueName": technique_name or None,
            "triggered_attributes": triggered_attrs,
            "tags": tags,
            "mode": mode,
            "parse_status": parse_status,
            "dependency_status": dep_status,
            "execution_eligibility": exec_eligibility,
            "synced_at": utc_now().isoformat(),
        },
    }


def _scoped_rule_storage_id(event_type: str, siem_instance_id: str, organization_scope: str) -> str:
    if siem_instance_id == "default" and organization_scope == "GLOBAL":
        return event_type
    return f"{siem_instance_id}:{organization_scope}:{event_type}"[:128]


class FortiSIEMXmlImportService:
    """
    Consolidated authoritative FortiSIEM XML import, preview staging,
    immutable versioning, dependency registration, and version rollback service.
    """

    def __init__(self, db: AsyncSession):
        self.db = db

    async def _get_resolved_dependency_map(
        self,
        siem_instance_id: str,
        organization_scope: str,
    ) -> Dict[str, List[str]]:
        from app.services.dependency_resolution_service import load_tenant_dependency_resolution

        dep_res = await load_tenant_dependency_resolution(
            self.db,
            siem_instance_id=siem_instance_id,
            tenant_scope=organization_scope,
        )
        return dep_res.resolved_map

    async def _find_existing_rule(
        self,
        event_type: str,
        siem_instance_id: str,
        organization_scope: str,
    ) -> Optional[Rule]:
        # Match exact scope first; if GLOBAL scope, also match legacy default rules with same event_type/rule_id
        if organization_scope == "GLOBAL" and siem_instance_id == "default":
            q = select(Rule).where(
                Rule.siem_instance_id == "default",
                Rule.organization_scope == "GLOBAL",
                or_(Rule.event_type == event_type, Rule.rule_id == event_type),
            )
            r = (await self.db.execute(q)).scalars().first()
            if r:
                return r
        scoped_id = _scoped_rule_storage_id(event_type, siem_instance_id, organization_scope)
        q2 = select(Rule).where(
            or_(
                Rule.rule_id == scoped_id,
                (
                    (Rule.siem_instance_id == siem_instance_id)
                    & (Rule.organization_scope == organization_scope)
                    & (Rule.event_type == event_type)
                ),
            )
        )
        return (await self.db.execute(q2)).scalars().first()

    async def _analyze_xml_bundle(
        self,
        payload: bytes | str,
        *,
        siem_instance_id: str,
        organization_scope: str,
        fallback_rule_id: Optional[str] = None,
        max_bytes: Optional[int] = None,
        max_elements: Optional[int] = None,
    ) -> Dict[str, Any]:
        raw_xml, file_sha256 = decode_and_validate_xml(
            payload,
            max_bytes=max_bytes,
            max_elements=max_elements,
        )
        elem_pairs = extract_rule_elements(raw_xml)
        resolved_deps = await self._get_resolved_dependency_map(siem_instance_id, organization_scope)

        parsed_items: List[Dict[str, Any]] = []
        seen_by_event_type: Dict[str, List[Dict[str, Any]]] = {}

        for idx, (elem_xml, elem) in enumerate(elem_pairs, start=1):
            fb_id = fallback_rule_id if (fallback_rule_id and len(elem_pairs) == 1) else f"RULE_{idx}"
            try:
                parsed = parse_rule_element(
                    elem_xml,
                    elem,
                    fallback_id=fb_id,
                    fallback_name=fb_id if len(elem_pairs) == 1 and fallback_rule_id else f"Rule {idx}",
                    resolved_dependencies=resolved_deps,
                )
                parsed["_index"] = idx
                parsed["_valid"] = bool(parsed["event_type"])
                if not parsed["_valid"]:
                    parsed["_error"] = "Missing IncidentDef@eventType / rule identifier."
            except Exception as exc:
                parsed = {
                    "_index": idx,
                    "_valid": False,
                    "_error": str(exc),
                    "event_type": f"INVALID_{idx}",
                    "name": f"Invalid Rule {idx}",
                    "raw_rule_text": elem_xml,
                    "canonical_definition_sha256": "",
                    "parse_status": "INVALID",
                    "dependency_status": "UNKNOWN",
                    "input_dependencies": [],
                    "unresolved_dependencies": [],
                }
            parsed_items.append(parsed)
            if parsed["_valid"]:
                seen_by_event_type.setdefault(parsed["event_type"], []).append(parsed)

        # Detect intra-bundle duplicates vs conflicts
        conflict_event_types = set()
        for et, group in seen_by_event_type.items():
            hashes = {g["canonical_definition_sha256"] for g in group}
            if len(hashes) > 1:
                conflict_event_types.add(et)

        seen_dedup: set[Tuple[str, str]] = set()
        actions: List[Dict[str, Any]] = []
        counts = {
            "total_detected": len(parsed_items),
            "new": 0,
            "unchanged": 0,
            "updated": 0,
            "metadata_upgrades": 0,
            "invalid": 0,
            "unsupported": 0,
            "conflicts": 0,
            "dependency_warnings": 0,
            "deduplicated": 0,
        }

        for item in parsed_items:
            et = item["event_type"]
            if not item["_valid"]:
                counts["invalid"] += 1
                actions.append({"action": "INVALID", "parsed": item, "reason": item.get("_error", "Invalid XML")})
                continue

            if et in conflict_event_types:
                counts["conflicts"] += 1
                actions.append({
                    "action": "CONFLICT",
                    "parsed": item,
                    "reason": f"Conflicting definitions for '{et}' within the same XML upload.",
                })
                continue

            dedup_key = (et, item["canonical_definition_sha256"])
            if dedup_key in seen_dedup:
                counts["deduplicated"] += 1
                counts["unchanged"] += 1
                actions.append({
                    "action": "UNCHANGED",
                    "parsed": item,
                    "reason": f"Identical duplicate entry for '{et}' deduplicated within upload.",
                })
                continue
            seen_dedup.add(dedup_key)

            if item["parse_status"] in ("UNSUPPORTED", "PARTIALLY_SUPPORTED"):
                counts["unsupported"] += 1
            if item["unresolved_dependencies"]:
                counts["dependency_warnings"] += 1

            existing = await self._find_existing_rule(et, siem_instance_id, organization_scope)
            if not existing:
                counts["new"] += 1
                actions.append({"action": "NEW", "parsed": item, "existing_rule": None})
            else:
                # Check if existing is metadata-only / unversioned stub
                is_metadata_stub = (
                    existing.source_type in ("METADATA_ONLY", "AUTO_SYNCED_FROM_INCIDENT", "UNKNOWN")
                    or not (existing.pattern_logic or "").strip()
                    or (existing.parsed_metadata or {}).get("definition_status") == "INCOMPLETE"
                )
                # Fetch active version if any
                active_ver: Optional[RuleVersion] = None
                if existing.current_version_id:
                    active_ver = (
                        await self.db.execute(select(RuleVersion).where(RuleVersion.id == existing.current_version_id))
                    ).scalar_one_or_none()
                elif existing.current_version_number:
                    active_ver = (
                        await self.db.execute(
                            select(RuleVersion)
                            .where(RuleVersion.rule_db_id == existing.id, RuleVersion.is_active == True)
                            .order_by(desc(RuleVersion.version_number))
                        )
                    ).scalars().first()

                if active_ver and active_ver.canonical_definition_sha256 == item["canonical_definition_sha256"]:
                    counts["unchanged"] += 1
                    actions.append({
                        "action": "UNCHANGED",
                        "parsed": item,
                        "existing_rule": existing,
                        "active_version": active_ver,
                    })
                elif is_metadata_stub and not active_ver:
                    counts["metadata_upgrades"] += 1
                    actions.append({
                        "action": "METADATA_UPGRADE",
                        "parsed": item,
                        "existing_rule": existing,
                        "active_version": None,
                    })
                else:
                    counts["updated"] += 1
                    actions.append({
                        "action": "UPDATED",
                        "parsed": item,
                        "existing_rule": existing,
                        "active_version": active_ver,
                    })

        return {
            "raw_xml": raw_xml,
            "file_sha256": file_sha256,
            "counts": counts,
            "actions": actions,
        }

    async def preview_xml_files(
        self,
        files: List[Tuple[str, bytes | str]],
        *,
        siem_instance_id: str = "default",
        organization_scope: str = "GLOBAL",
        user_id: Optional[str] = None,
        username: str = "system",
    ) -> Dict[str, Any]:
        """
        Validates each uploaded XML file independently with defusedxml security ceilings,
        extracts rule elements, combines them into a canonical staged bundle, and returns
        the unified preview response (including deduplication and intra-batch conflict detection).
        """
        if not files:
            raise ValueError("At least one FortiSIEM XML file is required.")
        max_files = 50
        if len(files) > max_files:
            raise ValueError(f"Too many XML files uploaded ({len(files)} > max {max_files} per batch).")

        if len(files) == 1:
            fname, content = files[0]
            return await self.preview_xml_import(
                content,
                filename=fname or "upload.xml",
                siem_instance_id=siem_instance_id,
                organization_scope=organization_scope,
                user_id=user_id,
                username=username,
                files_count=1,
                filenames=[fname or "upload.xml"],
            )

        per_file_max = int(getattr(settings, "XML_IMPORT_MAX_BYTES", 10 * 1024 * 1024) or (10 * 1024 * 1024))
        total_max_bytes = max(per_file_max, 50 * 1024 * 1024)
        total_raw_bytes = 0
        all_rule_snippets: List[str] = []
        clean_filenames: List[str] = []

        for fname, content in files:
            safe_name = fname or "upload.xml"
            clean_filenames.append(safe_name)
            total_raw_bytes += len(content.encode("utf-8")) if isinstance(content, str) else len(content)
            if total_raw_bytes > total_max_bytes:
                raise ValueError(
                    f"Combined XML upload size ({total_raw_bytes} bytes) exceeds {total_max_bytes} byte limit."
                )
            try:
                raw_xml, _ = decode_and_validate_xml(content)
                elems = extract_rule_elements(raw_xml)
            except ValueError as exc:
                raise ValueError(f"{safe_name}: {exc}") from exc
            for elem_xml, _ in elems:
                all_rule_snippets.append(elem_xml)

        combined_xml = '<?xml version="1.0" encoding="utf-8"?>\n<rules>\n' + "\n".join(all_rule_snippets) + "\n</rules>"
        batch_label = f"{clean_filenames[0]} (+{len(clean_filenames) - 1} more)"[:256]
        combined_max_bytes = max(per_file_max, total_max_bytes + 1024 * 1024)
        per_file_elems = int(getattr(settings, "XML_IMPORT_MAX_ELEMENTS", 100_000) or 100_000)
        combined_max_elems = min(500_000, per_file_elems * len(files))

        return await self.preview_xml_import(
            combined_xml,
            filename=batch_label,
            siem_instance_id=siem_instance_id,
            organization_scope=organization_scope,
            user_id=user_id,
            username=username,
            max_bytes=combined_max_bytes,
            max_elements=combined_max_elems,
            files_count=len(clean_filenames),
            filenames=clean_filenames,
        )

    async def preview_xml_import(
        self,
        payload: bytes | str,
        *,
        filename: str = "upload.xml",
        siem_instance_id: str = "default",
        organization_scope: str = "GLOBAL",
        user_id: Optional[str] = None,
        username: str = "system",
        max_bytes: Optional[int] = None,
        max_elements: Optional[int] = None,
        files_count: int = 1,
        filenames: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Non-mutating preview: parses, validates, discovers dependencies, compares against
        existing repository rules, and stages an immutable payload with SHA-256 integrity
        for administrator confirmation.
        """
        analysis = await self._analyze_xml_bundle(
            payload,
            siem_instance_id=siem_instance_id,
            organization_scope=organization_scope,
            max_bytes=max_bytes,
            max_elements=max_elements,
        )
        preview_items = [
            {
                "event_type": act["parsed"]["event_type"],
                "name": act["parsed"]["name"],
                "action": act["action"],
                "severity": act["parsed"].get("severity"),
                "parse_status": act["parsed"].get("parse_status"),
                "dependency_status": act["parsed"].get("dependency_status"),
                "unresolved_dependencies": act["parsed"].get("unresolved_dependencies", []),
                "canonical_definition_sha256": act["parsed"].get("canonical_definition_sha256", ""),
                "reason": act.get("reason", ""),
            }
            for act in analysis["actions"]
        ]

        file_list = filenames or [filename]
        summary_json = {
            "filename": filename,
            "files_count": files_count,
            "filenames": file_list,
            "max_bytes": max_bytes,
            "max_elements": max_elements,
            "file_sha256": analysis["file_sha256"],
            "staged_raw_sha256": hashlib.sha256(analysis["raw_xml"].encode("utf-8")).hexdigest(),
            "siem_instance_id": siem_instance_id,
            "organization_scope": organization_scope,
            "counts": analysis["counts"],
            "items": preview_items,
        }
        staging = RuleImportStaging(
            created_by_user_id=user_id,
            created_by_username=username,
            siem_instance_id=siem_instance_id,
            organization_scope=organization_scope,
            filename=filename,
            file_sha256=analysis["file_sha256"],
            raw_xml_payload=analysis["raw_xml"],
            preview_summary_json=summary_json,
            status="STAGED",
            expires_at=utc_now() + timedelta(hours=2),
        )
        self.db.add(staging)
        await self.db.commit()
        await self.db.refresh(staging)

        return {
            "success": True,
            "preview_token": staging.id,
            "filename": filename,
            "files_count": files_count,
            "filenames": file_list,
            "file_sha256": analysis["file_sha256"],
            "siem_instance_id": siem_instance_id,
            "organization_scope": organization_scope,
            "counts": analysis["counts"],
            "items": preview_items,
            "expires_at": staging.expires_at.isoformat(),
        }

    async def confirm_staged_import(
        self,
        preview_token: str,
        *,
        expected_file_sha256: Optional[str] = None,
        organization_scope: Optional[str] = None,
        user_id: Optional[str] = None,
        username: str = "system",
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Commits a previously previewed immutable XML payload transactionally after
        verifying staging integrity and SHA-256 hash.
        """
        staging = (
            await self.db.execute(select(RuleImportStaging).where(RuleImportStaging.id == preview_token))
        ).scalar_one_or_none()
        if not staging:
            raise ValueError("Invalid or unknown preview_token.")
        if staging.status != "STAGED":
            raise ValueError(f"Preview token already processed (status={staging.status}).")
        if staging.expires_at < utc_now():
            staging.status = "EXPIRED"
            await self.db.commit()
            raise ValueError("Preview token has expired; please re-upload XML to preview.")
        if organization_scope and staging.organization_scope != organization_scope:
            raise ValueError("Organization scope mismatch against staged preview.")

        actual_sha = hashlib.sha256(staging.raw_xml_payload.encode("utf-8")).hexdigest()
        preview_expected = (staging.preview_summary_json or {}).get("staged_raw_sha256") or staging.file_sha256
        if actual_sha != preview_expected:
            raise ValueError("Staged XML payload integrity verification failed.")
        if expected_file_sha256 and expected_file_sha256 != staging.file_sha256:
            raise ValueError("Provided file_sha256 does not match staged preview payload.")

        staged_meta = staging.preview_summary_json or {}
        result = await self.commit_xml_bundle(
            staging.raw_xml_payload,
            filename=staging.filename,
            siem_instance_id=staging.siem_instance_id,
            organization_scope=staging.organization_scope,
            staged_payload_sha256=staging.file_sha256,
            max_bytes=staged_meta.get("max_bytes"),
            max_elements=staged_meta.get("max_elements"),
            user_id=user_id,
            username=username,
            ip_address=ip_address,
        )
        result["files_count"] = staged_meta.get("files_count", 1)
        result["filenames"] = staged_meta.get("filenames", [staging.filename])
        staging.status = "CONFIRMED"
        await self.db.commit()
        return result

    async def commit_xml_bundle(
        self,
        payload: bytes | str,
        *,
        filename: str = "upload.xml",
        siem_instance_id: str = "default",
        organization_scope: str = "GLOBAL",
        staged_payload_sha256: Optional[str] = None,
        fallback_rule_id: Optional[str] = None,
        max_bytes: Optional[int] = None,
        max_elements: Optional[int] = None,
        user_id: Optional[str] = None,
        username: str = "system",
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Parses, validates, persists rules, creates immutable RuleVersion records,
        upserts external dependencies, reconciles incident mappings, and logs audit records
        inside an atomic transaction with concurrency protection.
        """
        from app.services.distributed_lock import DistributedLockManager

        # Validate XML before acquiring locks or accessing DB (supports unit tests with db=None)
        decode_and_validate_xml(payload, max_bytes=max_bytes, max_elements=max_elements)

        lock_key = f"fsi:xml_import:{siem_instance_id}:{organization_scope}"
        async with DistributedLockManager.acquire(self.db, lock_key, ttl_seconds=120):
          try:
            analysis = await self._analyze_xml_bundle(
                payload,
                siem_instance_id=siem_instance_id,
                organization_scope=organization_scope,
                fallback_rule_id=fallback_rule_id,
                max_bytes=max_bytes,
                max_elements=max_elements,
            )
            counts = analysis["counts"]
            now = utc_now()
            batch_code = f"XML-{now.strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6].upper()}"

            batch = RuleImportBatch(
                batch_code=batch_code,
                filename=filename,
                file_sha256=analysis["file_sha256"],
                staged_payload_sha256=staged_payload_sha256,
                siem_instance_id=siem_instance_id,
                organization_scope=organization_scope,
                upload_timestamp=now,
                committed_at=now,
                imported_by_user_id=user_id,
                imported_by_username=username,
                total_detected=counts["total_detected"],
                new_count=counts["new"],
                unchanged_count=counts["unchanged"],
                updated_count=counts["updated"],
                metadata_upgrade_count=counts["metadata_upgrades"],
                invalid_count=counts["invalid"],
                unsupported_count=counts["unsupported"],
                conflict_count=counts["conflicts"],
                dependency_warning_count=counts["dependency_warnings"],
                import_status="COMMITTED",
                summary_json={},
            )
            self.db.add(batch)
            await self.db.flush()

            imported_results: List[Dict[str, Any]] = []
            errors: List[str] = []
            dep_registry_updates: Dict[str, Dict[str, Any]] = {}
            touched_rule_ids: List[str] = []
            versions_created = 0

            for act in analysis["actions"]:
                action = act["action"]
                parsed = act["parsed"]
                et = parsed["event_type"]

                if action in ("INVALID", "CONFLICT"):
                    errors.append(f"{et}: {act.get('reason')}")
                    imported_results.append({
                        "rule_identifier": et,
                        "name": parsed.get("name"),
                        "action": action,
                        "reason": act.get("reason"),
                    })
                    continue

                # Track external dependencies & dynamic watchlist outputs for registry upsert
                for dep in parsed.get("input_dependencies", []):
                    d_id = dep["identifier"]
                    entry = dep_registry_updates.setdefault(
                        d_id,
                        {"type": dep["dependency_type"], "output_only": False, "rules": set()},
                    )
                    entry["rules"].add(et)
                for dwl in parsed.get("dyn_watchlist_outputs", []):
                    wl_id = dwl["watchlist"]
                    entry = dep_registry_updates.setdefault(
                        wl_id,
                        {"type": "DYNAMIC_WATCHLIST_OUTPUT", "output_only": True, "rules": set()},
                    )
                    entry["rules"].add(et)

                existing: Optional[Rule] = act.get("existing_rule")
                if action == "UNCHANGED":
                    # Keep repository metadata current without creating duplicate version (including deduplicated duplicates)
                    if existing is not None and existing.last_imported_at is None:
                        existing.last_imported_at = now
                    imported_results.append({
                        "rule_id": existing.id if existing else None,
                        "rule_identifier": existing.rule_id if existing else et,
                        "event_type": existing.event_type if existing else et,
                        "name": existing.name if existing else parsed.get("name"),
                        "action": "UNCHANGED",
                        "version_number": existing.current_version_number if existing else 1,
                        "parse_status": parsed["parse_status"],
                        "dependency_status": parsed["dependency_status"],
                        "reason": act.get("reason", ""),
                    })
                    continue

                if existing is None:
                    storage_rid = _scoped_rule_storage_id(et, siem_instance_id, organization_scope)
                    target_rule = Rule(
                        rule_id=storage_rid,
                        siem_instance_id=siem_instance_id,
                        organization_scope=organization_scope,
                        native_rule_id=parsed.get("native_rule_id"),
                        name=parsed["name"],
                        event_type=et,
                        description=parsed["description"],
                        severity=parsed["severity"],
                        status="ACTIVE",
                        source_type="AUTHORITATIVE_XML",
                        lifecycle_status="ACTIVE",
                        parse_status=parsed["parse_status"],
                        dependency_status=parsed["dependency_status"],
                        execution_eligibility=parsed["execution_eligibility"],
                        last_imported_at=now,
                        data_source=parsed["data_source"],
                        detection_tech=parsed["sub_category"],
                        evaluation_mode=parsed["evaluation_mode"],
                        pattern_logic=parsed["pattern_logic"],
                        remediation=parsed["remediation"],
                        raw_rule_text=parsed["raw_rule_text"],
                        parsed_metadata=parsed["metadata"],
                    )
                    self.db.add(target_rule)
                    await self.db.flush()
                    next_ver_num = 1
                else:
                    # Handle drift detection before updating Rule
                    drift_payload = {
                        "pattern_logic": parsed["pattern_logic"],
                        "severity": parsed["severity"],
                        "parsed_metadata": {
                            **(existing.parsed_metadata or {}),
                            **parsed["metadata"],
                        },
                    }
                    try:
                        from app.services.policy_lifecycle_monitor import PolicyLifecycleMonitor
                        async with self.db.begin_nested():
                            await PolicyLifecycleMonitor(self.db).detect_and_handle_rule_drift(
                                rule=existing,
                                updated_rule_dict=drift_payload,
                                user_id=user_id,
                                auto_commit=False,
                            )
                    except Exception as drift_exc:
                        logger.warning(f"Policy drift detection warning for {et}: {drift_exc}")

                    # Deactivate prior active versions (allowed field: is_active only)
                    prior_vers = (
                        await self.db.execute(
                            select(RuleVersion).where(RuleVersion.rule_db_id == existing.id, RuleVersion.is_active == True)
                        )
                    ).scalars().all()
                    for pv in prior_vers:
                        pv.is_active = False

                    max_ver = (
                        await self.db.execute(
                            select(func.max(RuleVersion.version_number)).where(RuleVersion.rule_db_id == existing.id)
                        )
                    ).scalar_one_or_none() or 0
                    next_ver_num = int(max_ver) + 1

                    existing.name = parsed["name"]
                    existing.description = parsed["description"]
                    existing.remediation = parsed["remediation"]
                    existing.severity = parsed["severity"]
                    existing.data_source = parsed["data_source"]
                    existing.detection_tech = parsed["sub_category"]
                    existing.evaluation_mode = parsed["evaluation_mode"]
                    existing.pattern_logic = parsed["pattern_logic"]
                    existing.raw_rule_text = parsed["raw_rule_text"]
                    existing.source_type = "AUTHORITATIVE_XML"
                    existing.native_rule_id = parsed.get("native_rule_id") or existing.native_rule_id
                    existing.parse_status = parsed["parse_status"]
                    existing.dependency_status = parsed["dependency_status"]
                    existing.execution_eligibility = parsed["execution_eligibility"]
                    existing.last_imported_at = now
                    meta = dict(existing.parsed_metadata or {})
                    meta.update(parsed["metadata"])
                    existing.parsed_metadata = meta
                    existing.updated_at = now
                    target_rule = existing

                # Create immutable RuleVersion
                rv = RuleVersion(
                    rule_db_id=target_rule.id,
                    import_batch_id=batch.id,
                    version_number=next_ver_num,
                    original_xml=parsed["raw_rule_text"],
                    raw_artifact_sha256=parsed["raw_artifact_sha256"],
                    canonical_definition_sha256=parsed["canonical_definition_sha256"],
                    parsed_representation_json=parsed["parsed_representation"],
                    executable_ast_json=parsed["executable_ast"],
                    description=parsed["description"],
                    correlation_window_seconds=parsed["correlation_window_seconds"],
                    mandatory_event_filters_json=parsed["mandatory_event_filters"],
                    aggregation_conditions_json=parsed["aggregation_conditions"],
                    grouping_attributes_json=parsed["grouping_attributes"],
                    correlation_operators_json=parsed["correlation_operators"],
                    global_constraints=parsed["global_constraints"],
                    clear_conditions_json=parsed["clear_conditions"],
                    mitre_mappings_json=parsed["mitre_mappings"],
                    severity=parsed["severity"],
                    source_provenance="AUTHORITATIVE_XML_IMPORT",
                    import_timestamp=now,
                    verified_effective_timestamp=parsed.get("xml_effective_timestamp"),
                    imported_by=username,
                    parser_version=PARSER_VERSION,
                    parse_status=parsed["parse_status"],
                    dependency_status=parsed["dependency_status"],
                    execution_eligibility=parsed["execution_eligibility"],
                    is_active=True,
                )
                self.db.add(rv)
                await self.db.flush()

                target_rule.current_version_id = rv.id
                target_rule.current_version_number = next_ver_num
                versions_created += 1
                touched_rule_ids.append(target_rule.id)

                # Sync RuleIntelligenceSnapshot & DynamicRuleContract drift invalidation in a savepoint
                try:
                    from app.services.rule_intelligence_analyzer import RuleIntelligenceAnalyzer
                    from app.services.prompt_studio_service import PromptStudioService
                    from app.services.rule_intelligence_engine import RuleIntelligenceEngine

                    async with self.db.begin_nested():
                        sem = RuleIntelligenceAnalyzer.analyze_rule(target_rule)
                        await PromptStudioService(self.db)._persist_rule_intelligence_snapshot(
                            target_rule, sem, auto_commit=False
                        )
                        await RuleIntelligenceEngine.get_or_build_contract_for_rule(self.db, target_rule)
                except Exception as snap_exc:
                    logger.warning(f"Snapshot/contract sync warning for {et}: {snap_exc}")

                imported_results.append({
                    "rule_id": target_rule.id,
                    "rule_identifier": target_rule.rule_id,
                    "event_type": target_rule.event_type,
                    "name": target_rule.name,
                    "action": action,
                    "version_id": rv.id,
                    "version_number": next_ver_num,
                    "parse_status": parsed["parse_status"],
                    "dependency_status": parsed["dependency_status"],
                    "provenance": "AUTHORITATIVE_XML_IMPORT",
                    "definition_status": "VERIFIED",
                })

            # Upsert RuleDependency registry
            for dep_id, d_info in dep_registry_updates.items():
                existing_dep = (
                    await self.db.execute(
                        select(RuleDependency).where(
                            RuleDependency.siem_instance_id == siem_instance_id,
                            RuleDependency.organization_scope == organization_scope,
                            RuleDependency.dependency_identifier == dep_id,
                        )
                    )
                ).scalar_one_or_none()
                if existing_dep:
                    merged_rules = sorted(set(existing_dep.referencing_event_types_json or []) | d_info["rules"])
                    existing_dep.referencing_event_types_json = merged_rules
                    existing_dep.referencing_rule_count = len(merged_rules)
                    existing_dep.updated_at = now
                else:
                    is_out = bool(d_info["output_only"])
                    self.db.add(
                        RuleDependency(
                            dependency_identifier=dep_id,
                            dependency_type=d_info["type"],
                            siem_instance_id=siem_instance_id,
                            organization_scope=organization_scope,
                            source="FORTISIEM_XML_REFERENCE",
                            membership_available=False,
                            members_json=None,
                            provenance="OUTPUT_WATCHLIST_ACTION" if is_out else "UNVERIFIED_EXTERNAL_REFERENCE",
                            resolution_status="OUTPUT_ONLY" if is_out else "UNRESOLVED",
                            referencing_rule_count=len(d_info["rules"]),
                            referencing_event_types_json=sorted(d_info["rules"]),
                        )
                    )

            batch.import_status = "PARTIAL_COMMITTED" if errors else "COMMITTED"
            batch.summary_json = {
                "counts": counts,
                "versions_created": versions_created,
                "errors": errors[:50],
                "rules": [
                    {
                        "event_type": r.get("event_type") or r.get("rule_identifier"),
                        "action": r.get("action"),
                        "version_number": r.get("version_number"),
                        "parse_status": r.get("parse_status"),
                    }
                    for r in imported_results
                ],
            }
            await self.db.commit()

            # Reconcile existing incidents automatically against newly imported/upgraded rules
            mapping_summary = {"reconciled": 0}
            try:
                from app.services.rule_mapping_service import RuleMappingService
                mapping_summary = await RuleMappingService(self.db).reconcile_incidents(
                    siem_instance_id=siem_instance_id,
                    organization_scope=organization_scope,
                )
            except Exception as map_exc:
                logger.warning(f"Incident-to-rule reconciliation warning: {map_exc}")

            # Tamper-evident AuditLog
            try:
                await AuditService(self.db).log(
                    action="RULE_XML_IMPORT",
                    user_id=user_id,
                    username=username,
                    entity_type="RULE_IMPORT_BATCH",
                    entity_id=batch.id,
                    details={
                        "batch_code": batch.batch_code,
                        "filename": filename,
                        "file_sha256": analysis["file_sha256"],
                        "siem_instance_id": siem_instance_id,
                        "organization_scope": organization_scope,
                        "counts": counts,
                        "versions_created": versions_created,
                        "import_status": batch.import_status,
                    },
                    ip_address=ip_address,
                )
            except Exception as aud_exc:
                logger.warning(f"Audit log warning on XML import: {aud_exc}")

            return {
                "success": len(errors) == 0,
                "batch_id": batch.id,
                "batch_code": batch.batch_code,
                "file_sha256": analysis["file_sha256"],
                "import_status": batch.import_status,
                "total_detected": counts["total_detected"],
                "imported_count": counts["new"] + counts["updated"] + counts["metadata_upgrades"] + counts["unchanged"],
                "new_count": counts["new"],
                "updated_count": counts["updated"],
                "metadata_upgrade_count": counts["metadata_upgrades"],
                "unchanged_count": counts["unchanged"],
                "invalid_count": counts["invalid"],
                "unsupported_count": counts["unsupported"],
                "conflict_count": counts["conflicts"],
                "dependency_warning_count": counts["dependency_warnings"],
                "versions_created": versions_created,
                "error_count": len(errors),
                "imported": imported_results,
                "errors": errors,
                "incident_mapping_reconciliation": mapping_summary,
            }
          except Exception:
            await self.db.rollback()
            raise

    async def activate_rule_version(
        self,
        rule_identifier: str,
        version_id: str,
        *,
        user_id: Optional[str] = None,
        username: str = "system",
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Safely activates/rolls back an existing immutable RuleVersion for a Rule,
        updating active pointer without mutating any RuleVersion definition fields,
        and logs an immutable audit record.
        """
        rule = (
            await self.db.execute(
                select(Rule).where(
                    or_(Rule.id == rule_identifier, Rule.rule_id == rule_identifier, Rule.event_type == rule_identifier)
                )
            )
        ).scalars().first()
        if not rule:
            raise ValueError(f"Rule '{rule_identifier}' not found.")

        target_ver = (
            await self.db.execute(
                select(RuleVersion).where(RuleVersion.id == version_id, RuleVersion.rule_db_id == rule.id)
            )
        ).scalar_one_or_none()
        if not target_ver:
            raise ValueError(f"Version '{version_id}' not found for rule '{rule_identifier}'.")

        prev_ver_id = rule.current_version_id
        prev_ver_num = rule.current_version_number

        all_vers = (
            await self.db.execute(select(RuleVersion).where(RuleVersion.rule_db_id == rule.id))
        ).scalars().all()
        for rv in all_vers:
            rv.is_active = (rv.id == target_ver.id)

        # Re-hydrate Rule projection from immutable target_ver
        parsed = parse_rule_element(target_ver.original_xml, fallback_id=rule.event_type, fallback_name=rule.name)
        rule.current_version_id = target_ver.id
        rule.current_version_number = target_ver.version_number
        rule.name = parsed["name"]
        rule.description = target_ver.description
        rule.remediation = parsed["remediation"]
        rule.severity = target_ver.severity
        rule.pattern_logic = parsed["pattern_logic"]
        rule.raw_rule_text = target_ver.original_xml
        rule.parse_status = target_ver.parse_status
        rule.dependency_status = target_ver.dependency_status
        rule.execution_eligibility = target_ver.execution_eligibility
        meta = dict(rule.parsed_metadata or {})
        meta.update(parsed["metadata"])
        meta["activated_version_number"] = target_ver.version_number
        rule.parsed_metadata = meta
        rule.updated_at = utc_now()

        await self.db.commit()

        await AuditService(self.db).log(
            action="RULE_VERSION_ACTIVATE",
            user_id=user_id,
            username=username,
            entity_type="RULE_VERSION",
            entity_id=target_ver.id,
            details={
                "rule_id": rule.id,
                "event_type": rule.event_type,
                "previous_version_id": prev_ver_id,
                "previous_version_number": prev_ver_num,
                "new_version_id": target_ver.id,
                "new_version_number": target_ver.version_number,
            },
            ip_address=ip_address,
        )

        return {
            "success": True,
            "rule_id": rule.id,
            "event_type": rule.event_type,
            "previous_version_number": prev_ver_num,
            "active_version_id": target_ver.id,
            "active_version_number": target_ver.version_number,
        }
