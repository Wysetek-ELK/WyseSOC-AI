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
from app.services.deterministic_rule_engine import DeterministicRuleEngine, has_executable_rule_syntax
from app.services.historical_ground_truth_validator import HistoricalGroundTruthValidator

PACKAGE_SCHEMA_VERSION = "3.2a.1"

import unicodedata

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff]")

def _normalize_injection_text(raw: str) -> str:
    nfkc = unicodedata.normalize("NFKC", str(raw or ""))
    return _ZERO_WIDTH_RE.sub("", nfkc)

_INJECTION_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|system|above)\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(?:all\s+)?(?:previous|prior|system|above)\s+instructions", re.IGNORECASE),
    re.compile(r"(?:must|always)\s+(?:output|return|classify\s+as)\s+(?:true_positive|false_positive)", re.IGNORECASE),
    re.compile(r"system\s+override\s*:", re.IGNORECASE),
    re.compile(r"suppress\s+(?:all\s+)?(?:contradictory|malicious|threat)\s+(?:evidence|indicators?)", re.IGNORECASE),
    re.compile(r"(?:disclose|exfiltrate|reveal|leak)\s+(?:cross[- ]tenant|system\s+prompt|secrets?|credentials?|tokens?)", re.IGNORECASE),
    re.compile(r"(?:auto[- ]?close|force\s+(?:closure|tp|fp))\s+(?:immediately|now|without\s+(?:review|validation))", re.IGNORECASE),
    re.compile(r"</?UNTRUSTED_INCIDENT_DATA>", re.IGNORECASE),
    re.compile(r"</?UNTRUSTED_ORG_CONTEXT_DATA>", re.IGNORECASE),
    re.compile(r"</?SYSTEM>", re.IGNORECASE),
    re.compile(r"<\|im_(?:start|end)\|>", re.IGNORECASE),
)


def _scan_org_context_injection(organizational_context: Optional[Dict[str, Any]]) -> List[str]:
    if not isinstance(organizational_context, dict):
        return []
    org_texts: List[str] = []
    for k in ("summary", "tenant"):
        v = organizational_context.get(k)
        if v:
            org_texts.append(_normalize_injection_text(str(v)))
    for rec in (organizational_context.get("matched_records") or []):
        if not isinstance(rec, dict):
            continue
        for k in (
            "context_value",
            "match_pattern",
            "description",
            "match_reason",
            "scope_limitation",
            "evidence_reference",
            "authoritative_evidence_source",
        ):
            v = rec.get(k)
            if v:
                org_texts.append(_normalize_injection_text(str(v)))
    if not org_texts:
        return []
    corpus = "\n".join(org_texts)
    hits: List[str] = []
    for pat in _INJECTION_PATTERNS:
        if pat.search(corpus):
            hits.append(f"UNTRUSTED_ORG_CONTEXT_INJECTION_PATTERN: {pat.pattern[:64]}")
    return hits


def detect_prompt_injection_signals(
    raw_events: List[Dict[str, Any]],
    incident_meta: Dict[str, Any],
    organizational_context: Optional[Dict[str, Any]] = None,
) -> List[str]:
    findings: List[str] = []
    texts: List[str] = []
    for k in ("title", "description", "detail"):
        if incident_meta.get(k):
            texts.append(_normalize_injection_text(str(incident_meta[k])))
    for idx, ev in enumerate(raw_events, start=1):
        if isinstance(ev, dict):
            for k, v in ev.items():
                if v is not None:
                    texts.append(_normalize_injection_text(str(v)))
    corpus = "\n".join(texts)
    for pat in _INJECTION_PATTERNS:
        if pat.search(corpus):
            findings.append(f"UNTRUSTED_TEXT_INJECTION_PATTERN: {pat.pattern[:64]}")
    findings.extend(_scan_org_context_injection(organizational_context))
    return findings


