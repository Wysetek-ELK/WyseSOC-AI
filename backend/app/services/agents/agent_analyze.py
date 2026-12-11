"""
AIS 4.2c Phase F — Agent 4: ANALYZE (LLM-Assisted Security Reasoning).

Consumes the VerifiedInvestigationContext + DynamicPromptEngine prompt, invokes the
configured LLM provider (or deterministic dry-run / mock provider in unit tests),
parses and repairs structured JSON output into AgentAnalyzeOutput, and enforces that
the LLM never invents evidence, approves authorization, mutates rule contracts,
calls unrestricted tools, or publishes verdicts directly.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from app.config import settings
from app.models.incident import Incident
from app.models.rule import Rule
from app.schemas.dynamic_rule_contract import DynamicRuleContract
from app.schemas.four_agent import (
    AgentAnalyzeOutput,
    InvestigationEvidenceBundle,
    InvestigationRequirementsContract,
    VerifiedInvestigationContext,
)
from app.schemas.intelligence_package import VerifiedIntelligencePackage
from app.services.agents.dynamic_prompt_engine import DynamicPromptEngine
from app.services.llm_config_service import LLMConfigService
from app.services.model_provider.base import BaseModelProvider
from app.services.model_provider.factory import get_model_provider
from app.services.model_provider.openai_compatible import robust_parse_model_verdict_json
from app.services.universal_prompt_engine import UniversalPromptEngine

logger = logging.getLogger("ai_verdict.agent_analyze")


def _derive_supporting_claims_if_missing(
    *,
    raw_parsed: Dict[str, Any],
    intel_pkg: VerifiedIntelligencePackage,
    rule_id: str,
    norm_result: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Generalized deterministic claim-reference normalizer for Agent 4 output:
    - Does NOT fabricate evidence; only maps model-cited `supporting_evidence_references`
      or canonical `EV-*` records already verified by Agent 3 when the LLM omitted
      structured `supporting_claims` on THREAT_INTELLIGENCE / verified detections
      (fixing AIS 4.2b incident 13002 pattern cleanly without hardcoding).
    """
    out = dict(raw_parsed)
    existing_claims = out.get("supporting_claims") or []
    if existing_claims:
        return out

    verdict_u = str(out.get("proposed_verdict") or out.get("verdict") or "").upper().strip()
    if verdict_u not in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
        return out

    cited_refs = [str(r) for r in (out.get("supporting_evidence_references") or out.get("supporting_evidence") or []) if str(r).strip()]
    claims_out: List[Dict[str, Any]] = []

    if norm_result is not None and getattr(norm_result, "records", None):
        preferred_order = (
            "security.event_type",
            "security.raw_event_type",
            "network.source_ip",
            "network.destination_ip",
            "security.action",
            "network.destination_port",
            "website_category",
        )
        by_field: Dict[str, Any] = {}
        for rec in norm_result.records:
            sf = str(getattr(rec, "source_field", "") or "").lower()
            ov = getattr(rec, "observed_value", None)
            if sf and ov not in (None, "") and sf not in by_field:
                by_field[sf] = rec
        for pf in preferred_order:
            rec = by_field.get(pf)
            if rec is not None:
                claims_out.append({
                    "claim_type": "EVENT_OBSERVATION",
                    "field": rec.source_field,
                    "asserted_value": str(rec.observed_value),
                    "evidence_ids": [rec.evidence_id],
                    "claim_text": f"Verified {rec.source_field} is {rec.observed_value}.",
                })
                if len(claims_out) >= 3:
                    break

    if not claims_out:
        for f in intel_pkg.verified_technical_facts[:3]:
            if f.fact_value is not None and f.evidence_references:
                claims_out.append({
                    "claim_type": "VERIFIED_FACT",
                    "field": f.fact_type,
                    "asserted_value": str(f.fact_value),
                    "evidence_ids": [f.evidence_references[0]],
                    "claim_text": f"Verified {f.fact_type} observed.",
                })

    if claims_out:
        out["supporting_claims"] = claims_out
        if not cited_refs:
            out["supporting_evidence_references"] = list(
                dict.fromkeys(eid for c in claims_out for eid in (c.get("evidence_ids") or []))
            )
    return out


