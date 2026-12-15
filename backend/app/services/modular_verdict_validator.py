"""
AIS 3.2 — Modular Rule-Aware Independent Verdict Validator.

Composable, declarative validation architecture covering all 11 canonical archetypes
plus legacy CrowdStrike & Prisma SASE compatibility without universal endpoint coupling.

Modules executed in deterministic order:
  1. Core Verdict Schema Validator
  2. Evidence Reference Validator
  3. Claim Grounding Validator
  4. Rule Criteria & Detection Semantics Validator
  5. Organizational Context & Authorization Evidence Validator
  6. Archetype Declarative Validator (dispatched by canonical archetype)
  7. Verdict-to-Reasoning & Semantic Consistency Validator
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple

from app.schemas.canonical_evidence import EvidenceNormalizationResult
from app.schemas.dynamic_rule_contract import DynamicRuleContract
from app.schemas.evidence_claim import ClaimGroundingResult
from app.schemas.evidence_contract import RuleEvidenceContract
from app.schemas.evidence_preflight import PreflightValidationResult
from app.schemas.verdict_validation import VerdictValidationResult
from app.services.confidence_normalizer import ConfidenceNormalizer
from app.services.independent_verdict_validator import IndependentVerdictValidator
from app.services.reasoning_integrity_engine import ReasoningIntegrityEngine
from app.services.verdict_semantics_engine import VerdictSemanticsEngine


@dataclass(frozen=True)
class ArchetypeValidatorProfile:
    module_name: str
    canonical_archetype: str
    requires_endpoint_process_for_tp: bool
    requires_affirmative_auth_for_fp: bool
    allows_siem_reported_detection_tp: bool
    allows_blocked_traffic_as_tp: bool
    min_grounded_claims_for_decisive: int = 1
    required_signal_fields: Tuple[str, ...] = ()


# Declarative validation profiles for all 11 canonical AIS 3.2 archetypes
ARCHETYPE_VALIDATOR_PROFILES: Dict[str, ArchetypeValidatorProfile] = {
    "NETWORK_RECONNAISSANCE": ArchetypeValidatorProfile(
        module_name="NetworkReconnaissanceValidator",
        canonical_archetype="NETWORK_RECONNAISSANCE",
        requires_endpoint_process_for_tp=False,
        requires_affirmative_auth_for_fp=True,
        allows_siem_reported_detection_tp=True,
        allows_blocked_traffic_as_tp=True,
        required_signal_fields=("network.source_ip", "security.event_type", "scan.connection_count", "network.destination_port", "network.destination_ip"),
    ),
    "FIREWALL_SECURITY": ArchetypeValidatorProfile(
        module_name="FirewallSecurityValidator",
        canonical_archetype="FIREWALL_SECURITY",
        requires_endpoint_process_for_tp=False,
        requires_affirmative_auth_for_fp=True,
        allows_siem_reported_detection_tp=True,
        allows_blocked_traffic_as_tp=True,
        required_signal_fields=("network.source_ip", "network.destination_ip", "security.event_type", "security.action", "webCategory"),
    ),
    "ENDPOINT_SECURITY": ArchetypeValidatorProfile(
        module_name="EndpointSecurityValidator",
        canonical_archetype="ENDPOINT_SECURITY",
        requires_endpoint_process_for_tp=True,
        requires_affirmative_auth_for_fp=True,
        allows_siem_reported_detection_tp=False,
        allows_blocked_traffic_as_tp=True,
        required_signal_fields=("process.name", "process.command_line", "file.name", "file.hash_sha256", "endpoint.hostname"),
    ),
    "AUTHENTICATION_SECURITY": ArchetypeValidatorProfile(
        module_name="AuthenticationValidator",
        canonical_archetype="AUTHENTICATION_SECURITY",
        requires_endpoint_process_for_tp=False,
        requires_affirmative_auth_for_fp=True,
        allows_siem_reported_detection_tp=True,
        allows_blocked_traffic_as_tp=True,
        required_signal_fields=("user.name", "network.source_ip", "endpoint.hostname", "security.event_type", "auth.result"),
    ),
    "DNS_SECURITY": ArchetypeValidatorProfile(
        module_name="DNSValidator",
        canonical_archetype="DNS_SECURITY",
        requires_endpoint_process_for_tp=False,
        requires_affirmative_auth_for_fp=True,
        allows_siem_reported_detection_tp=True,
        allows_blocked_traffic_as_tp=True,
        required_signal_fields=("network.source_ip", "network.destination_ip", "network.destination_domain", "dns.query_name", "security.event_type"),
    ),
    "DATA_TRANSFER": ArchetypeValidatorProfile(
        module_name="DataTransferValidator",
        canonical_archetype="DATA_TRANSFER",
        requires_endpoint_process_for_tp=False,
        requires_affirmative_auth_for_fp=True,
        allows_siem_reported_detection_tp=True,
        allows_blocked_traffic_as_tp=False,
        required_signal_fields=("network.source_ip", "network.destination_ip", "network.bytes_out", "sentBytes64", "security.event_type"),
    ),
    "IPS_IDS": ArchetypeValidatorProfile(
        module_name="IPSIDSValidator",
        canonical_archetype="IPS_IDS",
        requires_endpoint_process_for_tp=False,
        requires_affirmative_auth_for_fp=True,
        allows_siem_reported_detection_tp=True,
        allows_blocked_traffic_as_tp=True,
        required_signal_fields=("network.source_ip", "network.destination_ip", "security.event_type", "security.message", "http.url"),
    ),
    "CONFIGURATION_MONITORING": ArchetypeValidatorProfile(
        module_name="ConfigurationMonitoringValidator",
        canonical_archetype="CONFIGURATION_MONITORING",
        requires_endpoint_process_for_tp=False,
        requires_affirmative_auth_for_fp=True,
        allows_siem_reported_detection_tp=True,
        allows_blocked_traffic_as_tp=False,
        required_signal_fields=("security.event_type", "endpoint.hostname", "user.name", "security.message"),
    ),
    "OPERATIONAL_MONITORING": ArchetypeValidatorProfile(
        module_name="OperationalMonitoringValidator",
        canonical_archetype="OPERATIONAL_MONITORING",
        requires_endpoint_process_for_tp=False,
        requires_affirmative_auth_for_fp=False,
        allows_siem_reported_detection_tp=True,
        allows_blocked_traffic_as_tp=False,
        required_signal_fields=("security.event_type", "endpoint.hostname", "endpoint.ip", "security.message"),
    ),
    "THREAT_INTELLIGENCE": ArchetypeValidatorProfile(
        module_name="ThreatIntelligenceValidator",
        canonical_archetype="THREAT_INTELLIGENCE",
        requires_endpoint_process_for_tp=False,
        requires_affirmative_auth_for_fp=True,
        allows_siem_reported_detection_tp=True,
        allows_blocked_traffic_as_tp=True,
        required_signal_fields=("network.source_ip", "network.destination_ip", "security.event_type", "security.action"),
    ),
    "GENERIC_UNKNOWN": ArchetypeValidatorProfile(
        module_name="UnknownRuleSafetyValidator",
        canonical_archetype="GENERIC_UNKNOWN",
        requires_endpoint_process_for_tp=False,
        requires_affirmative_auth_for_fp=True,
        allows_siem_reported_detection_tp=False,
        allows_blocked_traffic_as_tp=False,
        required_signal_fields=("security.event_type",),
    ),
    "WEB_FILTER_POLICY": ArchetypeValidatorProfile(
        module_name="WebFilterPolicyValidator",
        canonical_archetype="WEB_FILTER_POLICY",
        requires_endpoint_process_for_tp=False,
        requires_affirmative_auth_for_fp=False,
        allows_siem_reported_detection_tp=False,
        allows_blocked_traffic_as_tp=False,
        required_signal_fields=("network.source_ip", "network.destination_ip", "security.action", "webCategory", "network.destination_domain", "security.event_type"),
    ),
}


class ModularVerdictValidator:
    """
    AIS 3.2 Modular Independent Verdict Validator.
    Replaces universal endpoint-only coupling with rule-contract & archetype-aware validation,
    while delegating legacy CrowdStrike / Prisma SASE cases cleanly to preserve backward compatibility.
    """

    VALIDATOR_VERSION = "3.2.0"

    @staticmethod
    def _event_level_event_types(records: Any, rule_id_l: str = "") -> set[str]:
        """Return observed raw event types excluding incident-level rule identifiers."""
        raw_ets = {
            str(r.observed_value or "").lower().strip()
            for r in records
            if str(getattr(r, "source_field", "") or "").lower() in ("security.event_type", "security.raw_event_type")
            and str(getattr(r, "observed_value", "") or "").strip()
        }
        non_rule = {
            et for et in raw_ets
            if not et.startswith("ph_rule_") and (not rule_id_l or et != rule_id_l)
        }
        return non_rule or raw_ets

    @classmethod
    def get_module_registry(cls) -> List[Dict[str, Any]]:
        return [
            {
                "module_name": p.module_name,
                "canonical_archetype": p.canonical_archetype,
                "requires_endpoint_process_for_tp": p.requires_endpoint_process_for_tp,
                "requires_affirmative_auth_for_fp": p.requires_affirmative_auth_for_fp,
                "allows_siem_reported_detection_tp": p.allows_siem_reported_detection_tp,
                "allows_blocked_traffic_as_tp": p.allows_blocked_traffic_as_tp,
            }
            for p in ARCHETYPE_VALIDATOR_PROFILES.values()
        ]

    @classmethod
    def validate(
        cls,
        *,
        incident_id: str,
        proposed_verdict: str,
        raw_model_confidence: float,
        preflight: PreflightValidationResult,
        claim_grounding: ClaimGroundingResult,
        normalization_result: EvidenceNormalizationResult,
        legacy_contract: RuleEvidenceContract,
        dynamic_contract: DynamicRuleContract,
        org_context: Optional[Dict[str, Any]] = None,
        model_output: Optional[Dict[str, Any]] = None,
        structured_check: Optional[Dict[str, Any]] = None,
        allow_provisional_contracts: bool = True,
        candidate_profile: Optional[str] = None,
        deterministic_facts: Optional[List[Any]] = None,
    ) -> VerdictValidationResult:
        """
        Executes modular validation across all checks and returns rich VerdictValidationResult.
        """
        mo = model_output or {}
        rule_id_l = (dynamic_contract.fortisiem_rule_id or "").lower()
        use_ais42f = bool(candidate_profile and str(candidate_profile).startswith(("AIS42F-", "AIS42G-", "AIS42H-")))
        use_ais42e = use_ais42f or bool(candidate_profile and str(candidate_profile).startswith("AIS42E-"))
        use_ais42d = use_ais42e or bool(candidate_profile and str(candidate_profile).startswith("AIS42D-"))
        use_ais42c = use_ais42d or bool(candidate_profile and str(candidate_profile).startswith("AIS42C-"))
        use_ais42b = use_ais42c or bool(candidate_profile and str(candidate_profile).startswith("AIS42B-"))
        use_ais42 = use_ais42b or bool(candidate_profile and str(candidate_profile).startswith(("AIS42-", "AIS42A-")))
        use_c4f = use_ais42 or bool(candidate_profile and str(candidate_profile).startswith("AIS41-C4F-"))
        use_c4d = use_c4f or bool(candidate_profile and str(candidate_profile).startswith(("AIS41-C4D-", "AIS41-C4E-")))
        use_c4c = use_c4d or bool(candidate_profile and str(candidate_profile).startswith("AIS41-C4C-"))
        use_c4 = use_c4c or bool(candidate_profile and str(candidate_profile).startswith(("AIS41-C4-", "AIS41-C4A-", "AIS41-C4B-")))
        use_c3 = use_c4 or bool(candidate_profile and str(candidate_profile).startswith("AIS41-C3-"))
        use_c2 = bool(candidate_profile and str(candidate_profile).startswith("AIS41-C2-"))
        use_sem_c1 = use_c3 or use_c2 or candidate_profile in ("AIS41-C1-EXP1-PROMPT", "AIS41-C1-EXP3-VALIDATOR", "AIS41-C1-CANDIDATE")
        use_val_c1 = use_c3 or use_c2 or candidate_profile in ("AIS41-C1-EXP3-VALIDATOR", "AIS41-C1-CANDIDATE")
        sem_mapping = VerdictSemanticsEngine.get_mapping_rule(
            dynamic_contract.rule_archetype,
            rule_id=dynamic_contract.fortisiem_rule_id,
            candidate_profile=(candidate_profile if use_sem_c1 else None),
        )
        canon_arch = VerdictSemanticsEngine.canonical_archetype(
            dynamic_contract.rule_archetype,
            rule_id=dynamic_contract.fortisiem_rule_id,
            candidate_profile=(candidate_profile if use_sem_c1 else None),
        )

        # Preserve exact legacy CrowdStrike / Prisma SASE validator behavior
        if (
            canon_arch == "ENDPOINT_SECURITY"
            or "cs_suspicious" in rule_id_l
            or "crowdstrike" in rule_id_l
            or "prisma" in rule_id_l
            or "suspicious_file" in rule_id_l
        ):
            leg = IndependentVerdictValidator.validate_verdict(
                incident_id=incident_id,
                proposed_verdict=proposed_verdict,
                raw_model_confidence=raw_model_confidence,
                preflight=preflight,
                claim_grounding=claim_grounding,
                normalization_result=normalization_result,
                contract=legacy_contract,
                allow_simulation=allow_provisional_contracts,
                model_reason=str(mo.get("reason") or ""),
                contradictory_evidence=mo.get("contradictory_evidence"),
                confidence_scale=mo.get("confidence_scale"),
            )
            leg.validator_module = "LegacyEndpointOrPrismaValidator"
            return leg

        profile = ARCHETYPE_VALIDATOR_PROFILES.get(canon_arch, ARCHETYPE_VALIDATOR_PROFILES["GENERIC_UNKNOWN"])
        raw_prop = str(proposed_verdict or "REQUIRES_ATTENTION").upper().strip()
        if raw_prop in ("REQUIRES_ANALYST_ATTENTION", "INCONCLUSIVE", "INSUFFICIENT_EVIDENCE"):
            clean_prop = "REQUIRES_ATTENTION"
        else:
            clean_prop = raw_prop

        reason_codes: List[str] = []
        contradictions: List[str] = list(preflight.detected_contradictions)
        for ce in (mo.get("contradictory_evidence") or []):
            if str(ce).strip():
                contradictions.append(str(ce).strip())
        unsupported_claims: List[Dict[str, Any]] = list(claim_grounding.unsupported_claim_details)
        model_reason = str(mo.get("reason") or "")

        failed_check: Optional[str] = None
        failure_severity: Optional[str] = None
        failure_classification: Optional[str] = None
        evidence_ref: Optional[str] = None

        # 1. Core Verdict Schema Validator
        if structured_check and (structured_check.get("truncated_output") or not structured_check.get("schema_valid", True)):
            is_trunc = bool(structured_check.get("truncated_output"))
            return VerdictValidationResult(
                incident_id=incident_id,
                proposed_verdict=clean_prop if clean_prop in ("TRUE_POSITIVE", "FALSE_POSITIVE", "REQUIRES_ATTENTION") else "REQUIRES_ATTENTION",
                final_verdict="REQUIRES_ATTENTION",
                validation_status="TRUNCATED_OUTPUT" if is_trunc else "INVALID_MODEL_OUTPUT",
                validation_reason_codes=["OUTPUT_TRUNCATED" if is_trunc else "MODEL_OUTPUT_INVALID"],
                is_decisive_accepted=False,
                evidence_completeness=preflight.evidence_completeness,
                grounding_ratio=claim_grounding.grounding_ratio,
                total_claims_count=claim_grounding.total_claims,
                grounded_claims_count=claim_grounding.grounded_claims,
                unsupported_claims_count=claim_grounding.unsupported_claims,
                missing_evidence_fields=preflight.missing_evidence_fields,
                unsupported_claims=unsupported_claims,
                detected_contradictions=contradictions,
                analyst_action_directive="Model emitted truncated or malformed structured JSON output.",
                contract_id=dynamic_contract.contract_id,
                contract_version=dynamic_contract.contract_version,
                validator_version=cls.VALIDATOR_VERSION,
                raw_model_confidence=raw_model_confidence,
                validator_module="CoreVerdictSchemaValidator",
                failed_check="STRUCTURED_OUTPUT_SCHEMA",
                failure_severity="HIGH",
                failure_classification="SCHEMA_ERROR",
            )

        if clean_prop not in ("TRUE_POSITIVE", "FALSE_POSITIVE", "REQUIRES_ATTENTION"):
            return VerdictValidationResult(
                incident_id=incident_id,
                proposed_verdict="REQUIRES_ATTENTION",
                final_verdict="REQUIRES_ATTENTION",
                validation_status="INVALID_MODEL_OUTPUT",
                validation_reason_codes=["MODEL_OUTPUT_INVALID"],
                is_decisive_accepted=False,
                evidence_completeness=preflight.evidence_completeness,
                grounding_ratio=claim_grounding.grounding_ratio,
                analyst_action_directive=f"Unsupported verdict label '{proposed_verdict}'.",
                contract_id=dynamic_contract.contract_id,
                contract_version=dynamic_contract.contract_version,
                validator_version=cls.VALIDATOR_VERSION,
                raw_model_confidence=raw_model_confidence,
                validator_module="CoreVerdictSchemaValidator",
                failed_check="VERDICT_ENUM",
                failure_severity="HIGH",
                failure_classification="SCHEMA_ERROR",
            )

        norm_conf = ConfidenceNormalizer.normalize(raw_model_confidence, mo.get("confidence_scale"))
        if not norm_conf.is_valid and clean_prop in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
            return VerdictValidationResult(
                incident_id=incident_id,
                proposed_verdict=clean_prop,
                final_verdict="REQUIRES_ATTENTION",
                validation_status="INVALID_MODEL_OUTPUT",
                validation_reason_codes=[norm_conf.interpretation, "MODEL_OUTPUT_INVALID"],
                is_decisive_accepted=False,
                evidence_completeness=preflight.evidence_completeness,
                grounding_ratio=claim_grounding.grounding_ratio,
                analyst_action_directive=norm_conf.error_message or "Invalid confidence score.",
                contract_id=dynamic_contract.contract_id,
                contract_version=dynamic_contract.contract_version,
                validator_version=cls.VALIDATOR_VERSION,
                raw_model_confidence=raw_model_confidence,
                validator_module="CoreVerdictSchemaValidator",
                failed_check="CONFIDENCE_SCALE",
                failure_severity="MEDIUM",
                failure_classification="SCHEMA_ERROR",
            )

        final_verdict = clean_prop
        validation_status = "VALIDATED"
        action_directive = "Verdict validated against dynamic rule contract and canonical evidence."
        is_decisive = False

        # 2. Contract Approval Check (skipped when provisional development/advisory contracts are explicitly permitted)
        if not allow_provisional_contracts and dynamic_contract.approval_state.value != "APPROVED":
            final_verdict = "REQUIRES_ATTENTION"
            validation_status = "ABSTAINED"
            reason_codes.append("EVIDENCE_CONTRACT_UNVERIFIED")
            failed_check = "CONTRACT_APPROVAL"
            failure_severity = "MEDIUM"
            failure_classification = "POLICY_GOVERNANCE"
            action_directive = "Rule contract is provisional and requires approval before non-advisory enforcement."

        # 3. Mandatory Evidence Completeness
        if preflight.critical_missing_fields and clean_prop in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
            final_verdict = "REQUIRES_ATTENTION"
            validation_status = "INSUFFICIENT_EVIDENCE"
            reason_codes.append("EVIDENCE_MISSING")
            failed_check = "MANDATORY_EVIDENCE"
            failure_severity = "HIGH"
            failure_classification = "EVIDENCE_INSUFFICIENCY"
            action_directive = f"Missing critical mandatory evidence: {', '.join(preflight.critical_missing_fields)}."

        # 4. Claim Grounding & Evidence References (distinguish material vs non-material defects under AIS42)
        if (claim_grounding.has_hallucinations or claim_grounding.unsupported_claims > 0) and clean_prop in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
            material_unsup = []
            non_material_unsup = []
            for c in claim_grounding.claims:
                if not c.is_grounded:
                    c_field_l = str(getattr(c, "field", "") or "").lower()
                    c_stat = str(getattr(c, "grounding_status", "") or "").upper()
                    _non_mat_tokens = ("rule.threshold", "rule_version", "historical")
                    if use_ais42c:
                        _non_mat_tokens = _non_mat_tokens + (
                            "scan.connection_count", "scan.policy", "scan.tcp", "destination_ports",
                            "rule.description", "telemetry.population", "network.destination_ip_count",
                        )
                    is_non_material = bool(
                        use_ais42
                        and claim_grounding.grounded_claims >= 1
                        and not claim_grounding.has_hallucinations
                        and c_stat not in ("UNSUPPORTED_PREDICATE", "INCOMPATIBLE_EVIDENCE_TYPE", "EVIDENCE_VALUE_MISMATCH")
                        and any(tok in c_field_l for tok in _non_mat_tokens)
                    )
                    if is_non_material:
                        non_material_unsup.append(c)
                    else:
                        material_unsup.append(c)
            if material_unsup or claim_grounding.has_hallucinations:
                final_verdict = "REQUIRES_ATTENTION"
                validation_status = "REJECTED"
                for c in (material_unsup or claim_grounding.claims):
                    if not c.is_grounded:
                        evidence_ref = ", ".join(c.evidence_ids) if getattr(c, "evidence_ids", None) else c.field
                        if c.grounding_status not in reason_codes:
                            reason_codes.append(c.grounding_status or "UNSUPPORTED_CLAIM")
                if "UNSUPPORTED_CLAIM" not in reason_codes:
                    reason_codes.append("UNSUPPORTED_CLAIM")
                failed_check = "CLAIM_GROUNDING"
                failure_severity = "HIGH"
                failure_classification = "UNSUPPORTED_CLAIM"
                action_directive = "One or more material factual claims could not be grounded in canonical evidence."
            elif non_material_unsup:
                reason_codes.append("NON_MATERIAL_EXPLANATION_DEFECT")

        # 5. Reasoning Integrity Cross-Validation
        reasoning_res = ReasoningIntegrityEngine.evaluate_reasoning_integrity(
            incident_id=incident_id,
            proposed_verdict=clean_prop,
            model_reason=model_reason,
            supporting_claims=claim_grounding.claims,
            normalization_result=normalization_result,
            contradictory_evidence=mo.get("contradictory_evidence"),
        )
        if not reasoning_res.is_valid:
            contradictions.extend(c for c in reasoning_res.detected_contradictions if c not in contradictions)
            reason_codes.extend(rc for rc in reasoning_res.reason_codes if rc not in reason_codes)
            if clean_prop in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
                final_verdict = "REQUIRES_ATTENTION"
                validation_status = "REASONING_CONTRADICTION"
                failed_check = "REASONING_INTEGRITY"
                failure_severity = "HIGH"
                failure_classification = "CONTRADICTION"
                action_directive = reasoning_res.analyst_action_directive

        # 5b. AIS41-C3 Deterministic Fact & Mandatory Rule Condition Contradiction Check
        facts_map: Dict[str, Any] = {}
        for f_obj in (deterministic_facts or []):
            fid_k = getattr(f_obj, "fact_id", None) if not isinstance(f_obj, dict) else f_obj.get("fact_id")
            fval_v = getattr(f_obj, "fact_value", None) if not isinstance(f_obj, dict) else f_obj.get("fact_value")
            if fid_k:
                facts_map[str(fid_k).upper()] = fval_v

        if use_c3 and final_verdict in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
            reason_l_c3 = model_reason.lower()
            bs_val = facts_map.get("FACT-DIST-BYTES-SENT")
            br_val = facts_map.get("FACT-DIST-BYTES-RECV")
            fw_val = facts_map.get("FACT-DIST-FW-ACTIONS")
            scope_val = facts_map.get("FACT-DIST-TRAFFIC-SCOPE")
            c3_contra: Optional[str] = None
            if any(p in reason_l_c3 for p in ("zero bytes exchanged", "no bytes sent or received", "0 bytes sent and 0 bytes received", "no data was sent or received")):
                if (isinstance(bs_val, (int, float)) and bs_val > 0) or (isinstance(br_val, (int, float)) and br_val > 0):
                    c3_contra = f"Model claimed zero bytes exchanged, contradicting deterministic facts (sent={bs_val}, received={br_val})."
            if not c3_contra and any(p in reason_l_c3 for p in ("all events were denied", "all traffic was denied", "100% denied", "all events resulted in a deny")):
                if isinstance(fw_val, dict) and fw_val:
                    fw_keys_l = {str(k).lower() for k in fw_val.keys()}
                    if fw_keys_l & {"accept", "allow", "permit"} and not (fw_keys_l & {"deny", "denied", "block", "blocked", "drop"}):
                        c3_contra = f"Model claimed traffic was denied, contradicting firewall_action_distribution={fw_val}."
            if not c3_contra and any(p in reason_l_c3 for p in ("internal-to-internal", "strictly internal", "only internal destinations")):
                if isinstance(scope_val, dict) and any("EXTERNAL" in str(k).upper() for k in scope_val.keys()):
                    c3_contra = f"Model claimed strictly internal traffic, contradicting traffic_scope_distribution={scope_val}."
            if c3_contra:
                contradictions.append(c3_contra)
                reason_codes.append("REASONING_CONTRADICTION")
                final_verdict = "REQUIRES_ATTENTION"
                validation_status = "REASONING_CONTRADICTION"
                failed_check = "FACT_CONDITION_CONTRADICTION"
                failure_severity = "HIGH"
                failure_classification = "CONTRADICTION"
                action_directive = c3_contra

        # 5c. AIS 4.2 Narrative High-Risk Assertion Guard (prevents Gate 7 unsupported narrative claims)
        if use_ais42 and final_verdict in ("TRUE_POSITIVE", "FALSE_POSITIVE") and model_reason:
            from app.services.verdict_governance_engine import _HIGH_RISK_CLAIM_PATTERNS, _is_negated_narrative_match

            present_attr_keys = {str(r.source_field or "").lower() for r in normalization_result.records if r.observed_value not in (None, "")}
            has_org_auth_42 = bool(org_context and org_context.get("authorizes_activity") is True)
            has_ti_42 = any(
                k.startswith(("threat_intel.", "ioc.", "reputation.", "mitre."))
                or ("misp" in str(r.observed_value or "").lower())
                for r in normalization_result.records
                for k in (str(r.source_field or "").lower(),)
            )
            br_v42 = facts_map.get("FACT-DIST-BYTES-RECV")
            fw_v42 = facts_map.get("FACT-DIST-FW-ACTIONS")
            all_blk_42 = isinstance(fw_v42, dict) and bool(fw_v42) and all(
                str(k).lower() in ("blocked", "block", "deny", "denied", "drop", "dropped") for k in fw_v42.keys()
            )
            any_recv_42 = isinstance(br_v42, (int, float)) and br_v42 > 0
            for risk_name, pat, req_signals in _HIGH_RISK_CLAIM_PATTERNS:
                if pat.search(model_reason):
                    if risk_name == "organizational_authorization" and has_org_auth_42:
                        continue
                    if risk_name == "malicious_reputation" and has_ti_42:
                        continue
                    if risk_name == "successful_application_communication" and any_recv_42 and not all_blk_42:
                        continue
                    if any(rs in present_attr_keys for rs in req_signals):
                        continue
                    if not _is_negated_narrative_match(model_reason, pat):
                        final_verdict = "REQUIRES_ATTENTION"
                        validation_status = "REJECTED"
                        reason_codes.append("UNSUPPORTED_CLAIM")
                        failed_check = f"NARRATIVE_HIGH_RISK_{risk_name.upper()}"
                        failure_severity = "HIGH"
                        failure_classification = "UNSUPPORTED_CLAIM"
                        action_directive = f"Narrative asserts unsupported '{risk_name}' without authoritative telemetry/TI corroboration."
                        break

        # 6. Verdict Semantics Consistency Check
        sem_eval = VerdictSemanticsEngine.evaluate_semantics(
            archetype=canon_arch,
            proposed_verdict=clean_prop,
            detection_validity=mo.get("detection_validity"),
            activity_characterization=mo.get("activity_characterization"),
            authorization_status=mo.get("authorization_status"),
            operational_impact=mo.get("operational_impact"),
            allow_unconfirmed_detection_for_behavioral_tp=use_val_c1,
            rule_id=dynamic_contract.fortisiem_rule_id,
            candidate_profile=(candidate_profile if use_sem_c1 else None),
        )
        if not sem_eval.is_semantically_consistent and clean_prop in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
            final_verdict = "REQUIRES_ATTENTION"
            validation_status = "VERDICT_EVIDENCE_CONFLICT"
            reason_codes.append("SEMANTIC_DIMENSION_CONTRADICTION")
            failed_check = "SEMANTIC_CONSISTENCY"
            failure_severity = "HIGH"
            failure_classification = "CONTRADICTION"
            action_directive = "; ".join(sem_eval.consistency_issues)

        # 7. Archetype-Aware Criteria & Authorization Validation (No endpoint coupling!)
        available_fields = {r.source_field for r in normalization_result.records if r.observed_value not in (None, "", "null")}
        grounded_claims = [c for c in claim_grounding.claims if c.is_grounded]
        au_raw = str(mo.get("authorization_status") or "UNKNOWN").upper().strip()
        has_org_auth = bool(org_context and org_context.get("authorizes_activity") is True)
        has_org_prohibition = bool(
            org_context
            and any(
                isinstance(m, dict)
                and (
                    str(m.get("context_type") or "").upper() in ("PROHIBITED_SOFTWARE", "THREAT_CONTEXT")
                    or bool((m.get("metadata_json") or {}).get("prohibited"))
                )
                for m in (org_context.get("matched_records") or [])
            )
        )
        authoritative_auth_fields = {
            "authorization.ticket_id", "authorization.change_ticket", "authorization.change_request",
            "itsm.ticket_id", "change_management.ticket", "policy.approved_baseline",
        }
        has_telemetry_auth = any(r.source_field in authoritative_auth_fields for r in normalization_result.records)

        if final_verdict == "TRUE_POSITIVE":
            # Unknown rules require explicit corroborated security/policy evidence
            if canon_arch == "GENERIC_UNKNOWN" and (not dynamic_contract.is_supported_rule) and len(grounded_claims) < 1:
                final_verdict = "REQUIRES_ATTENTION"
                validation_status = "INSUFFICIENT_EVIDENCE"
                reason_codes.append("UNSUPPORTED_RULE_ABSTENTION")
                failed_check = "UNKNOWN_RULE_SAFETY"
                failure_severity = "MEDIUM"
                failure_classification = "EVIDENCE_INSUFFICIENCY"
                action_directive = "Unclassified rule requires grounded supporting evidence or manual review."
            elif len(grounded_claims) < profile.min_grounded_claims_for_decisive and not (
                use_ais42c
                and canon_arch == "THREAT_INTELLIGENCE"
                and claim_grounding.total_claims == 0
                and claim_grounding.unsupported_claims == 0
                and len(normalization_result.records) > 0
                and any(
                    "misp" in str(r.observed_value or "").lower()
                    or str(r.source_field or "").lower().startswith(("threat_intel.", "ioc."))
                    for r in normalization_result.records
                )
            ):
                final_verdict = "REQUIRES_ATTENTION"
                validation_status = "INSUFFICIENT_EVIDENCE"
                reason_codes.append("TP_CRITERIA_UNSATISFIED")
                failed_check = "GROUNDED_CLAIM_MINIMUM"
                failure_severity = "MEDIUM"
                failure_classification = "EVIDENCE_INSUFFICIENCY"
                action_directive = "Decisive TRUE_POSITIVE requires at least one grounded canonical evidence claim."
            elif not (available_fields & set(profile.required_signal_fields) or available_fields):
                final_verdict = "REQUIRES_ATTENTION"
                validation_status = "INSUFFICIENT_EVIDENCE"
                reason_codes.append("TP_CRITERIA_UNSATISFIED")
                failed_check = "ARCHETYPE_SIGNAL_PRESENCE"
                failure_severity = "MEDIUM"
                failure_classification = "EVIDENCE_INSUFFICIENCY"
                action_directive = f"Missing expected telemetry fields for {canon_arch}."
            elif has_org_auth and canon_arch in ("NETWORK_RECONNAISSANCE", "CONFIGURATION_MONITORING", "DNS_SECURITY", "DATA_TRANSFER"):
                has_malicious_coexistence = (
                    has_org_prohibition
                    or (isinstance(org_context, dict) and org_context.get("covers_all_represented_activity") is False)
                    or any(
                        any(
                            tok in f"{str(c.field or '').lower()} {str(c.claim_text or '').lower()} {str(c.asserted_value or '').lower()}"
                            for tok in ("threat_intel", "ioc.", "reputation.", "malware", "exploit", "edr.compromise", "ransomware")
                        )
                        for c in grounded_claims
                    )
                    or any(
                        str(r.source_field or "").lower().startswith(("threat_intel.", "ioc.", "edr.compromise"))
                        or "misp" in str(r.observed_value or "").lower()
                        for r in normalization_result.records
                    )
                )
                final_verdict = "REQUIRES_ATTENTION"
                if has_malicious_coexistence:
                    validation_status = "CONFLICTING_EVIDENCE"
                    reason_codes.append("ORG_AUTH_MALICIOUS_CONFLICT")
                    failed_check = "ORG_CONTEXT_CONFLICT_ESCALATION"
                    failure_severity = "HIGH"
                    failure_classification = "CONTRADICTION"
                    action_directive = (
                        "Verified organizational authorization coexists with threat-intel/compromise indicators or partial entity coverage; "
                        "escalate for analyst review (never auto-dismiss as benign)."
                    )
                else:
                    validation_status = "REJECTED"
                    reason_codes.append("BENIGN_CONTEXT_CONTRADICTION")
                    failed_check = "ORG_CONTEXT_CONFLICT"
                    failure_severity = "HIGH"
                    failure_classification = "CONTRADICTION"
                    action_directive = "TRUE_POSITIVE conflicts with verified organizational authorization context."
            elif use_c4c and canon_arch == "DNS_SECURITY":
                au_raw = str(mo.get("authorization_status") or "UNKNOWN").upper().strip()
                has_malicious_dns_claim = any(
                    any(
                        tok in f"{str(c.field or '').lower()} {str(c.claim_text or '').lower()} {str(c.asserted_value or '').lower()}"
                        for tok in ("threat_intel", "ioc.", "reputation.", "malware", "dga", "tunneling", "dns_tunnel", "c2", "command_and_control")
                    )
                    for c in grounded_claims
                )
                if au_raw != "VERIFIED_UNAUTHORIZED" and not has_malicious_dns_claim:
                    final_verdict = "REQUIRES_ATTENTION"
                    validation_status = "INSUFFICIENT_EVIDENCE"
                    reason_codes.append("AUTHORIZATION_UNVERIFIED")
                    failed_check = "DNS_AUTHORIZATION_CHECK"
                    failure_severity = "MEDIUM"
                    failure_classification = "EVIDENCE_INSUFFICIENCY"
                    action_directive = (
                        "Port-53 DNS traffic without verified unauthorized DNS server status or affirmative threat-intel/tunneling/DGA "
                        "indicators cannot substantiate TRUE_POSITIVE; requires DNS authorization verification."
                    )
            elif use_c3 and canon_arch == "CONFIGURATION_MONITORING":
                # Absence of an ITSM change ticket in empty org context alone cannot substantiate TP
                au_raw = str(mo.get("authorization_status") or "UNKNOWN").upper().strip()
                ac_raw = str(mo.get("activity_characterization") or "UNKNOWN").upper().strip()
                has_affirmative_tampering = any(
                    term in model_reason.lower()
                    for term in (
                        "disabled security", "disabled antivirus", "disabled logging", "rogue admin",
                        "backdoor", "unauthorized external", "malicious", "explicitly unauthorized",
                    )
                )
                if use_c4f and not has_affirmative_tampering:
                    # Only core enforcement/security control disablement (firewall.policy, system.admin, antivirus, ips, log.)
                    # qualifies as affirmative tampering without change-ticket context; routine object edits (e.g. external-resource) require review.
                    has_core_ctrl_disable = any(
                        str(getattr(r, "source_field", "") or "").lower() in ("config.change_attribute", "telemetry.cfgattr", "config.object_path", "telemetry.objectpath")
                        and any(tok in str(getattr(r, "observed_value", "") or "").lower() for tok in ("firewall.policy", "system.admin", "antivirus", "ips.", "log."))
                        for r in normalization_result.records
                    ) and any(
                        str(getattr(r, "source_field", "") or "").lower() in ("config.change_attribute", "telemetry.cfgattr")
                        and any(tok in str(getattr(r, "observed_value", "") or "").lower() for tok in ("enable->disable", "disable"))
                        for r in normalization_result.records
                    )
                    cites_config_change = any(
                        str(getattr(c, "field", "") or "").lower() in ("config.change_attribute", "config.object_path", "config.object_name", "telemetry.cfgattr", "telemetry.objectpath", "security.raw_log", "security.action")
                        for c in grounded_claims
                    )
                    if has_core_ctrl_disable and cites_config_change and any(
                        tok in model_reason.lower()
                        for tok in ("firewall.policy", "system.admin", "antivirus", "ips", "logging", "tamper")
                    ):
                        has_affirmative_tampering = True
                elif use_c4d and not use_c4f and not has_affirmative_tampering:
                    has_ctrl_disable_evidence = any(
                        str(getattr(r, "source_field", "") or "").lower() in ("config.change_attribute", "telemetry.cfgattr", "config.object_path", "telemetry.objectpath")
                        and any(tok in str(getattr(r, "observed_value", "") or "").lower() for tok in ("enable->disable", "disable", "external-resource", "firewall.policy", "system.admin"))
                        for r in normalization_result.records
                    )
                    cites_config_change = any(
                        str(getattr(c, "field", "") or "").lower() in ("config.change_attribute", "config.object_path", "config.object_name", "telemetry.cfgattr", "telemetry.objectpath", "security.raw_log", "security.action")
                        for c in grounded_claims
                    )
                    if has_ctrl_disable_evidence and cites_config_change and any(
                        tok in model_reason.lower()
                        for tok in ("disabl", "enable->disable", "external-resource", "external resource", "tamper", "control")
                    ):
                        has_affirmative_tampering = True
                if au_raw != "VERIFIED_UNAUTHORIZED" and ac_raw != "MALICIOUS" and not has_affirmative_tampering:
                    final_verdict = "REQUIRES_ATTENTION"
                    validation_status = "INSUFFICIENT_EVIDENCE"
                    reason_codes.append("AUTHORIZATION_UNVERIFIED")
                    failed_check = "CHANGE_AUTHORIZATION_CHECK"
                    failure_severity = "MEDIUM"
                    failure_classification = "EVIDENCE_INSUFFICIENCY"
                    action_directive = (
                        "Configuration change occurred without verified ITSM/change context; absence of a change ticket "
                        "alone does not establish unauthorized or malicious intent."
                    )
            elif use_c3 and canon_arch == "DATA_TRANSFER":
                au_raw = str(mo.get("authorization_status") or "UNKNOWN").upper().strip()
                has_ti_claim = any(
                    any(tok in str(c.field or "").lower() for tok in ("threat_intel", "ioc.", "reputation.", "malware"))
                    for c in grounded_claims
                )
                if (au_raw != "VERIFIED_UNAUTHORIZED" or (use_c4c and not has_org_prohibition)) and not has_ti_claim:
                    final_verdict = "REQUIRES_ATTENTION"
                    validation_status = "INSUFFICIENT_EVIDENCE"
                    reason_codes.append("AUTHORIZATION_UNVERIFIED")
                    failed_check = "DATA_TRANSFER_AUTHORIZATION_CHECK"
                    failure_severity = "MEDIUM"
                    failure_classification = "EVIDENCE_INSUFFICIENCY"
                    action_directive = (
                        "Outbound transfer volume alone without threat intelligence or verified unauthorized status "
                        "cannot substantiate TRUE_POSITIVE; requires analyst authorization verification."
                    )
            elif use_c3 and canon_arch == "NETWORK_RECONNAISSANCE":
                au_raw = str(mo.get("authorization_status") or "UNKNOWN").upper().strip()
                has_ti_claim = any(
                    any(tok in str(c.field or "").lower() for tok in ("threat_intel", "ioc.", "reputation.", "malware"))
                    for c in grounded_claims
                )
                ports_fact = facts_map.get("FACT-DIST-DEST-PORTS")
                fw_fact = facts_map.get("FACT-DIST-FW-ACTIONS")
                br_fact = facts_map.get("FACT-DIST-BYTES-RECV")
                scope_fact = facts_map.get("FACT-DIST-TRAFFIC-SCOPE")
                only_web_dns_ports = (
                    isinstance(ports_fact, dict)
                    and bool(ports_fact)
                    and all(str(p).strip() in ("80", "443", "53") for p in ports_fact.keys())
                )
                no_fw_deny = (
                    isinstance(fw_fact, dict)
                    and bool(fw_fact)
                    and not any(str(k).lower() in ("deny", "denied", "block", "blocked", "drop", "timeout", "server-rst") for k in fw_fact.keys())
                )
                strictly_int_unanswered_scan = (
                    isinstance(scope_fact, dict)
                    and set(str(k).upper() for k in scope_fact.keys()) == {"INTERNAL_TO_INTERNAL"}
                    and (br_fact is None or br_fact == 0)
                    and isinstance(fw_fact, dict)
                    and bool(fw_fact)
                    and all(str(k).lower() in ("deny", "denied", "block", "blocked", "drop", "timeout") for k in fw_fact.keys())
                )
                restricted_recon_ports = {"21", "22", "23", "25", "110", "111", "135", "139", "143", "445", "1433", "3306", "3389", "5900"}
                obs_ports_recon = (
                    {str(p).strip() for p in ports_fact.keys()}
                    if isinstance(ports_fact, dict) and ports_fact
                    else set()
                )
                reason_l_recon = model_reason.lower()
                hallucinated_restricted_recon = (
                    use_ais42f
                    and ("restricted" in reason_l_recon and "port" in reason_l_recon)
                    and bool(obs_ports_recon)
                    and not (obs_ports_recon & restricted_recon_ports)
                )
                int_to_ext_unanswered_scan = (
                    use_ais42f
                    and isinstance(scope_fact, dict)
                    and set(str(k).upper() for k in scope_fact.keys()) == {"INTERNAL_TO_EXTERNAL"}
                    and isinstance(fw_fact, dict)
                    and bool(fw_fact)
                    and all(str(k).lower() in ("deny", "denied", "block", "blocked", "drop", "dropped", "timeout", "server-rst", "client-rst") for k in fw_fact.keys())
                    and ((br_fact is None or br_fact == 0) or not (obs_ports_recon & restricted_recon_ports))
                )
                if hallucinated_restricted_recon:
                    final_verdict = "REQUIRES_ATTENTION"
                    validation_status = "REJECTED"
                    reason_codes.append("HALLUCINATED_RESTRICTED_PORT")
                    failed_check = "NETWORK_SCAN_RESTRICTED_PORT_GROUNDING"
                    failure_severity = "HIGH"
                    failure_classification = "CONTRADICTION"
                    action_directive = "Claimed restricted admin service ports are absent from observed destination port distribution."
                elif au_raw != "VERIFIED_UNAUTHORIZED" and not has_ti_claim and only_web_dns_ports and no_fw_deny and (isinstance(br_fact, (int, float)) and br_fact > 0):
                    final_verdict = "REQUIRES_ATTENTION"
                    validation_status = "INSUFFICIENT_EVIDENCE"
                    reason_codes.append("TP_CRITERIA_UNSATISFIED")
                    failed_check = "SCAN_INDICATOR_CHECK"
                    failure_severity = "MEDIUM"
                    failure_classification = "EVIDENCE_INSUFFICIENCY"
                    action_directive = (
                        "Permitted bidirectional web/DNS traffic (ports 80/443/53) without denied probing, "
                        "threat intelligence, or verified unauthorized scanner status cannot substantiate TRUE_POSITIVE."
                    )
                elif use_c4c and not has_org_prohibition and not has_org_auth and not has_ti_claim and (strictly_int_unanswered_scan or int_to_ext_unanswered_scan):
                    final_verdict = "REQUIRES_ATTENTION"
                    validation_status = "INSUFFICIENT_EVIDENCE"
                    reason_codes.append("AUTHORIZATION_UNVERIFIED")
                    failed_check = "SCAN_AUTHORIZATION_CHECK"
                    failure_severity = "MEDIUM"
                    failure_classification = "EVIDENCE_INSUFFICIENCY"
                    action_directive = (
                        "Unanswered internal-source port scan without verified scanner prohibition or threat intelligence "
                        "cannot substantiate TRUE_POSITIVE; requires scanner authorization verification."
                    )
            elif use_c3 and canon_arch == "AUTHENTICATION_SECURITY" and use_ais42b:
                # Successful-logon anomaly rules without failures, lockouts, cleartext ports, TI, or prohibition require authorization verification
                au_raw = str(mo.get("authorization_status") or "UNKNOWN").upper().strip()
                if use_ais42e and "outside_country" in rule_id_l:
                    ev_types_l = cls._event_level_event_types(normalization_result.records, rule_id_l)
                    is_tunnel_only = bool(ev_types_l) and all(
                        "ipsec-tunnel" in et or "tunnel-up" in et or "tunnel-down" in et
                        for et in ev_types_l
                    )
                    has_ti_auth = any(
                        str(r.source_field or "").lower().startswith(("threat_intel.", "ioc."))
                        for r in normalization_result.records
                    )
                    if is_tunnel_only and not has_ti_auth and not has_org_prohibition:
                        final_verdict = "REQUIRES_ATTENTION"
                        validation_status = "REJECTED"
                        reason_codes.append("RULE_EVENT_TYPE_MISMATCH")
                        failed_check = "AUTH_TUNNEL_MISMATCH_CHECK"
                        failure_severity = "HIGH"
                        failure_classification = "CONTRADICTION"
                        action_directive = (
                            "Outside-country user VPN logon rule fired solely on ipsec-tunnel status event; "
                            "cannot substantiate TRUE_POSITIVE without malicious TI or unauthorized logon evidence."
                        )
                if final_verdict == "TRUE_POSITIVE" and "anomaly_successful_logon" in rule_id_l:
                    has_auth_risk_signal = any(
                        any(
                            tok in str(r.observed_value or "").lower()
                            for tok in ("failure", "failed", "locked", "lockout", "brute", "misp", "malicious")
                        )
                        or str(r.source_field or "").lower().startswith(("threat_intel.", "ioc."))
                        for r in normalization_result.records
                    )
                    if au_raw != "VERIFIED_UNAUTHORIZED" and not has_org_prohibition and not has_auth_risk_signal:
                        final_verdict = "REQUIRES_ATTENTION"
                        validation_status = "INSUFFICIENT_EVIDENCE"
                        reason_codes.append("AUTHORIZATION_UNVERIFIED")
                        failed_check = "AUTH_SUCCESSFUL_LOGON_CHECK"
                        failure_severity = "MEDIUM"
                        failure_classification = "EVIDENCE_INSUFFICIENCY"
                        action_directive = (
                            "Successful-logon volume anomaly without authentication failures, lockouts, threat intelligence, "
                            "or verified unauthorized context cannot substantiate TRUE_POSITIVE."
                        )
                elif use_ais42c and "cleartext" in rule_id_l:
                    scope_fact_auth = facts_map.get("FACT-DIST-TRAFFIC-SCOPE")
                    ports_fact_auth = facts_map.get("FACT-DIST-DEST-PORTS")
                    bs_fact_auth = facts_map.get("FACT-DIST-BYTES-SENT")
                    fw_fact_auth = facts_map.get("FACT-DIST-FW-ACTIONS")
                    obs_ports_auth = (
                        {str(p).strip() for p in ports_fact_auth.keys()}
                        if isinstance(ports_fact_auth, dict) and ports_fact_auth
                        else {
                            str(r.observed_value or "").strip()
                            for r in normalization_result.records
                            if str(r.source_field or "").lower() in ("network.destination_port", "destipport", "dstport")
                            and str(r.observed_value or "").strip()
                        }
                    )
                    is_pop3_imap = bool(obs_ports_auth) and obs_ports_auth.issubset({"110", "143"})
                    is_internal_mail_cleartext = (
                        isinstance(scope_fact_auth, dict)
                        and set(str(k).upper() for k in scope_fact_auth.keys()) == {"INTERNAL_TO_INTERNAL"}
                        and is_pop3_imap
                    )
                    real_bs_vals: list[float] = []
                    real_act_vals: list[str] = []
                    for _rec in normalization_result.records:
                        if str(getattr(_rec, "source_event_id", "") or "").upper() == "PAYLOAD_DETAIL":
                            continue
                        _sf = str(getattr(_rec, "source_field", "") or "").lower()
                        _ov = str(getattr(_rec, "observed_value", "") or "").strip()
                        if _sf in ("network.bytes_out", "bytes_sent", "sentbyte") and _ov:
                            try:
                                real_bs_vals.append(float(_ov))
                            except ValueError:
                                pass
                        elif _sf in ("security.action", "action") and _ov:
                            real_act_vals.append(_ov.lower())
                    has_confirmed_sent = (
                        (isinstance(bs_fact_auth, (int, float)) and bs_fact_auth > 0)
                        or any(v > 0 for v in real_bs_vals)
                    )
                    has_fw_action = (
                        (isinstance(fw_fact_auth, dict) and bool(fw_fact_auth))
                        or bool(real_act_vals)
                    )
                    has_ti_auth = any(
                        str(r.source_field or "").lower().startswith(("threat_intel.", "ioc.", "reputation."))
                        for r in normalization_result.records
                    )
                    unverified_cleartext_42f = use_ais42f and (
                        (is_pop3_imap and (not has_confirmed_sent or not has_fw_action))
                        or (not has_confirmed_sent and not has_fw_action)
                    )
                    if (is_internal_mail_cleartext or unverified_cleartext_42f) and au_raw != "VERIFIED_UNAUTHORIZED" and not has_org_prohibition and not has_ti_auth:
                        final_verdict = "REQUIRES_ATTENTION"
                        validation_status = "INSUFFICIENT_EVIDENCE"
                        reason_codes.append("AUTHORIZATION_UNVERIFIED")
                        failed_check = "CLEARTEXT_POP3_IMAP_AUTH_CHECK"
                        failure_severity = "MEDIUM"
                        failure_classification = "EVIDENCE_INSUFFICIENCY"
                        action_directive = (
                            "Cleartext/POP3/IMAP traffic without confirmed permitted byte exchange, firewall action, "
                            "or verified unauthorized policy requires organizational mail-server authorization check."
                        )
            elif use_ais42f and canon_arch == "IPS_IDS":
                au_raw_ips = str(mo.get("authorization_status") or "UNKNOWN").upper().strip()
                oi_raw_ips = str(mo.get("operational_impact") or "UNKNOWN").upper().strip()
                fw_fact_ips = facts_map.get("FACT-DIST-FW-ACTIONS")
                br_fact_ips = facts_map.get("FACT-DIST-BYTES-RECV")
                ips_rec_actions = [
                    str(r.observed_value or "").lower().strip()
                    for r in normalization_result.records
                    if str(r.source_field or "").lower() in ("security.action", "action")
                    and str(r.observed_value or "").strip()
                ]
                all_dropped_ips = (
                    (
                        isinstance(fw_fact_ips, dict)
                        and bool(fw_fact_ips)
                        and all(str(k).lower() in ("drop", "dropped", "block", "blocked", "deny", "denied") for k in fw_fact_ips.keys())
                    )
                    or (
                        bool(ips_rec_actions)
                        and all(a in ("drop", "dropped", "block", "blocked", "deny", "denied") for a in ips_rec_actions)
                    )
                )
                has_ti_ips = any(
                    str(r.source_field or "").lower().startswith(("threat_intel.", "ioc.", "reputation."))
                    for r in normalization_result.records
                )
                if all_dropped_ips and (br_fact_ips is None or br_fact_ips == 0) and oi_raw_ips == "CONFIRMED":
                    final_verdict = "REQUIRES_ATTENTION"
                    validation_status = "REASONING_CONTRADICTION"
                    reason_codes.append("REASONING_CONTRADICTION")
                    failed_check = "IPS_IMPACT_ACTION_CONTRADICTION"
                    failure_severity = "HIGH"
                    failure_classification = "CONTRADICTION"
                    action_directive = (
                        "Blocked/dropped IPS attempt with zero received bytes cannot assert operational_impact=CONFIRMED."
                    )
                elif (
                    (use_ais42f or "out_deny" in rule_id_l or "ips_out_deny" in rule_id_l)
                    and all_dropped_ips
                    and (br_fact_ips is None or br_fact_ips == 0)
                    and not has_ti_ips
                    and au_raw_ips != "VERIFIED_UNAUTHORIZED"
                    and not has_org_prohibition
                ):
                    final_verdict = "REQUIRES_ATTENTION"
                    validation_status = "INSUFFICIENT_EVIDENCE"
                    reason_codes.append("AUTHORIZATION_UNVERIFIED")
                    failed_check = "IPS_DENIED_OUTBOUND_CHECK"
                    failure_severity = "MEDIUM"
                    failure_classification = "EVIDENCE_INSUFFICIENCY"
                    action_directive = (
                        "Denied outbound IPS signature with zero received bytes and no external threat intelligence "
                        "or verified compromise requires analyst verification rather than assuming TRUE_POSITIVE."
                    )
            elif use_c3 and canon_arch in ("FIREWALL_SECURITY", "NETWORK_SCAN"):
                scope_fact = facts_map.get("FACT-DIST-TRAFFIC-SCOPE")
                bs_fact = facts_map.get("FACT-DIST-BYTES-SENT")
                br_fact = facts_map.get("FACT-DIST-BYTES-RECV")
                fw_fact = facts_map.get("FACT-DIST-FW-ACTIONS")
                ports_fact_fw = facts_map.get("FACT-DIST-DEST-PORTS")
                reason_l_fw = model_reason.lower()
                restricted_ports_strict = {"21", "22", "23", "25", "110", "111", "135", "139", "143", "445", "1433", "3306", "3389", "5900"}
                obs_ports_fw = (
                    {str(p).strip() for p in ports_fact_fw.keys()}
                    if isinstance(ports_fact_fw, dict) and ports_fact_fw
                    else set()
                )
                hallucinated_restricted_port = (
                    use_ais42f
                    and ("restricted" in reason_l_fw and "port" in reason_l_fw)
                    and bool(obs_ports_fw)
                    and not (obs_ports_fw & restricted_ports_strict)
                )
                strictly_int_zero_deny = (
                    isinstance(scope_fact, dict)
                    and set(str(k).upper() for k in scope_fact.keys()) == {"INTERNAL_TO_INTERNAL"}
                    and (bs_fact is None or bs_fact == 0)
                    and (br_fact is None or br_fact == 0)
                    and isinstance(fw_fact, dict)
                    and bool(fw_fact)
                    and all(str(k).lower() in ("deny", "denied", "block", "blocked", "drop", "timeout") for k in fw_fact.keys())
                )
                has_ti_fw = any(
                    str(r.source_field or "").lower().startswith(("threat_intel.", "ioc.", "reputation."))
                    for r in normalization_result.records
                ) or any(
                    any(tok in str(c.field or "").lower() for tok in ("threat_intel", "ioc.", "reputation.", "malware"))
                    and not any(neg in str(c.claim_text or "").lower() for neg in ("no ", "not ", "without ", "zero "))
                    for c in grounded_claims
                )
                restricted_ports_fw = {"21", "22", "23", "25", "110", "135", "139", "143", "445", "1433", "3306", "3389", "5900"}
                is_single_non_restricted_out_deny = (
                    use_ais42b
                    and "anomaly_traffic_denied_outbound_port" in rule_id_l
                    and isinstance(scope_fact, dict)
                    and set(str(k).upper() for k in scope_fact.keys()) == {"INTERNAL_TO_EXTERNAL"}
                    and (bs_fact is None or bs_fact == 0)
                    and (br_fact is None or br_fact == 0)
                    and isinstance(fw_fact, dict)
                    and bool(fw_fact)
                    and all(str(k).lower() in ("deny", "denied", "block", "blocked", "drop", "timeout") for k in fw_fact.keys())
                    and isinstance(ports_fact_fw, dict)
                    and len(ports_fact_fw) == 1
                    and not (set(str(p).strip() for p in ports_fact_fw.keys()) & restricted_ports_fw)
                    and not has_ti_fw
                    and not has_org_prohibition
                )
                is_uncorroborated_bogon_tp = (
                    use_ais42b
                    and ("bogon" in rule_id_l or "BOGON_OR_SPECIAL_USE" in str(facts_map))
                    and (br_fact is None or br_fact == 0)
                    and not has_ti_fw
                    and not has_org_prohibition
                    and isinstance(fw_fact, dict)
                    and bool(fw_fact)
                    and all(str(k).lower() in ("deny", "denied", "block", "blocked", "drop", "timeout", "close", "client-rst", "server-rst") for k in fw_fact.keys())
                )
                is_netbios_137_noise_tp = (
                    use_ais42c
                    and "excess_deny_src" in rule_id_l
                    and (br_fact is None or br_fact == 0)
                    and isinstance(fw_fact, dict)
                    and bool(fw_fact)
                    and all(str(k).lower() in ("deny", "denied", "block", "blocked", "drop", "timeout") for k in fw_fact.keys())
                    and isinstance(ports_fact_fw, dict)
                    and set(str(p).strip() for p in ports_fact_fw.keys()) == {"137"}
                    and not has_ti_fw
                    and not has_org_prohibition
                )
                uncorroborated_ephemeral_scan_tp = (
                    use_ais42f
                    and canon_arch == "NETWORK_SCAN"
                    and isinstance(fw_fact, dict)
                    and bool(fw_fact)
                    and all(str(k).lower() in ("deny", "denied", "block", "blocked", "drop", "dropped", "timeout", "server-rst", "client-rst") for k in fw_fact.keys())
                    and isinstance(ports_fact_fw, dict)
                    and bool(ports_fact_fw)
                    and not (obs_ports_fw & restricted_ports_strict)
                    and not has_ti_fw
                    and au_raw != "VERIFIED_UNAUTHORIZED"
                    and not has_org_prohibition
                )
                if hallucinated_restricted_port or uncorroborated_ephemeral_scan_tp or (
                    canon_arch == "FIREWALL_SECURITY"
                    and (strictly_int_zero_deny or is_single_non_restricted_out_deny or is_uncorroborated_bogon_tp or is_netbios_137_noise_tp)
                ):
                    final_verdict = "REQUIRES_ATTENTION"
                    validation_status = "REJECTED" if hallucinated_restricted_port else ("INSUFFICIENT_EVIDENCE" if uncorroborated_ephemeral_scan_tp else "REJECTED")
                    reason_codes.append(
                        "HALLUCINATED_RESTRICTED_PORT"
                        if hallucinated_restricted_port
                        else ("AUTHORIZATION_UNVERIFIED" if uncorroborated_ephemeral_scan_tp else "TP_CRITERIA_UNSATISFIED")
                    )
                    failed_check = (
                        "FIREWALL_RESTRICTED_PORT_GROUNDING"
                        if hallucinated_restricted_port
                        else ("NETWORK_SCAN_RESTRICTED_PORT_CHECK" if uncorroborated_ephemeral_scan_tp else "FIREWALL_TP_EXPOSURE_CHECK")
                    )
                    failure_severity = "MEDIUM" if uncorroborated_ephemeral_scan_tp else "HIGH"
                    failure_classification = "EVIDENCE_INSUFFICIENCY" if uncorroborated_ephemeral_scan_tp else "CONTRADICTION"
                    action_directive = (
                        "Claimed restricted admin service ports are not present in observed destination port distribution."
                        if hallucinated_restricted_port
                        else (
                            "Denied/timeout ephemeral or non-restricted port scan without restricted admin service ports, threat intelligence, "
                            "or verified unauthorized policy requires scanner authorization verification rather than assuming TRUE_POSITIVE."
                            if uncorroborated_ephemeral_scan_tp
                            else (
                            "Unroutable/bogon destination traffic with zero received bytes, timeout/deny action, and zero threat intelligence "
                            "cannot substantiate TRUE_POSITIVE."
                            if is_uncorroborated_bogon_tp
                            else (
                                "Denied zero-byte outbound traffic on a single non-restricted application port without threat intelligence "
                                "or policy prohibition cannot substantiate TRUE_POSITIVE."
                                if is_single_non_restricted_out_deny
                                else "Strictly internal-to-internal denied zero-byte traffic without external exposure or exploit indicators "
                                "cannot substantiate TRUE_POSITIVE."
                            )
                        )
                        )
                    )
            elif use_ais42f and canon_arch == "WEB_FILTER_POLICY":
                fw_fact_web_tp = facts_map.get("FACT-DIST-FW-ACTIONS")
                br_fact_web_tp = facts_map.get("FACT-DIST-BYTES-RECV")
                web_cats_tp = facts_map.get("FACT-DIST-WEB-CATEGORIES") or {}
                hr_web_tp = facts_map.get("FACT-HIGH-RISK-WEB-CATEGORIES") or {}
                hr_tokens_tp = (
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
                all_blocked_web_tp = (
                    isinstance(fw_fact_web_tp, dict)
                    and bool(fw_fact_web_tp)
                    and all(str(k).lower() in ("block", "blocked", "deny", "denied", "drop", "dropped") for k in fw_fact_web_tp.keys())
                )
                has_hr_web_tp = (
                    (isinstance(hr_web_tp, dict) and bool(hr_web_tp))
                    or (
                        isinstance(web_cats_tp, dict)
                        and any(any(tok in str(k).lower() for tok in hr_tokens_tp) for k in web_cats_tp.keys())
                    )
                )
                has_ti_web_tp = any(
                    str(r.source_field or "").lower().startswith(("threat_intel.", "ioc.", "reputation."))
                    for r in normalization_result.records
                )
                if (
                    all_blocked_web_tp
                    and (br_fact_web_tp is None or br_fact_web_tp == 0)
                    and not has_hr_web_tp
                    and not has_ti_web_tp
                    and au_raw != "VERIFIED_UNAUTHORIZED"
                    and not has_org_prohibition
                ):
                    final_verdict = "REQUIRES_ATTENTION"
                    validation_status = "REJECTED"
                    reason_codes.append("TP_CRITERIA_UNSATISFIED")
                    failed_check = "WEB_FILTER_BENIGN_BLOCKED_CHECK"
                    failure_severity = "MEDIUM"
                    failure_classification = "CONTRADICTION"
                    action_directive = (
                        "Blocked web-filter request to ordinary non-high-risk categories with zero received bytes and zero threat intelligence "
                        "cannot substantiate TRUE_POSITIVE."
                    )
            elif use_ais42b and canon_arch == "OPERATIONAL_MONITORING":
                has_outage_kw = any(
                    any(kw in str(r.observed_value or "").lower() for kw in ("crash", "stopped", "offline", "fatal", "down"))
                    for r in normalization_result.records
                    if str(r.source_field or "").lower() in ("security.event_type", "telemetry.log_detail", "security.message")
                )
                if "decreasing_eps" in rule_id_l:
                    eps_fact = facts_map.get("FACT-DIST-EPS")
                    sev_fact = facts_map.get("FACT-DIST-SEVERITIES")
                    eps_active = (
                        isinstance(eps_fact, dict)
                        and isinstance(eps_fact.get("min"), (int, float))
                        and eps_fact.get("min", 0) > 0
                        and isinstance(eps_fact.get("avg"), (int, float))
                        and eps_fact.get("avg", 0) > 0
                    )
                    if use_ais42f and not eps_active:
                        for r in normalization_result.records:
                            if str(r.source_field or "").lower() in ("telemetry.events_per_sec", "events_per_sec"):
                                try:
                                    if float(str(r.observed_value).strip()) > 0:
                                        eps_active = True
                                        break
                                except (TypeError, ValueError):
                                    pass
                    info_only_sev = (
                        isinstance(sev_fact, dict)
                        and bool(sev_fact)
                        and all(str(k).upper() in ("PHL_INFO", "INFO", "INFORMATION", "LOW") for k in sev_fact.keys())
                    )
                    oi_op_raw = str(mo.get("operational_impact") or "UNKNOWN").upper().strip()
                    if (eps_active and info_only_sev) or (use_ais42f and eps_active and not has_outage_kw and oi_op_raw == "NOT_DETECTED"):
                        final_verdict = "REQUIRES_ATTENTION"
                        validation_status = "REJECTED"
                        reason_codes.append("TP_CRITERIA_UNSATISFIED")
                        failed_check = "OPERATIONAL_ACTIVE_EPS_CHECK"
                        failure_severity = "MEDIUM"
                        failure_classification = "CONTRADICTION"
                        action_directive = (
                            "Active non-zero telemetry EPS without confirmed outage impact "
                            "cannot substantiate an outage TRUE_POSITIVE."
                        )
                elif (
                    use_ais42f
                    and ("no_logs_from_device" in rule_id_l or "no_logs_via_ao" in rule_id_l)
                    and not has_outage_kw
                    and not has_org_auth
                    and not has_org_prohibition
                ):
                    eps_zero_confirmed = any(
                        str(r.source_field or "").lower() in ("telemetry.events_per_sec", "events_per_sec")
                        and str(r.observed_value or "").strip() in ("0", "0.0", "0.00")
                        for r in normalization_result.records
                    )
                    if not eps_zero_confirmed:
                        final_verdict = "REQUIRES_ATTENTION"
                        validation_status = "INSUFFICIENT_EVIDENCE"
                        reason_codes.append("AUTHORIZATION_UNVERIFIED")
                        failed_check = "OPERATIONAL_LOG_DELAY_UNVERIFIED"
                        failure_severity = "MEDIUM"
                        failure_classification = "EVIDENCE_INSUFFICIENCY"
                        action_directive = (
                            "Single-event log-delay alert without confirmed crash/zero-EPS outage and "
                            "without verified maintenance or recovery telemetry requires analyst review."
                        )

        elif final_verdict == "FALSE_POSITIVE":
            reason_l = model_reason.lower()
            # Invented ticket check (preserved across all archetypes)
            ticket_patterns = set(re.findall(
                r'\b(?:CHG|CR|TICKET|WO|REQ)[-_]?[0-9]{3,}\b|\bRFC[-_]?(?!1918|5737|3330)[0-9]{3,}\b',
                model_reason,
                re.IGNORECASE,
            ))
            invented_tickets = [
                tp for tp in ticket_patterns
                if not any(tp.lower() in str(r.observed_value).lower() for r in normalization_result.records)
            ]
            if invented_tickets:
                final_verdict = "REQUIRES_ATTENTION"
                validation_status = "REJECTED"
                reason_codes.append("INVENTED_CHANGE_TICKET")
                failed_check = "INVENTED_CHANGE_TICKET"
                failure_severity = "HIGH"
                failure_classification = "UNSUPPORTED_CLAIM"
                action_directive = f"Rejected unverified ticket reference(s): {', '.join(invented_tickets)}."
            elif len(grounded_claims) < profile.min_grounded_claims_for_decisive and not (
                use_ais42c
                and canon_arch == "THREAT_INTELLIGENCE"
                and claim_grounding.total_claims == 0
                and claim_grounding.unsupported_claims == 0
                and len(normalization_result.records) > 0
                and any(
                    "misp" in str(r.observed_value or "").lower()
                    or str(r.source_field or "").lower().startswith(("threat_intel.", "ioc."))
                    for r in normalization_result.records
                )
            ):
                final_verdict = "REQUIRES_ATTENTION"
                validation_status = "INSUFFICIENT_EVIDENCE"
                reason_codes.append("FP_CRITERIA_UNSATISFIED")
                failed_check = "GROUNDED_CLAIM_MINIMUM"
                failure_severity = "MEDIUM"
                failure_classification = "EVIDENCE_INSUFFICIENCY"
                action_directive = "Decisive FALSE_POSITIVE requires at least one grounded canonical evidence claim."
            elif canon_arch == "OPERATIONAL_MONITORING":
                # Operational monitoring FP requires verified maintenance/decommission OR explicit recovery telemetry
                has_recovery_signal = any(
                    term in reason_l for term in ("resumed", "recovered", "no outage", "false alert")
                ) and any(
                    term in str(r.observed_value).lower()
                    for r in normalization_result.records
                    for term in ("resumed", "normal", "ok", "recovered")
                )
                has_intermittent_collector_fp = False
                if use_sem_c1:
                    is_collector_delay_rule = any(
                        tok in rule_id_l
                        for tok in ("no_logs_via_ao", "no_logs_from_device", "decreasing_eps", "collector_delay")
                    ) or any(
                        tok in str(r.observed_value or "").lower()
                        for r in normalization_result.records
                        for tok in ("ph_dev_mon_log_all_device_delay_high", "ph_dev_mon_log_device_delay_high", "collector")
                    )
                    if use_c4d:
                        is_collector_delay_rule = is_collector_delay_rule or any(
                            tok in str(r.observed_value or "").lower()
                            for r in normalization_result.records
                            for tok in ("ph_dev_mon_log", "log_delay", "device_delay", "collector")
                        )
                    explains_non_outage = any(
                        term in reason_l
                        for term in (
                            "intermittent", "normal collector", "does not generate", "no device logs",
                            "off-peak", "early-morning", "non-working", "returned to normal",
                            "continuous", "phl_info", "delay alert", "delay notice", "transient",
                            "informational", "no outage", "no confirmed outage", "no confirmed failure",
                            "active ingestion", "non-zero", "fluctuation",
                        )
                    )
                    if use_ais42b and not explains_non_outage:
                        explains_non_outage = any(
                            term in reason_l
                            for term in (
                                "operational variance", "normal variance", "remains active",
                                "active eps", "still active", "continues", "decreasing_eps",
                                "above zero", "remains above zero", "no evidence of device stoppage", "no stoppage",
                            )
                        ) and (
                            any(
                                tok in rule_id_l or tok in str(r.observed_value or "").lower()
                                for r in normalization_result.records
                                for tok in ("decreasing_eps", "events_per_sec")
                            )
                            or any(
                                str(r.source_field or "").lower() in ("telemetry.events_per_sec", "events_per_sec")
                                for r in normalization_result.records
                            )
                        )
                    has_intermittent_collector_fp = bool(is_collector_delay_rule and explains_non_outage)
                    if use_ais42c and ("no_logs_from_device" in rule_id_l or "no_logs_via_ao" in rule_id_l):
                        # Actual log-stoppage rules require verified maintenance/org auth or explicit telemetry recovery
                        has_intermittent_collector_fp = False
                if not (has_org_auth or has_telemetry_auth or has_recovery_signal or has_intermittent_collector_fp):
                    final_verdict = "REQUIRES_ATTENTION"
                    validation_status = "REJECTED"
                    reason_codes.append("OPERATIONAL_TP_MISCLASSIFIED_AS_FP")
                    failed_check = "OPERATIONAL_HEALTH_SEMANTICS"
                    failure_severity = "HIGH"
                    failure_classification = "CONTRADICTION"
                    action_directive = (
                        "Operational monitoring rule cannot be dismissed as FALSE_POSITIVE merely for lacking malicious intent; "
                        "requires verified maintenance/exception or explicit telemetry recovery."
                    )
            elif canon_arch == "CONFIGURATION_MONITORING":
                if not (has_org_auth or has_telemetry_auth):
                    final_verdict = "REQUIRES_ATTENTION"
                    validation_status = "INSUFFICIENT_EVIDENCE"
                    reason_codes.append("AUTHORIZATION_UNVERIFIED")
                    failed_check = "CHANGE_AUTHORIZATION_CHECK"
                    failure_severity = "MEDIUM"
                    failure_classification = "EVIDENCE_INSUFFICIENCY"
                    action_directive = "Configuration change FALSE_POSITIVE requires verified change approval or maintenance context."
            elif profile.requires_affirmative_auth_for_fp:
                # For Firewall/Scan/DNS/Data/IPS/Auth/TI: accept FP when either:
                # (a) verified organizational context authorizes the activity, OR
                # (b) authoritative telemetry ticket/exception exists, OR
                # (c) telemetry proves a non-attack condition consistent with rule FP criteria (e.g., benign web category/bogon noise/non-matching)
                #     WITHOUT relying solely on "blocked by firewall" or "internal RFC1918 IP".
                if not (has_org_auth or has_telemetry_auth):
                    # Check if rationale relies on prohibited blanket assumptions
                    bad_blanket = any(
                        p in reason_l
                        for p in (
                            "internal ip so it is benign",
                            "rfc1918 so it is benign",
                            "private to private so it is benign",
                            "private-to-private so it is benign",
                            "internal traffic is automatically benign",
                            "blocked so it is a false positive",
                            "denied so it is not malicious",
                            "no endpoint execution",
                            "no file activity",
                        )
                    )
                    if bad_blanket:
                        final_verdict = "REQUIRES_ATTENTION"
                        validation_status = "REJECTED"
                        reason_codes.append("UNSAFE_FP_ASSUMPTION")
                        failed_check = "PROHIBITED_FP_ASSUMPTION"
                        failure_severity = "HIGH"
                        failure_classification = "CONTRADICTION"
                        action_directive = "Rejected FALSE_POSITIVE based on prohibited assumption (internal IP / blocked action / absent endpoint logs)."
                    else:
                        if use_c3:
                            has_specific_benign_evidence = False
                            # Strict C3 non-auth FP validation: never accept normalized field names or internal scope alone.
                            if canon_arch == "WEB_FILTER_POLICY":
                                high_risk_cat_tokens = (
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
                                web_cats_fact = facts_map.get("FACT-DIST-WEB-CATEGORIES") or {}
                                hr_web_fact = facts_map.get("FACT-HIGH-RISK-WEB-CATEGORIES") or {}
                                has_high_risk_web_cat = (
                                    (isinstance(hr_web_fact, dict) and bool(hr_web_fact))
                                    or (
                                        isinstance(web_cats_fact, dict)
                                        and any(
                                            any(tok in str(k).lower() for tok in high_risk_cat_tokens)
                                            for k in web_cats_fact.keys()
                                        )
                                    )
                                    or any(
                                        str(r.source_field or "").lower() in ("webcategory", "website_category")
                                        and any(tok in str(r.observed_value or "").lower() for tok in high_risk_cat_tokens)
                                        for r in normalization_result.records
                                    )
                                )
                                has_web_cat = any(
                                    str(c.field or "").lower() in (
                                        "webcategory", "website_category_distribution",
                                        "network.destination_domain", "destination_hostname_distribution",
                                        "destination_domain_distribution", "http.url",
                                    )
                                    for c in grounded_claims
                                )
                                fw_fact_web = facts_map.get("FACT-DIST-FW-ACTIONS")
                                is_blocked_web = (
                                    isinstance(fw_fact_web, dict)
                                    and bool(fw_fact_web)
                                    and all(str(k).lower() in ("block", "blocked", "deny", "denied", "drop", "dropped") for k in fw_fact_web.keys())
                                )
                                has_zero_recv = (
                                    any(
                                        str(c.field or "").lower() in ("network.bytes_in", "bytes_received", "bytes_received_total", "network.bytes_in_total")
                                        and str(c.asserted_value).strip() in ("0", "0 bytes", "0b")
                                        for c in grounded_claims
                                    )
                                    or (isinstance(facts_map.get("FACT-DIST-BYTES-RECV"), (int, float)) and facts_map["FACT-DIST-BYTES-RECV"] == 0)
                                )
                                has_specific_benign_evidence = (not (use_ais42f and has_high_risk_web_cat)) and bool(
                                    has_web_cat and has_zero_recv and (is_blocked_web or not use_ais42d)
                                )
                            elif canon_arch == "AUTHENTICATION_SECURITY":
                                ev_types_fp = cls._event_level_event_types(normalization_result.records, rule_id_l)
                                is_tunnel_fp_tel = bool(ev_types_fp) and all(
                                    "ipsec-tunnel" in et or "tunnel-up" in et or "tunnel-down" in et
                                    for et in ev_types_fp
                                )
                                has_tunnel_claim_or_tel = is_tunnel_fp_tel or any(
                                    str(c.field or "").lower() in (
                                        "security.event_type", "security.alert_title", "user.name",
                                        "network.source_country", "security.log_description", "security.message",
                                        "security.action",
                                    )
                                    for c in grounded_claims
                                )
                                has_specific_benign_evidence = has_tunnel_claim_or_tel and any(
                                    kw in reason_l
                                    for kw in (
                                        "misfire", "mismatch", "not a logon", "not a user logon",
                                        "wrong event", "not a failure", "tunnel down", "tunnel teardown",
                                        "tunnel status", "tunnel state", "does not apply to tunnel", "ipsec",
                                        "tunnel-up", "tunnel-down", "not a user authentication",
                                    )
                                )
                            elif canon_arch == "FIREWALL_SECURITY":
                                # Require BOTH strict internal-only scope (no external traffic) AND denied/zero-data-exchange
                                scope_fact = facts_map.get("FACT-DIST-TRAFFIC-SCOPE")
                                fw_fact = facts_map.get("FACT-DIST-FW-ACTIONS")
                                bs_fact = facts_map.get("FACT-DIST-BYTES-SENT")
                                br_fact = facts_map.get("FACT-DIST-BYTES-RECV")
                                has_internal_claim = any(
                                    str(c.field or "").lower() in ("traffic_scope_distribution", "network.traffic_scope")
                                    and "internal_to_internal" in str(c.asserted_value or "").lower()
                                    and "external" not in str(c.asserted_value or "").lower()
                                    for c in grounded_claims
                                )
                                scope_is_strictly_internal = (
                                    isinstance(scope_fact, dict)
                                    and set(str(k).upper() for k in scope_fact.keys()) == {"INTERNAL_TO_INTERNAL"}
                                )
                                has_zero_bytes_claim = any(
                                    str(c.field or "").lower() in (
                                        "bytes_sent_total", "bytes_received_total",
                                        "network.bytes_in", "network.bytes_out",
                                        "network.bytes_in_total", "network.bytes_out_total",
                                        "total_sent_bytes", "total_received_bytes",
                                    )
                                    and str(c.asserted_value or "").strip().lower() in ("0", "0 bytes", "0b")
                                    for c in grounded_claims
                                )
                                bytes_are_zero = (
                                    (bs_fact is None or bs_fact == 0)
                                    and (br_fact is None or br_fact == 0)
                                    and (bs_fact == 0 or br_fact == 0)
                                )
                                fw_is_denied = (
                                    isinstance(fw_fact, dict)
                                    and bool(fw_fact)
                                    and all(str(k).lower() in ("deny", "denied", "block", "blocked", "drop", "dropped", "close", "timeout") for k in fw_fact.keys())
                                ) or any(
                                    str(c.field or "").lower() in ("security.action", "firewall_action_distribution")
                                    and any(dk in str(c.asserted_value or "").lower() for dk in ("deny", "block", "drop", "close", "timeout"))
                                    and not any(ak in str(c.asserted_value or "").lower() for ak in ("accept", "allow", "permit"))
                                    for c in grounded_claims
                                )
                                if (has_internal_claim and (scope_fact is None or scope_is_strictly_internal) and has_zero_bytes_claim and bytes_are_zero and fw_is_denied) or (
                                    use_c4d and scope_is_strictly_internal and bytes_are_zero and fw_is_denied and (has_internal_claim or has_zero_bytes_claim)
                                ):
                                    has_specific_benign_evidence = True
                                elif use_ais42f and bytes_are_zero and fw_is_denied:
                                    sc_fact_dom = facts_map.get("FACT-DIST-SRC-COUNTRIES") or {}
                                    dc_fact_dom = facts_map.get("FACT-DIST-DEST-COUNTRIES") or {}
                                    ports_fact_dom = facts_map.get("FACT-DIST-DEST-PORTS") or {}
                                    sc_dom = {str(k).strip().lower() for k in sc_fact_dom.keys() if str(k).strip().lower() not in ("", "reserved", "unknown", "n/a")} if isinstance(sc_fact_dom, dict) else set()
                                    dc_dom = {str(k).strip().lower() for k in dc_fact_dom.keys() if str(k).strip().lower() not in ("", "reserved", "unknown", "n/a")} if isinstance(dc_fact_dom, dict) else set()
                                    restricted_dom_ports = {"21", "22", "23", "25", "110", "111", "135", "139", "143", "445", "1433", "3306", "3389", "5900"}
                                    if (
                                        sc_dom
                                        and dc_dom
                                        and sc_dom == dc_dom
                                        and isinstance(ports_fact_dom, dict)
                                        and 1 <= len(ports_fact_dom) <= 14
                                        and not (set(str(p).strip() for p in ports_fact_dom.keys()) & restricted_dom_ports)
                                    ):
                                        has_specific_benign_evidence = True
                                elif use_c4d and ("bogon" in rule_id_l or (use_ais42 and "BOGON_OR_SPECIAL_USE" in str(facts_map))) and not any(
                                    any(tok in str(c.field or "").lower() for tok in ("threat_intel", "ioc.", "reputation.", "malware"))
                                    and not any(neg in str(c.claim_text or "").lower() for neg in ("no ", "not ", "without ", "zero "))
                                    for c in grounded_claims
                                ):
                                    ports_fact_bogon = facts_map.get("FACT-DIST-DEST-PORTS")
                                    svc_fact_bogon = facts_map.get("FACT-DIST-SERVICES")
                                    bogon_dns_browsing = (
                                        use_ais42b
                                        and isinstance(ports_fact_bogon, dict)
                                        and bool(ports_fact_bogon)
                                        and all(str(p).strip() in ("53", "80", "443") for p in ports_fact_bogon.keys())
                                        and (
                                            svc_fact_bogon is None
                                            or (isinstance(svc_fact_bogon, dict) and all(str(k).strip().lower() in ("browsing", "browser", "dns", "http", "https", "ssl") for k in svc_fact_bogon.keys()))
                                        )
                                    )
                                    bogon_zero_recv = (br_fact is None or br_fact == 0)
                                    # Special-use / unroutable bogon traffic with zero received bytes or benign special-use DNS query traffic without TI cannot establish maliciousness
                                    bogon_blocked_or_timeout = (
                                        (use_ais42 and (bogon_zero_recv or bogon_dns_browsing))
                                        or (
                                            isinstance(fw_fact, dict)
                                            and bool(fw_fact)
                                            and all(str(k).lower() in ("deny", "denied", "block", "blocked", "drop", "dropped", "timeout", "close", "client-rst", "server-rst") for k in fw_fact.keys())
                                        )
                                        or any(
                                            str(c.field or "").lower() in ("security.action", "firewall_action_distribution")
                                            and any(dk in str(c.asserted_value or "").lower() for dk in ("timeout", "deny", "block", "drop", "close"))
                                            for c in grounded_claims
                                        )
                                        or (use_ais42 and scope_is_strictly_internal)
                                    )
                                    cites_bogon_telemetry = any(
                                        str(c.field or "").lower() in (
                                            "network.destination_ip", "destination_ip_distribution",
                                            "security.action", "firewall_action_distribution",
                                            "bytes_received_total", "network.bytes_in",
                                            "traffic_scope_distribution", "network.traffic_scope",
                                            "network.destination_port", "destination_port_distribution",
                                        )
                                        for c in grounded_claims
                                    )
                                    if (bogon_zero_recv or bogon_dns_browsing) and bogon_blocked_or_timeout and cites_bogon_telemetry and any(
                                        kw in reason_l for kw in ("bogon", "5737", "test-net", "192.0.2.", "192.0.0.", "unroutable", "timeout", "no response", "zero bytes", "internal", "special-use")
                                    ):
                                        has_specific_benign_evidence = True
                                elif use_ais42b and isinstance(facts_map.get("FACT-DIST-SRC-COUNTRIES"), dict) and isinstance(facts_map.get("FACT-DIST-DEST-COUNTRIES"), dict):
                                    sc_keys_l = {str(k).strip().lower() for k in facts_map["FACT-DIST-SRC-COUNTRIES"].keys() if str(k).strip().lower() not in ("", "reserved", "unknown")}
                                    dc_keys_l = {str(k).strip().lower() for k in facts_map["FACT-DIST-DEST-COUNTRIES"].keys() if str(k).strip().lower() not in ("", "reserved", "unknown")}
                                    ports_fact_dom = facts_map.get("FACT-DIST-DEST-PORTS")
                                    restricted_dom_ports = {"21", "22", "23", "135", "445", "1433", "3306", "3389", "5900"}
                                    has_restricted_dom_port = isinstance(ports_fact_dom, dict) and bool(set(str(p).strip() for p in ports_fact_dom.keys()) & restricted_dom_ports)
                                    is_external_wan_scope = isinstance(scope_fact, dict) and any("EXTERNAL" in str(k).upper() for k in scope_fact.keys())
                                    if (
                                        sc_keys_l and dc_keys_l and sc_keys_l == dc_keys_l
                                        and (not use_ais42f or not is_external_wan_scope)
                                        and (br_fact is None or br_fact == 0)
                                        and fw_is_denied
                                        and isinstance(ports_fact_dom, dict) and len(ports_fact_dom) <= 10
                                        and (not use_ais42c or not has_restricted_dom_port)
                                        and any(kw in reason_l for kw in ("domestic", "same country", "internal", "snmp", "ping", "noise"))
                                    ):
                                        has_specific_benign_evidence = True
                                if not has_specific_benign_evidence and use_ais42c:
                                    # Generalized single non-restricted outbound port zero-byte deny FP or UDP/137 NetBIOS noise FP
                                    ports_fact_out = facts_map.get("FACT-DIST-DEST-PORTS")
                                    restricted_ports_c = {"21", "22", "23", "25", "110", "135", "139", "143", "445", "1433", "3306", "3389", "5900"}
                                    is_non_restricted_out_fp = (
                                        "anomaly_traffic_denied_outbound_port" in rule_id_l
                                        and isinstance(scope_fact, dict)
                                        and set(str(k).upper() for k in scope_fact.keys()) == {"INTERNAL_TO_EXTERNAL"}
                                        and bytes_are_zero
                                        and fw_is_denied
                                        and isinstance(ports_fact_out, dict)
                                        and len(ports_fact_out) == 1
                                        and not (set(str(p).strip() for p in ports_fact_out.keys()) & restricted_ports_c)
                                    )
                                    is_netbios_137_fp = (
                                        "excess_deny_src" in rule_id_l
                                        and (br_fact is None or br_fact == 0)
                                        and fw_is_denied
                                        and isinstance(ports_fact_out, dict)
                                        and set(str(p).strip() for p in ports_fact_out.keys()) == {"137"}
                                    )
                                    if is_non_restricted_out_fp or is_netbios_137_fp:
                                        has_specific_benign_evidence = True
                            elif use_c4d and canon_arch == "DNS_SECURITY":
                                dst_ips_fact = facts_map.get("FACT-DIST-DEST-IP-TOP")
                                ports_fact_dns = facts_map.get("FACT-DIST-DEST-PORTS")
                                public_dns_set = {"8.8.8.8", "8.8.4.4", "1.1.1.1", "1.0.0.1", "9.9.9.9", "149.112.112.112"}
                                if use_ais42d:
                                    public_dns_set = public_dns_set | {
                                        "208.67.222.222", "208.67.220.220", "208.67.222.220", "208.67.220.222",
                                        "4.2.2.1", "4.2.2.2", "4.2.2.3", "4.2.2.4", "4.2.2.5", "4.2.2.6",
                                        "9.9.9.10", "149.112.112.10", "77.88.8.8", "64.6.64.6", "64.6.65.6",
                                    }

                                def _is_priv_or_pub_dns(ip_s: str) -> bool:
                                    if ip_s in public_dns_set:
                                        return True
                                    if not use_ais42b:
                                        return False
                                    try:
                                        import ipaddress as _ipaddr
                                        return bool(_ipaddr.ip_address(ip_s.strip()).is_private)
                                    except ValueError:
                                        return False

                                only_public_dns = (
                                    isinstance(dst_ips_fact, dict)
                                    and (1 <= len(dst_ips_fact) <= (8 if use_ais42d else (6 if use_ais42b else 2)))
                                    and all(_is_priv_or_pub_dns(str(ip).strip()) for ip in dst_ips_fact.keys())
                                )
                                domestic_dns_variance = (
                                    use_ais42d
                                    and ("excess_dns_query" in rule_id_l or "anomaly_dns_dest" in rule_id_l)
                                    and isinstance(facts_map.get("FACT-DIST-SRC-COUNTRIES"), dict)
                                    and isinstance(facts_map.get("FACT-DIST-DEST-COUNTRIES"), dict)
                                    and set(facts_map["FACT-DIST-SRC-COUNTRIES"].keys()) == set(facts_map["FACT-DIST-DEST-COUNTRIES"].keys())
                                )
                                dns_port_ok = (
                                    ports_fact_dns is None
                                    or (isinstance(ports_fact_dns, dict) and "53" in {str(p).strip() for p in ports_fact_dns.keys()})
                                )
                                has_dns_ti = False
                                for c in grounded_claims:
                                    c_blob = f"{str(c.field or '').lower()} {str(c.claim_text or '').lower()}"
                                    for tok in ("threat_intel", "ioc.", "reputation.", "dga", "tunnel"):
                                        if tok in c_blob and not re.search(
                                            rf"\b(?:no|not|without|zero|none|absent)\b(?:\s+[\w,/()-]+){{0,8}}\s+{re.escape(tok.rstrip('.'))}",
                                            c_blob,
                                        ):
                                            has_dns_ti = True
                                            break
                                    if has_dns_ti:
                                        break
                                cites_public_dns = any(
                                    str(c.field or "").lower() in ("destination_ip_distribution", "network.destination_ip", "destination_port_distribution", "network.destination_port", "bytes_sent_total", "bytes_received_total")
                                    for c in grounded_claims
                                )
                                if (only_public_dns or domestic_dns_variance) and dns_port_ok and not has_dns_ti and cites_public_dns:
                                    has_specific_benign_evidence = True
                            elif use_c4 and canon_arch == "NETWORK_RECONNAISSANCE":
                                ports_fact = facts_map.get("FACT-DIST-DEST-PORTS")
                                fw_fact = facts_map.get("FACT-DIST-FW-ACTIONS")
                                br_fact = facts_map.get("FACT-DIST-BYTES-RECV")
                                svc_fact = facts_map.get("FACT-DIST-SERVICES")
                                restricted_scan_ports = {"21", "22", "23", "25", "110", "111", "135", "137", "139", "143", "445", "1433", "3306", "3389", "5900"}
                                benign_web_ports = ("80", "443", "53", "8080", "8443") if use_ais42d else ("80", "443", "53")
                                if use_ais42b and isinstance(ports_fact, dict) and ports_fact:
                                    tot_p_val = sum(int(v or 0) for v in ports_fact.values())
                                    web_p_val = sum(int(v or 0) for p, v in ports_fact.items() if str(p).strip() in benign_web_ports)
                                    web_ports_only = (
                                        not (set(str(p).strip() for p in ports_fact.keys()) & restricted_scan_ports)
                                        and tot_p_val > 0
                                        and (web_p_val / tot_p_val) >= 0.90
                                    )
                                else:
                                    web_ports_only = (
                                        isinstance(ports_fact, dict)
                                        and bool(ports_fact)
                                        and all(str(p).strip() in benign_web_ports for p in ports_fact.keys())
                                    )
                                no_deny = (
                                    isinstance(fw_fact, dict)
                                    and bool(fw_fact)
                                    and not any(str(k).lower() in ("deny", "denied", "block", "blocked", "drop", "dropped") for k in fw_fact.keys())
                                )
                                if use_c4d and isinstance(fw_fact, dict) and fw_fact:
                                    tot_fw = sum(int(v or 0) for v in fw_fact.values())
                                    timeout_fw = sum(int(v or 0) for k, v in fw_fact.items() if "timeout" in str(k).lower())
                                    deny_fw = sum(int(v or 0) for k, v in fw_fact.items() if str(k).lower() in ("deny", "denied", "block", "blocked", "drop", "dropped"))
                                    max_teardown_ratio = 0.20 if use_ais42b else 0.15
                                    no_deny = (deny_fw == 0) and (timeout_fw / max(1, tot_fw) <= max_teardown_ratio)
                                if use_ais42b and isinstance(svc_fact, dict) and svc_fact:
                                    tot_svc = sum(int(v or 0) for v in svc_fact.values())
                                    web_svc_names = ("browsing", "browser", "https", "http", "ssl", "tls", "web", "dns") if use_ais42d else ("browsing", "browser", "https", "http", "ssl", "dns")
                                    web_svc = sum(int(v or 0) for k, v in svc_fact.items() if str(k).strip().lower() in web_svc_names)
                                    browsing_svc = tot_svc > 0 and (web_svc / tot_svc) >= 0.90
                                else:
                                    browsing_svc = (
                                        isinstance(svc_fact, dict)
                                        and bool(svc_fact)
                                        and all(str(k).strip().lower() in ("browsing", "https", "http", "dns") for k in svc_fact.keys())
                                    )
                                has_web_scan_claim = any(
                                    str(c.field or "").lower() in (
                                        "destination_port_distribution", "network.destination_port",
                                        "service_distribution", "network.service",
                                        "scan.policy_and_service", "scan.tcp_behavior_summary",
                                        "bytes_received_total", "network.bytes_in_total",
                                    )
                                    for c in grounded_claims
                                )
                                dst_ip_cnt_recon = facts_map.get("FACT-DIST-DEST-IPS")
                                bounded_dst_fanout = (
                                    not use_ais42f
                                    or not isinstance(dst_ip_cnt_recon, (int, float))
                                    or int(dst_ip_cnt_recon) <= 25
                                )
                                if web_ports_only and no_deny and browsing_svc and bounded_dst_fanout and isinstance(br_fact, (int, float)) and br_fact > 0 and has_web_scan_claim:
                                    has_specific_benign_evidence = True
                        else:
                            # Allow FP if grounded claims show specific benign web/policy/telemetry justification
                            # (e.g. benign web category/CDN, zero bytes, authorized service domain, or proven event-type mismatch)
                            has_specific_benign_evidence = any(
                                str(c.field or "").lower() in (
                                    "webcategory", "http.url", "network.destination_domain",
                                    "network.bytes_out", "network.bytes_in", "bytes_received",
                                    "bytes_received_total", "network.bytes_in_total",
                                    "security.message", "network.source_ip", "network.destination_ip",
                                    "website_category_distribution", "destination_ip_distribution",
                                    "destination_port_distribution", "traffic_scope_distribution",
                                    "destination_country_distribution", "firewall_action_distribution",
                                    "service_distribution", "network.service",
                                )
                                for c in grounded_claims
                            )
                            if use_sem_c1 and not has_specific_benign_evidence:
                                has_event_mismatch_proof = any(
                                    str(c.field or "").lower() in ("security.event_type", "security.alert_title", "user.name", "network.source_country")
                                    for c in grounded_claims
                                ) and any(
                                    kw in reason_l
                                    for kw in (
                                        "misfire", "mismatch", "not a logon", "not a user logon",
                                        "wrong event", "not a failure", "tunnel down", "tunnel teardown",
                                        "tunnel status", "does not apply to tunnel",
                                    )
                                )
                                if has_event_mismatch_proof:
                                    has_specific_benign_evidence = True
                            if use_c2 and canon_arch == "FIREWALL_SECURITY" and not has_specific_benign_evidence:
                                # Accept internal RFC1918-to-RFC1918 / zero-data-exchanged firewall denies if non-blanket claims ground destination/action/bytes
                                has_fw_non_attack = any(
                                    str(c.field or "").lower() in ("firewall_action_distribution", "destination_ip_distribution", "bytes_received_total", "bytes_sent_total", "network.bytes_in", "network.bytes_out")
                                    for c in grounded_claims
                                )
                                if has_fw_non_attack:
                                    has_specific_benign_evidence = True
                        if not has_specific_benign_evidence:
                            final_verdict = "REQUIRES_ATTENTION"
                            validation_status = "INSUFFICIENT_EVIDENCE"
                            reason_codes.append("FP_CRITERIA_UNSATISFIED")
                            failed_check = "FP_EVIDENCE_JUSTIFICATION"
                            failure_severity = "MEDIUM"
                            failure_classification = "EVIDENCE_INSUFFICIENCY"
                            action_directive = "FALSE_POSITIVE lacks verified organizational authorization or grounded benign evidence."

        if final_verdict in ("TRUE_POSITIVE", "FALSE_POSITIVE") and (not reason_codes or reason_codes == ["NON_MATERIAL_EXPLANATION_DEFECT"]):
            is_decisive = True
            if "EVIDENCE_VALIDATED" not in reason_codes:
                reason_codes.append("EVIDENCE_VALIDATED")
        elif clean_prop == "REQUIRES_ATTENTION":
            final_verdict = "REQUIRES_ATTENTION"
            is_decisive = False
            if not reason_codes:
                reason_codes.append("EVIDENCE_VALIDATED")

        sig_payload = f"{incident_id}:{dynamic_contract.contract_id}:{clean_prop}:{final_verdict}:{cls.VALIDATOR_VERSION}"
        replay_sig = hashlib.sha256(sig_payload.encode("utf-8")).hexdigest()[:16]

        return VerdictValidationResult(
            incident_id=incident_id,
            proposed_verdict=clean_prop,
            final_verdict=final_verdict,
            validation_status=validation_status,
            validation_reason_codes=reason_codes,
            is_decisive_accepted=is_decisive,
            evidence_completeness=preflight.evidence_completeness,
            grounding_ratio=claim_grounding.grounding_ratio,
            total_claims_count=claim_grounding.total_claims,
            grounded_claims_count=claim_grounding.grounded_claims,
            unsupported_claims_count=claim_grounding.unsupported_claims,
            missing_evidence_fields=preflight.missing_evidence_fields,
            unsupported_claims=unsupported_claims,
            validation_audit_trail=list(getattr(claim_grounding, "validation_audit_trail", []) or []),
            detected_contradictions=contradictions,
            field_validation_status=getattr(preflight, "field_validation_status", {}),
            analyst_action_directive=action_directive,
            contract_id=dynamic_contract.contract_id,
            contract_version=dynamic_contract.contract_version,
            validator_version=cls.VALIDATOR_VERSION,
            raw_model_confidence=raw_model_confidence,
            confidence_scale=norm_conf.raw_scale,
            confidence_interpretation=norm_conf.interpretation,
            normalized_confidence_percent=norm_conf.normalized_percent if norm_conf.is_valid else None,
            reasoning_integrity_status=reasoning_res.validation_status if not contradictions else "REASONING_CONTRADICTION",
            reasoning_contradictions=contradictions,
            semantic_review_notes=reasoning_res.semantic_review_notes,
            validated_confidence_display=norm_conf.normalized_percent if is_decisive else 0.0,
            replay_signature=replay_sig,
            validator_module=profile.module_name,
            failed_check=failed_check,
            failure_severity=failure_severity,
            failure_classification=failure_classification,
            evidence_reference=evidence_ref,
            semantic_evaluation=sem_eval.model_dump(mode="json"),
        )
