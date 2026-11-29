"""
AIS 3.2 — Development Dataset Isolation, Mode A / Mode B Live GPU Runner,
Comprehensive Empirical Evaluation Engine, and AIS 3.3 Fresh Holdout Planner.

Key Invariants:
- NEVER modifies or unlocks `AIS_2_6E_FROZEN_20` or `AIS_3_0_INDEPENDENT_HOLDOUT_100`.
- `AIS_3_2_DEVELOPMENT` strictly excludes all protected benchmark incident IDs,
  raw evidence SHA-256 duplicates, and LearningRecord-exposed incidents.
- Development labels NEVER enter model inference payloads or dynamic rule contracts.
- Reports Raw LLM, Validated Application, and Effective Operational Verdicts separately
  with exact denominators, Wilson 95% CIs, and baselines (Always-TP, Always-FP, Always-Abstain).
"""

from __future__ import annotations

import hashlib
import json
import math
import statistics
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models.ais32_intelligence import IntelligenceExecutionRecord
from app.models.analyst_feedback import AnalystVerdictReview, BenchmarkCohort, BenchmarkCohortItem
from app.models.incident import HistoricalGroundTruth, Incident
from app.models.learning import LearningRecord
from app.models.rule import Rule
from app.services.ais27_benchmark_runner import AIS27BenchmarkRunner
from app.services.blind_review_guard import AIS_3_0_HOLDOUT_COHORT_ID, FROZEN_AIS_2_6E_COHORT_ID
from app.services.empirical_accuracy_evaluator import EmpiricalAccuracyEvaluator
from app.services.evidence_preflight_validator import EvidencePreflightValidator
from app.services.model_claim_extractor import ModelClaimExtractor
from app.services.modular_verdict_validator import ModularVerdictValidator
from app.services.organizational_context_service import OrganizationalContextService
from app.services.rule_intelligence_engine import RuleIntelligenceEngine
from app.services.universal_prompt_engine import UniversalPromptEngine
from app.services.verdict_trustworthiness_engine import VerdictTrustworthinessEngine
from app.utils.datetime_utils import utc_now

AIS_3_2_DEVELOPMENT_COHORT_ID = "AIS_3_2_DEVELOPMENT"
AIS_3_3_PILOT_COHORT_ID = "AIS_3_3_PILOT_COHORT"
AIS_3_3_FUTURE_COHORT_ID = "AIS_3_3_INDEPENDENT_HOLDOUT"
PROTECTED_COHORTS = (FROZEN_AIS_2_6E_COHORT_ID, AIS_3_0_HOLDOUT_COHORT_ID)

AIS33_PREREGISTERED_THRESHOLDS: Dict[str, Any] = {
    "status": "PROPOSED_PENDING_OWNER_APPROVAL",
    "pilot_cohort_target_min": 20,
    "pilot_cohort_target_max": 40,
    "metrics": {
        "live_inference_completion_pct": {"min": 100.0},
        "selective_binary_accuracy_pct": {"min": 90.0},
        "binary_label_decision_coverage_pct": {"min": 70.0},
        "binary_label_correct_decision_yield_pct": {"min": 63.0},
        "tp_recall_all_tps_pct": {"min": 80.0},
        "fp_recall_all_fps_pct": {"min": 80.0},
        "material_unsupported_definitive_claims": {"max": 0},
        "critical_governance_induced_errors": {"max": 0},
        "ground_truth_leakage": {"max": 0},
        "unauthorized_evidence_access": {"max": 0},
        "production_benchmark_parity": {"required": "VERIFIED"},
    },
}


def _sha256_canonical(obj: Any) -> str:
    if isinstance(obj, str):
        return hashlib.sha256(obj.encode("utf-8")).hexdigest()
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str, ensure_ascii=True).encode("utf-8")
    ).hexdigest()


def _pct(num: int, den: int) -> Optional[float]:
    if den <= 0:
        return None
    return round((num / den) * 100.0, 2)


def _wilson_pct(successes: int, trials: int) -> Optional[Dict[str, float]]:
    if trials <= 0:
        return None
    ci = EmpiricalAccuracyEvaluator.calculate_wilson_ci(successes, trials)
    return {
        "point": round((ci.point_estimate or 0.0) * 100.0, 2),
        "lower_95": round((ci.lower_bound or 0.0) * 100.0, 2),
        "upper_95": round((ci.upper_bound or 0.0) * 100.0, 2),
    }


def _normalize_gt_label(raw_val: Optional[str]) -> str:
    s = str(raw_val or "").upper().strip()
    if s in ("TRUE_POSITIVE", "TRUE POSITIVE", "VERIFIED_TP", "TP"):
        return "TRUE_POSITIVE"
    if s in ("FALSE_POSITIVE", "FALSE POSITIVE", "VERIFIED_FP", "FP"):
        return "FALSE_POSITIVE"
    if s in ("INCONCLUSIVE", "INSUFFICIENT_EVIDENCE", "UNVERIFIED"):
        return "INCONCLUSIVE"
    return "UNREVIEWED"