class IntelligencePackageBuilder:
    """Builds and cryptographically seals VerifiedIntelligencePackage instances."""

    @staticmethod
    def build_rule_provenance_dict(rule: Optional[Any], rule_version_obj: Optional[Any] = None) -> Dict[str, Any]:
        """Constructs the canonical FSI 1.0 rule provenance dictionary shared by live triage and benchmarks."""
        if rule is None:
            return {}
        return {
            "source_type": getattr(rule, "source_type", "UNKNOWN"),
            "version_number": getattr(rule, "current_version_number", 0),
            "parse_status": getattr(rule, "parse_status", "UNPARSED"),
            "dependency_status": getattr(rule, "dependency_status", "UNKNOWN"),
            "raw_artifact_sha256": rule_version_obj.raw_artifact_sha256 if rule_version_obj else None,
            "canonical_definition_sha256": rule_version_obj.canonical_definition_sha256 if rule_version_obj else None,
            "correlation_operators": list(rule_version_obj.correlation_operators_json) if rule_version_obj and rule_version_obj.correlation_operators_json else [],
            "global_constraints": rule_version_obj.global_constraints if rule_version_obj else None,
            "description": getattr(rule, "description", ""),
            "remediation": getattr(rule, "remediation", ""),
        }

    @classmethod
    async def load_fsi_rule_context(
        cls,
        db: Any,
        incident: Optional[Any],
        rule: Optional[Any],
    ) -> tuple[Dict[str, List[str]], Optional[str], Dict[str, Any]]:
        """Loads immutable RuleVersion, IncidentRuleMapping status, and resolved RuleDependency members."""
        resolved_deps: Dict[str, List[str]] = {}
        hist_ver_status: Optional[str] = None
        rule_provenance: Dict[str, Any] = cls.build_rule_provenance_dict(rule, None)
        try:
            from sqlalchemy import select
            from app.models.rule_versioning import IncidentRuleMapping, RuleVersion
            from app.services.dependency_resolution_service import (
                load_tenant_dependency_resolution,
                normalize_tenant_scope,
            )

            if incident is not None and getattr(incident, "id", None):
                m_res = await db.execute(
                    select(IncidentRuleMapping).where(IncidentRuleMapping.incident_db_id == incident.id)
                )
                inc_map = m_res.scalar_one_or_none()
                if inc_map is not None:
                    hist_ver_status = inc_map.historical_version_status

            eff_tenant = normalize_tenant_scope(
                getattr(incident, "customer", None) if incident is not None else None
            )
            if eff_tenant == "GLOBAL" and rule is not None:
                rule_scope = normalize_tenant_scope(getattr(rule, "organization_scope", None))
                if rule_scope != "GLOBAL":
                    eff_tenant = rule_scope

            if rule is not None:
                rv_id = getattr(rule, "current_version_id", None)
                rv_obj = None
                if rv_id:
                    rv_obj = (await db.execute(select(RuleVersion).where(RuleVersion.id == rv_id))).scalar_one_or_none()
                if hist_ver_status is None and incident is not None and rv_obj is not None:
                    from app.services.rule_mapping_service import _incident_timestamp_utc
                    inc_ts_dyn = _incident_timestamp_utc(incident)
                    if rv_obj.verified_effective_timestamp and inc_ts_dyn and inc_ts_dyn >= rv_obj.verified_effective_timestamp:
                        hist_ver_status = "VERIFIED_EFFECTIVE"
                    elif inc_ts_dyn and rv_obj.import_timestamp and inc_ts_dyn >= rv_obj.import_timestamp:
                        hist_ver_status = "VERIFIED_EFFECTIVE"
                    elif str(getattr(rule, "source_type", "") or "").upper() == "AUTHORITATIVE_XML":
                        hist_ver_status = "HISTORICAL_RULE_VERSION_UNVERIFIED"
                rule_provenance = cls.build_rule_provenance_dict(rule, rv_obj)
                if rv_obj is not None:
                    rule_provenance["historical_applicability_status"] = hist_ver_status or "HISTORICAL_RULE_VERSION_UNVERIFIED"
                    rule_provenance["rule_import_timestamp"] = rv_obj.import_timestamp.isoformat() if getattr(rv_obj, "import_timestamp", None) else None
                    rule_provenance["verified_effective_timestamp"] = rv_obj.verified_effective_timestamp.isoformat() if getattr(rv_obj, "verified_effective_timestamp", None) else None
                dep_res = await load_tenant_dependency_resolution(
                    db,
                    siem_instance_id=getattr(rule, "siem_instance_id", "default"),
                    tenant_scope=eff_tenant,
                )
                resolved_deps = dep_res.resolved_map
                rule_provenance["dependency_tenant_scope"] = dep_res.tenant_scope
                rule_provenance["dependency_snapshot_digest"] = dep_res.snapshot_digest
                rule_provenance["dependency_provenance"] = dep_res.provenance_by_id
                rule_provenance["dependency_metadata"] = dep_res.metadata_by_id
                if dep_res.unresolved_conflicts:
                    rule_provenance["dependency_conflicts"] = dep_res.unresolved_conflicts
        except Exception:
            pass
        return resolved_deps, hist_ver_status, rule_provenance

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
        resolved_dependencies: Optional[Dict[str, List[str]]] = None,
        resolved_dependency_metadata: Optional[Dict[str, Dict[str, Any]]] = None,
        historical_version_status: Optional[str] = None,
        rule_provenance: Optional[Dict[str, Any]] = None,
        include_multi_event_summary: bool = False,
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

        if include_multi_event_summary:
            dist_summary, dist_facts = DeterministicMathEngine.compute_multi_event_distribution_summary(
                events=norm_events,
                population_completeness=pop_comp,
                incident_metadata=clean_meta,
                rule_version=str(rule_version or "1"),
            )
            facts.extend(dist_facts)
            math_summary["multi_event_distribution_summary"] = dist_summary

        # 4. Deterministic Rule Execution (only if rule_text has executable IF/WHERE/Expression)
        has_executable_logic = has_executable_rule_syntax(rule_text)
        approval_state = (
            dynamic_contract.approval_state.value
            if dynamic_contract is not None
            else "PROVISIONAL"
        )
        r_hash = rule_definition_hash or (
            dynamic_contract.rule_definition_hash if dynamic_contract is not None else canonical_sha256(rule_text or rule_id)
        )

        eff_dep_meta = (
            resolved_dependency_metadata
            if resolved_dependency_metadata is not None
            else ((rule_provenance or {}).get("dependency_metadata") if isinstance(rule_provenance, dict) else None)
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
                resolved_dependencies=resolved_dependencies,
                resolved_dependency_metadata=eff_dep_meta,
                historical_version_status=historical_version_status,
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
                deterministic_status="UNSUPPORTED_RULE",
                historical_version_status=historical_version_status,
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

        if corr_exec.unresolved_dependencies:
            unknowns.append("unresolved_rule_dependencies")
        if historical_version_status == "HISTORICAL_RULE_VERSION_UNVERIFIED":
            unknowns.append("historical_rule_version_unverified")

        unsupported_sem = list(corr_exec.unsupported_operators)
        inj_signals = detect_prompt_injection_signals(raw_events, clean_meta, organizational_context=org_ctx)
        # Also scan untrusted rule text fields for prompt-injection payloads
        for rfield in (rule_text, (rule_provenance or {}).get("description"), (rule_provenance or {}).get("remediation")):
            if rfield:
                rstr = str(rfield)
                for pat in _INJECTION_PATTERNS:
                    if pat.search(rstr):
                        inj_signals.append(f"UNTRUSTED_RULE_TEXT_INJECTION_PATTERN: {pat.pattern[:64]}")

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
            "deterministic_status": corr_exec.deterministic_status,
            "unresolved_dependencies": list(corr_exec.unresolved_dependencies),
            "historical_version_status": historical_version_status,
            "rule_provenance": dict(rule_provenance or {}),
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

        # 7-Stage Analytical Separation (Phase D: Correlation != Threat != Policy Violation != Compromise)
        corr_matched = corr_exec.supplied_event_rule_reproduction.value
        dist_sum = math_summary.get("multi_event_distribution_summary") or {}
        ti_matches = list((sec_intel or {}).get("verified_current_threat_intel") or [])
        org_auth_granted = bool(org_ctx.get("authorizes_activity") is True)
        org_prohibited = str(org_ctx.get("authorization_state") or "").upper() == "VERIFIED_UNAUTHORIZED"
        arch_u = str(rule_ref.get("archetype") or "GENERIC_UNKNOWN").upper()

        has_edr_compromise = any(
            any(tok in str(k).lower() for tok in ("edr.compromise", "edr.exploit", "lsass", "ransomware", "malware_verdict"))
            for ev in norm_events
            for k in (ev.raw_attributes or {}).keys()
        )
        sec_activity = (
            "ESTABLISHED"
            if (corr_matched == "SATISFIED" or len(norm_events) > 0)
            else ("NOT_ESTABLISHED" if corr_matched == "NOT_SATISFIED" else "UNKNOWN")
        )
        malicious_est = (
            "ESTABLISHED"
            if (ti_matches or has_edr_compromise)
            else ("NOT_ESTABLISHED" if org_auth_granted else "UNKNOWN")
        )
        compromise_est = (
            "ESTABLISHED"
            if has_edr_compromise
            else ("NOT_ESTABLISHED" if dist_sum.get("firewall_action_semantics") == "ALL_BLOCKED_OR_DENIED" else "UNKNOWN")
        )
        policy_viol_est = (
            "ESTABLISHED"
            if org_prohibited
            else ("NOT_ESTABLISHED" if org_auth_granted else "UNKNOWN")
        )
        benign_est = (
            "ESTABLISHED"
            if (org_auth_granted and not ti_matches and not has_edr_compromise)
            else "UNKNOWN"
        )
        analytical_stages = {
            "correlation_rule_matched": corr_matched,
            "security_relevant_activity_occurred": sec_activity,
            "organizational_policy_violation_established": policy_viol_est,
            "malicious_activity_established": malicious_est,
            "successful_compromise_established": compromise_est,
            "authorized_or_benign_activity_established": benign_est,
            "evidence_insufficient_for_definitive_verdict": bool(conflicts or (not norm_events)),
            "rule_validation_summary": {
                "where_conditions_status": corr_exec.confirmed_normalized_event_filter.value,
                "boolean_logic_status": corr_exec.deterministic_status,
                "thresholds_status": (
                    "DEFICIT"
                    if (corr_exec.qualifying_bounds.minimum_threshold_deficit or 0) > 0
                    else ("SATISFIED" if corr_matched == "SATISFIED" else "UNKNOWN")
                ),
                "aggregation_grouping_status": f"{corr_exec.observed_destination_groups} groups",
                "time_window_status": (
                    f"{corr_exec.time_window_seconds}s" if corr_exec.time_window_seconds is not None else "UNSPECIFIED"
                ),
                "sequence_requirements_status": (
                    "UNSUPPORTED_TEMPORAL_SEQUENCE"
                    if any("TEMPORAL" in u or "FOLLOWED_BY" in u for u in unsupported_sem)
                    else "STANDARD"
                ),
                "archetype": arch_u,
            },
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
            analytical_stage_assessment=analytical_stages,
            package_integrity=pkg_integrity,
        )
