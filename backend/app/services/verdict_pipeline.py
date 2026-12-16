"""
Unified Verdict Execution Pipeline shared between Live VerdictTriageAgent and
Historical PolicySimulationService to enforce identical safeguards:
  - Allowlisted & sanitized model inputs (zero ground-truth leakage)
  - Canonical Evidence Normalization & RuleIntelligenceSnapshot-backed Contracts
  - Evidence Preflight Validation
  - Unified 9-Section Policy Compilation
  - Rule-Scoped Verified Semantic RAG (temporal & self-exclusion safe)
  - Evidence-Preserving Token Budgeting
  - GPU-managed OPENAI_COMPATIBLE or explicit SIMULATED model invocation
  - Claim Extraction/Grounding + Independent Verdict Validation + Trustworthiness Scoring
  - Runtime Policy Governance (structural vs empirical vs autonomous authorization)
"""

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple
from datetime import datetime, timezone
import logging
import re
import uuid
import json

logger = logging.getLogger("ai_verdict.verdict_pipeline")

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.incident import Incident
from app.models.prompt import PromptVersion
from app.models.rule import Rule
from app.schemas.compiled_policy import CompilationExecutionMode
from app.schemas.canonical_evidence import CanonicalEvidenceRecord
from app.schemas.verdict_intelligence import UserVisibleVerdict
from app.services.evidence_contract_service import EvidenceContractService
from app.services.evidence_normalization_service import EvidenceNormalizationService
from app.services.evidence_preflight_validator import EvidencePreflightValidator
from app.services.historical_ground_truth_validator import HistoricalGroundTruthValidator
from app.services.independent_verdict_validator import IndependentVerdictValidator
from app.services.model_claim_extractor import ModelClaimExtractor
from app.services.model_payload_allowlist import build_model_facing_payload
from app.services.model_provider.base import StructuredModelVerdict
from app.services.model_provider.factory import get_model_provider
from app.services.policy_compiler_service import PolicyCompilerService
from app.services.policy_governance import (
    PolicyRuntimeCertification,
    assess_policy_runtime_certification,
    get_rule_semantics_and_contract,
)
from app.services.provenance import classify_execution_provenance
from app.services.llm_config_service import LLMConfigService
from app.services.token_budget_service import TokenBudgetService
from app.services.verified_semantic_retrieval_service import VerifiedSemanticRetrievalService
from app.services.verdict_trustworthiness_engine import VerdictTrustworthinessEngine
from app.utils.datetime_utils import utc_now


class PipelineLLMUnavailableError(Exception):
    """Raised when the configured OPENAI_COMPATIBLE endpoint is offline or unreachable."""


@dataclass
class VerdictPipelineResult:
    """Complete output of the shared verdict evaluation & validation pipeline."""

    verdict_data: Dict[str, Any]
    early_exit: bool = False
    early_exit_kind: Optional[str] = None
    verdict_obj: Optional[Any] = None
    trust_res: Optional[Any] = None
    val_res: Optional[Any] = None
    claim_grounding: Optional[Any] = None
    norm_result: Optional[Any] = None
    contract: Optional[Any] = None
    compiled_policy: Optional[Any] = None
    certification: Optional[PolicyRuntimeCertification] = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    token_usage_source: str = "UNAVAILABLE"
    provider_type_used: str = "SIMULATED"
    verdict_prov: Dict[str, Any] = field(default_factory=dict)
    is_abstained: bool = False
    effective_verdict: str = "REQUIRES_ATTENTION"
    proposed_verdict: str = "REQUIRES_ATTENTION"
    trust_score: int = 0
    raw_trust_score: int = 0
    evidence_status: str = "INSUFFICIENT"
    escalation_reason: Optional[str] = None
    evidence_trace: Dict[str, Any] = field(default_factory=dict)
    prompt_capture_id: Optional[str] = None
    prompt_execution_id: Optional[str] = None
    prompt_sha256: Optional[str] = None
    prompt_integrity_status: str = "UNVERIFIED"
    finish_reason: Optional[str] = None
    requested_max_tokens: Optional[int] = None


def build_sanitized_model_payload(
    incident: Incident,
    rule: Optional[Rule],
) -> Tuple[Any, Dict[str, Any]]:
    """Normalize incident telemetry and construct a leakage-sanitized model payload."""
    raw_events = getattr(incident, "events", None) or incident.__dict__.get("events") or []
    if not raw_events and hasattr(incident, "raw_payload") and isinstance(incident.raw_payload, dict):
        raw_p = incident.raw_payload
        raw_list = raw_p.get("rawEvents") or raw_p.get("events") or []
        if raw_list:
            from app.services.empirical_benchmark_harness import EventAdapter
            raw_events = [EventAdapter(e, i) if isinstance(e, dict) else e for i, e in enumerate(raw_list)]
    norm_result = EvidenceNormalizationService.normalize_incident_evidence(
        incident=incident,
        events=raw_events,
    )
    payload_dict = build_model_facing_payload(
        incident=incident,
        rule=rule,
        events=raw_events,
    )
    payload_dict = HistoricalGroundTruthValidator.sanitize_incident_for_inference(payload_dict)
    payload_dict["canonical_evidence"] = [r.model_dump() for r in norm_result.records]
    return norm_result, payload_dict


def _governance_fields(
    certification: Optional[PolicyRuntimeCertification],
    final_verdict: Optional[str] = None,
    is_decisive: bool = False,
) -> Dict[str, Any]:
    if not certification:
        return {
            "policy_governance_mode": "ADVISORY_ANALYST_REVIEW_REQUIRED",
            "structural_approval_eligible": False,
            "empirical_validation_eligible": False,
            "autonomous_operation_eligible": False,
            "autonomous_action_blocked": True,
            "auto_incident_closure_allowed": False,
            "external_writeback_allowed": False,
            "requires_human_review": True,
            "empirical_validation_status": "NOT_EVALUATED",
            "active_policy_digest": None,
            "governance_reasons": ["NO_CERTIFICATION_CONTEXT"],
        }

    # Autonomous incident closure is ONLY permitted when all conditions hold:
    # 1. The policy certification explicitly grants autonomous operation eligibility.
    # 2. The final verdict is decisive (not abstained / not forced to REQUIRES_ATTENTION).
    # 3. The final verdict is an independently validated FALSE_POSITIVE.
    auto_closure_allowed = bool(
        certification.autonomous_operation_eligible
        and is_decisive
        and final_verdict == "FALSE_POSITIVE"
    )

    return {
        "policy_governance_mode": certification.policy_governance_mode,
        "structural_approval_eligible": certification.structural_approval_eligible,
        "empirical_validation_eligible": certification.empirical_validation_eligible,
        "autonomous_operation_eligible": certification.autonomous_operation_eligible,
        "autonomous_action_blocked": not certification.autonomous_operation_eligible,
        "auto_incident_closure_allowed": auto_closure_allowed,
        "external_writeback_allowed": bool(certification.autonomous_operation_eligible and is_decisive),
        "requires_human_review": bool(
            not certification.autonomous_operation_eligible
            or not is_decisive
            or final_verdict == "REQUIRES_ATTENTION"
        ),
        "empirical_validation_status": certification.empirical_validation_status,
        "active_policy_digest": certification.active_policy_digest,
        "governance_reasons": list(certification.blocking_reasons),
    }