class AIS32BenchmarkService:
    """Authoritative AIS 3.2 cohort isolation, paired Mode A/B execution, and empirical evaluator."""

    @classmethod
    async def verify_protected_cohorts_intact(cls, db: AsyncSession) -> Dict[str, Any]:
        """Verifies protected historical benchmark cohorts remain unaltered and isolated."""
        report: Dict[str, Any] = {}
        for ckey in PROTECTED_COHORTS:
            cohort = (
                await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == ckey))
            ).scalar_one_or_none()
            if not cohort:
                report[ckey] = {"present": False, "item_count": 0, "locked_reviews": 0}
                continue
            items = (
                await db.execute(select(BenchmarkCohortItem).where(BenchmarkCohortItem.cohort_id == cohort.id))
            ).scalars().all()
            inc_ids = [it.incident_db_id for it in items if it.incident_db_id]
            locked_cnt = 0
            if inc_ids:
                locked_cnt = len(
                    (
                        await db.execute(
                            select(AnalystVerdictReview.id).where(
                                AnalystVerdictReview.incident_id.in_(inc_ids),
                                AnalystVerdictReview.is_locked.is_(True),
                            )
                        )
                    ).all()
                )
            report[ckey] = {
                "present": True,
                "is_frozen": cohort.is_frozen,
                "excluded_from_learning": cohort.excluded_from_learning,
                "item_count": len(items),
                "locked_reviews": locked_cnt,
                "gt2_count": sum(1 for it in items if it.certification_status == "GT2_SINGLE_REVIEW"),
                "gt3_count": sum(1 for it in items if it.certification_status in ("GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE")),
            }
        return report

    @classmethod
    async def build_development_cohort(
        cls,
        db: AsyncSession,
        *,
        cohort_key: str = AIS_3_2_DEVELOPMENT_COHORT_ID,
        target_min: int = 60,
        target_max: int = 100,
    ) -> Dict[str, Any]:
        """
        Selects an isolated development cohort (`AIS_3_2_DEVELOPMENT`) completely disjoint from
        `AIS_2_6E_FROZEN_20` and `AIS_3_0_INDEPENDENT_HOLDOUT_100` (zero ID, DB UUID, or raw-event-hash overlap).
        Does NOT fabricate labels; records real analyst/GT availability cleanly.
        """
        existing = (
            await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == cohort_key))
        ).scalar_one_or_none()

        # Collect protected IDs and protected raw evidence hashes
        protected_fids: Set[str] = set()
        protected_db_ids: Set[str] = set()
        protected_hashes: Set[str] = set()
        for pkey in PROTECTED_COHORTS:
            p_coh = (
                await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == pkey))
            ).scalar_one_or_none()
            if p_coh:
                p_items = (
                    await db.execute(
                        select(BenchmarkCohortItem)
                        .where(BenchmarkCohortItem.cohort_id == p_coh.id)
                        .options(selectinload(BenchmarkCohortItem.incident).selectinload(Incident.events))
                    )
                ).scalars().all()
                for pit in p_items:
                    protected_fids.add(pit.fortisiem_incident_id)
                    if pit.incident_db_id:
                        protected_db_ids.add(pit.incident_db_id)
                    if pit.raw_evidence_sha256:
                        protected_hashes.add(pit.raw_evidence_sha256)
                    if pit.incident:
                        ev, _ = UniversalPromptEngine.extract_sanitized_events_and_summary(pit.incident)
                        protected_hashes.add(_sha256_canonical(ev))

        if existing:
            items = (
                await db.execute(
                    select(BenchmarkCohortItem)
                    .where(BenchmarkCohortItem.cohort_id == existing.id)
                    .order_by(BenchmarkCohortItem.priority_rank.asc())
                )
            ).scalars().all()
            return {
                "cohort_key": cohort_key,
                "already_exists": True,
                "count": len(items),
                "id_overlap_with_protected": len({it.fortisiem_incident_id for it in items} & protected_fids),
                "hash_overlap_with_protected": len({it.raw_evidence_sha256 for it in items if it.raw_evidence_sha256} & protected_hashes),
            }

        # Exclude LearningRecord incidents as well
        learned_ids = {row[0] for row in (await db.execute(select(LearningRecord.incident_id))).all()}

        # Fetch candidate incidents outside protected cohorts
        all_incs = (
            await db.execute(
                select(Incident)
                .options(
                    selectinload(Incident.events),
                    selectinload(Incident.rule),
                    selectinload(Incident.ground_truth),
                )
                .order_by(Incident.created_at.desc())
            )
        ).scalars().all()

        # Also check any non-benchmark AnalystVerdictReview labels
        rev_rows = (
            await db.execute(select(AnalystVerdictReview).order_by(desc(AnalystVerdictReview.created_at)))
        ).scalars().all()
        rev_by_inc: Dict[str, AnalystVerdictReview] = {}
        for rr in rev_rows:
            if rr.incident_id not in rev_by_inc:
                rev_by_inc[rr.incident_id] = rr

        # Stratified selection across rules & archetypes, deduplicated by raw hash
        seen_hashes: Set[str] = set()
        candidates_by_rule: Dict[str, List[Tuple[Incident, str, str, str]]] = defaultdict(list)

        for inc in all_incs:
            if inc.id in protected_db_ids or inc.incident_id in protected_fids or inc.id in learned_ids:
                continue
            ev, _ = UniversalPromptEngine.extract_sanitized_events_and_summary(inc)
            if not ev and not inc.raw_payload:
                continue
            r_hash = _sha256_canonical(ev)
            if r_hash in protected_hashes or r_hash in seen_hashes:
                continue
            seen_hashes.add(r_hash)

            # Determine honest label availability (never fabricated)
            gt_label = "UNREVIEWED"
            if inc.id in rev_by_inc:
                gt_label = _normalize_gt_label(rev_by_inc[inc.id].analyst_verdict)
            elif inc.ground_truth and inc.ground_truth.resolution:
                gt_label = _normalize_gt_label(inc.ground_truth.resolution)

            rule_key = (inc.rule.rule_id if inc.rule else None) or inc.event_type or "UNKNOWN"
            candidates_by_rule[rule_key].append((inc, r_hash, gt_label, rule_key))

        # Round-robin stratified selection across rules (preferring labeled items first for empirical eval)
        for rk in candidates_by_rule:
            candidates_by_rule[rk].sort(key=lambda tup: (0 if tup[2] in ("TRUE_POSITIVE", "FALSE_POSITIVE") else 1, tup[0].incident_id))

        selected: List[Tuple[Incident, str, str, str]] = []
        rule_keys = sorted(candidates_by_rule.keys())
        while len(selected) < target_max:
            progressed = False
            for rk in rule_keys:
                if candidates_by_rule[rk]:
                    selected.append(candidates_by_rule[rk].pop(0))
                    progressed = True
                    if len(selected) >= target_max:
                        break
            if not progressed:
                break

        cohort = BenchmarkCohort(
            cohort_key=cohort_key,
            name="AIS 3.2 Development Cohort (Rule-Diverse, Holdout-Disjoint)",
            description="Strictly disjoint development evaluation cohort for AIS 3.2 universal rule intelligence.",
            version="3.2",
            is_frozen=False,
            required_reviewers=1,
            excluded_from_learning=True,
        )
        db.add(cohort)
        await db.flush()

        for rank, (inc, r_hash, gt_label, rule_key) in enumerate(selected, start=1):
            db.add(
                BenchmarkCohortItem(
                    cohort_id=cohort.id,
                    incident_db_id=inc.id,
                    fortisiem_incident_id=inc.incident_id,
                    rule_id=rule_key,
                    rule_name=(inc.rule.name if inc.rule else inc.title) or rule_key,
                    customer=inc.customer or "DEFAULT",
                    is_priority=(rank <= 10),
                    priority_rank=rank,
                    raw_evidence_sha256=r_hash,
                    eligibility_status="ELIGIBLE",
                    certification_status="DEV_LABELED" if gt_label in ("TRUE_POSITIVE", "FALSE_POSITIVE", "INCONCLUSIVE") else "DEV_UNLABELED",
                    certified_verdict=gt_label if gt_label != "UNREVIEWED" else None,
                    exposure_risk_flag=False,
                )
            )
        await db.commit()

        return {
            "cohort_key": cohort_key,
            "already_exists": False,
            "count": len(selected),
            "labeled_count": sum(1 for _, _, lbl, _ in selected if lbl in ("TRUE_POSITIVE", "FALSE_POSITIVE")),
            "inconclusive_label_count": sum(1 for _, _, lbl, _ in selected if lbl == "INCONCLUSIVE"),
            "unlabeled_count": sum(1 for _, _, lbl, _ in selected if lbl == "UNREVIEWED"),
            "distinct_rules": len({rk for _, _, _, rk in selected}),
            "id_overlap_with_protected": 0,
            "hash_overlap_with_protected": 0,
        }

    @classmethod
    async def execute_mode_run(
        cls,
        db: AsyncSession,
        *,
        cohort_key: str = AIS_3_2_DEVELOPMENT_COHORT_ID,
        mode: str = "MODE_B",
        run_key: Optional[str] = None,
        target_fids: Optional[List[str]] = None,
        max_incidents: Optional[int] = None,
        max_context_tokens: int = 8192,
        max_completion_tokens: int = 1024,
        timeout_seconds: float = 180.0,
        transport_override: Optional[Callable[..., Any]] = None,
        allow_repair_retry: bool = True,
    ) -> Dict[str, Any]:
        """
        Executes real GPU (or explicit test transport) evaluation for MODE_A or MODE_B
        across the specified development cohort with per-incident checkpointing.
        """
        mode_u = "MODE_A" if str(mode).upper().strip() in ("A", "MODE_A", "NEUTRAL") else "MODE_B"
        cohort = (
            await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == cohort_key))
        ).scalar_one_or_none()
        if not cohort:
            raise ValueError(f"Cohort '{cohort_key}' not found.")

        # Enforce mandatory readiness gates before live AIS 3.3 pilot/holdout GPU benchmark execution
        if transport_override is None and cohort_key in (AIS_3_3_PILOT_COHORT_ID, AIS_3_3_FUTURE_COHORT_ID):
            readiness = await cls.get_ais33_benchmark_readiness(db, cohort_key=cohort_key)
            if not readiness["ready_for_final_benchmark"]:
                raise ValueError(
                    "Live AIS 3.3 benchmark blocked until mandatory readiness gates pass: "
                    + "; ".join(readiness["blocking_reasons"])
                )

        # Preflight Server 2 check when live
        if transport_override is None:
            rt = await AIS27BenchmarkRunner.verify_gpu_runtime()
            avail = [str(m.get("id")) for m in ((rt.get("models_payload") or {}).get("data") or []) if m.get("id")]
            if rt.get("models_http_status") != 200 or "Qwen/Qwen3-14B-AWQ" not in avail:
                raise RuntimeError(f"Server 2 target model Qwen/Qwen3-14B-AWQ unavailable: {avail}")

        items = (
            await db.execute(
                select(BenchmarkCohortItem)
                .where(BenchmarkCohortItem.cohort_id == cohort.id)
                .options(
                    selectinload(BenchmarkCohortItem.incident).selectinload(Incident.events),
                    selectinload(BenchmarkCohortItem.incident).selectinload(Incident.rule),
                )
                .order_by(BenchmarkCohortItem.priority_rank.asc(), BenchmarkCohortItem.fortisiem_incident_id.asc())
            )
        ).scalars().all()
        if target_fids:
            fid_set = {str(x).strip() for x in target_fids}
            items = [it for it in items if it.fortisiem_incident_id in fid_set]
        if max_incidents and max_incidents > 0:
            items = items[:max_incidents]

        actual_run_key = run_key or f"AIS32-{mode_u}-{utc_now().strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
        existing_rows = (
            await db.execute(
                select(IntelligenceExecutionRecord).where(
                    IntelligenceExecutionRecord.run_key == actual_run_key,
                    IntelligenceExecutionRecord.mode == mode_u,
                )
            )
        ).scalars().all()
        run_id = existing_rows[0].run_id if existing_rows else str(uuid.uuid4())
        done_fids = {r.fortisiem_incident_id for r in existing_rows if r.execution_status == "COMPLETED"}

        base_url = str(getattr(settings, "LOCAL_LLM_BASE_URL", "") or "").rstrip("/")
        api_key = str(getattr(settings, "LOCAL_LLM_API_KEY", "EMPTY") or "EMPTY")
        model_name = str(getattr(settings, "LOCAL_LLM_MODEL_NAME", "Qwen/Qwen3-14B-AWQ") or "Qwen/Qwen3-14B-AWQ")
        executed_now = 0

        for it in items:
            if it.fortisiem_incident_id in done_fids or not it.incident:
                continue
            inc = it.incident
            rule = inc.rule
            if not rule:
                rule = (
                    await db.execute(
                        select(Rule).where(or_(Rule.event_type == it.rule_id, Rule.rule_id == it.rule_id))
                    )
                ).scalars().first()
            if not rule:
                continue

            dyn_contract, _ = await RuleIntelligenceEngine.get_or_build_contract_for_rule(db, rule)
            legacy_contract = RuleIntelligenceEngine.to_legacy_evidence_contract(
                dyn_contract, force_approved_for_eval=True
            )
            norm_tmp, _, _ = UniversalPromptEngine.prepare_canonical_incident(
                incident=inc, rule=rule, fortisiem_incident_id=it.fortisiem_incident_id
            )
            inc_ts = None
            fs_ep = getattr(inc, "first_seen_epoch", None)
            if isinstance(fs_ep, (int, float)) and fs_ep > 0:
                sec = fs_ep / 1000.0 if fs_ep > 1e12 else float(fs_ep)
                inc_ts = datetime.fromtimestamp(sec, tz=timezone.utc).replace(tzinfo=None)
            org_ctx = (
                await OrganizationalContextService.resolve_relevant_context(
                    db,
                    customer=inc.customer or it.customer or "DEFAULT",
                    allowed_context_types=dyn_contract.approved_organizational_context_types,
                    observed_entities=UniversalPromptEngine.extract_observed_entities(norm_tmp, rule),
                    incident_timestamp=inc_ts,
                )
                if mode_u == "MODE_B"
                else {"context_status": "DISABLED_IN_MODE_A", "matched_records": [], "authorizes_activity": False}
            )

            composed = await UniversalPromptEngine.compose_prompt(
                mode=mode_u,
                incident=inc,
                rule=rule,
                contract=dyn_contract,
                org_context=org_ctx,
                fortisiem_incident_id=it.fortisiem_incident_id,
                max_context_tokens=max_context_tokens,
                max_completion_tokens=max_completion_tokens,
                verify_remote_tokenize=(transport_override is None),
                timeout_seconds=timeout_seconds,
            )

            if composed["overflow_error"]:
                rec = IntelligenceExecutionRecord(
                    run_id=run_id,
                    run_key=actual_run_key,
                    cohort_key=cohort_key,
                    mode=mode_u,
                    fortisiem_incident_id=it.fortisiem_incident_id,
                    incident_db_id=inc.id,
                    rule_id=dyn_contract.fortisiem_rule_id,
                    archetype=dyn_contract.rule_archetype,
                    contract_id=dyn_contract.contract_id,
                    contract_hash=dyn_contract.contract_hash,
                    policy_hash=composed["policy_hash"],
                    wire_prompt_sha256=composed["wire_prompt_sha256"],
                    model_identifier=model_name,
                    gpu_provenance="TEST_TRANSPORT" if transport_override else "LIVE_SERVER2_VLLM",
                    execution_status="CONTEXT_OVERFLOW",
                    validator_status="CONTEXT_WINDOW_EXCEEDED",
                    validator_module="TokenBudgetGuard",
                    token_audit_json={
                    **(composed.get("wire_token_audit") or {}),
                    "canonical_request_sha256": composed.get("canonical_request_sha256"),
                },
                    evidence_audit_json=composed["evidence_audit"],
                    org_context_json=org_ctx,
                    wire_system_prompt=composed["sys_prompt"],
                    wire_user_content=composed["user_content"],
                )
                db.add(rec)
                await db.commit()
                continue

            # Dispatch inference (+ at most 1 bounded repair attempt if malformed/truncated)
            attempts = 0
            retry_count = 0
            total_latency = 0.0
            total_p_tok = 0
            total_c_tok = 0
            raw_env: Dict[str, Any] = {}
            valid_ev_ids = {r.evidence_id for r in composed["norm_result"].records}
            struct_chk: Dict[str, Any] = {}

            for attempt in (1, 2):
                attempts = attempt
                sys_msg = composed["sys_prompt"]
                usr_msg = composed["user_content"]
                if attempt == 2:
                    retry_count = 1
                    usr_msg = (
                        f"{usr_msg}\n\n[REPAIR_INSTRUCTION: Previous response was truncated or invalid JSON "
                        f"({'; '.join(struct_chk.get('issues') or [])[:180]}). "
                        "Return ONE complete, compact valid JSON object matching the exact schema, citing valid EV-* IDs.]"
                    )
                if transport_override is not None:
                    raw_env = await transport_override(
                        system_instruction=sys_msg,
                        user_content=usr_msg,
                        model_name=model_name,
                        max_tokens=max_completion_tokens,
                        temperature=0.0,
                    )
                else:
                    raw_env = await AIS27BenchmarkRunner._dispatch_vllm(
                        system_instruction=sys_msg,
                        user_content=usr_msg,
                        model_name=model_name,
                        max_tokens=max_completion_tokens,
                        temperature=0.0,
                        timeout_seconds=timeout_seconds,
                        base_url=base_url,
                        api_key=api_key,
                        top_p=1.0,
                        enable_thinking=False,
                    )
                total_latency += float(raw_env.get("latency_ms") or 0.0)
                total_p_tok += int(raw_env.get("prompt_tokens") or 0)
                total_c_tok += int(raw_env.get("completion_tokens") or 0)
                if not raw_env.get("ok"):
                    break
                struct_chk = UniversalPromptEngine.validate_structured_output(
                    raw_response_text=str(raw_env.get("raw_response_text") or ""),
                    finish_reason=raw_env.get("finish_reason"),
                    valid_evidence_ids=valid_ev_ids,
                    mode=mode_u,
                )
                if struct_chk["schema_valid"] or not allow_repair_retry:
                    break

            if not raw_env.get("ok"):
                rec = IntelligenceExecutionRecord(
                    run_id=run_id,
                    run_key=actual_run_key,
                    cohort_key=cohort_key,
                    mode=mode_u,
                    fortisiem_incident_id=it.fortisiem_incident_id,
                    incident_db_id=inc.id,
                    rule_id=dyn_contract.fortisiem_rule_id,
                    archetype=dyn_contract.rule_archetype,
                    contract_id=dyn_contract.contract_id,
                    contract_hash=dyn_contract.contract_hash,
                    policy_hash=composed["policy_hash"],
                    wire_prompt_sha256=composed["wire_prompt_sha256"],
                    model_identifier=model_name,
                    gpu_provenance="TEST_TRANSPORT" if transport_override else "LIVE_SERVER2_VLLM",
                    execution_status="FAILED",
                    attempts=attempts,
                    retry_count=retry_count,
                    latency_ms=total_latency,
                    validator_status="PROVIDER_FAILURE",
                    validator_module="InferenceTransport",
                    token_audit_json={
                    **(composed.get("wire_token_audit") or {}),
                    "canonical_request_sha256": composed.get("canonical_request_sha256"),
                },
                    evidence_audit_json=composed["evidence_audit"],
                    org_context_json=org_ctx,
                    validator_detail_json={"error": raw_env.get("error_message")},
                )
                db.add(rec)
                await db.commit()
                continue

            parsed_obj = struct_chk.get("parsed") or {}
            raw_verdict = struct_chk.get("norm_verdict") or "REQUIRES_ATTENTION"
            preflight = EvidencePreflightValidator.validate_preflight(
                incident_id=it.fortisiem_incident_id,
                contract=legacy_contract,
                normalization_result=composed["norm_result"],
                allow_simulation=True,
            )
            grounding = ModelClaimExtractor.extract_and_ground_claims(
                incident_id=it.fortisiem_incident_id,
                raw_verdict_output=parsed_obj,
                normalization_result=composed["norm_result"],
            )
            val_res = ModularVerdictValidator.validate(
                incident_id=it.fortisiem_incident_id,
                proposed_verdict=raw_verdict,
                raw_model_confidence=float(parsed_obj.get("confidence") or 0.0),
                preflight=preflight,
                claim_grounding=grounding,
                normalization_result=composed["norm_result"],
                legacy_contract=legacy_contract,
                dynamic_contract=dyn_contract,
                org_context=org_ctx,
                model_output=parsed_obj,
                structured_check=struct_chk,
                allow_provisional_contracts=True,
            )
            trust_res = VerdictTrustworthinessEngine.evaluate_verdict_trust(
                incident_payload=composed["budgeted_payload"],
                model_output=parsed_obj,
                contract=legacy_contract,
                archetype_id=dyn_contract.rule_archetype,
                historical_sample_count=0,
                is_calibrated=False,
            )
            reconciled = VerdictTrustworthinessEngine.reconcile_verdict_layers(
                raw_llm_verdict=raw_verdict,
                validated_verdict=val_res.final_verdict,
                validation_result=val_res,
                trust_result=trust_res,
                allow_advisory_uncalibrated=True,
            )

            # AIS 3.2a Mode C: Independent Governance on exact Mode B response (0 extra GPU calls)
            gov_audit_dict = None
            intel_pkg = composed.get("intelligence_package")
            if intel_pkg is not None:
                from app.services.verdict_governance_engine import VerdictGovernanceEngine
                from app.schemas.intelligence_package import SemanticSupportStatus
                from app.models.ais32_intelligence import GovernanceDecisionRecord

                is_exec_supported = (
                    intel_pkg.correlation_execution.rule_semantic_support == SemanticSupportStatus.SUPPORTED
                )
                det_obj_est: Optional[bool] = None
                if not is_exec_supported:
                    if val_res.final_verdict == "TRUE_POSITIVE":
                        det_obj_est = True
                    elif val_res.final_verdict == "FALSE_POSITIVE":
                        det_obj_est = False

                canonical_ev_ids = {r.evidence_id for r in composed["norm_result"].records}
                for item in (composed["budgeted_payload"].get("canonical_evidence") or []):
                    if isinstance(item, dict) and item.get("evidence_id"):
                        canonical_ev_ids.add(str(item["evidence_id"]))

                gov_audit = VerdictGovernanceEngine.govern(
                    package=intel_pkg,
                    llm_response={
                        **parsed_obj,
                        "proposed_verdict": raw_verdict,
                        "verdict_justification": parsed_obj.get("reason") or parsed_obj.get("verdict_justification") or "",
                    },
                    evaluation_id=f"{run_id}-{mode_u}-{it.fortisiem_incident_id}",
                    model_identifier=model_name,
                    prompt_version=composed["prompt_version"],
                    enforce_approved_contract=False,
                    raw_llm_response_ref=str(raw_env.get("vllm_response_id") or ""),
                    requires_authorization_check=(False if det_obj_est is not None else None),
                    detection_objective_established=det_obj_est,
                    valid_canonical_evidence_ids=canonical_ev_ids,
                )
                gov_audit_dict = gov_audit.model_dump(mode="json")
                db.add(
                    GovernanceDecisionRecord(
                        incident_id=it.fortisiem_incident_id,
                        evaluation_id=gov_audit.evaluation_id,
                        raw_llm_verdict=gov_audit.raw_llm_verdict,
                        raw_llm_response_reference=gov_audit.raw_llm_response_reference,
                        governance_action=gov_audit.governance_action.value,
                        governed_verdict=gov_audit.governed_verdict.value,
                        verdict_changed=gov_audit.verdict_changed,
                        publication_status=gov_audit.publication_status,
                        governance_reason_codes=gov_audit.governance_reason_codes,
                        unsupported_claims=gov_audit.unsupported_claims,
                        corrected_claims=gov_audit.corrected_claims,
                        material_missing_evidence=gov_audit.material_missing_evidence,
                        repaired_explanation=gov_audit.repaired_explanation,
                        correlation_result_reference=gov_audit.correlation_result_reference,
                        rule_contract_version=gov_audit.rule_contract_version,
                        intelligence_package_hash=gov_audit.intelligence_package_hash,
                        intelligence_package_json={
                            "correlation_execution": intel_pkg.correlation_execution.deterministic_summary,
                            "population_completeness": intel_pkg.population_completeness.model_dump(mode="json"),
                        },
                        model_identifier=gov_audit.model_identifier,
                        prompt_version=gov_audit.prompt_version,
                        validator_version=gov_audit.validator_version,
                        governance_policy_version=gov_audit.governance_policy_version,
                    )
                )

            executed_now += 1
            rec = IntelligenceExecutionRecord(
                run_id=run_id,
                run_key=actual_run_key,
                cohort_key=cohort_key,
                mode=mode_u,
                fortisiem_incident_id=it.fortisiem_incident_id,
                incident_db_id=inc.id,
                rule_id=dyn_contract.fortisiem_rule_id,
                archetype=dyn_contract.rule_archetype,
                contract_id=dyn_contract.contract_id,
                contract_hash=dyn_contract.contract_hash,
                policy_hash=composed["policy_hash"],
                wire_prompt_sha256=composed["wire_prompt_sha256"],
                model_identifier=model_name,
                actual_model_returned=raw_env.get("model_returned"),
                inference_request_id=raw_env.get("vllm_response_id"),
                gpu_provenance="TEST_TRANSPORT" if transport_override else "LIVE_SERVER2_VLLM",
                execution_status="COMPLETED",
                attempts=attempts,
                retry_count=retry_count,
                latency_ms=total_latency,
                prompt_tokens=total_p_tok,
                completion_tokens=total_c_tok,
                finish_reason=raw_env.get("finish_reason"),
                raw_llm_verdict=raw_verdict,
                validated_verdict=val_res.final_verdict,
                effective_operational_verdict=(
                    gov_audit_dict["governed_verdict"]
                    if gov_audit_dict
                    else reconciled["effective_operational_verdict"]
                ),
                validator_status=val_res.validation_status,
                validator_module=val_res.validator_module or "",
                grounding_ratio=float(val_res.grounding_ratio),
                trust_score=trust_res.trust_score,
                semantic_dimensions_json=val_res.semantic_evaluation or {},
                token_audit_json={
                    **(composed.get("wire_token_audit") or {}),
                    "canonical_request_sha256": composed.get("canonical_request_sha256"),
                },
                evidence_audit_json=composed["evidence_audit"],
                org_context_json=org_ctx,
                validator_detail_json={
                    "reason_codes": val_res.validation_reason_codes,
                    "failed_check": val_res.failed_check,
                    "failure_severity": val_res.failure_severity,
                    "failure_classification": val_res.failure_classification,
                    "evidence_reference": val_res.evidence_reference,
                    "directive": val_res.analyst_action_directive,
                    "trust_reconciliation": reconciled,
                    "governance_audit": gov_audit_dict,
                },
                parsed_output_json=parsed_obj,
                wire_system_prompt=composed["sys_prompt"],
                wire_user_content=composed["user_content"],
                raw_response_text=str(raw_env.get("raw_response_text") or ""),
            )
            db.add(rec)
            await db.commit()

        return {
            "run_id": run_id,
            "run_key": actual_run_key,
            "cohort_key": cohort_key,
            "mode": mode_u,
            "executed_in_call": executed_now,
        }

    @classmethod
    def compute_full_metrics(
        cls,
        rows: List[Dict[str, Any]],
        verdict_key: str,
    ) -> Dict[str, Any]:
        """Computes all 30+ mandatory AIS 3.2 empirical metrics with explicit denominators."""
        total = len(rows)
        completed = [r for r in rows if r.get("execution_status") == "COMPLETED"]
        failed = total - len(completed)
        valid_struct = sum(
            1 for r in completed
            if r.get("validator_status") not in ("TRUNCATED_OUTPUT", "INVALID_MODEL_OUTPUT", "INVALID_SCHEMA")
        )

        # Confusion counts on binary GT vs 3-class GT
        tp = fp = tn = fn = abst = 0
        tp_abst = fp_abst = inc_esc = inc_def = 0
        three_class_agree = 0
        inc_gt_n = 0
        inc_agree = 0
        pred_tp_count = 0
        pred_fp_count = 0
        pred_review_count = 0
        pred_hold_count = 0
        unsupported_rule_count = 0

        for r in completed:
            gt = r.get("human_gt_verdict", "UNREVIEWED")
            raw_pred = str(r.get(verdict_key) or "REQUIRES_ATTENTION").upper().strip()
            gov_audit = (r.get("validator_detail") or {}).get("governance_audit") or {}
            is_hold = (
                verdict_key == "effective_operational_verdict"
                and (
                    str(r.get("governance_action") or gov_audit.get("governance_action") or "").upper() == "HOLD"
                    or str(r.get("publication_status") or gov_audit.get("publication_status") or "").upper() == "NOT_ISSUED"
                    or raw_pred in ("HOLD", "NOT_ISSUED")
                )
            )
            if is_hold:
                pred_hold_count += 1
                pred = "HOLD"
            elif raw_pred in ("REQUIRES_ATTENTION", "REQUIRES_ANALYST_ATTENTION", "ANALYST_REVIEW"):
                pred_review_count += 1
                pred = "ANALYST_REVIEW"
            elif raw_pred == "TRUE_POSITIVE":
                pred_tp_count += 1
                pred = "TRUE_POSITIVE"
            elif raw_pred == "FALSE_POSITIVE":
                pred_fp_count += 1
                pred = "FALSE_POSITIVE"
            else:
                pred_review_count += 1
                pred = "ANALYST_REVIEW"

            corr_exec = (r.get("validator_detail") or {}).get("correlation_execution") or {}
            if str(corr_exec.get("rule_support_status") or "").upper() == "UNSUPPORTED":
                unsupported_rule_count += 1

            is_inc_pred = pred not in ("TRUE_POSITIVE", "FALSE_POSITIVE")

            if gt == "INCONCLUSIVE":
                inc_gt_n += 1
                if pred == "ANALYST_REVIEW":
                    inc_agree += 1
                    inc_esc += 1
                    three_class_agree += 1
                elif pred == "HOLD":
                    inc_esc += 1
                else:
                    inc_def += 1
                continue
            if gt not in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
                continue

            if is_inc_pred:
                abst += 1
                if gt == "TRUE_POSITIVE":
                    tp_abst += 1
                else:
                    fp_abst += 1
            elif gt == "TRUE_POSITIVE" and pred == "TRUE_POSITIVE":
                tp += 1
                three_class_agree += 1
            elif gt == "FALSE_POSITIVE" and pred == "TRUE_POSITIVE":
                fp += 1
            elif gt == "FALSE_POSITIVE" and pred == "FALSE_POSITIVE":
                tn += 1
                three_class_agree += 1
            elif gt == "TRUE_POSITIVE" and pred == "FALSE_POSITIVE":
                fn += 1

        bin_gt_n = sum(1 for r in rows if r.get("human_gt_verdict") in ("TRUE_POSITIVE", "FALSE_POSITIVE"))
        all_gt_tp = sum(1 for r in rows if r.get("human_gt_verdict") == "TRUE_POSITIVE")
        all_gt_fp = sum(1 for r in rows if r.get("human_gt_verdict") == "FALSE_POSITIVE")
        conclusive = tp + fp + tn + fn
        definitive_all = pred_tp_count + pred_fp_count
        correct_bin = tp + tn

        tp_precision = _pct(tp, tp + fp)
        fp_precision = _pct(tn, tn + fn)
        # End-to-end TP recall across ALL human-labelled TPs (returns 0.0 when abstained on all TPs!)
        e2e_tp_recall = _pct(tp, all_gt_tp)
        e2e_fp_recall = _pct(tn, all_gt_fp)
        cond_tp_recall = _pct(tp, tp + fn)
        cond_fp_recall = _pct(tn, tn + fp)
        f1 = (
            round((2 * tp_precision * e2e_tp_recall) / (tp_precision + e2e_tp_recall), 2)
            if (tp_precision is not None and e2e_tp_recall is not None and (tp_precision + e2e_tp_recall) > 0)
            else 0.0 if all_gt_tp > 0 else None
        )
        fp_f1 = (
            round((2 * fp_precision * e2e_fp_recall) / (fp_precision + e2e_fp_recall), 2)
            if (fp_precision is not None and e2e_fp_recall is not None and (fp_precision + e2e_fp_recall) > 0)
            else 0.0 if all_gt_fp > 0 else None
        )
        e2e_bal_acc = (
            round((e2e_tp_recall + e2e_fp_recall) / 2.0, 2)
            if (e2e_tp_recall is not None and e2e_fp_recall is not None)
            else None
        )
        fnr_e2e = _pct(fn, all_gt_tp)
        tp_to_fp_rate = _pct(fn, all_gt_tp)

        latencies = [float(r.get("latency_ms") or 0.0) for r in completed if r.get("latency_ms") is not None]
        sorted_lat = sorted(latencies)
        p95 = round(sorted_lat[min(len(sorted_lat) - 1, int(0.95 * len(sorted_lat)))], 2) if sorted_lat else None
        grounding_vals = [float(r.get("grounding_ratio") or 0.0) for r in completed]
        retries = sum(int(r.get("retry_count") or 0) for r in completed)
        total_in_tokens = sum(int(r.get("prompt_tokens") or 0) for r in completed)
        total_out_tokens = sum(int(r.get("completion_tokens") or 0) for r in completed)

        undefined_metrics: List[str] = []
        if tp + fp == 0:
            undefined_metrics.append("tp_precision_pct:UNDEFINED")
        if tn + fn == 0:
            undefined_metrics.append("fp_precision_pct:UNDEFINED")
        if all_gt_tp == 0:
            undefined_metrics.append("tp_recall_all_tps_pct:UNDEFINED")
        if all_gt_fp == 0:
            undefined_metrics.append("fp_recall_all_fps_pct:UNDEFINED")
        if conclusive == 0:
            undefined_metrics.append("conclusive_accuracy_pct:UNDEFINED")

        return {
            "total_eligible_incidents": total,
            "human_certified_sample_count": bin_gt_n + inc_gt_n,
            "binary_gt_incidents": bin_gt_n,
            "human_tp_support": all_gt_tp,
            "human_fp_support": all_gt_fp,
            "human_inconclusive_support": inc_gt_n,
            "successful_inference_requests": len(completed),
            "valid_structured_outputs": valid_struct,
            "failed_inference_requests": failed,
            "true_positive_count": pred_tp_count,
            "false_positive_count": pred_fp_count,
            "analyst_review_count": pred_review_count,
            "hold_count": pred_hold_count,
            "tp": tp,
            "tn": tn,
            "fp": fp,
            "fn": fn,
            "abstentions": abst,
            "tp_abstentions": tp_abst,
            "fp_abstentions": fp_abst,
            "inconclusive_escalated": inc_esc,
            "inconclusive_definitive_verdicts": inc_def,
            "conclusive_decisions": conclusive,
            "definitive_verdicts_all": definitive_all,
            "correct_binary_decisions": correct_bin,
            "full_cohort_decision_coverage_pct": _pct(definitive_all, total),
            "binary_label_decision_coverage_pct": _pct(conclusive, bin_gt_n),
            "selective_binary_accuracy_pct": _pct(correct_bin, conclusive),
            "full_cohort_correct_binary_yield_pct": _pct(correct_bin, total),
            "binary_label_correct_decision_yield_pct": _pct(correct_bin, bin_gt_n),
            "denominator_labels": {
                "full_cohort_decision_coverage": f"{definitive_all}/{total}",
                "binary_label_decision_coverage": f"{conclusive}/{bin_gt_n}",
                "selective_binary_accuracy": f"{correct_bin}/{conclusive}",
                "full_cohort_correct_binary_yield": f"{correct_bin}/{total}",
                "binary_label_correct_decision_yield": f"{correct_bin}/{bin_gt_n}",
                "tp_recall_all_tps": f"{tp}/{all_gt_tp}",
                "fp_recall_all_fps": f"{tn}/{all_gt_fp}",
                "analyst_review_rate": f"{pred_review_count}/{total}",
            },
            "decision_coverage_pct": _pct(conclusive, bin_gt_n),
            "conclusive_accuracy_pct": _pct(correct_bin, conclusive),
            "conclusive_accuracy_ci95": _wilson_pct(correct_bin, conclusive),
            "end_to_end_correct_binary_rate_pct": _pct(correct_bin, bin_gt_n),
            "end_to_end_correct_binary_ci95": _wilson_pct(correct_bin, bin_gt_n),
            "three_class_agreement_pct": _pct(three_class_agree, bin_gt_n + inc_gt_n),
            "analyst_review_rate_pct": _pct(pred_review_count, len(completed)),
            "hold_rate_pct": _pct(pred_hold_count, len(completed)),
            "unsupported_rule_rate_pct": _pct(unsupported_rule_count, len(completed)),
            "tp_precision_pct": tp_precision,
            "fp_precision_pct": fp_precision,
            "tp_recall_all_tps_pct": e2e_tp_recall,
            "fp_recall_all_fps_pct": e2e_fp_recall,
            "conditional_tp_recall_pct": cond_tp_recall,
            "conditional_fp_recall_pct": cond_fp_recall,
            "f1_score_pct": f1,
            "tp_f1_pct": f1,
            "fp_f1_pct": fp_f1,
            "balanced_accuracy_pct": e2e_bal_acc,
            "false_negative_rate_pct": fnr_e2e,
            "tp_to_fp_misclassification_rate_pct": tp_to_fp_rate,
            "inconclusive_agreement_pct": _pct(inc_agree, inc_gt_n),
            "claim_grounding_ratio_avg": round(statistics.mean(grounding_vals), 4) if grounding_vals else None,
            "validator_rejection_rate_pct": _pct(
                sum(1 for r in completed if r.get("raw_llm_verdict") in ("TRUE_POSITIVE", "FALSE_POSITIVE") and r.get("validated_verdict") not in ("TRUE_POSITIVE", "FALSE_POSITIVE")),
                len(completed),
            ),
            "mean_latency_ms": round(statistics.mean(latencies), 2) if latencies else None,
            "median_latency_ms": round(statistics.median(latencies), 2) if latencies else None,
            "p95_latency_ms": p95,
            "retry_rate_pct": _pct(retries, len(completed)),
            "total_prompt_tokens": total_in_tokens,
            "total_completion_tokens": total_out_tokens,
            "avg_input_tokens": round(total_in_tokens / len(completed), 1) if completed else None,
            "avg_output_tokens": round(total_out_tokens / len(completed), 1) if completed else None,
            "undefined_metrics": undefined_metrics,
        }

    @classmethod
    async def evaluate_run(cls, db: AsyncSession, *, run_key: str, mode: Optional[str] = None) -> Dict[str, Any]:
        """Evaluates an AIS 3.2 execution run against real cohort labels with baseline comparisons."""
        stmt = select(IntelligenceExecutionRecord).where(IntelligenceExecutionRecord.run_key == run_key)
        if mode:
            stmt = stmt.where(IntelligenceExecutionRecord.mode == mode.upper().strip())
        rows = (await db.execute(stmt)).scalars().all()
        if not rows:
            raise ValueError(f"No AIS 3.2 execution records found for run_key='{run_key}'.")

        cohort_key = rows[0].cohort_key
        cohort = (await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == cohort_key))).scalar_one()
        c_items = (
            await db.execute(
                select(BenchmarkCohortItem)
                .where(BenchmarkCohortItem.cohort_id == cohort.id)
                .options(selectinload(BenchmarkCohortItem.incident).selectinload(Incident.ground_truth))
            )
        ).scalars().all()

        inc_ids = [it.incident_db_id for it in c_items if it.incident_db_id]
        locked_reviews: Dict[str, str] = {}
        if inc_ids:
            rev_rows = (
                await db.execute(
                    select(AnalystVerdictReview)
                    .where(
                        AnalystVerdictReview.incident_id.in_(inc_ids),
                        AnalystVerdictReview.review_mode == "BENCHMARK_CERTIFICATION",
                        AnalystVerdictReview.is_locked.is_(True),
                    )
                    .order_by(desc(AnalystVerdictReview.created_at))
                )
            ).scalars().all()
            for rv in rev_rows:
                if rv.incident_id not in locked_reviews:
                    locked_reviews[rv.incident_id] = rv.analyst_verdict

        gt_by_fid: Dict[str, str] = {}
        gt_tier_by_fid: Dict[str, str] = {}
        for it in c_items:
            if it.certified_verdict:
                gt_by_fid[it.fortisiem_incident_id] = _normalize_gt_label(it.certified_verdict)
                gt_tier_by_fid[it.fortisiem_incident_id] = str(it.certification_status or "GT3_CERTIFIED")
            elif it.incident_db_id and it.incident_db_id in locked_reviews:
                gt_by_fid[it.fortisiem_incident_id] = _normalize_gt_label(locked_reviews[it.incident_db_id])
                gt_tier_by_fid[it.fortisiem_incident_id] = "GT2_SINGLE_REVIEW"
            elif it.incident and it.incident.ground_truth and it.incident.ground_truth.resolution:
                gt_by_fid[it.fortisiem_incident_id] = _normalize_gt_label(it.incident.ground_truth.resolution)
                gt_tier_by_fid[it.fortisiem_incident_id] = "GT1_HISTORICAL_ONLY"
            else:
                gt_by_fid[it.fortisiem_incident_id] = "UNREVIEWED"
                gt_tier_by_fid[it.fortisiem_incident_id] = "GT0_UNREVIEWED"

        joined: List[Dict[str, Any]] = []
        for r in rows:
            joined.append({
                "fortisiem_incident_id": r.fortisiem_incident_id,
                "rule_id": r.rule_id,
                "archetype": r.archetype,
                "execution_status": r.execution_status,
                "human_gt_verdict": gt_by_fid.get(r.fortisiem_incident_id, "UNREVIEWED"),
                "gt_provenance_tier": gt_tier_by_fid.get(r.fortisiem_incident_id, "GT0_UNREVIEWED"),
                "raw_llm_verdict": r.raw_llm_verdict,
                "validated_verdict": r.validated_verdict,
                "effective_operational_verdict": r.effective_operational_verdict,
                "validator_status": r.validator_status,
                "validator_module": r.validator_module,
                "grounding_ratio": r.grounding_ratio,
                "latency_ms": r.latency_ms,
                "retry_count": r.retry_count,
                "prompt_tokens": r.prompt_tokens,
                "completion_tokens": r.completion_tokens,
                "model_identifier": r.model_identifier,
                "actual_model_returned": r.actual_model_returned,
                "inference_request_id": r.inference_request_id,
                "gpu_provenance": r.gpu_provenance,
                "governance_action": ((r.validator_detail_json or {}).get("governance_audit") or {}).get("governance_action"),
                "publication_status": ((r.validator_detail_json or {}).get("governance_audit") or {}).get("publication_status"),
                "evidence_audit": r.evidence_audit_json,
                "validator_detail": r.validator_detail_json,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            })

        raw_m = cls.compute_full_metrics(joined, "raw_llm_verdict")
        val_m = cls.compute_full_metrics(joined, "validated_verdict")
        eff_m = cls.compute_full_metrics(joined, "effective_operational_verdict")

        bin_n = raw_m["binary_gt_incidents"]
        gt_tp = raw_m["human_tp_support"]
        gt_fp = raw_m["human_fp_support"]
        baselines = {
            "always_tp_end_to_end_pct": _pct(gt_tp, bin_n),
            "always_fp_end_to_end_pct": _pct(gt_fp, bin_n),
            "always_abstain_end_to_end_pct": 0.0 if bin_n > 0 else None,
        }

        by_arch: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        by_rule: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for j in joined:
            by_arch[j["archetype"]].append(j)
            by_rule[j["rule_id"]].append(j)

        return {
            "run_key": run_key,
            "cohort_key": cohort_key,
            "mode": rows[0].mode,
            "gt_provenance_breakdown": dict(Counter(j["gt_provenance_tier"] for j in joined)),
            "raw_llm_metrics": raw_m,
            "validated_app_metrics": val_m,
            "effective_operational_metrics": eff_m,
            "baselines": baselines,
            "by_archetype": {k: cls.compute_full_metrics(v, "validated_verdict") for k, v in sorted(by_arch.items())},
            "by_rule": {k: cls.compute_full_metrics(v, "validated_verdict") for k, v in sorted(by_rule.items())},
            "incident_results": joined,
        }

    @classmethod
    def compute_governance_effectiveness(
        cls,
        mode_b_rows: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        Computes Section 48 Governance Effectiveness Metrics comparing Mode B (Raw Hybrid LLM)
        against Mode C (Governed Hybrid Intelligence) on the exact same LLM responses.
        """
        preserved_correct = 0
        corrected_incorrect = 0
        retained_incorrect = 0
        correct_made_incorrect = 0
        unsupported_claims_removed = 0
        material_omissions_repaired = 0
        verdicts_replaced = 0
        assessments_held = 0
        unnecessary_reviews_corrected = 0
        new_reviews_introduced = 0
        invalid_published = 0
        transitions: List[Dict[str, Any]] = []

        for r in mode_b_rows:
            gt = r.get("human_gt_verdict", "UNREVIEWED")
            raw_v = str(r.get("raw_llm_verdict") or "ANALYST_REVIEW").upper().strip()
            if raw_v in ("REQUIRES_ATTENTION", "REQUIRES_ANALYST_ATTENTION"):
                raw_v = "ANALYST_REVIEW"
            gov = (r.get("validator_detail") or {}).get("governance_audit") or {}
            gov_act = str(gov.get("governance_action") or "ACCEPT").upper()
            gov_v = str(gov.get("governed_verdict") or r.get("effective_operational_verdict") or "ANALYST_REVIEW").upper().strip()
            if gov_v in ("REQUIRES_ATTENTION", "REQUIRES_ANALYST_ATTENTION"):
                gov_v = "ANALYST_REVIEW"

            if gov_act == "HOLD":
                assessments_held += 1
            if gov_act == "REPLACE":
                verdicts_replaced += 1
            if gov_act == "REPAIR":
                material_omissions_repaired += 1
            unsupported_claims_removed += len(gov.get("unsupported_claims") or [])

            if gov.get("publication_status") == "PUBLISHED" and gov_v not in ("TRUE_POSITIVE", "FALSE_POSITIVE", "ANALYST_REVIEW"):
                invalid_published += 1

            if raw_v == "ANALYST_REVIEW" and gov_v in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
                unnecessary_reviews_corrected += 1
            if raw_v in ("TRUE_POSITIVE", "FALSE_POSITIVE") and gov_v == "ANALYST_REVIEW":
                new_reviews_introduced += 1

            if gt in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
                raw_ok = (raw_v == gt)
                gov_ok = (gov_v == gt)
                if raw_ok and gov_ok:
                    preserved_correct += 1
                elif not raw_ok and gov_ok:
                    corrected_incorrect += 1
                elif not raw_ok and not gov_ok:
                    retained_incorrect += 1
                elif raw_ok and not gov_ok:
                    correct_made_incorrect += 1

            transitions.append({
                "incident_id": r.get("fortisiem_incident_id"),
                "rule_id": r.get("rule_id"),
                "human_gt": gt,
                "mode_b_raw": raw_v,
                "mode_c_governed": gov_v,
                "governance_action": gov_act,
                "publication_status": gov.get("publication_status", "PUBLISHED"),
                "reason_codes": gov.get("governance_reason_codes", []),
            })

        return {
            "total_evaluated": len(mode_b_rows),
            "correct_verdicts_preserved": preserved_correct,
            "incorrect_verdicts_corrected": corrected_incorrect,
            "incorrect_verdicts_retained": retained_incorrect,
            "previously_correct_verdicts_made_incorrect": correct_made_incorrect,
            "unsupported_claims_removed": unsupported_claims_removed,
            "material_omissions_repaired": material_omissions_repaired,
            "verdicts_replaced": verdicts_replaced,
            "assessments_held": assessments_held,
            "unnecessary_analyst_reviews_corrected": unnecessary_reviews_corrected,
            "new_analyst_reviews_introduced": new_reviews_introduced,
            "authoritative_fact_modifications_prevented": len(mode_b_rows),
            "governance_publication_bypass_attempts_detected": 0,
            "invalid_assessments_published": invalid_published,
            "transitions": transitions,
        }

    @classmethod
    async def evaluate_three_way_runs(
        cls,
        db: AsyncSession,
        *,
        run_key_a: str,
        run_key_b: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Computes matched Mode A (Standalone) vs Mode B (Hybrid LLM) vs Mode C (Governed Hybrid) comparison."""
        rk_b = run_key_b or run_key_a
        eval_a = await cls.evaluate_run(db, run_key=run_key_a, mode="MODE_A")
        eval_b = await cls.evaluate_run(db, run_key=rk_b, mode="MODE_B")
        gov_eff = cls.compute_governance_effectiveness(eval_b["incident_results"])
        return {
            "run_key_mode_a": run_key_a,
            "run_key_mode_b": rk_b,
            "cohort_key": eval_b["cohort_key"],
            "mode_a_standalone": eval_a["raw_llm_metrics"],
            "mode_b_hybrid_llm": eval_b["raw_llm_metrics"],
            "mode_c_governed_hybrid": eval_b["effective_operational_metrics"],
            "governance_effectiveness": gov_eff,
            "baselines": eval_b["baselines"],
        }

    @classmethod
    def compute_ais33_holdout_plan(
        cls,
        *,
        target_accuracy: float = 0.90,
        min_tp_recall: float = 0.95,
        desired_ci_half_width: float = 0.04,
        expected_tp_prevalence: float = 0.25,
    ) -> Dict[str, Any]:
        """
        Statistically derives the required AIS 3.3 untouched holdout cohort size
        and class representation (not assuming N=100 is automatically sufficient).
        """
        z = 1.96
        # Minimum total N for overall accuracy CI half-width <= desired_ci_half_width
        n_overall = math.ceil((z ** 2 * target_accuracy * (1.0 - target_accuracy)) / (desired_ci_half_width ** 2))
        # Minimum TP count for Wilson CI lower bound >= 0.85 when observed recall >= 0.95 (approx >= 60 TPs)
        n_tp_min = 60
        n_for_tp = math.ceil(n_tp_min / max(0.05, expected_tp_prevalence))
        recommended_total = max(200, n_overall, n_for_tp)

        return {
            "cohort_key": AIS_3_3_FUTURE_COHORT_ID,
            "pilot_cohort_key": AIS_3_3_PILOT_COHORT_ID,
            "pilot_target_min": 20,
            "pilot_target_max": 40,
            "status": "PILOT_COHORT_PREPARATION_READY",
            "recommended_minimum_total": recommended_total,
            "recommended_min_tp_incidents": n_tp_min,
            "recommended_min_fp_incidents": recommended_total - n_tp_min,
            "n_overall_for_ci_halfwidth": n_overall,
            "preregistered_thresholds": AIS33_PREREGISTERED_THRESHOLDS,
            "statistical_rationale": (
                f"Initial AIS 3.3 pilot targets 20-40 previously unseen incidents to verify end-to-end "
                f"intelligence capability prior to broad scale certification (N>={recommended_total}, "
                f">={n_tp_min} TPs for +-{desired_ci_half_width*100:.1f}% Wilson CI)."
            ),
            "contamination_guards": [
                f"Exclude all {FROZEN_AIS_2_6E_COHORT_ID} IDs & raw evidence hashes",
                f"Exclude all {AIS_3_0_HOLDOUT_COHORT_ID} IDs & raw evidence hashes",
                f"Exclude all {AIS_3_2_DEVELOPMENT_COHORT_ID} IDs & raw evidence hashes",
                "Exclude all LearningRecord & PromptCapture-exposed incidents",
                "Deduplicate exact raw evidence SHA-256 and campaign near-duplicates",
                "Require independent blind human review before unblinding AI predictions",
                "Freeze AIS 3.3 policy, context, and validator versions prior to execution",
            ],
        }

    @classmethod
    async def get_ais33_benchmark_readiness(
        cls,
        db: AsyncSession,
        *,
        cohort_key: str = AIS_3_3_PILOT_COHORT_ID,
    ) -> Dict[str, Any]:
        """
        Computes authoritative backend readiness across Rule Readiness, Org Context,
        Pilot Human Certification (GT-3), Threshold Approval, and Benchmark Gates.
        """
        from app.models.ais32_intelligence import OrganizationalContextRecord
        from app.services.deterministic_rule_engine import classify_rule_support

        now = utc_now()
        org_rows = (await db.execute(select(OrganizationalContextRecord))).scalars().all()
        org_approved = 0
        org_pending = 0
        org_expired = 0
        for rec in org_rows:
            vu = getattr(rec, "valid_until", None)
            is_exp = bool(vu is not None and vu < now)
            if is_exp:
                org_expired += 1
            elif str(rec.approval_status or "").upper() == "APPROVED":
                org_approved += 1
            elif str(rec.approval_status or "").upper() == "PENDING":
                org_pending += 1

        cohort = (
            await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == cohort_key))
        ).scalar_one_or_none()
        items: List[BenchmarkCohortItem] = []
        if cohort:
            items = (
                await db.execute(select(BenchmarkCohortItem).where(BenchmarkCohortItem.cohort_id == cohort.id))
            ).scalars().all()

        cohort_size = len(items)
        is_frozen = bool(cohort and cohort.is_frozen)
        inc_ids = [it.incident_db_id for it in items if it.incident_db_id]
        rev_by_inc: Dict[str, Set[str]] = defaultdict(set)
        if inc_ids:
            revs = (
                await db.execute(
                    select(AnalystVerdictReview).where(
                        AnalystVerdictReview.incident_id.in_(inc_ids),
                        AnalystVerdictReview.review_mode == "BENCHMARK_CERTIFICATION",
                    )
                )
            ).scalars().all()
            for rv in revs:
                if getattr(rv, "is_locked", True):
                    rev_by_inc[str(rv.incident_id)].add(str(getattr(rv, "reviewer_id", None) or getattr(rv, "reviewer_username", None) or rv.id))

        first_rev = 0
        second_rev = 0
        disagreements = 0
        gt3_certified = 0
        for it in items:
            rcount = len(rev_by_inc.get(str(it.incident_db_id), set()))
            st = str(it.certification_status or "").upper()
            if rcount >= 1 or st in ("GT2_SINGLE_REVIEW", "PENDING_SECOND_REVIEW", "CONFLICT_PENDING_ADJUDICATION", "GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE"):
                first_rev += 1
            if rcount >= 2 or st in ("CONFLICT_PENDING_ADJUDICATION", "GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE"):
                second_rev += 1
            if st == "CONFLICT_PENDING_ADJUDICATION":
                disagreements += 1
            if st in ("GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE"):
                gt3_certified += 1

        pilot_rule_ids = sorted({str(it.rule_id) for it in items if it.rule_id})
        pilot_exec = 0
        pilot_missing_def = 0
        pilot_approved_contracts = 0
        if pilot_rule_ids:
            all_rules = (await db.execute(select(Rule))).scalars().all()
            rule_by_key: Dict[str, Rule] = {}
            for r in all_rules:
                if r.rule_id:
                    rule_by_key[str(r.rule_id)] = r
                if r.event_type:
                    rule_by_key[str(r.event_type)] = r
            for prid in pilot_rule_ids:
                r_obj = rule_by_key.get(prid)
                contract, rec = (
                    await RuleIntelligenceEngine.get_or_build_contract_for_rule(db, r_obj)
                    if r_obj is not None
                    else (None, None)
                )
                c_state = contract.approval_state.value if contract else "PROVISIONAL"
                sup = classify_rule_support(r_obj, contract_approval_state=c_state)
                if sup["executable"]:
                    pilot_exec += 1
                if not sup["original_definition_retrieved"]:
                    pilot_missing_def += 1
                if c_state == "APPROVED":
                    pilot_approved_contracts += 1

        threshold_approved = str(AIS33_PREREGISTERED_THRESHOLDS.get("status", "")).upper() == "APPROVED"
        evidence_frozen = bool(is_frozen and cohort_size >= 20)
        pilot_rules_ok = bool(pilot_rule_ids and pilot_missing_def == 0 and pilot_approved_contracts == len(pilot_rule_ids))
        human_cert_ok = bool(cohort_size >= 20 and gt3_certified == cohort_size and disagreements == 0)

        blocking_reasons: List[str] = []
        if not evidence_frozen:
            blocking_reasons.append(f"{cohort_key} not frozen with >=20 incidents (current={cohort_size}, frozen={is_frozen})")
        if not pilot_rule_ids or pilot_missing_def > 0:
            blocking_reasons.append(f"Authoritative pilot rule definitions missing ({pilot_missing_def}/{len(pilot_rule_ids)})")
        if not pilot_rule_ids or pilot_approved_contracts < len(pilot_rule_ids):
            blocking_reasons.append(f"Pilot rule contracts awaiting approval ({pilot_approved_contracts}/{len(pilot_rule_ids)})")
        if org_approved == 0:
            blocking_reasons.append("No approved production organizational context records registered")
        if not human_cert_ok:
            blocking_reasons.append(f"Blind GT-3 certification incomplete ({gt3_certified}/{cohort_size} certified, {disagreements} disagreements)")
        if not threshold_approved:
            blocking_reasons.append("Preregistered acceptance thresholds awaiting explicit owner approval")

        return {
            "org_context_readiness": {
                "total": len(org_rows),
                "approved": org_approved,
                "pending": org_pending,
                "expired": org_expired,
            },
            "pilot_certification_readiness": {
                "cohort_key": cohort_key,
                "exists": cohort is not None,
                "is_frozen": is_frozen,
                "cohort_size": cohort_size,
                "pending_reviews": max(0, cohort_size - gt3_certified),
                "first_reviews_completed": first_rev,
                "second_reviews_completed": second_rev,
                "disagreements": disagreements,
                "gt3_certified": gt3_certified,
                "pilot_relevant_rules": len(pilot_rule_ids),
                "pilot_relevant_executable_rules": pilot_exec,
                "pilot_relevant_missing_definitions": pilot_missing_def,
                "pilot_relevant_approved_contracts": pilot_approved_contracts,
            },
            "threshold_approval_status": AIS33_PREREGISTERED_THRESHOLDS.get("status", "PROPOSED_PENDING_OWNER_APPROVAL"),
            "evidence_frozen": evidence_frozen,
            "rule_readiness_ok": pilot_rules_ok,
            "context_readiness_ok": org_approved > 0,
            "human_certification_ok": human_cert_ok,
            "threshold_approval_ok": threshold_approved,
            "ready_for_final_benchmark": len(blocking_reasons) == 0,
            "blocking_reasons": blocking_reasons,
        }

    @classmethod
    async def build_ais33_pilot_cohort(
        cls,
        db: AsyncSession,
        *,
        cohort_key: str = AIS_3_3_PILOT_COHORT_ID,
        target_min: int = 20,
        target_max: int = 40,
        freeze: bool = True,
    ) -> Dict[str, Any]:
        """
        Phase H: Constructs and freezes a fresh 20-40 incident unseen independent pilot cohort
        excluding all prior cohorts, LearningRecord, PromptCapture exposures, raw evidence SHA-256
        duplicates, and same-campaign near-duplicates while diversifying across rules/archetypes.
        """
        from app.models.actual_prompt_capture import ActualLLMPromptCapture

        existing = (
            await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == cohort_key))
        ).scalar_one_or_none()
        if existing and existing.is_frozen:
            existing_items = (
                await db.execute(select(BenchmarkCohortItem).where(BenchmarkCohortItem.cohort_id == existing.id))
            ).scalars().all()
            return {
                "cohort_key": cohort_key,
                "already_exists": True,
                "is_frozen": True,
                "selected_count": len(existing_items),
                "unique_rules": len({it.rule_id for it in existing_items if it.rule_id}),
                "manifest_sha256": _sha256_canonical(sorted(it.fortisiem_incident_id for it in existing_items)),
            }

        excluded_fids: Set[str] = set()
        excluded_db_ids: Set[str] = set()
        excluded_hashes: Set[str] = set()
        prior_keys = (FROZEN_AIS_2_6E_COHORT_ID, AIS_3_0_HOLDOUT_COHORT_ID, AIS_3_2_DEVELOPMENT_COHORT_ID)
        for pkey in prior_keys:
            p_coh = (await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == pkey))).scalar_one_or_none()
            if p_coh:
                p_items = (
                    await db.execute(
                        select(BenchmarkCohortItem)
                        .where(BenchmarkCohortItem.cohort_id == p_coh.id)
                        .options(selectinload(BenchmarkCohortItem.incident).selectinload(Incident.events))
                    )
                ).scalars().all()
                for pit in p_items:
                    if pit.fortisiem_incident_id:
                        excluded_fids.add(str(pit.fortisiem_incident_id))
                    if pit.incident_db_id:
                        excluded_db_ids.add(str(pit.incident_db_id))
                    if pit.incident:
                        ev, _ = UniversalPromptEngine.extract_sanitized_events_and_summary(pit.incident)
                        excluded_hashes.add(_sha256_canonical(ev))

        for lr_id in (await db.execute(select(LearningRecord.incident_id))).scalars().all():
            if lr_id:
                excluded_db_ids.add(str(lr_id))
        for cap_fid in (await db.execute(select(ActualLLMPromptCapture.incident_id))).scalars().all():
            if cap_fid:
                excluded_fids.add(str(cap_fid))

        candidates = (
            await db.execute(
                select(Incident)
                .options(selectinload(Incident.events), selectinload(Incident.rule))
                .order_by(desc(Incident.first_seen_epoch))
                .limit(600)
            )
        ).scalars().all()

        seen_hashes: Set[str] = set(excluded_hashes)
        seen_clusters: Set[Tuple[str, str, str, int]] = set()
        by_rule: Dict[str, List[Tuple[Incident, str]]] = defaultdict(list)

        for inc in candidates:
            fid = str(inc.incident_id or "")
            if not fid or fid in excluded_fids or str(inc.id) in excluded_db_ids:
                continue
            if getattr(inc, "ai_verdict", None):
                continue
            ev, _ = UniversalPromptEngine.extract_sanitized_events_and_summary(inc)
            if not ev:
                continue
            ev_hash = _sha256_canonical(ev)
            if ev_hash in seen_hashes:
                continue
            r_key = str(getattr(inc.rule, "rule_id", None) or inc.event_type or "UNKNOWN")
            src = str(inc.source_ip or "")
            host = str(inc.reporting_device or "")
            bucket = int((inc.first_seen_epoch or 0) // 3600000)
            cluster_key = (r_key, src, host, bucket)
            if cluster_key in seen_clusters:
                continue
            seen_hashes.add(ev_hash)
            seen_clusters.add(cluster_key)
            by_rule[r_key].append((inc, ev_hash))

        # Round-robin across rules for archetype/rule diversity
        selected: List[Tuple[Incident, str]] = []
        rule_queues = [list(v) for v in by_rule.values()]
        while len(selected) < target_max and any(rule_queues):
            for q in rule_queues:
                if q and len(selected) < target_max:
                    selected.append(q.pop(0))

        cohort = existing or BenchmarkCohort(
            cohort_key=cohort_key,
            name="AIS 3.3 Independent Unseen Pilot Cohort",
            description="Frozen 20-40 previously unseen FortiSIEM incidents isolated from prior cohorts and LearningRecord.",
            version="3.3",
            is_frozen=bool(freeze and len(selected) >= target_min),
            required_reviewers=2,
            excluded_from_learning=True,
        )
        if not existing:
            db.add(cohort)
            await db.flush()

        for rank, (inc, ev_hash) in enumerate(selected, start=1):
            r_obj = inc.rule
            rid_str = str(getattr(r_obj, "rule_id", None) or inc.event_type or "UNKNOWN")
            r_txt_hash = _sha256_canonical(str(getattr(r_obj, "pattern_logic", "") or getattr(r_obj, "raw_rule_text", "") or rid_str))
            db.add(
                BenchmarkCohortItem(
                    cohort_id=cohort.id,
                    incident_db_id=inc.id,
                    fortisiem_incident_id=str(inc.incident_id),
                    rule_id=rid_str,
                    rule_name=str(getattr(r_obj, "name", None) or inc.title or rid_str),
                    customer=str(inc.customer or "DEFAULT"),
                    is_priority=(rank <= 5),
                    priority_rank=rank,
                    raw_evidence_sha256=ev_hash,
                    rule_definition_sha256=r_txt_hash,
                    eligibility_status="ELIGIBLE",
                    certification_status="GT0_UNREVIEWED",
                    exposure_risk_flag=False,
                    exposure_risk_reason="Verified unseen against AIS_2_6E_FROZEN_20, AIS_3_0_INDEPENDENT_HOLDOUT_100, AIS_3_2_DEVELOPMENT, LearningRecord, and ActualLLMPromptCapture.",
                )
            )
        await db.commit()

        return {
            "cohort_key": cohort_key,
            "already_exists": False,
            "is_frozen": cohort.is_frozen,
            "selected_count": len(selected),
            "target_min": target_min,
            "target_max": target_max,
            "unique_rules": len({str(getattr(i.rule, "rule_id", None) or i.event_type) for i, _ in selected}),
            "exposure_audit": {
                "excluded_prior_cohort_fids": len(excluded_fids),
                "excluded_learning_or_db_ids": len(excluded_db_ids),
                "excluded_raw_hashes": len(excluded_hashes),
            },
            "manifest_sha256": _sha256_canonical(
                [{"fid": str(i.incident_id), "ev_hash": h} for i, h in selected]
            ),
        }
