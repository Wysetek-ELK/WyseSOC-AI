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

import asyncio
import contextlib
import gc
import hashlib
import json
import math
import statistics
import uuid
import weakref
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models.ais32_intelligence import IntelligenceExecutionRecord
from app.models.analyst_feedback import AnalystVerdictReview, BenchmarkCohort, BenchmarkCohortItem
from app.models.audit import AuditLog
from app.models.incident import HistoricalGroundTruth, Incident
from app.models.learning import LearningRecord
from app.models.rule import Rule
from app.services.intelligence_package_builder import IntelligencePackageBuilder
from app.services.ais27_benchmark_runner import AIS27BenchmarkRunner
from app.services.blind_review_guard import AIS_3_0_HOLDOUT_COHORT_ID, FROZEN_AIS_2_6E_COHORT_ID
from app.services.empirical_accuracy_evaluator import EmpiricalAccuracyEvaluator
from app.services.evidence_preflight_validator import EvidencePreflightValidator
from app.services.historical_ground_truth_validator import HistoricalGroundTruthValidator
from app.services.llm_config_service import LLMConfigService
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
AIS_4_1_DEV20_COHORT_ID = "AIS_4_1_DEV20"
AIS_4_2_FRESH_HOLDOUT_COHORT_ID = "AIS_4_2_INDEPENDENT_HOLDOUT"
PROTECTED_COHORTS = (FROZEN_AIS_2_6E_COHORT_ID, AIS_3_0_HOLDOUT_COHORT_ID, AIS_3_3_PILOT_COHORT_ID)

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
        "inconclusive_definitive_verdict_max_pct": {"max": 0.0},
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

    _RUN_LOCKS: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock]" = weakref.WeakKeyDictionary()
    _ACTIVE_GPU_BENCHMARK_RUNS: int = 0
    _MAX_CONCURRENT_GPU_BENCHMARK_RUNS: int = 0
    _REDIS_GPU_LOCK_KEY = "ais32:gpu_benchmark:active_lock"

    @classmethod
    def _get_run_lock(cls) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        lock = cls._RUN_LOCKS.get(loop)
        if lock is None:
            lock = asyncio.Lock()
            cls._RUN_LOCKS[loop] = lock
        return lock

    @classmethod
    @contextlib.asynccontextmanager
    async def acquire_sequential_gpu_slot(
        cls,
        *,
        run_key: str,
        mode: str,
        use_redis_lock: bool = True,
        max_wait_seconds: float = 3600.0,
    ):
        """
        Application-level sequential GPU execution guard preventing overlapping benchmark runs
        across both asyncio tasks in the same worker and separate worker processes via Redis.
        """
        async with cls._get_run_lock():
            redis_client = None
            lock_token = f"{run_key}:{mode}:{uuid.uuid4().hex}"
            if use_redis_lock:
                try:
                    import redis  # type: ignore
                    redis_client = redis.from_url(settings.REDIS_URL, decode_responses=True, socket_connect_timeout=1.0)
                    deadline = asyncio.get_running_loop().time() + max_wait_seconds
                    while not redis_client.set(cls._REDIS_GPU_LOCK_KEY, lock_token, nx=True, ex=600):
                        if asyncio.get_running_loop().time() >= deadline:
                            raise RuntimeError(
                                f"Sequential GPU benchmark lock timeout waiting for active run to finish ({cls._REDIS_GPU_LOCK_KEY})."
                            )
                        await asyncio.sleep(1.5)
                except RuntimeError:
                    raise
                except Exception:
                    redis_client = None

            cls._ACTIVE_GPU_BENCHMARK_RUNS += 1
            if cls._ACTIVE_GPU_BENCHMARK_RUNS > cls._MAX_CONCURRENT_GPU_BENCHMARK_RUNS:
                cls._MAX_CONCURRENT_GPU_BENCHMARK_RUNS = cls._ACTIVE_GPU_BENCHMARK_RUNS
            try:
                yield
            finally:
                cls._ACTIVE_GPU_BENCHMARK_RUNS = max(0, cls._ACTIVE_GPU_BENCHMARK_RUNS - 1)
                if redis_client is not None:
                    try:
                        if redis_client.get(cls._REDIS_GPU_LOCK_KEY) == lock_token:
                            redis_client.delete(cls._REDIS_GPU_LOCK_KEY)
                    except Exception:
                        pass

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

    @staticmethod
    def classify_historical_gt_provenance(
        inc: Optional[Incident],
        *,
        treat_unverified_as_diagnostic: bool = False,
    ) -> Tuple[str, str, Dict[str, Any]]:
        """
        Classifies historical ground-truth resolution provenance without mutating stored labels.
        ML-generated or unverified closures (missing/placeholder cleared_user or reason) are
        never promoted as human-verified ground truth (`scored_gt_label == 'UNREVIEWED'`).
        """
        gt = getattr(inc, "ground_truth", None) if inc is not None else None
        if not gt or not getattr(gt, "resolution", None):
            return "UNREVIEWED", "GT0_UNREVIEWED", {"raw_label": None, "is_ml_generated": False}

        raw_label = _normalize_gt_label(gt.resolution)
        is_ml = bool(getattr(gt, "is_ml_generated", False))
        cleared_user = str(getattr(gt, "cleared_user", "") or "").strip()
        cleared_reason = str(getattr(gt, "cleared_reason", "") or "").strip()
        placeholder_users = {"", "unknown", "system", "auto", "ml", "siem", "fortisiem", "n/a", "none", "test"}
        placeholder_reasons = {"", "test", "auto", "ml", "n/a", "none"}

        is_auto_text = HistoricalGroundTruthValidator.detect_automated_or_ml_text(
            cleared_reason=cleared_reason,
            cleared_user=cleared_user,
        )
        detail = {
            "raw_label": raw_label,
            "is_ml_generated": is_ml,
            "cleared_user": cleared_user,
            "cleared_reason": cleared_reason,
        }
        if is_ml or is_auto_text:
            return "UNREVIEWED", "ML_OR_HEURISTIC_CLOSURE", detail
        if cleared_user.lower() in placeholder_users or cleared_reason.lower() in placeholder_reasons:
            tier = "DEV_DIAGNOSTIC" if treat_unverified_as_diagnostic else "UNVERIFIED_HISTORICAL_CLOSURE"
            return "UNREVIEWED", tier, detail
        return raw_label, "GT1_HISTORICAL_ONLY", detail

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

            # Determine honest human ground-truth label availability (exclude heuristic/ML/unverified closures)
            gt_label = "UNREVIEWED"
            if inc.id in rev_by_inc:
                gt_label = _normalize_gt_label(rev_by_inc[inc.id].analyst_verdict)
            else:
                gt_label, _, _ = cls.classify_historical_gt_provenance(inc)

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
        max_context_tokens: Optional[int] = None,
        max_completion_tokens: Optional[int] = None,
        timeout_seconds: float = 180.0,
        transport_override: Optional[Callable[..., Any]] = None,
        allow_repair_retry: bool = True,
        allow_provisional_gt2: bool = False,
        response_format: Optional[Dict[str, Any]] = None,
        candidate_profile: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Executes real GPU (or explicit test transport) evaluation for MODE_A or MODE_B
        across the specified development cohort with per-incident checkpointing.
        Uses shared LLMConfigService.resolve_runtime_token_budget() for production parity.
        """
        mode_u = (
            "MODE_A"
            if str(mode).upper().strip() in ("A", "MODE_A", "NEUTRAL")
            else ("MODE_C" if str(mode).upper().strip() in ("C", "MODE_C", "FOUR_AGENT") else "MODE_B")
        )
        model_name = str(getattr(settings, "LOCAL_LLM_MODEL_NAME", "Qwen/Qwen3-14B-AWQ") or "Qwen/Qwen3-14B-AWQ")
        shared_budget = LLMConfigService.resolve_runtime_token_budget(
            model_name=model_name,
            max_context_override=max_context_tokens,
            max_completion_override=max_completion_tokens,
        )
        eff_max_context = shared_budget["effective_max_context"]
        eff_max_completion = shared_budget["reserved_completion_tokens"]
        eff_target_input = shared_budget["target_input_budget"]
        cohort = (
            await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == cohort_key))
        ).scalar_one_or_none()
        if not cohort:
            raise ValueError(f"Cohort '{cohort_key}' not found.")

        # Enforce mandatory readiness gates before live AIS 3.3 pilot/holdout or Cycle 5 (AIS 3.0) GPU execution
        if transport_override is None and cohort_key in (
            AIS_3_3_PILOT_COHORT_ID,
            AIS_3_3_FUTURE_COHORT_ID,
            AIS_3_0_HOLDOUT_COHORT_ID,
        ):
            readiness = await cls.get_ais33_benchmark_readiness(db, cohort_key=cohort_key)
            if cohort_key == AIS_3_0_HOLDOUT_COHORT_ID:
                cycle5_blockers: List[str] = []
                if not readiness.get("threshold_approval_ok"):
                    cycle5_blockers.append("Cycle 5 acceptance thresholds awaiting explicit Administrator/SOC Lead approval")
                if not readiness.get("evidence_frozen"):
                    cycle5_blockers.append(
                        f"{cohort_key} is not frozen with >=20 incidents"
                    )
                if not allow_provisional_gt2 and not readiness.get("human_certification_ok"):
                    pilot_cert = readiness.get("pilot_certification_readiness") or {}
                    cycle5_blockers.append(
                        f"Blind GT-3 certification incomplete ({pilot_cert.get('gt3_certified', 0)}/{pilot_cert.get('cohort_size', 0)} certified, {pilot_cert.get('disagreements', 0)} conflicts)"
                    )
                if cycle5_blockers:
                    raise PermissionError(
                        "Live Cycle 5 holdout benchmark blocked until mandatory governance gates pass: "
                        + "; ".join(cycle5_blockers)
                    )
            if not allow_provisional_gt2:
                if cohort_key != AIS_3_0_HOLDOUT_COHORT_ID and not readiness["ready_for_final_benchmark"]:
                    raise ValueError(
                        "Live AIS 3.3 benchmark blocked until mandatory readiness gates pass: "
                        + "; ".join(readiness["blocking_reasons"])
                    )
            else:
                if not cohort.is_frozen:
                    raise ValueError("Provisional GT-2 benchmark blocked: cohort must remain frozen.")
                p_items = (
                    await db.execute(select(BenchmarkCohortItem).where(BenchmarkCohortItem.cohort_id == cohort.id))
                ).scalars().all()
                unreviewed = [
                    it.fortisiem_incident_id for it in p_items
                    if str(it.certification_status or "").upper() not in ("GT2_SINGLE_REVIEW", "GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE")
                ]
                if not p_items or unreviewed:
                    raise ValueError(
                        f"Provisional GT-2 benchmark blocked: {len(unreviewed)} cohort items still lack human ground-truth certification (GT-2/GT-3)."
                    )
                provisional_blockers: List[str] = []
                if not readiness.get("evidence_frozen"):
                    provisional_blockers.append("cohort membership is not frozen with >=20 items")
                if cohort_key != AIS_3_0_HOLDOUT_COHORT_ID:
                    if not readiness.get("rule_readiness_ok"):
                        provisional_blockers.append("pilot rule definitions or approved contracts incomplete")
                    if not readiness.get("context_readiness_ok"):
                        provisional_blockers.append("no approved production organizational context records registered")
                if not readiness.get("threshold_approval_ok"):
                    provisional_blockers.append("owner acceptance thresholds awaiting explicit approval")
                if provisional_blockers:
                    raise ValueError(
                        "Provisional GT-2 benchmark blocked until mandatory readiness gates pass: "
                        + "; ".join(provisional_blockers)
                    )

        actual_run_key = run_key or f"AIS32-{mode_u}-{utc_now().strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
        async with cls.acquire_sequential_gpu_slot(
            run_key=actual_run_key,
            mode=mode_u,
            use_redis_lock=(transport_override is None),
        ):
            return await cls._execute_mode_run_locked(
                db=db,
                cohort=cohort,
                cohort_key=cohort_key,
                mode_u=mode_u,
                actual_run_key=actual_run_key,
                model_name=model_name,
                eff_max_context=eff_max_context,
                eff_max_completion=eff_max_completion,
                eff_target_input=eff_target_input,
                target_fids=target_fids,
                max_incidents=max_incidents,
                timeout_seconds=timeout_seconds,
                transport_override=transport_override,
                allow_repair_retry=allow_repair_retry,
                response_format=response_format,
                candidate_profile=candidate_profile,
            )

    @classmethod
    async def _execute_mode_run_locked(
        cls,
        *,
        db: AsyncSession,
        cohort: BenchmarkCohort,
        cohort_key: str,
        mode_u: str,
        actual_run_key: str,
        model_name: str,
        eff_max_context: int,
        eff_max_completion: int,
        eff_target_input: int,
        target_fids: Optional[List[str]],
        max_incidents: Optional[int],
        timeout_seconds: float,
        transport_override: Optional[Callable[..., Any]],
        allow_repair_retry: bool,
        response_format: Optional[Dict[str, Any]],
        candidate_profile: Optional[str],
    ) -> Dict[str, Any]:
        # Preflight Server 2 check when live
        if transport_override is None:
            rt = await AIS27BenchmarkRunner.verify_gpu_runtime()
            avail = [str(m.get("id")) for m in ((rt.get("models_payload") or {}).get("data") or []) if m.get("id")]
            if rt.get("models_http_status") != 200 or "Qwen/Qwen3-14B-AWQ" not in avail:
                raise RuntimeError(f"Server 2 target model Qwen/Qwen3-14B-AWQ unavailable: {avail}")

        # Load only lightweight cohort item metadata upfront so 20-incident event payloads do
        # not stay resident across the entire sequential benchmark session (fixes Server 1 RSS growth).
        raw_items = (
            await db.execute(
                select(
                    BenchmarkCohortItem.fortisiem_incident_id,
                    BenchmarkCohortItem.incident_db_id,
                    BenchmarkCohortItem.rule_id,
                    BenchmarkCohortItem.customer,
                )
                .where(BenchmarkCohortItem.cohort_id == cohort.id)
                .order_by(BenchmarkCohortItem.priority_rank.asc(), BenchmarkCohortItem.fortisiem_incident_id.asc())
            )
        ).all()
        items_meta = [
            {
                "fid": str(row.fortisiem_incident_id),
                "inc_db_id": row.incident_db_id,
                "rule_id": row.rule_id,
                "customer": row.customer,
            }
            for row in raw_items
            if row.incident_db_id is not None
        ]
        if target_fids:
            fid_set = {str(x).strip() for x in target_fids}
            items_meta = [it for it in items_meta if it["fid"] in fid_set]
        if max_incidents and max_incidents > 0:
            items_meta = items_meta[:max_incidents]

        existing_rows = (
            await db.execute(
                select(
                    IntelligenceExecutionRecord.run_id,
                    IntelligenceExecutionRecord.fortisiem_incident_id,
                    IntelligenceExecutionRecord.execution_status,
                ).where(
                    IntelligenceExecutionRecord.run_key == actual_run_key,
                    IntelligenceExecutionRecord.mode == mode_u,
                )
            )
        ).all()
        run_id = existing_rows[0].run_id if existing_rows else str(uuid.uuid4())
        done_fids = {r.fortisiem_incident_id for r in existing_rows if r.execution_status == "COMPLETED"}

        base_url = str(getattr(settings, "LOCAL_LLM_BASE_URL", "") or "").rstrip("/")
        api_key = str(getattr(settings, "LOCAL_LLM_API_KEY", "EMPTY") or "EMPTY")
        executed_now = 0

        for it_meta in items_meta:
            fid = it_meta["fid"]
            if fid in done_fids:
                continue
            already_completed = (
                await db.execute(
                    select(IntelligenceExecutionRecord.id).where(
                        IntelligenceExecutionRecord.run_key == actual_run_key,
                        IntelligenceExecutionRecord.mode == mode_u,
                        IntelligenceExecutionRecord.fortisiem_incident_id == fid,
                        IntelligenceExecutionRecord.execution_status == "COMPLETED",
                    )
                )
            ).scalar_one_or_none()
            if already_completed is not None:
                done_fids.add(fid)
                continue
            # Remove any prior failed/overflow attempt for this (run_key, mode, fid) before retrying
            stale_prior = (
                await db.execute(
                    select(IntelligenceExecutionRecord).where(
                        IntelligenceExecutionRecord.run_key == actual_run_key,
                        IntelligenceExecutionRecord.mode == mode_u,
                        IntelligenceExecutionRecord.fortisiem_incident_id == fid,
                        IntelligenceExecutionRecord.execution_status != "COMPLETED",
                    )
                )
            ).scalars().all()
            if stale_prior:
                for sp_row in stale_prior:
                    await db.delete(sp_row)
                await db.flush()
            inc = (
                await db.execute(
                    select(Incident)
                    .where(Incident.id == it_meta["inc_db_id"])
                    .options(selectinload(Incident.events), selectinload(Incident.rule))
                )
            ).scalar_one_or_none()
            if not inc:
                continue
            rule = inc.rule
            if not rule and it_meta["rule_id"]:
                rule = (
                    await db.execute(
                        select(Rule).where(or_(Rule.event_type == it_meta["rule_id"], Rule.rule_id == it_meta["rule_id"]))
                    )
                ).scalars().first()
            if not rule:
                db.expunge_all()
                continue

            dyn_contract, _ = await RuleIntelligenceEngine.get_or_build_contract_for_rule(db, rule)
            legacy_contract = RuleIntelligenceEngine.to_legacy_evidence_contract(
                dyn_contract, force_approved_for_eval=True
            )
            norm_tmp, _, _ = UniversalPromptEngine.prepare_canonical_incident(
                incident=inc, rule=rule, fortisiem_incident_id=fid
            )
            inc_ts = None
            fs_ep = getattr(inc, "first_seen_epoch", None)
            if isinstance(fs_ep, (int, float)) and fs_ep > 0:
                sec = fs_ep / 1000.0 if fs_ep > 1e12 else float(fs_ep)
                inc_ts = datetime.fromtimestamp(sec, tz=timezone.utc).replace(tzinfo=None)
            reqs_c = bundle_c = vctx_c = pkg_c = None
            if mode_u == "MODE_C":
                from app.services.agents.agent_investigate import AgentInvestigate
                from app.services.agents.agent_understand import AgentUnderstand
                from app.services.agents.agent_verify import AgentVerify
                from app.services.agents.dynamic_prompt_engine import DynamicPromptEngine
                from app.schemas.intelligence_package import VerifiedIntelligencePackage

                eff_prof = candidate_profile or "AIS42H-CANDIDATE"
                candidate_profile = eff_prof
                reqs_c = await AgentUnderstand.run(db, incident=inc, rule=rule, candidate_profile=eff_prof)
                bundle_c = await AgentInvestigate.run(
                    db,
                    incident=inc,
                    rule=rule,
                    requirements=reqs_c,
                    allow_live_siem_query=False,
                )
                vctx_c = AgentVerify.run(
                    incident=inc,
                    rule=rule,
                    contract=dyn_contract,
                    requirements=reqs_c,
                    bundle=bundle_c,
                    allow_reinvestigation_request=False,
                )
                org_ctx = bundle_c.organizational_context
                pkg_c = VerifiedIntelligencePackage.model_validate(vctx_c.intelligence_package_dict)
                composed = await DynamicPromptEngine.assemble_prompt(
                    incident=inc,
                    rule=rule,
                    contract=dyn_contract,
                    requirements=reqs_c,
                    evidence_bundle=bundle_c,
                    verified_context=vctx_c,
                    prebuilt_intel_package=pkg_c,
                    max_context_tokens=eff_max_context,
                    max_completion_tokens=eff_max_completion,
                    target_input_budget=eff_target_input,
                    verify_remote_tokenize=(transport_override is None),
                    candidate_profile=eff_prof,
                )
            else:
                org_ctx = (
                    await OrganizationalContextService.resolve_relevant_context(
                        db,
                        customer=inc.customer or it_meta["customer"] or "DEFAULT",
                        allowed_context_types=dyn_contract.approved_organizational_context_types,
                        observed_entities=UniversalPromptEngine.extract_observed_entities(norm_tmp, rule),
                        incident_timestamp=inc_ts,
                    )
                    if (mode_u == "MODE_B" and candidate_profile != "AIS42-ABLATION-B-DET")
                    else {
                        "context_status": "DISABLED_IN_ABLATION_B_DET" if candidate_profile == "AIS42-ABLATION-B-DET" else "DISABLED_IN_MODE_A",
                        "matched_records": [],
                        "authorizes_activity": False,
                    }
                )

                fsi_deps, fsi_hist_ver_status, fsi_rule_prov = (
                    await IntelligencePackageBuilder.load_fsi_rule_context(db, inc, rule)
                    if (mode_u == "MODE_B" and candidate_profile != "AIS42-ABLATION-C-ORG")
                    else ({}, None, None)
                )
                composed = await UniversalPromptEngine.compose_prompt(
                    mode=mode_u,
                    incident=inc,
                    rule=rule,
                    contract=dyn_contract,
                    org_context=org_ctx,
                    fortisiem_incident_id=fid,
                    max_context_tokens=eff_max_context,
                    max_completion_tokens=eff_max_completion,
                    target_input_budget=eff_target_input,
                    verify_remote_tokenize=(transport_override is None),
                    timeout_seconds=timeout_seconds,
                    resolved_dependencies=fsi_deps,
                    historical_version_status=fsi_hist_ver_status,
                    rule_provenance=fsi_rule_prov,
                    candidate_profile=candidate_profile,
                )

            if composed["overflow_error"]:
                rec = IntelligenceExecutionRecord(
                    run_id=run_id,
                    run_key=actual_run_key,
                    cohort_key=cohort_key,
                    mode=mode_u,
                    fortisiem_incident_id=fid,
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
                    validator_detail_json={
                        "upstream_failure": True,
                        "budget_rejection": True,
                        "error": composed["overflow_error"],
                        "governance_eligible": False,
                        "governance_action": "NOT_APPLICABLE_UPSTREAM_FAILURE",
                        "publication_status": "NOT_ISSUED",
                        "operational_routing_fallback": "ANALYST_REVIEW_REQUIRED",
                        "reason_codes": ["CONTEXT_WINDOW_EXCEEDED"],
                    },
                    wire_system_prompt=composed["sys_prompt"],
                    wire_user_content=composed["user_content"],
                )
                db.add(rec)
                await db.commit()
                db.expunge_all()
                del rec, inc, rule, composed, norm_tmp
                gc.collect()
                continue

            # Dispatch inference (+ at most 1 bounded corrective retry if malformed/truncated or C3 evidence-format error)
            is_raw_ablation = candidate_profile == "AIS42-ABLATION-A-RAW"
            use_c3 = bool(candidate_profile and not is_raw_ablation and (str(candidate_profile).startswith("AIS42") or str(candidate_profile).startswith("AIS41-C3-") or str(candidate_profile).startswith(("AIS41-C4-", "AIS41-C4A-", "AIS41-C4B-", "AIS41-C4C-", "AIS41-C4D-", "AIS41-C4E-", "AIS41-C4F-"))))
            is_stage_c_legacy = candidate_profile == "AIS41-C4B-STAGEC"
            use_val_c1 = (
                use_c3
                or bool(candidate_profile and str(candidate_profile).startswith("AIS41-C2-"))
                or candidate_profile in ("AIS41-C1-EXP3-VALIDATOR", "AIS41-C1-CANDIDATE")
            )
            intel_pkg_for_facts = composed.get("intelligence_package")
            det_facts_c1 = (
                list(intel_pkg_for_facts.verified_technical_facts)
                if intel_pkg_for_facts is not None
                else None
            )
            attempts = 0
            retry_count = 0
            total_latency = 0.0
            total_p_tok = 0
            total_c_tok = 0
            raw_env: Dict[str, Any] = {}
            valid_ev_ids = {r.evidence_id for r in composed["norm_result"].records}
            struct_chk: Dict[str, Any] = {}
            grounding = None
            evidence_repair_diag: Optional[str] = None
            attempt_audit: Dict[str, Any] = {
                "first_attempt_valid": None,
                "first_attempt_truncated": False,
                "first_attempt_finish_reason": None,
                "first_attempt_completion_tokens": 0,
                "first_attempt_prompt_tokens": 0,
                "final_attempt_valid": None,
                "final_attempt_truncated": False,
                "final_finish_reason": None,
                "reasoning_tokens": None,
                "thinking_enabled": False,
                "has_think_tags": False,
                "attempt_usage": [],
                "inference_request_ids": [],
                "evidence_repair_triggered": False,
            }
            attempt1_wire_tokens = int((composed.get("wire_token_audit") or {}).get("token_count") or 0)

            for attempt in (1, 2):
                attempts = attempt
                sys_msg = composed["sys_prompt"]
                usr_msg = composed["user_content"]
                attempt_max_tok = eff_max_completion
                if attempt == 2:
                    retry_count = 1
                    is_trunc_1 = bool(attempt_audit["first_attempt_truncated"])
                    if evidence_repair_diag:
                        repair_suffix = (
                            f"\n\n[EVIDENCE_FORMAT_REPAIR: {evidence_repair_diag} "
                            "Return ONE complete valid JSON object using exact canonical field names (never FACT-*/EV-* in 'field'), "
                            "exact EV-*/FACT-DIST-* IDs, and exact Key:Count distribution entries without 'etc.' or ellipsis.]"
                        )
                    elif is_trunc_1:
                        repair_suffix = (
                            "\n\n[CORRECTIVE RETRY — OUTPUT TRUNCATED/INVALID: "
                            "Keep reason <= 40 words, rule_criteria_assessment <= 20 words, "
                            "recommended_action <= 20 words, max 1-2 short supporting_claims (<= 14 words), "
                            "analyst_questions=[]. Return ONE complete valid JSON object ending cleanly with }.]"
                        )
                    else:
                        repair_suffix = f"\n\n[REPAIR_INSTRUCTION: Previous response was invalid JSON ({'; '.join(struct_chk.get('issues') or [])[:150]}). Return ONE complete valid JSON object citing valid EV-* IDs.]"
                    candidate_usr = f"{usr_msg}{repair_suffix}"
                    # Check token headroom before retry so prompt + completion never exceeds effective context
                    from app.services.tokenizer_service import ModelTokenizerService
                    est_retry_wire = ModelTokenizerService.count_wire_prompt_tokens(sys_msg, candidate_usr, model_name)
                    if is_trunc_1:
                        # Grant extra completion budget ONLY within verified context headroom
                        safe_headroom = max(0, eff_max_context - est_retry_wire - 96)
                        if safe_headroom > eff_max_completion:
                            attempt_max_tok = min(max(eff_max_completion, 1280), safe_headroom)
                    if est_retry_wire + attempt_max_tok > eff_max_context:
                        # Skip overflowing retry suffix and keep original prompt with concise system reminder
                        candidate_usr = usr_msg
                        attempt_max_tok = min(attempt_max_tok, max(256, eff_max_context - attempt1_wire_tokens - 64))
                    usr_msg = candidate_usr

                if transport_override is not None:
                    raw_env = await transport_override(
                        system_instruction=sys_msg,
                        user_content=usr_msg,
                        model_name=model_name,
                        max_tokens=attempt_max_tok,
                        temperature=0.0,
                    )
                else:
                    raw_env = await AIS27BenchmarkRunner._dispatch_vllm(
                        system_instruction=sys_msg,
                        user_content=usr_msg,
                        model_name=model_name,
                        max_tokens=attempt_max_tok,
                        temperature=0.0,
                        timeout_seconds=timeout_seconds,
                        base_url=base_url,
                        api_key=api_key,
                        top_p=1.0,
                        enable_thinking=False,
                        response_format=response_format,
                    )
                att_p = int(raw_env.get("prompt_tokens") or 0)
                att_c = int(raw_env.get("completion_tokens") or 0)
                total_latency += float(raw_env.get("latency_ms") or 0.0)
                total_p_tok += att_p
                total_c_tok += att_c
                if raw_env.get("vllm_response_id"):
                    attempt_audit["inference_request_ids"].append(str(raw_env.get("vllm_response_id")))
                if raw_env.get("reasoning_tokens") is not None:
                    attempt_audit["reasoning_tokens"] = raw_env.get("reasoning_tokens")
                attempt_audit["has_think_tags"] = bool(attempt_audit["has_think_tags"] or raw_env.get("has_think_tags"))
                if not raw_env.get("ok"):
                    err_type = str(raw_env.get("error_type") or "PROVIDER_FAILURE")
                    http_st = raw_env.get("http_status")
                    attempt_audit["attempt_usage"].append({
                        "attempt": attempt,
                        "ok": False,
                        "prompt_tokens": att_p,
                        "completion_tokens": att_c,
                        "total_tokens": att_p + att_c,
                        "finish_reason": err_type,
                        "http_status": http_st,
                        "latency_ms": raw_env.get("latency_ms"),
                        "error_message": str(raw_env.get("error_message") or "")[:240],
                        "inference_request_id": raw_env.get("vllm_response_id"),
                    })
                    if attempt == 1:
                        attempt_audit["first_attempt_valid"] = False
                        attempt_audit["first_attempt_finish_reason"] = err_type
                        attempt_audit["first_attempt_prompt_tokens"] = att_p
                        attempt_audit["first_attempt_completion_tokens"] = att_c
                    attempt_audit["final_attempt_valid"] = False
                    attempt_audit["final_finish_reason"] = err_type
                    is_transient_err = (
                        err_type in ("ReadTimeout", "ConnectTimeout", "PoolTimeout", "RemoteProtocolError", "TimeoutException")
                        or http_st in (429, 502, 503, 504)
                    )
                    if attempt == 1 and allow_repair_retry and is_transient_err:
                        if transport_override is None:
                            await asyncio.sleep(2.0)
                        continue
                    break
                struct_chk = UniversalPromptEngine.validate_structured_output(
                    raw_response_text=str(raw_env.get("raw_response_text") or ""),
                    finish_reason=raw_env.get("finish_reason"),
                    valid_evidence_ids=valid_ev_ids,
                    mode=mode_u,
                )
                is_trunc_now = bool(struct_chk.get("truncated_output") or str(raw_env.get("finish_reason") or "").lower() == "length")
                attempt_audit["attempt_usage"].append({
                    "attempt": attempt,
                    "ok": True,
                    "prompt_tokens": att_p,
                    "completion_tokens": att_c,
                    "total_tokens": att_p + att_c,
                    "reserved_completion_tokens": attempt_max_tok,
                    "finish_reason": raw_env.get("finish_reason"),
                    "schema_valid": bool(struct_chk.get("schema_valid")),
                    "truncated": is_trunc_now,
                    "inference_request_id": raw_env.get("vllm_response_id"),
                })
                if attempt == 1:
                    attempt_audit["first_attempt_valid"] = bool(struct_chk.get("schema_valid"))
                    attempt_audit["first_attempt_truncated"] = is_trunc_now
                    attempt_audit["first_attempt_finish_reason"] = raw_env.get("finish_reason")
                    attempt_audit["first_attempt_completion_tokens"] = att_c
                    attempt_audit["first_attempt_prompt_tokens"] = att_p
                attempt_audit["final_attempt_valid"] = bool(struct_chk.get("schema_valid"))
                attempt_audit["final_attempt_truncated"] = is_trunc_now
                attempt_audit["final_finish_reason"] = raw_env.get("finish_reason")

                if struct_chk["schema_valid"]:
                    parsed_now = struct_chk.get("parsed") or {}
                    grounding = ModelClaimExtractor.extract_and_ground_claims(
                        incident_id=fid,
                        raw_verdict_output=parsed_now,
                        normalization_result=composed["norm_result"],
                        candidate_grounding=use_val_c1,
                        deterministic_facts=det_facts_c1,
                        resolve_canonical_fields=use_c3,
                    )
                    if (
                        use_c3
                        and attempt == 1
                        and allow_repair_retry
                        and grounding.unsupported_claims > 0
                        and str(struct_chk.get("norm_verdict") or "") in ("TRUE_POSITIVE", "FALSE_POSITIVE")
                    ):
                        fmt_issues = [
                            d for d in (grounding.unsupported_claim_details or [])
                            if d.get("grounding_status") in ("EVIDENCE_VALUE_MISMATCH", "EVIDENCE_REFERENCE_NOT_FOUND", "FIELD_MAPPING_CONFLICT")
                        ]
                        if fmt_issues:
                            evidence_repair_diag = "; ".join(
                                f"{d.get('field')}={d.get('asserted_value')!r}: {d.get('reason')}"
                                for d in fmt_issues[:2]
                            )[:260]
                            attempt_audit["evidence_repair_triggered"] = True
                            attempt_audit["first_attempt_raw_response"] = str(raw_env.get("raw_response_text") or "")
                            attempt_audit["first_attempt_parsed_output"] = parsed_now
                            attempt_audit["first_attempt_grounding_issues"] = fmt_issues
                            continue
                    break
                if not allow_repair_retry:
                    break

            if not raw_env.get("ok"):
                att_usages = attempt_audit.get("attempt_usage") or []
                max_req_p_tok = max((int(a.get("prompt_tokens") or 0) for a in att_usages), default=total_p_tok)
                max_req_c_tok = max((int(a.get("completion_tokens") or 0) for a in att_usages), default=total_c_tok)
                max_req_total_tok = max((int(a.get("total_tokens") or 0) for a in att_usages), default=(total_p_tok + total_c_tok))
                rec = IntelligenceExecutionRecord(
                    run_id=run_id,
                    run_key=actual_run_key,
                    cohort_key=cohort_key,
                    mode=mode_u,
                    fortisiem_incident_id=fid,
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
                    prompt_tokens=total_p_tok,
                    completion_tokens=total_c_tok,
                    finish_reason=raw_env.get("error_type") or "PROVIDER_FAILURE",
                    validator_status="PROVIDER_FAILURE",
                    validator_module="InferenceTransport",
                    token_audit_json={
                        **(composed.get("wire_token_audit") or {}),
                        "canonical_request_sha256": composed.get("canonical_request_sha256"),
                        "provider_prompt_tokens_attempt1": attempt_audit.get("first_attempt_prompt_tokens"),
                        "provider_completion_tokens_attempt1": attempt_audit.get("first_attempt_completion_tokens"),
                        "provider_prompt_tokens_final": int(raw_env.get("prompt_tokens") or 0),
                        "provider_completion_tokens_final": int(raw_env.get("completion_tokens") or 0),
                        "max_single_request_prompt_tokens": max_req_p_tok,
                        "max_single_request_completion_tokens": max_req_c_tok,
                        "max_single_request_total_tokens": max_req_total_tok,
                        "cumulative_prompt_tokens": total_p_tok,
                        "cumulative_completion_tokens": total_c_tok,
                        "model_context_limit": eff_max_context,
                        "inference_request_ids": attempt_audit.get("inference_request_ids") or [],
                        "attempt_usage": att_usages,
                    },
                    evidence_audit_json=composed["evidence_audit"],
                    org_context_json=org_ctx,
                    validator_detail_json={
                        "upstream_failure": True,
                        "budget_rejection": False,
                        "error_type": raw_env.get("error_type"),
                        "http_status": raw_env.get("http_status"),
                        "error": raw_env.get("error_message"),
                        "attempt_audit": attempt_audit,
                        "candidate_profile": candidate_profile,
                        "prompt_version": composed.get("prompt_version"),
                        "governance_eligible": False,
                        "governance_action": "NOT_APPLICABLE_UPSTREAM_FAILURE",
                        "publication_status": "NOT_ISSUED",
                        "operational_routing_fallback": "ANALYST_REVIEW_REQUIRED",
                        "reason_codes": ["PROVIDER_FAILURE"],
                    },
                )
                db.add(rec)
                await db.commit()
                db.expunge_all()
                del rec, inc, rule, composed, norm_tmp
                gc.collect()
                continue

            parsed_obj = struct_chk.get("parsed") or {}
            raw_verdict = struct_chk.get("norm_verdict") or "REQUIRES_ATTENTION"
            if mode_u == "MODE_C" and pkg_c is not None:
                from app.services.agents.agent_analyze import _derive_supporting_claims_if_missing

                parsed_obj = _derive_supporting_claims_if_missing(
                    raw_parsed=parsed_obj,
                    intel_pkg=pkg_c,
                    rule_id=dyn_contract.fortisiem_rule_id,
                    norm_result=composed["norm_result"],
                )
                grounding = None  # Re-extract claims using derived canonical claims if applicable
            preflight = EvidencePreflightValidator.validate_preflight(
                incident_id=fid,
                contract=legacy_contract,
                normalization_result=composed["norm_result"],
                allow_simulation=True,
            )
            if grounding is None:
                grounding = ModelClaimExtractor.extract_and_ground_claims(
                    incident_id=fid,
                    raw_verdict_output=parsed_obj,
                    normalization_result=composed["norm_result"],
                    candidate_grounding=use_val_c1,
                    deterministic_facts=det_facts_c1,
                    resolve_canonical_fields=(use_c3 and not is_stage_c_legacy),
                )
            val_res = ModularVerdictValidator.validate(
                incident_id=fid,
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
                candidate_profile=candidate_profile,
                deterministic_facts=det_facts_c1,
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
                intel_package=composed.get("intelligence_package"),
                org_context=org_ctx,
                contract=dyn_contract,
                unresolved_dependencies=bool(
                    composed.get("intelligence_package")
                    and composed["intelligence_package"].correlation_execution.unresolved_dependencies
                ),
            )

            # AIS 3.2a Mode C: Independent Governance on exact Mode B response (0 extra GPU calls)
            gov_audit_dict = None
            intel_pkg = composed.get("intelligence_package")
            if intel_pkg is not None:
                from app.services.verdict_governance_engine import VerdictGovernanceEngine
                from app.models.ais32_intelligence import GovernanceDecisionRecord

                # Do NOT let LLM/validator output bypass deterministic governance for non-executable rules;
                # leave detection_objective_established and requires_authorization_check to independent evidence/policy.
                canonical_ev_ids = {r.evidence_id for r in composed["norm_result"].records}
                for item in (composed["budgeted_payload"].get("canonical_evidence") or []):
                    if isinstance(item, dict) and item.get("evidence_id"):
                        canonical_ev_ids.add(str(item["evidence_id"]))

                auth_dim_required = (
                    any(
                        d.dimension == "ORGANIZATIONAL_AUTHORIZATION" and d.state.value != "NOT_APPLICABLE"
                        for d in (vctx_c.dimension_results or [])
                    )
                    if mode_u == "MODE_C" and vctx_c is not None
                    else None
                )
                gov_audit = VerdictGovernanceEngine.govern(
                    package=intel_pkg,
                    llm_response={
                        **parsed_obj,
                        "proposed_verdict": raw_verdict,
                        "verdict_justification": parsed_obj.get("reason") or parsed_obj.get("verdict_justification") or "",
                    },
                    evaluation_id=f"{run_id}-{mode_u}-{fid}",
                    model_identifier=model_name,
                    prompt_version=composed["prompt_version"],
                    enforce_approved_contract=False,
                    raw_llm_response_ref=str(raw_env.get("vllm_response_id") or ""),
                    requires_authorization_check=auth_dim_required,
                    detection_objective_established=None,
                    valid_canonical_evidence_ids=canonical_ev_ids,
                    finish_reason=raw_env.get("finish_reason"),
                    structured_check=struct_chk,
                    validator_result=val_res,
                    evidence_audit=composed.get("evidence_audit"),
                    overflow_error=composed.get("overflow_error"),
                    execution_provenance_verified=bool(raw_env.get("ok")),
                    candidate_profile=candidate_profile,
                )
                gov_audit_dict = gov_audit.model_dump(mode="json")
                if candidate_profile:
                    # Section 13: Record behavioral shadow assessment separately from unchanged operational governance
                    gov_codes = set(gov_audit_dict.get("governance_reason_codes") or [])
                    replay_uncertain_only = bool(
                        gov_codes & {"HISTORICAL_RULE_VERSION_UNVERIFIED", "UNRESOLVED_RULE_DEPENDENCIES", "UNSUPPORTED_RULE_SEMANTICS"}
                    )
                    shadow_verdict = (
                        val_res.final_verdict
                        if (val_res.is_decisive_accepted and val_res.final_verdict in ("TRUE_POSITIVE", "FALSE_POSITIVE") and replay_uncertain_only)
                        else gov_audit_dict["governed_verdict"]
                    )
                    gov_audit_dict["behavioral_shadow_assessment"] = {
                        "mode": "DEVELOPMENT_SHADOW",
                        "publication_status": "NOT_PUBLISHED_SHADOW_ONLY",
                        "shadow_verdict": shadow_verdict,
                        "rule_replay_uncertainty_codes": sorted(gov_codes & {"HISTORICAL_RULE_VERSION_UNVERIFIED", "UNRESOLVED_RULE_DEPENDENCIES", "UNSUPPORTED_RULE_SEMANTICS", "AUTHORIZATION_MATERIALLY_UNRESOLVED"}),
                        "validator_decisive_accepted": bool(val_res.is_decisive_accepted),
                    }
                db.add(
                    GovernanceDecisionRecord(
                        incident_id=fid,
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
            att_usages = attempt_audit.get("attempt_usage") or []
            max_req_p_tok = max((int(a.get("prompt_tokens") or 0) for a in att_usages), default=total_p_tok)
            max_req_c_tok = max((int(a.get("completion_tokens") or 0) for a in att_usages), default=total_c_tok)
            max_req_total_tok = max((int(a.get("total_tokens") or 0) for a in att_usages), default=(total_p_tok + total_c_tok))
            rec = IntelligenceExecutionRecord(
                run_id=run_id,
                run_key=actual_run_key,
                cohort_key=cohort_key,
                mode=mode_u,
                fortisiem_incident_id=fid,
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
                    "provider_prompt_tokens_attempt1": attempt_audit.get("first_attempt_prompt_tokens"),
                    "provider_completion_tokens_attempt1": attempt_audit.get("first_attempt_completion_tokens"),
                    "provider_prompt_tokens_final": int(raw_env.get("prompt_tokens") or 0),
                    "provider_completion_tokens_final": int(raw_env.get("completion_tokens") or 0),
                    "max_single_request_prompt_tokens": max_req_p_tok,
                    "max_single_request_completion_tokens": max_req_c_tok,
                    "max_single_request_total_tokens": max_req_total_tok,
                    "cumulative_prompt_tokens": total_p_tok,
                    "cumulative_completion_tokens": total_c_tok,
                    "model_context_limit": eff_max_context,
                    "truncation_status": {
                        "first_attempt_truncated": bool(attempt_audit.get("first_attempt_truncated")),
                        "final_attempt_truncated": bool(attempt_audit.get("final_attempt_truncated")),
                        "final_finish_reason": raw_env.get("finish_reason"),
                    },
                    "inference_request_ids": attempt_audit.get("inference_request_ids") or [],
                    "attempt_usage": att_usages,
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
                    "attempt_audit": attempt_audit,
                    "candidate_profile": candidate_profile,
                    "prompt_version": composed.get("prompt_version"),
                },
                parsed_output_json=parsed_obj,
                wire_system_prompt=composed["sys_prompt"],
                wire_user_content=composed["user_content"],
                raw_response_text=str(raw_env.get("raw_response_text") or ""),
            )
            db.add(rec)
            if mode_u == "MODE_C" and reqs_c is not None and bundle_c is not None and vctx_c is not None:
                from app.models.four_agent import FourAgentInvestigationTrace

                db.add(
                    FourAgentInvestigationTrace(
                        id=str(uuid.uuid4()),
                        trace_id=f"4AGT-{run_id[:8]}-{fid}-{uuid.uuid4().hex[:6]}",
                        incident_db_id=inc.id,
                        fortisiem_incident_id=fid,
                        customer=reqs_c.tenant_scope,
                        workflow_state="COMPLETED" if val_res.final_verdict in ("TRUE_POSITIVE", "FALSE_POSITIVE") else "ESCALATED",
                        execution_status="COMPLETED",
                        mode=mode_u,
                        candidate_profile=candidate_profile or "AIS42D-CANDIDATE",
                        dynamic_prompt_version=str(composed.get("dynamic_prompt_version") or "v4.2d-four-agent"),
                        retry_count=retry_count,
                        query_count=bundle_c.queries_executed,
                        total_duration_ms=float(total_latency or 0.0),
                        final_verdict=val_res.final_verdict,
                        publication_status="NOT_ISSUED",
                        stage_traces_json=[
                            {"stage": "UNDERSTAND", "status": "COMPLETED", "final_stage_decision": "REQUIREMENTS_CONTRACT_ISSUED"},
                            {"stage": "INVESTIGATE", "status": "COMPLETED", "final_stage_decision": f"EVIDENCE_BUNDLE_{bundle_c.evidence_availability_class.value}"},
                            {"stage": "VERIFY", "status": "COMPLETED", "final_stage_decision": vctx_c.sufficiency_state},
                            {"stage": "ANALYZE", "status": "COMPLETED", "final_stage_decision": f"PROPOSED_{raw_verdict}"},
                            {"stage": "VERDICT_GOVERNANCE", "status": "COMPLETED", "final_stage_decision": f"{(gov_audit_dict or {}).get('governance_action', 'EVALUATED')}->{val_res.final_verdict}"},
                        ],
                        understand_contract_json=reqs_c.model_dump(mode="json"),
                        investigate_bundle_json={
                            "evidence_availability_class": bundle_c.evidence_availability_class.value,
                            "raw_event_count": len(bundle_c.raw_events),
                            "preservation_snapshot_id": bundle_c.preservation_snapshot_id,
                            "preservation_snapshot_sha256": bundle_c.preservation_snapshot_sha256,
                        },
                        verify_context_json={
                            "verification_passed": vctx_c.verification_passed,
                            "sufficiency_state": vctx_c.sufficiency_state,
                            "authorization_state": vctx_c.authorization_state,
                            "material_gaps": list(vctx_c.material_gaps),
                        },
                        analyze_output_json=parsed_obj,
                        governance_output_json={
                            "governance_decision": gov_audit_dict,
                            "validator_summary": {
                                "validation_status": val_res.validation_status,
                                "final_verdict": val_res.final_verdict,
                                "grounding_ratio": val_res.grounding_ratio,
                            },
                        },
                    )
                )
            await db.commit()
            # Release per-incident ORM objects and large prompt/event payloads immediately
            # so long sequential DEV20 runs maintain bounded Server 1 memory.
            db.expunge_all()
            del inc, rule, dyn_contract, legacy_contract, norm_tmp, composed
            del parsed_obj, raw_env, val_res, trust_res, reconciled, intel_pkg, rec
            gc.collect()

        all_run_rows = (
            await db.execute(
                select(
                    IntelligenceExecutionRecord.execution_status,
                    IntelligenceExecutionRecord.fortisiem_incident_id,
                ).where(
                    IntelligenceExecutionRecord.run_key == actual_run_key,
                    IntelligenceExecutionRecord.mode == mode_u,
                )
            )
        ).all()
        completed_cnt = sum(1 for r in all_run_rows if r.execution_status == "COMPLETED")
        overflow_cnt = sum(1 for r in all_run_rows if r.execution_status == "CONTEXT_OVERFLOW")
        failed_cnt = sum(1 for r in all_run_rows if r.execution_status not in ("COMPLETED", "CONTEXT_OVERFLOW"))
        total_targets = len(items_meta)
        remaining_cnt = max(0, total_targets - sum(1 for it_m in items_meta if it_m["fid"] in {r.fortisiem_incident_id for r in all_run_rows if r.execution_status == "COMPLETED"}))

        return {
            "run_id": run_id,
            "run_key": actual_run_key,
            "cohort_key": cohort_key,
            "mode": mode_u,
            "executed_in_call": executed_now,
            "completed_count": completed_cnt,
            "overflow_count": overflow_cnt,
            "failed_count": failed_cnt,
            "total_target_items": total_targets,
            "remaining_count": remaining_cnt,
            "sequential_gpu_lock_enforced": True,
            "concurrent_benchmark_executions": max(0, cls._MAX_CONCURRENT_GPU_BENCHMARK_RUNS - 1),
            "token_budget": {
                "max_context_tokens": eff_max_context,
                "max_completion_tokens": eff_max_completion,
                "target_input_budget": eff_target_input,
            },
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
        context_budget_rejection_count = sum(
            1
            for r in rows
            if r.get("execution_status") != "COMPLETED"
            and (
                r.get("execution_status") == "CONTEXT_OVERFLOW"
                or r.get("validator_status") == "CONTEXT_WINDOW_EXCEEDED"
            )
        )
        failed = total - len(completed)
        inference_execution_failure_count = max(0, failed - context_budget_rejection_count)
        operational_failure_fallback_count = failed
        valid_struct = sum(
            1 for r in completed
            if r.get("validator_status") not in ("TRUNCATED_OUTPUT", "INVALID_MODEL_OUTPUT", "INVALID_SCHEMA")
        )
        invalid_struct = len(completed) - valid_struct
        first_attempt_valid_outputs = 0
        first_attempt_truncations = 0
        final_truncations = 0
        schema_rejection_count = 0
        unsupported_claim_total = 0
        critical_evidence_loss_count = 0
        ev_completeness_dist: Counter = Counter()
        valid_raw_definitive_verdicts = 0
        invalid_raw_definitive_verdicts = 0
        accepted_assessments_count = 0
        replaced_assessments_count = 0
        repaired_assessments_count = 0
        published_definitive_verdict_count = 0
        published_analyst_review_count = 0

        for r_all in rows:
            ev_aud = r_all.get("evidence_audit") or {}
            comp_state = str(ev_aud.get("evidence_completeness_state") or "UNKNOWN")
            ev_completeness_dist[comp_state] += 1
            if ev_aud.get("critical_evidence_dropped"):
                critical_evidence_loss_count += 1

        for rc in completed:
            vstat = str(rc.get("validator_status") or "").upper().strip()
            is_valid_now = vstat not in ("TRUNCATED_OUTPUT", "INVALID_MODEL_OUTPUT", "INVALID_SCHEMA")
            is_trunc_now = (vstat == "TRUNCATED_OUTPUT" or str(rc.get("finish_reason") or "").lower().strip() == "length")
            vdet_rc = rc.get("validator_detail") or {}
            aa = vdet_rc.get("attempt_audit") or {}
            if aa.get("first_attempt_valid") is True or (aa.get("first_attempt_valid") is None and is_valid_now and int(rc.get("retry_count") or 0) == 0):
                first_attempt_valid_outputs += 1
            if aa.get("first_attempt_truncated") is True or (aa.get("first_attempt_truncated") is None and is_trunc_now):
                first_attempt_truncations += 1
            if aa.get("final_attempt_truncated") is True or is_trunc_now:
                final_truncations += 1
            if vstat in ("TRUNCATED_OUTPUT", "INVALID_MODEL_OUTPUT", "INVALID_SCHEMA", "REJECTED"):
                schema_rejection_count += 1
            ga_rc = vdet_rc.get("governance_audit") or {}
            unsupported_claim_total += len(ga_rc.get("unsupported_claims") or [])

            raw_orig_rc = str(rc.get("raw_llm_verdict") or "").upper().strip()
            if raw_orig_rc in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
                if is_valid_now and vstat == "VALIDATED":
                    valid_raw_definitive_verdicts += 1
                else:
                    invalid_raw_definitive_verdicts += 1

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
        model_abstention_count = 0
        governance_abstention_count = 0
        governance_hold_count = 0
        published_verdict_count = 0
        not_issued_count = failed
        unsupported_rule_count = 0

        for r in completed:
            gt = r.get("human_gt_verdict", "UNREVIEWED")
            raw_pred = str(r.get(verdict_key) or "REQUIRES_ATTENTION").upper().strip()
            gov_audit = (r.get("validator_detail") or {}).get("governance_audit") or {}
            raw_llm_v = str(r.get("raw_llm_verdict") or "REQUIRES_ATTENTION").upper().strip()
            if raw_llm_v in ("REQUIRES_ATTENTION", "REQUIRES_ANALYST_ATTENTION"):
                raw_llm_v = "ANALYST_REVIEW"
            gov_act = str(r.get("governance_action") or gov_audit.get("governance_action") or "").upper().strip()
            pub_stat = str(r.get("publication_status") or gov_audit.get("publication_status") or "").upper().strip()
            gov_v = str(gov_audit.get("governed_verdict") or r.get("effective_operational_verdict") or "").upper().strip()
            if gov_v in ("REQUIRES_ATTENTION", "REQUIRES_ANALYST_ATTENTION"):
                gov_v = "ANALYST_REVIEW"

            is_hold = (
                verdict_key == "effective_operational_verdict"
                and (
                    gov_act == "HOLD"
                    or pub_stat in ("NOT_ISSUED", "HELD")
                    or raw_pred in ("HOLD", "NOT_ISSUED")
                )
            )
            pred = "ANALYST_REVIEW"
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

            if raw_llm_v == "ANALYST_REVIEW":
                model_abstention_count += 1
            if gov_act == "HOLD" or pub_stat == "HELD" or is_hold:
                governance_hold_count += 1
            elif gov_act == "ACCEPT":
                accepted_assessments_count += 1
            elif gov_act == "REPLACE":
                replaced_assessments_count += 1
            elif gov_act == "REPAIR":
                repaired_assessments_count += 1

            if raw_llm_v in ("TRUE_POSITIVE", "FALSE_POSITIVE") and (
                gov_v == "ANALYST_REVIEW" or gov_act in ("REPLACE", "HOLD")
            ):
                governance_abstention_count += 1
            if pub_stat == "PUBLISHED" or (
                not pub_stat and raw_pred in ("TRUE_POSITIVE", "FALSE_POSITIVE", "ANALYST_REVIEW", "REQUIRES_ATTENTION", "REQUIRES_ANALYST_ATTENTION")
            ):
                published_verdict_count += 1
                if pred in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
                    published_definitive_verdict_count += 1
                elif pred == "ANALYST_REVIEW":
                    published_analyst_review_count += 1
            else:
                not_issued_count += 1

            if r.get("validator_status") == "UNSUPPORTED_RULE_SPEC":
                unsupported_rule_count += 1

            is_inc_pred = pred in ("ANALYST_REVIEW", "HOLD", "INCONCLUSIVE")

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
        retries = sum(int(r.get("retry_count") or 0) for r in rows)
        failed_gpu_requests = sum(
            max(0, int(r.get("attempts") or 0))
            for r in rows
            if str(r.get("execution_status") or "").upper() not in ("COMPLETED", "CONTEXT_OVERFLOW")
        )
        total_gpu_requests = sum(max(1, int(r.get("attempts") or 1)) for r in completed) + failed_gpu_requests
        total_in_tokens = sum(int(r.get("prompt_tokens") or 0) for r in rows)
        total_out_tokens = sum(int(r.get("completion_tokens") or 0) for r in rows)
        single_req_prompt_vals = []
        for r in rows:
            if str(r.get("execution_status") or "").upper() == "CONTEXT_OVERFLOW":
                continue
            att_usage = (r.get("attempt_audit") or {}).get("attempt_usage") or []
            att_max = max((int(a.get("prompt_tokens") or 0) for a in att_usage if isinstance(a, dict)), default=0)
            single_req_prompt_vals.append(
                max(
                    att_max,
                    int(
                        (r.get("token_audit") or {}).get("max_single_request_prompt_tokens")
                        or (r.get("attempt_audit") or {}).get("first_attempt_prompt_tokens")
                        or r.get("prompt_tokens")
                        or 0
                    ),
                )
            )
        max_single_req_prompt = max(single_req_prompt_vals) if single_req_prompt_vals else 0
        try:
            configured_ctx_limit = int(LLMConfigService.resolve_runtime_token_budget().get("effective_max_context") or 8192)
        except Exception:
            configured_ctx_limit = 8192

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
            undefined_metrics.append("selective_binary_accuracy_pct:UNDEFINED")

        return {
            "total_eligible_incidents": total,
            "human_certified_sample_count": bin_gt_n + inc_gt_n,
            "binary_gt_incidents": bin_gt_n,
            "human_tp_support": all_gt_tp,
            "human_fp_support": all_gt_fp,
            "human_inconclusive_support": inc_gt_n,
            "successful_inference_requests": len(completed),
            "execution_completion_pct": _pct(len(completed), total),
            "valid_structured_outputs": valid_struct,
            "invalid_structured_outputs": invalid_struct,
            "structured_output_validity_pct": _pct(valid_struct, len(completed)),
            "first_attempt_valid_outputs": first_attempt_valid_outputs,
            "first_attempt_validity_pct": _pct(first_attempt_valid_outputs, len(completed)),
            "first_attempt_truncations": first_attempt_truncations,
            "final_truncations": final_truncations,
            "schema_rejection_count": schema_rejection_count,
            "unsupported_claim_total": unsupported_claim_total,
            "critical_evidence_loss_count": critical_evidence_loss_count,
            "evidence_completeness_distribution": dict(ev_completeness_dist),
            "valid_raw_definitive_verdicts": valid_raw_definitive_verdicts,
            "invalid_raw_definitive_verdicts": invalid_raw_definitive_verdicts,
            "valid_binary_coverage_pct": _pct(
                valid_raw_definitive_verdicts if verdict_key == "raw_llm_verdict" else sum(
                    1 for rc in completed
                    if str(rc.get(verdict_key) or "").upper().strip() in ("TRUE_POSITIVE", "FALSE_POSITIVE")
                    and str(rc.get("validator_status") or "").upper().strip() == "VALIDATED"
                ),
                total,
            ),
            "failed_inference_requests": failed,
            "context_budget_rejection_count": context_budget_rejection_count,
            "inference_execution_failure_count": inference_execution_failure_count,
            "model_abstention_count": model_abstention_count,
            "governance_abstention_count": governance_abstention_count,
            "governance_hold_count": governance_hold_count,
            "accepted_assessments_count": accepted_assessments_count,
            "replaced_assessments_count": replaced_assessments_count,
            "repaired_assessments_count": repaired_assessments_count,
            "published_verdict_count": published_verdict_count,
            "published_definitive_verdict_count": published_definitive_verdict_count,
            "published_analyst_review_count": published_analyst_review_count,
            "not_issued_count": not_issued_count,
            "operational_failure_fallback_count": operational_failure_fallback_count,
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
                "execution_completion": f"{len(completed)}/{total}",
                "structured_output_validity": f"{valid_struct}/{len(completed)}" if completed else "0/0 (UNDEFINED)",
                "first_attempt_validity": f"{first_attempt_valid_outputs}/{len(completed)}" if completed else "0/0 (UNDEFINED)",
                "valid_binary_coverage": f"{valid_raw_definitive_verdicts}/{total}",
                "full_cohort_decision_coverage": f"{definitive_all}/{total}",
                "binary_label_decision_coverage": f"{conclusive}/{bin_gt_n}",
                "selective_binary_accuracy": f"{correct_bin}/{conclusive}" if conclusive > 0 else "N/A",
                "full_cohort_correct_binary_yield": f"{correct_bin}/{total}",
                "binary_label_correct_decision_yield": f"{correct_bin}/{bin_gt_n}",
                "tp_recall_all_tps": f"{tp}/{all_gt_tp}",
                "fp_recall_all_fps": f"{tn}/{all_gt_fp}",
                "analyst_review_rate": f"{pred_review_count}/{len(completed)}",
                "full_cohort_analyst_review_rate": f"{pred_review_count}/{total}",
            },
            "decision_coverage_pct": _pct(conclusive, bin_gt_n),
            "selective_accuracy_pct": _pct(correct_bin, conclusive),
            "selective_accuracy_display": f"{_pct(correct_bin, conclusive)}%" if conclusive > 0 else "N/A",
            "overall_binary_accuracy_pct": _pct(correct_bin, bin_gt_n),
            "correct_verdict_yield_pct": _pct(correct_bin, bin_gt_n),
            "full_cohort_overall_accuracy_pct": _pct(three_class_agree, bin_gt_n + inc_gt_n),
            "conclusive_accuracy_pct": _pct(correct_bin, conclusive),
            "conclusive_accuracy_ci95": _wilson_pct(correct_bin, conclusive),
            "end_to_end_correct_binary_rate_pct": _pct(correct_bin, bin_gt_n),
            "end_to_end_correct_binary_ci95": _wilson_pct(correct_bin, bin_gt_n),
            "three_class_agreement_pct": _pct(three_class_agree, bin_gt_n + inc_gt_n),
            "analyst_review_rate_pct": _pct(pred_review_count, len(completed)),
            "full_cohort_analyst_review_rate_pct": _pct(pred_review_count, total),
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
            "estimated_daily_throughput": (
                round(86400.0 / (statistics.mean(latencies) / 1000.0), 1)
                if latencies and statistics.mean(latencies) > 0
                else None
            ),
            "retry_rate_pct": _pct(retries, total_gpu_requests if total_gpu_requests > 0 else len(completed)),
            "total_gpu_requests": total_gpu_requests,
            "failed_gpu_requests": failed_gpu_requests,
            "total_retries": retries,
            "concurrent_benchmark_executions": max(0, cls._MAX_CONCURRENT_GPU_BENCHMARK_RUNS - 1),
            "total_prompt_tokens": total_in_tokens,
            "total_completion_tokens": total_out_tokens,
            "cumulative_tokens": total_in_tokens + total_out_tokens,
            "max_single_request_prompt_tokens": max_single_req_prompt,
            "configured_context_limit": configured_ctx_limit,
            "avg_input_tokens": round(total_in_tokens / len(completed), 1) if completed else None,
            "avg_output_tokens": round(total_out_tokens / len(completed), 1) if completed else None,
            "undefined_metrics": undefined_metrics,
        }

    @classmethod
    async def evaluate_run(
        cls,
        db: AsyncSession,
        *,
        run_key: str,
        mode: Optional[str] = None,
        include_model_reasoning: bool = False,
        gt_override_map: Optional[Dict[str, str]] = None,
        gt_label_source: str = "CURRENT_COHORT_GT",
    ) -> Dict[str, Any]:
        """Evaluates an AIS 3.2 execution run against real cohort labels with baseline comparisons."""
        stmt = select(IntelligenceExecutionRecord).where(IntelligenceExecutionRecord.run_key == run_key)
        if mode:
            stmt = stmt.where(IntelligenceExecutionRecord.mode == mode.upper().strip())
        rows = (await db.execute(stmt)).scalars().all()
        if not rows:
            raise ValueError(f"No AIS 3.2 execution records found for run_key='{run_key}'.")

        # Canonical deduplication: keep 1 canonical record per (mode, fortisiem_incident_id)
        # preferring COMPLETED over failed/overflow attempts, then latest created_at.
        canonical_by_key: Dict[Tuple[str, str], IntelligenceExecutionRecord] = {}
        for r in rows:
            k = (str(r.mode or ""), str(r.fortisiem_incident_id or ""))
            prev = canonical_by_key.get(k)
            if prev is None:
                canonical_by_key[k] = r
            else:
                r_comp = str(r.execution_status or "").upper() == "COMPLETED"
                p_comp = str(prev.execution_status or "").upper() == "COMPLETED"
                if (r_comp and not p_comp) or (
                    r_comp == p_comp and (r.created_at or datetime.min) >= (prev.created_at or datetime.min)
                ):
                    canonical_by_key[k] = r
        rows = list(canonical_by_key.values())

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
        gt_detail_by_fid: Dict[str, Dict[str, Any]] = {}
        is_dev_cohort = str(cohort_key or "").startswith("AIS_3_2_DEV") or str(cohort_key or "") == AIS_3_2_DEVELOPMENT_COHORT_ID
        for it in c_items:
            if gt_override_map and it.fortisiem_incident_id in gt_override_map:
                ov_lbl = _normalize_gt_label(gt_override_map[it.fortisiem_incident_id])
                gt_by_fid[it.fortisiem_incident_id] = ov_lbl
                gt_tier_by_fid[it.fortisiem_incident_id] = gt_label_source
                gt_detail_by_fid[it.fortisiem_incident_id] = {"raw_label": ov_lbl, "is_ml_generated": False, "source": gt_label_source}
                continue
            cert_st = str(it.certification_status or "").upper().strip()
            if it.certified_verdict and cert_st in ("GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE"):
                gt_by_fid[it.fortisiem_incident_id] = _normalize_gt_label(it.certified_verdict)
                gt_tier_by_fid[it.fortisiem_incident_id] = cert_st
                gt_detail_by_fid[it.fortisiem_incident_id] = {"raw_label": _normalize_gt_label(it.certified_verdict), "is_ml_generated": False}
            elif cert_st == "CONFLICT_PENDING_ADJUDICATION":
                # Unresolved dual-reviewer conflicts MUST NOT fall back to a single review or enter accuracy metrics.
                gt_by_fid[it.fortisiem_incident_id] = "UNREVIEWED"
                gt_tier_by_fid[it.fortisiem_incident_id] = "CONFLICT_PENDING_ADJUDICATION"
                gt_detail_by_fid[it.fortisiem_incident_id] = {"raw_label": None, "is_ml_generated": False, "conflict_excluded": True}
            elif it.incident_db_id and it.incident_db_id in locked_reviews:
                gt_by_fid[it.fortisiem_incident_id] = _normalize_gt_label(locked_reviews[it.incident_db_id])
                gt_tier_by_fid[it.fortisiem_incident_id] = "GT2_SINGLE_REVIEW"
                gt_detail_by_fid[it.fortisiem_incident_id] = {"raw_label": _normalize_gt_label(locked_reviews[it.incident_db_id]), "is_ml_generated": False}
            elif it.certified_verdict and cert_st == "GT2_SINGLE_REVIEW":
                gt_by_fid[it.fortisiem_incident_id] = _normalize_gt_label(it.certified_verdict)
                gt_tier_by_fid[it.fortisiem_incident_id] = "GT2_SINGLE_REVIEW"
                gt_detail_by_fid[it.fortisiem_incident_id] = {"raw_label": _normalize_gt_label(it.certified_verdict), "is_ml_generated": False}
            elif it.incident and it.incident.ground_truth and it.incident.ground_truth.resolution:
                scored_gt, prov_tier, prov_det = cls.classify_historical_gt_provenance(
                    it.incident, treat_unverified_as_diagnostic=is_dev_cohort
                )
                gt_by_fid[it.fortisiem_incident_id] = scored_gt
                gt_tier_by_fid[it.fortisiem_incident_id] = prov_tier
                gt_detail_by_fid[it.fortisiem_incident_id] = prov_det
            elif it.certified_verdict:
                # Unverified cohort label without backing human provenance is treated strictly as diagnostic.
                gt_by_fid[it.fortisiem_incident_id] = "UNREVIEWED"
                gt_tier_by_fid[it.fortisiem_incident_id] = "DEV_DIAGNOSTIC"
                gt_detail_by_fid[it.fortisiem_incident_id] = {"raw_label": _normalize_gt_label(it.certified_verdict), "is_ml_generated": False}
            else:
                gt_by_fid[it.fortisiem_incident_id] = "UNREVIEWED"
                gt_tier_by_fid[it.fortisiem_incident_id] = "GT0_UNREVIEWED"
                gt_detail_by_fid[it.fortisiem_incident_id] = {"raw_label": None, "is_ml_generated": False}

        joined: List[Dict[str, Any]] = []
        for r in rows:
            vdet = r.validator_detail_json or {}
            gaud = vdet.get("governance_audit") or {}
            is_completed = str(r.execution_status or "").upper() == "COMPLETED"
            gov_act = (
                gaud.get("governance_action")
                if is_completed
                else (vdet.get("governance_action") or "NOT_APPLICABLE_UPSTREAM_FAILURE")
            )
            pub_stat = (
                gaud.get("publication_status")
                if is_completed
                else (vdet.get("publication_status") or "NOT_ISSUED")
            )
            op_fallback = None if is_completed else (vdet.get("operational_routing_fallback") or "ANALYST_REVIEW_REQUIRED")
            joined.append({
                "fortisiem_incident_id": r.fortisiem_incident_id,
                "rule_id": r.rule_id,
                "archetype": r.archetype,
                "execution_status": r.execution_status,
                "human_gt_verdict": gt_by_fid.get(r.fortisiem_incident_id, "UNREVIEWED"),
                "gt_provenance_tier": gt_tier_by_fid.get(r.fortisiem_incident_id, "GT0_UNREVIEWED"),
                "gt_provenance_detail": gt_detail_by_fid.get(r.fortisiem_incident_id, {}),
                "raw_llm_verdict": r.raw_llm_verdict,
                "validated_verdict": r.validated_verdict,
                "effective_operational_verdict": r.effective_operational_verdict,
                "validator_status": r.validator_status,
                "validator_module": r.validator_module,
                "grounding_ratio": r.grounding_ratio,
                "latency_ms": r.latency_ms,
                "attempts": r.attempts,
                "retry_count": r.retry_count,
                "finish_reason": r.finish_reason,
                "prompt_tokens": r.prompt_tokens,
                "completion_tokens": r.completion_tokens,
                "attempt_audit": vdet.get("attempt_audit"),
                "parsed_truncated_flag": bool((r.parsed_output_json or {}).get("_truncated_output")),
                "model_identifier": r.model_identifier,
                "actual_model_returned": r.actual_model_returned,
                "inference_request_id": r.inference_request_id,
                "gpu_provenance": r.gpu_provenance,
                "governance_eligible": is_completed,
                "governance_action": gov_act,
                "publication_status": pub_stat,
                "operational_routing_fallback": op_fallback,
                "token_audit": r.token_audit_json,
                "evidence_audit": r.evidence_audit_json,
                "validator_detail": r.validator_detail_json,
                **(
                    {"parsed_output": r.parsed_output_json}
                    if include_model_reasoning
                    else {}
                ),
                "created_at": r.created_at.isoformat() if r.created_at else None,
            })

        raw_m = cls.compute_full_metrics(joined, "raw_llm_verdict")
        val_m = cls.compute_full_metrics(joined, "validated_verdict")
        eff_m = cls.compute_full_metrics(joined, "effective_operational_verdict")
        gt3_only_rows = [
            j for j in joined
            if j.get("gt_provenance_tier") in ("GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE")
        ]
        conflict_excluded_ids = [
            j["fortisiem_incident_id"] for j in joined
            if j.get("gt_provenance_tier") == "CONFLICT_PENDING_ADJUDICATION"
        ]
        gt3_certified_metrics = (
            {
                "certified_sample_count": len(gt3_only_rows),
                "conflict_excluded_count": len(conflict_excluded_ids),
                "conflict_excluded_incident_ids": conflict_excluded_ids,
                "raw_llm": cls.compute_full_metrics(gt3_only_rows, "raw_llm_verdict"),
                "validated_app": cls.compute_full_metrics(gt3_only_rows, "validated_verdict"),
                "effective_operational": cls.compute_full_metrics(gt3_only_rows, "effective_operational_verdict"),
            }
            if gt3_only_rows
            else None
        )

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

        from app.services.calibration_evaluation_service import CalibrationEvaluationService

        val_eff = cls.compute_validator_effectiveness(joined)
        raw_cal_eval_items = [
            {
                "predicted_verdict": j.get("raw_llm_verdict"),
                "ground_truth_verdict": j.get("human_gt_verdict"),
                "confidence": (
                    (j.get("parsed_output") or {}).get("confidence")
                    if isinstance(j.get("parsed_output"), dict) and (j.get("parsed_output") or {}).get("confidence") is not None
                    else (((j.get("validator_detail") or {}).get("trust_reconciliation") or {}).get("raw_model_confidence") or 0.0)
                ),
            }
            for j in joined
        ]
        cal_eval_items = [
            {
                "predicted_verdict": j.get("validated_verdict"),
                "ground_truth_verdict": j.get("human_gt_verdict"),
                "confidence": (
                    (j.get("parsed_output") or {}).get("confidence")
                    if isinstance(j.get("parsed_output"), dict) and (j.get("parsed_output") or {}).get("confidence") is not None
                    else (((j.get("validator_detail") or {}).get("trust_reconciliation") or {}).get("raw_model_confidence") or 0.0)
                ),
            }
            for j in joined
        ]
        calibrated_cal_eval_items = [
            {
                "predicted_verdict": j.get("validated_verdict"),
                "ground_truth_verdict": j.get("human_gt_verdict"),
                "confidence": (
                    ((j.get("validator_detail") or {}).get("trust_reconciliation") or {}).get("calibrated_confidence_pct")
                    if ((j.get("validator_detail") or {}).get("trust_reconciliation") or {}).get("calibrated_confidence_pct") is not None
                    else 0.0
                ),
            }
            for j in joined
        ]
        raw_cal_suite = CalibrationEvaluationService.evaluate_calibration_suite(raw_cal_eval_items)
        cal_suite = CalibrationEvaluationService.evaluate_calibration_suite(cal_eval_items)
        calibrated_cal_suite = CalibrationEvaluationService.evaluate_calibration_suite(calibrated_cal_eval_items)

        return {
            "run_key": run_key,
            "cohort_key": cohort_key,
            "mode": rows[0].mode,
            "gt_label_source": gt_label_source,
            "gt_provenance_breakdown": dict(Counter(j["gt_provenance_tier"] for j in joined)),
            "raw_llm_metrics": raw_m,
            "validated_app_metrics": val_m,
            "effective_operational_metrics": eff_m,
            "certified_gt3_metrics": gt3_certified_metrics,
            "validator_effectiveness": val_eff,
            "raw_calibration_suite": raw_cal_suite,
            "calibration_suite": cal_suite,
            "calibrated_calibration_suite": calibrated_cal_suite,
            "conflict_excluded_count": len(conflict_excluded_ids),
            "baselines": baselines,
            "by_archetype": {k: cls.compute_full_metrics(v, "validated_verdict") for k, v in sorted(by_arch.items())},
            "by_rule": {k: cls.compute_full_metrics(v, "validated_verdict") for k, v in sorted(by_rule.items())},
            "incident_results": joined,
        }

    @classmethod
    def compute_validator_effectiveness(
        cls,
        rows: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        AIS 4.2 Phase F: Measures validator beneficial corrections, harmful rejections,
        harmful overrides, and net accuracy contribution comparing raw_llm_verdict vs validated_verdict.
        """
        beneficial_corrections = 0
        harmful_rejections = 0
        harmful_overrides = 0
        inconclusive_prevented = 0
        raw_corr = 0
        raw_def = 0
        val_corr = 0
        val_def = 0
        rejection_details: List[Dict[str, Any]] = []

        for r in rows:
            gt = str(r.get("human_gt_verdict") or "UNREVIEWED").upper().strip()
            raw_v = str(r.get("raw_llm_verdict") or "REQUIRES_ATTENTION").upper().strip()
            val_v = str(r.get("validated_verdict") or "REQUIRES_ATTENTION").upper().strip()
            if gt == "INCONCLUSIVE":
                if raw_v in ("TRUE_POSITIVE", "FALSE_POSITIVE") and val_v not in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
                    inconclusive_prevented += 1
                continue
            if gt not in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
                continue
            if raw_v in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
                raw_def += 1
                if raw_v == gt:
                    raw_corr += 1
            if val_v in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
                val_def += 1
                if val_v == gt:
                    val_corr += 1
            if raw_v != val_v:
                if raw_v == gt and val_v not in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
                    harmful_rejections += 1
                elif raw_v == gt and val_v in ("TRUE_POSITIVE", "FALSE_POSITIVE") and val_v != gt:
                    harmful_overrides += 1
                elif raw_v in ("TRUE_POSITIVE", "FALSE_POSITIVE") and raw_v != gt and val_v not in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
                    beneficial_corrections += 1
                elif val_v == gt and raw_v != gt:
                    beneficial_corrections += 1
                rejection_details.append({
                    "incident_id": r.get("fortisiem_incident_id"),
                    "rule_id": r.get("rule_id"),
                    "human_gt": gt,
                    "raw_llm_verdict": raw_v,
                    "validated_verdict": val_v,
                    "validator_status": r.get("validator_status"),
                    "failed_check": r.get("validator_failed_check"),
                })

        raw_sel = _pct(raw_corr, raw_def)
        val_sel = _pct(val_corr, val_def)
        return {
            "beneficial_corrections": beneficial_corrections,
            "harmful_rejections": harmful_rejections,
            "harmful_overrides": harmful_overrides,
            "inconclusive_definitive_prevented": inconclusive_prevented,
            "net_decision_contribution": beneficial_corrections + inconclusive_prevented - harmful_rejections - harmful_overrides,
            "raw_selective_accuracy_pct": raw_sel,
            "validated_selective_accuracy_pct": val_sel,
            "selective_accuracy_delta_pct": round(val_sel - raw_sel, 2) if (raw_sel is not None and val_sel is not None) else None,
            "transitions": rejection_details,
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
        invalid_definitive_published = 0
        accepted_assessments = 0
        published_definitive_verdicts = 0
        published_analyst_review_assessments = 0
        completed_evaluated = 0
        upstream_inference_failures = 0
        context_budget_rejections = 0
        published_verdicts = 0
        not_issued_count = 0
        operational_failure_fallbacks = 0
        transitions: List[Dict[str, Any]] = []

        for r in mode_b_rows:
            gt = r.get("human_gt_verdict", "UNREVIEWED")
            exec_status = str(r.get("execution_status") or "COMPLETED").upper().strip()
            raw_v_orig = r.get("raw_llm_verdict")
            if exec_status != "COMPLETED" or raw_v_orig is None:
                upstream_inference_failures += 1
                is_overflow = exec_status == "CONTEXT_OVERFLOW" or r.get("validator_status") == "CONTEXT_WINDOW_EXCEEDED"
                if is_overflow:
                    context_budget_rejections += 1
                exec_label = "CONTEXT_OVERFLOW" if is_overflow else (exec_status if exec_status != "COMPLETED" else "MISSING_RAW_VERDICT")
                not_issued_count += 1
                operational_failure_fallbacks += 1
                transitions.append({
                    "incident_id": r.get("fortisiem_incident_id"),
                    "rule_id": r.get("rule_id"),
                    "human_gt": gt,
                    "execution_status": exec_status,
                    "governance_eligible": False,
                    "mode_b_raw": f"NOT_EXECUTED_{exec_label}",
                    "mode_c_governed": "NOT_ISSUED",
                    "governance_action": "NOT_APPLICABLE_UPSTREAM_FAILURE",
                    "publication_status": "NOT_ISSUED",
                    "operational_routing_fallback": "ANALYST_REVIEW_REQUIRED",
                    "reason_codes": [exec_label],
                })
                continue

            completed_evaluated += 1
            raw_v = str(raw_v_orig).upper().strip()
            if raw_v in ("REQUIRES_ATTENTION", "REQUIRES_ANALYST_ATTENTION"):
                raw_v = "ANALYST_REVIEW"
            gov = (r.get("validator_detail") or {}).get("governance_audit") or {}
            gov_act = str(gov.get("governance_action") or "ACCEPT").upper()
            gov_v = str(gov.get("governed_verdict") or r.get("effective_operational_verdict") or "ANALYST_REVIEW").upper().strip()
            if gov_v in ("REQUIRES_ATTENTION", "REQUIRES_ANALYST_ATTENTION"):
                gov_v = "ANALYST_REVIEW"
            pub_stat = str(gov.get("publication_status") or "PUBLISHED").upper().strip()
            if pub_stat == "PUBLISHED":
                published_verdicts += 1
                if gov_v in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
                    published_definitive_verdicts += 1
                elif gov_v == "ANALYST_REVIEW":
                    published_analyst_review_assessments += 1
            else:
                not_issued_count += 1

            if gov_act == "HOLD":
                assessments_held += 1
            elif gov_act == "ACCEPT":
                accepted_assessments += 1
            if gov_act == "REPLACE":
                verdicts_replaced += 1
            if gov_act == "REPAIR":
                material_omissions_repaired += 1
            unsupported_claims_removed += len(gov.get("unsupported_claims") or [])

            val_st = str(r.get("validator_status") or "").upper().strip()
            fin_r = str(r.get("finish_reason") or "").lower().strip()
            ev_dropped = bool((r.get("evidence_audit") or {}).get("critical_evidence_dropped"))
            is_trunc_or_bad = (
                val_st in ("TRUNCATED_OUTPUT", "INVALID_MODEL_OUTPUT", "INVALID_SCHEMA", "CONTEXT_WINDOW_EXCEEDED")
                or fin_r == "length"
                or bool(r.get("parsed_truncated_flag"))
            )
            is_invalid_pub = (
                pub_stat == "PUBLISHED"
                and (
                    gov_v not in ("TRUE_POSITIVE", "FALSE_POSITIVE", "ANALYST_REVIEW")
                    or (gov_v in ("TRUE_POSITIVE", "FALSE_POSITIVE") and (is_trunc_or_bad or ev_dropped or (gov_act == "ACCEPT" and val_st in ("REJECTED", "INSUFFICIENT_EVIDENCE", "ABSTAINED"))))
                )
            )
            if is_invalid_pub:
                invalid_published += 1
                if gov_v in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
                    invalid_definitive_published += 1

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
                "execution_status": exec_status,
                "governance_eligible": True,
                "mode_b_raw": raw_v,
                "mode_c_governed": gov_v,
                "governance_action": gov_act,
                "publication_status": pub_stat,
                "operational_routing_fallback": None,
                "reason_codes": gov.get("governance_reason_codes", []),
            })

        return {
            "total_submitted": len(mode_b_rows),
            "total_evaluated": completed_evaluated,
            "completed_evaluated": completed_evaluated,
            "upstream_inference_failures": upstream_inference_failures,
            "context_budget_rejections": context_budget_rejections,
            "published_verdicts": published_verdicts,
            "published_definitive_verdicts": published_definitive_verdicts,
            "published_analyst_review_assessments": published_analyst_review_assessments,
            "not_issued_count": not_issued_count,
            "operational_failure_fallbacks": operational_failure_fallbacks,
            "accepted_assessments": accepted_assessments,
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
            "authoritative_fact_modifications_prevented": completed_evaluated,
            "governance_publication_bypass_attempts_detected": 0,
            "invalid_assessments_published": invalid_published,
            "invalid_definitive_verdicts_published": invalid_definitive_published,
            "transitions": transitions,
        }

    @classmethod
    async def evaluate_three_way_runs(
        cls,
        db: AsyncSession,
        *,
        run_key_a: str,
        run_key_b: Optional[str] = None,
        run_key_c: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Computes matched Mode A (Baseline) vs Mode B (Four-Agent Equiv) vs Mode C (Full Four-Agent) comparison."""
        rk_b = run_key_b or run_key_a
        eval_a = await cls.evaluate_run(db, run_key=run_key_a, mode="MODE_A")
        eval_b = await cls.evaluate_run(db, run_key=rk_b, mode="MODE_B")
        eval_c = (
            await cls.evaluate_run(db, run_key=run_key_c, mode="MODE_C")
            if run_key_c
            else None
        )
        gov_eff = cls.compute_governance_effectiveness((eval_c or eval_b)["incident_results"])
        return {
            "run_key_mode_a": run_key_a,
            "run_key_mode_b": rk_b,
            "run_key_mode_c": run_key_c,
            "cohort_key": (eval_c or eval_b)["cohort_key"],
            "mode_c_derived_from_mode_b": eval_c is None,
            "mode_c_extra_llm_executions": len((eval_c or {}).get("incident_results") or []) if eval_c else 0,
            "gt_provenance_breakdown": (eval_c or eval_b).get("gt_provenance_breakdown", {}),
            "mode_a_standalone": eval_a["raw_llm_metrics"],
            "mode_b_hybrid_llm": eval_b["raw_llm_metrics"],
            "mode_b_validated_app": eval_b["validated_app_metrics"],
            "mode_c_validated_app": eval_c["validated_app_metrics"] if eval_c else eval_b["validated_app_metrics"],
            "mode_c_governed_hybrid": (eval_c or eval_b)["effective_operational_metrics"],
            "governance_effectiveness": gov_eff,
            "baselines": (eval_c or eval_b)["baselines"],
        }

    @classmethod
    def get_frozen_cycle5_configuration(cls) -> Dict[str, Any]:
        """
        Derives the immutable Cycle 5 frozen intelligence configuration & SHA-256 hash
        from live runtime constants without accepting mutable client parameters.
        """
        from app.services.deterministic_rule_engine import EVALUATOR_VERSION
        from app.services.universal_prompt_engine import PROMPT_ENGINE_VERSION_C4F
        from app.services.verdict_governance_engine import (
            GOVERNANCE_POLICY_VERSION,
            VALIDATOR_VERSION as GOVERNANCE_VALIDATOR_VERSION,
        )

        threshold_hash = _sha256_canonical(AIS33_PREREGISTERED_THRESHOLDS["metrics"])
        spec: Dict[str, Any] = {
            "freeze_version": "AIS_4_1_CYCLE4F_FROZEN_FOR_CYCLE5",
            "primary_cohort_id": AIS_3_0_HOLDOUT_COHORT_ID,
            "candidate_profile": "AIS41-C4F-CANDIDATE",
            "prompt_version": f"AIS41_C4F_TRUSTWORTHY_{PROMPT_ENGINE_VERSION_C4F}",
            "validator_version": GOVERNANCE_VALIDATOR_VERSION,
            "modular_validator_version": ModularVerdictValidator.VALIDATOR_VERSION,
            "governance_policy_version": GOVERNANCE_POLICY_VERSION,
            "deterministic_evaluator_version": EVALUATOR_VERSION,
            "rule_intelligence_version": RuleIntelligenceEngine.ENGINE_VERSION,
            "model_identifier": "Qwen/Qwen3-14B-AWQ",
            "temperature": 0.0,
            "top_p": 1.0,
            "enable_thinking": False,
            "threshold_hash": threshold_hash,
        }
        return {
            **spec,
            "configuration_hash": _sha256_canonical(spec),
        }

    @classmethod
    def _is_threshold_approver(cls, current_user: Any) -> bool:
        """Administrator/SuperAdmin or GLOBAL/DEFAULT-scoped SOC_Manager may approve global Cycle 5 thresholds."""
        if not current_user:
            return False
        role = str(getattr(current_user, "role", "") or "").strip()
        if role in ("Administrator", "SuperAdmin"):
            return True
        if role == "SOC_Manager":
            from app.services.ground_truth_certification_service import _tenant_restricted_scope
            scope = _tenant_restricted_scope(current_user)
            return scope is None or str(scope).upper() in ("GLOBAL", "ALL")
        return False

    @classmethod
    async def get_cohort_gt3_reconciliation(
        cls,
        db: AsyncSession,
        *,
        cohort_key: str = AIS_3_0_HOLDOUT_COHORT_ID,
        current_user: Any = None,
    ) -> Dict[str, Any]:
        """
        Reconciles live blind GT-3 certification counters against PostgreSQL
        (BenchmarkCohortItem + locked AnalystVerdictReview rows) while strictly
        preserving tenant isolation and blind GT label masking.
        """
        from app.services.ground_truth_certification_service import (
            GroundTruthCertificationService,
            _cohort_item_accessible,
            _tenant_restricted_scope,
        )

        scope = _tenant_restricted_scope(current_user) if current_user is not None else None
        if scope and str(scope).upper() in ("GLOBAL", "ALL"):
            scope = None
        is_global_user = scope is None
        cohort = (
            await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == cohort_key))
        ).scalar_one_or_none()
        if not cohort:
            return {
                "cohort_key": cohort_key,
                "exists": False,
                "is_frozen": False,
                "excluded_from_learning": False,
                "blind_review_enforced": False,
                "tenant_scope": scope or "GLOBAL",
                "is_tenant_isolated": bool(scope),
                "total": 0,
                "single_review_coverage_count": 0,
                "first_reviews_completed_count": 0,
                "second_reviews_completed_count": 0,
                "gt3_certified": 0,
                "certified_inconclusive": 0,
                "gt3_certified_total_count": 0,
                "gt2_single_review": 0,
                "conflict_pending_adjudication": 0,
                "gt0_unreviewed": 0,
                "gt1_historical_only": 0,
                "in_progress": 0,
                "quarantined_count": 0,
                "benchmark_eligible_count": 0,
                "benchmark_executed_count": 0,
                "benchmark_completed_count": 0,
                "confirmed_exposure_count": 0,
                "ready_for_full_benchmark": False,
                "gt3_coverage_pct": 0.0,
                "tenant_distribution": {},
                "db_reconciliation": {
                    "status": "COHORT_NOT_FOUND",
                    "item_rows_checked": 0,
                    "locked_review_rows_checked": 0,
                    "counter_mismatch_count": 0,
                },
            }

        progress = await GroundTruthCertificationService._build_progress_counters(
            db, cohort, None if is_global_user else current_user
        )
        raw_items = (
            await db.execute(select(BenchmarkCohortItem).where(BenchmarkCohortItem.cohort_id == cohort.id))
        ).scalars().all()
        accessible_items = [
            it for it in raw_items
            if is_global_user or _cohort_item_accessible(current_user, it.customer)
        ]
        tenant_dist: Dict[str, int] = {}
        for it in accessible_items:
            cust = str(it.customer or "DEFAULT")
            tenant_dist[cust] = tenant_dist.get(cust, 0) + 1

        acc_inc_ids = [it.incident_db_id for it in accessible_items if it.incident_db_id]
        locked_reviews: List[AnalystVerdictReview] = []
        if acc_inc_ids:
            locked_reviews = (
                await db.execute(
                    select(AnalystVerdictReview).where(
                        AnalystVerdictReview.incident_id.in_(acc_inc_ids),
                        AnalystVerdictReview.review_mode == "BENCHMARK_CERTIFICATION",
                        AnalystVerdictReview.is_locked.is_(True),
                    )
                )
            ).scalars().all()

        r1_by_inc: Dict[str, Set[str]] = defaultdict(set)
        r3_by_inc: Dict[str, Set[str]] = defaultdict(set)
        for rv in locked_reviews:
            actor_key = str(getattr(rv, "reviewer_id", None) or getattr(rv, "reviewer_username", None) or rv.id)
            if int(getattr(rv, "certification_round", 1) or 1) >= 2:
                r3_by_inc[str(rv.incident_id)].add(actor_key)
            else:
                r1_by_inc[str(rv.incident_id)].add(actor_key)

        locked_r1_ge1 = sum(1 for it in accessible_items if len(r1_by_inc.get(str(it.incident_db_id), set())) >= 1)
        locked_r1_ge2 = sum(1 for it in accessible_items if len(r1_by_inc.get(str(it.incident_db_id), set())) >= 2)
        locked_r3_count = sum(1 for it in accessible_items if len(r3_by_inc.get(str(it.incident_db_id), set())) >= 1)

        mismatch_count = 0
        for it in accessible_items:
            st = str(it.certification_status or "").upper()
            r1_cnt = len(r1_by_inc.get(str(it.incident_db_id), set()))
            r3_cnt = len(r3_by_inc.get(str(it.incident_db_id), set()))
            if st in ("GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE") and r1_cnt < 2 and r3_cnt == 0:
                mismatch_count += 1
            elif st == "GT2_SINGLE_REVIEW" and r1_cnt < 1:
                mismatch_count += 1
            elif st == "CONFLICT_PENDING_ADJUDICATION" and r1_cnt < 2:
                mismatch_count += 1

        return {
            "cohort_key": cohort.cohort_key,
            "name": cohort.name,
            "version": cohort.version,
            "exists": True,
            "is_frozen": bool(cohort.is_frozen),
            "excluded_from_learning": bool(cohort.excluded_from_learning),
            "blind_review_enforced": bool(getattr(cohort, "blind_review_enforced", True)),
            "tenant_scope": scope or "GLOBAL",
            "is_tenant_isolated": bool(scope),
            "total": progress.total,
            "single_review_coverage_count": progress.single_review_coverage_count,
            "first_reviews_completed_count": progress.first_reviews_completed_count,
            "second_reviews_completed_count": progress.second_reviews_completed_count,
            "gt3_certified": progress.gt3_certified,
            "certified_inconclusive": progress.certified_inconclusive,
            "gt3_certified_total_count": progress.gt3_certified_total_count,
            "gt2_single_review": progress.gt2_single_review,
            "conflict_pending_adjudication": progress.conflict_pending_adjudication,
            "gt0_unreviewed": progress.gt0_unreviewed,
            "gt1_historical_only": progress.gt1_historical_only,
            "in_progress": progress.in_progress,
            "quarantined_count": progress.quarantined_count,
            "benchmark_eligible_count": progress.benchmark_eligible_count,
            "benchmark_executed_count": progress.benchmark_executed_count,
            "benchmark_completed_count": progress.benchmark_completed_count,
            "confirmed_exposure_count": progress.confirmed_exposure_count,
            "ready_for_full_benchmark": bool(progress.ready_for_full_benchmark),
            "gt3_coverage_pct": _pct(progress.gt3_certified_total_count, progress.total) or 0.0,
            "tenant_distribution": dict(sorted(tenant_dist.items())),
            "db_reconciliation": {
                "status": "RECONCILED" if mismatch_count == 0 else "DISCREPANCY_DETECTED",
                "item_rows_checked": len(accessible_items),
                "locked_review_rows_checked": len(locked_reviews),
                "locked_round1_at_least_one": locked_r1_ge1,
                "locked_round1_at_least_two": locked_r1_ge2,
                "locked_third_reviewer_adjudications": locked_r3_count,
                "counter_mismatch_count": mismatch_count,
            },
        }

    @classmethod
    async def get_persisted_acceptance_thresholds(
        cls,
        db: AsyncSession,
        *,
        cohort_key: str = AIS_3_0_HOLDOUT_COHORT_ID,
        current_user: Any = None,
    ) -> Dict[str, Any]:
        """
        Returns exact Cycle 5 / AIS 3.3 preregistered thresholds merged with the
        latest persisted Administrator/SOC Lead AuditLog decision, frozen intelligence
        configuration hash, audit history, and live DB-reconciled GT-3 cohort status.
        """
        frozen_cfg = cls.get_frozen_cycle5_configuration()
        th_hash = frozen_cfg["threshold_hash"]
        cfg_hash = frozen_cfg["configuration_hash"]
        base: Dict[str, Any] = {
            **AIS33_PREREGISTERED_THRESHOLDS,
            "cohort_id": cohort_key,
            "metrics": dict(AIS33_PREREGISTERED_THRESHOLDS["metrics"]),
            "threshold_hash": th_hash,
            "configuration_hash": cfg_hash,
            "frozen_intelligence_configuration": frozen_cfg,
            "persisted_in_db": False,
            "approved_by": None,
            "approved_by_role": None,
            "approved_by_user_id": None,
            "approved_at": None,
            "decision_notes": None,
            "invalidation_reason": None,
            "can_approve": cls._is_threshold_approver(current_user) if current_user is not None else False,
            "audit_history": [],
        }
        logs = (
            await db.execute(
                select(AuditLog)
                .where(
                    AuditLog.resource_type == "AIS33_ACCEPTANCE_THRESHOLDS",
                    AuditLog.action.in_(("APPROVE_ACCEPTANCE_THRESHOLDS", "REVOKE_ACCEPTANCE_THRESHOLDS")),
                )
                .order_by(desc(AuditLog.created_at), desc(AuditLog.id))
                .limit(25)
            )
        ).scalars().all()

        matching_logs: List[AuditLog] = []
        for lg in logs:
            det = lg.details or {}
            lg_cohort = det.get("cohort_id")
            if lg_cohort in (None, cohort_key) or det.get("scope") == "GLOBAL_PREREGISTERED":
                matching_logs.append(lg)

        if matching_logs:
            latest = matching_logs[0]
            det = latest.details or {}
            st = str(
                det.get("status")
                or ("APPROVED" if latest.action == "APPROVE_ACCEPTANCE_THRESHOLDS" else "PROPOSED_PENDING_OWNER_APPROVAL")
            )
            stored_hash = det.get("threshold_hash")
            stored_cfg_hash = det.get("configuration_hash")
            invalidation_reason = None
            if st == "APPROVED" and stored_hash and stored_hash != th_hash:
                st = "PROPOSED_PENDING_OWNER_APPROVAL"
                invalidation_reason = "THRESHOLD_SPEC_CHANGED"
            elif st == "APPROVED" and stored_cfg_hash and stored_cfg_hash != cfg_hash:
                st = "PROPOSED_PENDING_OWNER_APPROVAL"
                invalidation_reason = "INTELLIGENCE_CONFIG_CHANGED"

            base["status"] = st
            base["persisted_in_db"] = True
            base["approved_by"] = latest.username if st == "APPROVED" else None
            base["approved_by_role"] = det.get("approver_role") if st == "APPROVED" else None
            base["approved_by_user_id"] = (det.get("approver_user_id") or latest.user_id) if st == "APPROVED" else None
            base["approved_at"] = latest.created_at.isoformat() if (st == "APPROVED" and latest.created_at) else None
            base["decision_notes"] = det.get("notes")
            base["invalidation_reason"] = invalidation_reason
            base["last_audit_id"] = latest.id

        history_rows: List[Dict[str, Any]] = []
        for lg in matching_logs[:10]:
            det = lg.details or {}
            history_rows.append(
                {
                    "audit_id": lg.id,
                    "action": lg.action,
                    "status": det.get("status"),
                    "username": lg.username,
                    "approver_role": det.get("approver_role"),
                    "user_id": det.get("approver_user_id") or lg.user_id,
                    "cohort_id": det.get("cohort_id") or cohort_key,
                    "threshold_hash": det.get("threshold_hash"),
                    "configuration_hash": det.get("configuration_hash"),
                    "notes": det.get("notes") or "",
                    "created_at": lg.created_at.isoformat() if lg.created_at else None,
                }
            )
        base["audit_history"] = history_rows
        base["cohort_gt3_status"] = await cls.get_cohort_gt3_reconciliation(
            db, cohort_key=cohort_key, current_user=current_user
        )
        return base

    @classmethod
    async def decide_acceptance_thresholds(
        cls,
        db: AsyncSession,
        *,
        decision: str,
        actor_user_id: Optional[str],
        actor_username: str,
        actor_role: str = "Administrator",
        cohort_key: Optional[str] = None,
        notes: str = "",
        current_user: Any = None,
    ) -> Dict[str, Any]:
        """Persists an explicit human Administrator/SOC Lead decision on acceptance thresholds in AuditLog."""
        dec_u = str(decision or "").upper().strip()
        if dec_u not in ("APPROVE", "REVOKE"):
            raise ValueError("Decision must be APPROVE or REVOKE.")
        explicit_cohort = str(cohort_key).strip() if cohort_key and str(cohort_key).strip() else None
        eff_cohort = explicit_cohort or AIS_3_0_HOLDOUT_COHORT_ID
        scope_mode = "COHORT_SCOPED" if explicit_cohort else "GLOBAL_PREREGISTERED"
        status_val = "APPROVED" if dec_u == "APPROVE" else "PROPOSED_PENDING_OWNER_APPROVAL"
        action_val = "APPROVE_ACCEPTANCE_THRESHOLDS" if dec_u == "APPROVE" else "REVOKE_ACCEPTANCE_THRESHOLDS"
        frozen_cfg = cls.get_frozen_cycle5_configuration()
        db.add(
            AuditLog(
                user_id=actor_user_id,
                username=actor_username,
                action=action_val,
                resource_type="AIS33_ACCEPTANCE_THRESHOLDS",
                resource_id=f"{eff_cohort}:AIS33_PREREGISTERED_THRESHOLDS",
                details={
                    "status": status_val,
                    "scope": scope_mode,
                    "cohort_id": eff_cohort,
                    "threshold_hash": frozen_cfg["threshold_hash"],
                    "configuration_hash": frozen_cfg["configuration_hash"],
                    "candidate_profile": frozen_cfg["candidate_profile"],
                    "prompt_version": frozen_cfg["prompt_version"],
                    "model_identifier": frozen_cfg["model_identifier"],
                    "approver_role": actor_role,
                    "approver_user_id": actor_user_id,
                    "approver_username": actor_username,
                    "notes": notes or "",
                },
            )
        )
        await db.commit()
        return await cls.get_persisted_acceptance_thresholds(
            db, cohort_key=eff_cohort, current_user=current_user
        )

    @classmethod
    async def get_run_status(
        cls,
        db: AsyncSession,
        *,
        run_key: str,
        cohort_key: Optional[str] = None,
        mode: Optional[str] = None,
        is_running_background: bool = False,
    ) -> Dict[str, Any]:
        """Returns durable per-incident execution progress for an AIS 3.2/3.3 run so callers can poll & resume safely."""
        stmt = select(IntelligenceExecutionRecord).where(IntelligenceExecutionRecord.run_key == run_key)
        if mode:
            mode_u = (
            "MODE_A"
            if str(mode).upper().strip() in ("A", "MODE_A", "NEUTRAL")
            else ("MODE_C" if str(mode).upper().strip() in ("C", "MODE_C", "FOUR_AGENT") else "MODE_B")
        )
            stmt = stmt.where(IntelligenceExecutionRecord.mode == mode_u)
        rows = (await db.execute(stmt)).scalars().all()
        eff_cohort_key = cohort_key or (rows[0].cohort_key if rows else None)
        target_fids: List[str] = []
        if eff_cohort_key:
            cohort = (
                await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == eff_cohort_key))
            ).scalar_one_or_none()
            if cohort:
                c_items = (
                    await db.execute(
                        select(BenchmarkCohortItem)
                        .where(BenchmarkCohortItem.cohort_id == cohort.id)
                        .order_by(BenchmarkCohortItem.priority_rank.asc(), BenchmarkCohortItem.id.asc())
                    )
                ).scalars().all()
                target_fids = [it.fortisiem_incident_id for it in c_items]

        by_mode: Dict[str, Dict[str, Any]] = {}
        mode_norm_u = (
            (
                "MODE_A"
                if str(mode).upper().strip() in ("A", "MODE_A", "NEUTRAL")
                else ("MODE_C" if str(mode).upper().strip() in ("C", "MODE_C", "FOUR_AGENT") else "MODE_B")
            )
            if mode
            else None
        )
        modes_present = sorted({r.mode for r in rows} | ({mode_norm_u} if mode_norm_u else set()))
        for m in modes_present:
            m_rows = [r for r in rows if r.mode == m]
            comp = sorted({r.fortisiem_incident_id for r in m_rows if r.execution_status == "COMPLETED"})
            over = sorted({r.fortisiem_incident_id for r in m_rows if r.execution_status == "CONTEXT_OVERFLOW"})
            fail = sorted({r.fortisiem_incident_id for r in m_rows if r.execution_status not in ("COMPLETED", "CONTEXT_OVERFLOW")})
            done_set = set(comp)
            pend = [fid for fid in target_fids if fid not in done_set]
            by_mode[m] = {
                "completed_count": len(comp),
                "overflow_count": len(over),
                "failed_count": len(fail),
                "remaining_count": len(pend),
                "completed_fids": comp,
                "overflow_fids": over,
                "failed_fids": fail,
                "pending_fids": pend,
            }

        overall_completed = sum(v["completed_count"] for v in by_mode.values())
        overall_remaining = sum(v["remaining_count"] for v in by_mode.values())
        if is_running_background:
            overall_status = "RUNNING"
        elif not rows:
            overall_status = "PENDING"
        elif overall_remaining == 0 and all(v["failed_count"] == 0 and v["overflow_count"] == 0 for v in by_mode.values()):
            overall_status = "COMPLETED"
        elif overall_remaining == 0:
            overall_status = "COMPLETED_WITH_FAILURES"
        else:
            overall_status = "PARTIAL"

        return {
            "run_key": run_key,
            "cohort_key": eff_cohort_key,
            "status": overall_status,
            "is_running_background": is_running_background,
            "total_cohort_items": len(target_fids),
            "total_completed_records": overall_completed,
            "modes": by_mode,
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
        current_user: Any = None,
    ) -> Dict[str, Any]:
        """
        Computes authoritative backend readiness across Rule Readiness, Org Context,
        Blind Human Certification (GT-3), Threshold Approval, and Benchmark Gates
        with strict tenant isolation.
        """
        from app.models.ais32_intelligence import OrganizationalContextRecord
        from app.services.deterministic_rule_engine import classify_rule_support
        from app.services.ground_truth_certification_service import (
            _cohort_item_accessible,
            _tenant_restricted_scope,
        )

        now = utc_now()
        scope = _tenant_restricted_scope(current_user) if current_user is not None else None
        org_stmt = select(OrganizationalContextRecord)
        if scope:
            org_stmt = org_stmt.where(OrganizationalContextRecord.customer == scope)
        org_rows = (await db.execute(org_stmt)).scalars().all()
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
            raw_items = (
                await db.execute(select(BenchmarkCohortItem).where(BenchmarkCohortItem.cohort_id == cohort.id))
            ).scalars().all()
            items = [
                it for it in raw_items
                if current_user is None or _cohort_item_accessible(current_user, it.customer)
            ]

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
        pilot_rules_breakdown: List[Dict[str, Any]] = []
        if pilot_rule_ids:
            from app.models.rule_versioning import RuleDependency
            from app.services.dependency_resolution_service import resolve_tenant_dependencies_from_rows

            all_rules = (await db.execute(select(Rule))).scalars().all()
            dep_rows = (
                await db.execute(select(RuleDependency).where(RuleDependency.membership_available == True))
            ).scalars().all()
            deps_cache: Dict[tuple[str, str], Dict[str, List[str]]] = {}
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
                c_state = (rec.approval_state if rec else None) or (contract.approval_state.value if contract else "PROVISIONAL")
                dk = (
                    (getattr(r_obj, "siem_instance_id", None) or "default", getattr(r_obj, "organization_scope", None) or "GLOBAL")
                    if r_obj is not None
                    else ("default", "GLOBAL")
                )
                if dk not in deps_cache:
                    deps_cache[dk] = resolve_tenant_dependencies_from_rows(
                        dep_rows,
                        siem_instance_id=dk[0],
                        tenant_scope=dk[1],
                    ).resolved_map
                sup = classify_rule_support(
                    r_obj,
                    contract_approval_state=c_state,
                    resolved_dependencies=deps_cache[dk],
                )
                if sup["executable"]:
                    pilot_exec += 1
                if not sup["original_definition_retrieved"]:
                    pilot_missing_def += 1
                if c_state == "APPROVED":
                    pilot_approved_contracts += 1
                pilot_rules_breakdown.append({
                    "rule_id": prid,
                    "original_definition_retrieved": bool(sup["original_definition_retrieved"]),
                    "classification": sup.get("classification"),
                    "executable": bool(sup["executable"]),
                    "contract_approval_state": c_state,
                    "unresolved_dependencies_count": len(sup.get("unresolved_dependencies") or []),
                })

        xml_batches_count = 0
        xml_imported_rules_count = 0
        try:
            from app.models.rule_versioning import RuleImportBatch
            xml_batches_count = len((await db.execute(select(RuleImportBatch.id))).scalars().all())
            for r in (await db.execute(select(Rule))).scalars().all():
                meta = getattr(r, "parsed_metadata", None) or {}
                src_type = str(getattr(r, "source_type", "") or "").upper()
                meta_src = str(meta.get("source") or meta.get("provenance") or "").upper() if isinstance(meta, dict) else ""
                if src_type == "AUTHORITATIVE_XML" or meta_src in (
                    "AUTHORITATIVE_XML_IMPORT",
                    "FORTISIEM_XML_IMPORT",
                    "XML_IMPORT",
                ):
                    xml_imported_rules_count += 1
        except Exception:
            pass

        persisted_th = await cls.get_persisted_acceptance_thresholds(
            db, cohort_key=cohort_key, current_user=current_user
        )
        threshold_approved = str(persisted_th.get("status", "")).upper() == "APPROVED"
        evidence_frozen = bool(is_frozen and cohort_size >= 20)
        pilot_unresolved_deps = sum(
            1 for b in pilot_rules_breakdown if b["original_definition_retrieved"] and not b["executable"]
        )
        pilot_rules_ok = bool(
            pilot_rule_ids
            and pilot_missing_def == 0
            and pilot_exec == len(pilot_rule_ids)
            and pilot_approved_contracts == len(pilot_rule_ids)
        )
        human_cert_ok = bool(cohort_size >= 20 and gt3_certified == cohort_size and disagreements == 0)

        blocking_reasons: List[str] = []
        if not evidence_frozen:
            blocking_reasons.append(f"{cohort_key} not frozen with >=20 incidents (current={cohort_size}, frozen={is_frozen})")
        if not pilot_rule_ids or pilot_missing_def > 0:
            blocking_reasons.append(f"Authoritative pilot rule definitions missing ({pilot_missing_def}/{len(pilot_rule_ids)})")
        if pilot_unresolved_deps > 0:
            blocking_reasons.append(
                f"Pilot rules have unresolved dependencies or unsupported syntax ({pilot_exec}/{len(pilot_rule_ids)} executable)"
            )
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
                "pilot_rule_ids": pilot_rule_ids,
                "pilot_rules_breakdown": pilot_rules_breakdown,
                "pilot_relevant_executable_rules": pilot_exec,
                "pilot_relevant_missing_definitions": pilot_missing_def,
                "pilot_relevant_approved_contracts": pilot_approved_contracts,
            },
            "xml_import_summary": {
                "batches_count": xml_batches_count,
                "xml_imported_rules_count": xml_imported_rules_count,
            },
            "preregistered_thresholds": persisted_th,
            "threshold_approval_status": persisted_th.get("status", "PROPOSED_PENDING_OWNER_APPROVAL"),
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

    @classmethod
    async def audit_pilot_freeze_integrity(
        cls,
        db: AsyncSession,
        *,
        cohort_key: str = AIS_3_3_PILOT_COHORT_ID,
    ) -> Dict[str, Any]:
        """
        Audits frozen cohort integrity: membership hash, raw event hashes, rule definition hashes,
        contract versions/hashes, org context snapshot, prior inference/learning/prompt exposure,
        and historical label isolation without modifying frozen evidence or exposing GT answers.
        """
        from app.models.actual_prompt_capture import ActualLLMPromptCapture
        from app.models.ais32_intelligence import OrganizationalContextRecord, RuleContractRecord

        cohort = (
            await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == cohort_key))
        ).scalar_one_or_none()
        if not cohort:
            return {"cohort_key": cohort_key, "exists": False, "membership_frozen": False}

        items = (
            await db.execute(
                select(BenchmarkCohortItem)
                .where(BenchmarkCohortItem.cohort_id == cohort.id)
                .options(
                    selectinload(BenchmarkCohortItem.incident).selectinload(Incident.ground_truth),
                    selectinload(BenchmarkCohortItem.incident).selectinload(Incident.events),
                    selectinload(BenchmarkCohortItem.incident).selectinload(Incident.rule),
                )
                .order_by(BenchmarkCohortItem.priority_rank.asc(), BenchmarkCohortItem.id.asc())
            )
        ).scalars().all()

        fids = [str(it.fortisiem_incident_id) for it in items]
        inc_ids = [it.incident_db_id for it in items if it.incident_db_id]
        membership_hash = _sha256_canonical(sorted(fids))

        raw_ev_matches = 0
        raw_ev_mismatches: List[str] = []
        rule_def_matches = 0
        rule_def_mismatches: List[str] = []
        rules_missing_pattern: Set[str] = set()
        hist_labeled = 0
        hist_unlabeled = 0
        cert_breakdown: Counter = Counter()

        for it in items:
            cert_breakdown[str(it.certification_status or "GT0_UNREVIEWED")] += 1
            if not it.incident:
                continue
            ev, _ = UniversalPromptEngine.extract_sanitized_events_and_summary(it.incident)
            cur_ev_hash = _sha256_canonical(ev)
            if it.raw_evidence_sha256 == cur_ev_hash:
                raw_ev_matches += 1
            else:
                raw_ev_mismatches.append(it.fortisiem_incident_id)

            r_obj = it.incident.rule
            pat = str(getattr(r_obj, "pattern_logic", "") or "").strip() if r_obj else ""
            if not pat:
                rules_missing_pattern.add(str(it.rule_id or getattr(it.incident, "event_type", "UNKNOWN")))
            cur_rule_hash = _sha256_canonical(str(getattr(r_obj, "pattern_logic", "") or getattr(r_obj, "raw_rule_text", "") or it.rule_id))
            if it.rule_definition_sha256 == cur_rule_hash:
                rule_def_matches += 1
            else:
                rule_def_mismatches.append(it.fortisiem_incident_id)

            if it.incident.ground_truth and it.incident.ground_truth.resolution:
                hist_labeled += 1
            else:
                hist_unlabeled += 1

        pilot_rule_ids = sorted({str(it.rule_id) for it in items if it.rule_id})
        contract_rows = (
            await db.execute(
                select(RuleContractRecord).where(RuleContractRecord.fortisiem_rule_id.in_(pilot_rule_ids))
            )
        ).scalars().all() if pilot_rule_ids else []
        contract_snapshot = [
            {
                "rule_id": c.fortisiem_rule_id,
                "contract_version": c.contract_version,
                "contract_hash": c.contract_hash,
                "approval_state": c.approval_state,
                "rule_definition_hash": c.rule_definition_hash,
            }
            for c in contract_rows
        ]
        org_rows = (await db.execute(select(OrganizationalContextRecord))).scalars().all()
        org_snapshot = {
            "total": len(org_rows),
            "approved": sum(1 for o in org_rows if o.approval_status == "APPROVED"),
            "pending": sum(1 for o in org_rows if o.approval_status == "PENDING_APPROVAL"),
            "expired": sum(1 for o in org_rows if o.approval_status == "EXPIRED"),
        }
        exec_cnt = len(
            (await db.execute(select(IntelligenceExecutionRecord.id).where(IntelligenceExecutionRecord.fortisiem_incident_id.in_(fids)))).scalars().all()
        ) if fids else 0
        learn_cnt = len(
            (await db.execute(select(LearningRecord.id).where(LearningRecord.incident_id.in_(inc_ids)))).scalars().all()
        ) if inc_ids else 0
        prompt_cnt = len(
            (await db.execute(select(ActualLLMPromptCapture.id).where(ActualLLMPromptCapture.incident_id.in_(fids)))).scalars().all()
        ) if fids else 0

        readiness = await cls.get_ais33_benchmark_readiness(db, cohort_key=cohort_key)
        return {
            "cohort_key": cohort_key,
            "exists": True,
            "membership_frozen": bool(cohort.is_frozen),
            "evidence_and_evaluation_ready": bool(readiness["ready_for_final_benchmark"]),
            "blocking_reasons": readiness["blocking_reasons"],
            "cohort_size": len(items),
            "membership_sha256": membership_hash,
            "raw_event_hashes": {
                "matched": raw_ev_matches,
                "mismatched_count": len(raw_ev_mismatches),
                "mismatched_fids": raw_ev_mismatches,
            },
            "rule_definition_hashes": {
                "matched": rule_def_matches,
                "mismatched_count": len(rule_def_mismatches),
                "rules_missing_pattern_logic": sorted(rules_missing_pattern),
                "pilot_rule_ids": pilot_rule_ids,
            },
            "original_frozen_snapshot": {
                "immutable": True,
                "membership_sha256": membership_hash,
                "cohort_size": len(items),
                "raw_evidence_all_matched": len(raw_ev_mismatches) == 0,
                "frozen_rule_sha_matches_live": rule_def_matches,
                "frozen_rule_sha_deltas_vs_live": len(rule_def_mismatches),
            },
            "proposed_authoritative_evaluation_snapshot": {
                "pilot_rule_ids": pilot_rule_ids,
                "rules_missing_authoritative_pattern": sorted(rules_missing_pattern),
                "authoritative_definitions_present_count": max(0, len(pilot_rule_ids) - len(rules_missing_pattern)),
                "authoritative_rule_contracts_count": len(contract_snapshot),
                "rule_contracts_approved": sum(1 for c in contract_snapshot if c.get("approval_state") == "APPROVED"),
                "requires_separate_snapshot_freeze_on_eval": True,
            },
            "rule_contracts_snapshot": contract_snapshot,
            "organizational_context_snapshot": org_snapshot,
            "prior_exposure": {
                "benchmark_executions": exec_cnt,
                "learning_records": learn_cnt,
                "prompt_captures": prompt_cnt,
                "exposure_flagged_items": sum(1 for it in items if bool(it.exposure_risk_flag)),
            },
            "historical_label_isolation": {
                "historical_labels_present_and_masked": hist_labeled,
                "no_historical_label": hist_unlabeled,
                "blind_review_enforced": True,
            },
            "certification_breakdown": dict(cert_breakdown),
        }

    @classmethod
    async def build_ais42_fresh_holdout_cohort(
        cls,
        db: AsyncSession,
        *,
        cohort_key: str = AIS_4_2_FRESH_HOLDOUT_COHORT_ID,
        target_min: int = 100,
        target_max: int = 150,
        freeze: bool = True,
    ) -> Dict[str, Any]:
        """
        AIS 4.2 Phase B2: Constructs and freezes a fresh independent unseen holdout cohort (N >= 100)
        strictly disjoint from DEV20, HOLDOUT_100, AIS_3_2_DEVELOPMENT, AIS_2_6E_FROZEN_20,
        AIS_3_3_PILOT_COHORT, LearningRecord, PromptCapture, and prior IntelligenceExecutionRecord runs.
        Excludes duplicate raw logs and same-rule/tenant/entity/window near-duplicates without reading GT labels.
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
        excluded_clusters: Set[Tuple[str, str, str, str]] = set()
        prior_keys = (
            FROZEN_AIS_2_6E_COHORT_ID,
            AIS_4_1_DEV20_COHORT_ID,
            AIS_3_0_HOLDOUT_COHORT_ID,
            AIS_3_2_DEVELOPMENT_COHORT_ID,
            AIS_3_3_PILOT_COHORT_ID,
        )
        for pkey in prior_keys:
            p_coh = (await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == pkey))).scalar_one_or_none()
            if not p_coh:
                continue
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
                if pit.raw_evidence_sha256:
                    excluded_hashes.add(str(pit.raw_evidence_sha256))
                if pit.incident:
                    ev, _ = UniversalPromptEngine.extract_sanitized_events_and_summary(pit.incident)
                    excluded_hashes.add(_sha256_canonical(ev))
                    raw_log_strs = [str(getattr(e, "raw_log", "") or "") for e in (pit.incident.events or []) if getattr(e, "raw_log", None)]
                    if raw_log_strs:
                        excluded_hashes.add(_sha256_canonical(raw_log_strs))
                    excluded_clusters.add((
                        str(pit.rule_id or getattr(pit.incident, "event_type", "") or ""),
                        str(pit.customer or getattr(pit.incident, "customer", "") or ""),
                        str(getattr(pit.incident, "source_ip", "") or ""),
                        str(getattr(pit.incident, "reporting_device", "") or ""),
                    ))

        for lr_id in (await db.execute(select(LearningRecord.incident_id))).scalars().all():
            if lr_id:
                excluded_db_ids.add(str(lr_id))
        for cap_fid in (await db.execute(select(ActualLLMPromptCapture.incident_id))).scalars().all():
            if cap_fid:
                excluded_fids.add(str(cap_fid))
        for ex_fid in (await db.execute(select(IntelligenceExecutionRecord.fortisiem_incident_id))).scalars().all():
            if ex_fid:
                excluded_fids.add(str(ex_fid))

        candidates = (
            await db.execute(
                select(Incident)
                .options(selectinload(Incident.events), selectinload(Incident.rule))
                .order_by(desc(Incident.first_seen_epoch), desc(Incident.created_at))
                .limit(2000)
            )
        ).scalars().all()
        # Prefer telemetry-complete incidents (db_events > 0) before metadata-only fallbacks
        candidates.sort(key=lambda x: (0 if len(x.events or []) > 0 else 1))

        seen_hashes: Set[str] = set(excluded_hashes)
        seen_clusters: Set[Tuple[str, str, str, str]] = set(excluded_clusters)
        by_rule_tenant: Dict[Tuple[str, str], List[Tuple[Incident, str]]] = defaultdict(list)

        for inc in candidates:
            fid = str(inc.incident_id or "").strip()
            if not fid or fid in excluded_fids or str(inc.id) in excluded_db_ids:
                continue
            ev, _ = UniversalPromptEngine.extract_sanitized_events_and_summary(inc)
            if not ev:
                continue
            ev_hash = _sha256_canonical(ev)
            raw_log_strs = [str(getattr(e, "raw_log", "") or "") for e in (inc.events or []) if getattr(e, "raw_log", None)]
            raw_hash = _sha256_canonical(raw_log_strs) if raw_log_strs else ev_hash
            if ev_hash in seen_hashes or raw_hash in seen_hashes:
                continue
            r_key = str(getattr(inc.rule, "rule_id", None) or inc.event_type or "UNKNOWN")
            cust = str(inc.customer or "DEFAULT")
            src = str(inc.source_ip or "")
            host = str(inc.reporting_device or "")
            cluster_key = (r_key, cust, src, host)
            if cluster_key in seen_clusters:
                continue
            seen_hashes.add(ev_hash)
            seen_hashes.add(raw_hash)
            seen_clusters.add(cluster_key)
            by_rule_tenant[(r_key, cust)].append((inc, ev_hash))

        # Round-robin across (rule, tenant) pairs for multi-rule & multi-tenant balance
        selected: List[Tuple[Incident, str]] = []
        queues = [list(v) for k, v in sorted(by_rule_tenant.items())]
        while len(selected) < target_max and any(queues):
            for q in queues:
                if q and len(selected) < target_max:
                    selected.append(q.pop(0))

        is_sufficient = len(selected) >= target_min
        if not existing:
            cohort = BenchmarkCohort(
                cohort_key=cohort_key,
                name="AIS 4.2 Fresh Independent Holdout Cohort",
                description="Frozen unseen multi-tenant, multi-rule, deduplicated holdout cohort for AIS 4.2 certification.",
                version="4.2",
                is_frozen=bool(freeze and is_sufficient),
                required_reviewers=2,
                excluded_from_learning=True,
            )
            db.add(cohort)
            await db.flush()
        else:
            cohort = existing
            cohort.is_frozen = bool(freeze and is_sufficient)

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
                    is_priority=(rank <= 10),
                    priority_rank=rank,
                    raw_evidence_sha256=ev_hash,
                    rule_definition_sha256=r_txt_hash,
                    eligibility_status="ELIGIBLE",
                    certification_status="GT0_UNREVIEWED",
                    exposure_risk_flag=False,
                    exposure_risk_reason="Verified unseen against DEV20, HOLDOUT_100, AIS_3_2_DEVELOPMENT, AIS_2_6E_FROZEN_20, AIS_3_3_PILOT_COHORT, LearningRecord, PromptCapture, and prior executions.",
                )
            )
        await db.commit()

        return {
            "cohort_key": cohort_key,
            "already_exists": False,
            "is_frozen": bool(cohort.is_frozen),
            "meets_minimum_target": is_sufficient,
            "target_min": target_min,
            "target_max": target_max,
            "selected_count": len(selected),
            "unique_rules": len({str(getattr(i.rule, "rule_id", None) or i.event_type) for i, _ in selected}),
            "tenant_distribution": dict(Counter(str(i.customer or "DEFAULT") for i, _ in selected)),
            "manifest_sha256": _sha256_canonical([{"fid": str(i.incident_id), "ev_hash": h} for i, h in selected]),
            "requires_blind_gt3_certification": True,
        }

    @classmethod
    async def audit_ais42_dataset_governance(cls, db: AsyncSession) -> Dict[str, Any]:
        """Audits logical isolation across B1 (Dev/Regression), B2 (Fresh Holdout), and B3 (Protected Pilot)."""
        protected_status = await cls.verify_protected_cohorts_intact(db)
        cohorts_to_check = (
            AIS_4_1_DEV20_COHORT_ID,
            AIS_3_0_HOLDOUT_COHORT_ID,
            AIS_4_2_FRESH_HOLDOUT_COHORT_ID,
            AIS_3_3_PILOT_COHORT_ID,
        )
        cohort_sets: Dict[str, Dict[str, Set[str]]] = {}
        for ck in cohorts_to_check:
            coh = (await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == ck))).scalar_one_or_none()
            if not coh:
                cohort_sets[ck] = {"present": False, "fids": set(), "hashes": set()}
                continue
            items = (await db.execute(select(BenchmarkCohortItem).where(BenchmarkCohortItem.cohort_id == coh.id))).scalars().all()
            cohort_sets[ck] = {
                "present": True,
                "is_frozen": bool(coh.is_frozen),
                "count": len(items),
                "fids": {str(it.fortisiem_incident_id) for it in items if it.fortisiem_incident_id},
                "hashes": {str(it.raw_evidence_sha256) for it in items if it.raw_evidence_sha256},
            }

        b1_fids = cohort_sets[AIS_4_1_DEV20_COHORT_ID]["fids"] | cohort_sets[AIS_3_0_HOLDOUT_COHORT_ID]["fids"]
        b1_hashes = cohort_sets[AIS_4_1_DEV20_COHORT_ID]["hashes"] | cohort_sets[AIS_3_0_HOLDOUT_COHORT_ID]["hashes"]
        b2_fids = cohort_sets[AIS_4_2_FRESH_HOLDOUT_COHORT_ID]["fids"]
        b2_hashes = cohort_sets[AIS_4_2_FRESH_HOLDOUT_COHORT_ID]["hashes"]
        b3_fids = cohort_sets[AIS_3_3_PILOT_COHORT_ID]["fids"]
        b3_hashes = cohort_sets[AIS_3_3_PILOT_COHORT_ID]["hashes"]

        return {
            "protected_cohorts": protected_status,
            "b1_dev_regression": {
                "dev20_count": cohort_sets[AIS_4_1_DEV20_COHORT_ID].get("count", 0),
                "holdout100_count": cohort_sets[AIS_3_0_HOLDOUT_COHORT_ID].get("count", 0),
                "h100_classification": "REGRESSION_COHORT",
                "combined_fids": len(b1_fids),
            },
            "b2_fresh_holdout": {
                "cohort_key": AIS_4_2_FRESH_HOLDOUT_COHORT_ID,
                "present": cohort_sets[AIS_4_2_FRESH_HOLDOUT_COHORT_ID]["present"],
                "is_frozen": cohort_sets[AIS_4_2_FRESH_HOLDOUT_COHORT_ID].get("is_frozen", False),
                "count": cohort_sets[AIS_4_2_FRESH_HOLDOUT_COHORT_ID].get("count", 0),
                "b1_fid_overlap": len(b2_fids & b1_fids),
                "b1_hash_overlap": len(b2_hashes & b1_hashes),
                "b3_fid_overlap": len(b2_fids & b3_fids),
                "b3_hash_overlap": len(b2_hashes & b3_hashes),
            },
            "b3_protected_pilot": protected_status.get(AIS_3_3_PILOT_COHORT_ID, {"present": False}),
            "isolation_verified": (
                len(b2_fids & b1_fids) == 0
                and len(b2_hashes & b1_hashes) == 0
                and len(b2_fids & b3_fids) == 0
                and len(b2_hashes & b3_hashes) == 0
            ),
        }
