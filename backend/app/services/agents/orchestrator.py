"""
AIS 4.2c Phase B — Four-Agent Intelligence Orchestrator.

Coordinates the investigation-centric pipeline:
  INCIDENT_RECEIVED
    -> UNDERSTAND (Agent 1, Deterministic)
    -> INVESTIGATE (Agent 2, Tool-Driven)
    -> VERIFY (Agent 3, Deterministic)
       └── Missing/Conflicting Material Evidence -> Bounded Feedback Loop -> Agent 2 (max_retries, query_budget, time_budget)
    -> ANALYZE (Agent 4, LLM-Assisted via Dynamic Prompt Engine)
    -> VERDICT_GOVERNANCE (Independent Verdict Governance & Modular Validator)
       └── Optional targeted reinvestigation request -> Agent 2 -> Agent 3 -> Agent 4 (bounded)
    -> COMPLETED / ESCALATED

Enforces:
  - Strict tenant isolation
  - Operational publication disabled by default (governance safety invariant)
  - Bounded retries, time budgets, and query budgets (zero infinite loops)
  - Durable FourAgentInvestigationTrace audit trail
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.four_agent import FourAgentInvestigationTrace
from app.models.incident import Incident
from app.models.rule import Rule
from app.schemas.four_agent import (
    FourAgentWorkflowResult,
    StageExecutionTrace,
    WorkflowExecutionStatus,
    WorkflowStageName,
)
from app.schemas.intelligence_package import VerifiedIntelligencePackage
from app.services.agents.agent_analyze import AgentAnalyze
from app.services.agents.agent_investigate import AgentInvestigate
from app.services.agents.agent_understand import AgentUnderstand
from app.services.agents.agent_verify import AgentVerify
from app.services.evidence_preflight_validator import EvidencePreflightValidator
from app.services.model_claim_extractor import ModelClaimExtractor
from app.services.model_provider.base import BaseModelProvider
from app.services.modular_verdict_validator import ModularVerdictValidator
from app.services.rule_intelligence_engine import RuleIntelligenceEngine
from app.services.universal_prompt_engine import UniversalPromptEngine
from app.services.verdict_governance_engine import VerdictGovernanceEngine
from app.utils.datetime_utils import utc_now


class FourAgentOrchestrator:
    """Coordinates Agent 1 -> Agent 2 -> Agent 3 -> Agent 4 -> Independent Verdict Governance."""

    DEFAULT_MAX_RETRIES = 2
    DEFAULT_TIME_BUDGET_SECONDS = 120.0
    DEFAULT_QUERY_BUDGET = 12
    MAX_CONCURRENT_INVESTIGATIONS = 4
    _CONCURRENCY_SEMAPHORES: Dict[int, asyncio.Semaphore] = {}

    @classmethod
    def _get_semaphore(cls) -> asyncio.Semaphore:
        loop_id = id(asyncio.get_running_loop())
        sem = cls._CONCURRENCY_SEMAPHORES.get(loop_id)
        if sem is None:
            sem = asyncio.Semaphore(cls.MAX_CONCURRENT_INVESTIGATIONS)
            if len(cls._CONCURRENCY_SEMAPHORES) > 16:
                cls._CONCURRENCY_SEMAPHORES.clear()
            cls._CONCURRENCY_SEMAPHORES[loop_id] = sem
        return sem

    @classmethod
    async def execute(
        cls,
        db: AsyncSession,
        *,
        incident: Incident,
        rule: Optional[Rule] = None,
        mode: str = "MODE_C",
        candidate_profile: str = "AIS42C-CANDIDATE",
        provider_type: str = "OPENAI_COMPATIBLE",
        provider_instance: Optional[BaseModelProvider] = None,
        allow_live_siem_query: bool = False,
        verify_remote_tokenize: bool = False,
        max_retries: int = DEFAULT_MAX_RETRIES,
        time_budget_seconds: float = DEFAULT_TIME_BUDGET_SECONDS,
        query_budget: int = DEFAULT_QUERY_BUDGET,
        enforce_approved_contract: bool = False,
        persist_trace: bool = True,
    ) -> FourAgentWorkflowResult:
        candidate_profile = candidate_profile or "AIS42H-CANDIDATE"
        async with cls._get_semaphore():
            return await cls._execute_bounded(
                db,
                incident=incident,
                rule=rule,
                mode=mode,
                candidate_profile=candidate_profile,
                provider_type=provider_type,
                provider_instance=provider_instance,
                allow_live_siem_query=allow_live_siem_query,
                verify_remote_tokenize=verify_remote_tokenize,
                max_retries=max_retries,
                time_budget_seconds=time_budget_seconds,
                query_budget=query_budget,
                enforce_approved_contract=enforce_approved_contract,
                persist_trace=persist_trace,
            )

    @classmethod
    async def _execute_bounded(
        cls,
        db: AsyncSession,
        *,
        incident: Incident,
        rule: Optional[Rule] = None,
        mode: str = "MODE_C",
        candidate_profile: str = "AIS42C-CANDIDATE",
        provider_type: str = "OPENAI_COMPATIBLE",
        provider_instance: Optional[BaseModelProvider] = None,
        allow_live_siem_query: bool = False,
        verify_remote_tokenize: bool = False,
        max_retries: int = DEFAULT_MAX_RETRIES,
        time_budget_seconds: float = DEFAULT_TIME_BUDGET_SECONDS,
        query_budget: int = DEFAULT_QUERY_BUDGET,
        enforce_approved_contract: bool = False,
        persist_trace: bool = True,
    ) -> FourAgentWorkflowResult:
        trace_id = f"4AGT-{uuid.uuid4().hex[:12]}"
        t_start = time.perf_counter()
        stage_traces: List[StageExecutionTrace] = []
        inc_id = str(getattr(incident, "incident_id", "") or "UNKNOWN")
        tenant = str(getattr(incident, "customer", None) or "GLOBAL")

        if getattr(incident, "id", None) is not None:
            try:
                from sqlalchemy import inspect as sa_inspect
                st = sa_inspect(incident)
                if getattr(st, "persistent", False) and "events" in getattr(st, "unloaded", set()):
                    await db.refresh(incident, attribute_names=["events"])
            except Exception:
                pass

        def _within_budget(retries: int, queries: int) -> bool:
            elapsed = time.perf_counter() - t_start
            return (retries < max_retries) and (elapsed < time_budget_seconds) and (queries < query_budget)

        # Stage 0: INCIDENT_RECEIVED
        now_iso = utc_now().isoformat()
        stage_traces.append(
            StageExecutionTrace(
                stage=WorkflowStageName.INCIDENT_RECEIVED,
                status=WorkflowExecutionStatus.COMPLETED,
                started_at_utc=now_iso,
                completed_at_utc=now_iso,
                duration_ms=0.0,
                tenant_scope=tenant,
                inputs_summary={"incident_id": inc_id, "event_type": getattr(incident, "event_type", "")},
                outputs_summary={"mode": mode, "candidate_profile": candidate_profile},
                final_stage_decision="ACCEPTED_FOR_INVESTIGATION",
            )
        )

        # Stage 1: AGENT 1 — UNDERSTAND (Deterministic)
        s1_t0 = time.perf_counter()
        s1_start = utc_now().isoformat()
        requirements = await AgentUnderstand.run(
            db,
            incident=incident,
            rule=rule,
            candidate_profile=candidate_profile,
        )
        tenant = requirements.tenant_scope
        stage_traces.append(
            StageExecutionTrace(
                stage=WorkflowStageName.UNDERSTAND,
                status=WorkflowExecutionStatus.COMPLETED,
                started_at_utc=s1_start,
                completed_at_utc=utc_now().isoformat(),
                duration_ms=round((time.perf_counter() - s1_t0) * 1000.0, 2),
                tenant_scope=tenant,
                inputs_summary={"rule_id": requirements.rule_id},
                outputs_summary={
                    "archetype": requirements.archetype,
                    "incident_category": requirements.incident_category.value,
                    "mandatory_conditions": len(requirements.mandatory_conditions),
                    "required_dependencies": requirements.required_dependencies,
                    "certification_status": requirements.certification_status,
                },
                evidence_gaps=list(requirements.known_uncertainties_and_limitations),
                final_stage_decision="REQUIREMENTS_CONTRACT_ISSUED",
            )
        )

        # Fail-closed immediately on invalid tenant scope
        if not requirements.tenant_valid:
            total_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            res = FourAgentWorkflowResult(
                trace_id=trace_id,
                incident_id=inc_id,
                tenant_scope=tenant,
                workflow_state=WorkflowStageName.ESCALATED,
                execution_status=WorkflowExecutionStatus.ESCALATED,
                mode=mode,
                candidate_profile=candidate_profile,
                total_duration_ms=total_ms,
                requirements_contract=requirements,
                stage_traces=stage_traces,
                final_verdict="REQUIRES_ATTENTION",
                publication_status="NOT_ISSUED",
                operational_publication_enabled=False,
                error_summary=f"Tenant isolation check failed for scope '{tenant}'.",
            )
            if persist_trace:
                await cls._persist_trace(db, incident, res)
            return res

        # Load/build DynamicRuleContract for Agent 3/4 & Validator
        if rule is None and getattr(incident, "rule_id", None):
            from sqlalchemy import select
            rule = (await db.execute(select(Rule).where(Rule.id == incident.rule_id))).scalar_one_or_none()
        if rule is not None:
            dyn_contract, _ = await RuleIntelligenceEngine.get_or_build_contract_for_rule(db, rule)
        else:
            dyn_contract = RuleIntelligenceEngine.build_dynamic_contract(
                rule=None,
                semantics=None,
                incident_payload={"event_type": getattr(incident, "event_type", ""), "title": getattr(incident, "title", "")},
            )

        # Stage 2 & 3: INVESTIGATE <-> VERIFY bounded feedback loop
        retry_count = 0
        evidence_bundle = None
        verified_ctx = None
        targeted_reqs = []

        while True:
            s2_t0 = time.perf_counter()
            s2_start = utc_now().isoformat()
            evidence_bundle = await AgentInvestigate.run(
                db,
                incident=incident,
                rule=rule,
                requirements=requirements,
                targeted_requests=targeted_reqs,
                allow_live_siem_query=allow_live_siem_query,
                existing_bundle=evidence_bundle,
            )
            stage_traces.append(
                StageExecutionTrace(
                    stage=WorkflowStageName.INVESTIGATE,
                    status=WorkflowExecutionStatus.COMPLETED,
                    started_at_utc=s2_start,
                    completed_at_utc=utc_now().isoformat(),
                    duration_ms=round((time.perf_counter() - s2_t0) * 1000.0, 2),
                    tenant_scope=tenant,
                    retry_count=retry_count,
                    inputs_summary={"targeted_requests": len(targeted_reqs), "tools_planned": requirements.relevant_investigation_tools},
                    outputs_summary={
                        "availability_class": evidence_bundle.evidence_availability_class.value,
                        "raw_events": len(evidence_bundle.raw_events),
                        "resolved_dependencies": len(evidence_bundle.resolved_dependencies),
                        "unresolved_dependencies": evidence_bundle.unresolved_dependencies,
                        "preservation_snapshot_id": evidence_bundle.preservation_snapshot_id,
                    },
                    evidence_acquired_count=len(evidence_bundle.raw_events) + len(evidence_bundle.provenance_records),
                    evidence_gaps=list(evidence_bundle.unresolved_dependencies) + list(evidence_bundle.limitations),
                    final_stage_decision=f"EVIDENCE_BUNDLE_{evidence_bundle.evidence_availability_class.value}",
                )
            )

            s3_t0 = time.perf_counter()
            s3_start = utc_now().isoformat()
            can_retry = _within_budget(retry_count, evidence_bundle.queries_executed)
            verified_ctx = AgentVerify.run(
                incident=incident,
                rule=rule,
                contract=dyn_contract,
                requirements=requirements,
                bundle=evidence_bundle,
                allow_reinvestigation_request=can_retry and allow_live_siem_query,
            )
            stage_traces.append(
                StageExecutionTrace(
                    stage=WorkflowStageName.VERIFY,
                    status=(
                        WorkflowExecutionStatus.RETRYING
                        if (verified_ctx.requires_reinvestigation and can_retry and allow_live_siem_query)
                        else WorkflowExecutionStatus.COMPLETED
                    ),
                    started_at_utc=s3_start,
                    completed_at_utc=utc_now().isoformat(),
                    duration_ms=round((time.perf_counter() - s3_t0) * 1000.0, 2),
                    tenant_scope=tenant,
                    retry_count=retry_count,
                    inputs_summary={"provenance_count": len(evidence_bundle.provenance_records)},
                    outputs_summary={
                        "sufficiency_state": verified_ctx.sufficiency_state,
                        "supports_definitive": verified_ctx.supports_definitive_verdict,
                        "authorization_state": verified_ctx.authorization_state,
                        "verified_dimensions": verified_ctx.verified_count,
                        "conflicting_dimensions": verified_ctx.conflicting_count,
                    },
                    evidence_gaps=list(verified_ctx.material_gaps),
                    verification_results={
                        d.dimension: d.state.value for d in verified_ctx.dimension_results
                    },
                    final_stage_decision=(
                        "REQUEST_TARGETED_REINVESTIGATION"
                        if (verified_ctx.requires_reinvestigation and can_retry and allow_live_siem_query)
                        else ("VERIFIED_CONTEXT_ISSUED" if verified_ctx.verification_passed else "VERIFIED_WITH_CONFLICTS")
                    ),
                )
            )

            if verified_ctx.requires_reinvestigation and can_retry and allow_live_siem_query and verified_ctx.targeted_requests:
                targeted_reqs = list(verified_ctx.targeted_requests)
                retry_count += 1
                continue
            break

        # Stage 4: AGENT 4 — ANALYZE (LLM-Assisted via Dynamic Prompt Engine)
        s4_t0 = time.perf_counter()
        s4_start = utc_now().isoformat()
        analyze_out, analyze_meta = await AgentAnalyze.run(
            incident=incident,
            rule=rule,
            contract=dyn_contract,
            requirements=requirements,
            evidence_bundle=evidence_bundle,
            verified_context=verified_ctx,
            provider_type=provider_type,
            provider_instance=provider_instance,
            candidate_profile=candidate_profile,
            verify_remote_tokenize=verify_remote_tokenize,
        )
        stage_traces.append(
            StageExecutionTrace(
                stage=WorkflowStageName.ANALYZE,
                status=(
                    WorkflowExecutionStatus.FAILED
                    if analyze_meta.get("inference_failed")
                    else WorkflowExecutionStatus.COMPLETED
                ),
                started_at_utc=s4_start,
                completed_at_utc=utc_now().isoformat(),
                duration_ms=round((time.perf_counter() - s4_t0) * 1000.0, 2),
                tenant_scope=tenant,
                retry_count=retry_count,
                inputs_summary={
                    "dynamic_prompt_version": analyze_out.dynamic_prompt_version,
                    "rule_instruction_cache_key": analyze_out.rule_instruction_cache_key,
                },
                outputs_summary={
                    "proposed_verdict": analyze_out.proposed_verdict,
                    "proposed_confidence": analyze_out.proposed_confidence,
                    "claims_count": len(analyze_out.supporting_claims),
                    "prompt_tokens": analyze_meta.get("prompt_tokens", 0),
                    "completion_tokens": analyze_meta.get("completion_tokens", 0),
                },
                errors_and_recovery=[str(analyze_meta["error"])] if analyze_meta.get("error") else [],
                final_stage_decision=f"PROPOSED_{analyze_out.proposed_verdict}",
            )
        )

        # Stage 5: INDEPENDENT VERDICT GOVERNANCE (Logically independent of Agent 4)
        s5_t0 = time.perf_counter()
        s5_start = utc_now().isoformat()
        composed = analyze_meta.get("composed") or {}
        intel_pkg = VerifiedIntelligencePackage.model_validate(verified_ctx.intelligence_package_dict)
        norm_result = composed.get("norm_result")
        if norm_result is None:
            norm_result, _, _ = UniversalPromptEngine.prepare_canonical_incident(
                incident=incident,
                rule=rule,
                fortisiem_incident_id=inc_id,
                raw_events_override=(evidence_bundle.raw_events if evidence_bundle.raw_events else None),
            )

        legacy_contract = RuleIntelligenceEngine.to_legacy_evidence_contract(
            dyn_contract,
            force_approved_for_eval=not enforce_approved_contract,
        )
        preflight = EvidencePreflightValidator.validate_preflight(
            inc_id, legacy_contract, norm_result, allow_simulation=(provider_type != "OPENAI_COMPATIBLE")
        )
        claim_grounding = ModelClaimExtractor.extract_and_ground_claims(
            incident_id=inc_id,
            raw_verdict_output=analyze_out.raw_llm_payload or analyze_out.model_dump(mode="json"),
            normalization_result=norm_result,
            candidate_grounding=True,
            deterministic_facts=list(intel_pkg.verified_technical_facts),
            resolve_canonical_fields=True,
        )
        validator_res = ModularVerdictValidator.validate(
            incident_id=inc_id,
            proposed_verdict=analyze_out.proposed_verdict,
            raw_model_confidence=analyze_out.proposed_confidence,
            preflight=preflight,
            claim_grounding=claim_grounding,
            normalization_result=norm_result,
            legacy_contract=legacy_contract,
            dynamic_contract=dyn_contract,
            org_context=evidence_bundle.organizational_context,
            model_output=analyze_out.raw_llm_payload or analyze_out.model_dump(mode="json"),
            candidate_profile=candidate_profile,
            deterministic_facts=list(intel_pkg.verified_technical_facts),
        )

        valid_canon_ids = {rec.evidence_id for rec in norm_result.records}
        auth_dim_required = any(
            d.dimension == "ORGANIZATIONAL_AUTHORIZATION" and d.state.value != "NOT_APPLICABLE"
            for d in (verified_ctx.dimension_results or [])
        )
        gov_record = VerdictGovernanceEngine.govern(
            package=intel_pkg,
            llm_response=analyze_out.raw_llm_payload or analyze_out.model_dump(mode="json"),
            model_identifier=str(composed.get("model_name") or "Qwen/Qwen3-14B-AWQ"),
            prompt_version=analyze_out.dynamic_prompt_version,
            enforce_approved_contract=enforce_approved_contract,
            valid_canonical_evidence_ids=valid_canon_ids,
            requires_authorization_check=auth_dim_required,
            finish_reason=analyze_meta.get("finish_reason"),
            structured_check=analyze_meta.get("structured_check"),
            validator_result=validator_res,
            overflow_error=analyze_meta.get("overflow_error"),
            inference_failed=bool(analyze_meta.get("inference_failed")),
            candidate_profile=candidate_profile,
        )

        # Operational verdict publication & automatic closure MUST remain disabled unless explicitly authorized later
        operational_pub_enabled = False
        final_validated = str(validator_res.final_verdict or gov_record.governed_verdict.value)
        final_pub_status = "NOT_ISSUED" if not operational_pub_enabled else gov_record.publication_status

        applied_intel_refs = list(
            (evidence_bundle.organizational_context or {}).get("applied_intelligence_refs") or []
        )
        closure_elig: Dict[str, Any] = {
            "eligible": False,
            "auto_closure_enabled": False,
            "operational_publication_enabled": False,
            "barriers_passed": {},
            "blocking_reasons": ["Automatic incident closure remains disabled."],
        }
        try:
            from app.services.automation_governor import AutomationGovernor
            obs_ents = list((intel_pkg.normalized_evidence_summary or {}).get("observed_ips") or [])
            c_ok, c_barriers, c_failures = await AutomationGovernor.evaluate_auto_closure_eligibility(
                db=db,
                incident_id=inc_id,
                rule_identifier=requirements.rule_id,
                customer=tenant,
                validated_verdict=final_validated,
                trust_score=int(round(float(validator_res.grounding_ratio or 0.0) * 100)),
                confidence=float(analyze_out.proposed_confidence or 0.0),
                has_contradictions=bool(verified_ctx.authoritative_conflicts),
                global_kill_switch=True,
                model_identifier=str(composed.get("model_name") or "Qwen/Qwen3-14B-AWQ"),
                incident_entities=obs_ents,
            )
            closure_elig = {
                "eligible": False,  # Always disabled during Phase 2
                "would_pass_barriers_without_killswitch": bool(c_ok),
                "auto_closure_enabled": False,
                "operational_publication_enabled": operational_pub_enabled,
                "barriers_passed": dict(c_barriers or {}),
                "blocking_reasons": list(c_failures or []),
            }
        except Exception:
            pass

        final_stage = (
            WorkflowStageName.COMPLETED
            if final_validated in ("TRUE_POSITIVE", "FALSE_POSITIVE")
            else WorkflowStageName.ESCALATED
        )

        stage_traces.append(
            StageExecutionTrace(
                stage=WorkflowStageName.VERDICT_GOVERNANCE,
                status=WorkflowExecutionStatus.COMPLETED,
                started_at_utc=s5_start,
                completed_at_utc=utc_now().isoformat(),
                duration_ms=round((time.perf_counter() - s5_t0) * 1000.0, 2),
                tenant_scope=tenant,
                retry_count=retry_count,
                inputs_summary={
                    "proposed_verdict": analyze_out.proposed_verdict,
                    "validator_status": validator_res.validation_status,
                    "grounding_ratio": validator_res.grounding_ratio,
                },
                outputs_summary={
                    "governance_action": gov_record.governance_action.value,
                    "governed_verdict": gov_record.governed_verdict.value,
                    "validated_verdict": final_validated,
                    "publication_status": final_pub_status,
                    "operational_publication_enabled": operational_pub_enabled,
                },
                verification_results={
                    "validator_reason_codes": list(validator_res.validation_reason_codes),
                    "governance_reason_codes": list(gov_record.governance_reason_codes),
                },
                final_stage_decision=f"{gov_record.governance_action.value}->{final_validated}",
            )
        )

        total_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        wf_result = FourAgentWorkflowResult(
            trace_id=trace_id,
            incident_id=inc_id,
            tenant_scope=tenant,
            workflow_state=final_stage,
            execution_status=(
                WorkflowExecutionStatus.COMPLETED
                if final_stage == WorkflowStageName.COMPLETED
                else WorkflowExecutionStatus.ESCALATED
            ),
            mode=mode,
            candidate_profile=candidate_profile,
            retry_count=retry_count,
            query_count=evidence_bundle.queries_executed,
            total_duration_ms=total_ms,
            requirements_contract=requirements,
            evidence_bundle=evidence_bundle,
            verified_context=verified_ctx,
            analyze_output=analyze_out,
            governance_decision=gov_record.model_dump(mode="json"),
            validator_summary={
                "validation_status": validator_res.validation_status,
                "final_verdict": validator_res.final_verdict,
                "grounding_ratio": validator_res.grounding_ratio,
                "reason_codes": list(validator_res.validation_reason_codes),
                "failed_check": validator_res.failed_check,
                "failure_classification": validator_res.failure_classification,
                "validator_module": validator_res.validator_module,
            },
            stage_traces=stage_traces,
            final_verdict=final_validated,
            publication_status=final_pub_status,
            operational_publication_enabled=operational_pub_enabled,
            applied_intelligence_refs=applied_intel_refs,
            closure_eligibility=closure_elig,
            error_summary=analyze_meta.get("error"),
        )

        if persist_trace:
            await cls._persist_trace(db, incident, wf_result)

        return wf_result

    @classmethod
    async def _persist_trace(
        cls,
        db: AsyncSession,
        incident: Incident,
        result: FourAgentWorkflowResult,
    ) -> None:
        row = FourAgentInvestigationTrace(
            id=str(uuid.uuid4()),
            trace_id=result.trace_id,
            incident_db_id=getattr(incident, "id", None),
            fortisiem_incident_id=result.incident_id,
            customer=result.tenant_scope,
            workflow_state=result.workflow_state.value,
            execution_status=result.execution_status.value,
            mode=result.mode,
            candidate_profile=result.candidate_profile,
            dynamic_prompt_version=(
                result.analyze_output.dynamic_prompt_version if result.analyze_output else ""
            ),
            retry_count=result.retry_count,
            query_count=result.query_count,
            total_duration_ms=result.total_duration_ms,
            final_verdict=result.final_verdict,
            publication_status=result.publication_status,
            error_summary=result.error_summary,
            stage_traces_json=[s.model_dump(mode="json") for s in result.stage_traces],
            understand_contract_json=(
                result.requirements_contract.model_dump(mode="json")
                if result.requirements_contract
                else {}
            ),
            investigate_bundle_json=(
                {
                    "evidence_availability_class": result.evidence_bundle.evidence_availability_class.value,
                    "availability_detail": result.evidence_bundle.availability_detail,
                    "preservation_snapshot_id": result.evidence_bundle.preservation_snapshot_id,
                    "preservation_snapshot_sha256": result.evidence_bundle.preservation_snapshot_sha256,
                    "raw_event_count": len(result.evidence_bundle.raw_events),
                    "resolved_dependencies": list(result.evidence_bundle.resolved_dependencies.keys()),
                    "unresolved_dependencies": list(result.evidence_bundle.unresolved_dependencies),
                    "tools_invoked": list(result.evidence_bundle.tools_invoked),
                    "provenance_records": [
                        p.model_dump(mode="json") for p in result.evidence_bundle.provenance_records
                    ],
                }
                if result.evidence_bundle
                else {}
            ),
            verify_context_json=(
                {
                    "verification_passed": result.verified_context.verification_passed,
                    "sufficiency_state": result.verified_context.sufficiency_state,
                    "supports_definitive_verdict": result.verified_context.supports_definitive_verdict,
                    "authorization_state": result.verified_context.authorization_state,
                    "material_gaps": list(result.verified_context.material_gaps),
                    "non_material_gaps": list(result.verified_context.non_material_gaps),
                    "authoritative_conflicts": list(result.verified_context.authoritative_conflicts),
                    "dimension_results": [
                        d.model_dump(mode="json") for d in result.verified_context.dimension_results
                    ],
                    "context_sha256": result.verified_context.context_sha256,
                }
                if result.verified_context
                else {}
            ),
            analyze_output_json=(
                result.analyze_output.model_dump(mode="json") if result.analyze_output else {}
            ),
            governance_output_json={
                "governance_decision": result.governance_decision,
                "validator_summary": result.validator_summary,
                "applied_intelligence_refs": list(result.applied_intelligence_refs or []),
                "closure_eligibility": dict(result.closure_eligibility or {}),
                "raw_llm_verdict": result.analyze_output.proposed_verdict if result.analyze_output else None,
                "evidence_sufficiency_result": result.verified_context.sufficiency_state if result.verified_context else None,
                "final_governed_verdict": result.final_verdict,
            },
        )
        db.add(row)
        await db.flush()
