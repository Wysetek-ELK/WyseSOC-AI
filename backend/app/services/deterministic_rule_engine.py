"""
AIS 3.2a — Universal Deterministic Correlation Execution Engine.

Implements:
- Safe recursive-descent Boolean AST parser (AND / OR / NOT, nested parentheses, explicit precedence)
- Full attribute operator semantics (EQUALS, NOT_EQUALS, IN, NOT_IN, IS_NULL, IS_NOT_NULL,
  GREATER_THAN, GREATER_THAN_OR_EQUAL, LESS_THAN, LESS_THAN_OR_EQUAL, RANGE, CONTAINS, REGEXP)
- Aggregation operators (COUNT, COUNT_DISTINCT, SUM, MIN, MAX, AVG)
- Three-valued deterministic logic (SATISFIED, NOT_SATISFIED, UNKNOWN)
- Mandatory correlation execution order (filter -> group -> time window -> aggregate -> bounds)
- Explicit UNSUPPORTED status for unsupported material operators (e.g. FOLLOWED BY, temporal sequence, ABSENCE)
- Separate machine-readable outputs for supplied-event reproduction vs original trigger validity.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, List, Optional, Set, Tuple, Union

from app.schemas.intelligence_package import (
    CorrelationExecutionResult,
    GroupCorrelationResult,
    NormalizedEventEvidence,
    PopulationCompletenessResult,
    PopulationStatus,
    QualifyingCountBounds,
    SemanticSupportStatus,
    ThreeValuedStatus,
    canonical_sha256,
)

EVALUATOR_VERSION = "3.6.1"
MAX_GROUP_EXPANSION_DEPTH = 10
MAX_EXPANDED_GROUP_MEMBERS = 100_000

# Explicit raw -> normalized compatibility hints (used ONLY for raw_compatibility_evaluations,
# NEVER to promote an unverified raw event type to confirmed_normalized_event_filter!)
_RAW_DENIED_WEB_COMPAT = frozenset({"ftgd_blk", "webfilter_block", "url_block", "blocked", "denied", "deny", "drop", "block"})
_RAW_PERMITTED_WEB_COMPAT = frozenset({"ftgd_allow", "webfilter_pass", "allowed", "permitted", "permit", "allow", "pass", "accept"})

_UNSUPPORTED_OPERATOR_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("TEMPORAL_SEQUENCE_FOLLOWED_BY", re.compile(r"\bFOLLOWED[_\s]+BY\b", re.IGNORECASE)),
    ("TEMPORAL_BEFORE_AFTER", re.compile(r"\b(?:BEFORE|AFTER)\s+\d+", re.IGNORECASE)),
    ("ABSENCE_NOT_FOLLOWED_BY", re.compile(r"\bNOT\s+FOLLOWED[_\s]+BY\b|\bABSENCE\b", re.IGNORECASE)),
    ("CROSS_SUBPATTERN_JOIN", re.compile(r"(?:\bSubPattern\b.*\bAND\b.*\bSubPattern\b|\bGlobalConstr\s*:|\b[A-Za-z][A-Za-z0-9_]*\.[A-Za-z][A-Za-z0-9_]*\s*(?:=|!=)\s*[A-Za-z][A-Za-z0-9_]*\.[A-Za-z][A-Za-z0-9_]*)", re.IGNORECASE | re.DOTALL)),
    ("STATISTICAL_BASELINE_FUNCTION", re.compile(r"\bSTAT_(?:AVG|STDDEV|COUNT|MIN|MAX|SUM)\s*\(", re.IGNORECASE)),
    ("EXTERNAL_LOOKUP_FUNCTION", re.compile(r"\bLookupTableHas\s*\(", re.IGNORECASE)),
)

_ATTR_ALIAS_MAP: Dict[str, str] = {
    "event type": "normalized_event_type",
    "eventtype": "normalized_event_type",
    "event_type": "normalized_event_type",
    "normalized_event_type": "normalized_event_type",
    "raw_event_type": "raw_event_type",
    "web site category": "website_category",
    "website category": "website_category",
    "website_category": "website_category",
    "webcategory": "website_category",
    "catdesc": "website_category",
    "source ip": "source_ip",
    "source_ip": "source_ip",
    "srcip": "source_ip",
    "srcipaddr": "source_ip",
    "destination ip": "destination_ip",
    "destination_ip": "destination_ip",
    "destip": "destination_ip",
    "destipaddr": "destination_ip",
    "dstip": "destination_ip",
    "destination country": "destination_country",
    "destination_country": "destination_country",
    "dstcountry": "destination_country",
    "destgeocountry": "destination_country",
    "srcgeocountry": "source_country",
    "source country": "source_country",
    "source_country": "source_country",
    "destination host name": "destination_hostname",
    "destination hostname": "destination_hostname",
    "destination_hostname": "destination_hostname",
    "destname": "destination_hostname",
    "hostname": "destination_hostname",
    "source port": "source_port",
    "source_port": "source_port",
    "srcport": "source_port",
    "srcipport": "source_port",
    "destination port": "destination_port",
    "destination_port": "destination_port",
    "destport": "destination_port",
    "dstport": "destination_port",
    "destipport": "destination_port",
    "reptdevipaddr": "reporting_ip",
    "reporting ip": "reporting_ip",
    "reporting_ip": "reporting_ip",
    "hostipaddr": "host_ip",
    "host_ip": "host_ip",
    "appname": "app_name",
    "applicationname": "app_name",
    "app_name": "app_name",
    "apppackage": "app_package",
    "app_package": "app_package",
    "protocol": "protocol",
    "proto": "protocol",
    "action": "firewall_action",
    "firewall action": "firewall_action",
    "firewall_action": "firewall_action",
    "fwaction": "firewall_action",
    "direction": "direction",
    "sent bytes": "bytes_sent",
    "sent_bytes": "bytes_sent",
    "bytes_sent": "bytes_sent",
    "sentbytes64": "bytes_sent",
    "received bytes": "bytes_received",
    "received_bytes": "bytes_received",
    "bytes_received": "bytes_received",
    "rcvdbyte": "bytes_received",
    "severity": "severity",
    "event severity": "severity",
    "eventseverity": "severity",
    "phEventCategory": "phEventCategory",
    "pheventcategory": "phEventCategory",
    "ipproto": "ip_protocol",
    "ip protocol": "ip_protocol",
    "ip_protocol": "ip_protocol",
    "reptmodel": "reporting_model",
    "reporting model": "reporting_model",
    "reporting_model": "reporting_model",
    "osobjname": "object_name",
    "object name": "object_name",
    "object_name": "object_name",
    "cfgobj": "object_name",
    "configvalue": "config_value",
    "config value": "config_value",
    "config_value": "config_value",
    "cfgattr": "config_value",
    "objectpath": "object_path",
    "object path": "object_path",
    "object_path": "object_path",
    "cfgpath": "object_path",
    "reptdevname": "reporting_device",
    "reporting device": "reporting_device",
    "reporting_device": "reporting_device",
    "eventspersec": "events_per_sec",
    "events per sec": "events_per_sec",
    "events_per_sec": "events_per_sec",
}


_GROUP_REF_RE = re.compile(r"Group@[A-Za-z0-9_.\-]+")
_CMDB_ATTR_REF_RE = re.compile(r"DeviceToCMDBAttr\s*\(\s*[^,)]+\s*,\s*([A-Za-z0-9_.\-]+)\s*\)")
_UNSUPPORTED_GROUP_EXPR_RE = re.compile(
    r"(?:"
    r"^\s*(?:(?i:NOT|EXCLUDE))\s+"
    r"|^\s*!"
    r"|(?:^|\s)(?:AND|OR)(?=\s|$)"
    r"|\s+-\s+"
    r"|(?i:\bSTAT_|\bLookupTableHas\b)"
    r")"
)

_IP_CANONICAL_ATTRS = frozenset({
    "source_ip",
    "destination_ip",
    "reporting_ip",
    "host_ip",
    "srcipaddr",
    "destipaddr",
    "reptdevipaddr",
    "hostipaddr",
    "relayipaddr",
})

IPAddrType = Union[ipaddress.IPv4Address, ipaddress.IPv6Address]
IPNetType = Union[ipaddress.IPv4Network, ipaddress.IPv6Network]
IPMatcherType = Union[IPAddrType, IPNetType, Tuple[IPAddrType, IPAddrType]]


def is_ip_attribute(attr: str) -> bool:
    """Returns True only for canonical IP-typed event attributes."""
    clean = str(attr or "").strip().lower()
    if not clean:
        return False
    return clean in _IP_CANONICAL_ATTRS or clean.endswith(("_ip", "_ip_addr", "ipaddr"))


def parse_ip_member_matcher(raw_entry: str) -> Tuple[Optional[IPMatcherType], Optional[str]]:
    """
    Parses a single exact IP, strict CIDR network, or inclusive IP range ('lo-hi' or 'lo TO hi').
    Rejects reversed ranges, mixed address families, non-canonical host-bit CIDRs, and invalid tokens.
    """
    s = str(raw_entry or "").strip()
    if not s:
        return None, "EMPTY_IP_ENTRY"

    # Explicit inclusive range: 'lo TO hi' or 'lo-hi' (IPv6 contains ':' and never '-')
    range_parts: Optional[List[str]] = None
    if re.search(r"\s+TO\s+", s, re.IGNORECASE):
        range_parts = re.split(r"\s+TO\s+", s, maxsplit=1, flags=re.IGNORECASE)
    elif "-" in s:
        parts = [p.strip() for p in s.split("-", 1)]
        if len(parts) == 2:
            range_parts = parts

    if range_parts is not None:
        if len(range_parts) != 2 or not range_parts[0] or not range_parts[1]:
            return None, f"MALFORMED_IP_RANGE:{s}"
        try:
            lo_ip = ipaddress.ip_address(range_parts[0].strip())
            hi_ip = ipaddress.ip_address(range_parts[1].strip())
        except ValueError:
            return None, f"INVALID_IP_RANGE_BOUND:{s}"
        if lo_ip.version != hi_ip.version:
            return None, f"MIXED_FAMILY_IP_RANGE:{s}"
        if int(lo_ip) > int(hi_ip):
            return None, f"REVERSED_IP_RANGE:{s}"
        return (lo_ip, hi_ip), None

    if "/" in s:
        try:
            net = ipaddress.ip_network(s, strict=True)
            return net, None
        except ValueError:
            return None, f"INVALID_CIDR:{s}"

    try:
        addr = ipaddress.ip_address(s)
        return addr, None
    except ValueError:
        return None, f"INVALID_IP:{s}"


def _ip_matches_parsed(obs_ip: IPAddrType, matcher: IPMatcherType) -> bool:
    if isinstance(matcher, tuple):
        lo_ip, hi_ip = matcher
        return obs_ip.version == lo_ip.version and int(lo_ip) <= int(obs_ip) <= int(hi_ip)
    if isinstance(matcher, (ipaddress.IPv4Network, ipaddress.IPv6Network)):
        return obs_ip.version == matcher.version and obs_ip in matcher
    return obs_ip.version == matcher.version and obs_ip == matcher


@dataclass
class GroupExpansionResult:
    """Bounded deterministic result of expanding direct and nested Group@ references."""

    members: List[str] = field(default_factory=list)
    has_unknown: bool = False
    missing_groups: List[str] = field(default_factory=list)
    cycles: List[str] = field(default_factory=list)
    depth_exceeded: bool = False
    member_limit_exceeded: bool = False
    unsupported_expressions: List[str] = field(default_factory=list)
    traversed_groups: List[str] = field(default_factory=list)

    @property
    def is_complete(self) -> bool:
        return not (
            self.has_unknown
            or self.missing_groups
            or self.cycles
            or self.depth_exceeded
            or self.member_limit_exceeded
            or self.unsupported_expressions
        )


def expand_group_dependencies(
    items: List[str],
    resolved_dependencies: Optional[Dict[str, Optional[List[str]]]],
    *,
    max_depth: int = MAX_GROUP_EXPANSION_DEPTH,
    max_members: int = MAX_EXPANDED_GROUP_MEMBERS,
) -> GroupExpansionResult:
    """
    Recursively expands Group@ references with cycle detection, depth & member limits,
    duplicate elimination, deterministic ordering, and fail-closed incomplete reporting.
    """
    res_map = resolved_dependencies or {}
    out_members: List[str] = []
    seen_members: Set[str] = set()
    missing: List[str] = []
    missing_seen: Set[str] = set()
    cycles: List[str] = []
    unsupported: List[str] = []
    traversed: List[str] = []
    traversed_seen: Set[str] = set()
    state = {
        "has_unknown": False,
        "depth_exceeded": False,
        "member_limit_exceeded": False,
    }
    # Memoize completed non-cyclic subgraphs keyed by (group_id, remaining_depth) -> List[str]
    memo: Dict[Tuple[str, int], Tuple[List[str], bool]] = {}

    def _add_member(val: str) -> bool:
        if val in seen_members:
            return True
        if len(out_members) >= max_members:
            state["member_limit_exceeded"] = True
            state["has_unknown"] = True
            return False
        seen_members.add(val)
        out_members.append(val)
        return True

    def _record_missing(gid: str) -> None:
        state["has_unknown"] = True
        if gid not in missing_seen:
            missing_seen.add(gid)
            missing.append(gid)

    def _expand_group(gid: str, depth: int, ancestors: Tuple[str, ...]) -> None:
        if state["member_limit_exceeded"]:
            return
        if gid in ancestors:
            state["has_unknown"] = True
            cycles.append(" -> ".join((*ancestors, gid)))
            return
        if depth > max_depth:
            state["has_unknown"] = True
            state["depth_exceeded"] = True
            return
        if gid not in traversed_seen:
            traversed_seen.add(gid)
            traversed.append(gid)
        if gid not in res_map or res_map.get(gid) is None:
            _record_missing(gid)
            return

        rem_depth = max_depth - depth
        memo_key = (gid, rem_depth)
        if memo_key in memo:
            cached_vals, cached_unknown = memo[memo_key]
            if cached_unknown:
                state["has_unknown"] = True
            for cv in cached_vals:
                if not _add_member(cv):
                    break
            return

        raw_list = res_map.get(gid)
        if not isinstance(raw_list, list):
            state["has_unknown"] = True
            unsupported.append(f"{gid}:NON_LIST_MEMBERSHIP")
            return

        local_members: List[str] = []
        local_seen: Set[str] = set()
        prev_unknown = state["has_unknown"]
        prev_cycles = len(cycles)
        prev_missing = len(missing)
        prev_unsup = len(unsupported)
        prev_depth = state["depth_exceeded"]
        prev_limit = state["member_limit_exceeded"]

        before_len = len(out_members)
        next_ancestors = (*ancestors, gid)
        for raw_entry in raw_list:
            if state["member_limit_exceeded"]:
                break
            entry = str(raw_entry or "").strip()
            if not entry:
                continue
            if _UNSUPPORTED_GROUP_EXPR_RE.search(entry):
                state["has_unknown"] = True
                unsupported.append(entry)
                continue
            gm = _GROUP_REF_RE.search(entry)
            if gm:
                if gm.group(0) != entry:
                    state["has_unknown"] = True
                    unsupported.append(entry)
                    continue
                _expand_group(entry, depth + 1, next_ancestors)
            else:
                if entry not in local_seen:
                    local_seen.add(entry)
                    local_members.append(entry)
                if not _add_member(entry):
                    break

        subtree_had_issue = (
            len(cycles) > prev_cycles
            or len(missing) > prev_missing
            or len(unsupported) > prev_unsup
            or (state["depth_exceeded"] and not prev_depth)
            or (state["member_limit_exceeded"] and not prev_limit)
            or (state["has_unknown"] and not prev_unknown)
        )
        if not subtree_had_issue:
            # Capture full deduplicated subtree members added or already present
            sub_vals = out_members[before_len:]
            if sub_vals or not raw_list:
                # Recompute deterministic subtree order if needed
                memo[memo_key] = (list(dict.fromkeys(sub_vals if len(local_members) == 0 else out_members[before_len:])), False)

    for raw_item in items:
        if state["member_limit_exceeded"]:
            break
        item = str(raw_item or "").strip()
        if not item:
            continue
        if _UNSUPPORTED_GROUP_EXPR_RE.search(item):
            state["has_unknown"] = True
            unsupported.append(item)
            continue
        gm = _GROUP_REF_RE.search(item)
        if gm:
            if gm.group(0) != item:
                state["has_unknown"] = True
                unsupported.append(item)
                continue
            _expand_group(item, 0, ())
        else:
            _add_member(item)

    return GroupExpansionResult(
        members=out_members,
        has_unknown=state["has_unknown"],
        missing_groups=missing,
        cycles=cycles,
        depth_exceeded=state["depth_exceeded"],
        member_limit_exceeded=state["member_limit_exceeded"],
        unsupported_expressions=unsupported,
        traversed_groups=traversed,
    )


def classify_dependency_identifier(dep_id: str) -> str:
    upper = dep_id.upper()
    if upper.startswith("DEVICETOCMDBATTR:"):
        return "CMDB_THRESHOLD_ATTR"
    if upper.startswith("GROUP@PH_SYS_DEVICE_"):
        return "DEVICE_GROUP"
    if upper.startswith("GROUP@PH_SYS_EVENT_"):
        return "EVENT_GROUP"
    if "BLACKLIST" in upper or "PROC_" in upper or "UA_" in upper:
        return "REGEX_LIST_GROUP"
    if upper.startswith("GROUP@"):
        return "REFERENCE_LIST"
    if upper.startswith("PH_DYNLIST_") or upper.startswith("WATCHLIST@"):
        return "STATIC_WATCHLIST"
    return "REFERENCE_LIST"


def extract_rule_dependencies(text: str) -> List[Dict[str, str]]:
    """Extracts external Group@ and DeviceToCMDBAttr dependencies from rule condition text."""
    seen: Dict[str, str] = {}
    for m in _GROUP_REF_RE.finditer(text or ""):
        ident = m.group(0)
        if ident not in seen:
            seen[ident] = classify_dependency_identifier(ident)
    for m in _CMDB_ATTR_REF_RE.finditer(text or ""):
        ident = f"DeviceToCMDBAttr:{m.group(1)}"
        if ident not in seen:
            seen[ident] = "CMDB_THRESHOLD_ATTR"
    return [{"identifier": k, "dependency_type": v} for k, v in seen.items()]


def canonicalize_rule_attribute(name: str) -> str:
    clean = re.sub(r"\s+", " ", str(name or "").strip().lower())
    if clean in _ATTR_ALIAS_MAP:
        return _ATTR_ALIAS_MAP[clean]
    no_sep = clean.replace(" ", "").replace("_", "").replace(".", "")
    for k, v in _ATTR_ALIAS_MAP.items():
        if k.replace(" ", "").replace("_", "").replace(".", "") == no_sep:
            return v
    return clean.replace(" ", "_")


def three_val_and(a: ThreeValuedStatus, b: ThreeValuedStatus) -> ThreeValuedStatus:
    if a == ThreeValuedStatus.NOT_SATISFIED or b == ThreeValuedStatus.NOT_SATISFIED:
        return ThreeValuedStatus.NOT_SATISFIED
    if a == ThreeValuedStatus.SATISFIED and b == ThreeValuedStatus.SATISFIED:
        return ThreeValuedStatus.SATISFIED
    return ThreeValuedStatus.UNKNOWN


def three_val_or(a: ThreeValuedStatus, b: ThreeValuedStatus) -> ThreeValuedStatus:
    if a == ThreeValuedStatus.SATISFIED or b == ThreeValuedStatus.SATISFIED:
        return ThreeValuedStatus.SATISFIED
    if a == ThreeValuedStatus.NOT_SATISFIED and b == ThreeValuedStatus.NOT_SATISFIED:
        return ThreeValuedStatus.NOT_SATISFIED
    return ThreeValuedStatus.UNKNOWN


def three_val_not(a: ThreeValuedStatus) -> ThreeValuedStatus:
    if a == ThreeValuedStatus.SATISFIED:
        return ThreeValuedStatus.NOT_SATISFIED
    if a == ThreeValuedStatus.NOT_SATISFIED:
        return ThreeValuedStatus.SATISFIED
    return ThreeValuedStatus.UNKNOWN


@dataclass
class BoolNode:
    op: str  # AND | OR | NOT | PREDICATE
    children: List["BoolNode"] = field(default_factory=list)
    attribute: Optional[str] = None
    operator: Optional[str] = None
    values: List[str] = field(default_factory=list)
    dependency_ref: Optional[str] = None
    raw_text: str = ""


@dataclass
class AggregationConstraint:
    func: str  # COUNT | COUNT_DISTINCT | SUM | MIN | MAX | AVG
    attribute: str
    operator: str  # >= | > | = | <= | < | !=
    threshold: float
    raw_text: str = ""


@dataclass
class StatisticalBaselineConstraint:
    kind: str  # Z_SCORE | RATIO | BASELINE_THRESHOLD
    stat_func: str  # STAT_AVG | STAT_STDDEV | STAT_COUNT | STAT_MIN | STAT_MAX | STAT_SUM
    stat_metric: str  # e.g., COUNT(*) or AVG(eventsPerSec)
    baseline_id: str = ""
    observed_func: str = ""  # COUNT | COUNT_DISTINCT | AVG | SUM | MIN | MAX
    observed_attr: str = ""
    multiplier: float = 1.0
    operator: str = ">="
    threshold: float = 0.0
    raw_text: str = ""


@dataclass
class GlobalJoinConstraint:
    left_subpattern: str
    left_attr: str
    operator: str  # = | !=
    right_subpattern: str
    right_attr: str
    raw_text: str = ""


@dataclass
class SubPatternSpec:
    name: str
    if_root: Optional[BoolNode] = None
    where_aggs: List[AggregationConstraint] = field(default_factory=list)
    where_stats: List[StatisticalBaselineConstraint] = field(default_factory=list)
    where_logic: str = "AND"
    group_by: List[str] = field(default_factory=list)
    branches: List[BoolNode] = field(default_factory=list)
    unsupported_operators: List[str] = field(default_factory=list)
    parse_errors: List[str] = field(default_factory=list)


@dataclass
class ExecutableRuleAST:
    rule_id: str
    if_root: Optional[BoolNode] = None
    where_aggs: List[AggregationConstraint] = field(default_factory=list)
    where_stats: List[StatisticalBaselineConstraint] = field(default_factory=list)
    where_logic: str = "AND"
    group_by: List[str] = field(default_factory=list)
    time_window_seconds: Optional[int] = None
    subpatterns: List[SubPatternSpec] = field(default_factory=list)
    subpattern_operator: str = "AND"
    global_joins: List[GlobalJoinConstraint] = field(default_factory=list)
    unsupported_operators: List[str] = field(default_factory=list)
    parse_errors: List[str] = field(default_factory=list)
    branches: List[BoolNode] = field(default_factory=list)
    dependency_refs: List[Dict[str, str]] = field(default_factory=list)
    unresolved_dependencies: List[str] = field(default_factory=list)
    dependency_issues: List[str] = field(default_factory=list)

    @property
    def semantic_support(self) -> SemanticSupportStatus:
        if self.unsupported_operators or self.parse_errors:
            return SemanticSupportStatus.UNSUPPORTED
        if self.if_root is None and not self.where_aggs and not self.where_stats and not self.subpatterns:
            return SemanticSupportStatus.UNSUPPORTED
        if self.unresolved_dependencies:
            return SemanticSupportStatus.PARTIAL
        return SemanticSupportStatus.SUPPORTED


def _parse_window_seconds(text: str) -> Optional[int]:
    m = re.search(
        r"(?:Time\s*window|Window|Within)\s*[:=]?\s*(\d+)\s*(s|sec|second|seconds|m|min|minute|minutes|h|hr|hour|hours)?",
        text,
        re.IGNORECASE,
    )
    if not m:
        m = re.search(
            r"(?:in\s+any\s+)?(\d+)\s*(s|sec|second|seconds|m|min|minute|minutes|h|hr|hour|hours)\s+time\s+window",
            text,
            re.IGNORECASE,
        )
    if not m:
        return None
    val = int(m.group(1))
    unit = (m.group(2) or "s").lower()
    if unit.startswith("h"):
        return val * 3600
    if unit.startswith("m"):
        return val * 60
    return val


def _split_top_level_commas(s: str) -> List[str]:
    parts: List[str] = []
    buf: List[str] = []
    in_q: Optional[str] = None
    for ch in s:
        if ch in ("'", '"') and in_q is None:
            in_q = ch
            buf.append(ch)
        elif ch == in_q:
            in_q = None
            buf.append(ch)
        elif ch == "," and in_q is None:
            item = "".join(buf).strip().strip("\"'")
            if item:
                parts.append(item)
            buf = []
        else:
            buf.append(ch)
    last = "".join(buf).strip().strip("\"'")
    if last:
        parts.append(last)
    return parts


_BARE_PREDICATE_EXPR_RE = re.compile(
    r"\b[A-Za-z][A-Za-z0-9_.]+\s+(?:NOT\s+CONTAINS?|CONTAINS?|NOT\s+REGEXP|REGEXP|MATCHES|RANGE|>=|<=|!=|==)\s+\S",
    re.IGNORECASE,
)

_EXECUTABLE_SYNTAX_RE = re.compile(
    r"(?:^\s*IF\s*[:=]?\s*\S|^\s*WHERE\s*[:=]?\s*\S|\b(?:COUNT|SUM|MIN|MAX|AVG)\s*\(|\bExpression\s*:\s*\S|\bIF\s+(?:\(|[A-Za-z][A-Za-z0-9_.\s]+\s*(?:=|!=|IN|NOT\s+IN|IS\s+(?:NOT\s+)?NULL|CONTAINS?|REGEXP|MATCHES|RANGE|>=|<=|>|<))|\b[A-Za-z][A-Za-z0-9_.]+\s+(?:NOT\s+CONTAINS?|CONTAINS?|NOT\s+REGEXP|REGEXP|MATCHES|RANGE|>=|<=|!=|==)\s+\S)",
    re.IGNORECASE | re.MULTILINE,
)


def has_executable_rule_syntax(rule_text: str) -> bool:
    """Authoritative check distinguishing real SIEM rule expressions from metadata-only stubs."""
    text = str(rule_text or "").strip()
    if not text:
        return False
    if "DefinitionStatus: INCOMPLETE" in text and "Expression:" not in text and not re.search(r"^\s*IF\b", text, re.IGNORECASE | re.MULTILINE):
        return False
    return bool(_EXECUTABLE_SYNTAX_RE.search(text))


def _mask_quoted_literals(text: str) -> str:
    """Replace characters inside '...' or "..." literals with spaces while preserving indices."""
    out = list(text)
    in_q: Optional[str] = None
    bs = 0
    for i, ch in enumerate(out):
        if in_q is None:
            if ch in ("'", '"'):
                in_q = ch
            bs = 0
        else:
            if ch == "\\":
                bs += 1
                out[i] = " "
            elif ch == in_q and (bs % 2 == 0):
                in_q = None
                bs = 0
            else:
                out[i] = " "
                bs = 0
    return "".join(out)


class RuleExpressionParser:
    """Safe recursive-descent parser for FortiSIEM IF / WHERE / GROUP BY / Time window rules."""

    _OP_PATTERN = re.compile(
        r"^(?P<attr>[A-Za-z0-9_.\s/\-]+?)"
        r"(?:\s+(?P<op_word>IS\s+NOT\s+NULL|IS\s+NULL|NOT\s+IN|IN|NOT\s+CONTAINS?|CONTAINS?|NOT\s+REGEXP|REGEXP|MATCHES|NOT\s+BETWEEN|BETWEEN|RANGE)(?:\s*(?P<rhs_word>.+))?"
        r"|\s*(?P<op_sym>>=|<=|!=|==|=|>|<)\s*(?P<rhs_sym>.+))$",
        re.IGNORECASE | re.DOTALL,
    )

    _STAT_ZSCORE_RE = re.compile(
        r"^\(?\s*(?P<obs>(?:COUNT\s*\(\s*(?:DISTINCT\s+)?[^)]+\)|(?:AVG|SUM|MIN|MAX)\s*\(\s*[^)]+\)))\s*-\s*"
        r"(?P<sfunc>STAT_(?:AVG|STDDEV|COUNT|MIN|MAX|SUM))\s*\(\s*(?P<smetric>(?:[A-Z_]+\([^)]*\)|[^:)]+))\s*:\s*(?P<bid>\d+)\s*\)\s*\)?\s*/\s*"
        r"STAT_STDDEV\s*\(\s*(?:[A-Z_]+\([^)]*\)|[^:)]+)\s*:\s*\d+\s*\)\s*(?P<op>>=|<=|!=|==|=|>|<)\s*(?P<thr>-?\d+(?:\.\d+)?)$",
        re.IGNORECASE,
    )
    _STAT_RATIO_RE = re.compile(
        r"^(?P<obs>(?:COUNT\s*\(\s*(?:DISTINCT\s+)?[^)]+\)|(?:AVG|SUM|MIN|MAX)\s*\(\s*[^)]+\)))\s*"
        r"(?P<op>>=|<=|!=|==|=|>|<)\s*(?:(?P<mult>\d+(?:\.\d+)?)\s*\*\s*)?"
        r"(?P<sfunc>STAT_(?:AVG|STDDEV|COUNT|MIN|MAX|SUM))\s*\(\s*(?P<smetric>(?:[A-Z_]+\([^)]*\)|[^:)]+))\s*:\s*(?P<bid>\d+)\s*\)$",
        re.IGNORECASE,
    )
    _STAT_THRESH_RE = re.compile(
        r"^(?P<sfunc>STAT_(?:AVG|STDDEV|COUNT|MIN|MAX|SUM))\s*\(\s*(?P<smetric>(?:[A-Z_]+\([^)]*\)|[^:)]+))\s*:\s*(?P<bid>\d+)\s*\)\s*"
        r"(?P<op>>=|<=|!=|==|=|>|<)\s*(?P<thr>-?\d+(?:\.\d+)?)$",
        re.IGNORECASE,
    )

    @classmethod
    def _split_top_level_and_or(cls, expr: str) -> Tuple[List[str], str]:
        clauses: List[str] = []
        logic = "AND"
        depth = 0
        in_q: Optional[str] = None
        last = 0
        i = 0
        n = len(expr)
        while i < n:
            ch = expr[i]
            if ch in ("'", '"') and in_q is None:
                in_q = ch
            elif ch == in_q:
                in_q = None
            elif in_q is None:
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth = max(0, depth - 1)
                elif depth == 0:
                    m = re.match(r"\s+(AND|OR)\s+", expr[i:], re.IGNORECASE)
                    if m and (i == 0 or expr[i - 1].isspace() or expr[i - 1] in (")", "0", "1", "2", "3", "4", "5", "6", "7", "8", "9")):
                        part = expr[last:i].strip()
                        if part:
                            clauses.append(part)
                        if m.group(1).upper() == "OR":
                            logic = "OR"
                        i += len(m.group(0))
                        last = i
                        continue
            i += 1
        tail = expr[last:].strip()
        if tail:
            clauses.append(tail)
        return clauses, logic

    @classmethod
    def _extract_obs_fn_attr(cls, obs_expr: str) -> Tuple[str, str]:
        m = re.match(r"^\s*(COUNT\s*\(\s*(DISTINCT\s+)?([^)]+)\)|(?:AVG|SUM|MIN|MAX)\s*\(\s*([^)]+)\))\s*$", obs_expr, re.IGNORECASE)
        if not m:
            return "COUNT", "*"
        full = m.group(1).upper()
        if full.startswith("COUNT"):
            return ("COUNT_DISTINCT" if m.group(2) else "COUNT"), canonicalize_rule_attribute(m.group(3))
        fn = full.split("(", 1)[0].strip()
        return fn, canonicalize_rule_attribute(m.group(4))

    @classmethod
    def _parse_stat_constraints(cls, where_body: str) -> Tuple[List[StatisticalBaselineConstraint], List[str]]:
        stats: List[StatisticalBaselineConstraint] = []
        unsupported: List[str] = []
        clauses, _ = cls._split_top_level_and_or(where_body)
        for cl in clauses:
            if not re.search(r"\bSTAT_[A-Z]+\s*\(", cl, re.IGNORECASE):
                continue
            c = cl.strip()
            mz = cls._STAT_ZSCORE_RE.match(c)
            if mz:
                obs_fn, obs_attr = cls._extract_obs_fn_attr(mz.group("obs"))
                op_sym = "=" if mz.group("op") == "==" else mz.group("op")
                stats.append(StatisticalBaselineConstraint(
                    kind="Z_SCORE",
                    stat_func=mz.group("sfunc").upper(),
                    stat_metric=mz.group("smetric").strip(),
                    baseline_id=mz.group("bid"),
                    observed_func=obs_fn,
                    observed_attr=obs_attr,
                    operator=op_sym,
                    threshold=float(mz.group("thr")),
                    raw_text=c,
                ))
                continue
            mr = cls._STAT_RATIO_RE.match(c)
            if mr:
                obs_fn, obs_attr = cls._extract_obs_fn_attr(mr.group("obs"))
                op_sym = "=" if mr.group("op") == "==" else mr.group("op")
                mult = float(mr.group("mult")) if mr.group("mult") else 1.0
                stats.append(StatisticalBaselineConstraint(
                    kind="RATIO",
                    stat_func=mr.group("sfunc").upper(),
                    stat_metric=mr.group("smetric").strip(),
                    baseline_id=mr.group("bid"),
                    observed_func=obs_fn,
                    observed_attr=obs_attr,
                    multiplier=mult,
                    operator=op_sym,
                    threshold=0.0,
                    raw_text=c,
                ))
                continue
            mt = cls._STAT_THRESH_RE.match(c)
            if mt:
                op_sym = "=" if mt.group("op") == "==" else mt.group("op")
                stats.append(StatisticalBaselineConstraint(
                    kind="BASELINE_THRESHOLD",
                    stat_func=mt.group("sfunc").upper(),
                    stat_metric=mt.group("smetric").strip(),
                    baseline_id=mt.group("bid"),
                    operator=op_sym,
                    threshold=float(mt.group("thr")),
                    raw_text=c,
                ))
                continue
            unsupported.append(f"STATISTICAL_EXPR_UNRECOGNIZED:{c[:80]}")
        return stats, unsupported

    @classmethod
    def _parse_block_into(
        cls,
        text: str,
        masked: str,
        *,
        allow_statistical_evaluation: bool = False,
    ) -> Tuple[Optional[BoolNode], List[BoolNode], List[AggregationConstraint], List[StatisticalBaselineConstraint], str, List[str], List[str], List[str]]:
        agg_re = re.compile(
            r"(COUNT\s*\(\s*(DISTINCT\s+)?([^)]+)\)|(?:SUM|MIN|MAX|AVG)\s*\(\s*([^)]+)\))\s*(>=|<=|!=|==|=|>|<)\s*(-?\d+(?:\.\d+)?)(?![*/+\-:A-Za-z_])",
            re.IGNORECASE,
        )
        group_by: List[str] = []
        gb_match = re.search(
            r"(?:GROUP\s+BY|GroupBy)\s*[:=]?\s*(.*?)(?=\b(?:Time\s*window|Window|Within|ORDER\s+BY|HAVING|OPERATOR|GlobalConstr)\b|$)",
            masked,
            re.IGNORECASE | re.DOTALL,
        )
        if gb_match:
            gb_raw = text[gb_match.start(1):gb_match.end(1)]
            raw_fields = [
                re.sub(r"^[-*•\s]+", "", ln).strip().rstrip(".")
                for ln in re.split(r"[\r\n,]+", gb_raw)
            ]
            group_by = [canonicalize_rule_attribute(f) for f in raw_fields if f]

        where_aggs: List[AggregationConstraint] = []
        where_stats: List[StatisticalBaselineConstraint] = []
        where_logic = "AND"
        stat_parse_errors: List[str] = []

        where_match = re.search(
            r"\bWHERE\s*[:=]?\s*(.*?)(?=\b(?:GROUP\s+BY|GroupBy)\b|\bTime\s*window\b|\bWindow\b|\bOPERATOR\b|\bGlobalConstr\b|$)",
            masked,
            re.IGNORECASE | re.DOTALL,
        )
        has_stat_in_block = bool(re.search(r"\bSTAT_(?:AVG|STDDEV|COUNT|MIN|MAX|SUM)\s*\(", masked, re.IGNORECASE))
        if where_match and (not has_stat_in_block or allow_statistical_evaluation):
            where_body = text[where_match.start(1):where_match.end(1)].strip()
            clauses, clause_logic = cls._split_top_level_and_or(where_body)
            if clause_logic == "OR":
                where_logic = "OR"
            non_stat_clauses = [c for c in clauses if not re.search(r"\bSTAT_[A-Z]+\s*\(", c, re.IGNORECASE)]
            for cl in non_stat_clauses:
                for am in agg_re.finditer(cl):
                    full_call = am.group(1)
                    if full_call.upper().startswith("COUNT"):
                        is_dist = bool(am.group(2))
                        fn = "COUNT_DISTINCT" if is_dist else "COUNT"
                        attr = canonicalize_rule_attribute(am.group(3))
                    else:
                        fn = full_call.split("(", 1)[0].strip().upper()
                        attr = canonicalize_rule_attribute(am.group(4))
                    op_sym = "=" if am.group(5) == "==" else am.group(5)
                    where_aggs.append(
                        AggregationConstraint(
                            func=fn,
                            attribute=attr,
                            operator=op_sym,
                            threshold=float(am.group(6)),
                            raw_text=am.group(0).strip(),
                        )
                    )
            if has_stat_in_block and allow_statistical_evaluation:
                where_stats, stat_errs = cls._parse_stat_constraints(where_body)
                stat_parse_errors.extend(stat_errs)

        if_match = re.search(
            r"(?:^|\n)\s*IF\s*[:=]?\s*(.*?)(?=\bWHERE\b|\b(?:GROUP\s+BY|GroupBy)\b|\bTime\s*window\b|\bWindow\b|\bOPERATOR\b|\bGlobalConstr\b|$)",
            masked,
            re.IGNORECASE | re.DOTALL,
        )
        if not if_match:
            if_match = re.search(
                r"\bIF\s+(?=(?:\(|[A-Za-z][A-Za-z0-9_.\s]+\s*(?:=|!=|IN|NOT\s+IN|IS\s+(?:NOT\s+)?NULL|CONTAINS?|REGEXP|MATCHES|RANGE|>=|<=|>|<)))(.*?)(?=\bWHERE\b|\b(?:GROUP\s+BY|GroupBy)\b|\bTime\s*window\b|\bWindow\b|\bOPERATOR\b|\bGlobalConstr\b|$)",
                masked,
                re.IGNORECASE | re.DOTALL,
            )
        if if_match:
            if_body = text[if_match.start(1):if_match.end(1)].strip()
        elif "Expression:" in masked:
            expr_match = re.search(
                r"Expression\s*:\s*(.*?)(?=\b(?:GROUP\s+BY|GroupBy|Window|Time\s*window)\b|$)",
                masked,
                re.IGNORECASE | re.DOTALL,
            )
            if_body = (text[expr_match.start(1):expr_match.end(1)] if expr_match else text.split("Expression:", 1)[1]).strip()
            if not where_match:
                for am in agg_re.finditer(if_body):
                    full_call = am.group(1)
                    if full_call.upper().startswith("COUNT"):
                        is_dist = bool(am.group(2))
                        fn = "COUNT_DISTINCT" if is_dist else "COUNT"
                        attr = canonicalize_rule_attribute(am.group(3))
                    else:
                        fn = full_call.split("(", 1)[0].strip().upper()
                        attr = canonicalize_rule_attribute(am.group(4))
                    op_sym = "=" if am.group(5) == "==" else am.group(5)
                    where_aggs.append(
                        AggregationConstraint(
                            func=fn,
                            attribute=attr,
                            operator=op_sym,
                            threshold=float(am.group(6)),
                            raw_text=am.group(0).strip(),
                        )
                    )
                if_body = agg_re.sub("", if_body)
                if_body = re.sub(r"^\s*(?:AND|OR)\s+|\s+(?:AND|OR)\s*$", "", if_body, flags=re.IGNORECASE).strip()
                if_body = re.sub(r"\b(?:AND|OR)\s+(?:AND|OR)\b", "AND", if_body, flags=re.IGNORECASE).strip()
        elif (
            "DefinitionStatus: INCOMPLETE" not in text
            and not re.match(r"^\s*SELECT\b", text, re.IGNORECASE)
            and _BARE_PREDICATE_EXPR_RE.search(text)
        ):
            if_body = re.sub(
                r"\b(?:WHERE|GROUP\s+BY|GroupBy|Time\s*window|Window)\b.*$",
                "",
                text,
                flags=re.IGNORECASE | re.DOTALL,
            ).strip()
        else:
            if_body = ""

        if_root: Optional[BoolNode] = None
        branches: List[BoolNode] = []
        parse_errors: List[str] = list(stat_parse_errors)
        if if_body:
            try:
                if_root = cls._parse_bool_expr(if_body)
                branches = list(if_root.children) if if_root.op == "OR" else [if_root]
            except ValueError as exc:
                parse_errors.append(str(exc))
        return if_root, branches, where_aggs, where_stats, where_logic, group_by, parse_errors, stat_parse_errors

    @classmethod
    def parse(
        cls,
        rule_id: str,
        rule_text: str,
        *,
        resolved_dependencies: Optional[Dict[str, List[str]]] = None,
        allow_statistical_evaluation: bool = False,
        allow_cross_subpattern: bool = False,
    ) -> ExecutableRuleAST:
        text = str(rule_text or "").strip()
        ast = ExecutableRuleAST(rule_id=rule_id)
        if not text:
            ast.parse_errors.append("EMPTY_RULE_DEFINITION")
            return ast

        ast.dependency_refs = extract_rule_dependencies(text)
        res_map = resolved_dependencies or {}
        unresolved_list: List[str] = []
        unresolved_seen: Set[str] = set()
        issues: List[str] = []

        def _add_unresolved(dep_ident: str) -> None:
            if dep_ident not in unresolved_seen:
                unresolved_seen.add(dep_ident)
                unresolved_list.append(dep_ident)

        for d in ast.dependency_refs:
            ident = d["identifier"]
            if ident not in res_map or res_map.get(ident) is None:
                _add_unresolved(ident)
                continue
            if ident.startswith("Group@"):
                exp = expand_group_dependencies([ident], res_map)
                for m_ref in exp.missing_groups:
                    _add_unresolved(m_ref)
                    issues.append(f"MISSING_CHILD_GROUP:{ident}->{m_ref}")
                if exp.cycles:
                    _add_unresolved(ident)
                    for cyc in exp.cycles:
                        issues.append(f"CYCLIC_GROUP:{cyc}")
                if exp.depth_exceeded:
                    _add_unresolved(ident)
                    issues.append(f"MAX_GROUP_DEPTH_EXCEEDED:{ident}")
                if exp.member_limit_exceeded:
                    _add_unresolved(ident)
                    issues.append(f"MAX_GROUP_MEMBERS_EXCEEDED:{ident}")
                if exp.unsupported_expressions:
                    _add_unresolved(ident)
                    for uexpr in exp.unsupported_expressions:
                        issues.append(f"UNSUPPORTED_GROUP_EXPRESSION:{ident}:{uexpr}")

        ast.unresolved_dependencies = unresolved_list
        ast.dependency_issues = issues

        masked = _mask_quoted_literals(text)
        has_subpattern_hdr = bool(re.search(r"\bSubPattern\s+[A-Za-z0-9_]+\s*:", masked, re.IGNORECASE))

        for op_label, pat in _UNSUPPORTED_OPERATOR_PATTERNS:
            if allow_statistical_evaluation and op_label == "STATISTICAL_BASELINE_FUNCTION":
                continue
            if allow_cross_subpattern and has_subpattern_hdr and op_label == "CROSS_SUBPATTERN_JOIN":
                continue
            if (
                allow_cross_subpattern
                and has_subpattern_hdr
                and op_label == "TEMPORAL_SEQUENCE_FOLLOWED_BY"
                and not re.search(r"\bNOT\s+FOLLOWED[_\s]+BY\b", masked, re.IGNORECASE)
                and not re.search(r"\bABSENCE\b", masked, re.IGNORECASE)
            ):
                continue
            if pat.search(masked):
                ast.unsupported_operators.append(op_label)

        ast.time_window_seconds = _parse_window_seconds(masked)

        # Cross-subpattern parsing path when allowed and SubPattern headers exist
        if allow_cross_subpattern and has_subpattern_hdr and not ast.unsupported_operators:
            op_m = re.search(r"\bOPERATOR\s+(FOLLOWED_BY|AND|OR)\b", masked, re.IGNORECASE)
            if op_m:
                ast.subpattern_operator = op_m.group(1).upper()

            gc_m = re.search(
                r"\bGlobalConstr\s*:\s*(.*?)(?=\b(?:Time\s*window|Window|Within)\b|$)",
                masked,
                re.IGNORECASE | re.DOTALL,
            )
            if gc_m:
                gc_raw = text[gc_m.start(1):gc_m.end(1)].strip()
                for part in re.split(r"\bAND\b|;", gc_raw, flags=re.IGNORECASE):
                    jm = re.match(
                        r"^\s*([A-Za-z0-9_]+)\.([A-Za-z0-9_]+)\s*(=|!=)\s*([A-Za-z0-9_]+)\.([A-Za-z0-9_]+)\s*$",
                        part.strip(),
                    )
                    if jm:
                        ast.global_joins.append(GlobalJoinConstraint(
                            left_subpattern=jm.group(1),
                            left_attr=canonicalize_rule_attribute(jm.group(2)),
                            operator=jm.group(3),
                            right_subpattern=jm.group(4),
                            right_attr=canonicalize_rule_attribute(jm.group(5)),
                            raw_text=part.strip(),
                        ))

            sp_matches = list(re.finditer(r"\bSubPattern\s+([A-Za-z0-9_]+)\s*:", masked, re.IGNORECASE))
            for idx, spm in enumerate(sp_matches):
                sp_name = text[spm.start(1):spm.end(1)]
                body_start = spm.end()
                body_end = sp_matches[idx + 1].start() if idx + 1 < len(sp_matches) else len(text)
                raw_slice = text[body_start:body_end]
                masked_slice = masked[body_start:body_end]
                # Trim trailing OPERATOR / GlobalConstr / Time window
                cut_m = re.search(r"\b(?:OPERATOR\s+(?:FOLLOWED_BY|AND|OR)|GlobalConstr\s*:|Time\s*window|Window)\b", masked_slice, re.IGNORECASE)
                if cut_m:
                    raw_slice = raw_slice[:cut_m.start()]
                    masked_slice = masked_slice[:cut_m.start()]
                sp_if, sp_br, sp_aggs, sp_stats, sp_wlogic, sp_gb, sp_errs, _ = cls._parse_block_into(
                    raw_slice, masked_slice, allow_statistical_evaluation=allow_statistical_evaluation
                )
                ast.subpatterns.append(SubPatternSpec(
                    name=sp_name,
                    if_root=sp_if,
                    where_aggs=sp_aggs,
                    where_stats=sp_stats,
                    where_logic=sp_wlogic,
                    group_by=sp_gb,
                    branches=sp_br,
                    parse_errors=sp_errs,
                ))
                ast.parse_errors.extend(sp_errs)

            if ast.subpatterns:
                first_sp = ast.subpatterns[0]
                ast.if_root = first_sp.if_root
                ast.branches = first_sp.branches
                ast.group_by = list(first_sp.group_by)
                ast.where_aggs = list(first_sp.where_aggs)
                ast.where_stats = list(first_sp.where_stats)
            return ast

        # Single-pattern parsing path
        if_root, branches, where_aggs, where_stats, where_logic, group_by, p_errs, stat_errs = cls._parse_block_into(
            text, masked, allow_statistical_evaluation=allow_statistical_evaluation
        )
        ast.group_by = group_by
        ast.where_aggs = where_aggs
        ast.where_stats = where_stats
        ast.where_logic = where_logic
        if stat_errs:
            ast.unsupported_operators.extend(stat_errs)

        if not ast.unsupported_operators:
            ast.if_root = if_root
            ast.branches = branches
            ast.parse_errors.extend(p_errs)

        return ast

    @classmethod
    def _tokenize(cls, expr: str) -> List[str]:
        tokens: List[str] = []
        i = 0
        n = len(expr)
        while i < n:
            ch = expr[i]
            if ch.isspace():
                i += 1
                continue
            if ch in ("(", ")"):
                tokens.append(ch)
                i += 1
                continue
            # Scan until unquoted paren or standalone AND/OR/NOT keyword
            buf: List[str] = []
            in_q: Optional[str] = None
            while i < n:
                c = expr[i]
                if c in ("'", '"') and in_q is None:
                    in_q = c
                    buf.append(c)
                    i += 1
                elif c == in_q:
                    bs = 0
                    k = len(buf) - 1
                    while k >= 0 and buf[k] == "\\":
                        bs += 1
                        k -= 1
                    if bs % 2 == 0:
                        in_q = None
                    buf.append(c)
                    i += 1
                elif in_q is None and c in ("(", ")"):
                    buf_str_upper = "".join(buf).upper()
                    # Preserve balanced (...) belonging to IN (...), NOT IN (...), BETWEEN (...), or NOT BETWEEN (...)
                    if c == "(" and re.search(r"\b(?:(?:NOT\s+)?IN|(?:NOT\s+)?BETWEEN)\s*$", buf_str_upper):
                        depth = 0
                        inner_q: Optional[str] = None
                        inner_bs = 0
                        while i < n:
                            lc = expr[i]
                            if inner_q is None:
                                if lc in ("'", '"'):
                                    inner_q = lc
                                elif lc == "(":
                                    depth += 1
                                elif lc == ")":
                                    depth -= 1
                                inner_bs = 0
                            else:
                                if lc == "\\":
                                    inner_bs += 1
                                else:
                                    if lc == inner_q and (inner_bs % 2 == 0):
                                        inner_q = None
                                    inner_bs = 0
                            buf.append(lc)
                            i += 1
                            if inner_q is None and depth == 0:
                                break
                        continue
                    # Preserve parentheses belonging to an unquoted REGEXP / NOT REGEXP / MATCHES pattern on the RHS
                    if c == "(" and re.search(r"\b(?:NOT\s+REGEXP|REGEXP|MATCHES)\s+\S*$", buf_str_upper):
                        depth = 0
                        while i < n:
                            rc = expr[i]
                            if rc == "(":
                                depth += 1
                            elif rc == ")":
                                if depth <= 0:
                                    # Closing paren belongs to outer Boolean group, not regex!
                                    break
                                depth -= 1
                            elif rc in ("\r", "\n") and depth <= 0:
                                break
                            elif rc.isspace() and depth <= 0:
                                break
                            buf.append(rc)
                            i += 1
                        continue
                    break
                elif in_q is None:
                    rem = expr[i:]
                    kw_m = re.match(r"^(AND|OR|NOT)(?=\s|\(|$)", rem, re.IGNORECASE)
                    if kw_m and (i == 0 or expr[i - 1].isspace() or expr[i - 1] in ("(", ")")):
                        kw = kw_m.group(1).upper()
                        if kw == "NOT" and re.match(r"^NOT\s+(?:IN|REGEXP|CONTAINS?|BETWEEN)\b", rem, re.IGNORECASE):
                            buf.append(rem[:3])
                            i += 3
                            continue
                        if kw == "NOT" and buf and "".join(buf).strip().upper().endswith("IS"):
                            buf.append(rem[:3])
                            i += 3
                            continue
                        if buf and "".join(buf).strip():
                            tokens.append("".join(buf).strip())
                            buf = []
                        tokens.append(kw)
                        i += len(kw)
                        break
                    buf.append(c)
                    i += 1
                else:
                    buf.append(c)
                    i += 1
            if buf:
                s = "".join(buf).strip()
                if s:
                    tokens.append(s)
        return tokens

    @classmethod
    def _parse_bool_expr(cls, expr: str) -> BoolNode:
        tokens = cls._tokenize(expr)
        if not tokens:
            raise ValueError("Empty boolean expression")
        pos = [0]

        def peek() -> Optional[str]:
            return tokens[pos[0]] if pos[0] < len(tokens) else None

        def consume() -> str:
            t = tokens[pos[0]]
            pos[0] += 1
            return t

        def parse_or() -> BoolNode:
            left = parse_and()
            children = [left]
            while peek() == "OR":
                consume()
                children.append(parse_and())
            return children[0] if len(children) == 1 else BoolNode(op="OR", children=children)

        def parse_and() -> BoolNode:
            left = parse_not()
            children = [left]
            while peek() == "AND":
                consume()
                children.append(parse_not())
            return children[0] if len(children) == 1 else BoolNode(op="AND", children=children)

        def parse_not() -> BoolNode:
            if peek() == "NOT":
                consume()
                return BoolNode(op="NOT", children=[parse_not()])
            return parse_primary()

        def parse_primary() -> BoolNode:
            tok = peek()
            if tok == "(":
                consume()
                node = parse_or()
                if peek() != ")":
                    raise ValueError("Unbalanced parentheses in IF expression")
                consume()
                return node
            if tok is None or tok in (")", "AND", "OR"):
                raise ValueError(f"Unexpected token '{tok}' in IF expression")
            raw_pred = consume()
            return cls._parse_predicate(raw_pred)

        root = parse_or()
        if pos[0] < len(tokens):
            raise ValueError(f"Unexpected trailing token '{tokens[pos[0]]}'")
        return root

    @classmethod
    def _parse_predicate(cls, raw_pred: str) -> BoolNode:
        m = cls._OP_PATTERN.match(raw_pred.strip())
        if not m:
            raise ValueError(f"Unparseable predicate '{raw_pred}'")
        attr = canonicalize_rule_attribute(m.group("attr"))
        op_token = m.group("op_word") or m.group("op_sym") or ""
        op_raw = re.sub(r"\s+", " ", op_token.upper().strip())
        op_map = {
            "=": "EQUALS",
            "==": "EQUALS",
            "!=": "NOT_EQUALS",
            ">": "GREATER_THAN",
            ">=": "GREATER_THAN_OR_EQUAL",
            "<": "LESS_THAN",
            "<=": "LESS_THAN_OR_EQUAL",
            "IS NULL": "IS_NULL",
            "IS NOT NULL": "IS_NOT_NULL",
            "IN": "IN",
            "NOT IN": "NOT_IN",
            "CONTAIN": "CONTAINS",
            "CONTAINS": "CONTAINS",
            "NOT CONTAIN": "NOT_CONTAINS",
            "NOT CONTAINS": "NOT_CONTAINS",
            "REGEXP": "REGEXP",
            "NOT REGEXP": "NOT_REGEXP",
            "MATCHES": "REGEXP",
            "RANGE": "RANGE",
            "BETWEEN": "RANGE",
            "NOT BETWEEN": "NOT_RANGE",
        }
        op_norm = op_map.get(op_raw, op_raw)
        rhs = (m.group("rhs_word") if m.group("op_word") else m.group("rhs_sym")) or ""
        rhs = rhs.strip()
        dep_refs_found = [gm.group(0) for gm in _GROUP_REF_RE.finditer(rhs)]
        dep_ref: Optional[str] = dep_refs_found[0] if dep_refs_found else None
        if op_norm in ("IS_NULL", "IS_NOT_NULL"):
            vals: List[str] = []
        elif op_norm in ("IN", "NOT_IN"):
            vals = _split_top_level_commas(rhs.strip("()[]"))
        elif op_norm in ("RANGE", "NOT_RANGE"):
            vals = [x.strip() for x in re.split(r"\s+TO\s+|,", rhs.strip("()[]"), flags=re.IGNORECASE) if x.strip()]
        elif op_norm in ("REGEXP", "NOT_REGEXP"):
            inner = rhs.strip()
            if inner.startswith("(") and inner.endswith(")") and not inner.startswith("(?"):
                depth = 0
                wrapped_single = True
                for idx, ch in enumerate(inner):
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
                        if depth == 0 and idx < len(inner) - 1:
                            wrapped_single = False
                            break
                if wrapped_single and depth == 0:
                    inner = inner[1:-1].strip()
            vals = [inner.strip("\"'")]
        else:
            vals = [rhs.strip("\"'")]
        return BoolNode(
            op="PREDICATE",
            attribute=attr,
            operator=op_norm,
            values=vals,
            dependency_ref=dep_ref,
            raw_text=raw_pred.strip(),
        )

    @classmethod
    def to_ast_dict(cls, ast: ExecutableRuleAST) -> Dict[str, Any]:
        def _node_to_dict(n: Optional[BoolNode]) -> Optional[Dict[str, Any]]:
            if n is None:
                return None
            return {
                "op": n.op,
                "attribute": n.attribute,
                "operator": n.operator,
                "values": list(n.values),
                "dependency_ref": n.dependency_ref,
                "raw_text": n.raw_text,
                "children": [_node_to_dict(c) for c in n.children],
            }

        return {
            "rule_id": ast.rule_id,
            "semantic_support": ast.semantic_support.value,
            "time_window_seconds": ast.time_window_seconds,
            "group_by": list(ast.group_by),
            "where_aggs": [
                {
                    "func": a.func,
                    "attribute": a.attribute,
                    "operator": a.operator,
                    "threshold": a.threshold,
                    "raw_text": a.raw_text,
                }
                for a in ast.where_aggs
            ],
            "where_logic": ast.where_logic,
            "if_root": _node_to_dict(ast.if_root),
            "unsupported_operators": list(ast.unsupported_operators),
            "parse_errors": list(ast.parse_errors),
            "dependency_refs": list(ast.dependency_refs),
            "unresolved_dependencies": list(ast.unresolved_dependencies),
        }


_IP_PROTO_NAME_TO_NUM: Dict[str, str] = {
    "icmp": "1",
    "tcp": "6",
    "udp": "17",
    "gre": "47",
    "esp": "50",
    "ah": "51",
    "ipv6-icmp": "58",
    "icmpv6": "58",
}


def _normalize_ip_protocol_value(raw_val: Any) -> Optional[str]:
    if raw_val is None:
        return None
    s = str(raw_val).strip()
    if not s:
        return None
    m = re.match(r"^(\d+)\b", s)
    if m:
        return m.group(1)
    mapped = _IP_PROTO_NAME_TO_NUM.get(s.lower())
    return mapped if mapped is not None else s


def _resolve_event_attr(event: NormalizedEventEvidence, attr: str) -> Any:
    """Resolves a canonical rule attribute against NormalizedEventEvidence or aliased raw_attributes."""
    canon_target = canonicalize_rule_attribute(attr)
    if canon_target == "ip_protocol":
        for k, v in event.raw_attributes.items():
            ck = canonicalize_rule_attribute(k)
            if k == attr or ck in ("ip_protocol", "protocol"):
                norm = _normalize_ip_protocol_value(v)
                if norm is not None:
                    return norm
        if getattr(event, "protocol", None) is not None:
            return _normalize_ip_protocol_value(event.protocol)
        return None
    if hasattr(event, canon_target):
        val = getattr(event, canon_target, None)
        if val is not None:
            return val
    if hasattr(event, attr):
        val = getattr(event, attr, None)
        if val is not None:
            return val
    if attr in event.raw_attributes:
        return event.raw_attributes.get(attr)
    if canon_target in event.raw_attributes:
        return event.raw_attributes.get(canon_target)
    for k, v in event.raw_attributes.items():
        if k == attr or canonicalize_rule_attribute(k) == canon_target:
            return v
    return None


def _eval_ip_membership_3vl(
    obs_str: str,
    expected_items: List[str],
    *,
    has_unknown_item: bool,
    negate: bool,
) -> ThreeValuedStatus:
    """
    Typed IPv4/IPv6/CIDR/IP-range membership evaluation under strict 3VL semantics.
    If observed IP is malformed -> UNKNOWN (for both IN and NOT_IN).
    If any item matches -> SATISFIED (IN) / NOT_SATISFIED (NOT_IN) even with partial unknowns.
    If no item matches and any entry is malformed or an unexpanded group exists -> UNKNOWN.
    """
    try:
        obs_ip = ipaddress.ip_address(obs_str)
    except ValueError:
        return ThreeValuedStatus.UNKNOWN

    matched = False
    any_invalid = False
    for raw_entry in expected_items:
        matcher, err = parse_ip_member_matcher(raw_entry)
        if err is not None or matcher is None:
            any_invalid = True
            continue
        if _ip_matches_parsed(obs_ip, matcher):
            matched = True
            break

    if matched:
        in_status = ThreeValuedStatus.SATISFIED
    elif any_invalid or has_unknown_item:
        in_status = ThreeValuedStatus.UNKNOWN
    else:
        in_status = ThreeValuedStatus.NOT_SATISFIED

    return three_val_not(in_status) if negate else in_status


def _select_typed_dependency_members(
    items: List[str],
    attr: str,
    resolved_dependencies: Optional[Dict[str, Optional[List[str]]]],
    resolved_dependency_metadata: Optional[Dict[str, Dict[str, Any]]] = None,
    expansion_cache: Optional[Dict[Tuple[str, Tuple[str, ...]], Tuple[GroupExpansionResult, str]]] = None,
) -> Tuple[GroupExpansionResult, str]:
    """Selects membership projection by correlation rule attribute and expands boundedly with optional per-call cache."""
    norm_attr = canonicalize_rule_attribute(attr).lower()
    want_ip = is_ip_attribute(norm_attr)
    want_app_pkg = norm_attr in ("app_name", "app_package", "service", "application", "processname")
    mode = "host_ips" if want_ip else ("app_packages" if want_app_pkg else "default")

    cache_key = (mode, tuple(str(i) for i in items))
    if expansion_cache is not None and cache_key in expansion_cache:
        return expansion_cache[cache_key]

    meta_map = resolved_dependency_metadata or {}
    effective_map: Optional[Dict[str, Optional[List[str]]]] = resolved_dependencies
    selected_type = "members"

    if meta_map and resolved_dependencies is not None:
        patched: Optional[Dict[str, Optional[List[str]]]] = None
        for raw_v in items:
            m = _GROUP_REF_RE.search(str(raw_v or ""))
            if not m:
                continue
            gid = m.group(0)
            dep_meta = meta_map.get(gid) or {}
            gtype = str(dep_meta.get("group_type") or dep_meta.get("dependency_type") or "").upper()
            if gtype == "APPLICATION_GROUP" or "APP_" in gid.upper():
                if want_ip and "host_ips" in dep_meta:
                    if patched is None:
                        patched = dict(resolved_dependencies)
                    patched[gid] = list(dep_meta.get("host_ips") or [])
                    selected_type = "host_ips"
                elif not want_ip and dep_meta.get("app_packages"):
                    if patched is None:
                        patched = dict(resolved_dependencies)
                    patched[gid] = list(dep_meta.get("app_packages") or [])
                    selected_type = "app_packages"
        if patched is not None:
            effective_map = patched

    exp = expand_group_dependencies(items, effective_map)
    res = (exp, selected_type)
    if expansion_cache is not None:
        expansion_cache[cache_key] = res
    return res


def _eval_predicate_3vl(
    node: BoolNode,
    event: NormalizedEventEvidence,
    *,
    raw_compatibility_mode: bool = False,
    resolved_dependencies: Optional[Dict[str, List[str]]] = None,
    resolved_dependency_metadata: Optional[Dict[str, Dict[str, Any]]] = None,
    expansion_cache: Optional[Dict[Tuple[str, Tuple[str, ...]], Tuple[GroupExpansionResult, str]]] = None,
    exp_set_cache: Optional[Dict[Tuple[str, Tuple[str, ...]], FrozenSet[str]]] = None,
) -> ThreeValuedStatus:
    attr = node.attribute or ""
    op = node.operator or ""
    expected_vals = list(node.values)
    has_unknown_dep = False
    exp_mode = "literal"

    # External Group@ dependency: NEVER treat literal Group@PH_SYS_* name as a matchable string!
    if node.dependency_ref or any(_GROUP_REF_RE.search(v) for v in expected_vals):
        expansion, exp_mode = _select_typed_dependency_members(
            expected_vals,
            attr,
            resolved_dependencies,
            resolved_dependency_metadata,
            expansion_cache=expansion_cache,
        )
        expected_vals = expansion.members
        has_unknown_dep = expansion.has_unknown

    val = _resolve_event_attr(event, attr)
    # Check normalized_event_type vs raw compatibility
    if attr == "normalized_event_type" and val is None:
        if not raw_compatibility_mode:
            return ThreeValuedStatus.UNKNOWN
        if has_unknown_dep and not expected_vals:
            return ThreeValuedStatus.UNKNOWN
        # In raw compatibility mode: check whether raw_event_type / firewall_action contradicts or aligns
        raw_et = str(event.raw_event_type or "").strip().lower()
        act = str(event.firewall_action or "").strip().lower()
        exp_lower = [e.lower() for e in expected_vals]
        wants_denied = any("denied" in e or "block" in e or "violation" in e for e in exp_lower)
        wants_permitted = any("permitted" in e or "allow" in e for e in exp_lower)
        if wants_denied and (raw_et in _RAW_DENIED_WEB_COMPAT or act in _RAW_DENIED_WEB_COMPAT):
            return ThreeValuedStatus.SATISFIED if op in ("IN", "EQUALS") else ThreeValuedStatus.NOT_SATISFIED
        if wants_denied and (raw_et in _RAW_PERMITTED_WEB_COMPAT or act in _RAW_PERMITTED_WEB_COMPAT):
            return ThreeValuedStatus.NOT_SATISFIED if op in ("IN", "EQUALS") else ThreeValuedStatus.SATISFIED
        if wants_permitted and (raw_et in _RAW_PERMITTED_WEB_COMPAT or act in _RAW_PERMITTED_WEB_COMPAT):
            return ThreeValuedStatus.SATISFIED if op in ("IN", "EQUALS") else ThreeValuedStatus.NOT_SATISFIED
        if wants_permitted and (raw_et in _RAW_DENIED_WEB_COMPAT or act in _RAW_DENIED_WEB_COMPAT):
            return ThreeValuedStatus.NOT_SATISFIED if op in ("IN", "EQUALS") else ThreeValuedStatus.SATISFIED
        return ThreeValuedStatus.UNKNOWN

    # Handle IS_NULL / IS_NOT_NULL using explicit field_availability when available
    fstate = event.field_availability.get(attr)
    if op == "IS_NULL":
        if val is not None:
            return ThreeValuedStatus.NOT_SATISFIED
        if fstate and fstate.value in ("EXPLICIT_NULL", "EMPTY", "MISSING"):
            return ThreeValuedStatus.SATISFIED
        return ThreeValuedStatus.UNKNOWN
    if op == "IS_NOT_NULL":
        if val is not None and str(val).strip() != "":
            return ThreeValuedStatus.SATISFIED
        if fstate and fstate.value in ("EXPLICIT_NULL", "EMPTY", "MISSING"):
            return ThreeValuedStatus.NOT_SATISFIED
        return ThreeValuedStatus.UNKNOWN

    if val is None or (fstate and fstate.value in ("INVALID", "UNVERIFIED", "CONFLICTING", "MISSING", "EXPLICIT_NULL", "EMPTY")):
        return ThreeValuedStatus.UNKNOWN

    obs_str = str(val).strip()
    obs_l = obs_str.lower()

    set_key = (exp_mode, tuple(node.values))
    if exp_set_cache is not None and set_key in exp_set_cache:
        exp_set = exp_set_cache[set_key]
    else:
        exp_set = frozenset(e.strip().lower() for e in expected_vals)
        if exp_set_cache is not None:
            exp_set_cache[set_key] = exp_set

    if op in ("IN", "NOT_IN"):
        if is_ip_attribute(attr):
            return _eval_ip_membership_3vl(
                obs_str,
                expected_vals,
                has_unknown_item=has_unknown_dep,
                negate=(op == "NOT_IN"),
            )
        matched = obs_l in exp_set
        if matched:
            in_status = ThreeValuedStatus.SATISFIED
        elif has_unknown_dep:
            in_status = ThreeValuedStatus.UNKNOWN
        else:
            in_status = ThreeValuedStatus.NOT_SATISFIED
        return three_val_not(in_status) if op == "NOT_IN" else in_status

    if op in ("EQUALS", "NOT_EQUALS"):
        if has_unknown_dep:
            return ThreeValuedStatus.UNKNOWN
        if not expected_vals:
            if node.dependency_ref:
                return ThreeValuedStatus.NOT_SATISFIED if op == "EQUALS" else ThreeValuedStatus.SATISFIED
            return ThreeValuedStatus.UNKNOWN
        if is_ip_attribute(attr):
            try:
                obs_ip = ipaddress.ip_address(obs_str)
                exp_ip = ipaddress.ip_address(expected_vals[0].strip())
                eq = obs_ip.version == exp_ip.version and obs_ip == exp_ip
                return ThreeValuedStatus.SATISFIED if (eq if op == "EQUALS" else not eq) else ThreeValuedStatus.NOT_SATISFIED
            except ValueError:
                return ThreeValuedStatus.UNKNOWN
        eq = obs_l == expected_vals[0].strip().lower()
        return ThreeValuedStatus.SATISFIED if (eq if op == "EQUALS" else not eq) else ThreeValuedStatus.NOT_SATISFIED

    if op == "CONTAINS":
        if not expected_vals:
            return ThreeValuedStatus.UNKNOWN if has_unknown_dep else ThreeValuedStatus.NOT_SATISFIED
        if any(e in obs_l for e in exp_set):
            return ThreeValuedStatus.SATISFIED
        return ThreeValuedStatus.UNKNOWN if has_unknown_dep else ThreeValuedStatus.NOT_SATISFIED
    if op == "NOT_CONTAINS":
        if not expected_vals:
            return ThreeValuedStatus.UNKNOWN if has_unknown_dep else ThreeValuedStatus.SATISFIED
        if any(e in obs_l for e in exp_set):
            return ThreeValuedStatus.NOT_SATISFIED
        return ThreeValuedStatus.UNKNOWN if has_unknown_dep else ThreeValuedStatus.SATISFIED
    if op == "REGEXP":
        pat_str = expected_vals[0] if expected_vals else ""
        if not pat_str or len(pat_str) > 512:
            return ThreeValuedStatus.UNKNOWN
        try:
            return ThreeValuedStatus.SATISFIED if re.search(pat_str, obs_str, re.IGNORECASE) else ThreeValuedStatus.NOT_SATISFIED
        except re.error:
            return ThreeValuedStatus.UNKNOWN
    if op == "NOT_REGEXP":
        pat_str = expected_vals[0] if expected_vals else ""
        if not pat_str or len(pat_str) > 512:
            return ThreeValuedStatus.UNKNOWN
        try:
            return ThreeValuedStatus.NOT_SATISFIED if re.search(pat_str, obs_str, re.IGNORECASE) else ThreeValuedStatus.SATISFIED
        except re.error:
            return ThreeValuedStatus.UNKNOWN

    # Numeric & IP range comparisons
    if op in ("RANGE", "NOT_RANGE") and len(expected_vals) >= 2:
        if is_ip_attribute(attr):
            try:
                obs_ip = ipaddress.ip_address(obs_str)
                lo_ip = ipaddress.ip_address(expected_vals[0].strip())
                hi_ip = ipaddress.ip_address(expected_vals[1].strip())
            except ValueError:
                return ThreeValuedStatus.UNKNOWN
            if not (obs_ip.version == lo_ip.version == hi_ip.version) or int(lo_ip) > int(hi_ip):
                return ThreeValuedStatus.UNKNOWN
            in_rng = int(lo_ip) <= int(obs_ip) <= int(hi_ip)
            return ThreeValuedStatus.SATISFIED if (in_rng if op == "RANGE" else not in_rng) else ThreeValuedStatus.NOT_SATISFIED
        try:
            obs_ip = ipaddress.ip_address(obs_str)
            lo_ip = ipaddress.ip_address(expected_vals[0].strip())
            hi_ip = ipaddress.ip_address(expected_vals[1].strip())
            if not (obs_ip.version == lo_ip.version == hi_ip.version) or int(lo_ip) > int(hi_ip):
                return ThreeValuedStatus.UNKNOWN
            in_rng = int(lo_ip) <= int(obs_ip) <= int(hi_ip)
            return ThreeValuedStatus.SATISFIED if (in_rng if op == "RANGE" else not in_rng) else ThreeValuedStatus.NOT_SATISFIED
        except ValueError:
            pass
    try:
        num_obs = float(obs_str)
        if op in ("RANGE", "NOT_RANGE") and len(expected_vals) >= 2:
            lo, hi = float(expected_vals[0]), float(expected_vals[1])
            if lo > hi:
                return ThreeValuedStatus.UNKNOWN
            in_rng = lo <= num_obs <= hi
            return ThreeValuedStatus.SATISFIED if (in_rng if op == "RANGE" else not in_rng) else ThreeValuedStatus.NOT_SATISFIED
        num_exp = float(expected_vals[0])
        if op == "GREATER_THAN":
            return ThreeValuedStatus.SATISFIED if num_obs > num_exp else ThreeValuedStatus.NOT_SATISFIED
        if op == "GREATER_THAN_OR_EQUAL":
            return ThreeValuedStatus.SATISFIED if num_obs >= num_exp else ThreeValuedStatus.NOT_SATISFIED
        if op == "LESS_THAN":
            return ThreeValuedStatus.SATISFIED if num_obs < num_exp else ThreeValuedStatus.NOT_SATISFIED
        if op == "LESS_THAN_OR_EQUAL":
            return ThreeValuedStatus.SATISFIED if num_obs <= num_exp else ThreeValuedStatus.NOT_SATISFIED
    except (ValueError, TypeError):
        return ThreeValuedStatus.UNKNOWN

    return ThreeValuedStatus.UNKNOWN


def eval_ast_3vl(
    node: BoolNode,
    event: NormalizedEventEvidence,
    *,
    raw_compatibility_mode: bool = False,
    resolved_dependencies: Optional[Dict[str, List[str]]] = None,
    resolved_dependency_metadata: Optional[Dict[str, Dict[str, Any]]] = None,
    expansion_cache: Optional[Dict[Tuple[str, Tuple[str, ...]], Tuple[GroupExpansionResult, str]]] = None,
    exp_set_cache: Optional[Dict[Tuple[str, Tuple[str, ...]], FrozenSet[str]]] = None,
) -> ThreeValuedStatus:
    if node.op == "PREDICATE":
        return _eval_predicate_3vl(
            node,
            event,
            raw_compatibility_mode=raw_compatibility_mode,
            resolved_dependencies=resolved_dependencies,
            resolved_dependency_metadata=resolved_dependency_metadata,
            expansion_cache=expansion_cache,
            exp_set_cache=exp_set_cache,
        )
    if node.op == "NOT":
        return three_val_not(
            eval_ast_3vl(
                node.children[0],
                event,
                raw_compatibility_mode=raw_compatibility_mode,
                resolved_dependencies=resolved_dependencies,
                resolved_dependency_metadata=resolved_dependency_metadata,
                expansion_cache=expansion_cache,
                exp_set_cache=exp_set_cache,
            )
        )
    if node.op == "AND":
        acc = ThreeValuedStatus.SATISFIED
        for ch in node.children:
            acc = three_val_and(
                acc,
                eval_ast_3vl(
                    ch,
                    event,
                    raw_compatibility_mode=raw_compatibility_mode,
                    resolved_dependencies=resolved_dependencies,
                    resolved_dependency_metadata=resolved_dependency_metadata,
                    expansion_cache=expansion_cache,
                    exp_set_cache=exp_set_cache,
                ),
            )
        return acc
    if node.op == "OR":
        acc = ThreeValuedStatus.NOT_SATISFIED
        for ch in node.children:
            acc = three_val_or(
                acc,
                eval_ast_3vl(
                    ch,
                    event,
                    raw_compatibility_mode=raw_compatibility_mode,
                    resolved_dependencies=resolved_dependencies,
                    resolved_dependency_metadata=resolved_dependency_metadata,
                    expansion_cache=expansion_cache,
                    exp_set_cache=exp_set_cache,
                ),
            )
        return acc
    return ThreeValuedStatus.UNKNOWN


def _collect_dependency_predicate_nodes(node: Optional[BoolNode]) -> List[BoolNode]:
    if node is None:
        return []
    if node.op == "PREDICATE":
        if node.dependency_ref or any(_GROUP_REF_RE.search(str(v or "")) for v in node.values):
            return [node]
        return []
    out: List[BoolNode] = []
    for ch in node.children:
        out.extend(_collect_dependency_predicate_nodes(ch))
    return out


def _summarize_dependency_predicates(
    if_root: Optional[BoolNode],
    events: List[NormalizedEventEvidence],
    *,
    resolved_dependencies: Optional[Dict[str, List[str]]],
    resolved_dependency_metadata: Optional[Dict[str, Dict[str, Any]]],
    expansion_cache: Dict[Tuple[str, Tuple[str, ...]], Tuple[GroupExpansionResult, str]],
    exp_set_cache: Dict[Tuple[str, Tuple[str, ...]], FrozenSet[str]],
) -> List[Dict[str, Any]]:
    """Produces compact incident-level dependency predicate summaries without dumping large member lists."""
    dep_nodes = _collect_dependency_predicate_nodes(if_root)
    if not dep_nodes:
        return []
    summaries: List[Dict[str, Any]] = []
    seen_pred: Set[Tuple[Optional[str], Optional[str], Optional[str], Tuple[str, ...]]] = set()
    meta_map = resolved_dependency_metadata or {}
    for pnode in dep_nodes:
        pk = (pnode.dependency_ref, pnode.attribute, pnode.operator, tuple(str(v) for v in pnode.values))
        if pk in seen_pred:
            continue
        seen_pred.add(pk)
        exp, sel_type = _select_typed_dependency_members(
            list(pnode.values),
            pnode.attribute or "",
            resolved_dependencies,
            resolved_dependency_metadata,
            expansion_cache=expansion_cache,
        )
        sat_cnt = 0
        not_sat_cnt = 0
        unk_cnt = 0
        obs_samples: List[str] = []
        obs_seen: Set[str] = set()
        for ev in events:
            st = _eval_predicate_3vl(
                pnode,
                ev,
                raw_compatibility_mode=False,
                resolved_dependencies=resolved_dependencies,
                resolved_dependency_metadata=resolved_dependency_metadata,
                expansion_cache=expansion_cache,
                exp_set_cache=exp_set_cache,
            )
            if st == ThreeValuedStatus.SATISFIED:
                sat_cnt += 1
            elif st == ThreeValuedStatus.NOT_SATISFIED:
                not_sat_cnt += 1
            else:
                unk_cnt += 1
            if len(obs_samples) < 5:
                v = _resolve_event_attr(ev, pnode.attribute or "")
                if v is not None:
                    sv = str(v).strip()
                    if sv and sv not in obs_seen:
                        obs_seen.add(sv)
                        obs_samples.append(sv[:120])

        dep_idents: List[str] = []
        seen_gid: Set[str] = set()
        for raw_v in pnode.values:
            gm = _GROUP_REF_RE.search(str(raw_v or ""))
            if gm and gm.group(0) not in seen_gid:
                seen_gid.add(gm.group(0))
                dep_idents.append(gm.group(0))
        if not dep_idents:
            fallback_id = pnode.dependency_ref or (pnode.values[0] if pnode.values else "")
            if fallback_id:
                dep_idents = [fallback_id]
        dep_ident = dep_idents[0] if dep_idents else ""
        d_meta = meta_map.get(dep_ident) or {}

        per_dependency: List[Dict[str, Any]] = []
        for gid in dep_idents:
            g_meta = meta_map.get(gid) or {}
            ind_exp, ind_sel_type = _select_typed_dependency_members(
                [gid],
                pnode.attribute or "",
                resolved_dependencies,
                resolved_dependency_metadata,
                expansion_cache=expansion_cache,
            )
            ind_status = g_meta.get("verification_status") or (
                "VERIFIED_EMPTY" if (not ind_exp.has_unknown and len(ind_exp.members) == 0)
                else ("VERIFIED_COMPLETE" if not ind_exp.has_unknown else "UNRESOLVED")
            )
            ind_entry: Dict[str, Any] = {
                "dependency_identifier": gid,
                "selected_membership_type": ind_sel_type,
                "resolved_member_count": len(ind_exp.members),
                "verification_status": ind_status,
            }
            if isinstance(g_meta.get("app_packages"), list):
                ind_entry["app_package_count"] = len(g_meta["app_packages"])
            if "host_ips" in g_meta and isinstance(g_meta.get("host_ips"), list):
                ind_entry["host_ip_count"] = len(g_meta["host_ips"])
            per_dependency.append(ind_entry)

        if len(per_dependency) > 1:
            combined_status = (
                "UNRESOLVED"
                if any(pd["verification_status"] == "UNRESOLVED" for pd in per_dependency)
                else ("VERIFIED_EMPTY" if (not exp.has_unknown and len(exp.members) == 0) else "VERIFIED_COMPLETE")
            )
        else:
            combined_status = (
                per_dependency[0]["verification_status"]
                if per_dependency
                else (
                    d_meta.get("verification_status")
                    or (
                        "VERIFIED_EMPTY" if (not exp.has_unknown and len(exp.members) == 0)
                        else ("VERIFIED_COMPLETE" if not exp.has_unknown else "UNRESOLVED")
                    )
                )
            )

        if unk_cnt > 0 and sat_cnt == 0:
            agg = ThreeValuedStatus.UNKNOWN.value
        elif sat_cnt > 0 and not_sat_cnt == 0 and unk_cnt == 0:
            agg = ThreeValuedStatus.SATISFIED.value
        elif not_sat_cnt > 0 and sat_cnt == 0 and unk_cnt == 0:
            agg = ThreeValuedStatus.NOT_SATISFIED.value
        elif sat_cnt > 0:
            agg = "PARTIALLY_SATISFIED"
        else:
            agg = ThreeValuedStatus.UNKNOWN.value

        summaries.append({
            "dependency_identifier": dep_ident,
            "dependency_identifiers": dep_idents,
            "is_multi_group_predicate": len(dep_idents) > 1,
            "per_dependency": per_dependency,
            "combined_union_member_count": len(exp.members),
            "attribute": pnode.attribute,
            "operator": pnode.operator,
            "selected_membership_type": sel_type,
            "resolved_member_count": len(exp.members),
            "verification_status": combined_status,
            "observed_values_sample": obs_samples,
            "satisfied_events": sat_cnt,
            "not_satisfied_events": not_sat_cnt,
            "unknown_events": unk_cnt,
            "aggregate_status": agg,
        })
    return summaries


def _compare_numeric_agg(val: float, op: str, threshold: float) -> ThreeValuedStatus:
    if op == ">=":
        return ThreeValuedStatus.SATISFIED if val >= threshold else ThreeValuedStatus.NOT_SATISFIED
    if op == ">":
        return ThreeValuedStatus.SATISFIED if val > threshold else ThreeValuedStatus.NOT_SATISFIED
    if op == "<=":
        return ThreeValuedStatus.SATISFIED if val <= threshold else ThreeValuedStatus.NOT_SATISFIED
    if op == "<":
        return ThreeValuedStatus.SATISFIED if val < threshold else ThreeValuedStatus.NOT_SATISFIED
    if op in ("=", "=="):
        return ThreeValuedStatus.SATISFIED if val == threshold else ThreeValuedStatus.NOT_SATISFIED
    if op == "!=":
        return ThreeValuedStatus.SATISFIED if val != threshold else ThreeValuedStatus.NOT_SATISFIED
    return ThreeValuedStatus.UNKNOWN


class DeterministicRuleEngine:
    """
    Executes parsed FortiSIEM rules deterministically using three-valued logic,
    mandatory execution order (filter -> group -> window -> aggregate -> bounds),
    and strict separation of supplied-event reproduction vs original trigger validity.
    """

    @classmethod
    def execute_rule(
        cls,
        *,
        rule_id: str,
        rule_version: str,
        rule_text: str,
        events: List[NormalizedEventEvidence],
        population_completeness: PopulationCompletenessResult,
        contract_approval_status: str = "PROVISIONAL",
        rule_definition_hash: Optional[str] = None,
        math_summary: Optional[Dict[str, Any]] = None,
        resolved_dependencies: Optional[Dict[str, List[str]]] = None,
        resolved_dependency_metadata: Optional[Dict[str, Dict[str, Any]]] = None,
        historical_version_status: Optional[str] = None,
        historical_baselines: Optional[Dict[str, Any]] = None,
    ) -> CorrelationExecutionResult:
        ast = RuleExpressionParser.parse(
            rule_id=rule_id,
            rule_text=rule_text,
            resolved_dependencies=resolved_dependencies,
            allow_statistical_evaluation=True,
            allow_cross_subpattern=True,
        )
        r_hash = rule_definition_hash or canonical_sha256(rule_text or rule_id)
        ms = math_summary or {}

        if ast.unsupported_operators or ast.parse_errors or (
            ast.if_root is None and not ast.where_aggs and not ast.where_stats and not ast.subpatterns
        ):
            return CorrelationExecutionResult(
                evaluator_version=EVALUATOR_VERSION,
                rule_id=rule_id,
                rule_version=rule_version,
                rule_definition_hash=r_hash,
                rule_semantic_support=SemanticSupportStatus.UNSUPPORTED,
                contract_approval_status=contract_approval_status,
                unsupported_operators=list(ast.unsupported_operators or ast.parse_errors),
                unresolved_dependencies=list(ast.unresolved_dependencies),
                deterministic_status="UNSUPPORTED_RULE",
                historical_version_status=historical_version_status,
                confirmed_normalized_event_filter=ThreeValuedStatus.UNKNOWN,
                supplied_event_rule_reproduction=ThreeValuedStatus.UNKNOWN,
                original_fortisiem_trigger_validity=ThreeValuedStatus.UNKNOWN,
                detection_objective_assessment="UNSUPPORTED_RULE_SEMANTICS",
                evidence_population_completeness=population_completeness.status,
                qualifying_bounds=QualifyingCountBounds(
                    observed_event_count=len(events),
                    observed_distinct_source_count=len({e.source_ip for e in events if e.source_ip is not None}),
                ),
                time_window_seconds=ast.time_window_seconds,
                deterministic_summary=ms,
            )

        if ast.unresolved_dependencies:
            return CorrelationExecutionResult(
                evaluator_version=EVALUATOR_VERSION,
                rule_id=rule_id,
                rule_version=rule_version,
                rule_definition_hash=r_hash,
                rule_semantic_support=SemanticSupportStatus.PARTIAL,
                contract_approval_status=contract_approval_status,
                unsupported_operators=[],
                unresolved_dependencies=list(ast.unresolved_dependencies),
                deterministic_status="UNRESOLVED_DEPENDENCY",
                historical_version_status=historical_version_status,
                confirmed_normalized_event_filter=ThreeValuedStatus.UNKNOWN,
                supplied_event_rule_reproduction=ThreeValuedStatus.UNKNOWN,
                original_fortisiem_trigger_validity=ThreeValuedStatus.UNKNOWN,
                detection_objective_assessment="UNRESOLVED_EXTERNAL_DEPENDENCIES",
                evidence_population_completeness=population_completeness.status,
                qualifying_bounds=QualifyingCountBounds(
                    observed_event_count=len(events),
                    observed_distinct_source_count=len({e.source_ip for e in events if e.source_ip is not None}),
                ),
                time_window_seconds=ast.time_window_seconds,
                deterministic_summary={
                    **ms,
                    "unresolved_dependencies": list(ast.unresolved_dependencies),
                    **({"dependency_issues": list(ast.dependency_issues)} if ast.dependency_issues else {}),
                },
            )

        if ast.subpatterns:
            return cls._execute_cross_subpattern_ast(
                ast=ast,
                rule_id=rule_id,
                rule_version=rule_version,
                r_hash=r_hash,
                events=events,
                population_completeness=population_completeness,
                contract_approval_status=contract_approval_status,
                ms=ms,
                resolved_dependencies=resolved_dependencies,
                resolved_dependency_metadata=resolved_dependency_metadata,
                historical_version_status=historical_version_status,
                historical_baselines=historical_baselines,
            )

        return cls._execute_single_ast(
            ast=ast,
            rule_id=rule_id,
            rule_version=rule_version,
            r_hash=r_hash,
            events=events,
            population_completeness=population_completeness,
            contract_approval_status=contract_approval_status,
            ms=ms,
            resolved_dependencies=resolved_dependencies,
            resolved_dependency_metadata=resolved_dependency_metadata,
            historical_version_status=historical_version_status,
            historical_baselines=historical_baselines,
        )

    @classmethod
    def _resolve_baseline_record(
        cls,
        stat_c: StatisticalBaselineConstraint,
        historical_baselines: Optional[Dict[str, Any]],
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        if not isinstance(historical_baselines, dict) or not historical_baselines:
            return None, "HISTORICAL_BASELINE_UNAVAILABLE"
        bid = str(stat_c.baseline_id or "").strip()
        rec = (
            historical_baselines.get(bid)
            or historical_baselines.get(f"baseline_{bid}")
            or historical_baselines.get(stat_c.stat_metric)
            or historical_baselines.get(f"{stat_c.stat_metric}:{bid}")
        )
        if not isinstance(rec, dict) and all(k in historical_baselines for k in ("avg", "stddev")):
            rec = historical_baselines
        if not isinstance(rec, dict):
            return None, f"HISTORICAL_BASELINE_ID_{bid}_NOT_FOUND"
        min_obs = rec.get("min_observations")
        obs_cnt = rec.get("observation_count")
        if min_obs is not None and obs_cnt is not None:
            try:
                if int(obs_cnt) < int(min_obs):
                    return None, f"BASELINE_OBSERVATIONS_{obs_cnt}_BELOW_MIN_{min_obs}"
            except (TypeError, ValueError):
                return None, "BASELINE_OBSERVATION_COUNT_INVALID"
        return rec, None

    @classmethod
    def _calc_observed_metric(
        cls,
        func: str,
        attr: str,
        grp_events: List[NormalizedEventEvidence],
    ) -> Optional[float]:
        if not grp_events:
            return 0.0 if func in ("COUNT", "COUNT_DISTINCT") else None
        if func == "COUNT":
            return float(len(grp_events))
        if func == "COUNT_DISTINCT":
            vals = {_resolve_event_attr(e, attr) for e in grp_events if _resolve_event_attr(e, attr) is not None}
            return float(len(vals))
        nums: List[float] = []
        for e in grp_events:
            v = _resolve_event_attr(e, attr)
            if v is None:
                continue
            try:
                nums.append(float(v))
            except (TypeError, ValueError):
                continue
        if not nums:
            return None
        if func == "SUM":
            return sum(nums)
        if func == "MIN":
            return min(nums)
        if func == "MAX":
            return max(nums)
        return sum(nums) / len(nums)

    @classmethod
    def _eval_statistical_constraints_for_group(
        cls,
        stat_constraints: List[StatisticalBaselineConstraint],
        c_grp: List[NormalizedEventEvidence],
        p_grp: List[NormalizedEventEvidence],
        confirmed_filter_overall: ThreeValuedStatus,
        historical_baselines: Optional[Dict[str, Any]],
    ) -> Tuple[List[ThreeValuedStatus], List[Dict[str, Any]]]:
        statuses: List[ThreeValuedStatus] = []
        details: List[Dict[str, Any]] = []
        for sc in stat_constraints:
            rec, reason = cls._resolve_baseline_record(sc, historical_baselines)
            c_obs = (
                cls._calc_observed_metric(sc.observed_func, sc.observed_attr, c_grp)
                if sc.observed_func and confirmed_filter_overall == ThreeValuedStatus.SATISFIED
                else None
            )
            p_obs = (
                cls._calc_observed_metric(sc.observed_func, sc.observed_attr, p_grp)
                if sc.observed_func
                else None
            )
            if rec is None:
                statuses.append(ThreeValuedStatus.UNKNOWN)
                details.append({
                    "constraint": sc.raw_text,
                    "kind": sc.kind,
                    "baseline_id": sc.baseline_id,
                    "stat_metric": sc.stat_metric,
                    "observed_potential": p_obs,
                    "observed_confirmed": c_obs,
                    "baseline_available": False,
                    "missing_reason": reason,
                    "status": ThreeValuedStatus.UNKNOWN.value,
                })
                continue

            avg_val = rec.get("avg") if rec.get("avg") is not None else rec.get("STAT_AVG")
            std_val = rec.get("stddev") if rec.get("stddev") is not None else rec.get("STAT_STDDEV")
            stat_lookup = {
                "STAT_AVG": avg_val,
                "STAT_STDDEV": std_val,
                "STAT_COUNT": rec.get("count") if rec.get("count") is not None else rec.get("STAT_COUNT"),
                "STAT_MIN": rec.get("min") if rec.get("min") is not None else rec.get("STAT_MIN"),
                "STAT_MAX": rec.get("max") if rec.get("max") is not None else rec.get("STAT_MAX"),
                "STAT_SUM": rec.get("sum") if rec.get("sum") is not None else rec.get("STAT_SUM"),
            }
            s_raw = stat_lookup.get(sc.stat_func)
            st = ThreeValuedStatus.UNKNOWN
            z_val: Optional[float] = None

            try:
                if sc.kind == "BASELINE_THRESHOLD" and s_raw is not None:
                    st = _compare_numeric_agg(float(s_raw), sc.operator, sc.threshold)
                elif sc.kind == "RATIO" and s_raw is not None:
                    rhs = sc.multiplier * float(s_raw)
                    if c_obs is not None:
                        st = _compare_numeric_agg(float(c_obs), sc.operator, rhs)
                    elif sc.operator in (">=", ">") and p_obs is not None and _compare_numeric_agg(float(p_obs), sc.operator, rhs) == ThreeValuedStatus.NOT_SATISFIED:
                        st = ThreeValuedStatus.NOT_SATISFIED
                elif sc.kind == "Z_SCORE" and s_raw is not None and std_val is not None:
                    sd = float(std_val)
                    mn = float(s_raw)
                    if sd > 0.0:
                        if c_obs is not None:
                            z_val = (float(c_obs) - mn) / sd
                            st = _compare_numeric_agg(z_val, sc.operator, sc.threshold)
                        elif p_obs is not None:
                            p_z = (float(p_obs) - mn) / sd
                            z_val = p_z
                            if sc.operator in (">=", ">") and _compare_numeric_agg(p_z, sc.operator, sc.threshold) == ThreeValuedStatus.NOT_SATISFIED:
                                st = ThreeValuedStatus.NOT_SATISFIED
                    else:
                        reason = "BASELINE_STDDEV_ZERO"
            except (TypeError, ValueError, ZeroDivisionError):
                st = ThreeValuedStatus.UNKNOWN

            statuses.append(st)
            details.append({
                "constraint": sc.raw_text,
                "kind": sc.kind,
                "baseline_id": sc.baseline_id,
                "stat_metric": sc.stat_metric,
                "observed_potential": p_obs,
                "observed_confirmed": c_obs,
                "baseline_avg": avg_val,
                "baseline_stddev": std_val,
                "computed_z_score": round(z_val, 4) if z_val is not None else None,
                "baseline_available": True,
                "missing_reason": reason,
                "status": st.value,
            })
        return statuses, details

    @classmethod
    def _execute_cross_subpattern_ast(
        cls,
        *,
        ast: ExecutableRuleAST,
        rule_id: str,
        rule_version: str,
        r_hash: str,
        events: List[NormalizedEventEvidence],
        population_completeness: PopulationCompletenessResult,
        contract_approval_status: str,
        ms: Dict[str, Any],
        resolved_dependencies: Optional[Dict[str, List[str]]],
        resolved_dependency_metadata: Optional[Dict[str, Dict[str, Any]]],
        historical_version_status: Optional[str],
        historical_baselines: Optional[Dict[str, Any]],
    ) -> CorrelationExecutionResult:
        sp_results: Dict[str, CorrelationExecutionResult] = {}
        sp_events: Dict[str, List[NormalizedEventEvidence]] = {}
        for sp in ast.subpatterns:
            sp_ast = ExecutableRuleAST(
                rule_id=f"{rule_id}::{sp.name}",
                if_root=sp.if_root,
                where_aggs=sp.where_aggs,
                where_stats=sp.where_stats,
                where_logic=sp.where_logic,
                group_by=sp.group_by,
                time_window_seconds=ast.time_window_seconds,
                branches=sp.branches,
                dependency_refs=ast.dependency_refs,
            )
            res = cls._execute_single_ast(
                ast=sp_ast,
                rule_id=rule_id,
                rule_version=rule_version,
                r_hash=r_hash,
                events=events,
                population_completeness=population_completeness,
                contract_approval_status=contract_approval_status,
                ms={},
                resolved_dependencies=resolved_dependencies,
                resolved_dependency_metadata=resolved_dependency_metadata,
                historical_version_status=historical_version_status,
                historical_baselines=historical_baselines,
                allow_mixed_subpattern_events=True,
            )
            sp_results[sp.name] = res
            matched_ids = {eid for grp in res.group_results for eid in grp.event_ids}
            sp_events[sp.name] = [e for e in events if e.evidence_id in matched_ids]

        # Evaluate GlobalConstr join attributes
        join_evals: List[Dict[str, Any]] = []
        all_joins_satisfied = ThreeValuedStatus.SATISFIED
        for jc in ast.global_joins:
            left_evs = sp_events.get(jc.left_subpattern, [])
            right_evs = sp_events.get(jc.right_subpattern, [])
            left_vals = {str(_resolve_event_attr(e, jc.left_attr)) for e in left_evs if _resolve_event_attr(e, jc.left_attr) is not None}
            right_vals = {str(_resolve_event_attr(e, jc.right_attr)) for e in right_evs if _resolve_event_attr(e, jc.right_attr) is not None}
            if not left_vals or not right_vals:
                j_st = ThreeValuedStatus.UNKNOWN
            else:
                shared = left_vals & right_vals
                if jc.operator == "=":
                    j_st = ThreeValuedStatus.SATISFIED if shared else ThreeValuedStatus.NOT_SATISFIED
                else:
                    diff_exists = any(lv != rv for lv in left_vals for rv in right_vals)
                    j_st = ThreeValuedStatus.SATISFIED if diff_exists else ThreeValuedStatus.NOT_SATISFIED
            all_joins_satisfied = three_val_and(all_joins_satisfied, j_st)
            join_evals.append({
                "constraint": jc.raw_text,
                "left_subpattern": jc.left_subpattern,
                "right_subpattern": jc.right_subpattern,
                "left_attr": jc.left_attr,
                "right_attr": jc.right_attr,
                "left_values_count": len(left_vals),
                "right_values_count": len(right_vals),
                "status": j_st.value,
            })

        op = ast.subpattern_operator or "AND"
        sub_statuses = [sp_results[sp.name].supplied_event_rule_reproduction for sp in ast.subpatterns]
        temporal_ok: Optional[bool] = None
        if op == "OR":
            overall = ThreeValuedStatus.NOT_SATISFIED
            for s in sub_statuses:
                overall = three_val_or(overall, s)
        else:
            overall = ThreeValuedStatus.SATISFIED
            for s in sub_statuses:
                overall = three_val_and(overall, s)
            if ast.global_joins:
                overall = three_val_and(overall, all_joins_satisfied)
            if op == "FOLLOWED_BY" and len(ast.subpatterns) >= 2:
                def _ev_ts_ns(ev_obj: NormalizedEventEvidence) -> Optional[int]:
                    if ev_obj.original_eventtime_ns is not None:
                        return int(ev_obj.original_eventtime_ns)
                    if ev_obj.device_timestamp_epoch_ns is not None:
                        return int(ev_obj.device_timestamp_epoch_ns)
                    if ev_obj.event_receive_timestamp_ms is not None:
                        return int(ev_obj.event_receive_timestamp_ms) * 1_000_000
                    return None

                ts_pairs: List[bool] = []
                for idx in range(len(ast.subpatterns) - 1):
                    l_ts = [t for t in (_ev_ts_ns(e) for e in sp_events.get(ast.subpatterns[idx].name, [])) if t is not None]
                    r_ts = [t for t in (_ev_ts_ns(e) for e in sp_events.get(ast.subpatterns[idx + 1].name, [])) if t is not None]
                    if not l_ts or not r_ts:
                        overall = three_val_and(overall, ThreeValuedStatus.UNKNOWN)
                    else:
                        ordered = min(l_ts) < max(r_ts)
                        if ordered and ast.time_window_seconds is not None:
                            ordered = any(
                                0 < (rt - lt) <= ast.time_window_seconds * 1_000_000_000
                                for lt in l_ts
                                for rt in r_ts
                            )
                        ts_pairs.append(ordered)
                        if not ordered:
                            overall = three_val_and(overall, ThreeValuedStatus.NOT_SATISFIED)
                if ts_pairs:
                    temporal_ok = all(ts_pairs)

        # Missing subpattern handling: if a required (AND/FOLLOWED_BY) subpattern has 0 events on partial/unknown population -> UNKNOWN
        if op != "OR" and population_completeness.status != PopulationStatus.COMPLETE and overall == ThreeValuedStatus.NOT_SATISFIED:
            if any(res.qualifying_bounds.observed_event_count == 0 or res.qualifying_bounds.potentially_qualifying_event_count == 0 for res in sp_results.values()):
                overall = ThreeValuedStatus.UNKNOWN

        if population_completeness.status == PopulationStatus.COMPLETE:
            orig_validity = overall
        elif overall == ThreeValuedStatus.SATISFIED and population_completeness.status != PopulationStatus.CONFLICTING:
            orig_validity = ThreeValuedStatus.SATISFIED
        else:
            orig_validity = ThreeValuedStatus.UNKNOWN

        if historical_version_status == "HISTORICAL_RULE_VERSION_UNVERIFIED" and orig_validity != ThreeValuedStatus.SATISFIED:
            det_status = "HISTORICAL_VERSION_UNVERIFIED"
        elif overall == ThreeValuedStatus.SATISFIED:
            det_status = "RULE_SATISFIED"
        elif overall == ThreeValuedStatus.NOT_SATISFIED:
            det_status = "RULE_NOT_SATISFIED" if population_completeness.status == PopulationStatus.COMPLETE else "INSUFFICIENT_EVIDENCE"
        else:
            det_status = "INSUFFICIENT_EVIDENCE"

        all_groups: List[GroupCorrelationResult] = []
        max_pot = 0
        max_conf: Optional[int] = None
        any_conf_filter = ThreeValuedStatus.NOT_SATISFIED
        req_thr = None
        req_op = None
        for res in sp_results.values():
            all_groups.extend(res.group_results)
            max_pot = max(max_pot, res.qualifying_bounds.maximum_possible_qualifying_sources)
            if res.qualifying_bounds.confirmed_qualifying_source_count is not None:
                max_conf = max(max_conf or 0, res.qualifying_bounds.confirmed_qualifying_source_count)
            any_conf_filter = three_val_or(any_conf_filter, res.confirmed_normalized_event_filter)
            if req_thr is None and res.qualifying_bounds.required_threshold is not None:
                req_thr = res.qualifying_bounds.required_threshold
                req_op = res.qualifying_bounds.threshold_operator

        sub_eval_summary = {
            name: {
                "deterministic_status": res.deterministic_status,
                "supplied_reproduction": res.supplied_event_rule_reproduction.value,
                "confirmed_filter": res.confirmed_normalized_event_filter.value,
                "potentially_qualifying_events": res.qualifying_bounds.potentially_qualifying_event_count,
                "confirmed_qualifying_events": res.qualifying_bounds.confirmed_qualifying_event_count,
                "max_possible_group_count": res.qualifying_bounds.maximum_possible_qualifying_sources,
                "required_threshold": res.qualifying_bounds.required_threshold,
                "threshold_operator": res.qualifying_bounds.threshold_operator,
                "observed_groups": len(res.group_results),
            }
            for name, res in sp_results.items()
        }

        det_summary = {
            **ms,
            "cross_subpattern": True,
            "subpattern_operator": op,
            "subpattern_evaluations": sub_eval_summary,
            "global_join_evaluations": join_evals,
            **({"temporal_ordering_satisfied": temporal_ok} if temporal_ok is not None else {}),
            "observed_destination_groups": len(all_groups),
            "maximum_possible_qualifying_sources": max_pot,
            "confirmed_qualifying_source_count": max_conf,
            "required_distinct_sources": req_thr,
            "confirmed_normalized_event_filter": any_conf_filter.value,
            "supplied_event_rule_reproduction": overall.value,
            "original_population_completeness": population_completeness.status.value,
            "original_fortisiem_trigger_validity": orig_validity.value,
        }

        return CorrelationExecutionResult(
            evaluator_version=EVALUATOR_VERSION,
            rule_id=rule_id,
            rule_version=rule_version,
            rule_definition_hash=r_hash,
            rule_semantic_support=SemanticSupportStatus.SUPPORTED,
            contract_approval_status=contract_approval_status,
            unsupported_operators=[],
            unresolved_dependencies=[],
            deterministic_status=det_status,
            historical_version_status=historical_version_status,
            confirmed_normalized_event_filter=any_conf_filter,
            supplied_event_rule_reproduction=overall,
            original_fortisiem_trigger_validity=orig_validity,
            detection_objective_assessment="REQUIRES_CONTEXT_AND_POLICY_ASSESSMENT",
            evidence_population_completeness=population_completeness.status,
            qualifying_bounds=QualifyingCountBounds(
                observed_event_count=len(events),
                observed_distinct_source_count=len({e.source_ip for e in events if e.source_ip is not None}),
                confirmed_qualifying_source_count=max_conf,
                maximum_possible_qualifying_sources=max_pot,
                required_threshold=req_thr,
                threshold_operator=req_op,
            ),
            observed_destination_groups=len(all_groups),
            group_results=all_groups,
            aggregation_results={
                "subpattern_operator": op,
                "max_group_distinct_sources": max_pot,
                "confirmed_group_distinct_sources": max_conf,
            },
            time_window_seconds=ast.time_window_seconds,
            deterministic_summary=det_summary,
        )

    @classmethod
    def _execute_single_ast(
        cls,
        *,
        ast: ExecutableRuleAST,
        rule_id: str,
        rule_version: str,
        r_hash: str,
        events: List[NormalizedEventEvidence],
        population_completeness: PopulationCompletenessResult,
        contract_approval_status: str,
        ms: Dict[str, Any],
        resolved_dependencies: Optional[Dict[str, List[str]]],
        resolved_dependency_metadata: Optional[Dict[str, Dict[str, Any]]],
        historical_version_status: Optional[str],
        historical_baselines: Optional[Dict[str, Any]] = None,
        allow_mixed_subpattern_events: bool = False,
    ) -> CorrelationExecutionResult:

        # 1. Event-level predicate evaluation (strict normalized + raw compatibility)
        expansion_cache: Dict[Tuple[str, Tuple[str, ...]], Tuple[GroupExpansionResult, str]] = {}
        exp_set_cache: Dict[Tuple[str, Tuple[str, ...]], FrozenSet[str]] = {}
        branch_labels = [f"branch_{chr(97 + idx)}" for idx in range(len(ast.branches))]
        branch_statuses: Dict[str, List[ThreeValuedStatus]] = {lbl: [] for lbl in branch_labels}
        raw_branch_statuses: Dict[str, List[ThreeValuedStatus]] = {lbl: [] for lbl in branch_labels}

        confirmed_qualifying: List[NormalizedEventEvidence] = []
        potentially_qualifying: List[NormalizedEventEvidence] = []
        strict_filter_results: List[ThreeValuedStatus] = []

        for ev in events:
            for lbl, bnode in zip(branch_labels, ast.branches):
                branch_statuses[lbl].append(
                    eval_ast_3vl(
                        bnode,
                        ev,
                        raw_compatibility_mode=False,
                        resolved_dependencies=resolved_dependencies,
                        resolved_dependency_metadata=resolved_dependency_metadata,
                        expansion_cache=expansion_cache,
                        exp_set_cache=exp_set_cache,
                    )
                )
                raw_branch_statuses[lbl].append(
                    eval_ast_3vl(
                        bnode,
                        ev,
                        raw_compatibility_mode=True,
                        resolved_dependencies=resolved_dependencies,
                        resolved_dependency_metadata=resolved_dependency_metadata,
                        expansion_cache=expansion_cache,
                        exp_set_cache=exp_set_cache,
                    )
                )

            strict_res = (
                eval_ast_3vl(
                    ast.if_root,
                    ev,
                    raw_compatibility_mode=False,
                    resolved_dependencies=resolved_dependencies,
                    resolved_dependency_metadata=resolved_dependency_metadata,
                    expansion_cache=expansion_cache,
                    exp_set_cache=exp_set_cache,
                )
                if ast.if_root
                else ThreeValuedStatus.SATISFIED
            )
            raw_res = (
                eval_ast_3vl(
                    ast.if_root,
                    ev,
                    raw_compatibility_mode=True,
                    resolved_dependencies=resolved_dependencies,
                    resolved_dependency_metadata=resolved_dependency_metadata,
                    expansion_cache=expansion_cache,
                    exp_set_cache=exp_set_cache,
                )
                if ast.if_root
                else ThreeValuedStatus.SATISFIED
            )
            strict_filter_results.append(strict_res)

            if strict_res == ThreeValuedStatus.SATISFIED:
                confirmed_qualifying.append(ev)
                potentially_qualifying.append(ev)
            elif strict_res == ThreeValuedStatus.UNKNOWN and raw_res != ThreeValuedStatus.NOT_SATISFIED:
                potentially_qualifying.append(ev)

        dep_pred_evals = _summarize_dependency_predicates(
            ast.if_root,
            events,
            resolved_dependencies=resolved_dependencies,
            resolved_dependency_metadata=resolved_dependency_metadata,
            expansion_cache=expansion_cache,
            exp_set_cache=exp_set_cache,
        )

        def _agg_branch_status(vals: List[ThreeValuedStatus]) -> ThreeValuedStatus:
            if not vals:
                return ThreeValuedStatus.UNKNOWN
            if all(v == ThreeValuedStatus.SATISFIED for v in vals):
                return ThreeValuedStatus.SATISFIED
            if all(v == ThreeValuedStatus.NOT_SATISFIED for v in vals):
                return ThreeValuedStatus.NOT_SATISFIED
            return ThreeValuedStatus.UNKNOWN

        branch_evals = {lbl: _agg_branch_status(vals) for lbl, vals in branch_statuses.items()}
        raw_compat_evals = {lbl: _agg_branch_status(vals) for lbl, vals in raw_branch_statuses.items()}
        confirmed_filter_overall = _agg_branch_status(strict_filter_results)
        if allow_mixed_subpattern_events and confirmed_qualifying and confirmed_filter_overall == ThreeValuedStatus.UNKNOWN:
            confirmed_filter_overall = ThreeValuedStatus.SATISFIED

        # 2. Grouping across potentially qualifying events (if none, group all events to show observed groups = 0 or observed)
        target_pool = potentially_qualifying if potentially_qualifying else []
        groups_map: Dict[Tuple[Tuple[str, Any], ...], List[NormalizedEventEvidence]] = {}
        gb_fields = ast.group_by or []
        for ev in target_pool:
            g_tuple = tuple((f, _resolve_event_attr(ev, f)) for f in gb_fields)
            groups_map.setdefault(g_tuple, []).append(ev)

        # Also count observed destination groups across supplied events if target_pool empty
        all_groups_map: Dict[Tuple[Tuple[str, Any], ...], List[NormalizedEventEvidence]] = {}
        for ev in events:
            g_tuple = tuple((f, _resolve_event_attr(ev, f)) for f in gb_fields)
            all_groups_map.setdefault(g_tuple, []).append(ev)

        # 3. Time-window & aggregation per group
        primary_agg = ast.where_aggs[0] if ast.where_aggs else None
        req_threshold: Optional[int] = int(primary_agg.threshold) if primary_agg else None
        req_op: Optional[str] = primary_agg.operator if primary_agg else None
        window_ns: Optional[int] = (ast.time_window_seconds * 1_000_000_000) if ast.time_window_seconds else None

        group_results: List[GroupCorrelationResult] = []
        stat_eval_records: List[Dict[str, Any]] = []
        any_group_satisfied = False
        all_groups_impossible = True
        if not groups_map:
            all_groups_impossible = (len(events) == 0 or not potentially_qualifying)

        max_possible_group_srcs = 0
        max_confirmed_group_srcs: Optional[int] = None

        for g_tuple, g_events in groups_map.items():
            g_dict = {k: v for k, v in g_tuple}
            # Timestamps (prefer original_eventtime_ns, fallback device_timestamp_epoch_ns, then event_receive_timestamp_ms)
            ts_list = [
                (
                    e.original_eventtime_ns
                    if e.original_eventtime_ns is not None
                    else (
                        e.device_timestamp_epoch_ns
                        if e.device_timestamp_epoch_ns is not None
                        else (e.event_receive_timestamp_ms * 1_000_000 if e.event_receive_timestamp_ms is not None else None)
                    )
                )
                for e in g_events
            ]
            valid_ts = [t for t in ts_list if t is not None]
            span_ns = (max(valid_ts) - min(valid_ts)) if len(valid_ts) >= 2 else (0 if len(g_events) == 1 else None)

            if window_ns is None:
                in_win_status = ThreeValuedStatus.SATISFIED
                win_events = g_events
            elif span_ns is None:
                in_win_status = ThreeValuedStatus.UNKNOWN
                win_events = g_events
            elif span_ns <= window_ns:
                in_win_status = ThreeValuedStatus.SATISFIED
                win_events = g_events
            else:
                # Sliding window max qualifying subset within window_ns
                in_win_status = ThreeValuedStatus.SATISFIED
                paired = sorted(
                    [
                        (
                            e.original_eventtime_ns
                            if e.original_eventtime_ns is not None
                            else (
                                e.device_timestamp_epoch_ns
                                if e.device_timestamp_epoch_ns is not None
                                else (e.event_receive_timestamp_ms * 1_000_000 if e.event_receive_timestamp_ms is not None else 0)
                            ),
                            e,
                        )
                        for e in g_events
                    ],
                    key=lambda x: x[0],
                )
                best_sub: List[NormalizedEventEvidence] = []
                left = 0
                for right in range(len(paired)):
                    while paired[right][0] - paired[left][0] > window_ns:
                        left += 1
                    sub = [p[1] for p in paired[left : right + 1]]
                    if len(sub) > len(best_sub):
                        best_sub = sub
                win_events = best_sub

            # Evaluate aggregate clauses (supports single or multi-WHERE AND/OR aggregations)
            aggs_to_eval = list(ast.where_aggs) if ast.where_aggs else []
            where_logic = getattr(ast, "where_logic", "AND") or "AND"
            per_agg_stats: List[ThreeValuedStatus] = []
            grp_pot_max = 0
            grp_conf_max: Optional[int] = None

            def _agg_value(agg_clause: Optional[AggregationConstraint]) -> Tuple[Optional[float], Optional[float]]:
                attr = agg_clause.attribute if agg_clause else "source_ip"
                if agg_clause and agg_clause.func == "COUNT_DISTINCT":
                    p_vals = {_resolve_event_attr(e, attr) for e in win_events if _resolve_event_attr(e, attr) is not None}
                    c_vals = {
                        _resolve_event_attr(e, attr)
                        for e in win_events
                        if e in confirmed_qualifying and _resolve_event_attr(e, attr) is not None
                    }
                    return float(len(p_vals)), (float(len(c_vals)) if confirmed_filter_overall == ThreeValuedStatus.SATISFIED else None)
                if agg_clause and agg_clause.func == "COUNT":
                    p_cnt = len(win_events)
                    c_cnt = len([e for e in win_events if e in confirmed_qualifying]) if confirmed_filter_overall == ThreeValuedStatus.SATISFIED else None
                    return float(p_cnt), (float(c_cnt) if c_cnt is not None else None)
                if agg_clause and agg_clause.func in ("SUM", "MIN", "MAX", "AVG"):
                    def _num_vals(ev_list: List[NormalizedEventEvidence]) -> List[float]:
                        out: List[float] = []
                        for e in ev_list:
                            raw_v = _resolve_event_attr(e, attr)
                            if raw_v is None or raw_v == "":
                                continue
                            try:
                                out.append(float(raw_v))
                            except (TypeError, ValueError):
                                pass
                        return out

                    p_nums = _num_vals(win_events)
                    c_nums = _num_vals([e for e in win_events if e in confirmed_qualifying]) if confirmed_filter_overall == ThreeValuedStatus.SATISFIED else []

                    def _calc(vals: List[float]) -> Optional[float]:
                        if not vals:
                            return None
                        if agg_clause.func == "SUM":
                            return sum(vals)
                        if agg_clause.func == "MIN":
                            return min(vals)
                        if agg_clause.func == "MAX":
                            return max(vals)
                        return sum(vals) / len(vals)

                    return _calc(p_nums), (_calc(c_nums) if confirmed_filter_overall == ThreeValuedStatus.SATISFIED else None)

                p_vals = {e.source_ip for e in win_events if e.source_ip is not None}
                c_vals = {e.source_ip for e in win_events if e in confirmed_qualifying and e.source_ip is not None}
                return float(len(p_vals)), (float(len(c_vals)) if confirmed_filter_overall == ThreeValuedStatus.SATISFIED else None)

            stat_constraints = getattr(ast, "where_stats", None) or []
            if not aggs_to_eval and not stat_constraints:
                p_val, c_val = _agg_value(None)
                grp_pot_max = int(p_val or 0)
                grp_conf_max = int(c_val) if c_val is not None else None
                agg_stat = ThreeValuedStatus.UNKNOWN
                if confirmed_qualifying and in_win_status == ThreeValuedStatus.SATISFIED:
                    agg_stat = ThreeValuedStatus.SATISFIED
                    any_group_satisfied = True
                    all_groups_impossible = False
                elif potentially_qualifying and in_win_status != ThreeValuedStatus.NOT_SATISFIED:
                    all_groups_impossible = False
            else:
                for idx, agg_item in enumerate(aggs_to_eval):
                    p_val, c_val = _agg_value(agg_item)
                    if agg_item.func in ("COUNT", "COUNT_DISTINCT") and p_val is not None:
                        if idx == 0 or where_logic == "OR":
                            grp_pot_max = max(grp_pot_max, int(p_val))
                            if c_val is not None:
                                grp_conf_max = max(grp_conf_max or 0, int(c_val))
                    elif idx == 0 and agg_item.func not in ("SUM", "MIN", "MAX", "AVG") and p_val is not None:
                        grp_pot_max = max(grp_pot_max, int(p_val))
                    item_stat = ThreeValuedStatus.UNKNOWN
                    if agg_item.operator in (">=", ">") and p_val is not None:
                        max_check = _compare_numeric_agg(p_val, agg_item.operator, agg_item.threshold)
                        if max_check == ThreeValuedStatus.NOT_SATISFIED:
                            item_stat = ThreeValuedStatus.NOT_SATISFIED
                        elif c_val is not None:
                            item_stat = _compare_numeric_agg(c_val, agg_item.operator, agg_item.threshold)
                    elif c_val is not None:
                        item_stat = _compare_numeric_agg(c_val, agg_item.operator, agg_item.threshold)
                    per_agg_stats.append(item_stat)

                if stat_constraints:
                    c_win_evs = [e for e in win_events if e in confirmed_qualifying]
                    stat_statuses, stat_details = cls._eval_statistical_constraints_for_group(
                        stat_constraints,
                        c_win_evs,
                        win_events,
                        confirmed_filter_overall,
                        historical_baselines,
                    )
                    per_agg_stats.extend(stat_statuses)
                    stat_eval_records.append({
                        "group_key": g_dict,
                        "constraints": stat_details,
                    })

                if grp_pot_max == 0 and (not aggs_to_eval or all(a.func in ("SUM", "MIN", "MAX", "AVG") for a in aggs_to_eval)):
                    grp_pot_max = len({e.source_ip for e in win_events if e.source_ip is not None})
                    if confirmed_filter_overall == ThreeValuedStatus.SATISFIED:
                        grp_conf_max = len({e.source_ip for e in win_events if e in confirmed_qualifying and e.source_ip is not None})

                comb_fn = three_val_or if where_logic == "OR" else three_val_and
                agg_stat = per_agg_stats[0] if per_agg_stats else ThreeValuedStatus.UNKNOWN
                for extra_stat in per_agg_stats[1:]:
                    agg_stat = comb_fn(agg_stat, extra_stat)
                if agg_stat == ThreeValuedStatus.SATISFIED and in_win_status == ThreeValuedStatus.SATISFIED:
                    any_group_satisfied = True
                    all_groups_impossible = False
                elif agg_stat != ThreeValuedStatus.NOT_SATISFIED and in_win_status != ThreeValuedStatus.NOT_SATISFIED:
                    all_groups_impossible = False

            pot_count = grp_pot_max
            conf_count = grp_conf_max
            max_possible_group_srcs = max(max_possible_group_srcs, pot_count)
            if conf_count is not None:
                max_confirmed_group_srcs = max(max_confirmed_group_srcs or 0, conf_count)

            group_results.append(
                GroupCorrelationResult(
                    group_key=g_dict,
                    event_ids=[e.evidence_id for e in win_events],
                    event_count=len(win_events),
                    distinct_source_count=len({e.source_ip for e in win_events if e.source_ip is not None}),
                    maximum_possible_qualifying_sources=pot_count,
                    confirmed_qualifying_source_count=conf_count,
                    window_span_ns=span_ns,
                    within_time_window=in_win_status,
                    aggregate_satisfied=agg_stat,
                )
            )

        where_logic = getattr(ast, "where_logic", "AND") or "AND"
        stat_constraints_ast = getattr(ast, "where_stats", None) or []
        is_count_primary = bool(primary_agg and primary_agg.func in ("COUNT", "COUNT_DISTINCT"))
        if any_group_satisfied:
            supplied_repro = ThreeValuedStatus.SATISFIED
        elif all_groups_impossible or (
            is_count_primary
            and (len(ast.where_aggs) <= 1 or where_logic != "OR")
            and primary_agg.operator in (">=", ">")
            and max_possible_group_srcs < int(primary_agg.threshold) + (1 if primary_agg.operator == ">" else 0)
        ):
            supplied_repro = ThreeValuedStatus.NOT_SATISFIED
        else:
            supplied_repro = ThreeValuedStatus.UNKNOWN

        # Separate Original FortiSIEM trigger validity from supplied reproduction
        if population_completeness.status == PopulationStatus.COMPLETE:
            orig_validity = supplied_repro
        elif supplied_repro == ThreeValuedStatus.SATISFIED and population_completeness.status != PopulationStatus.CONFLICTING:
            orig_validity = ThreeValuedStatus.SATISFIED
        else:
            orig_validity = ThreeValuedStatus.UNKNOWN

        obs_distinct_srcs = len({e.source_ip for e in events if e.source_ip is not None})
        min_deficit: Optional[int] = None
        if is_count_primary and req_threshold is not None and req_op in (">=", ">") and (len(ast.where_aggs) <= 1 or supplied_repro == ThreeValuedStatus.NOT_SATISFIED):
            needed = req_threshold + (1 if req_op == ">" else 0)
            min_deficit = max(0, needed - max_possible_group_srcs)

        bounds = QualifyingCountBounds(
            observed_event_count=len(events),
            observed_distinct_source_count=obs_distinct_srcs,
            confirmed_qualifying_event_count=len(confirmed_qualifying) if confirmed_filter_overall != ThreeValuedStatus.UNKNOWN else None,
            confirmed_qualifying_source_count=max_confirmed_group_srcs,
            potentially_qualifying_event_count=len(potentially_qualifying),
            minimum_possible_qualifying_sources=len({e.source_ip for e in confirmed_qualifying if e.source_ip is not None}),
            maximum_possible_qualifying_sources=max_possible_group_srcs,
            required_threshold=req_threshold,
            threshold_operator=req_op,
            minimum_threshold_deficit=min_deficit,
        )

        # Construct normalized deterministic summary merging math + correlation bounds
        stat_eval_summary: Optional[Dict[str, Any]] = None
        if stat_constraints_ast:
            baseline_avail = bool(historical_baselines)
            stat_eval_summary = {
                "statistical_baseline_rule": True,
                "baseline_available": baseline_avail,
                "constraints_count": len(stat_constraints_ast),
                "group_evaluations": stat_eval_records,
                "reason": (
                    "HISTORICAL_BASELINE_UNAVAILABLE"
                    if not baseline_avail
                    else "STATISTICAL_CONSTRAINTS_EVALUATED"
                ),
            }

        det_summary = {
            **ms,
            "observed_destination_groups": len(all_groups_map),
            "maximum_possible_qualifying_sources": bounds.maximum_possible_qualifying_sources,
            "confirmed_qualifying_source_count": bounds.confirmed_qualifying_source_count,
            "required_distinct_sources": req_threshold,
            "minimum_threshold_deficit": bounds.minimum_threshold_deficit,
            "raw_branch_a_compatibility": raw_compat_evals.get("branch_a", ThreeValuedStatus.UNKNOWN).value,
            "raw_branch_b_compatibility": raw_compat_evals.get("branch_b", ThreeValuedStatus.UNKNOWN).value,
            "confirmed_normalized_event_filter": confirmed_filter_overall.value,
            "supplied_event_rule_reproduction": supplied_repro.value,
            "original_population_completeness": population_completeness.status.value,
            "original_fortisiem_trigger_validity": orig_validity.value,
            **({"dependency_predicate_evaluations": dep_pred_evals} if dep_pred_evals else {}),
            **({"statistical_evaluation": stat_eval_summary} if stat_eval_summary else {}),
        }

        if historical_version_status == "HISTORICAL_RULE_VERSION_UNVERIFIED" and orig_validity != ThreeValuedStatus.SATISFIED:
            det_status = "HISTORICAL_VERSION_UNVERIFIED"
        elif supplied_repro == ThreeValuedStatus.SATISFIED:
            det_status = "RULE_SATISFIED"
        elif supplied_repro == ThreeValuedStatus.NOT_SATISFIED:
            det_status = "RULE_NOT_SATISFIED" if population_completeness.status == PopulationStatus.COMPLETE else "INSUFFICIENT_EVIDENCE"
        else:
            det_status = "INSUFFICIENT_EVIDENCE"

        return CorrelationExecutionResult(
            evaluator_version=EVALUATOR_VERSION,
            rule_id=rule_id,
            rule_version=rule_version,
            rule_definition_hash=r_hash,
            rule_semantic_support=SemanticSupportStatus.SUPPORTED,
            contract_approval_status=contract_approval_status,
            unsupported_operators=[],
            unresolved_dependencies=[],
            deterministic_status=det_status,
            historical_version_status=historical_version_status,
            branch_evaluations=branch_evals,
            raw_compatibility_evaluations=raw_compat_evals,
            confirmed_normalized_event_filter=confirmed_filter_overall,
            supplied_event_rule_reproduction=supplied_repro,
            original_fortisiem_trigger_validity=orig_validity,
            detection_objective_assessment="REQUIRES_CONTEXT_AND_POLICY_ASSESSMENT",
            evidence_population_completeness=population_completeness.status,
            qualifying_bounds=bounds,
            observed_destination_groups=len(all_groups_map),
            group_results=group_results,
            aggregation_results={
                "max_group_distinct_sources": max_possible_group_srcs,
                "confirmed_group_distinct_sources": max_confirmed_group_srcs,
                "required_threshold": req_threshold,
                "threshold_operator": req_op,
            },
            time_window_seconds=ast.time_window_seconds,
            deterministic_summary=det_summary,
        )


def classify_rule_support(
    rule: Any,
    *,
    contract_approval_state: Optional[str] = None,
    semantic_tests_passed: Optional[bool] = None,
    resolved_dependencies: Optional[Dict[str, List[str]]] = None,
) -> Dict[str, Any]:
    """
    Canonical AIS 3.3 single-source-of-truth rule support classifier.
    Eliminates API vs inventory discrepancies and distinguishes retrieval, parsing,
    semantic validation, execution readiness, and operational approval.
    """
    if rule is None:
        return {
            "rule_id": None,
            "classification": "MISSING",
            "original_definition_retrieved": False,
            "successfully_parsed": False,
            "semantically_validated": False,
            "executable": False,
            "approved_for_operational_use": False,
            "unsupported_operators": ["MISSING_RULE_RECORD"],
            "parse_errors": ["MISSING_RULE_RECORD"],
        }

    rid = str(getattr(rule, "rule_id", None) or getattr(rule, "event_type", None) or "")
    status_str = str(getattr(rule, "status", "ACTIVE") or "ACTIVE").upper().strip()
    pattern_logic = str(getattr(rule, "pattern_logic", "") or "").strip()
    raw_rule_text = str(getattr(rule, "raw_rule_text", "") or "").strip()
    meta = getattr(rule, "parsed_metadata", None) or {}
    if not isinstance(meta, dict):
        meta = {}

    is_synthetic = rid.upper().startswith(("RULE-", "TEST_", "SYNTHETIC_"))
    has_exec_text = has_executable_rule_syntax(pattern_logic) or has_executable_rule_syntax(raw_rule_text)
    rtxt = pattern_logic if has_executable_rule_syntax(pattern_logic) else (raw_rule_text if has_executable_rule_syntax(raw_rule_text) else (pattern_logic or raw_rule_text))

    is_stub = (
        not has_exec_text
        and (
            "DefinitionStatus: INCOMPLETE" in raw_rule_text
            or meta.get("definition_status") == "INCOMPLETE"
            or meta.get("source") == "AUTO_SYNCED_FROM_INCIDENT"
            or (bool(raw_rule_text) and not pattern_logic)
        )
    )

    ast = (
        RuleExpressionParser.parse(
            rid,
            rtxt,
            resolved_dependencies=resolved_dependencies,
            allow_cross_subpattern=True,
        )
        if rtxt
        else ExecutableRuleAST(rule_id=rid, parse_errors=["EMPTY_RULE_DEFINITION"])
    )
    parsed_ok = bool(has_exec_text and not ast.parse_errors and (ast.if_root is not None or ast.where_aggs or ast.subpatterns))
    has_unsupported_ops = bool(ast.unsupported_operators)
    executable = bool(parsed_ok and ast.semantic_support == SemanticSupportStatus.SUPPORTED)
    retrieved = bool(has_exec_text or (meta.get("source") in ("AUTHORITATIVE_XML_IMPORT", "FORTISIEM_LIVE_RULE_API") and meta.get("definition_status") == "VERIFIED"))
    approved = str(contract_approval_state or "").upper() in ("APPROVED", "CERTIFIED")

    if is_synthetic:
        classification = "SYNTHETIC_TEST"
        parse_status = "EXECUTABLE" if executable else "METADATA_ONLY"
    elif status_str in ("INACTIVE", "DISABLED", "ARCHIVED", "LEGACY") and not has_exec_text:
        classification = "LEGACY"
        parse_status = "METADATA_ONLY"
    elif not rtxt:
        classification = "MISSING"
        parse_status = "METADATA_ONLY"
    elif is_stub:
        classification = "METADATA_ONLY"
        parse_status = "METADATA_ONLY"
    elif retrieved and has_unsupported_ops and (ast.if_root is not None or ast.where_aggs or ast.subpatterns):
        classification = "COMPLETE_PARTIALLY_SUPPORTED"
        parse_status = "PARTIALLY_SUPPORTED"
    elif retrieved and (has_unsupported_ops or ast.parse_errors):
        classification = "COMPLETE_UNSUPPORTED"
        parse_status = "UNSUPPORTED"
    elif ast.unresolved_dependencies:
        classification = "DEPENDENCY_REQUIRED"
        parse_status = "DEPENDENCY_REQUIRED"
    elif retrieved and executable:
        classification = "COMPLETE_AND_EXECUTABLE"
        parse_status = "EXECUTABLE"
    elif has_exec_text and executable:
        classification = "COMPLETE_AND_EXECUTABLE"
        parse_status = "EXECUTABLE"
    else:
        classification = "INCOMPLETE_DEFINITION"
        parse_status = "INVALID" if ast.parse_errors else "METADATA_ONLY"

    return {
        "rule_id": rid,
        "classification": classification,
        "parse_status": parse_status,
        "original_definition_retrieved": retrieved,
        "successfully_parsed": parsed_ok,
        "semantically_validated": bool(semantic_tests_passed) if semantic_tests_passed is not None else executable,
        "executable": executable,
        "approved_for_operational_use": approved,
        "unsupported_operators": list(ast.unsupported_operators),
        "unresolved_dependencies": list(ast.unresolved_dependencies),
        "dependency_issues": list(ast.dependency_issues),
        "dependency_refs": list(ast.dependency_refs),
        "parse_errors": list(ast.parse_errors),
    }
