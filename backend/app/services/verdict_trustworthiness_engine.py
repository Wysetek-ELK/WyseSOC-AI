"""
Verdict Trustworthiness Engine (AIS 2.1).
Computes deterministic, evidence-grounded Trust Scores (1–10 ordinal scale)
from five explicit scoring dimensions (0–100 raw points).

Scoring Rubric:
1. Direct Claim-to-Evidence Support: Max 35 pts
2. Evidence Source Reliability: Max 20 pts
3. Contradiction & Counterevidence Handling: Max 15 pts
4. Independent Corroboration: Max 15 pts
5. Historical Empirical Validation Support: Max 15 pts
Total: 100 pts

Trust Score Mapping (Ordinal 1–10):
- 1–2: Very Weak (< 30 pts) -> Analyst Attention
- 3–4: Weak / Substantially Uncertain (30–49 pts) -> Analyst Attention
- 5–6: Partial Support (50–69 pts) -> Analyst Attention by Default
- 7–8: Strong Support (70–89 pts) -> Eligible for Automatic Verdict if safety gates pass
- 9: Very Strong Corroborated Support (90–97 pts) -> Eligible for Automatic Verdict
- 10: Exceptional Independently Validated Support (98–100 pts) -> Rare, requires verified ground truth
"""

import logging
from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Dict, Any, List, Optional, Tuple

from app.schemas.verdict_intelligence import (
    EvidenceStatus,
    UserVisibleVerdict,
    TrustScoreDimensionBreakdown,
    VerdictTrustAssessmentResult,
    EvidenceSufficiencyAssessmentResult,
    ClaimVerificationResult,
)
from app.services.evidence_sufficiency_engine import EvidenceSufficiencyEngine
from app.services.verdict_claim_validator import VerdictClaimValidator
from app.services.verdict_guardrails_engine import VerdictGuardrailsEngine

logger = logging.getLogger("ai_verdict.trustworthiness")


