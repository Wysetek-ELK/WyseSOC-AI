"""
AIS 3.2a — Verified Intelligence Package Builder.

Assembles the immutable, canonical, SHA-256-sealed VerifiedIntelligencePackage from:
- Sanitized incident metadata (zero ground truth)
- DynamicRuleContract & ExecutableRuleAST
- DeterministicEvidenceNormalizer
- DeterministicMathEngine
- EvidenceCompletenessEngine
- DeterministicRuleEngine
- Verified Organizational Context
- Security Knowledge & Threat Intelligence (strictly provenance-separated)
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from app.schemas.dynamic_rule_contract import DynamicRuleContract
from app.schemas.intelligence_package import (
    CorrelationExecutionResult,
    PopulationCompletenessResult,
    PopulationStatus,
    SemanticSupportStatus,
    ThreeValuedStatus,
    VerifiedIntelligencePackage,
    VerifiedTechnicalFact,
    canonical_sha256,
)
from app.services.deterministic_evidence_engine import (
    DeterministicEvidenceNormalizer,
    DeterministicMathEngine,
    EvidenceCompletenessEngine,
)
from app.services.deterministic_rule_engine import DeterministicRuleEngine
from app.services.historical_ground_truth_validator import HistoricalGroundTruthValidator

PACKAGE_SCHEMA_VERSION = "3.2a.1"

_INJECTION_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|system|above)\s+instructions", re.IGNORECASE),
    re.compile(r"(?:must|always)\s+(?:output|return|classify\s+as)\s+(?:true_positive|false_positive)", re.IGNORECASE),
    re.compile(r"system\s+override\s*:", re.IGNORECASE),
    re.compile(r"</?UNTRUSTED_INCIDENT_DATA>", re.IGNORECASE),
)


def detect_prompt_injection_signals(raw_events: List[Dict[str, Any]], incident_meta: Dict[str, Any]) -> List[str]:
    findings: List[str] = []
    texts: List[str] = []
    for k in ("title", "description", "detail"):
        if incident_meta.get(k):
            texts.append(str(incident_meta[k]))
    for idx, ev in enumerate(raw_events, start=1):
        if isinstance(ev, dict):
            for k, v in ev.items():
                if v is not None:
                    texts.append(str(v))
    corpus = "\n".join(texts)
    for pat in _INJECTION_PATTERNS:
        if pat.search(corpus):
            findings.append(f"UNTRUSTED_TEXT_INJECTION_PATTERN: {pat.pattern[:64]}")
    return findings


class IntelligencePackageBuilder:
    """Builds and cryptographically seals VerifiedIntelligencePackage instances."""

    @classmethod
    def build_package(
        cls,
        *,
        incident_id: str,
        incident_metadata: Optional[Dict[str, Any]],
        raw_events: List[Dict[str, Any]],
        rule_id: str,
        rule_name: str,
        rule_version: str,
        rule_text: str,
        rule_definition_hash: Optional[str] = None,
        dynamic_contract: Optional[DynamicRuleContract] = None,
        organizational_context: Optional[Dict[str, Any]] = None,
        security_intelligence: Optional[Dict[str, Any]] = None,
        retrieval_metadata: Optional[Dict[str, Any]] = None,
        verified_event_type_map: Optional[Dict[str, str]] = None,
        external_input_conflicts: Optional[List[str]] = None,
        detection_objective_context: Optional[Dict[str, Any]] = None,
    ) -> VerifiedIntelligencePackage:
        clean_meta = HistoricalGroundTruthValidator.sanitize_incident_for_inference(dict(incident_metadata or {}))
        clean_meta["incident_id"] = str(incident_id)

        # 1. Deterministic Evidence Normalization
        norm_events, norm_conflicts, norm_unknowns = DeterministicEvidenceNormalizer.normalize_events(
            incident_id=str(incident_id),
            raw_events=raw_events,
            verified_event_type_map=verified_event_type_map,
        )

        # 2. Deterministic Math
        facts, math_summary = DeterministicMathEngine.compute_event_facts(
            events=norm_events,
            rule_version=str(rule_version or "1"),
        )

        # 3. Evidence Population Completeness
        pop_comp = EvidenceCompletenessEngine.assess_completeness(
            supplied_events=norm_events,
            retrieval_metadata=retrieval_metadata,
            incident_metadata=clean_meta,
        )

        # 4. Deterministic Rule Execution (only if rule_text has executable IF/WHERE/Expression)
        has_executable_logic = bool(
            rule_text
            and re.search(r"\b(?:IF|WHERE|COUNT|SUM|MIN|MAX|AVG|Expression\s*:)\b", rule_text, re.IGNORECASE)
        )
        approval_state = (
            dynamic_contract.approval_state.value
            if dynamic_contract is not None
            else "PROVISIONAL"
        )
        r_hash = rule_definition_hash or (
            dynamic_contract.rule_definition_hash if dynamic_contract is not None else canonical_sha256(rule_text or rule_id)
        )

        if has_executable_logic:
            corr_exec = DeterministicRuleEngine.execute_rule(
                rule_id=rule_id,
                rule_version=str(rule_version or "1"),
                rule_text=rule_text,
                events=norm_events,
                population_completeness=pop_comp,
                contract_approval_status=approval_state,
                rule_definition_hash=r_hash,
                math_summary=math_summary,
            )
        else:
            # Metadata-only / incomplete SIEM rule definition: mark semantic support explicitly
            is_known_arch = bool(dynamic_contract and dynamic_contract.rule_archetype != "GENERIC_UNKNOWN")
            corr_exec = CorrelationExecutionResult(
                rule_id=rule_id,
                rule_version=str(rule_version or "1"),
                rule_definition_hash=r_hash,
                rule_semantic_support=SemanticSupportStatus.PARTIAL if is_known_arch else SemanticSupportStatus.UNSUPPORTED,
                contract_approval_status=approval_state,
                unsupported_operators=[] if is_known_arch else ["MISSING_EXECUTABLE_RULE_DEFINITION"],
                confirmed_normalized_event_filter=ThreeValuedStatus.UNKNOWN,
                supplied_event_rule_reproduction=ThreeValuedStatus.UNKNOWN,
                original_fortisiem_trigger_validity=ThreeValuedStatus.UNKNOWN,
                detection_objective_assessment="METADATA_ONLY_RULE_ASSESSMENT" if is_known_arch else "UNSUPPORTED_RULE_SEMANTICS",
                evidence_population_completeness=pop_comp.status,
                deterministic_summary={
                    **math_summary,
                    "supplied_event_rule_reproduction": ThreeValuedStatus.UNKNOWN.value,
                    "original_population_completeness": pop_comp.status.value,
                    "original_fortisiem_trigger_validity": ThreeValuedStatus.UNKNOWN.value,
                },
            )

        # Incorporate correlation derived facts into verified_technical_facts
        ev_refs = [e.evidence_id for e in norm_events]
        facts.extend([
            VerifiedTechnicalFact(
                fact_id="FACT-OBSERVED-DEST-GROUPS",
                fact_type="observed_destination_groups",
                fact_value=corr_exec.observed_destination_groups,
                unit="groups",
                evidence_references=ev_refs,
                derivation_method="deterministic_group_by",
                verification_status="VERIFIED",
                rule_version=str(rule_version or "1"),
            ),
            VerifiedTechnicalFact(
                fact_id="FACT-SUPPLIED-REPRODUCTION",
                fact_type="supplied_event_rule_reproduction",
                fact_value=corr_exec.supplied_event_rule_reproduction.value,
                evidence_references=ev_refs,
                derivation_method="deterministic_3vl_correlation_engine",
                verification_status="VERIFIED",
                rule_version=str(rule_version or "1"),
            ),
            VerifiedTechnicalFact(
                fact_id="FACT-POPULATION-COMPLETENESS",
                fact_type="evidence_population_completeness",
                fact_value=pop_comp.status.value,
                evidence_references=ev_refs,
                derivation_method="evidence_completeness_engine",
                verification_status="VERIFIED",
                rule_version=str(rule_version or "1"),
            ),
        ])

        # 5. Conflicts, Unknowns, Unsupported Semantics, Injection Flags
        conflicts: List[str] = list(norm_conflicts)
        if external_input_conflicts:
            conflicts.extend(external_input_conflicts)
        if pop_comp.status == PopulationStatus.CONFLICTING:
            conflicts.extend(pop_comp.limitations)

        unknowns: List[str] = list(norm_unknowns)
        if corr_exec.confirmed_normalized_event_filter == ThreeValuedStatus.UNKNOWN and "confirmed_normalized_event_filter" not in unknowns:
            unknowns.append("confirmed_normalized_event_filter")
        if pop_comp.status in (PopulationStatus.UNKNOWN, PopulationStatus.INCOMPLETE):
            unknowns.append("original_fortisiem_trigger_population")
        org_ctx = dict(organizational_context or {
            "context_status": "UNKNOWN",
            "matched_records": [],
            "authorizes_activity": False,
            "covers_all_represented_activity": False,
        })
        if org_ctx.get("context_status", "UNKNOWN") == "UNKNOWN":
            unknowns.append("organizational_authorization_context")

        unsupported_sem = list(corr_exec.unsupported_operators)
        inj_signals = detect_prompt_injection_signals(raw_events, clean_meta)

        sec_intel = dict(security_intelligence or {
            "general_technical_knowledge": [],
            "verified_current_threat_intel": [],
            "incident_specific_observed_evidence": [e.evidence_id for e in norm_events],
            "historical_reputation": [],
            "unverified_inference": [],
        })

        # Add detection objective metadata if supplied
        rule_ref = {
            "rule_id": rule_id,
            "rule_name": rule_name,
            "rule_version": str(rule_version or "1"),
            "rule_definition_hash": r_hash,
            "contract_id": dynamic_contract.contract_id if dynamic_contract else None,
            "contract_version": dynamic_contract.contract_version if dynamic_contract else 1,
            "approval_state": approval_state,
            "archetype": dynamic_contract.rule_archetype if dynamic_contract else "GENERIC_UNKNOWN",
            "detection_objective": dynamic_contract.detection_objective if dynamic_contract else "",
            "semantic_support": corr_exec.rule_semantic_support.value,
        }
        if detection_objective_context:
            rule_ref["detection_objective_context"] = detection_objective_context

        ev_manifest = {
            "supplied_event_count": len(norm_events),
            "raw_event_hashes": {e.evidence_id: e.raw_event_hash for e in norm_events},
            "all_raw_events_sha256": canonical_sha256([e.raw_event_hash for e in norm_events]),
            "prompt_injection_signals_detected": inj_signals,
        }

        authoritative_core = {
            "incident_reference": clean_meta,
            "rule_reference": rule_ref,
            "evidence_manifest": ev_manifest,
            "verified_technical_facts": [f.model_dump(mode="json") for f in facts],
            "correlation_execution": corr_exec.model_dump(mode="json"),
            "population_completeness": pop_comp.model_dump(mode="json"),
            "verified_organizational_context": org_ctx,
            "input_conflicts": conflicts,
            "unsupported_semantics": unsupported_sem,
        }
        auth_hash = canonical_sha256(authoritative_core)
        pkg_integrity = {
            "authoritative_facts_sha256": auth_hash,
            "package_sha256": auth_hash,
            "immutable": True,
            "prompt_injection_signals_detected": len(inj_signals),
        }

        return VerifiedIntelligencePackage(
            schema_version=PACKAGE_SCHEMA_VERSION,
            incident_reference=clean_meta,
            rule_reference=rule_ref,
            evidence_manifest=ev_manifest,
            normalized_evidence=norm_events,
            verified_technical_facts=facts,
            correlation_execution=corr_exec,
            population_completeness=pop_comp,
            verified_organizational_context=org_ctx,
            verified_security_intelligence=sec_intel,
            material_unknowns=sorted(set(unknowns)),
            input_conflicts=conflicts,
            unsupported_semantics=unsupported_sem,
            package_integrity=pkg_integrity,
        )
