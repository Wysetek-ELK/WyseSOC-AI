"""
AIS 3.2 — Verdict Semantics Engine.

Separates detection validity from malicious intent so operational monitoring,
configuration monitoring, firewall/IPS perimeter blocks, and security threats
are evaluated according to the approved detection objective and rule contract.

NOTE: Formal TP/FP mappings remain marked PROVISIONAL until explicit SOC/business
owner approval is recorded.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.schemas.verdict_semantics import (
    ActivityCharacterization,
    AuthorizationStatus,
    DetectionValidity,
    OperationalImpact,
    SemanticMappingRule,
    SemanticPolicyApprovalState,
    VerdictSemanticsEvaluation,
)


# Canonical archetype -> semantic policy mapping registry
# Marked PROVISIONAL until formal SOC/business owner sign-off in governance workflow.
DEFAULT_SEMANTIC_MAPPINGS: Dict[str, SemanticMappingRule] = {
    "OPERATIONAL_MONITORING": SemanticMappingRule(
        rule_key="SEM_OPERATIONAL_MONITORING",
        archetype="OPERATIONAL_MONITORING",
        detection_objective_type="OPERATIONAL_HEALTH",
        tp_semantics=(
            "Confirmed log collection outage, collector delay, device silence, or telemetry EPS drop "
            "matching the rule condition (represents an operational health True Positive, not a cyberattack)."
        ),
        fp_semantics=(
            "Telemetry confirms logs/heartbeats resumed normally, planned maintenance window explains silence, "
            "or rule triggered on transient noise/decommissioned host."
        ),
        inconclusive_semantics="Reporting device/collector state or outage telemetry is missing or contradictory.",
        operational_is_tp_when_confirmed=True,
        requires_authorization_for_fp=False,
        blocked_traffic_can_still_be_tp=False,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "CONFIGURATION_MONITORING": SemanticMappingRule(
        rule_key="SEM_CONFIGURATION_MONITORING",
        archetype="CONFIGURATION_MONITORING",
        detection_objective_type="CONFIGURATION_AUDIT",
        tp_semantics=(
            "Confirmed high-risk security-control tampering or verified unauthorized configuration modification "
            "(absence of an ITSM change ticket alone establishes UNKNOWN authorization, not unauthorized intent)."
        ),
        fp_semantics=(
            "Configuration change is corroborated by an approved change ticket, maintenance window, "
            "or verified authorized administrative baseline."
        ),
        inconclusive_semantics="Change event lacks target object/user context or authorization state cannot be verified.",
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=True,
        blocked_traffic_can_still_be_tp=False,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "NETWORK_RECONNAISSANCE": SemanticMappingRule(
        rule_key="SEM_NETWORK_RECONNAISSANCE",
        archetype="NETWORK_RECONNAISSANCE",
        detection_objective_type="SECURITY_THREAT",
        tp_semantics=(
            "Confirmed horizontal host sweep or multi-port TCP scan targeting restricted/sensitive ports "
            "with unanswered/denied probes and verified unauthorized status or malicious threat intel "
            "(unknown scanner authorization alone does not establish maliciousness)."
        ),
        fp_semantics=(
            "Source IP is verified in organizational context as an authorized vulnerability scanner, "
            "IT discovery/monitoring system, or approved penetration test within valid change/maintenance scope."
        ),
        inconclusive_semantics="Scan target/source telemetry is missing or scanner authorization cannot be established.",
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=True,
        blocked_traffic_can_still_be_tp=True,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "FIREWALL_SECURITY": SemanticMappingRule(
        rule_key="SEM_FIREWALL_SECURITY",
        archetype="FIREWALL_SECURITY",
        detection_objective_type="SECURITY_THREAT",
        tp_semantics=(
            "Confirmed sustained unauthorized probing, excessive perimeter denies from untrusted/external sources, "
            "or active policy-violating traffic matching rule criteria. Firewall deny/block does NOT automatically make a scan/probe FP."
        ),
        fp_semantics=(
            "Traffic originates from verified explicitly authorized infrastructure, approved external service, "
            "or benign enterprise web/application traffic with verified policy/telemetry context "
            "(blocked action or internal IP alone does not establish FP)."
        ),
        inconclusive_semantics="Source/destination, firewall action, or authorization context is insufficient.",
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=True,
        blocked_traffic_can_still_be_tp=True,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "IPS_IDS": SemanticMappingRule(
        rule_key="SEM_IPS_IDS",
        archetype="IPS_IDS",
        detection_objective_type="SECURITY_THREAT",
        tp_semantics=(
            "Confirmed exploit payload, SQLi/XSS/RCE signature match, or intrusion attempt targeting exposed services "
            "(even if blocked/dropped by IPS when rule detects attempted attack)."
        ),
        fp_semantics=(
            "Verified signature false alarm on benign application input, authorized security assessment/pen-test, "
            "or approved test traffic with verified context."
        ),
        inconclusive_semantics="Payload/URL/signature detail is absent or target/authorization context cannot be verified.",
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=True,
        blocked_traffic_can_still_be_tp=True,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "THREAT_INTELLIGENCE": SemanticMappingRule(
        rule_key="SEM_THREAT_INTELLIGENCE",
        archetype="THREAT_INTELLIGENCE",
        detection_objective_type="SECURITY_THREAT",
        tp_semantics=(
            "Confirmed communication with a threat-intelligence IOC (malicious IP/domain/hash), especially permitted "
            "or bidirectional traffic without verified sinkhole/authorized security tool context."
        ),
        fp_semantics=(
            "Traffic is verified benign (e.g., authorized threat-intel lookup, sinkhole, or verified stale/reclaimed IP "
            "with clean organizational destination context)."
        ),
        inconclusive_semantics="Matched IOC, traffic direction, or firewall action is missing or ambiguous.",
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=True,
        blocked_traffic_can_still_be_tp=True,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "DNS_SECURITY": SemanticMappingRule(
        rule_key="SEM_DNS_SECURITY",
        archetype="DNS_SECURITY",
        detection_objective_type="SECURITY_THREAT",
        tp_semantics=(
            "Confirmed anomalous/excessive DNS queries with DGA/tunneling/threat-intel indicators, or verified "
            "unauthorized external DNS resolver bypass (unknown authorization alone does not establish maliciousness)."
        ),
        fp_semantics=(
            "Source is a verified corporate DNS forwarder/resolver, authorized AD domain controller, or approved "
            "monitoring/CDN resolver in organizational context."
        ),
        inconclusive_semantics="Query details, source host role, or DNS destination context is missing.",
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=True,
        blocked_traffic_can_still_be_tp=True,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "DATA_TRANSFER": SemanticMappingRule(
        rule_key="SEM_DATA_TRANSFER",
        archetype="DATA_TRANSFER",
        detection_objective_type="SECURITY_THREAT",
        tp_semantics=(
            "Confirmed large or anomalous outbound transfer with corroborated threat-intel/C2/policy-prohibition "
            "or verified unauthorized destination status (volume or unknown authorization alone does not prove exfiltration)."
        ),
        fp_semantics=(
            "Transfer matches verified authorized backup, corporate cloud destination, CDN, or approved data transfer "
            "in organizational context."
        ),
        inconclusive_semantics="Transfer direction, byte volume, or destination authorization cannot be established.",
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=True,
        blocked_traffic_can_still_be_tp=False,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "AUTHENTICATION_SECURITY": SemanticMappingRule(
        rule_key="SEM_AUTHENTICATION_SECURITY",
        archetype="AUTHENTICATION_SECURITY",
        detection_objective_type="SECURITY_THREAT",
        tp_semantics=(
            "Confirmed credential stuffing, brute force, account lockout storm, confirmed permitted cleartext credential "
            "exposure, or verified unauthorized impossible-travel logon (unknown authorization alone requires review)."
        ),
        fp_semantics=(
            "Verified authorized user/VPN travel, expired service account under documented rotation, or approved "
            "security testing with verified identity/change context."
        ),
        inconclusive_semantics="User identity, source IP, or authentication outcome is missing.",
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=True,
        blocked_traffic_can_still_be_tp=True,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "ENDPOINT_SECURITY": SemanticMappingRule(
        rule_key="SEM_ENDPOINT_SECURITY",
        archetype="ENDPOINT_SECURITY",
        detection_objective_type="SECURITY_THREAT",
        tp_semantics=(
            "Confirmed malicious process execution, unauthorized remote admin tool, credential access, "
            "tampering, or known malware file hash without verified authorization."
        ),
        fp_semantics=(
            "Verified approved administrative software from trusted path/signature, or authorized IT maintenance "
            "backed by verified change/tool context."
        ),
        inconclusive_semantics="Process/file/command-line or authorization evidence is insufficient.",
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=True,
        blocked_traffic_can_still_be_tp=True,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "GENERIC_UNKNOWN": SemanticMappingRule(
        rule_key="SEM_GENERIC_UNKNOWN",
        archetype="GENERIC_UNKNOWN",
        detection_objective_type="SECURITY_THREAT",
        tp_semantics="Confirmed rule condition match with verified malicious or unauthorized activity.",
        fp_semantics="Verified authorized benign activity or confirmed detection error.",
        inconclusive_semantics="Rule semantics or telemetry are insufficient for safe classification.",
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=True,
        blocked_traffic_can_still_be_tp=True,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "WEB_FILTER_POLICY": SemanticMappingRule(
        rule_key="SEM_WEB_FILTER_POLICY",
        archetype="WEB_FILTER_POLICY",
        detection_objective_type="POLICY_ENFORCEMENT",
        tp_semantics=(
            "Confirmed successful access to malicious/C2/phishing domains, active security-control bypass, "
            "or corroborated threat-intelligence match with established communication."
        ),
        fp_semantics=(
            "Blocked/denied outbound browser or background requests to ordinary consumer, advertising, social, "
            "or streaming categories with zero received payload and no threat-intelligence or bypass indicators."
        ),
        inconclusive_semantics="Destination domain/URL, category, firewall action, or threat indicators are missing or ambiguous.",
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=False,
        blocked_traffic_can_still_be_tp=False,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
}

# AIS 4.1 Cycle 1 neutral candidate semantic overrides (isolated behind candidate_profile)
AIS41_C1_SEMANTIC_OVERRIDES: Dict[str, SemanticMappingRule] = {
    "OPERATIONAL_MONITORING": SemanticMappingRule(
        rule_key="SEM_OPERATIONAL_MONITORING_C1",
        archetype="OPERATIONAL_MONITORING",
        detection_objective_type="OPERATIONAL_HEALTH",
        tp_semantics=(
            "Confirmed genuine collector or device logging failure/outage causing unexpected telemetry loss "
            "(not explained by intermittent collector forwarding, off-peak quiet hours, or planned maintenance)."
        ),
        fp_semantics=(
            "Normal intermittent collector forwarding (e.g., collector awaiting device logs), expected off-peak "
            "volume variance with continuous ingestion, planned maintenance, or resumed telemetry."
        ),
        inconclusive_semantics="Collector/device logging state or time-series context is missing or contradictory.",
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=False,
        blocked_traffic_can_still_be_tp=False,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "FIREWALL_SECURITY": SemanticMappingRule(
        rule_key="SEM_FIREWALL_SECURITY_C1",
        archetype="FIREWALL_SECURITY",
        detection_objective_type="SECURITY_THREAT",
        tp_semantics=(
            "Confirmed external threat attempt, threat-intelligence match, or sustained unauthorized probing "
            "establishing malicious or security-relevant intent (even if denied by perimeter controls)."
        ),
        fp_semantics=(
            "Telemetry establishes benign routine application/browser noise, non-routable/bogon retries with zero "
            "response, or verified authorized traffic — without assuming blocked alone means benign."
        ),
        inconclusive_semantics="Source/destination intent, threat indicators, or authorization context is genuinely insufficient.",
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=False,
        blocked_traffic_can_still_be_tp=True,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "WEB_FILTER_POLICY": DEFAULT_SEMANTIC_MAPPINGS["WEB_FILTER_POLICY"],
}

# AIS 4.1 Cycle 2 balanced candidate semantic mappings (isolated behind AIS41-C2-* profiles)
AIS41_C2_SEMANTIC_OVERRIDES: Dict[str, SemanticMappingRule] = {
    "OPERATIONAL_MONITORING": SemanticMappingRule(
        rule_key="SEM_OPERATIONAL_MONITORING_C2",
        archetype="OPERATIONAL_MONITORING",
        detection_objective_type="OPERATIONAL_HEALTH",
        tp_semantics=(
            "Confirmed persistent collector/agent failure, process crash, or genuine unexpected telemetry outage "
            "(not explained by informational PHL_INFO delay notices during normal intermittent forwarding or continuous off-peak logging)."
        ),
        fp_semantics=(
            "Informational (PHL_INFO) collector/device delay from intermittent log forwarding when no device sends logs, "
            "normal off-peak low EPS with continuous log ingestion, planned maintenance, or resumed telemetry."
        ),
        inconclusive_semantics="Collector/device status or time-series ingestion context is missing or contradictory.",
        operational_is_tp_when_confirmed=True,
        requires_authorization_for_fp=False,
        blocked_traffic_can_still_be_tp=False,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "CONFIGURATION_MONITORING": SemanticMappingRule(
        rule_key="SEM_CONFIGURATION_MONITORING_C2",
        archetype="CONFIGURATION_MONITORING",
        detection_objective_type="CONFIGURATION_AUDIT",
        tp_semantics=(
            "Confirmed security-control configuration modification (object/policy/external-resource change) "
            "without a verified approved change ticket or maintenance window in verified_organizational_context."
        ),
        fp_semantics=(
            "Configuration modification corroborated by a verified approved change ticket or scheduled maintenance window "
            "in verified_organizational_context or authoritative ITSM telemetry."
        ),
        inconclusive_semantics="Configuration target object/action or user context cannot be determined from supplied events.",
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=True,
        blocked_traffic_can_still_be_tp=False,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "FIREWALL_SECURITY": SemanticMappingRule(
        rule_key="SEM_FIREWALL_SECURITY_C2",
        archetype="FIREWALL_SECURITY",
        detection_objective_type="SECURITY_THREAT",
        tp_semantics=(
            "Confirmed sustained external perimeter probing, excessive denies from external sources targeting exposed firewall IPs, "
            "or active malicious/policy-violating traffic (even when blocked by perimeter controls)."
        ),
        fp_semantics=(
            "Internal-to-internal denied OS/service noise with zero exchanged data and no external exposure, "
            "or traffic verified authorized in organizational context (never assume blocked alone means benign)."
        ),
        inconclusive_semantics="Source/destination scope, firewall action, or authorization context is genuinely ambiguous.",
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=False,
        blocked_traffic_can_still_be_tp=True,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "AUTHENTICATION_SECURITY": SemanticMappingRule(
        rule_key="SEM_AUTHENTICATION_SECURITY_C2",
        archetype="AUTHENTICATION_SECURITY",
        detection_objective_type="SECURITY_THREAT",
        tp_semantics=(
            "Confirmed cleartext credential/management protocol exposure (FTP/Telnet/POP3/IMAP) permitted outbound to an external host "
            "with bidirectional exchange, or confirmed brute-force/impossible-travel logon without verified exemption."
        ),
        fp_semantics=(
            "Event type fails rule authentication criteria (e.g., tunnel teardown event misfiring a logon rule) "
            "or verified authorized user/VPN/guest-network exception in organizational context."
        ),
        inconclusive_semantics="Authentication identity, source/destination scope, or exemption status is missing.",
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=False,
        blocked_traffic_can_still_be_tp=True,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "WEB_FILTER_POLICY": DEFAULT_SEMANTIC_MAPPINGS["WEB_FILTER_POLICY"],
}

# AIS 4.1 Cycle 3 balanced neutral candidate semantic mappings (isolated behind AIS41-C3-* profiles)
AIS41_C3_SEMANTIC_OVERRIDES: Dict[str, SemanticMappingRule] = {
    "OPERATIONAL_MONITORING": AIS41_C2_SEMANTIC_OVERRIDES["OPERATIONAL_MONITORING"],
    "CONFIGURATION_MONITORING": SemanticMappingRule(
        rule_key="SEM_CONFIGURATION_MONITORING_C3",
        archetype="CONFIGURATION_MONITORING",
        detection_objective_type="CONFIGURATION_AUDIT",
        tp_semantics=(
            "Confirmed configuration modification with affirmative evidence of unauthorized, out-of-policy, "
            "or high-risk security tampering (e.g., disabled security protections, rogue admin account, "
            "or explicit unauthorized/off-hours anomaly in telemetry or verified context). "
            "Absence of an ITSM change ticket alone does NOT establish unauthorized or malicious intent."
        ),
        fp_semantics=(
            "Configuration modification corroborated by a verified approved change ticket or scheduled maintenance window "
            "in verified_organizational_context or authoritative ITSM telemetry."
        ),
        inconclusive_semantics=(
            "Configuration change occurred and triggered monitoring, but change authorization / ticket status "
            "is unavailable or unverified (requires analyst verification rather than assuming unauthorized)."
        ),
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=True,
        blocked_traffic_can_still_be_tp=False,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
    "FIREWALL_SECURITY": AIS41_C2_SEMANTIC_OVERRIDES["FIREWALL_SECURITY"],
    "AUTHENTICATION_SECURITY": AIS41_C2_SEMANTIC_OVERRIDES["AUTHENTICATION_SECURITY"],
    "WEB_FILTER_POLICY": DEFAULT_SEMANTIC_MAPPINGS["WEB_FILTER_POLICY"],
}

# AIS 4.1 Cycle 4 evidence-enriched neutral candidate semantic mappings (isolated behind AIS41-C4-* profiles)
AIS41_C4_SEMANTIC_OVERRIDES: Dict[str, SemanticMappingRule] = {
    **AIS41_C3_SEMANTIC_OVERRIDES,
    "NETWORK_RECONNAISSANCE": SemanticMappingRule(
        rule_key="SEM_NETWORK_RECONNAISSANCE_C4",
        archetype="NETWORK_RECONNAISSANCE",
        detection_objective_type="RECONNAISSANCE_DETECTION",
        tp_semantics=(
            "Unauthorized multi-port or multi-host probing across restricted/service ports "
            "with unanswered/timeout/denied probes and verified unauthorized status or malicious threat intel."
        ),
        fp_semantics=(
            "Source IP verified as AUTHORIZED_SCANNER / SECURITY_ASSESSMENT_SYSTEM / MAINTENANCE_WINDOW "
            "in verified_organizational_context, OR strictly permitted bidirectional HTTPS/DNS browsing "
            "(service=Browsing, ports strictly in {80,443,53}, substantial bytes_received, 0 denied flows)."
        ),
        inconclusive_semantics=(
            "Multi-port restricted-service scanning or unverified scanner source without verified organizational "
            "scanner authorization or threat intelligence."
        ),
        operational_is_tp_when_confirmed=False,
        requires_authorization_for_fp=True,
        blocked_traffic_can_still_be_tp=True,
        approval_state=SemanticPolicyApprovalState.PROVISIONAL,
    ),
}


# Canonicalize granular/legacy archetype names to the 11 universal archetypes
CANONICAL_ARCHETYPE_MAP: Dict[str, str] = {
    "NETWORK_RECONNAISSANCE": "NETWORK_RECONNAISSANCE",
    "NETWORK_SCAN": "NETWORK_RECONNAISSANCE",
    "FIREWALL_SECURITY": "FIREWALL_SECURITY",
    "POLICY_VIOLATION": "FIREWALL_SECURITY",
    "NETWORK_CONNECTION": "FIREWALL_SECURITY",
    "ENDPOINT_SECURITY": "ENDPOINT_SECURITY",
    "MALWARE_EXECUTION": "ENDPOINT_SECURITY",
    "ENDPOINT_MALWARE": "ENDPOINT_SECURITY",
    "PROCESS_EXECUTION": "ENDPOINT_SECURITY",
    "FILE_MALWARE": "ENDPOINT_SECURITY",
    "CREDENTIAL_ACCESS": "ENDPOINT_SECURITY",
    "PRIVILEGE_ESCALATION": "ENDPOINT_SECURITY",
    "ENDPOINT_DEFENSE_EVASION": "ENDPOINT_SECURITY",
    "LATERAL_MOVEMENT": "ENDPOINT_SECURITY",
    "AUTHENTICATION_SECURITY": "AUTHENTICATION_SECURITY",
    "AUTHENTICATION": "AUTHENTICATION_SECURITY",
    "BRUTE_FORCE": "AUTHENTICATION_SECURITY",
    "DNS_SECURITY": "DNS_SECURITY",
    "DNS_TUNNELING": "DNS_SECURITY",
    "DATA_TRANSFER": "DATA_TRANSFER",
    "NETWORK_EXFILTRATION": "DATA_TRANSFER",
    "CLOUD_DATA_ACCESS": "DATA_TRANSFER",
    "IPS_IDS": "IPS_IDS",
    "WEB_ATTACK": "IPS_IDS",
    "CONFIGURATION_MONITORING": "CONFIGURATION_MONITORING",
    "OPERATIONAL_MONITORING": "OPERATIONAL_MONITORING",
    "THREAT_INTELLIGENCE": "THREAT_INTELLIGENCE",
    "GENERIC_UNKNOWN": "GENERIC_UNKNOWN",
    "GENERIC": "GENERIC_UNKNOWN",
    "UNKNOWN": "GENERIC_UNKNOWN",
}


_LATEST_FOUR_AGENT_PREFIXES = ("AIS42F-", "AIS42G-", "AIS42H-", "PHASE4-", "AIS43-")


def resolve_candidate_profile_flags(candidate_profile: Optional[str]) -> Dict[str, bool]:
    """Canonical profile capability resolver preventing version-drift bugs across services."""
    prof = str(candidate_profile or "").strip()
    is_ablation_raw = prof == "AIS42-ABLATION-A-RAW"
    is_c2 = prof.startswith("AIS41-C2-")
    is_ais42f = prof.startswith(_LATEST_FOUR_AGENT_PREFIXES)
    is_ais42e = is_ais42f or prof.startswith("AIS42E-")
    is_ais42d = is_ais42e or prof.startswith("AIS42D-")
    is_ais42c = is_ais42d or prof.startswith("AIS42C-")
    is_ais42b = is_ais42c or prof.startswith("AIS42B-")
    is_ais42a = prof.startswith("AIS42A-")
    is_ais42 = is_ais42b or is_ais42a or prof.startswith("AIS42-")
    is_c4f = is_ais42 or prof.startswith("AIS41-C4F-")
    is_c4e = is_c4f or prof.startswith("AIS41-C4E-")
    is_c4d = is_c4e or prof.startswith("AIS41-C4D-")
    is_c4c = is_c4d or prof.startswith("AIS41-C4C-")
    is_c4 = is_c4c or prof.startswith(("AIS41-C4-", "AIS41-C4A-", "AIS41-C4B-"))
    is_c3 = is_c4 or prof.startswith("AIS41-C3-")
    return {
        "is_ablation_raw": is_ablation_raw,
        "is_c2": is_c2,
        "is_c3": is_c3,
        "is_ais42f": is_ais42f,
        "is_ais42e": is_ais42e,
        "is_ais42d": is_ais42d,
        "is_ais42c": is_ais42c,
        "is_ais42b": is_ais42b,
        "is_ais42a": is_ais42a,
        "is_ais42": is_ais42,
        "is_c4f": is_c4f,
        "is_c4e": is_c4e,
        "is_c4d": is_c4d,
        "is_c4c": is_c4c,
        "is_c4": is_c4,
        "is_four_agent": is_ais42c,
    }


class VerdictSemanticsEngine:
    """Evaluates and reconciles multi-dimensional verdict semantics with external TP/FP/REQUIRES_ATTENTION."""

    @classmethod
    def canonical_archetype(
        cls,
        archetype: Optional[str],
        *,
        rule_id: Optional[str] = None,
        candidate_profile: Optional[str] = None,
    ) -> str:
        raw = str(archetype or "GENERIC_UNKNOWN").upper().strip()
        rid_l = str(rule_id or "").lower()
        flags = resolve_candidate_profile_flags(candidate_profile)
        if flags["is_ais42"] or candidate_profile:
            if raw in ("POLICY_VIOLATION", "WEB_FILTER_POLICY") or "web_pol" in rid_l:
                return "WEB_FILTER_POLICY"
        return CANONICAL_ARCHETYPE_MAP.get(raw, "GENERIC_UNKNOWN")

    @classmethod
    def get_mapping_rule(
        cls,
        archetype: Optional[str],
        *,
        rule_id: Optional[str] = None,
        candidate_profile: Optional[str] = None,
    ) -> SemanticMappingRule:
        canon = cls.canonical_archetype(archetype, rule_id=rule_id, candidate_profile=candidate_profile)
        flags = resolve_candidate_profile_flags(candidate_profile)
        if flags["is_c4"] and canon in AIS41_C4_SEMANTIC_OVERRIDES:
            return AIS41_C4_SEMANTIC_OVERRIDES[canon]
        if flags["is_c3"] and canon in AIS41_C3_SEMANTIC_OVERRIDES:
            return AIS41_C3_SEMANTIC_OVERRIDES[canon]
        if flags["is_c2"] and canon in AIS41_C2_SEMANTIC_OVERRIDES:
            return AIS41_C2_SEMANTIC_OVERRIDES[canon]
        if candidate_profile and canon in AIS41_C1_SEMANTIC_OVERRIDES:
            return AIS41_C1_SEMANTIC_OVERRIDES[canon]
        return DEFAULT_SEMANTIC_MAPPINGS.get(canon, DEFAULT_SEMANTIC_MAPPINGS["GENERIC_UNKNOWN"])

    @classmethod
    def list_semantic_mappings(cls) -> List[Dict[str, Any]]:
        return [m.model_dump(mode="json") for m in DEFAULT_SEMANTIC_MAPPINGS.values()]

    @classmethod
    def evaluate_semantics(
        cls,
        *,
        archetype: str,
        proposed_verdict: str,
        detection_validity: Optional[str] = None,
        activity_characterization: Optional[str] = None,
        authorization_status: Optional[str] = None,
        operational_impact: Optional[str] = None,
        mapping_override: Optional[SemanticMappingRule] = None,
        allow_unconfirmed_detection_for_behavioral_tp: bool = False,
        rule_id: Optional[str] = None,
        candidate_profile: Optional[str] = None,
    ) -> VerdictSemanticsEvaluation:
        """
        Validates internal semantic dimensions against the proposed external verdict
        according to the archetype's semantic mapping rule.
        """
        mapping = mapping_override or cls.get_mapping_rule(
            archetype, rule_id=rule_id, candidate_profile=candidate_profile
        )
        canon_arch = cls.canonical_archetype(
            archetype, rule_id=rule_id, candidate_profile=candidate_profile
        )
        prop = str(proposed_verdict or "REQUIRES_ATTENTION").upper().strip()
        if prop in ("INCONCLUSIVE", "INSUFFICIENT_EVIDENCE", "REQUIRES_ANALYST_ATTENTION"):
            prop = "REQUIRES_ATTENTION"

        def _enum_val(enum_cls, raw_val, default_val):
            try:
                return enum_cls(str(raw_val or "").upper().strip())
            except ValueError:
                return default_val

        dv = _enum_val(DetectionValidity, detection_validity, DetectionValidity.UNKNOWN)
        ac = _enum_val(ActivityCharacterization, activity_characterization, ActivityCharacterization.UNKNOWN)
        au = _enum_val(AuthorizationStatus, authorization_status, AuthorizationStatus.UNKNOWN)
        oi = _enum_val(OperationalImpact, operational_impact, OperationalImpact.UNKNOWN)

        issues: List[str] = []
        flags = resolve_candidate_profile_flags(candidate_profile)
        is_c2 = flags["is_c2"]
        is_c3 = flags["is_c3"]
        is_ais42f = flags["is_ais42f"]
        is_ais42e = flags["is_ais42e"]
        is_ais42b = flags["is_ais42b"]
        is_c4 = flags["is_c4"]
        is_c4d = flags["is_c4d"]
        is_c2_or_c3 = is_c2 or is_c3 or is_c4

        # Consistency checks between internal dimensions and proposed verdict
        if prop == "FALSE_POSITIVE":
            if ac == ActivityCharacterization.MALICIOUS:
                issues.append("Proposed FALSE_POSITIVE contradicts activity_characterization=MALICIOUS.")
            if mapping.archetype == "OPERATIONAL_MONITORING" and dv == DetectionValidity.CONFIRMED and ac == ActivityCharacterization.OPERATIONAL_ISSUE and au != AuthorizationStatus.VERIFIED_AUTHORIZED:
                if not is_c2_or_c3 or oi == OperationalImpact.CONFIRMED:
                    issues.append(
                        "Confirmed operational monitoring outage/delay without verified maintenance authorization "
                        "maps to TRUE_POSITIVE (operational detection), not FALSE_POSITIVE."
                    )
        elif prop == "TRUE_POSITIVE":
            if dv == DetectionValidity.NOT_CONFIRMED:
                if not (
                    allow_unconfirmed_detection_for_behavioral_tp
                    and ac in (ActivityCharacterization.MALICIOUS, ActivityCharacterization.SUSPICIOUS)
                ):
                    issues.append("Proposed TRUE_POSITIVE contradicts detection_validity=NOT_CONFIRMED.")
            if ac == ActivityCharacterization.BENIGN_AUTHORIZED and (
                au == AuthorizationStatus.VERIFIED_AUTHORIZED
                or (is_ais42e and mapping.archetype != "OPERATIONAL_MONITORING")
            ):
                issues.append("Proposed TRUE_POSITIVE contradicts activity_characterization=BENIGN_AUTHORIZED.")
            if ac == ActivityCharacterization.OPERATIONAL_ISSUE and not mapping.operational_is_tp_when_confirmed:
                is_lockout_rule = is_ais42b and mapping.archetype == "AUTHENTICATION_SECURITY" and "lockout" in str(rule_id or "").lower()
                if not (is_c2 and mapping.archetype == "CONFIGURATION_MONITORING") and not (is_lockout_rule and dv == DetectionValidity.CONFIRMED and au != AuthorizationStatus.VERIFIED_AUTHORIZED):
                    issues.append(
                        f"Archetype {canon_arch} does not map purely benign OPERATIONAL_ISSUE to TRUE_POSITIVE."
                    )
            if is_ais42f and mapping.archetype == "OPERATIONAL_MONITORING" and oi == OperationalImpact.NOT_DETECTED:
                issues.append(
                    "Proposed TRUE_POSITIVE for OPERATIONAL_MONITORING contradicts operational_impact=NOT_DETECTED."
                )

        # Derive expected verdict from semantic dimensions when dimensions are explicitly populated
        derived = prop
        rationale_parts: List[str] = [f"Archetype={canon_arch} ({mapping.detection_objective_type})"]

        if dv == DetectionValidity.CONFIRMED:
            if ac == ActivityCharacterization.OPERATIONAL_ISSUE and mapping.operational_is_tp_when_confirmed:
                if au == AuthorizationStatus.VERIFIED_AUTHORIZED:
                    derived = "FALSE_POSITIVE"
                    rationale_parts.append("Confirmed operational alert inside verified maintenance/exception -> FALSE_POSITIVE")
                elif is_c4d and oi == OperationalImpact.NOT_DETECTED:
                    derived = "FALSE_POSITIVE"
                    rationale_parts.append("Informational operational telemetry without service outage impact -> FALSE_POSITIVE")
                else:
                    derived = "TRUE_POSITIVE"
                    rationale_parts.append("Confirmed operational health outage/delay -> TRUE_POSITIVE (PROVISIONAL)")
            elif ac == ActivityCharacterization.MALICIOUS:
                derived = "TRUE_POSITIVE"
                rationale_parts.append("Confirmed malicious activity -> TRUE_POSITIVE")
            elif ac == ActivityCharacterization.BENIGN_AUTHORIZED and au == AuthorizationStatus.VERIFIED_AUTHORIZED:
                derived = "FALSE_POSITIVE"
                rationale_parts.append("Verified authorized benign activity -> FALSE_POSITIVE")
            elif mapping.archetype == "CONFIGURATION_MONITORING":
                if au == AuthorizationStatus.VERIFIED_AUTHORIZED:
                    derived = "FALSE_POSITIVE"
                    rationale_parts.append("Authorized configuration change -> FALSE_POSITIVE")
                elif au == AuthorizationStatus.VERIFIED_UNAUTHORIZED:
                    derived = "TRUE_POSITIVE"
                    rationale_parts.append("Unauthorized configuration change -> TRUE_POSITIVE")

        return VerdictSemanticsEvaluation(
            detection_validity=dv,
            activity_characterization=ac,
            authorization_status=au,
            operational_impact=oi,
            derived_verdict=derived,
            proposed_verdict=prop,
            is_semantically_consistent=(len(issues) == 0),
            consistency_issues=issues,
            mapping_rationale="; ".join(rationale_parts),
            approval_state=mapping.approval_state,
        )