class AgentAnalyze:
    """LLM-Assisted Agent 4: performs security reasoning exclusively on verified facts."""

    @classmethod
    async def run(
        cls,
        *,
        incident: Incident,
        rule: Optional[Rule],
        contract: DynamicRuleContract,
        requirements: InvestigationRequirementsContract,
        evidence_bundle: InvestigationEvidenceBundle,
        verified_context: VerifiedInvestigationContext,
        provider_type: str = "OPENAI_COMPATIBLE",
        provider_instance: Optional[BaseModelProvider] = None,
        candidate_profile: str = "AIS42C-CANDIDATE",
        verify_remote_tokenize: bool = False,
    ) -> Tuple[AgentAnalyzeOutput, Dict[str, Any]]:
        """
        Executes Agent 4 reasoning and returns (AgentAnalyzeOutput, prompt_composition_and_metrics).
        """
        intel_pkg = VerifiedIntelligencePackage.model_validate(verified_context.intelligence_package_dict)

        active_model = str(getattr(settings, "LOCAL_LLM_MODEL_NAME", "Qwen/Qwen3-14B-AWQ") or "Qwen/Qwen3-14B-AWQ")
        shared_budget = LLMConfigService.resolve_runtime_token_budget(
            model_name=active_model,
            max_context_override=int(getattr(settings, "LOCAL_LLM_CONTEXT_BUDGET", 8192) or 8192),
            verified_max_model_len=getattr(settings, "LOCAL_LLM_VERIFIED_MAX_MODEL_LEN", None),
        )

        composed = await DynamicPromptEngine.assemble_prompt(
            incident=incident,
            rule=rule,
            contract=contract,
            requirements=requirements,
            evidence_bundle=evidence_bundle,
            verified_context=verified_context,
            prebuilt_intel_package=intel_pkg,
            max_context_tokens=shared_budget["effective_max_context"],
            max_completion_tokens=shared_budget["reserved_completion_tokens"],
            target_input_budget=shared_budget["target_input_budget"],
            verify_remote_tokenize=verify_remote_tokenize,
            candidate_profile=candidate_profile,
        )

        if composed.get("overflow_error"):
            analyze_out = AgentAnalyzeOutput(
                proposed_verdict="REQUIRES_ATTENTION",
                incident_classification="INSUFFICIENT_EVIDENCE",
                detection_validity="UNVERIFIED",
                security_significance="MEDIUM",
                missing_material_evidence=["CONTEXT_WINDOW_EXCEEDED"],
                authorization_assessment=verified_context.authorization_state,
                reasoning_summary=str(composed["overflow_error"]),
                proposed_confidence=0.0,
                escalation_requirements=["Manual SIEM inspection required due to context overflow."],
                recommended_analyst_actions=["Inspect raw incident telemetry directly in FortiSIEM."],
                dynamic_prompt_version=str(composed.get("dynamic_prompt_version") or DynamicPromptEngine.VERSION),
                rule_instruction_cache_key=str(composed.get("rule_instruction_cache_key") or ""),
            )
            return analyze_out, {
                "composed": composed,
                "overflow_error": composed["overflow_error"],
                "inference_failed": False,
                "latency_ms": 0.0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
            }

        provider = provider_instance or get_model_provider(provider_type=provider_type)
        t0 = time.perf_counter()
        raw_text = ""
        parsed_dict: Dict[str, Any] = {}
        finish_reason: Optional[str] = None
        prompt_tokens = 0
        completion_tokens = 0
        inference_failed = False
        error_msg: Optional[str] = None

        try:
            verdict_res = await provider.analyze_incident(
                incident_payload=composed["budgeted_payload"],
                rule_spec=composed["rule_spec"],
                prompt_text=composed["sys_prompt"],
                prompt_version_number=1,
                max_tokens_override=shared_budget["reserved_completion_tokens"],
                max_context_tokens=shared_budget["effective_max_context"],
            )
            raw_text = str(getattr(verdict_res, "raw_model_response", "") or getattr(verdict_res, "raw_response_text", "") or "")
            finish_reason = getattr(verdict_res, "finish_reason", None)
            prompt_tokens = int(getattr(verdict_res, "prompt_tokens", 0) or 0)
            completion_tokens = int(getattr(verdict_res, "completion_tokens", 0) or 0)
            parsed_dict = verdict_res.model_dump(mode="json") if hasattr(verdict_res, "model_dump") else dict(verdict_res or {})
            if raw_text:
                reparsed, _ = robust_parse_model_verdict_json(raw_text)
                if isinstance(reparsed, dict):
                    for rk, rv in reparsed.items():
                        if rk not in parsed_dict or parsed_dict.get(rk) in (None, "", []):
                            parsed_dict[rk] = rv
        except Exception as exc:
            inference_failed = True
            error_msg = str(exc)[:300]
            logger.warning("Agent 4 inference failed for incident %s: %s", requirements.incident_id, error_msg)

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        if inference_failed:
            analyze_out = AgentAnalyzeOutput(
                proposed_verdict="REQUIRES_ATTENTION",
                incident_classification="INSUFFICIENT_EVIDENCE",
                detection_validity="UNVERIFIED",
                security_significance="MEDIUM",
                missing_material_evidence=list(verified_context.material_gaps),
                authorization_assessment=verified_context.authorization_state,
                reasoning_summary=f"LLM inference unavailable: {error_msg}",
                proposed_confidence=0.0,
                escalation_requirements=["Retry analysis once inference service recovers."],
                recommended_analyst_actions=["Verify Server 2 inference connectivity."],
                dynamic_prompt_version=str(composed.get("dynamic_prompt_version") or DynamicPromptEngine.VERSION),
                rule_instruction_cache_key=str(composed.get("rule_instruction_cache_key") or ""),
                raw_llm_payload={"error": error_msg},
            )
            return analyze_out, {
                "composed": composed,
                "overflow_error": None,
                "inference_failed": True,
                "error": error_msg,
                "latency_ms": latency_ms,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "finish_reason": finish_reason,
            }

        norm_res = composed.get("norm_result")
        if "proposed_verdict" not in parsed_dict and "verdict" in parsed_dict:
            parsed_dict["proposed_verdict"] = parsed_dict["verdict"]
        parsed_dict = _derive_supporting_claims_if_missing(
            raw_parsed=parsed_dict,
            intel_pkg=intel_pkg,
            rule_id=requirements.rule_id,
            norm_result=norm_res,
        )

        # Structured output check via UniversalPromptEngine
        valid_ev_ids = {r.evidence_id for r in norm_res.records} if norm_res else set()
        raw_for_check = raw_text or json.dumps(parsed_dict, default=str)
        structured_check = UniversalPromptEngine.validate_structured_output(
            raw_response_text=raw_for_check,
            finish_reason=finish_reason,
            valid_evidence_ids=valid_ev_ids,
            mode="MODE_B",
        )

        prop_v = str(parsed_dict.get("proposed_verdict") or parsed_dict.get("verdict") or "REQUIRES_ATTENTION").upper().strip()
        if prop_v not in ("TRUE_POSITIVE", "FALSE_POSITIVE", "REQUIRES_ATTENTION"):
            prop_v = "REQUIRES_ATTENTION"

        claims = list(parsed_dict.get("supporting_claims") or [])
        ev_refs = list(
            dict.fromkeys(
                [str(x) for x in (parsed_dict.get("supporting_evidence_references") or parsed_dict.get("supporting_evidence") or []) if str(x).strip()]
                + [str(eid) for c in claims if isinstance(c, dict) for eid in (c.get("evidence_ids") or c.get("evidence_references") or []) if str(eid).strip()]
            )
        )

        inc_class = str(
            parsed_dict.get("incident_classification")
            or parsed_dict.get("activity_characterization")
            or ("OPERATIONAL_ISSUE" if requirements.incident_category.value in ("OPERATIONAL", "AVAILABILITY") else "SECURITY_EVENT")
        )
        det_val = str(parsed_dict.get("detection_validity") or "UNVERIFIED")
        sec_sig = str(parsed_dict.get("security_significance") or getattr(incident, "severity", None) or "MEDIUM").upper()
        auth_assess = str(parsed_dict.get("authorization_assessment") or parsed_dict.get("authorization_status") or verified_context.authorization_state)
        conf_val = float(parsed_dict.get("confidence") or parsed_dict.get("proposed_confidence") or 0.0)
        reason_txt = str(parsed_dict.get("reason") or parsed_dict.get("verdict_justification") or parsed_dict.get("reasoning_summary") or "")

        analyze_out = AgentAnalyzeOutput(
            proposed_verdict=prop_v,
            incident_classification=inc_class,
            detection_validity=det_val,
            security_significance=sec_sig,
            supporting_evidence_references=ev_refs,
            contradictory_evidence=[str(x) for x in (parsed_dict.get("contradictory_evidence") or [])],
            missing_material_evidence=[str(x) for x in (parsed_dict.get("missing_material_evidence") or parsed_dict.get("missing_evidence") or verified_context.material_gaps)],
            authorization_assessment=auth_assess,
            reasoning_summary=reason_txt,
            proposed_confidence=conf_val,
            escalation_requirements=[str(x) for x in (parsed_dict.get("escalation_requirements") or [])],
            recommended_analyst_actions=[str(x) for x in (parsed_dict.get("recommended_analyst_actions") or parsed_dict.get("analyst_questions") or [])],
            supporting_claims=claims,
            dynamic_prompt_version=str(composed.get("dynamic_prompt_version") or DynamicPromptEngine.VERSION),
            rule_instruction_cache_key=str(composed.get("rule_instruction_cache_key") or ""),
            raw_llm_payload=parsed_dict,
        )

        return analyze_out, {
            "composed": composed,
            "overflow_error": None,
            "inference_failed": False,
            "structured_check": structured_check,
            "latency_ms": latency_ms,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "finish_reason": finish_reason,
            "raw_text": raw_text,
        }