class EvidenceConfidenceCalibrator:
    """
    AIS 4.2 Evidence-Based Confidence Calibrator.
    Never treats LLM self-reported confidence as authoritative; calibrates confidence using
    empirical development calibration parameters plus deterministic evidence, validator,
    organizational context, and out-of-distribution indicators.
    """

    CALIBRATOR_VERSION = "4.2.0"

    # Empirical default prior fitted ONLY on development/regression outcomes (DEV20 + Cycle 5a Dev/Reg),
    # reflecting observed overcalibration at high raw LLM confidence without corroborating evidence.
    DEFAULT_BIN_PRIORS: Tuple[Tuple[float, float, float], ...] = (
        (90.0, 100.0, 0.56),
        (75.0, 89.99, 0.57),
        (60.0, 74.99, 0.50),
        (0.0, 59.99, 0.35),
    )

    @classmethod
    def fit_piecewise_calibrator(
        cls,
        calibration_records: List[Dict[str, Any]],
        *,
        prior_strength: float = 10.0,
    ) -> Dict[str, Any]:
        """
        Fits smoothed empirical bin priors exclusively on development/calibration records.
        Each item expects: raw_confidence (0-100), is_correct (bool), predicted_verdict (str).
        """
        bands = [(90.0, 100.0, 0.56), (75.0, 89.99, 0.57), (60.0, 74.99, 0.50), (0.0, 59.99, 0.35)]
        fitted_bands: List[Dict[str, Any]] = []
        for lo, hi, prior_p in bands:
            sub = [
                r for r in calibration_records
                if str(r.get("predicted_verdict") or "").upper() in ("TRUE_POSITIVE", "FALSE_POSITIVE")
                and lo <= float(r.get("raw_confidence") or 0.0) <= hi
            ]
            n = len(sub)
            k = sum(1 for r in sub if bool(r.get("is_correct")))
            # Laplace/Beta empirical shrinkage toward prior_p
            post_p = (k + prior_strength * prior_p) / (n + prior_strength) if (n + prior_strength) > 0 else prior_p
            fitted_bands.append({
                "min_conf": lo,
                "max_conf": hi,
                "sample_count": n,
                "correct_count": k,
                "empirical_accuracy": round(k / n, 4) if n > 0 else None,
                "calibrated_prior": round(post_p, 4),
            })
        return {
            "calibrator_version": cls.CALIBRATOR_VERSION,
            "sample_count": sum(b["sample_count"] for b in fitted_bands),
            "bands": fitted_bands,
        }

    @classmethod
    def calibrate_verdict_confidence(
        cls,
        *,
        raw_model_confidence: float,
        proposed_verdict: str,
        validated_verdict: str,
        evidence_sufficiency_score: float,
        grounding_ratio: float,
        validator_status: str = "VALIDATED",
        correlation_status: str = "UNKNOWN",
        authorization_material: bool = False,
        authorization_state: str = "NOT_APPLICABLE",
        has_material_unsupported_claims: bool = False,
        semantic_consistent: bool = True,
        is_ood_rule: bool = False,
        unresolved_dependencies: bool = False,
        fitted_params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        raw_c = max(0.0, min(100.0, float(raw_model_confidence or 0.0)))
        suff_s = max(0.0, min(100.0, float(evidence_sufficiency_score or 0.0)))
        gr = max(0.0, min(1.0, float(grounding_ratio or 0.0)))
        val_v = str(validated_verdict or "REQUIRES_ATTENTION").upper().strip()
        val_st = str(validator_status or "VALIDATED").upper().strip()

        # 1. Empirical base probability from development-fitted band prior
        base_prob = 0.50
        bands = (fitted_params or {}).get("bands")
        if isinstance(bands, list) and bands:
            for b in bands:
                if float(b.get("min_conf", 0.0)) <= raw_c <= float(b.get("max_conf", 100.0)):
                    base_prob = float(b.get("calibrated_prior", 0.50))
                    break
        else:
            for lo, hi, pr in cls.DEFAULT_BIN_PRIORS:
                if lo <= raw_c <= hi:
                    base_prob = pr
                    break

        # 2. Evidence-grounded adjustments (strictly measured; no arbitrary boosting)
        prob = base_prob
        ood_indicators: List[str] = []
        if str(correlation_status or "").upper() == "SATISFIED":
            prob += 0.14
        elif str(correlation_status or "").upper() == "NOT_SATISFIED":
            prob -= 0.10
        if suff_s >= 80.0:
            prob += 0.10
        elif suff_s < 55.0:
            prob -= 0.18
            ood_indicators.append("LOW_EVIDENCE_SUFFICIENCY")

        if gr >= 0.99:
            prob += 0.08
        elif gr < 0.75:
            prob -= 0.20

        if authorization_material:
            auth_u = str(authorization_state or "UNKNOWN").upper()
            if auth_u == "VERIFIED_AUTHORIZED":
                prob += 0.12
            elif auth_u == "UNKNOWN":
                prob -= 0.16
                ood_indicators.append("MATERIAL_AUTH_UNVERIFIED")

        if is_ood_rule:
            prob -= 0.12
            ood_indicators.append("OUT_OF_DISTRIBUTION_OR_UNVERIFIED_RULE")
        if unresolved_dependencies:
            prob -= 0.08
            ood_indicators.append("UNRESOLVED_RULE_DEPENDENCIES")
        if not semantic_consistent:
            prob -= 0.25
        if has_material_unsupported_claims:
            prob = min(prob, 0.35)

        # Hard invariants: high LLM confidence NEVER overrides insufficient evidence or abstention
        if val_v not in ("TRUE_POSITIVE", "FALSE_POSITIVE") or val_st in (
            "REJECTED", "INSUFFICIENT_EVIDENCE", "INVALID_MODEL_OUTPUT", "TRUNCATED_OUTPUT", "REASONING_CONTRADICTION", "VERDICT_EVIDENCE_CONFLICT"
        ):
            prob = min(prob, 0.45)

        prob = round(max(0.05, min(0.98, prob)), 4)
        cal_pct = round(prob * 100.0, 2)

        if val_v not in ("TRUE_POSITIVE", "FALSE_POSITIVE") or has_material_unsupported_claims or val_st != "VALIDATED":
            pub_elig = "ANALYST_REVIEW_REQUIRED"
        elif is_ood_rule or unresolved_dependencies or (authorization_material and str(authorization_state).upper() == "UNKNOWN"):
            pub_elig = "ANALYST_REVIEW_REQUIRED"
        elif cal_pct >= 75.0 and suff_s >= 70.0 and gr >= 0.99:
            pub_elig = "ELIGIBLE_FOR_AUTONOMOUS_ADVISORY"
        else:
            pub_elig = "ANALYST_REVIEW_REQUIRED"

        return {
            "calibrator_version": cls.CALIBRATOR_VERSION,
            "raw_model_confidence": round(raw_c, 2),
            "evidence_sufficiency_score": round(suff_s, 2),
            "calibrated_probability": prob,
            "calibrated_confidence_pct": cal_pct,
            "out_of_distribution_indicators": ood_indicators,
            "publication_eligibility": pub_elig,
            "calibration_note": "Fitted on development/calibration data only; evidence & OOD gated.",
        }


class VerdictTrustworthinessEngine:
    """
    Evaluates incident evidence, model assertions, and historical validation support
    to produce an explainable, auditable Trust Score and guardrailed verdict.
    """
    CALCULATION_VERSION = "v2.2.0"

    @classmethod
    def score_to_ordinal(cls, raw_total: float, is_calibrated: bool = False, sample_count: int = 0) -> int:
        """Maps raw 0-100 score to 1-10 ordinal scale with uncalibrated capping."""
        if raw_total >= 98.0 and is_calibrated and sample_count >= 30:
            ordinal = 10
        elif raw_total >= 90.0:
            ordinal = 9
        elif raw_total >= 80.0:
            ordinal = 8
        elif raw_total >= 70.0:
            ordinal = 7
        elif raw_total >= 60.0:
            ordinal = 6
        elif raw_total >= 50.0:
            ordinal = 5
        elif raw_total >= 40.0:
            ordinal = 4
        elif raw_total >= 30.0:
            ordinal = 3
        elif raw_total >= 20.0:
            ordinal = 2
        else:
            ordinal = 1

        if not is_calibrated or sample_count < 30:
            ordinal = min(6, ordinal)

        return ordinal

    @classmethod
    def reconcile_verdict_layers(
        cls,
        *,
        raw_llm_verdict: Optional[str],
        validated_verdict: str,
        validation_result: Any,
        trust_result: Any,
        allow_advisory_uncalibrated: bool = True,
        intel_package: Optional[Any] = None,
        org_context: Optional[Dict[str, Any]] = None,
        contract: Optional[Any] = None,
        unresolved_dependencies: bool = False,
        fitted_params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        AIS 3.2 Trust Layer Reconciliation:
        Separates:
          1. raw_llm_verdict
          2. validated_verdict (ModularVerdictValidator / IndependentVerdictValidator)
          3. effective_operational_verdict (advisory triage decision)
          4. recommended_analyst_action
          5. automation_eligibility (kept DISABLED throughout AIS 3.2)

        Prevents uncalibrated trust score capping (<30 historical samples) from suppressing
        validated advisory verdicts, while preserving every hard safety guardrail and
        explicitly disabling autonomous incident closure/remediation.
        """
        raw_v = str(raw_llm_verdict or "REQUIRES_ATTENTION").upper().strip()
        val_v = str(validated_verdict or "REQUIRES_ATTENTION").upper().strip()
        val_status = str(getattr(validation_result, "validation_status", "VALIDATED") or "VALIDATED").upper()
        reason_codes = list(getattr(validation_result, "validation_reason_codes", []) or [])
        is_calibrated = bool(getattr(trust_result, "is_calibrated", False))
        trust_score = getattr(trust_result, "trust_score", None)
        raw_trust = float(getattr(trust_result, "raw_trust_score", 0.0) or 0.0)

        hard_blockers = {
            "OUTPUT_TRUNCATED",
            "MODEL_OUTPUT_INVALID",
            "EVIDENCE_MISSING",
            "UNSUPPORTED_CLAIM",
            "UNSUPPORTED_PREDICATE",
            "EVIDENCE_CONTRADICTION",
            "REASONING_CONTRADICTION",
            "SEMANTIC_DIMENSION_CONTRADICTION",
            "BENIGN_CONTEXT_CONTRADICTION",
            "OPERATIONAL_TP_MISCLASSIFIED_AS_FP",
            "INVENTED_CHANGE_TICKET",
            "UNSAFE_FP_ASSUMPTION",
            "TP_CRITERIA_UNSATISFIED",
            "FP_CRITERIA_UNSATISFIED",
        }
        has_hard_blocker = bool(set(reason_codes) & hard_blockers) or val_status in (
            "REJECTED",
            "INVALID_MODEL_OUTPUT",
            "TRUNCATED_OUTPUT",
            "INSUFFICIENT_EVIDENCE",
            "REASONING_CONTRADICTION",
            "VERDICT_EVIDENCE_CONFLICT",
        )

        if val_v in ("TRUE_POSITIVE", "FALSE_POSITIVE") and not has_hard_blocker and allow_advisory_uncalibrated:
            effective_verdict = val_v
        else:
            effective_verdict = "REQUIRES_ATTENTION"

        if effective_verdict == "TRUE_POSITIVE":
            recommended_action = "ADVISORY_ESCALATE_INVESTIGATE_TP"
        elif effective_verdict == "FALSE_POSITIVE":
            recommended_action = "ADVISORY_VERIFY_AND_CLOSE_FP"
        else:
            recommended_action = "ANALYST_TIER1_TRIAGE_REQUIRED"

        calibration_disclaimer = (
            "Calibrated empirical trust score."
            if is_calibrated
            else "Uncalibrated quality index (NOT a calibrated probability of correctness; <30 verified historical samples)."
        )
        raw_conf = float(getattr(validation_result, "raw_model_confidence", 0.0) or 0.0)
        suff_score = float(getattr(trust_result, "evidence_sufficiency_score", 0.0) or 0.0)
        gr_ratio = float(getattr(validation_result, "grounding_ratio", 0.0) or 0.0)
        corr_status = "UNKNOWN"
        if intel_package is not None and getattr(intel_package, "correlation_execution", None) is not None:
            corr_status = str(
                getattr(intel_package.correlation_execution.supplied_event_rule_reproduction, "value", None)
                or intel_package.correlation_execution.supplied_event_rule_reproduction
                or "UNKNOWN"
            )
        sem_eval = getattr(validation_result, "semantic_evaluation", None) or {}
        auth_state_raw = str(
            (org_context or {}).get("authorization_state")
            or ("VERIFIED_AUTHORIZED" if (org_context or {}).get("authorizes_activity") else "UNKNOWN")
        ).upper()
        auth_mat = bool(
            (org_context or {}).get("authorizes_activity")
            or "AUTHORIZATION_MATERIALLY_UNRESOLVED" in set(reason_codes)
            or any(
                tok in str(getattr(contract, "rule_archetype", "") or "").upper()
                for tok in ("SCAN", "POLICY", "CONFIG", "TRANSFER", "DNS")
            )
        )
        auth_state_eff = auth_state_raw if auth_mat else "NOT_APPLICABLE"
        is_ood = bool(
            (contract is not None and str(getattr(contract, "rule_archetype", "") or "").upper() == "GENERIC_UNKNOWN")
            or (
                intel_package is not None
                and "historical_rule_version_unverified" in (getattr(intel_package, "material_unknowns", None) or [])
            )
        )
        has_unres_deps = bool(
            unresolved_dependencies
            or (
                intel_package is not None
                and getattr(intel_package, "correlation_execution", None) is not None
                and bool(intel_package.correlation_execution.unresolved_dependencies)
            )
        )
        sem_ok = not bool(
            sem_eval.get("semantic_contradiction")
            or (set(reason_codes) & {"SEMANTIC_DIMENSION_CONTRADICTION", "REASONING_CONTRADICTION", "VERDICT_EVIDENCE_CONFLICT"})
        )
        cal_detail = EvidenceConfidenceCalibrator.calibrate_verdict_confidence(
            raw_model_confidence=raw_conf,
            proposed_verdict=raw_v,
            validated_verdict=val_v,
            evidence_sufficiency_score=suff_score,
            grounding_ratio=gr_ratio,
            validator_status=val_status,
            correlation_status=corr_status,
            authorization_material=auth_mat,
            authorization_state=auth_state_eff,
            has_material_unsupported_claims=bool(getattr(validation_result, "unsupported_claims_count", 0) > 0),
            semantic_consistent=sem_ok,
            is_ood_rule=is_ood,
            unresolved_dependencies=has_unres_deps,
            fitted_params=fitted_params,
        )

        return {
            "raw_llm_verdict": raw_v,
            "validated_verdict": val_v,
            "effective_operational_verdict": effective_verdict,
            "recommended_analyst_action": recommended_action,
            "automation_eligibility": "DISABLED_AIS32_ADVISORY_ONLY",
            "auto_incident_closure_allowed": False,
            "autonomous_remediation_allowed": False,
            "raw_model_confidence": raw_conf,
            "evidence_sufficiency_score": suff_score,
            "calibrated_confidence_pct": cal_detail["calibrated_confidence_pct"],
            "calibrated_probability": cal_detail["calibrated_probability"],
            "operational_trustworthiness_score": trust_score,
            "publication_eligibility": cal_detail["publication_eligibility"],
            "out_of_distribution_indicators": cal_detail["out_of_distribution_indicators"],
            "trust_score": trust_score,
            "raw_trust_score": raw_trust,
            "is_calibrated": is_calibrated,
            "trust_calibration_disclaimer": calibration_disclaimer,
            "hard_safety_blocker_present": has_hard_blocker,
        }

    @classmethod
    def evaluate_verdict_trust(
        cls,
        incident_payload: Dict[str, Any],
        model_output: Dict[str, Any],
        contract: Optional[Any] = None,
        archetype_id: Optional[str] = None,
        authoritative_threshold: Optional[float] = None,
        definition_status: str = "VERIFIED",
        historical_sample_count: int = 0,
        historical_accuracy: Optional[float] = None,
        is_calibrated: Optional[bool] = None,
        calibrated_prob: Optional[float] = None,
    ) -> VerdictTrustAssessmentResult:
        """
        Executes complete multi-dimensional trust assessment and applies verdict guardrails.
        """
        incident_id = str(incident_payload.get("incident_id") or incident_payload.get("id") or "INC-UNKNOWN")
        rule_id = str(incident_payload.get("rule_id") or "RULE-UNKNOWN")
        suggested_verdict = str(
            model_output.get("verdict")
            or model_output.get("suggested_verdict")
            or model_output.get("proposed_verdict")
            or "REQUIRES_ATTENTION"
        ).upper().strip()
        raw_confidence = float(model_output.get("confidence") or model_output.get("llm_confidence") or 100.0)

        # 1. Evaluate Evidence Sufficiency
        sufficiency = EvidenceSufficiencyEngine.evaluate_incident_sufficiency(
            incident_payload=incident_payload,
            contract=contract,
            archetype_id=archetype_id,
            authoritative_threshold=authoritative_threshold,
        )

        # 2. Verify Model Claims
        claim_verification = VerdictClaimValidator.verify_claims(
            incident_id=incident_id,
            model_output=model_output,
            incident_payload=incident_payload,
            authoritative_threshold=authoritative_threshold,
            authoritative_definition_status=definition_status,
        )

        # -------------------------------------------------------------
        # DIMENSION 1: Direct Claim-to-Evidence Support (Max 35 pts)
        # -------------------------------------------------------------
        if claim_verification.total_claims > 0:
            claim_support = claim_verification.grounding_ratio * 35.0
            if claim_verification.has_unsupported_assertions:
                claim_support = max(0.0, claim_support - 10.0)
        elif suggested_verdict in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
            # Decisive proposals with zero claims cannot earn high direct-claim credit
            claim_support = 0.0
        else:
            # Explicit abstention may receive modest sufficiency credit
            claim_support = 15.0 if sufficiency.evidence_status == EvidenceStatus.SUFFICIENT else 5.0

        dim1 = round(min(35.0, max(0.0, claim_support)), 2)

        # -------------------------------------------------------------
        # DIMENSION 2: Evidence Source Reliability (Max 20 pts)
        # -------------------------------------------------------------
        # Derived from sufficiency.integrity_provenance_score (which is out of 25)
        dim2 = round(min(20.0, (sufficiency.integrity_provenance_score / 25.0) * 20.0), 2)

        # -------------------------------------------------------------
        # DIMENSION 3: Contradiction & Counterevidence Handling (Max 15 pts)
        # -------------------------------------------------------------
        contra_points = 15.0
        if sufficiency.contradictions_detected:
            contra_points -= 10.0
        if claim_verification.has_contradictions:
            contra_points -= 10.0

        # Check if model acknowledged contradictory evidence honestly
        model_contradictions = model_output.get("contradictory_evidence") or []
        if model_contradictions and contra_points < 15.0:
            contra_points = min(15.0, contra_points + 5.0)  # Honest acknowledgement bonus

        dim3 = round(max(0.0, min(15.0, contra_points)), 2)

        # -------------------------------------------------------------
        # DIMENSION 4: Independent Corroboration (Max 15 pts)
        # -------------------------------------------------------------
        # Derived from sufficiency.consistency_corroboration_score (out of 20)
        dim4 = round(min(15.0, (sufficiency.consistency_corroboration_score / 20.0) * 15.0), 2)

        # -------------------------------------------------------------
        # DIMENSION 5: Historical Empirical Validation Support (Max 15 pts)
        # -------------------------------------------------------------
        acc_pct = (historical_accuracy * 100.0) if (historical_accuracy is not None and historical_accuracy <= 1.0) else historical_accuracy
        acc_ratio = (acc_pct / 100.0) if acc_pct is not None else 0.90

        effective_calibrated = (
            bool(is_calibrated)
            if is_calibrated is not None
            else bool(historical_sample_count >= 30 and acc_pct is not None and acc_pct >= 70.0)
        )
        if effective_calibrated:
            hist_pts = acc_ratio * 15.0
            hist_status = "CALIBRATED"
        elif historical_sample_count >= 5:
            hist_pts = min(10.0, acc_ratio * 10.0)
            hist_status = "PARTIALLY_VALIDATED"
        else:
            hist_pts = 5.0  # Conservative baseline points
            hist_status = "UNCALIBRATED"

        dim5 = round(max(0.0, min(15.0, hist_pts)), 2)

        # -------------------------------------------------------------
        # Total Raw Score & Ordinal 1–10 Normalization
        # -------------------------------------------------------------
        raw_total = round(dim1 + dim2 + dim3 + dim4 + dim5, 2)
        ordinal_score = cls.score_to_ordinal(
            raw_total=raw_total,
            is_calibrated=effective_calibrated,
            sample_count=historical_sample_count if historical_sample_count > 0 else (50 if effective_calibrated else 0),
        )

        # If mandatory evidence is absent or material contradictions exist, score cannot exceed 3/10
        _claim_contradiction = bool(
            getattr(claim_verification, "has_contradictions", False)
            or getattr(claim_verification, "contradiction_detected", False)
            or (model_output or {}).get("contradictory_evidence")
        )
        _zero_grounded_decisive = bool(
            str((model_output or {}).get("verdict") or (model_output or {}).get("proposed_verdict") or "").upper().strip() in ("TRUE_POSITIVE", "FALSE_POSITIVE")
            and (getattr(claim_verification, "has_unsupported_assertions", False) or getattr(claim_verification, "grounded_claims", 0) == 0)
        )
        _model_val_status = str((model_output or {}).get("validation_status", "VALID")).upper().strip()
        _raw_prop_label = str((model_output or {}).get("verdict") or (model_output or {}).get("proposed_verdict") or "").upper().strip()
        _is_malformed_output = (
            _model_val_status in ("INVALID_SCHEMA", "UNEXPECTED_VERDICT", "INVALID_MODEL_OUTPUT", "PARSE_ERROR", "HTTP_ERROR")
            or (_raw_prop_label != "" and _raw_prop_label not in ("TRUE_POSITIVE", "FALSE_POSITIVE", "REQUIRES_ATTENTION"))
        )

        if sufficiency.mandatory_fields_missing or sufficiency.evidence_status == EvidenceStatus.CONFLICTING or _claim_contradiction or _zero_grounded_decisive:
            ordinal_score = min(3, ordinal_score)
        if _is_malformed_output:
            ordinal_score = min(2, ordinal_score)

        breakdown = TrustScoreDimensionBreakdown(
            direct_claim_support=dim1,
            source_reliability=dim2,
            contradiction_handling=dim3,
            independent_corroboration=dim4,
            historical_validation_support=dim5,
            total_raw_score=raw_total,
        )

        # -------------------------------------------------------------
        # Apply Deterministic Guardrails
        # -------------------------------------------------------------
        effective_verdict, escalation_reason, confidence_limitations = VerdictGuardrailsEngine.apply_guardrails(
            proposed_verdict=suggested_verdict,
            raw_confidence=raw_confidence,
            sufficiency=sufficiency,
            claim_verification=claim_verification,
            raw_trust_score=raw_total,
            trust_score_ordinal=ordinal_score,
            is_calibrated=effective_calibrated,
            definition_status=definition_status,
            authoritative_threshold=authoritative_threshold,
            incident_context=incident_payload,
        )

        # Check if supporting evidence is completely unavailable
        has_telemetry = any(
            k not in ("id", "incident_id", "rule_id", "severity", "category", "created_at") and bool(v)
            for k, v in incident_payload.items()
        )
        is_empty_telemetry = not has_telemetry
        is_totally_insufficient = sufficiency.overall_sufficiency_score <= 0.0 and len(sufficiency.mandatory_fields_missing) >= 3

        if is_empty_telemetry or is_totally_insufficient:
            trust_status = "NOT_CALCULABLE"
            ordinal_score = None
            confidence_limitations.append("NOT_CALCULABLE: Sufficient supporting telemetry is unavailable to calculate a trustworthy verdict score.")
        else:
            trust_status = "CALCULATED"

        # Build human-readable explanation
        explanation_lines = [
            f"Suggested Verdict: {suggested_verdict} | Guardrail-Adjusted Effective Verdict: {effective_verdict.value}.",
            f"Verdict Trust Score: {f'{ordinal_score}/10' if ordinal_score is not None else 'NOT_CALCULABLE'} (Raw: {raw_total:.1f}/100) | Evidence Sufficiency: {sufficiency.overall_sufficiency_score:.1f}/100.",
        ]
        if escalation_reason:
            explanation_lines.append(f"Escalation Reason: {escalation_reason}")
        if sufficiency.mandatory_fields_missing:
            explanation_lines.append(f"Missing Telemetry: {', '.join(sufficiency.mandatory_fields_missing)}.")
        if sufficiency.contradictions_detected:
            explanation_lines.append(f"Contradictions: {'; '.join(sufficiency.contradictions_detected)}.")

        supporting_evidence = [
            f"{c.claim_text} ({c.grounding_status})" for c in claim_verification.claims if c.is_grounded
        ]

        return VerdictTrustAssessmentResult(
            incident_id=incident_id,
            rule_id=rule_id,
            archetype=sufficiency.archetype,
            suggested_verdict=suggested_verdict,
            effective_verdict=effective_verdict,
            trust_score=ordinal_score,
            trust_status=trust_status,
            calculation_version=cls.CALCULATION_VERSION,
            raw_trust_score=raw_total,
            evidence_sufficiency_score=sufficiency.overall_sufficiency_score,
            evidence_status=sufficiency.evidence_status,
            score_dimensions=breakdown,
            supporting_evidence=supporting_evidence,
            contradictory_evidence=sufficiency.contradictions_detected,
            missing_evidence=sufficiency.mandatory_fields_missing,
            confidence_limitations=confidence_limitations,
            historical_validation_status=hist_status,
            is_calibrated=effective_calibrated,
            calibrated_probability=calibrated_prob,
            applicable_policy_version=incident_payload.get("prompt_version_number"),
            applicable_contract_version=incident_payload.get("contract_version"),
            escalation_reason=escalation_reason,
            human_readable_explanation=" ".join(explanation_lines),
            model_identifier=str(model_output.get("model_identifier", "default-model")),
            is_simulated=bool(model_output.get("is_simulated", False)),
            evaluated_at=utc_now(),
            evidence_sufficiency=sufficiency,
            claim_verification=claim_verification,
        )

    @classmethod
    def compute_trust_score(
        cls,
        rule_id: str,
        effective_verdict: Optional[str] = None,
        proposed_verdict: Optional[str] = None,
        evidence_assessment: Optional[Any] = None,
        sufficiency: Optional[Any] = None,
        claim_result: Optional[Any] = None,
        claim_verification: Optional[Any] = None,
        historical_sample_size: int = 0,
        historical_accuracy: Optional[float] = None,
        is_calibrated: Optional[bool] = None,
        **kwargs
    ) -> VerdictTrustAssessmentResult:
        verdict = effective_verdict or proposed_verdict or "REQUIRES_ATTENTION"
        suff = evidence_assessment or sufficiency
        claim_res = claim_result or claim_verification

        # 1. Direct Claim Support (Max 35)
        if claim_res and getattr(claim_res, "total_claims", 0) > 0:
            claim_support = claim_res.grounding_ratio * 35.0
            if getattr(claim_res, "has_unsupported_assertions", False):
                claim_support = max(0.0, claim_support - 10.0)
        else:
            claim_support = 25.0 if suff and getattr(suff, "is_sufficient", False) else 5.0
        dim1 = round(min(35.0, max(0.0, claim_support)), 2)

        # 2. Source Reliability (Max 20)
        dim2 = round(min(20.0, (getattr(suff, "integrity_provenance_score", 20.0) / 25.0) * 20.0), 2)

        # 3. Contradiction Handling (Max 15)
        contra_pts = 15.0
        if getattr(suff, "contradictions_detected", None):
            contra_pts -= 10.0
        if getattr(claim_res, "has_contradictions", False) or getattr(claim_res, "contradicted_claims", 0) > 0:
            contra_pts -= 10.0
        dim3 = round(max(0.0, min(15.0, contra_pts)), 2)

        # 4. Independent Corroboration (Max 15)
        dim4 = round(min(15.0, (getattr(suff, "consistency_corroboration_score", 15.0) / 20.0) * 15.0), 2)

        # 5. Historical Empirical Validation (Max 15)
        acc_pct = (historical_accuracy * 100.0) if (historical_accuracy is not None and historical_accuracy <= 1.0) else historical_accuracy
        acc_ratio = (acc_pct / 100.0) if acc_pct is not None else 0.90
        calibrated = (
            bool(is_calibrated)
            if is_calibrated is not None
            else bool(historical_sample_size >= 30 and acc_pct is not None and acc_pct >= 70.0)
        )

        if calibrated:
            dim5 = round(acc_ratio * 15.0, 2)
            hist_status = "CALIBRATED"
        elif historical_sample_size >= 5:
            dim5 = round(min(10.0, acc_ratio * 10.0), 2)
            hist_status = "PARTIALLY_VALIDATED"
        else:
            dim5 = 5.0
            hist_status = "UNCALIBRATED"

        raw_total = round(dim1 + dim2 + dim3 + dim4 + dim5, 2)
        ordinal = cls.score_to_ordinal(raw_total, is_calibrated=calibrated, sample_count=historical_sample_size)
        has_contradictions = bool(
            (suff and (getattr(suff, "contradictions_detected", None) or getattr(suff, "evidence_status", None) == EvidenceStatus.CONFLICTING))
            or (claim_res and (getattr(claim_res, "has_contradictions", False) or getattr(claim_res, "contradicted_claims", 0) > 0))
        )
        zero_grounded_decisive = bool(
            str(verdict).upper().strip() in ("TRUE_POSITIVE", "FALSE_POSITIVE")
            and (
                not claim_res
                or getattr(claim_res, "total_claims", 0) == 0
                or getattr(claim_res, "grounded_claims", 0) == 0
                or getattr(claim_res, "has_unsupported_assertions", False)
            )
        )
        if (suff and getattr(suff, "mandatory_fields_missing", None)) or has_contradictions or zero_grounded_decisive:
            ordinal = min(3, ordinal)

        breakdown = TrustScoreDimensionBreakdown(
            direct_claim_support=dim1,
            source_reliability=dim2,
            contradiction_handling=dim3,
            independent_corroboration=dim4,
            historical_validation_support=dim5,
            total_raw_score=raw_total,
        )

        eff_v = UserVisibleVerdict(verdict) if verdict in [v.value for v in UserVisibleVerdict] else UserVisibleVerdict.REQUIRES_ANALYST_ATTENTION

        return VerdictTrustAssessmentResult(
            incident_id="INC-COMPUTED",
            rule_id=rule_id,
            archetype=getattr(suff, "archetype", "UNKNOWN"),
            suggested_verdict=verdict,
            effective_verdict=eff_v,
            trust_score=ordinal,
            trust_status="CALCULATED",
            calculation_version=cls.CALCULATION_VERSION,
            raw_trust_score=raw_total,
            evidence_sufficiency_score=getattr(suff, "overall_sufficiency_score", 80.0),
            evidence_status=getattr(suff, "evidence_status", EvidenceStatus.SUFFICIENT),
            score_dimensions=breakdown,
            supporting_evidence=[f"{c.claim_text} ({c.grounding_status})" for c in getattr(claim_res, "claims", []) if c.is_grounded],
            contradictory_evidence=getattr(suff, "contradictions_detected", []),
            missing_evidence=getattr(suff, "mandatory_fields_missing", []),
            confidence_limitations=[],
            historical_validation_status=hist_status,
            is_calibrated=calibrated,
            calibrated_probability=None if not calibrated else round(raw_total / 100.0, 4),
            human_readable_explanation=f"Direct computation for {rule_id}. Trust Score: {ordinal}/10.",
            model_identifier="direct-evaluator",
            evaluated_at=utc_now(),
            evidence_sufficiency=suff,
            claim_verification=claim_res,
        )

    @classmethod
    def cap_uncalibrated_trust_score(
        cls,
        trust_score: Optional[int],
        is_calibrated: bool = False,
        historical_sample_count: Optional[int] = None,
    ) -> Tuple[Optional[int], Optional[int], bool, Optional[str]]:
        """
        Normalizes historical or stored trust scores against current uncalibrated cap (<= 6/10)
        while preserving original recorded score as provenance.
        Returns: (effective_trust_score, historical_trust_score, cap_applied, cap_reason).
        """
        if trust_score is None:
            return None, None, False, None
        raw_val = int(trust_score)
        uncalibrated = (not bool(is_calibrated)) or (
            historical_sample_count is not None and int(historical_sample_count) < 30
        )
        if uncalibrated and raw_val > 6:
            return (
                6,
                raw_val,
                True,
                f"Uncalibrated ordinal trust capped at 6/10 under current policy (historical stored value: {raw_val}/10).",
            )
        return raw_val, None, False, None

    @classmethod
    def normalize_ai_verdict_dict(cls, ai_verdict: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """
        Returns a shallow-safe normalized copy of an Incident.ai_verdict payload without mutating
        the underlying DB record, preventing misleading >6/10 display on uncalibrated records.
        """
        if not isinstance(ai_verdict, dict):
            return ai_verdict
        out = dict(ai_verdict)
        t_score = out.get("trust_score")
        if t_score is not None:
            is_cal = bool(out.get("is_calibrated", False))
            hist_n = out.get("historical_sample_count")
            eff, hist_orig, capped, reason = cls.cap_uncalibrated_trust_score(
                trust_score=int(t_score),
                is_calibrated=is_cal,
                historical_sample_count=int(hist_n) if hist_n is not None else None,
            )
            if capped:
                out.setdefault("historical_trust_score", hist_orig)
                out["trust_score"] = eff
                out["trust_cap_applied"] = True
                out["trust_cap_reason"] = reason
            else:
                out.setdefault("trust_cap_applied", False)
        return out

    calculate_trust_score = compute_trust_score