async def _invoke_provider_with_guards(
    *,
    chosen_provider_type: str,
    payload_dict: Dict[str, Any],
    rule_spec: Dict[str, Any],
    prompt_text: str,
    prompt_ver_num: int,
    allow_mock_fallback: bool,
    provider_factory: Callable[..., Any],
    set_llm_online: Optional[Callable[[bool], None]] = None,
    simulated_output_fn: Optional[Callable[..., Dict[str, Any]]] = None,
    contract: Optional[Any] = None,
    prompt_version: Optional[PromptVersion] = None,
    db: Optional[AsyncSession] = None,
    execution_id: Optional[str] = None,
    incident_id: Optional[str] = None,
    rag_precedents: Optional[List[Dict[str, Any]]] = None,
    policy_source: str = "DATABASE",
    max_tokens_override: Optional[int] = None,
) -> Tuple[Any, str]:
    """Invoke OPENAI_COMPATIBLE (with GPU slot protection) or SIMULATED provider safely with provider-boundary prompt capture."""
    ptype = str(chosen_provider_type or "SIMULATED").upper().strip()

    active_capture = None

    async def _make_pre_cb(attempt_num: int, prov_type: str, p_source: str):
        async def _cb(payload: Dict[str, Any], compiled_system_prompt: str, user_message: str, generation_settings: Dict[str, Any]):
            nonlocal active_capture
            if not db or not execution_id or not incident_id:
                return None
            from app.services.actual_prompt_capture_service import ActualPromptCaptureService
            try:
                ev_reqs = contract.model_dump() if hasattr(contract, "model_dump") else (contract.dict() if hasattr(contract, "dict") else {})
            except Exception:
                ev_reqs = {}
            active_capture = await ActualPromptCaptureService.record_dispatch(
                db=db,
                execution_id=execution_id,
                incident_id=incident_id,
                rule_id=str(rule_spec.get("id") or rule_spec.get("rule_id") or "UNKNOWN_RULE"),
                rule_name=str(rule_spec.get("name") or "Unknown Rule"),
                policy_version_id=getattr(prompt_version, "id", None),
                policy_version_number=prompt_ver_num,
                policy_status=getattr(prompt_version, "status", "UNCONFIGURED"),
                policy_source=p_source,
                attempt_number=attempt_num,
                model_name=str(generation_settings.get("model") or prov_type),
                provider_type=prov_type,
                generation_settings=generation_settings,
                compiled_system_prompt=compiled_system_prompt,
                user_message=user_message,
                rag_precedents=rag_precedents or [],
                evidence_requirements=ev_reqs,
                verdict_schema=PolicyCompilerService.MODEL_RESPONSE_SCHEMA,
                raw_request_payload=payload,
                policy_snapshot_hash=getattr(prompt_version, "compiled_digest", None),
                is_simulated=(prov_type == "SIMULATED"),
            )
            return active_capture
        return _cb

    async def _post_cb(capture_meta, status: str, **kw):
        if not db or not capture_meta:
            return
        from app.services.actual_prompt_capture_service import ActualPromptCaptureService
        if status == "COMPLETED":
            await ActualPromptCaptureService.record_completed(
                db=db,
                capture_id=capture_meta.id,
                response_raw=kw.get("response_raw"),
                response_verdict=kw.get("response_verdict"),
                response_confidence=kw.get("response_confidence"),
                prompt_tokens=kw.get("prompt_tokens"),
                completion_tokens=kw.get("completion_tokens"),
                total_tokens=kw.get("total_tokens"),
                latency_ms=kw.get("latency_ms"),
            )
        else:
            await ActualPromptCaptureService.record_failed(
                db=db,
                capture_id=capture_meta.id,
                error_message=kw.get("error_message", "Inference error"),
                latency_ms=kw.get("latency_ms"),
            )

    if ptype == "SIMULATED":
        if simulated_output_fn is not None:
            raw = simulated_output_fn(payload_dict, contract, prompt_version)
            compact_json = json.dumps({"incident": payload_dict, "rule": rule_spec}, separators=(",", ":"))
            user_content = f"<UNTRUSTED_INCIDENT_DATA>\n{compact_json}\n</UNTRUSTED_INCIDENT_DATA>"
            sim_payload = {
                "model": "simulated-v2.2-policy-aware",
                "messages": [
                    {"role": "system", "content": prompt_text},
                    {"role": "user", "content": user_content},
                ],
                "max_tokens": 1024,
                "temperature": 0.0,
            }
            pre_cb = await _make_pre_cb(1, "SIMULATED", policy_source)
            cap_meta = await pre_cb(sim_payload, prompt_text, user_content, {"model": "simulated-v2.2-policy-aware", "endpoint": "SIMULATED_FN"})
            p_tok = int(raw.get("prompt_tokens") or max(50, len(prompt_text) // 4))
            c_tok = int(raw.get("completion_tokens") or max(20, len(str(raw.get("reason", ""))) // 4))
            t_tok = int(raw.get("total_tokens") or (p_tok + c_tok))
            lat_ms = int(raw.get("latency_ms") or 5)
            if cap_meta:
                await _post_cb(
                    cap_meta,
                    "COMPLETED",
                    response_raw=json.dumps(raw),
                    response_verdict=str(raw.get("verdict") or "REQUIRES_ATTENTION"),
                    response_confidence=float(raw.get("confidence") or 50.0),
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    total_tokens=t_tok,
                    latency_ms=lat_ms,
                )
            verdict_obj = StructuredModelVerdict(
                incident_id=str(payload_dict.get("incident_id") or "INC-SIM"),
                rule_id=str(rule_spec.get("rule_id") or rule_spec.get("id") or "RULE-SIM"),
                verdict=str(raw.get("verdict") or "REQUIRES_ATTENTION"),
                confidence=float(raw.get("confidence") or 50.0),
                reason=str(raw.get("reason") or ""),
                supporting_evidence=list(raw.get("supporting_evidence") or []),
                supporting_claims=list(raw.get("claims") or raw.get("supporting_claims") or []),
                contradictory_evidence=list(raw.get("contradictory_evidence") or []),
                missing_evidence=list(raw.get("missing_evidence") or []),
                analyst_questions=list(raw.get("analyst_questions") or []),
                model_identifier=str(raw.get("model_identifier") or "simulated-v2.2-policy-aware"),
                prompt_version_number=int(prompt_ver_num or 1),
                is_simulated=True,
                validation_status="SIMULATED",
                latency_ms=lat_ms,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                total_tokens=t_tok,
                prompt_capture_id=getattr(cap_meta, "id", None) if cap_meta else None,
                prompt_request_sha256=getattr(cap_meta, "request_sha256", None) if cap_meta else None,
                prompt_integrity_status="VERIFIED",
                outbound_payload=sim_payload,
            )
            return verdict_obj, "SIMULATED"

        provider = provider_factory("SIMULATED")
        pre_cb = await _make_pre_cb(1, "SIMULATED", policy_source)
        verdict_obj = await provider.analyze_incident(
            incident_payload=payload_dict,
            rule_spec=rule_spec,
            prompt_text=prompt_text,
            prompt_version_number=prompt_ver_num,
            capture_callback=pre_cb,
            post_capture_callback=_post_cb,
        )
        return verdict_obj, "SIMULATED"

    provider = provider_factory(ptype)
    use_gpu_manager = ptype == "OPENAI_COMPATIBLE"
    if use_gpu_manager:
        from app.services.gpu_manager import gpu_workload_manager, CircuitBreakerOpenException

        try:
            await gpu_workload_manager.acquire_inference_slot()
        except CircuitBreakerOpenException as cb_exc:
            if not allow_mock_fallback:
                raise PipelineLLMUnavailableError(str(cb_exc)) from cb_exc
            sim_provider = provider_factory("SIMULATED")
            pre_cb_gpu_fallback = await _make_pre_cb(2, "SIMULATED", "CIRCUIT_BREAKER_FALLBACK")
            verdict_obj = await sim_provider.analyze_incident(
                incident_payload=payload_dict,
                rule_spec=rule_spec,
                prompt_text=prompt_text,
                prompt_version_number=prompt_ver_num,
                capture_callback=pre_cb_gpu_fallback,
                post_capture_callback=_post_cb,
            )
            return verdict_obj, "SIMULATED"

    try:
        pre_cb_1 = await _make_pre_cb(1, "OPENAI_COMPATIBLE", policy_source)
        verdict_obj = await provider.analyze_incident(
            incident_payload=payload_dict,
            rule_spec=rule_spec,
            prompt_text=prompt_text,
            prompt_version_number=prompt_ver_num,
            capture_callback=pre_cb_1,
            post_capture_callback=_post_cb,
            max_tokens_override=max_tokens_override,
        )
        raw_status = str(getattr(verdict_obj, "validation_status", "") or "").upper().strip()
        is_connection_error = raw_status in ("CONNECTION_ERROR", "HTTP_ERROR")
        if use_gpu_manager:
            await gpu_workload_manager.release_inference_slot(
                success=not is_connection_error,
                error_message=getattr(verdict_obj, "reason", "connection failure")
                if is_connection_error
                else None,
            )
            use_gpu_manager = False

        if is_connection_error:
            if set_llm_online:
                set_llm_online(False)
            if allow_mock_fallback:
                sim_provider = provider_factory("SIMULATED")
                pre_cb_2 = await _make_pre_cb(2, "SIMULATED", "FALLBACK")
                verdict_obj = await sim_provider.analyze_incident(
                    incident_payload=payload_dict,
                    rule_spec=rule_spec,
                    prompt_text=prompt_text,
                    prompt_version_number=prompt_ver_num,
                    capture_callback=pre_cb_2,
                    post_capture_callback=_post_cb,
                )
                return verdict_obj, "SIMULATED"
            raise PipelineLLMUnavailableError(
                f"Local LLM connection error: {getattr(verdict_obj, 'reason', 'connection failed')}"
            )

        if set_llm_online:
            set_llm_online(True)
        return verdict_obj, ptype
    except Exception as exc:
        if use_gpu_manager:
            await gpu_workload_manager.release_inference_slot(
                success=False, error_message=str(exc)
            )
        if set_llm_online:
            set_llm_online(False)
        if allow_mock_fallback and not isinstance(exc, PipelineLLMUnavailableError):
            sim_provider = provider_factory("SIMULATED")
            pre_cb_2 = await _make_pre_cb(2, "SIMULATED", "FALLBACK")
            verdict_obj = await sim_provider.analyze_incident(
                incident_payload=payload_dict,
                rule_spec=rule_spec,
                prompt_text=prompt_text,
                prompt_version_number=prompt_ver_num,
                capture_callback=pre_cb_2,
                post_capture_callback=_post_cb,
            )
            return verdict_obj, "SIMULATED"
        if isinstance(exc, PipelineLLMUnavailableError):
            raise
        raise PipelineLLMUnavailableError(f"Local LLM inference failed: {exc}") from exc


async def run_shared_verdict_pipeline(
    *,
    db: AsyncSession,
    incident: Incident,
    rule: Optional[Rule],
    prompt_version: Optional[PromptVersion],
    active_approved_version: Optional[PromptVersion],
    model_provider_type: Optional[str] = None,
    allow_simulated_fallback: bool = False,
    is_simulation: bool = False,
    is_prod: bool = False,
    execution_context: str = "ANALYST_ASSISTED",
    require_autonomous_certification: bool = False,
    username: str = "system",
    pilot_context: Optional[Dict[str, Any]] = None,
    historical_stats: Optional[Dict[str, Any]] = None,
    prev_attempts: int = 0,
    check_llm_available: Optional[Callable[[], Any]] = None,
    set_llm_online: Optional[Callable[[bool], None]] = None,
    provider_factory: Optional[Callable[..., Any]] = None,
    simulated_output_fn: Optional[Callable[..., Dict[str, Any]]] = None,
    candidate_profile: Optional[str] = None,
    use_four_agent: Optional[bool] = None,
) -> VerdictPipelineResult:
    """
    Execute the complete AIS 2.1 / AIS 4.2c policy compilation, evidence validation, inference,
    claim grounding, and trustworthiness pipeline identically for Live Triage and Simulation.
    """
    from app.services.verdict_semantics_engine import resolve_candidate_profile_flags
    is_four_agent = (
        bool(use_four_agent)
        if use_four_agent is not None
        else resolve_candidate_profile_flags(candidate_profile)["is_four_agent"]
    )
    if is_four_agent and db is not None:
        from app.services.agents.orchestrator import FourAgentOrchestrator
        chosen_p = str(model_provider_type or ("SIMULATED" if is_simulation else "OPENAI_COMPATIBLE")).upper().strip()
        prov_inst = provider_factory() if provider_factory is not None else None
        wf_res = await FourAgentOrchestrator.execute(
            db,
            incident=incident,
            rule=rule,
            mode="MODE_C",
            candidate_profile=candidate_profile or "AIS42C-CANDIDATE",
            provider_type=chosen_p,
            provider_instance=prov_inst,
            allow_live_siem_query=False,
            verify_remote_tokenize=(chosen_p == "OPENAI_COMPATIBLE" and provider_factory is None),
            enforce_approved_contract=False,
            persist_trace=True,
        )
        analyze_out = wf_res.analyze_output
        eff_v = wf_res.final_verdict
        v_data = {
            "incident_id": incident.incident_id,
            "proposed_verdict": analyze_out.proposed_verdict if analyze_out else "REQUIRES_ATTENTION",
            "verdict": eff_v,
            "confidence": analyze_out.proposed_confidence if analyze_out else 0.0,
            "reason": analyze_out.reasoning_summary if analyze_out else (wf_res.error_summary or ""),
            "supporting_evidence": analyze_out.supporting_evidence_references if analyze_out else [],
            "missing_evidence": analyze_out.missing_material_evidence if analyze_out else [],
            "four_agent_trace_id": wf_res.trace_id,
            "four_agent_workflow_state": wf_res.workflow_state.value,
            "dynamic_prompt_version": analyze_out.dynamic_prompt_version if analyze_out else "",
            "publication_status": wf_res.publication_status,
            "operational_publication_enabled": wf_res.operational_publication_enabled,
            "governance_decision": wf_res.governance_decision,
            "validator_summary": wf_res.validator_summary,
        }
        return VerdictPipelineResult(
            verdict_data=v_data,
            early_exit=False,
            provider_type_used=chosen_p,
            is_abstained=(eff_v not in ("TRUE_POSITIVE", "FALSE_POSITIVE")),
            effective_verdict=eff_v,
            proposed_verdict=analyze_out.proposed_verdict if analyze_out else "REQUIRES_ATTENTION",
            evidence_status=(wf_res.verified_context.sufficiency_state if wf_res.verified_context else "INSUFFICIENT"),
            evidence_trace={
                "four_agent_trace_id": wf_res.trace_id,
                "workflow_state": wf_res.workflow_state.value,
                "stage_count": len(wf_res.stage_traces),
                "dynamic_prompt_version": analyze_out.dynamic_prompt_version if analyze_out else "",
            },
        )
    prov_factory = provider_factory or get_model_provider
    if db is not None:
        from sqlalchemy import inspect as sa_inspect
        try:
            state = sa_inspect(incident)
            if getattr(state, "persistent", False) and "events" in getattr(state, "unloaded", set()) and getattr(incident, "id", None) is not None:
                await db.refresh(incident, attribute_names=["events"])
        except Exception:
            pass
    norm_result, payload_dict = build_sanitized_model_payload(incident, rule)

    execution_id = str(uuid.uuid4())
    if is_simulation:
        policy_source = "SIMULATION"
    elif active_approved_version and getattr(active_approved_version, "status", "") == "APPROVED":
        policy_source = "DATABASE_APPROVED"
    elif prompt_version and getattr(prompt_version, "status", "") == "DRAFT":
        policy_source = "DATABASE_DRAFT"
    elif getattr(prompt_version, "is_template_draft", False):
        policy_source = "ARCHETYPE_TEMPLATE"
    else:
        policy_source = "FALLBACK"

    async def _record_intercept(v_data: Dict[str, Any], r_text: str):
        try:
            from app.services.actual_prompt_capture_service import ActualPromptCaptureService
            non_disp = await ActualPromptCaptureService.record_non_dispatch(
                db=db,
                execution_id=execution_id,
                incident_id=str(incident.incident_id),
                rule_id=str(rule.id if rule else incident.rule_id or "UNKNOWN"),
                rule_name=str(rule.name if rule else incident.title or "Unknown Rule"),
                policy_version_id=getattr(active_v, "id", None),
                policy_version_number=getattr(active_v, "version_number", None),
                policy_status=getattr(active_v, "status", "UNCONFIGURED"),
                reason=r_text,
            )
            v_data["prompt_capture_id"] = getattr(non_disp, "id", None)
            v_data["prompt_execution_id"] = execution_id
            v_data["prompt_sha256"] = getattr(non_disp, "request_sha256", "0" * 64)
            v_data["prompt_integrity_status"] = "UNVERIFIED"
        except Exception:
            pass

    if is_prod or (pilot_context and str(pilot_context.get("source_type", "")).upper() == "LIVE"):
        allow_mock = False
    elif is_simulation:
        allow_mock = False
    else:
        allow_mock = bool(
            allow_simulated_fallback or getattr(settings, "LOCAL_LLM_ALLOW_MOCK_FALLBACK", False)
        )

    # Check LLM availability upfront only for live non-mock calls without explicit provider
    if not is_simulation and not allow_mock and not model_provider_type and check_llm_available:
        is_online = await check_llm_available()
        if not is_online:
            raise PipelineLLMUnavailableError(
                "Local LLM (Server 2) is currently offline. AI verdict generation is deferred until Local LLM comes online."
            )

    active_v = active_approved_version
    if is_simulation:
        active_v = prompt_version or active_approved_version

    # 1. Authoritative Policy Eligibility & Lifecycle Governance Gate
    from app.services.policy_eligibility_service import PolicyEligibilityService
    eligibility = await PolicyEligibilityService.evaluate_eligibility(
        db=db,
        rule=rule,
        candidate_version=prompt_version,
        active_approved_version=active_approved_version,
        is_simulation=is_simulation,
    )

    if not eligibility.is_eligible and (not is_simulation or not allow_mock):
        deferral_detail = f"{eligibility.reason_code}: {eligibility.explanation}"
        cert_empty = await assess_policy_runtime_certification(db, rule, None)
        disp = "DEFERRED_PENDING_POLICY_APPROVAL"
        if eligibility.status == "POLICY_REVOKED":
            disp = "BLOCKED_POLICY_REVOKED"
        elif eligibility.status == "SEMANTIC_MISMATCH":
            disp = "BLOCKED_SEMANTIC_MISMATCH"
        elif eligibility.status == "RULE_SUSPENDED":
            disp = "BLOCKED_RULE_SUSPENDED"

        verdict_data = {
            "incident_id": incident.incident_id,
            "proposed_verdict": None,
            "verdict": "REQUIRES_ATTENTION",
            "confidence": 0.0,
            "raw_model_confidence": 0.0,
            "reason": deferral_detail,
            "supporting_evidence": [],
            "missing_evidence": [eligibility.explanation],
            "analyst_questions": ["Please inspect policy status and governance gates in Agent Intelligence Studio."],
            "latency_ms": 0,
            "model_identifier": "POLICY_GUARD",
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "estimated_prompt_tokens": 0,
            "is_simulated": False,
            "execution_provenance": "PREFLIGHT_ABSTENTION",
            "configured_provider": "POLICY_GUARD",
            "test_environment": classify_execution_provenance(model_identifier="POLICY_GUARD")["test_environment"],
            "validation_status": eligibility.status,
            "validation_reason_codes": [eligibility.reason_code],
            "is_decisive_accepted": False,
            "proposal_validation_outcome": eligibility.status,
            "final_disposition": disp,
            "abstention_reason": deferral_detail,
            "evidence_completeness": 0.0,
            "grounding_ratio": 0.0,
            "canonical_evidence_count": norm_result.total_evidence_count,
            "reevaluation_eligible": True,
            "deferral_reason": eligibility.reason_code,
            "reevaluation_attempts": prev_attempts + 1,
            "rule_id": getattr(rule, "id", None) or getattr(rule, "rule_id", None) or getattr(incident, "rule_id", None),
            "rule_name": rule.name if rule else incident.title,
            "policy_version_id": getattr(active_v, "id", None),
            "policy_version_number": getattr(active_v, "version_number", None) or 1,
            "policy_status": getattr(active_v, "status", "APPROVED") if active_v else "UNCONFIGURED",
            "severity": incident.severity,
            "evaluated_at": utc_now().isoformat(),
            "evaluated_by_user": username,
            **_governance_fields(cert_empty),
        }
        await _record_intercept(verdict_data, deferral_detail)
        return VerdictPipelineResult(
            verdict_data=verdict_data,
            early_exit=True,
            early_exit_kind=eligibility.reason_code,
            norm_result=norm_result,
            certification=cert_empty,
            is_abstained=True,
            effective_verdict="REQUIRES_ATTENTION",
            proposed_verdict="REQUIRES_ATTENTION",
            escalation_reason=deferral_detail,
            prompt_capture_id=verdict_data.get("prompt_capture_id"),
            prompt_execution_id=execution_id,
            prompt_sha256=verdict_data.get("prompt_sha256"),
            prompt_integrity_status="UNVERIFIED",
        )
    # Strictly preserve the approved policy version in LIVE mode (never overwrite with unapproved candidate draft)
    if is_simulation:
        active_v = prompt_version or active_approved_version
    else:
        active_v = getattr(eligibility, "policy_version", None) or active_approved_version or prompt_version

    # 2. Runtime Governance / Autonomous Authorization Gate (AIS-F03)
    certification = await assess_policy_runtime_certification(db, rule, active_v)
    enforce_autonomous = (
        not is_simulation
        and (
            str(execution_context or "").upper() == "AUTONOMOUS"
            or bool(require_autonomous_certification)
        )
    )
    if enforce_autonomous and not certification.autonomous_operation_eligible:
        block_detail = (
            f"POLICY_NOT_EMPIRICALLY_CERTIFIED: Autonomous execution blocked. {certification.advisory_notice}"
        )
        verdict_data = {
            "incident_id": incident.incident_id,
            "proposed_verdict": None,
            "verdict": "REQUIRES_ATTENTION",
            "confidence": 0.0,
            "raw_model_confidence": 0.0,
            "reason": block_detail,
            "supporting_evidence": [],
            "missing_evidence": ["Empirical Gate G8 certification with real LLM on exact active policy digest"],
            "analyst_questions": ["Complete real-provider empirical simulation (G8) or process in analyst-assisted review mode."],
            "latency_ms": 0,
            "model_identifier": "GOVERNANCE_GUARD",
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "estimated_prompt_tokens": 0,
            "is_simulated": False,
            "execution_provenance": "PREFLIGHT_ABSTENTION",
            "configured_provider": "GOVERNANCE_GUARD",
            "test_environment": classify_execution_provenance(model_identifier="GOVERNANCE_GUARD")["test_environment"],
            "validation_status": "POLICY_NOT_EMPIRICALLY_CERTIFIED",
            "validation_reason_codes": [
                "POLICY_NOT_EMPIRICALLY_CERTIFIED",
                *certification.blocking_reasons,
            ],
            "is_decisive_accepted": False,
            "proposal_validation_outcome": "BLOCKED_UNCERTIFIED_AUTONOMOUS_ACTION",
            "final_disposition": "BLOCKED_UNCERTIFIED_FOR_AUTONOMOUS_ACTION",
            "abstention_reason": block_detail,
            "evidence_completeness": 0.0,
            "grounding_ratio": 0.0,
            "canonical_evidence_count": norm_result.total_evidence_count,
            "policy_version_id": getattr(active_v, "id", None),
            "policy_version_number": getattr(active_v, "version_number", 1),
            "reevaluation_eligible": True,
            "deferral_reason": "POLICY_NOT_EMPIRICALLY_CERTIFIED",
            "reevaluation_attempts": prev_attempts + 1,
            "rule_id": getattr(rule, "id", None) or getattr(rule, "rule_id", None) or getattr(incident, "rule_id", None),
            "rule_name": rule.name if rule else incident.title,
            "policy_status": getattr(active_v, "status", "APPROVED") if active_v else "UNCONFIGURED",
            "severity": incident.severity,
            "evaluated_at": utc_now().isoformat(),
            "evaluated_by_user": username,
            **_governance_fields(certification),
        }
        await _record_intercept(verdict_data, block_detail)
        return VerdictPipelineResult(
            verdict_data=verdict_data,
            early_exit=True,
            early_exit_kind="BLOCKED_UNCERTIFIED_FOR_AUTONOMOUS_ACTION",
            norm_result=norm_result,
            certification=certification,
            is_abstained=True,
            effective_verdict="REQUIRES_ATTENTION",
            escalation_reason=block_detail,
            prompt_capture_id=verdict_data.get("prompt_capture_id"),
            prompt_execution_id=execution_id,
            prompt_sha256=verdict_data.get("prompt_sha256"),
            prompt_integrity_status="UNVERIFIED",
        )

    # 3. Resolve Shared Detection Semantics & Evidence Contract (honors RuleIntelligenceSnapshot)
    dynamic_contract = None
    org_context: Dict[str, Any] = {"context_status": "UNKNOWN", "matched_records": [], "authorizes_activity": False}
    if rule:
        semantics, contract, snap = await get_rule_semantics_and_contract(
            db, rule, prompt_version=active_v
        )
        try:
            from app.services.rule_intelligence_engine import RuleIntelligenceEngine
            from app.services.organizational_context_service import OrganizationalContextService
            from app.services.universal_prompt_engine import UniversalPromptEngine

            dynamic_contract, _ = await RuleIntelligenceEngine.get_or_build_contract_for_rule(
                db, rule, prompt_version=active_v, canonical_records=norm_result.records, incident_payload=payload_dict
            )
            inc_ts = None
            fs_epoch = getattr(incident, "first_seen_epoch", None)
            if isinstance(fs_epoch, (int, float)) and fs_epoch > 0:
                sec = fs_epoch / 1000.0 if fs_epoch > 1e12 else float(fs_epoch)
                inc_ts = datetime.fromtimestamp(sec, tz=timezone.utc).replace(tzinfo=None)
            org_context = await OrganizationalContextService.resolve_relevant_context(
                db,
                customer=getattr(incident, "customer", "DEFAULT"),
                allowed_context_types=dynamic_contract.approved_organizational_context_types,
                observed_entities=UniversalPromptEngine.extract_observed_entities(norm_result, rule),
                incident_timestamp=inc_ts,
            )
            payload_dict["organizational_context"] = org_context
            payload_dict["rule_contract_summary"] = {
                "contract_id": dynamic_contract.contract_id,
                "archetype": dynamic_contract.rule_archetype,
                "approval_state": dynamic_contract.approval_state.value,
            }
        except Exception:
            dynamic_contract = None
    else:
        semantics, snap = None, None
        contract = EvidenceContractService.get_contract_for_rule(None, active_v)

    # 3b. AIS 3.2a Verified Intelligence Package & Deterministic Correlation Execution
    intel_package = None
    fsi_resolved_deps: Dict[str, List[str]] = {}
    fsi_hist_ver_status: Optional[str] = None
    fsi_rule_provenance: Dict[str, Any] = {}
    try:
        from app.services.deterministic_cache import DeterministicCacheService
        from app.services.deterministic_rule_engine import EVALUATOR_VERSION
        from app.services.intelligence_package_builder import IntelligencePackageBuilder
        from app.services.universal_prompt_engine import UniversalPromptEngine
        from app.schemas.intelligence_package import canonical_sha256

        _, canonical_pkg_payload, raw_ev_list = UniversalPromptEngine.prepare_canonical_incident(
            incident=incident,
            rule=rule,
        )
        if dynamic_contract is not None:
            prioritized_pkg_recs, _ = UniversalPromptEngine.prioritize_evidence_records(
                list(canonical_pkg_payload.get("canonical_evidence") or []),
                dynamic_contract,
            )
            canonical_pkg_payload["canonical_evidence"] = prioritized_pkg_recs
        r_text_src = (
            (getattr(rule, "pattern_logic", "") or getattr(rule, "raw_rule_text", "") or "")
            if rule else ""
        )
        raw_rule_full = str(getattr(rule, "raw_rule_text", "") or "") if rule else ""
        if r_text_src and raw_rule_full and "time window" not in r_text_src.lower():
            win_m = re.search(r"in\s+any\s+\d+\s*(?:s|sec|second|seconds|m|min|minute|minutes|h|hr|hour|hours)\s+time\s+window", raw_rule_full, re.IGNORECASE)
            if win_m:
                r_text_src = f"{r_text_src}\nTime window: {win_m.group(0)}"
        r_id_str = (
            dynamic_contract.fortisiem_rule_id
            if dynamic_contract is not None
            else str(getattr(rule, "rule_id", None) or getattr(rule, "event_type", None) or getattr(incident, "event_type", None) or "UNKNOWN_RULE")
        )
        r_name_str = (
            dynamic_contract.rule_name
            if dynamic_contract is not None
            else str(getattr(rule, "name", None) or incident.title or r_id_str)
        )
        r_hash_key = dynamic_contract.rule_definition_hash if dynamic_contract else canonical_sha256(r_text_src or r_id_str)
        # FSI 1.0 / AIS 3.6a: Load authoritative RuleVersion, IncidentRuleMapping, and tenant-scoped RuleDependency members
        fsi_resolved_deps, fsi_hist_ver_status, fsi_rule_provenance = (
            await IntelligencePackageBuilder.load_fsi_rule_context(db, incident, rule)
        )
        dep_tenant_scope = str(
            (fsi_rule_provenance or {}).get("dependency_tenant_scope")
            or getattr(incident, "customer", None)
            or "GLOBAL"
        )
        dep_snapshot_hash = str(
            (fsi_rule_provenance or {}).get("dependency_snapshot_digest")
            or canonical_sha256(fsi_resolved_deps)
        )

        ctx_ver = canonical_sha256({
            "org_context": org_context,
            "tenant_scope": dep_tenant_scope,
            "resolved_deps": fsi_resolved_deps,
            "dep_snapshot_hash": dep_snapshot_hash,
            "hist_ver": fsi_hist_ver_status,
            "rule_ver": fsi_rule_provenance.get("version_number"),
        })
        comp_meta_hash = canonical_sha256({
            "incidentCount": canonical_pkg_payload.get("incidentCount"),
            "first_seen_epoch": getattr(incident, "first_seen_epoch", None),
            "last_seen_epoch": getattr(incident, "last_seen_epoch", None),
        })
        cache_key = DeterministicCacheService.build_cache_key(
            incident_id=str(incident.incident_id),
            evidence_hash=canonical_sha256(raw_ev_list),
            rule_definition_hash=r_hash_key,
            normalization_version="3.2a.1",
            evaluator_version=EVALUATOR_VERSION,
            context_version=ctx_ver,
            governance_policy_version="3.5.0",
            contract_hash=dynamic_contract.contract_hash if dynamic_contract else "",
            completeness_hash=comp_meta_hash,
            package_schema_version="3.2a.1",
            prompt_policy_hash=getattr(active_v, "compiled_digest", "") or "",
            model_config_hash=str(getattr(settings, "LOCAL_LLM_MODEL_NAME", "") or ""),
            tenant_scope=dep_tenant_scope,
            dependency_snapshot_hash=dep_snapshot_hash,
        )
        intel_package = DeterministicCacheService.get_package(cache_key)
        if intel_package is None:
            intel_package = IntelligencePackageBuilder.build_package(
                incident_id=str(getattr(incident, "incident_id", "") or "INC"),
                incident_metadata=canonical_pkg_payload,
                raw_events=raw_ev_list,
                rule_id=r_id_str,
                rule_name=r_name_str,
                rule_version=str(fsi_rule_provenance.get("version_number") or (dynamic_contract.contract_version if dynamic_contract else 1)),
                rule_text=r_text_src,
                rule_definition_hash=r_hash_key,
                dynamic_contract=dynamic_contract,
                organizational_context=org_context,
                resolved_dependencies=fsi_resolved_deps if fsi_resolved_deps is not None else None,
                resolved_dependency_metadata=fsi_rule_provenance.get("dependency_metadata") if isinstance(fsi_rule_provenance, dict) else None,
                historical_version_status=fsi_hist_ver_status,
                rule_provenance=fsi_rule_provenance or None,
            )
            DeterministicCacheService.set_package(cache_key, intel_package)
        payload_dict["deterministic_facts_summary"] = {
            f.fact_type: f.fact_value
            for f in intel_package.verified_technical_facts
            if f.fact_value is not None
        }
        payload_dict["correlation_execution"] = {
            "rule_semantic_support": intel_package.correlation_execution.rule_semantic_support.value,
            "supplied_event_rule_reproduction": intel_package.correlation_execution.supplied_event_rule_reproduction.value,
            "original_fortisiem_trigger_validity": intel_package.correlation_execution.original_fortisiem_trigger_validity.value,
            **intel_package.correlation_execution.deterministic_summary,
        }
        payload_dict["population_completeness"] = {
            "status": intel_package.population_completeness.status.value,
            "supplied_raw_event_count": intel_package.population_completeness.supplied_raw_event_count,
            "original_triggering_count": intel_package.population_completeness.original_triggering_count,
        }
        payload_dict["material_unknowns"] = list(intel_package.material_unknowns)
    except Exception as pkg_exc:
        logger.warning("IntelligencePackageBuilder skipped non-fatally: %s", pkg_exc)
        intel_package = None

    pkg_early_fields: Dict[str, Any] = (
        {
            "governed_verdict": "ANALYST_REVIEW",
            "governance_action": "NOT_APPLICABLE_PREFLIGHT",
            "verdict_changed": False,
            "publication_status": "NOT_ISSUED",
            "governance_reason_codes": [],
            "material_missing_evidence": list(intel_package.material_unknowns),
            "intelligence_package_hash": intel_package.package_integrity.get("authoritative_facts_sha256"),
            "correlation_execution": intel_package.correlation_execution.model_dump(mode="json"),
            "population_completeness": intel_package.population_completeness.model_dump(mode="json"),
            "verified_technical_facts": [f.model_dump(mode="json") for f in intel_package.verified_technical_facts],
        }
        if intel_package is not None
        else {}
    )

    # Determine explicit provider early so preflight simulation allowance matches mode
    if is_simulation:
        chosen_provider_type = str(model_provider_type or "SIMULATED").upper().strip()
        preflight_allow_sim = True
    elif model_provider_type:
        if is_prod and str(model_provider_type).upper() == "SIMULATED":
            raise ValueError("Simulated model provider is strictly forbidden in production mode.")
        chosen_provider_type = str(model_provider_type).upper().strip()
        preflight_allow_sim = allow_mock
    elif allow_mock:
        is_online = await check_llm_available() if check_llm_available else False
        chosen_provider_type = "OPENAI_COMPATIBLE" if is_online else "SIMULATED"
        preflight_allow_sim = True
    else:
        chosen_provider_type = "OPENAI_COMPATIBLE"
        preflight_allow_sim = False

    # 4. Preflight Evidence Validation
    preflight = EvidencePreflightValidator.validate_preflight(
        incident_id=incident.incident_id,
        contract=contract,
        normalization_result=norm_result,
        allow_simulation=preflight_allow_sim,
    )
    if preflight.must_abstain_immediately and (
        (is_simulation and chosen_provider_type == "OPENAI_COMPATIBLE")
        or (not is_simulation and (not allow_simulated_fallback or is_prod))
    ):
        verdict_data = {
            "incident_id": incident.incident_id,
            "proposed_verdict": None,
            "verdict": "REQUIRES_ATTENTION",
            "confidence": 0.0,
            "raw_model_confidence": 0.0,
            "reason": f"CRITICAL_TELEMETRY_MISSING: {preflight.reason}",
            "supporting_evidence": [],
            "missing_evidence": preflight.missing_evidence_fields,
            "analyst_questions": [f"Review missing critical telemetry: {', '.join(preflight.critical_missing_fields)}"],
            "latency_ms": 0,
            "model_identifier": "PREFLIGHT_GUARD",
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "estimated_prompt_tokens": 0,
            "is_simulated": (chosen_provider_type == "SIMULATED"),
            "execution_provenance": "PREFLIGHT_ABSTENTION",
            "configured_provider": chosen_provider_type,
            "test_environment": classify_execution_provenance(model_identifier="PREFLIGHT_ABSTENTION")["test_environment"],
            "validation_status": preflight.preflight_status,
            "validation_reason_codes": ["EVIDENCE_MISSING"] if preflight.critical_missing_fields else ["EVIDENCE_CONTRACT_UNVERIFIED"],
            "is_decisive_accepted": False,
            "proposal_validation_outcome": "PREFLIGHT_EVIDENCE_INSUFFICIENT",
            "final_disposition": "SAFE_ANALYST_ESCALATION",
            "abstention_reason": preflight.reason,
            "evidence_completeness": preflight.evidence_completeness,
            "grounding_ratio": 0.0,
            "canonical_evidence_count": norm_result.total_evidence_count,
            "contract_id": contract.contract_id,
            "contract_version": contract.version_number,
            "validator_version": IndependentVerdictValidator.VALIDATOR_VERSION,
            "calibration_status": "NOT_CALIBRATED",
            "is_calibrated": False,
            "reevaluation_eligible": True,
            "deferral_reason": "EVIDENCE_MISSING" if preflight.critical_missing_fields else "EVIDENCE_CONTRACT_UNVERIFIED",
            "reevaluation_attempts": prev_attempts + 1,
            "rule_id": getattr(rule, "id", None) or getattr(rule, "rule_id", None) or getattr(incident, "rule_id", None),
            "rule_name": rule.name if rule else incident.title,
            "policy_status": getattr(active_v, "status", "APPROVED") if active_v else "UNCONFIGURED",
            "severity": incident.severity,
            "evaluated_at": utc_now().isoformat(),
            "evaluated_by_user": username,
            **pkg_early_fields,
            **_governance_fields(certification),
        }
        await _record_intercept(verdict_data, preflight.reason)
        return VerdictPipelineResult(
            verdict_data=verdict_data,
            early_exit=True,
            early_exit_kind="PREFLIGHT_ABSTENTION",
            norm_result=norm_result,
            contract=contract,
            certification=certification,
            provider_type_used=chosen_provider_type,
            is_abstained=True,
            effective_verdict="REQUIRES_ATTENTION",
            trust_score=0,
            raw_trust_score=0,
            evidence_status="INSUFFICIENT",
            escalation_reason=preflight.reason,
            evidence_trace={
                "stage": "PREFLIGHT_GUARD",
                "preflight_status": preflight.preflight_status,
                "evidence_completeness": preflight.evidence_completeness,
                "missing_fields": list(preflight.missing_evidence_fields),
                "canonical_evidence_count": norm_result.total_evidence_count,
                "contract_id": contract.contract_id,
            },
            prompt_capture_id=verdict_data.get("prompt_capture_id"),
            prompt_execution_id=execution_id,
            prompt_sha256=verdict_data.get("prompt_sha256"),
            prompt_integrity_status="UNVERIFIED",
        )

    # 5. Compile Unified Nine-Section Policy
    exec_mode = (
        CompilationExecutionMode.SIMULATION
        if (is_simulation or (not is_prod and allow_mock))
        else CompilationExecutionMode.LIVE
    )
    compiled_policy = PolicyCompilerService.compile_policy(
        rule=rule,
        prompt_version=active_v,
        execution_mode=exec_mode,
        raise_on_unapproved=False,
    )
    prompt_ver_num = compiled_policy.version_number or 1

    # 6. Verified Semantic RAG (rule-scoped, self-excluding, temporal cutoff protected)
    rag_result = await VerifiedSemanticRetrievalService.retrieve_verified_precedents(
        db=db,
        incident=incident,
        rule_id=rule.id if rule else "UNKNOWN_RULE",
        max_precedents=2,
    )

    # 7. Evidence-Preserving Token Budgeting
    # Separate mandatory CORE incident telemetry from CONDITIONAL/OPTIONAL fields and
    # exclude rule-level metadata (`detection.*`) from required incident fields so models
    # do not falsely abstain on unavailable optional telemetry (e.g., raw TCP flags on FortiGate).
    payload_dict["evidence_contract"] = {
        "contract_id": contract.contract_id,
        "version": contract.version_number,
        "required_fields": [
            r.field for r in contract.required_evidence
            if not str(r.field).startswith("detection.")
            and getattr(r, "requirement_level", "CORE") == "CORE"
        ],
        "conditional_fields": [
            r.field for r in contract.required_evidence
            if getattr(r, "requirement_level", "") == "CONDITIONAL"
        ],
        "optional_fields": [
            r.field for r in contract.required_evidence
            if getattr(r, "requirement_level", "") in ("OPTIONAL", "UNAVAILABLE")
        ],
    }
    # Resolve per-model profile and capacity limits
    active_model = str(getattr(settings, "LOCAL_LLM_MODEL_NAME", "Qwen/Qwen3-14B-AWQ") or "Qwen/Qwen3-14B-AWQ")
    model_profile = LLMConfigService.get_model_profile(active_model)
    configured_ctx = int(
        getattr(settings, "LOCAL_LLM_CONTEXT_BUDGET", None)
        or model_profile.get("max_context_tokens")
        or 8192
    )
    verified_model_len = getattr(settings, "LOCAL_LLM_VERIFIED_MAX_MODEL_LEN", None)
    if verified_model_len is None:
        try:
            verified_model_len = await LLMConfigService.get_or_probe_verified_max_model_len()
        except Exception:
            verified_model_len = None

    shared_budget = LLMConfigService.resolve_runtime_token_budget(
        model_name=getattr(settings, "LOCAL_LLM_MODEL_NAME", None),
        max_context_override=configured_ctx,
        verified_max_model_len=verified_model_len,
    )
    effective_max_ctx = shared_budget["effective_max_context"]
    reserved_comp_tokens = shared_budget["reserved_completion_tokens"]
    target_input = shared_budget["target_input_budget"]

    canonical_request_sha256: Optional[str] = None
    canonical_prompt_engine: str = "PolicyCompilerService"
    composed: Optional[Dict[str, Any]] = None

    if dynamic_contract is not None and intel_package is not None:
        from app.services.universal_prompt_engine import UniversalPromptEngine

        composed = await UniversalPromptEngine.compose_prompt(
            mode="MODE_B",
            incident=incident,
            rule=rule,
            contract=dynamic_contract,
            org_context=org_context,
            max_context_tokens=effective_max_ctx,
            max_completion_tokens=reserved_comp_tokens,
            target_input_budget=target_input,
            verify_remote_tokenize=(chosen_provider_type == "OPENAI_COMPATIBLE" and provider_factory is None),
            prebuilt_intel_package=intel_package,
            rag_block=rag_result.formatted_rag_block or "",
            resolved_dependencies=fsi_resolved_deps or None,
            historical_version_status=fsi_hist_ver_status,
            rule_provenance=fsi_rule_provenance or None,
            candidate_profile=candidate_profile,
        )
        canonical_prompt_engine = "UniversalPromptEngine"
        canonical_request_sha256 = composed.get("canonical_request_sha256")
        if composed.get("overflow_error"):
            est_tok = int((composed.get("wire_token_audit") or {}).get("token_count") or 0)
            verdict_data = {
                "incident_id": incident.incident_id,
                "proposed_verdict": None,
                "verdict": "REQUIRES_ATTENTION",
                "confidence": 0.0,
                "raw_model_confidence": 0.0,
                "reason": composed["overflow_error"],
                "supporting_evidence": [],
                "missing_evidence": ["Reduced telemetry size (exceeds model context limit)"],
                "analyst_questions": ["Please inspect raw incident logs directly in SIEM."],
                "latency_ms": 0,
                "model_identifier": "TOKEN_BUDGET_GUARD",
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "estimated_prompt_tokens": est_tok,
                "is_simulated": (chosen_provider_type == "SIMULATED"),
                "execution_provenance": "PREFLIGHT_ABSTENTION",
                "configured_provider": chosen_provider_type,
                "test_environment": classify_execution_provenance(model_identifier="PREFLIGHT_ABSTENTION")["test_environment"],
                "validation_status": "CONTEXT_WINDOW_EXCEEDED",
                "validation_reason_codes": ["TOKEN_BUDGET_GUARD", "CONTEXT_WINDOW_EXCEEDED"],
                "is_decisive_accepted": False,
                "proposal_validation_outcome": "CONTEXT_BUDGET_EXCEEDED",
                "final_disposition": "SAFE_ANALYST_ESCALATION",
                "abstention_reason": composed["overflow_error"],
                "evidence_completeness": preflight.evidence_completeness,
                "grounding_ratio": 0.0,
                "canonical_evidence_count": norm_result.total_evidence_count,
                "contract_id": contract.contract_id,
                "contract_version": contract.version_number,
                "validator_version": IndependentVerdictValidator.VALIDATOR_VERSION,
                "compiler_version": compiled_policy.compiler_version,
                "compilation_digest": compiled_policy.compilation_digest,
                "policy_sections_count": len(compiled_policy.sections),
                "calibration_status": "NOT_CALIBRATED",
                "is_calibrated": False,
                "reevaluation_eligible": True,
                "deferral_reason": "CONTEXT_WINDOW_EXCEEDED",
                "reevaluation_attempts": prev_attempts + 1,
                "rule_id": getattr(rule, "id", None) or getattr(rule, "rule_id", None) or getattr(incident, "rule_id", None),
                "rule_name": rule.name if rule else incident.title,
                "policy_status": getattr(active_v, "status", "APPROVED") if active_v else "UNCONFIGURED",
                "severity": incident.severity,
                "evaluated_at": utc_now().isoformat(),
                "evaluated_by_user": username,
                **pkg_early_fields,
                **_governance_fields(certification),
            }
            await _record_intercept(verdict_data, composed["overflow_error"])
            return VerdictPipelineResult(
                verdict_data=verdict_data,
                early_exit=True,
                early_exit_kind="CONTEXT_OVERFLOW",
                norm_result=norm_result,
                contract=contract,
                compiled_policy=compiled_policy,
                certification=certification,
                prompt_tokens=est_tok,
                completion_tokens=0,
                total_tokens=est_tok,
                token_usage_source="ESTIMATED",
                provider_type_used=chosen_provider_type,
                is_abstained=True,
                effective_verdict="REQUIRES_ATTENTION",
                escalation_reason=composed["overflow_error"],
                evidence_trace={
                    "stage": "TOKEN_BUDGET_GUARD",
                    "wire_token_audit": composed.get("wire_token_audit"),
                    "canonical_request_sha256": canonical_request_sha256,
                },
                prompt_capture_id=verdict_data.get("prompt_capture_id"),
                prompt_execution_id=execution_id,
                prompt_sha256=verdict_data.get("prompt_sha256"),
                prompt_integrity_status="UNVERIFIED",
            )

        prompt_text = composed["sys_prompt"]
        budgeted_payload = composed["budgeted_payload"]
        rule_spec = composed["rule_spec"]
        token_budget_breakdown = composed.get("wire_token_audit") or {}
    else:
        from app.services.evidence_intelligence_service import EvidenceIntelligenceEngine, RuleDefinitionBuilder
        from app.services.model_provider.openai_compatible import OpenAICompatibleProvider

        payload_dict["evidence_intelligence"] = EvidenceIntelligenceEngine.enrich_incident_evidence(
            payload_dict, norm_result.records
        )
        rule_spec = RuleDefinitionBuilder.build_complete_rule_spec(
            rule_obj=rule,
            canonical_records=norm_result.records,
            incident_payload=payload_dict,
        )

        op_prompt_base = compiled_policy.compiled_system_prompt
        if rag_result.formatted_rag_block:
            op_prompt_base = f"{op_prompt_base}\n\n{rag_result.formatted_rag_block}"
        op_wire_sys = OpenAICompatibleProvider.build_system_instruction(op_prompt_base)

        rule_overhead_tokens = TokenBudgetService.estimate_tokens(rule_spec, model_name=active_model)
        budgeted = TokenBudgetService.budget_prompt(
            compiled_policy=compiled_policy,
            incident_payload=payload_dict,
            rag_block=rag_result.formatted_rag_block,
            max_context_tokens=effective_max_ctx,
            max_completion_tokens=reserved_comp_tokens,
            reserved_overhead_tokens=rule_overhead_tokens,
            model_name=active_model,
            target_input_budget=target_input,
            wire_system_prompt=op_wire_sys,
            wire_rule_spec=rule_spec,
        )

        if not budgeted.can_proceed_to_inference:
            verdict_data = {
                "incident_id": incident.incident_id,
                "proposed_verdict": None,
                "verdict": "REQUIRES_ATTENTION",
                "confidence": 0.0,
                "raw_model_confidence": 0.0,
                "reason": budgeted.abstention_reason or "CONTEXT_WINDOW_EXCEEDED",
                "supporting_evidence": [],
                "missing_evidence": ["Reduced telemetry size (exceeds model context limit)"],
                "analyst_questions": ["Please inspect raw incident logs directly in SIEM."],
                "latency_ms": 0,
                "model_identifier": "TOKEN_BUDGET_GUARD",
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "estimated_prompt_tokens": budgeted.breakdown.total_prompt_tokens,
                "is_simulated": (chosen_provider_type == "SIMULATED"),
                "execution_provenance": "PREFLIGHT_ABSTENTION",
                "configured_provider": chosen_provider_type,
                "test_environment": classify_execution_provenance(model_identifier="PREFLIGHT_ABSTENTION")["test_environment"],
                "validation_status": "CONTEXT_WINDOW_EXCEEDED",
                "validation_reason_codes": ["TOKEN_BUDGET_GUARD", "CONTEXT_WINDOW_EXCEEDED"],
                "is_decisive_accepted": False,
                "proposal_validation_outcome": "CONTEXT_BUDGET_EXCEEDED",
                "final_disposition": "SAFE_ANALYST_ESCALATION",
                "abstention_reason": budgeted.abstention_reason or "CONTEXT_WINDOW_EXCEEDED",
                "evidence_completeness": preflight.evidence_completeness,
                "grounding_ratio": 0.0,
                "canonical_evidence_count": norm_result.total_evidence_count,
                "contract_id": contract.contract_id,
                "contract_version": contract.version_number,
                "validator_version": IndependentVerdictValidator.VALIDATOR_VERSION,
                "compiler_version": compiled_policy.compiler_version,
                "compilation_digest": compiled_policy.compilation_digest,
                "policy_sections_count": len(compiled_policy.sections),
                "calibration_status": "NOT_CALIBRATED",
                "is_calibrated": False,
                "reevaluation_eligible": True,
                "deferral_reason": "CONTEXT_WINDOW_EXCEEDED",
                "reevaluation_attempts": prev_attempts + 1,
                "rule_id": getattr(rule, "id", None) or getattr(rule, "rule_id", None) or getattr(incident, "rule_id", None),
                "rule_name": rule.name if rule else incident.title,
                "policy_status": getattr(active_v, "status", "APPROVED") if active_v else "UNCONFIGURED",
                "severity": incident.severity,
                "evaluated_at": utc_now().isoformat(),
                "evaluated_by_user": username,
                **pkg_early_fields,
                **_governance_fields(certification),
            }
            await _record_intercept(verdict_data, budgeted.abstention_reason or "CONTEXT_WINDOW_EXCEEDED")
            return VerdictPipelineResult(
                verdict_data=verdict_data,
                early_exit=True,
                early_exit_kind="CONTEXT_OVERFLOW",
                norm_result=norm_result,
                contract=contract,
                compiled_policy=compiled_policy,
                certification=certification,
                prompt_tokens=budgeted.breakdown.total_prompt_tokens,
                completion_tokens=0,
                total_tokens=budgeted.breakdown.total_prompt_tokens,
                token_usage_source="ESTIMATED",
                provider_type_used=chosen_provider_type,
                is_abstained=True,
                effective_verdict="REQUIRES_ATTENTION",
                escalation_reason=budgeted.abstention_reason or "CONTEXT_WINDOW_EXCEEDED",
                evidence_trace={
                    "stage": "TOKEN_BUDGET_GUARD",
                    "token_budget_breakdown": budgeted.breakdown.model_dump(),
                    "compilation_digest": compiled_policy.compilation_digest,
                },
                prompt_capture_id=verdict_data.get("prompt_capture_id"),
                prompt_execution_id=execution_id,
                prompt_sha256=verdict_data.get("prompt_sha256"),
                prompt_integrity_status="UNVERIFIED",
            )

        prompt_text = budgeted.budgeted_system_prompt
        if budgeted.budgeted_rag_block:
            prompt_text += f"\n\n{budgeted.budgeted_rag_block}"
        budgeted_payload = budgeted.budgeted_incident_payload
        token_budget_breakdown = budgeted.breakdown.model_dump()

    # Synchronize any newly created compacted/deduplicated canonical records into norm_result
    # so that independent claim grounding can verify model citations without reference errors
    existing_rec_ids = {r.evidence_id for r in norm_result.records}
    for item in budgeted_payload.get("canonical_evidence", []):
        eid = item.get("evidence_id")
        if eid and eid not in existing_rec_ids:
            norm_result.records.append(
                CanonicalEvidenceRecord(
                    evidence_id=eid,
                    incident_id=str(incident.incident_id),
                    source_system="FortiSIEM",
                    source_field=str(item.get("source_field", "unknown")),
                    observed_value=item.get("observed_value", ""),
                    evidence_type=str(item.get("evidence_type", "SECURITY_EVENT")),
                    integrity_digest="compacted",
                )
            )
            existing_rec_ids.add(eid)

    # 8. Invoke Provider
    verdict_obj, actual_provider_type = await _invoke_provider_with_guards(
        chosen_provider_type=chosen_provider_type,
        payload_dict=budgeted_payload,
        rule_spec=rule_spec,
        prompt_text=prompt_text,
        prompt_ver_num=prompt_ver_num,
        allow_mock_fallback=(not is_simulation and allow_mock),
        provider_factory=prov_factory,
        set_llm_online=set_llm_online,
        simulated_output_fn=simulated_output_fn,
        contract=contract,
        prompt_version=active_v,
        db=db,
        execution_id=execution_id,
        incident_id=str(incident.incident_id),
        rag_precedents=[
            p.model_dump() if hasattr(p, "model_dump") else (p.dict() if hasattr(p, "dict") else p)
            for p in (rag_result.precedents if hasattr(rag_result, "precedents") and rag_result.precedents else [])
        ],
        policy_source=policy_source,
        max_tokens_override=reserved_comp_tokens,
    )

    # 9. Token Usage Accounting
    p_tokens = getattr(verdict_obj, "prompt_tokens", 0) or 0
    c_tokens = getattr(verdict_obj, "completion_tokens", 0) or 0
    t_tokens = getattr(verdict_obj, "total_tokens", 0) or (p_tokens + c_tokens)
    token_usage_source = "API_USAGE"
    if t_tokens == 0 and (
        getattr(verdict_obj, "validation_status", "VALID") in ("VALID", "SIMULATED", None)
        or getattr(verdict_obj, "is_simulated", False)
    ):
        p_tokens = max(50, len(prompt_text) // 4)
        c_tokens = max(20, len(str(getattr(verdict_obj, "reason", "") or "")) // 4)
        t_tokens = p_tokens + c_tokens
        token_usage_source = "ESTIMATED"
    elif t_tokens == 0:
        token_usage_source = "UNAVAILABLE"

    # 10. Claim Extraction, Independent Validator, and Verdict Trustworthiness
    raw_verdict_dict = (
        verdict_obj.model_dump()
        if hasattr(verdict_obj, "model_dump")
        else (
            verdict_obj.dict()
            if hasattr(verdict_obj, "dict")
            else {
                "verdict": verdict_obj.verdict,
                "confidence": verdict_obj.confidence,
                "reason": verdict_obj.reason,
                "supporting_evidence": verdict_obj.supporting_evidence,
                "supporting_claims": getattr(verdict_obj, "supporting_claims", []),
                "contradictory_evidence": getattr(verdict_obj, "contradictory_evidence", []),
                "validation_status": getattr(verdict_obj, "validation_status", "VALID"),
            }
        )
    )
    det_facts_pipe = (
        list(intel_package.verified_technical_facts)
        if (candidate_profile and intel_package is not None)
        else None
    )
    claim_grounding = ModelClaimExtractor.extract_and_ground_claims(
        incident_id=incident.incident_id,
        raw_verdict_output=raw_verdict_dict,
        normalization_result=norm_result,
        candidate_grounding=bool(candidate_profile),
        deterministic_facts=det_facts_pipe,
        resolve_canonical_fields=bool(candidate_profile),
    )

    # Use ModularVerdictValidator uniformly whenever DynamicRuleContract is active (matches AIS32BenchmarkService)
    if dynamic_contract is not None:
        from app.services.modular_verdict_validator import ModularVerdictValidator
        val_res = ModularVerdictValidator.validate(
            incident_id=incident.incident_id,
            proposed_verdict=verdict_obj.verdict,
            raw_model_confidence=verdict_obj.confidence,
            preflight=preflight,
            claim_grounding=claim_grounding,
            normalization_result=norm_result,
            legacy_contract=contract,
            dynamic_contract=dynamic_contract,
            org_context=org_context,
            model_output=raw_verdict_dict,
            allow_provisional_contracts=(is_simulation or actual_provider_type == "SIMULATED" or allow_mock or (active_v and active_v.status == "APPROVED") or (dynamic_contract.approval_state.value == "APPROVED")),
            candidate_profile=candidate_profile,
            deterministic_facts=det_facts_pipe,
        )
    else:
        val_res = IndependentVerdictValidator.validate_verdict(
            incident_id=incident.incident_id,
            proposed_verdict=verdict_obj.verdict,
            raw_model_confidence=verdict_obj.confidence,
            preflight=preflight,
            claim_grounding=claim_grounding,
            normalization_result=norm_result,
            contract=contract,
            allow_simulation=(is_simulation or actual_provider_type == "SIMULATED" or allow_mock),
            compilation_digest=compiled_policy.compilation_digest,
            model_reason=verdict_obj.reason,
            contradictory_evidence=getattr(verdict_obj, "contradictory_evidence", None),
            confidence_scale=getattr(verdict_obj, "confidence_scale", None),
        )

    hist_stats = historical_stats or {"sample_count": 0, "accuracy": None, "is_calibrated": False}
    auth_threshold = snap.threshold if snap else None
    def_status = (
        snap.definition_status
        if snap
        else ((rule.parsed_metadata or {}).get("definition_status", "VERIFIED") if rule else "INCOMPLETE")
    )

    trust_payload = dict(budgeted_payload)
    trust_payload["rule_id"] = rule.rule_id if rule else incident.event_type
    trust_payload["prompt_version_number"] = compiled_policy.version_number
    trust_payload["contract_version"] = contract.status
    trust_res = VerdictTrustworthinessEngine.evaluate_verdict_trust(
        incident_payload=trust_payload,
        model_output=raw_verdict_dict,
        contract=contract,
        archetype_id=getattr(contract, "detection_archetype", None) or (snap.primary_archetype if snap else None),
        authoritative_threshold=auth_threshold,
        definition_status=def_status,
        historical_sample_count=int(hist_stats.get("sample_count", 0)),
        historical_accuracy=hist_stats.get("accuracy"),
        is_calibrated=bool(hist_stats.get("is_calibrated", False)),
    )

    # 11. Reconcile Authoritative Verdict & Hard Safety Guardrails
    final_auth_verdict = val_res.final_verdict
    final_is_decisive = val_res.is_decisive_accepted
    final_validation_status = val_res.validation_status
    final_reason_codes = list(val_res.validation_reason_codes)
    final_confidence_display = (
        val_res.validated_confidence_display
        if val_res.validated_confidence_display is not None
        else verdict_obj.confidence
    )
    final_action_directive = val_res.analyst_action_directive

    raw_provider_status = str(getattr(verdict_obj, "validation_status", "VALID") or "VALID").upper().strip()
    if raw_provider_status == "TRUNCATED_OUTPUT":
        final_auth_verdict = "REQUIRES_ATTENTION"
        final_is_decisive = False
        final_validation_status = "TRUNCATED_OUTPUT"
        final_confidence_display = 0.0
        if "OUTPUT_TRUNCATED" not in final_reason_codes:
            final_reason_codes.append("OUTPUT_TRUNCATED")
        final_action_directive = (
            "Model output hit completion token limit and was truncated; safely abstained and routed to analyst review."
        )
    elif (
        raw_provider_status in ("INVALID_SCHEMA", "UNEXPECTED_VERDICT", "INVALID_MODEL_OUTPUT", "PARSE_ERROR", "INVALID_INCIDENT_REF", "INVALID_RULE_REF", "INVALID_CONFIDENCE")
        or "MODEL_OUTPUT_INVALID" in final_reason_codes
    ):
        final_auth_verdict = "REQUIRES_ATTENTION"
        final_is_decisive = False
        final_validation_status = "INVALID_MODEL_OUTPUT"
        final_confidence_display = 0.0
        if "MODEL_OUTPUT_INVALID" not in final_reason_codes:
            final_reason_codes.append("MODEL_OUTPUT_INVALID")
        final_action_directive = (
            "Model returned malformed or invalid structured output; safely abstained and routed to analyst review."
        )

    if final_validation_status == "TRUNCATED_OUTPUT":
        proposal_validation_outcome = "TRUNCATED_OUTPUT"
        final_disposition = "SAFE_ABSTENTION_AFTER_TRUNCATED_OUTPUT"
        abstention_reason = final_action_directive
    elif final_validation_status == "INVALID_MODEL_OUTPUT":
        proposal_validation_outcome = "INVALID_MODEL_OUTPUT"
        final_disposition = "SAFE_ABSTENTION_AFTER_INVALID_OUTPUT"
        abstention_reason = final_action_directive
    elif final_is_decisive and final_auth_verdict in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
        proposal_validation_outcome = "VALID_DECISIVE_PROPOSAL"
        final_disposition = "ACCEPTED_DECISIVE_VERDICT"
        abstention_reason = None
    elif val_res.proposed_verdict != final_auth_verdict or final_validation_status in (
        "REJECTED",
        "INSUFFICIENT_EVIDENCE",
        "GUARDRAIL_ABSTAINED",
        "REASONING_CONTRADICTION",
        "VERDICT_EVIDENCE_CONFLICT",
    ):
        proposal_validation_outcome = "REJECTED_BY_VALIDATOR"
        final_disposition = "OVERRULED_TO_ANALYST_ATTENTION"
        abstention_reason = final_action_directive or "; ".join(final_reason_codes)
    else:
        proposal_validation_outcome = "MODEL_ABSTENTION"
        final_disposition = "SAFE_ANALYST_ESCALATION"
        abstention_reason = final_action_directive or "Model recommended cautious analyst escalation."

    if (
        final_auth_verdict in ("TRUE_POSITIVE", "FALSE_POSITIVE")
        and trust_res.effective_verdict == UserVisibleVerdict.REQUIRES_ANALYST_ATTENTION
    ):
        esc_lower = (trust_res.escalation_reason or "").lower()
        is_hard_guardrail_block = bool(
            trust_res.missing_evidence
            or trust_res.contradictory_evidence
            or (
                trust_res.claim_verification
                and (
                    trust_res.claim_verification.has_unsupported_assertions
                    or trust_res.claim_verification.has_contradictions
                    or trust_res.claim_verification.grounded_claims == 0
                )
            )
            or "siem detection threshold" in esc_lower
            or "threshold is unverified" in esc_lower
            or "incomplete" in esc_lower
            or "business authorization" in esc_lower
            or "alert firing alone" in esc_lower
        )
        if is_hard_guardrail_block:
            final_auth_verdict = "REQUIRES_ATTENTION"
            final_is_decisive = False
            final_validation_status = "GUARDRAIL_ABSTAINED"
            final_confidence_display = 0.0
            if "TRUST_GUARDRAIL_BLOCK" not in final_reason_codes:
                final_reason_codes.append("TRUST_GUARDRAIL_BLOCK")
            if trust_res.escalation_reason:
                final_action_directive = trust_res.escalation_reason

    if final_validation_status == "TRUNCATED_OUTPUT":
        note_trunc = (
            "TRUNCATED_OUTPUT: Completion token cap reached before JSON finished; decisive verdict blocked and trust capped (<= 4/10)."
        )
        if note_trunc not in trust_res.confidence_limitations:
            trust_res.confidence_limitations.append(note_trunc)
        if trust_res.trust_score is not None:
            trust_res.trust_score = min(4, trust_res.trust_score)
    elif final_validation_status == "INVALID_MODEL_OUTPUT":
        note_invalid = (
            "INVALID_MODEL_OUTPUT: Malformed or unparseable model verdict forced safe abstention and minimal trust (<= 2/10)."
        )
        if note_invalid not in trust_res.confidence_limitations:
            trust_res.confidence_limitations.append(note_invalid)
        if trust_res.trust_score is not None:
            trust_res.trust_score = min(2, trust_res.trust_score)
    elif (
        val_res.detected_contradictions
        or final_validation_status in ("REJECTED", "REASONING_CONTRADICTION", "VERDICT_EVIDENCE_CONFLICT")
        or "EVIDENCE_CONTRADICTION" in final_reason_codes
        or "REASONING_CONTRADICTION" in final_reason_codes
        or "VERDICT_EVIDENCE_CONFLICT" in final_reason_codes
    ):
        if trust_res.trust_score is not None:
            trust_res.trust_score = min(3, trust_res.trust_score)

    if certification and not certification.autonomous_operation_eligible:
        gov_note = f"ADVISORY_ONLY_NOT_EMPIRICALLY_CERTIFIED: {certification.advisory_notice}"
        if gov_note not in trust_res.confidence_limitations:
            trust_res.confidence_limitations.append(gov_note)

    verdict_prov = classify_execution_provenance(
        is_simulated=bool(getattr(verdict_obj, "is_simulated", actual_provider_type == "SIMULATED")),
        model_identifier=str(getattr(verdict_obj, "model_identifier", actual_provider_type) or ""),
        validation_status=final_validation_status,
        eligibility_status="ABSTAINED" if final_auth_verdict == "REQUIRES_ATTENTION" else "EVALUATED",
        source_type=(pilot_context.get("source_type") if pilot_context else ("SIMULATION" if is_simulation else "LIVE")),
        base_url=settings.LOCAL_LLM_BASE_URL,
    )

    gov_meta = _governance_fields(
        certification,
        final_verdict=final_auth_verdict,
        is_decisive=final_is_decisive,
    )
    # AIS 3.2: Keep automated incident closure & remediation strictly disabled
    gov_meta["auto_incident_closure_allowed"] = False
    gov_meta["external_writeback_allowed"] = False
    # AIS 3.2a: Independent Application-Level Verdict Governance
    governance_audit_dict: Optional[Dict[str, Any]] = None
    if intel_package is not None:
        from app.services.verdict_governance_engine import VerdictGovernanceEngine
        from app.schemas.intelligence_package import GovernanceAction, GovernedClassification

        # Do NOT let LLM/validator output bypass deterministic governance for non-executable rules;
        # leave detection_objective_established and requires_authorization_check to independent evidence/policy.
        canonical_ev_ids = {r.evidence_id for r in norm_result.records}
        for item in (budgeted_payload.get("canonical_evidence") or []):
            if isinstance(item, dict) and item.get("evidence_id"):
                canonical_ev_ids.add(str(item["evidence_id"]))

        fin_r = getattr(verdict_obj, "finish_reason", None)
        v_stat_raw = str(getattr(verdict_obj, "validation_status", "") or "").upper()
        pipeline_struct_chk = {
            "truncated_output": bool(
                str(fin_r or "").lower() == "length"
                or raw_verdict_dict.get("_truncated_output")
                or v_stat_raw == "TRUNCATED_OUTPUT"
            ),
            "schema_valid": v_stat_raw not in ("TRUNCATED_OUTPUT", "INVALID_MODEL_OUTPUT", "INVALID_SCHEMA"),
        }
        gov_audit = VerdictGovernanceEngine.govern(
            package=intel_package,
            llm_response={
                **raw_verdict_dict,
                "proposed_verdict": val_res.proposed_verdict,
                "verdict_justification": verdict_obj.reason,
            },
            evaluation_id=execution_id,
            model_identifier=str(verdict_obj.model_identifier or ""),
            prompt_version=str(compiled_policy.compiler_version or "v3.2a.1"),
            enforce_approved_contract=bool(
                enforce_autonomous
                and not is_simulation
                and actual_provider_type != "SIMULATED"
            ),
            raw_llm_response_ref=str(getattr(verdict_obj, "prompt_capture_id", None) or execution_id),
            requires_authorization_check=None,
            detection_objective_established=None,
            valid_canonical_evidence_ids=canonical_ev_ids,
            finish_reason=fin_r,
            structured_check=pipeline_struct_chk,
            validator_result=val_res,
            evidence_audit=(composed.get("evidence_audit") if composed else None),
            overflow_error=(composed.get("overflow_error") if composed else None),
            candidate_profile=candidate_profile,
        )
        governance_audit_dict = gov_audit.model_dump(mode="json")

        if gov_audit.governance_action == GovernanceAction.HOLD:
            final_auth_verdict = "REQUIRES_ATTENTION"
            final_is_decisive = False
            final_validation_status = "HELD_NOT_ISSUED"
            final_disposition = "HELD_NOT_ISSUED"
            final_confidence_display = 0.0
            for rc in gov_audit.governance_reason_codes:
                if rc not in final_reason_codes:
                    final_reason_codes.append(rc)
        else:
            if gov_audit.governed_verdict == GovernedClassification.TRUE_POSITIVE:
                final_auth_verdict = "TRUE_POSITIVE"
                final_is_decisive = True
            elif gov_audit.governed_verdict == GovernedClassification.FALSE_POSITIVE:
                final_auth_verdict = "FALSE_POSITIVE"
                final_is_decisive = True
            else:
                final_auth_verdict = "REQUIRES_ATTENTION"
                final_is_decisive = False

            if gov_audit.governance_action == GovernanceAction.REPLACE:
                final_disposition = "GOVERNANCE_REPLACED_VERDICT"
            elif gov_audit.governance_action == GovernanceAction.REPAIR:
                final_disposition = "GOVERNANCE_REPAIRED_EXPLANATION"

    trust_reconciliation = VerdictTrustworthinessEngine.reconcile_verdict_layers(
        raw_llm_verdict=val_res.proposed_verdict,
        validated_verdict=final_auth_verdict,
        validation_result=val_res,
        trust_result=trust_res,
        allow_advisory_uncalibrated=True,
    )
    verdict_data = {
        "incident_id": incident.incident_id,
        "proposed_verdict": val_res.proposed_verdict,
        "verdict": final_auth_verdict,
        "governed_verdict": (
            governance_audit_dict["governed_verdict"]
            if governance_audit_dict
            else ("ANALYST_REVIEW" if final_auth_verdict == "REQUIRES_ATTENTION" else final_auth_verdict)
        ),
        "governance_action": governance_audit_dict["governance_action"] if governance_audit_dict else "ACCEPT",
        "verdict_changed": governance_audit_dict["verdict_changed"] if governance_audit_dict else False,
        "publication_status": governance_audit_dict["publication_status"] if governance_audit_dict else "PUBLISHED",
        "governance_reason_codes": governance_audit_dict["governance_reason_codes"] if governance_audit_dict else [],
        "corrected_claims": governance_audit_dict["corrected_claims"] if governance_audit_dict else [],
        "material_missing_evidence": governance_audit_dict["material_missing_evidence"] if governance_audit_dict else [],
        "intelligence_package_hash": governance_audit_dict["intelligence_package_hash"] if governance_audit_dict else None,
        "correlation_execution": (
            intel_package.correlation_execution.model_dump(mode="json")
            if intel_package is not None
            else None
        ),
        "population_completeness": (
            intel_package.population_completeness.model_dump(mode="json")
            if intel_package is not None
            else None
        ),
        "verified_technical_facts": (
            [f.model_dump(mode="json") for f in intel_package.verified_technical_facts]
            if intel_package is not None
            else []
        ),
        "governance_audit": governance_audit_dict,
        "confidence": final_confidence_display,
        "raw_model_confidence": verdict_obj.confidence,
        "reason": (
            governance_audit_dict["repaired_explanation"]
            if governance_audit_dict and governance_audit_dict.get("repaired_explanation")
            else (
                verdict_obj.reason
                if final_is_decisive
                else f"{final_action_directive} [Validation: {'; '.join(final_reason_codes)}]. Model rationale: {verdict_obj.reason}"
            )
        ),
        "supporting_evidence": verdict_obj.supporting_evidence,
        "supporting_claims": [
            c.model_dump() if hasattr(c, "model_dump") else c.dict()
            for c in claim_grounding.claims
        ],
        "missing_evidence": val_res.missing_evidence_fields or verdict_obj.missing_evidence,
        "analyst_questions": verdict_obj.analyst_questions,
        "latency_ms": verdict_obj.latency_ms,
        "model_identifier": verdict_obj.model_identifier,
        "prompt_tokens": p_tokens,
        "completion_tokens": c_tokens,
        "total_tokens": t_tokens,
        "token_usage_source": token_usage_source,
        "is_simulated": bool(verdict_obj.is_simulated),
        "execution_provenance": verdict_prov["execution_provenance"],
        "configured_provider": verdict_prov["configured_provider"],
        "provider_type": actual_provider_type,
        "test_environment": verdict_prov["test_environment"],
        "validation_status": final_validation_status,
        "validation_reason_codes": final_reason_codes,
        "is_decisive_accepted": final_is_decisive,
        "proposal_validation_outcome": proposal_validation_outcome,
        "final_disposition": final_disposition,
        "abstention_reason": abstention_reason,
        "confidence_scale": getattr(val_res, "confidence_scale", None) or getattr(verdict_obj, "confidence_scale", None),
        "confidence_interpretation": getattr(val_res, "confidence_interpretation", None) or getattr(verdict_obj, "confidence_interpretation", None),
        "normalized_confidence_percent": getattr(val_res, "normalized_confidence_percent", None) or getattr(verdict_obj, "normalized_confidence_percent", None),
        "reasoning_integrity_status": getattr(val_res, "reasoning_integrity_status", "NOT_EVALUATED"),
        "reasoning_contradictions": getattr(val_res, "reasoning_contradictions", []),
        "semantic_review_notes": getattr(val_res, "semantic_review_notes", []),
        "evidence_completeness": val_res.evidence_completeness,
        "grounding_ratio": val_res.grounding_ratio,
        "total_claims_count": val_res.total_claims_count,
        "grounded_claims_count": val_res.grounded_claims_count,
        "unsupported_claims_count": val_res.unsupported_claims_count,
        "unsupported_claims": val_res.unsupported_claims,
        "detected_contradictions": val_res.detected_contradictions,
        "field_validation_status": getattr(val_res, "field_validation_status", {}),
        "unmapped_fields": getattr(norm_result, "unmapped_fields", []),
        "analyst_action_directive": final_action_directive,
        "recommended_action": getattr(verdict_obj, "recommended_action", None) or final_action_directive,
        "canonical_evidence_count": norm_result.total_evidence_count,
        "contract_id": val_res.contract_id,
        "contract_version": val_res.contract_version,
        "validator_version": val_res.validator_version,
        "validator_module": getattr(val_res, "validator_module", None),
        "failed_check": getattr(val_res, "failed_check", None),
        "failure_classification": getattr(val_res, "failure_classification", None),
        "semantic_evaluation": getattr(val_res, "semantic_evaluation", None),
        "organizational_context_status": org_context.get("context_status", "UNKNOWN"),
        "trust_layer_reconciliation": trust_reconciliation,
        "effective_operational_verdict": trust_reconciliation["effective_operational_verdict"],
        "automation_eligibility": trust_reconciliation["automation_eligibility"],
        "compiler_version": compiled_policy.compiler_version,
        "compilation_digest": compiled_policy.compilation_digest,
        "policy_sections_count": len(compiled_policy.sections),
        "policy_version_id": getattr(active_v, "id", None),
        "policy_version_number": compiled_policy.version_number,
        "policy_status": compiled_policy.policy_status,
        "trust_score": trust_res.trust_score,
        "trust_status": trust_res.trust_status,
        "raw_trust_score": trust_res.raw_trust_score,
        "evidence_sufficiency_score": trust_res.evidence_sufficiency_score,
        "evidence_status": trust_res.evidence_status.value,
        "score_dimensions": trust_res.score_dimensions.model_dump(),
        "confidence_limitations": trust_res.confidence_limitations,
        "calibration_status": "CALIBRATED" if trust_res.is_calibrated else "NOT_CALIBRATED",
        "historical_validation_status": trust_res.historical_validation_status,
        "is_calibrated": trust_res.is_calibrated,
        "historical_sample_count": int(hist_stats.get("sample_count", 0)),
        "reevaluation_eligible": bool(
            not final_is_decisive
            and ("EVIDENCE_MISSING" in final_reason_codes or "EVIDENCE_CONTRACT_UNVERIFIED" in final_reason_codes)
        ),
        "deferral_reason": (
            "EVIDENCE_MISSING"
            if not final_is_decisive and "EVIDENCE_MISSING" in final_reason_codes
            else None
        ),
        "reevaluation_attempts": prev_attempts + 1,
        "rag_retrieval_status": rag_result.retrieval_status,
        "retrieved_precedents_count": len(rag_result.precedents),
        "retrieved_precedents": [p.model_dump() for p in rag_result.precedents],
        "token_budget_breakdown": token_budget_breakdown,
        "canonical_prompt_engine": canonical_prompt_engine,
        "canonical_request_sha256": canonical_request_sha256,
        "replay_signature": val_res.replay_signature,
        "rule_id": getattr(rule, "id", None) or getattr(rule, "rule_id", None) or getattr(incident, "rule_id", None),
        "rule_name": rule.name if rule else incident.title,
        "severity": incident.severity,
        "evaluated_at": utc_now().isoformat(),
        "evaluated_by_user": username,
        "pilot_id": pilot_context.get("pilot_id") if pilot_context else None,
        "pilot_mode": pilot_context.get("mode") if pilot_context else None,
        "pilot_version": pilot_context.get("pilot_version") if pilot_context else None,
        "prompt_capture_id": getattr(verdict_obj, "prompt_capture_id", None),
        "prompt_execution_id": execution_id,
        "prompt_sha256": getattr(verdict_obj, "prompt_request_sha256", None),
        "prompt_integrity_status": getattr(verdict_obj, "prompt_integrity_status", "UNVERIFIED"),
        "finish_reason": getattr(verdict_obj, "finish_reason", None),
        "requested_max_tokens": getattr(verdict_obj, "requested_max_tokens", None) or reserved_comp_tokens,
        **gov_meta,
    }

    evidence_trace = {
        "contract_id": val_res.contract_id,
        "contract_version": val_res.contract_version,
        "compilation_digest": compiled_policy.compilation_digest,
        "policy_digest": gov_meta.get("active_policy_digest"),
        "preflight_status": preflight.preflight_status,
        "evidence_completeness": val_res.evidence_completeness,
        "grounding_ratio": val_res.grounding_ratio,
        "total_claims_count": val_res.total_claims_count,
        "grounded_claims_count": val_res.grounded_claims_count,
        "unsupported_claims_count": val_res.unsupported_claims_count,
        "detected_contradictions": val_res.detected_contradictions,
        "rag_retrieval_status": rag_result.retrieval_status,
        "retrieved_precedents_count": len(rag_result.precedents),
        "canonical_evidence_count": norm_result.total_evidence_count,
        "validation_status": final_validation_status,
        "validation_reason_codes": final_reason_codes,
        "token_usage_source": token_usage_source,
        "prompt_tokens": p_tokens,
        "completion_tokens": c_tokens,
        "total_tokens": t_tokens,
        "provider_type": actual_provider_type,
        "execution_provenance": verdict_prov["execution_provenance"],
        "model_identifier": verdict_obj.model_identifier,
        "prompt_capture_id": getattr(verdict_obj, "prompt_capture_id", None),
        "prompt_sha256": getattr(verdict_obj, "prompt_request_sha256", None),
        "canonical_prompt_engine": canonical_prompt_engine,
        "canonical_request_sha256": canonical_request_sha256,
    }

    # Record operational learning profile metrics (LIVE executions only; never pollute counters with simulations)
    if rule and db and not is_simulation:
        try:
            from app.services.rule_learning_service import RuleLearningService
            await RuleLearningService.record_verdict_completion(
                db=db,
                rule_id=rule.id,
                customer=getattr(incident, "customer", "DEFAULT") or "DEFAULT",
                effective_verdict=final_auth_verdict,
                is_abstained=(final_auth_verdict == "REQUIRES_ATTENTION"),
                validation_failed=(final_validation_status not in ("VALIDATED", "APPROVED")),
            )
        except Exception as lrn_exc:
            logger.warning(f"Failed updating RuleLearningProfile counter: {lrn_exc}")

    return VerdictPipelineResult(
        verdict_data=verdict_data,
        early_exit=False,
        verdict_obj=verdict_obj,
        trust_res=trust_res,
        val_res=val_res,
        claim_grounding=claim_grounding,
        norm_result=norm_result,
        contract=contract,
        compiled_policy=compiled_policy,
        certification=certification,
        prompt_tokens=p_tokens,
        completion_tokens=c_tokens,
        total_tokens=t_tokens,
        token_usage_source=token_usage_source,
        provider_type_used=actual_provider_type,
        verdict_prov=verdict_prov,
        is_abstained=(final_auth_verdict == "REQUIRES_ATTENTION"),
        effective_verdict=final_auth_verdict,
        proposed_verdict=val_res.proposed_verdict,
        trust_score=int(trust_res.trust_score),
        raw_trust_score=int(trust_res.raw_trust_score),
        evidence_status=trust_res.evidence_status.value,
        escalation_reason=trust_res.escalation_reason or abstention_reason,
        evidence_trace=evidence_trace,
        prompt_capture_id=getattr(verdict_obj, "prompt_capture_id", None),
        prompt_execution_id=execution_id,
        prompt_sha256=getattr(verdict_obj, "prompt_request_sha256", None),
        prompt_integrity_status=getattr(verdict_obj, "prompt_integrity_status", "UNVERIFIED"),
        finish_reason=getattr(verdict_obj, "finish_reason", None),
        requested_max_tokens=getattr(verdict_obj, "requested_max_tokens", None) or reserved_comp_tokens,
    )

