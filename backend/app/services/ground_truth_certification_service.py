"""
AIS 2.6f — Human Ground Truth Certification & Blind Cohort Service

Establishes independently verified human ground truth (GT-0 -> GT-2 -> GT-3 / Adjudication)
for frozen benchmark cohorts (`AIS_2_6E_FROZEN_20`) while enforcing:
1. Strict blind review: AI predictions, trust scores, historical FortiSIEM resolutions,
   and sibling reviewer conclusions are NEVER leaked during active human review.
2. Benchmark isolation: Certification reviews NEVER write into `LearningRecord`, RAG pools,
   or operational prompt optimization.
3. Transactional review locking, dual-reviewer independence, conflict adjudication,
   and immutable reopen revision history.
"""

import hashlib
import json
import logging
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import and_, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.analyst_feedback import (
    AnalystReviewAdjudication,
    AnalystVerdictReview,
    BenchmarkCohort,
    BenchmarkCohortItem,
    BenchmarkReviewRevision,
)
from app.models.audit import AuditLog
from app.models.incident import HistoricalGroundTruth, Incident, IncidentEvent
from app.models.investigation import Investigation, InvestigationEvidence
from app.models.learning import LearningRecord
from app.models.prompt import PromptVersion, RulePrompt
from app.models.rule import Rule
from app.schemas.ground_truth import (
    AdditionalEvidenceInput,
    CohortProgressCounters,
    CohortSummaryResponse,
    GroundTruthAdjudicateRequest,
    GroundTruthDetailResponse,
    GroundTruthQueueItem,
    GroundTruthQueueResponse,
    GroundTruthReopenRequest,
    GroundTruthReviewSubmitRequest,
    GroundTruthUnlockRequest,
    RawLogEntry,
    ReviewerSubmissionSummary,
    RuleDefinitionView,
)
from app.services.blind_review_guard import (
    AIS_3_0_HOLDOUT_COHORT_ID,
    AIS_3_0_HOLDOUT_COHORT_NAME,
    AIS_4_1_DEV20_COHORT_ID,
    AIS_4_1_DEV20_COHORT_NAME,
    AIS_4_1_DEV20_ITEMS,
    FROZEN_AIS_2_6E_COHORT_ID,
    FROZEN_AIS_2_6E_COHORT_NAME,
    FROZEN_AIS_2_6E_ITEMS,
    has_ai_notes_contamination,
)

_DEV_COHORT_KEYS = {"AIS_3_2_DEVELOPMENT", AIS_4_1_DEV20_COHORT_ID}
from app.services.evidence_normalization_service import EvidenceNormalizationService
from app.services.tenant_scope import effective_tenant_scope
from app.utils.datetime_utils import utc_now


def _tenant_restricted_scope(current_user: Any) -> Optional[str]:
    """Returns explicit tenant scope when user is bound to a non-default tenant."""
    scope = effective_tenant_scope(current_user)
    if not scope or scope.upper() == "DEFAULT":
        return None
    return scope


def _cohort_item_accessible(current_user: Any, item_customer: Optional[str]) -> bool:
    scope = _tenant_restricted_scope(current_user)
    if not scope:
        return True
    return str(item_customer or "").strip() == scope

logger = logging.getLogger("ai_verdict.ground_truth")

_REVIEW_STATUS_LABEL_MAP: Dict[str, str] = {
    "GT0_UNREVIEWED": "Pending Review",
    "GT1_HISTORICAL_ONLY": "Pending Review",
    "GT2_SINGLE_REVIEW": "Pending Review",
    "PENDING_SECOND_REVIEW": "Pending Review",
    "IN_PROGRESS": "In Review",
    "CONFLICT_PENDING_ADJUDICATION": "Disputed",
    "GT3_CERTIFIED": "Certified",
    "CERTIFIED_INCONCLUSIVE": "Insufficient Evidence",
}


def _human_review_status_label(cert_status: str, my_status: str = "NOT_STARTED") -> str:
    st = str(cert_status or "").upper().strip()
    if my_status == "DRAFT" and st in ("GT0_UNREVIEWED", "GT1_HISTORICAL_ONLY", "IN_PROGRESS"):
        return "In Review"
    return _REVIEW_STATUS_LABEL_MAP.get(st, "Pending Review")

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_FIXTURE_ZIP = _REPO_ROOT / "fixtures" / "Incident json.zip"


def _sha256_canonical(obj: Any) -> str:
    serialized = json.dumps(obj, sort_keys=True, default=str, ensure_ascii=True)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _user_identity(current_user: Any) -> Tuple[str, str, bool]:
    user_id = str(getattr(current_user, "id", "") or "")
    username = str(getattr(current_user, "username", "") or "")
    role = str(getattr(current_user, "role", "") or "")
    is_admin = role in ("Administrator", "SuperAdmin", "SOC_Manager") or bool(
        getattr(current_user, "is_superuser", False)
    )
    reviewer_key = username or user_id or "reviewer"
    return reviewer_key, user_id, is_admin


def _resolve_cohort_item_vendor(
    rule_id: Optional[str],
    rule_obj: Optional[Rule] = None,
    meta: Optional[Dict[str, Any]] = None,
) -> str:
    """Deterministically resolves vendor/telemetry source without falling back to Prisma SASE for unrelated rules."""
    if meta and meta.get("vendor"):
        return str(meta["vendor"])
    rid = str(rule_id or (rule_obj.rule_id if rule_obj else "") or "").upper()
    if "CS_" in rid or "CROWDSTRIKE" in rid:
        return "CrowdStrike"
    if "PRISMA" in rid:
        return "Prisma SASE"
    if "MISP" in rid:
        return "MISP Threat Intel"
    if "FGT_" in rid or "_FGT_" in rid:
        return "FortiGate"
    if "IPS_" in rid or "SEC_IPS" in rid:
        return "IPS / Firewall"
    if "ACCELOPS" in rid or "NO_LOGS" in rid:
        return "FortiSIEM System"
    if rule_obj is not None:
        ds = str(getattr(rule_obj, "data_source", "") or "").strip()
        if "fgt" in ds.lower() or "fw" in ds.lower() or "fortigate" in ds.lower():
            return "FortiGate / Firewall"
    return "FortiSIEM"


def _classify_item_exposure(
    *,
    inc: Optional[Incident],
    in_learning: bool,
    in_other_cohort: bool,
    has_unmasked_ai_notes: bool,
    has_prompt_capture: bool,
) -> Tuple[str, bool, str, Dict[str, Any]]:
    """
    Distinguishes actual leakage (`CONFIRMED_EXPOSURE`) from masked historical/operational
    records (`HISTORICAL_LABEL_EXISTS_BUT_MASKED`) and clean records (`VERIFIED_NO_DETECTED_EXPOSURE`).
    """
    if not inc:
        return (
            "EXPOSURE_UNCERTAIN",
            True,
            "Incident telemetry missing from operational store; exposure telemetry unavailable.",
            {"incident_present": False},
        )

    hist_gt = getattr(inc, "ground_truth", None)
    hist_res = str(getattr(hist_gt, "resolution", "") or "").strip()
    has_hist_label = bool(hist_res)
    has_op_ai = bool(getattr(inc, "ai_verdict", None))
    op_model = str((inc.ai_verdict or {}).get("model_identifier") or "") if has_op_ai else ""
    details = {
        "incident_present": True,
        "has_historical_resolution": has_hist_label,
        "historical_label_masked": True,
        "has_operational_ai_verdict": has_op_ai,
        "operational_ai_model": op_model or None,
        "operational_ai_masked": True,
        "in_learning_records": bool(in_learning),
        "in_other_benchmark_cohort": bool(in_other_cohort),
        "has_prompt_capture": bool(has_prompt_capture),
        "has_unmasked_ai_notes": bool(has_unmasked_ai_notes),
    }

    if in_learning or in_other_cohort:
        reasons = []
        if in_learning:
            reasons.append("Present in LearningRecord/RAG pool")
        if in_other_cohort:
            reasons.append("Overlaps another benchmark cohort")
        return ("CONFIRMED_EXPOSURE", True, "; ".join(reasons), details)

    if has_hist_label or has_op_ai or has_unmasked_ai_notes:
        reasons = []
        if has_hist_label:
            lbl_kind = "ML-generated" if getattr(hist_gt, "is_ml_generated", False) else "Historical SIEM"
            reasons.append(f"{lbl_kind} label present in DB (masked during blind review)")
        if has_op_ai:
            reasons.append(f"Prior operational ai_verdict ({op_model or 'GUARD'}) masked during blind review")
        if has_unmasked_ai_notes:
            reasons.append("Legacy [AI Verdict] handover note sanitized on read")
        return ("HISTORICAL_LABEL_EXISTS_BUT_MASKED", False, "; ".join(reasons), details)

    return (
        "VERIFIED_NO_DETECTED_EXPOSURE",
        False,
        "No historical resolution label, no operational AI verdict, and zero RAG/LearningRecord exposure detected.",
        details,
    )


class GroundTruthCertificationService:
    """Service layer managing frozen benchmark cohorts and blind GT-2/GT-3 certification."""

    @classmethod
    async def ensure_ais_2_6e_cohort_registered(
        cls,
        db: AsyncSession,
        load_from_zip_if_missing: bool = True,
        zip_path: Optional[Path] = None,
    ) -> BenchmarkCohort:
        """
        Idempotently ensures `AIS_2_6E_FROZEN_20` and all 20 frozen CrowdStrike & Prisma SASE
        items are registered. Links existing DB incidents cleanly without overwriting data,
        and imports raw telemetry from `fixtures/Incident json.zip` ONLY for items missing in DB.
        """
        c_res = await db.execute(
            select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == FROZEN_AIS_2_6E_COHORT_ID)
        )
        cohort = c_res.scalar_one_or_none()
        if not cohort:
            cohort = BenchmarkCohort(
                cohort_key=FROZEN_AIS_2_6E_COHORT_ID,
                name=FROZEN_AIS_2_6E_COHORT_NAME,
                description=(
                    "Frozen 20-incident empirical benchmark cohort (10 CrowdStrike + 10 Prisma SASE) "
                    "established in AIS 2.6e, starting with 5 priority pilot incidents."
                ),
                version="2.6e",
                is_frozen=True,
                required_reviewers=2,
                excluded_from_learning=True,
            )
            db.add(cohort)
            await db.flush()

        # Check existing cohort items
        existing_items_res = await db.execute(
            select(BenchmarkCohortItem).where(BenchmarkCohortItem.cohort_id == cohort.id)
        )
        existing_by_fid = {item.fortisiem_incident_id: item for item in existing_items_res.scalars().all()}

        # Index ZIP payloads lazily only if needed
        zip_index: Optional[Dict[str, dict]] = None
        target_zip = zip_path or _DEFAULT_FIXTURE_ZIP

        def _load_zip_payload(fid: str) -> Optional[dict]:
            nonlocal zip_index
            if zip_index is None:
                zip_index = {}
                if load_from_zip_if_missing and target_zip.exists():
                    try:
                        with zipfile.ZipFile(target_zip, "r") as zf:
                            for name in zf.namelist():
                                if not name.lower().endswith(".json"):
                                    continue
                                try:
                                    data = json.loads(zf.read(name).decode("utf-8"))
                                    if isinstance(data, dict):
                                        z_fid = str(data.get("incidentId") or data.get("id") or "").strip()
                                        if z_fid:
                                            zip_index[z_fid] = data
                                except Exception:
                                    continue
                    except Exception as exc:
                        logger.warning(f"Unable to index fixture ZIP {target_zip}: {exc}")
            return zip_index.get(fid)

        for meta in FROZEN_AIS_2_6E_ITEMS:
            fid = meta["fortisiem_incident_id"]
            # Resolve Incident row in DB
            inc_res = await db.execute(
                select(Incident)
                .where(Incident.incident_id == fid)
                .options(selectinload(Incident.events), selectinload(Incident.ground_truth), selectinload(Incident.rule))
            )
            inc = inc_res.scalars().first()

            if not inc and load_from_zip_if_missing:
                raw_json = _load_zip_payload(fid)
                if raw_json:
                    try:
                        from app.services.ingestion_service import IngestionService
                        ing = IngestionService(db)
                        await ing.ingest_single_json(
                            raw_data=raw_json,
                            filename=f"benchmark_seed_{fid}.json",
                            username="system_cohort_seed",
                        )
                        inc_res = await db.execute(
                            select(Incident)
                            .where(Incident.incident_id == fid)
                            .options(
                                selectinload(Incident.events),
                                selectinload(Incident.ground_truth),
                                selectinload(Incident.rule),
                            )
                        )
                        inc = inc_res.scalars().first()
                    except Exception as exc:
                        logger.warning(f"Failed ingesting frozen incident {fid} from fixture ZIP: {exc}")

            # Resolve Rule metadata
            rule_obj = inc.rule if (inc and inc.rule) else None
            if not rule_obj:
                r_res = await db.execute(
                    select(Rule).where(
                        or_(
                            Rule.event_type == meta["event_type"],
                            Rule.rule_id == meta["event_type"],
                        )
                    )
                )
                rule_obj = r_res.scalars().first()

            # Compute deterministic digests
            raw_hash = ""
            canon_hash = ""
            rule_hash = ""
            if inc:
                raw_payload_data = inc.raw_payload or [
                    {
                        "event_id": ev.event_id,
                        "raw_log": ev.raw_log,
                        "attributes": ev.attributes,
                    }
                    for ev in (inc.events or [])
                ]
                raw_hash = _sha256_canonical(raw_payload_data)
                try:
                    norm = EvidenceNormalizationService.normalize_incident_evidence(
                        incident=inc, events=list(inc.events or [])
                    )
                    canon_hash = _sha256_canonical([r.model_dump() for r in norm.records])
                except Exception:
                    canon_hash = raw_hash
            if rule_obj:
                rule_hash = _sha256_canonical({
                    "rule_id": rule_obj.rule_id,
                    "name": rule_obj.name,
                    "description": rule_obj.description,
                    "severity": rule_obj.severity,
                    "pattern_logic": rule_obj.pattern_logic,
                    "parsed_metadata": rule_obj.parsed_metadata,
                    "raw_rule_text": rule_obj.raw_rule_text,
                })

            # Detect pre-existing exposure risk (without modifying historical/ai records!)
            exposure_flag = False
            exposure_reasons: List[str] = []
            if inc:
                if inc.ai_verdict:
                    exposure_flag = True
                    exposure_reasons.append("AI evaluation record present in operational store (masked in UI/API)")
                if inc.ground_truth and inc.ground_truth.resolution:
                    exposure_flag = True
                    lbl_kind = "ML-generated" if inc.ground_truth.is_ml_generated else "Historical SIEM"
                    exposure_reasons.append(f"{lbl_kind} label present in DB (masked during blind review)")
                inv_res = await db.execute(
                    select(Investigation).where(Investigation.incident_id == inc.id)
                )
                inv = inv_res.scalars().first()
                if inv and has_ai_notes_contamination(inv.analyst_notes):
                    exposure_flag = True
                    exposure_reasons.append("Legacy [AI Verdict] handover note on Investigation record (sanitized on read)")

            has_hist_gt = bool(inc and inc.ground_truth and inc.ground_truth.resolution)
            initial_cert_status = "GT1_HISTORICAL_ONLY" if has_hist_gt else "GT0_UNREVIEWED"

            existing = existing_by_fid.get(fid)
            if not existing:
                item = BenchmarkCohortItem(
                    cohort_id=cohort.id,
                    incident_db_id=inc.id if inc else None,
                    fortisiem_incident_id=fid,
                    rule_id=meta["event_type"],
                    rule_name=meta["rule_name"],
                    expected_policy_version_id=meta["approved_prompt_version_id"],
                    expected_policy_prompt_id=meta["approved_rule_prompt_id"],
                    customer=(inc.customer if inc else meta["customer"]) or meta["customer"],
                    is_priority=(meta["priority_tier"] == "PRIORITY_5"),
                    priority_rank=meta["sequence_order"],
                    raw_evidence_sha256=raw_hash,
                    rule_definition_sha256=rule_hash,
                    canonical_evidence_sha256=canon_hash,
                    eligibility_status="ELIGIBLE" if inc else "PENDING_INGEST",
                    certification_status=initial_cert_status,
                    exposure_risk_flag=exposure_flag,
                    exposure_risk_reason="; ".join(exposure_reasons),
                )
                db.add(item)
            else:
                if inc and not existing.incident_db_id:
                    existing.incident_db_id = inc.id
                    existing.eligibility_status = "ELIGIBLE"
                if raw_hash and not existing.raw_evidence_sha256:
                    existing.raw_evidence_sha256 = raw_hash
                if canon_hash and not existing.canonical_evidence_sha256:
                    existing.canonical_evidence_sha256 = canon_hash
                if rule_hash and not existing.rule_definition_sha256:
                    existing.rule_definition_sha256 = rule_hash
                existing.exposure_risk_flag = exposure_flag
                existing.exposure_risk_reason = "; ".join(exposure_reasons)
                # Only upgrade GT0 -> GT1 automatically if no human reviews started yet
                if existing.certification_status == "GT0_UNREVIEWED" and has_hist_gt:
                    existing.certification_status = "GT1_HISTORICAL_ONLY"
                db.add(existing)

        await db.commit()
        await db.refresh(cohort)
        return cohort

    @classmethod
    async def list_cohorts(
        cls, db: AsyncSession, current_user: Any
    ) -> List[CohortSummaryResponse]:
        # Always ensure the frozen AIS 2.6e cohort exists cleanly
        res = await db.execute(
            select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == FROZEN_AIS_2_6E_COHORT_ID)
        )
        cohort = res.scalar_one_or_none()
        if not cohort:
            cohort = await cls.ensure_ais_2_6e_cohort_registered(db)
        else:
            cnt_res = await db.execute(
                select(BenchmarkCohortItem.id).where(BenchmarkCohortItem.cohort_id == cohort.id)
            )
            if len(cnt_res.all()) < 20:
                cohort = await cls.ensure_ais_2_6e_cohort_registered(db)

        all_cohorts = (await db.execute(select(BenchmarkCohort).order_by(BenchmarkCohort.created_at))).scalars().all()
        summaries: List[CohortSummaryResponse] = []
        for c in all_cohorts:
            progress = await cls._build_progress_counters(db, c, current_user)
            summaries.append(
                CohortSummaryResponse(
                    id=c.id,
                    cohort_key=c.cohort_key,
                    name=c.name,
                    description=c.description,
                    version=c.version,
                    is_frozen=c.is_frozen,
                    required_reviewers=c.required_reviewers,
                    excluded_from_learning=c.excluded_from_learning,
                    progress=progress,
                )
            )
        return summaries

    @classmethod
    async def _get_cohort_or_404(cls, db: AsyncSession, cohort_key: str) -> BenchmarkCohort:
        res = await db.execute(
            select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == cohort_key)
        )
        cohort = res.scalar_one_or_none()
        if not cohort and cohort_key == FROZEN_AIS_2_6E_COHORT_ID:
            cohort = await cls.ensure_ais_2_6e_cohort_registered(db)
        if not cohort:
            raise ValueError(f"Benchmark cohort '{cohort_key}' not found.")
        return cohort

    @classmethod
    async def _build_progress_counters(
        cls,
        db: AsyncSession,
        cohort: BenchmarkCohort,
        current_user: Any,
    ) -> CohortProgressCounters:
        items = (
            await db.execute(
                select(BenchmarkCohortItem).where(BenchmarkCohortItem.cohort_id == cohort.id)
            )
        ).scalars().all()
        items = [it for it in items if _cohort_item_accessible(current_user, it.customer)]

        reviewer_key, user_id, _ = _user_identity(current_user)
        user_keys = {k for k in (reviewer_key, user_id) if k}

        inc_ids = [it.incident_db_id for it in items if it.incident_db_id]
        rev_by_inc: Dict[str, List[AnalystVerdictReview]] = {}
        learned_ids: set = set()
        other_cohort_ids: set = set()
        captured_fids: set = set()
        bench_status_by_fid: Dict[str, str] = {}
        inc_by_id: Dict[str, Incident] = {}

        if inc_ids:
            revs = (
                await db.execute(
                    select(AnalystVerdictReview).where(
                        AnalystVerdictReview.incident_id.in_(inc_ids),
                        AnalystVerdictReview.review_mode == "BENCHMARK_CERTIFICATION",
                    )
                )
            ).scalars().all()
            for r in revs:
                rev_by_inc.setdefault(r.incident_id, []).append(r)

            incs = (
                await db.execute(
                    select(Incident)
                    .where(Incident.id.in_(inc_ids))
                    .options(selectinload(Incident.ground_truth))
                )
            ).scalars().all()
            inc_by_id = {x.id: x for x in incs}
            learned_ids = {
                row[0]
                for row in (
                    await db.execute(
                        select(LearningRecord.incident_id).where(LearningRecord.incident_id.in_(inc_ids))
                    )
                ).all()
            }
            stmt_other = select(BenchmarkCohortItem.incident_db_id).where(
                BenchmarkCohortItem.cohort_id != cohort.id,
                BenchmarkCohortItem.incident_db_id.in_(inc_ids),
            )
            if cohort.cohort_key in _DEV_COHORT_KEYS:
                stmt_other = stmt_other.join(
                    BenchmarkCohort, BenchmarkCohortItem.cohort_id == BenchmarkCohort.id
                ).where(BenchmarkCohort.cohort_key.notin_(tuple(_DEV_COHORT_KEYS)))
            other_cohort_ids = {row[0] for row in (await db.execute(stmt_other)).all()}

        bench_status_by_fid = await cls._load_latest_benchmark_statuses(db, cohort.cohort_key)

        p = CohortProgressCounters(
            cohort_key=cohort.cohort_key,
            total=len(items),
            excluded_from_learning=cohort.excluded_from_learning,
        )
        for it in items:
            st = it.certification_status
            inc_revs = rev_by_inc.get(it.incident_db_id or "", [])
            locked_r1_reviewers = {r.reviewer_id for r in inc_revs if r.is_locked and r.certification_round == 1}
            has_first_rev = len(locked_r1_reviewers) >= 1 or st in (
                "GT2_SINGLE_REVIEW",
                "PENDING_SECOND_REVIEW",
                "CONFLICT_PENDING_ADJUDICATION",
                "GT3_CERTIFIED",
                "CERTIFIED_INCONCLUSIVE",
            )
            has_second_rev = len(locked_r1_reviewers) >= 2 or st in (
                "CONFLICT_PENDING_ADJUDICATION",
                "GT3_CERTIFIED",
                "CERTIFIED_INCONCLUSIVE",
            )
            if has_first_rev:
                p.first_reviews_completed_count += 1
                p.single_review_coverage_count += 1
            if has_second_rev:
                p.second_reviews_completed_count += 1

            if it.is_priority:
                p.priority_total += 1
                if st in ("GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE"):
                    p.priority_certified += 1
                if has_first_rev:
                    p.priority_single_reviewed += 1
            else:
                p.remaining_total += 1
                if st in ("GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE"):
                    p.remaining_certified += 1

            if st == "GT0_UNREVIEWED":
                p.gt0_unreviewed += 1
            elif st == "GT1_HISTORICAL_ONLY":
                p.gt1_historical_only += 1
            elif st == "IN_PROGRESS":
                p.in_progress += 1
            elif st == "GT2_SINGLE_REVIEW":
                p.gt2_single_review += 1
            elif st == "CONFLICT_PENDING_ADJUDICATION":
                p.conflict_pending_adjudication += 1
            elif st == "GT3_CERTIFIED":
                p.gt3_certified += 1
            elif st == "CERTIFIED_INCONCLUSIVE":
                p.certified_inconclusive += 1

            inc_obj = inc_by_id.get(it.incident_db_id or "")
            exp_status, exp_flag, _, _ = _classify_item_exposure(
                inc=inc_obj,
                in_learning=(it.incident_db_id in learned_ids) if it.incident_db_id else False,
                in_other_cohort=(it.incident_db_id in other_cohort_ids) if it.incident_db_id else False,
                has_unmasked_ai_notes=False,
                has_prompt_capture=(it.fortisiem_incident_id in captured_fids),
            )
            if exp_status == "VERIFIED_NO_DETECTED_EXPOSURE":
                p.verified_no_exposure_count += 1
            elif exp_status == "HISTORICAL_LABEL_EXISTS_BUT_MASKED":
                p.historical_masked_count += 1
            elif exp_status == "CONFIRMED_EXPOSURE":
                p.confirmed_exposure_count += 1
                p.quarantined_count += 1
            else:
                p.exposure_uncertain_count += 1

            if exp_flag:
                p.exposure_risk_count += 1

            if it.eligibility_status == "ELIGIBLE" and exp_status != "CONFIRMED_EXPOSURE":
                p.benchmark_eligible_count += 1
                p.inference_eligible_count += 1
                if st in ("GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE"):
                    p.certified_accuracy_eligible_count += 1

            b_st = bench_status_by_fid.get(it.fortisiem_incident_id)
            if b_st:
                p.benchmark_executed_count += 1
                if b_st == "COMPLETED":
                    p.benchmark_completed_count += 1

            for r in inc_revs:
                if r.reviewer_id in user_keys:
                    if r.is_locked:
                        p.my_locked_reviews += 1
                    elif r.is_draft:
                        p.my_draft_reviews += 1

        p.gt3_certified_total_count = p.gt3_certified + p.certified_inconclusive
        p.ready_for_priority_benchmark = (
            p.priority_total > 0 and p.priority_certified >= p.priority_total
        )
        p.ready_for_full_benchmark = (
            p.total > 0
            and p.conflict_pending_adjudication == 0
            and (
                (p.gt2_single_review + p.gt3_certified + p.certified_inconclusive) >= p.total
                if int(getattr(cohort, "required_reviewers", 2) or 2) == 1
                else (p.gt3_certified + p.certified_inconclusive) >= p.total
            )
        )
        p.provisional_gt2_benchmark_ready = (
            p.total > 0
            and p.conflict_pending_adjudication == 0
            and p.single_review_coverage_count >= p.total
            and p.benchmark_eligible_count > 0
        )
        return p

    @classmethod
    async def _load_latest_benchmark_statuses(
        cls, db: AsyncSession, cohort_key: str
    ) -> Dict[str, str]:
        """Loads per-incident benchmark execution statuses across AIS 3.1 runs or latest per-incident AIS 3.2/4.1 runs."""
        statuses: Dict[str, str] = {}
        try:
            from app.models.ais31_benchmark import AIS31BenchmarkResult, AIS31BenchmarkRun
            from app.models.ais32_intelligence import IntelligenceExecutionRecord

            latest_run = (
                await db.execute(
                    select(AIS31BenchmarkRun)
                    .where(AIS31BenchmarkRun.cohort_key == cohort_key)
                    .order_by(desc(AIS31BenchmarkRun.started_at))
                    .limit(1)
                )
            ).scalar_one_or_none()
            if latest_run:
                b_res = (
                    await db.execute(
                        select(AIS31BenchmarkResult).where(AIS31BenchmarkResult.run_id == latest_run.id)
                    )
                ).scalars().all()
                for br in b_res:
                    statuses[br.fortisiem_incident_id] = br.execution_status

            b32_rows = (
                await db.execute(
                    select(IntelligenceExecutionRecord)
                    .where(IntelligenceExecutionRecord.cohort_key == cohort_key)
                    .order_by(desc(IntelligenceExecutionRecord.created_at))
                )
            ).scalars().all()
            b32_latest_by_fid: Dict[str, str] = {}
            for br32 in b32_rows:
                fid_k = str(br32.fortisiem_incident_id or "")
                if not fid_k or fid_k in b32_latest_by_fid:
                    continue
                b32_latest_by_fid[fid_k] = str(br32.execution_status or "FAILED")
            if b32_latest_by_fid:
                statuses.update(b32_latest_by_fid)
        except Exception:
            pass
        return statuses

    @classmethod
    async def get_cohort_queue(
        cls,
        db: AsyncSession,
        cohort_key: str,
        current_user: Any,
        priority_only: Optional[bool] = None,
        certification_status: Optional[str] = None,
        vendor: Optional[str] = None,
        customer: Optional[str] = None,
        exposure_risk_only: Optional[bool] = None,
        my_pending_only: bool = False,
        search: Optional[str] = None,
    ) -> GroundTruthQueueResponse:
        cohort = await cls._get_cohort_or_404(db, cohort_key)
        progress = await cls._build_progress_counters(db, cohort, current_user)
        cohort_summary = CohortSummaryResponse(
            id=cohort.id,
            cohort_key=cohort.cohort_key,
            name=cohort.name,
            description=cohort.description,
            version=cohort.version,
            is_frozen=cohort.is_frozen,
            required_reviewers=cohort.required_reviewers,
            excluded_from_learning=cohort.excluded_from_learning,
            progress=progress,
        )

        stmt = (
            select(BenchmarkCohortItem)
            .where(BenchmarkCohortItem.cohort_id == cohort.id)
            .options(
                selectinload(BenchmarkCohortItem.incident).selectinload(Incident.ground_truth),
                selectinload(BenchmarkCohortItem.incident).selectinload(Incident.rule),
            )
            .order_by(BenchmarkCohortItem.priority_rank.asc(), BenchmarkCohortItem.fortisiem_incident_id.asc())
        )
        items = (await db.execute(stmt)).scalars().all()
        items = [it for it in items if _cohort_item_accessible(current_user, it.customer)]

        reviewer_key, user_id, is_admin = _user_identity(current_user)
        user_keys = {k for k in (reviewer_key, user_id) if k}

        inc_ids = [it.incident_db_id for it in items if it.incident_db_id]
        rev_by_inc: Dict[str, List[AnalystVerdictReview]] = {}
        learned_ids: set = set()
        other_cohort_ids: set = set()
        bench_status_by_fid: Dict[str, str] = {}
        if inc_ids:
            revs = (
                await db.execute(
                    select(AnalystVerdictReview).where(
                        AnalystVerdictReview.incident_id.in_(inc_ids),
                        AnalystVerdictReview.review_mode == "BENCHMARK_CERTIFICATION",
                    )
                )
            ).scalars().all()
            for r in revs:
                rev_by_inc.setdefault(r.incident_id, []).append(r)
            learned_ids = {
                row[0]
                for row in (
                    await db.execute(
                        select(LearningRecord.incident_id).where(LearningRecord.incident_id.in_(inc_ids))
                    )
                ).all()
            }
            stmt_other = select(BenchmarkCohortItem.incident_db_id).where(
                BenchmarkCohortItem.cohort_id != cohort.id,
                BenchmarkCohortItem.incident_db_id.in_(inc_ids),
            )
            if cohort.cohort_key in _DEV_COHORT_KEYS:
                stmt_other = stmt_other.join(
                    BenchmarkCohort, BenchmarkCohortItem.cohort_id == BenchmarkCohort.id
                ).where(BenchmarkCohort.cohort_key.notin_(tuple(_DEV_COHORT_KEYS)))
            other_cohort_ids = {row[0] for row in (await db.execute(stmt_other)).all()}

        bench_status_by_fid = await cls._load_latest_benchmark_statuses(db, cohort.cohort_key)

        meta_by_fid = {m["fortisiem_incident_id"]: m for m in (FROZEN_AIS_2_6E_ITEMS + AIS_4_1_DEV20_ITEMS)}
        out_items: List[GroundTruthQueueItem] = []

        for it in items:
            inc = it.incident
            m = meta_by_fid.get(it.fortisiem_incident_id, {})
            item_vendor = _resolve_cohort_item_vendor(
                it.rule_id,
                inc.rule if inc else None,
                m,
            )
            exp_status, exp_flag, exp_reason_calc, exp_details = _classify_item_exposure(
                inc=inc,
                in_learning=(it.incident_db_id in learned_ids) if it.incident_db_id else False,
                in_other_cohort=(it.incident_db_id in other_cohort_ids) if it.incident_db_id else False,
                has_unmasked_ai_notes=False,
                has_prompt_capture=False,
            )
            inc_revs = rev_by_inc.get(it.incident_db_id or "", [])
            locked_revs = [r for r in inc_revs if r.is_locked and r.certification_round == 1]
            my_rev = next((r for r in inc_revs if r.reviewer_id in user_keys), None)

            if my_rev and my_rev.is_locked:
                my_status = "LOCKED"
                my_verdict = my_rev.analyst_verdict
            elif my_rev:
                my_status = "DRAFT"
                my_verdict = my_rev.analyst_verdict
            else:
                my_status = "NOT_STARTED"
                my_verdict = None

            # Apply filters
            if priority_only is True and not it.is_priority:
                continue
            if priority_only is False and it.is_priority:
                continue
            review_label = _human_review_status_label(it.certification_status, my_status)
            if certification_status:
                cs_filter = certification_status.strip()
                if cs_filter in ("Pending Review", "In Review", "Certified", "Disputed", "Insufficient Evidence"):
                    if review_label != cs_filter:
                        continue
                elif it.certification_status != cs_filter:
                    continue
            if vendor and item_vendor.lower() != vendor.lower():
                continue
            if customer and (it.customer or "").lower() != customer.lower():
                continue
            if exposure_risk_only is True and not exp_flag:
                continue
            if my_pending_only and my_status == "LOCKED":
                continue
            if search:
                q = search.strip().lower()
                hay = " ".join([
                    it.fortisiem_incident_id or "",
                    it.incident_db_id or "",
                    it.rule_name or "",
                    it.rule_id or "",
                    it.customer or "",
                    item_vendor,
                    inc.title if inc else "",
                    m.get("observed_entity", ""),
                    m.get("target_host", ""),
                ]).lower()
                if q not in hay:
                    continue

            is_cert_done = it.certification_status in ("GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE")
            out_items.append(
                GroundTruthQueueItem(
                    cohort_item_id=it.id,
                    cohort_key=cohort.cohort_key,
                    fortisiem_incident_id=it.fortisiem_incident_id,
                    incident_db_id=it.incident_db_id,
                    rule_id=it.rule_id,
                    rule_name=it.rule_name,
                    vendor=item_vendor,
                    customer=it.customer,
                    title=inc.title if inc else it.rule_name,
                    observed_entity=m.get("observed_entity") or (inc.source_ip if inc else None),
                    target_host=m.get("target_host") or (inc.reporting_device if inc else None),
                    is_priority=it.is_priority,
                    priority_rank=it.priority_rank,
                    eligibility_status=it.eligibility_status,
                    certification_status=it.certification_status,
                    review_status_label=review_label,
                    certified_verdict=it.certified_verdict if is_cert_done else None,
                    locked_reviewers_count=len({r.reviewer_id for r in locked_revs}),
                    my_review_status=my_status,
                    my_review_verdict=my_verdict,
                    exposure_risk_flag=exp_flag,
                    exposure_risk_reason=exp_reason_calc,
                    exposure_status=exp_status,
                    exposure_details=exp_details if is_admin else {},
                    benchmark_status=bench_status_by_fid.get(it.fortisiem_incident_id, "NOT_EXECUTED"),
                    blind_status=(
                        "CERTIFICATION_FINALIZED"
                        if is_cert_done
                        else "BLIND_ENFORCED"
                    ),
                    created_at=it.created_at,
                    updated_at=it.updated_at,
                )
            )

        return GroundTruthQueueResponse(
            cohort=cohort_summary,
            items=out_items,
            total=len(out_items),
        )

    @classmethod
    async def _resolve_cohort_item_and_incident(
        cls,
        db: AsyncSession,
        cohort_key: str,
        incident_identifier: str,
        current_user: Any = None,
    ) -> Tuple[BenchmarkCohort, BenchmarkCohortItem, Optional[Incident]]:
        cohort = await cls._get_cohort_or_404(db, cohort_key)
        item_res = await db.execute(
            select(BenchmarkCohortItem)
            .where(
                BenchmarkCohortItem.cohort_id == cohort.id,
                or_(
                    BenchmarkCohortItem.fortisiem_incident_id == incident_identifier,
                    BenchmarkCohortItem.incident_db_id == incident_identifier,
                    BenchmarkCohortItem.id == incident_identifier,
                ),
            )
            .options(
                selectinload(BenchmarkCohortItem.incident).selectinload(Incident.events),
                selectinload(BenchmarkCohortItem.incident).selectinload(Incident.rule),
                selectinload(BenchmarkCohortItem.incident).selectinload(Incident.ground_truth),
            )
        )
        item = item_res.scalar_one_or_none()
        if not item:
            raise ValueError(
                f"Incident '{incident_identifier}' is not a member of frozen cohort '{cohort_key}'."
            )
        if current_user is not None and not _cohort_item_accessible(current_user, item.customer):
            raise PermissionError(
                f"Tenant isolation boundary violation: access denied for cohort incident '{item.fortisiem_incident_id}'."
            )
        return cohort, item, item.incident

    @classmethod
    def _build_raw_logs(cls, inc: Optional[Incident]) -> List[RawLogEntry]:
        entries: List[RawLogEntry] = []
        if not inc:
            return entries

        if inc.events:
            for idx, ev in enumerate(inc.events, start=1):
                attrs = ev.attributes if isinstance(ev.attributes, dict) else {}
                ts_str = None
                if ev.event_receive_time:
                    from app.utils.datetime_utils import utc_from_timestamp
                    ep = ev.event_receive_time / 1000.0 if ev.event_receive_time > 1e11 else float(ev.event_receive_time)
                    ts_str = utc_from_timestamp(ep).isoformat()
                elif attrs.get("eventTime"):
                    ts_str = str(attrs.get("eventTime"))
                elif ev.created_at:
                    ts_str = ev.created_at.isoformat()
                entries.append(
                    RawLogEntry(
                        index=idx,
                        event_id=ev.event_id,
                        event_type=ev.event_type or inc.event_type,
                        timestamp=ts_str,
                        source_ip=attrs.get("srcIpAddr") or attrs.get("source_ip") or inc.source_ip,
                        destination_ip=attrs.get("destIpAddr") or attrs.get("destination_ip") or attrs.get("destIp"),
                        host=attrs.get("hostName") or attrs.get("compName") or attrs.get("host") or inc.reporting_device,
                        process_name=attrs.get("procName") or attrs.get("processName") or attrs.get("process"),
                        file_name=attrs.get("fileName") or attrs.get("targetFile"),
                        command_line=attrs.get("command") or attrs.get("cmdLine"),
                        raw_log=ev.raw_log or json.dumps(attrs, default=str),
                        parsed_attributes=attrs,
                    )
                )
        elif inc.raw_payload:
            raw_list = inc.raw_payload if isinstance(inc.raw_payload, list) else [inc.raw_payload]
            for idx, r in enumerate(raw_list, start=1):
                if isinstance(r, dict):
                    attrs = r.get("attribute") or r.get("attributes") or r
                    entries.append(
                        RawLogEntry(
                            index=idx,
                            event_id=str(r.get("eventId") or r.get("id") or f"raw-{idx}"),
                            event_type=inc.event_type,
                            source_ip=attrs.get("srcIpAddr") or inc.source_ip,
                            host=attrs.get("hostName") or inc.reporting_device,
                            process_name=attrs.get("procName"),
                            file_name=attrs.get("fileName"),
                            command_line=attrs.get("command"),
                            raw_log=str(attrs.get("rawMessage") or json.dumps(r, default=str)),
                            parsed_attributes=attrs if isinstance(attrs, dict) else {},
                        )
                    )
                else:
                    entries.append(RawLogEntry(index=idx, raw_log=str(r), event_type=inc.event_type))
        return entries

    @classmethod
    def _review_to_summary(cls, rev: AnalystVerdictReview) -> ReviewerSubmissionSummary:
        return ReviewerSubmissionSummary(
            review_id=rev.id,
            reviewer_id=rev.reviewer_id,
            analyst_verdict=rev.analyst_verdict,
            detection_correctness=rev.detection_correctness,
            authorization_context=rev.authorization_context,
            confidence_level=rev.confidence_level,
            evidence_sufficiency_status=rev.evidence_sufficiency_status,
            analyst_notes=rev.analyst_notes,
            evidence_references=list(rev.evidence_references or []),
            additional_evidence_json=list(rev.additional_evidence_json or []),
            attestation_flags=dict(rev.attestation_flags or {}),
            is_locked=bool(rev.is_locked),
            is_draft=bool(rev.is_draft),
            certification_round=int(rev.certification_round or 1),
            certification_version=int(rev.review_version or 1),
            created_at=rev.created_at,
        )

    @classmethod
    async def get_incident_detail(
        cls,
        db: AsyncSession,
        cohort_key: str,
        incident_identifier: str,
        current_user: Any,
    ) -> GroundTruthDetailResponse:
        """
        Returns strictly blind investigation detail for human ground truth certification:
        ONLY original incident telemetry, triggered rule definition, normalized factual evidence,
        additional investigation evidence, and the reviewer's OWN draft/locked review.
        AI predictions, confidence scores, and historical FortiSIEM resolutions are NEVER returned
        during active review.
        """
        cohort, item, inc = await cls._resolve_cohort_item_and_incident(
            db, cohort_key, incident_identifier, current_user=current_user
        )
        reviewer_key, user_id, is_admin = _user_identity(current_user)
        user_keys = {k for k in (reviewer_key, user_id) if k}

        meta = next(
            (m for m in (FROZEN_AIS_2_6E_ITEMS + AIS_4_1_DEV20_ITEMS) if m["fortisiem_incident_id"] == item.fortisiem_incident_id),
            {},
        )

        # Resolve Rule definition
        rule = inc.rule if (inc and inc.rule) else None
        if not rule:
            r_res = await db.execute(
                select(Rule).where(or_(Rule.event_type == item.rule_id, Rule.rule_id == item.rule_id))
            )
            rule = r_res.scalars().first()

        # Policy metadata (version reference ONLY; NEVER prompt feedback/AI labels)
        approved_ver_num = None
        if item.expected_policy_version_id:
            pv_res = await db.execute(
                select(PromptVersion.version_number).where(PromptVersion.id == item.expected_policy_version_id)
            )
            approved_ver_num = pv_res.scalar_one_or_none()

        rule_spec = (
            {
                "rule_id": rule.rule_id,
                "name": rule.name,
                "event_type": rule.event_type,
                "severity": rule.severity,
                "data_source": rule.data_source,
                "detection_tech": rule.detection_tech,
                "evaluation_mode": rule.evaluation_mode,
                "pattern_logic": rule.pattern_logic,
                "remediation": rule.remediation,
                "parsed_metadata": rule.parsed_metadata or {},
                "raw_rule_text": rule.raw_rule_text,
            }
            if rule
            else {}
        )
        cond_summary = (
            (rule.pattern_logic if rule else "")
            or (rule.description if rule else "")
            or (rule.raw_rule_text if rule else "")
            or f"Triggered rule: {item.rule_name} ({item.rule_id})"
        )
        rule_view = RuleDefinitionView(
            rule_id=item.rule_id,
            rule_name=rule.name if rule else item.rule_name,
            category=meta.get("vendor") or (rule.detection_tech if rule else ""),
            severity=(inc.severity if inc else None) or (rule.severity if rule else "MEDIUM"),
            description=(rule.description if rule else "") or f"FortiSIEM Detection Rule {item.rule_id}",
            condition_summary=str(cond_summary),
            rule_definition_sha256=item.rule_definition_sha256 or "",
            approved_policy_version_id=item.expected_policy_version_id,
            approved_policy_version_number=approved_ver_num or 1,
            raw_rule_spec=rule_spec,
        )

        # Raw logs & normalized canonical evidence (strictly zero AI / ground-truth fields!)
        raw_logs = cls._build_raw_logs(inc)
        norm_records: List[Dict[str, Any]] = []
        if inc:
            try:
                norm_res = EvidenceNormalizationService.normalize_incident_evidence(
                    incident=inc, events=list(inc.events or [])
                )
                norm_records = [r.model_dump() for r in norm_res.records]
            except Exception as exc:
                logger.warning(f"Normalization fallback for {item.fortisiem_incident_id}: {exc}")

        # Additional manual investigation evidence (from InvestigationEvidence, filtered to non-AI entries)
        additional_ev: List[Dict[str, Any]] = []
        if inc:
            inv_res = await db.execute(
                select(Investigation)
                .where(Investigation.incident_id == inc.id)
                .options(selectinload(Investigation.evidence_items))
            )
            inv = inv_res.scalars().first()
            if inv:
                for ev in inv.evidence_items:
                    additional_ev.append({
                        "id": ev.id,
                        "evidence_type": ev.evidence_type,
                        "reference_key": ev.reference_key,
                        "evidence_content": ev.evidence_content,
                        "analyst_rationale": ev.analyst_rationale,
                        "created_at": ev.created_at.isoformat() if ev.created_at else None,
                    })

        # Reviews in BENCHMARK_CERTIFICATION mode
        inc_revs: List[AnalystVerdictReview] = []
        if inc:
            rev_res = await db.execute(
                select(AnalystVerdictReview)
                .where(
                    AnalystVerdictReview.incident_id == inc.id,
                    AnalystVerdictReview.review_mode == "BENCHMARK_CERTIFICATION",
                )
                .order_by(AnalystVerdictReview.created_at.asc())
            )
            inc_revs = rev_res.scalars().all()

        locked_revs = [r for r in inc_revs if r.is_locked and r.certification_round == 1]
        adj_rev = next((r for r in inc_revs if r.is_locked and r.certification_round == 2), None)
        my_rev = next((r for r in inc_revs if r.certification_round == 1 and r.reviewer_id in user_keys), None)
        locked_distinct_reviewers = {r.reviewer_id for r in locked_revs}
        other_locked = [r for r in locked_revs if r.reviewer_id not in user_keys]

        is_cert_done = item.certification_status in ("GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE")
        is_conflict = item.certification_status == "CONFLICT_PENDING_ADJUDICATION"

        # Independent third-reviewer adjudication allowed ONLY for SOC_Manager / Admin / SuperAdmin
        # who did NOT submit either of the conflicting Round-1 reviews.
        can_adjudicate = bool(is_conflict and is_admin and not (user_keys & locked_distinct_reviewers))
        adjudication_blocked_reason: Optional[str] = None
        if is_conflict:
            if not is_admin:
                adjudication_blocked_reason = (
                    "Independent conflict adjudication requires SOC_Manager or Administrator authority."
                )
            elif user_keys & locked_distinct_reviewers:
                adjudication_blocked_reason = (
                    "You participated as one of the conflicting reviewers; "
                    "an independent third SOC Manager or Administrator must adjudicate."
                )

        can_submit_lock = True
        lock_blocked_reason = None
        can_unlock_my_review = False
        unlock_blocked_reason = None
        if my_rev and my_rev.is_locked:
            can_submit_lock = False
            lock_blocked_reason = (
                "You have already locked an independent review for this incident. "
                "Self-approval for Dual-Reviewer GT-3 requires a second distinct reviewer."
            )
            is_finalized_or_conflict = item.certification_status in (
                "GT3_CERTIFIED",
                "CERTIFIED_INCONCLUSIVE",
                "CONFLICT_PENDING_ADJUDICATION",
            )
            if is_finalized_or_conflict and not is_admin:
                can_unlock_my_review = False
                unlock_blocked_reason = (
                    "This incident has reached dual-reviewer conflict or GT-3 certification; "
                    "an Administrator must unlock your review."
                )
            else:
                can_unlock_my_review = True
        elif len(locked_distinct_reviewers) >= 2 and not (my_rev and my_rev.is_locked):
            can_submit_lock = False
            if is_conflict and can_adjudicate:
                lock_blocked_reason = (
                    "Dual-reviewer conflict pending independent third-reviewer adjudication — "
                    "submit your independent assessment in the Conflict Adjudication panel."
                )
            elif is_conflict and adjudication_blocked_reason:
                lock_blocked_reason = adjudication_blocked_reason
            else:
                lock_blocked_reason = "Dual-reviewer quorum already locked for this incident."

        # Blind adjudication: hide prior reviewer verdicts, rationales, and sibling revisions
        # until certification / adjudication is finalized (`is_cert_done`).
        conflict_reviews: List[ReviewerSubmissionSummary] = []
        adjudication_result: Optional[ReviewerSubmissionSummary] = None
        if is_cert_done:
            conflict_reviews = [cls._review_to_summary(r) for r in locked_revs]
            if adj_rev is not None:
                adjudication_result = cls._review_to_summary(adj_rev)

        certified_result = None
        if is_cert_done:
            certified_result = {
                "certification_status": item.certification_status,
                "certified_verdict": item.certified_verdict,
                "certified_at": item.updated_at.isoformat() if item.updated_at else None,
                "distinct_reviewers": len(locked_distinct_reviewers),
                "adjudicated_by": adj_rev.reviewer_id if adj_rev else None,
                "post_certification_comparison_unlocked": True,
            }

        # Revision audit history (strict blind isolation: never leak sibling reviewer verdicts before GT-3 completion)
        visible_revs_for_history = (
            inc_revs if is_cert_done else ([my_rev] if my_rev else [])
        )
        rev_ids = [r.id for r in visible_revs_for_history]
        revisions: List[Dict[str, Any]] = []
        if rev_ids:
            revs_hist = (
                await db.execute(
                    select(BenchmarkReviewRevision)
                    .where(BenchmarkReviewRevision.review_id.in_(rev_ids))
                    .order_by(desc(BenchmarkReviewRevision.created_at))
                )
            ).scalars().all()
            revisions = [
                {
                    "id": h.id,
                    "review_id": h.review_id,
                    "previous_verdict": h.previous_verdict,
                    "new_verdict": h.new_verdict,
                    "revised_by_user_id": h.revised_by_user_id,
                    "revision_reason": h.revision_reason,
                    "created_at": h.created_at.isoformat() if h.created_at else None,
                }
                for h in revs_hist
            ]

        in_learning = False
        in_other_cohort = False
        if inc:
            in_learning = (
                await db.execute(
                    select(LearningRecord.id).where(LearningRecord.incident_id == inc.id).limit(1)
                )
            ).scalar_one_or_none() is not None
            stmt_in_other = (
                select(BenchmarkCohortItem.id)
                .where(
                    BenchmarkCohortItem.cohort_id != cohort.id,
                    BenchmarkCohortItem.incident_db_id == inc.id,
                )
            )
            if cohort.cohort_key in _DEV_COHORT_KEYS:
                stmt_in_other = stmt_in_other.join(
                    BenchmarkCohort, BenchmarkCohortItem.cohort_id == BenchmarkCohort.id
                ).where(BenchmarkCohort.cohort_key.notin_(tuple(_DEV_COHORT_KEYS)))
            in_other_cohort = (await db.execute(stmt_in_other.limit(1))).scalar_one_or_none() is not None

        exp_status, exp_flag, exp_reason_calc, exp_details = _classify_item_exposure(
            inc=inc,
            in_learning=in_learning,
            in_other_cohort=in_other_cohort,
            has_unmasked_ai_notes=False,
            has_prompt_capture=False,
        )

        my_rev_status = "LOCKED" if (my_rev and my_rev.is_locked) else ("DRAFT" if my_rev else "NOT_STARTED")
        q_item = GroundTruthQueueItem(
            cohort_item_id=item.id,
            cohort_key=cohort.cohort_key,
            fortisiem_incident_id=item.fortisiem_incident_id,
            incident_db_id=item.incident_db_id,
            rule_id=item.rule_id,
            rule_name=item.rule_name,
            vendor=_resolve_cohort_item_vendor(item.rule_id, rule, meta),
            customer=item.customer,
            title=inc.title if inc else item.rule_name,
            observed_entity=meta.get("observed_entity") or (inc.source_ip if inc else None),
            target_host=meta.get("target_host") or (inc.reporting_device if inc else None),
            is_priority=item.is_priority,
            priority_rank=item.priority_rank,
            eligibility_status=item.eligibility_status,
            certification_status=item.certification_status,
            review_status_label=_human_review_status_label(item.certification_status, my_rev_status),
            certified_verdict=item.certified_verdict if is_cert_done else None,
            locked_reviewers_count=len(locked_distinct_reviewers),
            my_review_status=my_rev_status,
            my_review_verdict=my_rev.analyst_verdict if my_rev else None,
            exposure_risk_flag=exp_flag,
            exposure_risk_reason=exp_reason_calc,
            exposure_status=exp_status,
            exposure_details=exp_details if is_admin else {},
            blind_status="CERTIFICATION_FINALIZED" if is_cert_done else "BLIND_ENFORCED",
            created_at=item.created_at,
            updated_at=item.updated_at,
        )

        # Load non-leaky deterministic evaluation, dependency memberships, and verified org context
        unresolved_deps: List[str] = []
        resolved_deps: List[str] = []
        dep_membership_results: List[Dict[str, Any]] = []
        det_eval_payload: Dict[str, Any] = {}
        org_context_items: List[Dict[str, Any]] = []
        verified_org_context_summary: Dict[str, Any] = {
            "tenant": str(item.customer or "DEFAULT"),
            "context_status": "UNKNOWN",
            "authorizes_activity": False,
            "matched_records": [],
            "summary": "No verified incident-relevant organizational context matched; status is UNKNOWN.",
        }
        hist_ver_status: Optional[str] = None
        try:
            from datetime import datetime as _dt, timezone as _tz
            from app.services.deterministic_evidence_engine import (
                DeterministicEvidenceNormalizer,
                DeterministicMathEngine,
                EvidenceCompletenessEngine,
            )
            from app.services.deterministic_rule_engine import (
                DeterministicRuleEngine,
                classify_dependency_identifier,
                extract_rule_dependencies,
            )
            from app.services.intelligence_package_builder import IntelligencePackageBuilder
            from app.services.organizational_context_service import OrganizationalContextService
            from app.services.rule_intelligence_engine import ARCHETYPE_ORG_CONTEXT_MAP, RuleIntelligenceEngine
            from app.services.universal_prompt_engine import UniversalPromptEngine

            fsi_deps, hist_ver_status, fsi_rule_prov = await IntelligencePackageBuilder.load_fsi_rule_context(
                db, inc, rule
            )
            dep_meta_map = (fsi_rule_prov or {}).get("dependency_metadata") or {}
            rule_text_for_eval = str(
                (rule.pattern_logic if rule else "")
                or (rule.raw_rule_text if rule else "")
                or ""
            )
            referenced_deps = [d["identifier"] for d in extract_rule_dependencies(rule_text_for_eval)]
            for dep_id in referenced_deps:
                dm = dep_meta_map.get(dep_id) or {}
                if dep_id in fsi_deps and fsi_deps.get(dep_id) is not None:
                    resolved_deps.append(dep_id)
                    members_list = list(fsi_deps.get(dep_id) or [])
                    dep_membership_results.append({
                        "dependency_identifier": dep_id,
                        "dependency_type": dm.get("dependency_type") or classify_dependency_identifier(dep_id),
                        "verification_status": dm.get("verification_status") or ("VERIFIED_EMPTY" if len(members_list) == 0 else "VERIFIED_COMPLETE"),
                        "resolved_member_count": len(members_list),
                        "app_package_count": len(dm.get("app_packages") or []) if isinstance(dm.get("app_packages"), list) else None,
                        "sample_members": members_list[:12],
                    })
                else:
                    unresolved_deps.append(dep_id)
                    dep_membership_results.append({
                        "dependency_identifier": dep_id,
                        "dependency_type": classify_dependency_identifier(dep_id),
                        "verification_status": "UNRESOLVED",
                        "resolved_member_count": 0,
                        "sample_members": [],
                    })

            if inc:
                raw_ev_dicts: List[Dict[str, Any]] = []
                if inc.events:
                    for ev in inc.events:
                        attrs = dict(ev.attributes or {}) if isinstance(ev.attributes, dict) else {}
                        raw_ev_dicts.append({
                            **attrs,
                            "eventId": ev.event_id,
                            "eventType": ev.event_type or inc.event_type,
                            "eventReceiveTime": ev.event_receive_time,
                            "rawEventLog": ev.raw_log,
                        })
                elif isinstance(inc.raw_payload, list):
                    raw_ev_dicts = [r for r in inc.raw_payload if isinstance(r, dict)]
                elif isinstance(inc.raw_payload, dict):
                    raw_ev_dicts = list(inc.raw_payload.get("rawEvents") or [inc.raw_payload])

                norm_evs, _, _ = DeterministicEvidenceNormalizer.normalize_events(
                    incident_id=str(item.fortisiem_incident_id),
                    raw_events=raw_ev_dicts,
                )
                _, math_summary = DeterministicMathEngine.compute_event_facts(
                    events=norm_evs,
                    rule_version=str(getattr(rule, "current_version_number", 1) or 1),
                )
                pop_comp = EvidenceCompletenessEngine.assess_completeness(
                    supplied_events=norm_evs,
                    retrieval_metadata=None,
                    incident_metadata={"event_count": getattr(inc, "event_count", None)},
                )
                if rule_text_for_eval.strip():
                    corr_res = DeterministicRuleEngine.execute_rule(
                        rule_id=item.rule_id,
                        rule_version=str(getattr(rule, "current_version_number", 1) or 1),
                        rule_text=rule_text_for_eval,
                        events=norm_evs,
                        population_completeness=pop_comp,
                        contract_approval_status="PROVISIONAL",
                        math_summary=math_summary,
                        resolved_dependencies=fsi_deps,
                        resolved_dependency_metadata=dep_meta_map,
                        historical_version_status=hist_ver_status,
                    )
                    det_summary = corr_res.deterministic_summary or {}
                    dep_pred_evals = det_summary.get("dependency_predicate_evaluations") or []
                    pred_by_dep: Dict[str, str] = {}
                    for dp in dep_pred_evals:
                        agg_s = str(dp.get("aggregate_status") or "UNKNOWN")
                        for ident_s in (dp.get("dependency_identifiers") or [dp.get("dependency_identifier")]):
                            if ident_s:
                                pred_by_dep[str(ident_s)] = agg_s
                    for dm_row in dep_membership_results:
                        dm_row["predicate_status"] = pred_by_dep.get(dm_row["dependency_identifier"], "EVALUATED")

                    det_eval_payload = {
                        "deterministic_status": corr_res.deterministic_status,
                        "rule_semantic_support": corr_res.rule_semantic_support.value,
                        "supplied_event_rule_reproduction": corr_res.supplied_event_rule_reproduction.value,
                        "original_fortisiem_trigger_validity": corr_res.original_fortisiem_trigger_validity.value,
                        "population_completeness": pop_comp.status.value,
                        "supplied_event_count": len(norm_evs),
                        "observed_distinct_sources": corr_res.qualifying_bounds.observed_distinct_source_count,
                        "maximum_possible_qualifying_sources": corr_res.qualifying_bounds.maximum_possible_qualifying_sources,
                        "required_threshold": corr_res.qualifying_bounds.required_threshold,
                        "minimum_threshold_deficit": corr_res.qualifying_bounds.minimum_threshold_deficit,
                        "time_window_seconds": corr_res.time_window_seconds,
                        "unsupported_operators": list(corr_res.unsupported_operators or []),
                        "statistical_evaluation": det_summary.get("statistical_evaluation"),
                        "subpattern_evaluations": det_summary.get("subpattern_evaluations"),
                    }

                # Strictly tenant-isolated, incident-relevant verified org context lookup
                norm_tmp, _, _ = UniversalPromptEngine.prepare_canonical_incident(
                    incident=inc, rule=rule, fortisiem_incident_id=item.fortisiem_incident_id
                )
                dyn_contract, _ = await RuleIntelligenceEngine.get_or_build_contract_for_rule(db, rule) if rule else (None, None)
                allowed_ctx_types = (
                    dyn_contract.approved_organizational_context_types
                    if dyn_contract
                    else ARCHETYPE_ORG_CONTEXT_MAP.get("GENERIC_UNKNOWN", [])
                )
                inc_ts = None
                fs_ep = getattr(inc, "first_seen_epoch", None)
                if isinstance(fs_ep, (int, float)) and fs_ep > 0:
                    sec = fs_ep / 1000.0 if fs_ep > 1e12 else float(fs_ep)
                    inc_ts = _dt.fromtimestamp(sec, tz=_tz.utc).replace(tzinfo=None)
                verified_org_context_summary = await OrganizationalContextService.resolve_relevant_context(
                    db,
                    customer=item.customer or getattr(inc, "customer", None) or "DEFAULT",
                    allowed_context_types=allowed_ctx_types,
                    observed_entities=UniversalPromptEngine.extract_observed_entities(norm_tmp, rule),
                    incident_timestamp=inc_ts,
                )
                org_context_items = list(verified_org_context_summary.get("matched_records") or [])
        except Exception as exc:
            logger.debug(f"Blind review deterministic/context enrichment skipped: {exc}")

        missing_ev_notes: List[str] = []
        unresolved_questions: List[str] = []
        if len(raw_logs) == 0:
            missing_ev_notes.append("No raw log events stored")
            unresolved_questions.append("Are triggering raw events available in FortiSIEM for this incident window?")
        if unresolved_deps:
            missing_ev_notes.append(f"{len(unresolved_deps)} unresolved FortiSIEM dependency groups")
            unresolved_questions.append(f"What are the authoritative memberships for unresolved Group@ references: {', '.join(unresolved_deps[:4])}?")
        if not org_context_items:
            missing_ev_notes.append("No verified incident-relevant organizational context records for tenant")
            unresolved_questions.append("Is the observed source/destination asset, scanner, DNS server, change ticket, or external transfer authorized in tenant organizational context?")
        if not rule or getattr(rule, "source_type", None) != "AUTHORITATIVE_XML":
            missing_ev_notes.append("Rule lacks AUTHORITATIVE_XML provenance")
        if hist_ver_status == "HISTORICAL_RULE_VERSION_UNVERIFIED":
            missing_ev_notes.append("Historical rule version effective timestamp unverified")
            unresolved_questions.append("Was the imported FortiSIEM XML rule definition active without modification at incident trigger time?")
        if det_eval_payload.get("population_completeness") in ("UNKNOWN", "INCOMPLETE"):
            missing_ev_notes.append(f"Triggering event population completeness is {det_eval_payload.get('population_completeness')}")
            if det_eval_payload.get("minimum_threshold_deficit"):
                unresolved_questions.append(
                    f"Supplied events ({det_eval_payload.get('supplied_event_count')}) are below rule threshold ({det_eval_payload.get('required_threshold')}); did FortiSIEM truncate triggeringEvents?"
                )
        stat_eval = det_eval_payload.get("statistical_evaluation")
        if isinstance(stat_eval, dict) and stat_eval.get("missing_baseline_ids"):
            missing_ev_notes.append(f"Missing FortiSIEM historical baseline profiles: {', '.join(stat_eval['missing_baseline_ids'])}")
            unresolved_questions.append(f"What were the FortiSIEM historical baseline AVG/STDDEV values for {', '.join(stat_eval['missing_baseline_ids'])}?")

        incident_overview = {
            "fortisiem_incident_id": item.fortisiem_incident_id,
            "incident_db_id": inc.id if inc else None,
            "customer": item.customer,
            "title": inc.title if inc else item.rule_name,
            "description": inc.description if inc else "",
            "severity": inc.severity if inc else "MEDIUM",
            "category": (inc.category if inc else None) or meta.get("vendor") or "",
            "event_type": item.rule_id,
            "reporting_device": inc.reporting_device if inc else meta.get("target_host"),
            "source_ip": inc.source_ip if inc else None,
            "observed_entity": meta.get("observed_entity"),
            "target_host": meta.get("target_host"),
            "created_at_utc": inc.created_at.isoformat() if (inc and inc.created_at) else None,
            "event_count": len(raw_logs),
            "review_status_label": q_item.review_status_label,
            "rule_version_basis": hist_ver_status or "CURRENT_RULE_REPLAY",
            "rule_source_type": getattr(rule, "source_type", None) or "NON_XML_METADATA",
            "deterministic_evaluation": det_eval_payload,
            "dependency_membership_results": dep_membership_results,
            "unresolved_dependencies": sorted(set(unresolved_deps)),
            "resolved_dependencies": sorted(set(resolved_deps)),
            "organizational_context_records_count": len(org_context_items),
            "organizational_context_records": org_context_items,
            "verified_organizational_context": verified_org_context_summary,
            "missing_evidence_summary": missing_ev_notes,
            "unresolved_questions": unresolved_questions,
        }

        return GroundTruthDetailResponse(
            cohort_item=q_item,
            incident_overview=incident_overview,
            rule_definition=rule_view,
            raw_logs=raw_logs,
            normalized_evidence=norm_records,
            additional_evidence=additional_ev,
            raw_evidence_sha256=item.raw_evidence_sha256 or "",
            canonical_evidence_sha256=item.canonical_evidence_sha256 or "",
            blind_review_guarantees={
                "ai_verdict_hidden": True,
                "ai_confidence_hidden": True,
                "historical_fortisiem_label_hidden": True,
                "sibling_reviewer_verdict_hidden": not is_cert_done,
                "prior_conflict_verdicts_hidden": not is_cert_done,
                "excluded_from_learning_and_rag": True,
            },
            my_review=cls._review_to_summary(my_rev) if my_rev else None,
            locked_reviewers_count=len(locked_distinct_reviewers),
            other_reviewer_submitted=len(other_locked) > 0,
            can_submit_lock=can_submit_lock,
            lock_blocked_reason=lock_blocked_reason,
            can_unlock_my_review=can_unlock_my_review,
            unlock_blocked_reason=unlock_blocked_reason,
            can_adjudicate=can_adjudicate,
            adjudication_blocked_reason=adjudication_blocked_reason,
            conflict_reviews=conflict_reviews,
            adjudication_result=adjudication_result,
            certified_result=certified_result,
            revisions=revisions,
        )

    @classmethod
    async def attach_additional_evidence(
        cls,
        db: AsyncSession,
        cohort_key: str,
        incident_identifier: str,
        req: AdditionalEvidenceInput,
        current_user: Any,
    ) -> Dict[str, Any]:
        cohort, item, inc = await cls._resolve_cohort_item_and_incident(
            db, cohort_key, incident_identifier, current_user=current_user
        )
        if not inc:
            raise ValueError("Incident telemetry record must be present before attaching evidence.")

        inv_res = await db.execute(select(Investigation).where(Investigation.incident_id == inc.id))
        inv = inv_res.scalars().first()
        if not inv:
            inv = Investigation(incident_id=inc.id, status="IN_PROGRESS")
            db.add(inv)
            await db.flush()

        ev = InvestigationEvidence(
            investigation_id=inv.id,
            evidence_type=req.evidence_type.upper().strip(),
            reference_key=req.reference_key.strip(),
            evidence_content=req.evidence_content.strip(),
            analyst_rationale=req.analyst_rationale.strip(),
        )
        db.add(ev)
        await db.commit()
        await db.refresh(ev)
        return {
            "id": ev.id,
            "evidence_type": ev.evidence_type,
            "reference_key": ev.reference_key,
            "evidence_content": ev.evidence_content,
            "analyst_rationale": ev.analyst_rationale,
            "created_at": ev.created_at.isoformat() if ev.created_at else None,
        }

    @staticmethod
    def _recompute_item_and_investigation_state(
        db: AsyncSession,
        item: BenchmarkCohortItem,
        inv: Optional[Investigation],
        all_locked: List[AnalystVerdictReview],
    ) -> Dict[str, AnalystVerdictReview]:
        """Recomputes BenchmarkCohortItem and Investigation status from locked round-1 reviews."""
        distinct_reviewers = {r.reviewer_id: r for r in all_locked}

        if len(distinct_reviewers) == 0:
            item.certification_status = "IN_PROGRESS"
            item.assigned_reviewer_1 = None
            item.assigned_reviewer_2 = None
            item.certified_verdict = None
        elif len(distinct_reviewers) == 1:
            only_rev = next(iter(distinct_reviewers.values()))
            item.certification_status = "GT2_SINGLE_REVIEW"
            item.assigned_reviewer_1 = only_rev.reviewer_id
            item.assigned_reviewer_2 = None
            item.certified_verdict = None
            only_rev.ground_truth_status = "GT2_SINGLE_REVIEW"
            db.add(only_rev)
        else:
            rev_list = list(distinct_reviewers.values())
            item.assigned_reviewer_1 = rev_list[0].reviewer_id
            item.assigned_reviewer_2 = rev_list[1].reviewer_id
            verdicts = {r.analyst_verdict for r in rev_list[:2]}
            if len(verdicts) == 1:
                agreed_v = next(iter(verdicts))
                if agreed_v == "INCONCLUSIVE":
                    item.certification_status = "CERTIFIED_INCONCLUSIVE"
                    item.certified_verdict = "INCONCLUSIVE"
                else:
                    item.certification_status = "GT3_CERTIFIED"
                    item.certified_verdict = agreed_v
                for r in rev_list[:2]:
                    r.ground_truth_status = item.certification_status
                    db.add(r)
            else:
                item.certification_status = "CONFLICT_PENDING_ADJUDICATION"
                item.certified_verdict = None
                for r in rev_list[:2]:
                    r.ground_truth_status = "CONFLICT"
                    db.add(r)

        item.updated_at = utc_now()
        db.add(item)

        if inv:
            if item.certification_status in ("GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE"):
                inv.status = "REVIEWED"
                inv.analyst_verdict = item.certified_verdict
                inv.is_independently_verified = item.certified_verdict in ("TRUE_POSITIVE", "FALSE_POSITIVE")
                inv.is_disputed = False
            elif item.certification_status == "CONFLICT_PENDING_ADJUDICATION":
                inv.status = "IN_PROGRESS"
                inv.analyst_verdict = None
                inv.is_independently_verified = False
                inv.is_disputed = True
            else:
                inv.status = "IN_PROGRESS"
                inv.analyst_verdict = None
                inv.is_independently_verified = False
                inv.is_disputed = False
            db.add(inv)

        return distinct_reviewers

    @classmethod
    async def submit_or_save_review(
        cls,
        db: AsyncSession,
        cohort_key: str,
        incident_identifier: str,
        req: GroundTruthReviewSubmitRequest,
        current_user: Any,
    ) -> Dict[str, Any]:
        """
        Saves a DRAFT or submits & LOCKS an independent blind human ground-truth review.
        Strictly enforces:
        - Attestations and minimum rationale on LOCK
        - Self-approval / duplicate reviewer lock block (409 ValueError)
        - Dual-reviewer agreement -> GT3_CERTIFIED (or CERTIFIED_INCONCLUSIVE)
        - Disagreement -> CONFLICT_PENDING_ADJUDICATION
        - ZERO writes to LearningRecord!
        """
        cohort, item, inc = await cls._resolve_cohort_item_and_incident(
            db, cohort_key, incident_identifier, current_user=current_user
        )
        if not inc:
            raise ValueError("Incident record is not available in database.")

        reviewer_key, user_id, _ = _user_identity(current_user)
        user_keys = {k for k in (reviewer_key, user_id) if k}

        existing_revs = (
            await db.execute(
                select(AnalystVerdictReview).where(
                    AnalystVerdictReview.incident_id == inc.id,
                    AnalystVerdictReview.review_mode == "BENCHMARK_CERTIFICATION",
                    AnalystVerdictReview.certification_round == 1,
                )
            )
        ).scalars().all()

        my_rev = next((r for r in existing_revs if r.reviewer_id in user_keys), None)
        locked_others = [r for r in existing_revs if r.is_locked and r.reviewer_id not in user_keys]

        if my_rev and my_rev.is_locked:
            raise PermissionError(
                "DUPLICATE_OR_LOCKED_REVIEW: Your independent review for this benchmark incident is already locked. "
                "A second distinct reviewer must complete GT-3 dual verification."
            )

        is_lock = req.mode == "LOCK"
        if is_lock:
            if len(locked_others) >= 2:
                raise PermissionError(
                    "CERTIFICATION_QUORUM_REACHED: Two distinct reviewers have already locked reviews for this incident."
                )
            att = req.attestation_flags
            if not (att.evidence_reviewed and att.no_ai_or_historical_influence and att.independent_judgment):
                raise ValueError(
                    "All three blind-review attestations must be confirmed before locking your ground truth verdict."
                )
            if len((req.rationale or "").strip()) < 15:
                raise ValueError(
                    "Please enter an evidence-grounded rationale (at least 15 characters) before locking."
                )

        # Ensure Investigation row exists without injecting AI or GT labels
        inv_res = await db.execute(select(Investigation).where(Investigation.incident_id == inc.id))
        inv = inv_res.scalars().first()
        if not inv:
            inv = Investigation(
                incident_id=inc.id,
                status="IN_PROGRESS",
            )
            db.add(inv)
            await db.flush()

        ev_refs = [x.strip() for x in (req.evidence_references or []) if x and x.strip()]
        add_ev_payload = [e.model_dump() for e in (req.additional_evidence or [])]
        att_dict = req.attestation_flags.model_dump()

        if not my_rev:
            my_rev = AnalystVerdictReview(
                incident_id=inc.id,
                investigation_id=inv.id,
                rule_id=item.rule_id,
                customer=item.customer,
                reviewer_id=reviewer_key,
                analyst_verdict=req.human_verdict,
                analyst_notes=(req.rationale or "").strip(),
                evidence_references=ev_refs,
                blind_mode_active=True,
                revealed_ai_verdict=None,  # Strict blind isolation: do NOT populate pre-cert
                comparison_outcome=None,
                ground_truth_status="DRAFT" if not is_lock else "GT2_SINGLE_REVIEW",
                benchmark_cohort_id=cohort.id,
                certification_round=1,
                review_mode="BENCHMARK_CERTIFICATION",
                detection_correctness=req.detection_correctness,
                authorization_context=req.authorization_context,
                confidence_level=req.confidence_level,
                evidence_sufficiency_status=req.evidence_sufficiency_status,
                evidence_snapshot_hash=item.canonical_evidence_sha256 or item.raw_evidence_sha256,
                rule_snapshot_hash=item.rule_definition_sha256,
                additional_evidence_json=add_ev_payload,
                attestation_flags=att_dict,
                is_locked=is_lock,
                is_draft=not is_lock,
                exposure_risk_flag=item.exposure_risk_flag,
                excluded_from_learning=True,
            )
            db.add(my_rev)
            await db.flush()
        else:
            my_rev.analyst_verdict = req.human_verdict
            my_rev.analyst_notes = (req.rationale or "").strip()
            my_rev.evidence_references = ev_refs
            my_rev.detection_correctness = req.detection_correctness
            my_rev.authorization_context = req.authorization_context
            my_rev.confidence_level = req.confidence_level
            my_rev.evidence_sufficiency_status = req.evidence_sufficiency_status
            my_rev.evidence_snapshot_hash = item.canonical_evidence_sha256 or item.raw_evidence_sha256
            my_rev.rule_snapshot_hash = item.rule_definition_sha256
            my_rev.additional_evidence_json = add_ev_payload
            my_rev.attestation_flags = att_dict
            my_rev.is_locked = is_lock
            my_rev.is_draft = not is_lock
            my_rev.excluded_from_learning = True
            my_rev.review_version = int(my_rev.review_version or 1) + 1
            if is_lock:
                my_rev.ground_truth_status = "GT2_SINGLE_REVIEW"
            db.add(my_rev)

        # Recompute certification state across all locked reviewers for round 1
        all_locked = list(locked_others) + ([my_rev] if is_lock else [])
        distinct_reviewers = cls._recompute_item_and_investigation_state(
            db, item, inv, all_locked
        )

        # Immutable audit trail
        db.add(
            AuditLog(
                user_id=user_id or reviewer_key,
                username=reviewer_key,
                action="BENCHMARK_GT_REVIEW_LOCKED" if is_lock else "BENCHMARK_GT_DRAFT_SAVED",
                resource_type="BENCHMARK_COHORT_ITEM",
                resource_id=item.fortisiem_incident_id,
                details={
                    "cohort_key": cohort.cohort_key,
                    "certification_status": item.certification_status,
                    "reviewer": reviewer_key,
                    "is_locked": is_lock,
                    "excluded_from_learning": True,
                },
            )
        )

        await db.commit()
        return {
            "success": True,
            "mode": req.mode,
            "review_id": my_rev.id,
            "certification_status": item.certification_status,
            "certified_verdict": (
                item.certified_verdict
                if item.certification_status in ("GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE")
                else None
            ),
            "locked_reviewers_count": len(distinct_reviewers),
            "excluded_from_learning": True,
        }

    @classmethod
    async def unlock_review(
        cls,
        db: AsyncSession,
        cohort_key: str,
        incident_identifier: str,
        req: GroundTruthUnlockRequest,
        current_user: Any,
    ) -> Dict[str, Any]:
        """
        Unlocks a locked blind review back to DRAFT so the reviewer can correct mistakes.
        Option 1 policy:
        - Any reviewer (SOC Analyst or Admin) may unlock their own locked review while
          the incident has not yet reached conflict or GT-3 certification.
        - Administrators may unlock even after conflict or GT-3 certification, and may
          optionally target a specific `review_id`.
        """
        cohort, item, inc = await cls._resolve_cohort_item_and_incident(
            db, cohort_key, incident_identifier, current_user=current_user
        )
        if not inc:
            raise ValueError("Incident record is not available in database.")

        reviewer_key, user_id, is_admin = _user_identity(current_user)
        user_keys = {k for k in (reviewer_key, user_id) if k}

        existing_revs = (
            await db.execute(
                select(AnalystVerdictReview).where(
                    AnalystVerdictReview.incident_id == inc.id,
                    AnalystVerdictReview.review_mode == "BENCHMARK_CERTIFICATION",
                    AnalystVerdictReview.certification_round == 1,
                )
            )
        ).scalars().all()

        if req.review_id:
            target_rev = next((r for r in existing_revs if r.id == req.review_id), None)
            if not target_rev:
                raise ValueError(f"Review '{req.review_id}' not found for this incident.")
            if target_rev.reviewer_id not in user_keys and not is_admin:
                raise PermissionError("Only Administrators may unlock another reviewer's locked review.")
        else:
            target_rev = next((r for r in existing_revs if r.reviewer_id in user_keys), None)
            if not target_rev:
                raise ValueError("No review found for your account on this incident.")

        if not target_rev.is_locked:
            raise ValueError("This review is already unlocked in draft state.")

        prev_cert_status = item.certification_status
        is_finalized_or_conflict = prev_cert_status in (
            "GT3_CERTIFIED",
            "CERTIFIED_INCONCLUSIVE",
            "CONFLICT_PENDING_ADJUDICATION",
        )
        if is_finalized_or_conflict and not is_admin:
            raise PermissionError(
                "UNLOCK_REQUIRES_ADMIN: This incident has already reached dual-reviewer conflict or GT-3 "
                "certification. An Administrator must unlock your review to preserve blind-review integrity."
            )

        reason = (req.reason or "").strip()
        if len(reason) < 5:
            raise ValueError("Please provide an unlock reason of at least 5 characters.")

        # Record immutable revision history for auditability
        revision = BenchmarkReviewRevision(
            review_id=target_rev.id,
            incident_id=target_rev.incident_id,
            previous_verdict=target_rev.analyst_verdict,
            new_verdict="UNLOCKED_TO_DRAFT",
            previous_rationale=target_rev.analyst_notes,
            new_rationale=target_rev.analyst_notes,
            revised_by_user_id=reviewer_key,
            revision_reason=f"[UNLOCKED] {reason}",
        )
        db.add(revision)

        # If unlocking out of an adjudicated state, clear stale adjudication rows and round-2 adjudication reviews
        if prev_cert_status in ("GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE"):
            rev_ids = [r.id for r in existing_revs]
            if rev_ids:
                stale_adjs = (
                    await db.execute(
                        select(AnalystReviewAdjudication).where(
                            AnalystReviewAdjudication.review_id.in_(rev_ids)
                        )
                    )
                ).scalars().all()
                for adj in stale_adjs:
                    await db.delete(adj)
            stale_r2 = (
                await db.execute(
                    select(AnalystVerdictReview).where(
                        AnalystVerdictReview.incident_id == inc.id,
                        AnalystVerdictReview.review_mode == "BENCHMARK_CERTIFICATION",
                        AnalystVerdictReview.certification_round == 2,
                    )
                )
            ).scalars().all()
            for r2 in stale_r2:
                await db.delete(r2)

        # Revert target review to editable DRAFT
        target_rev.is_locked = False
        target_rev.is_draft = True
        target_rev.ground_truth_status = "DRAFT"
        target_rev.correction_reason = reason[:64]
        target_rev.review_version = int(target_rev.review_version or 1) + 1
        db.add(target_rev)

        inv_res = await db.execute(select(Investigation).where(Investigation.incident_id == inc.id))
        inv = inv_res.scalars().first()

        remaining_locked = [r for r in existing_revs if r.is_locked and r.id != target_rev.id]
        distinct_reviewers = cls._recompute_item_and_investigation_state(
            db, item, inv, remaining_locked
        )
        item.certification_version = int(item.certification_version or 1) + 1
        db.add(item)

        db.add(
            AuditLog(
                user_id=user_id or reviewer_key,
                username=reviewer_key,
                action="BENCHMARK_GT_REVIEW_UNLOCKED",
                resource_type="BENCHMARK_COHORT_ITEM",
                resource_id=item.fortisiem_incident_id,
                details={
                    "cohort_key": cohort.cohort_key,
                    "review_id": target_rev.id,
                    "reviewer": target_rev.reviewer_id,
                    "unlocked_by": reviewer_key,
                    "previous_certification_status": prev_cert_status,
                    "new_certification_status": item.certification_status,
                    "reason": reason,
                    "excluded_from_learning": True,
                },
            )
        )

        await db.commit()
        return {
            "success": True,
            "review_id": target_rev.id,
            "is_locked": False,
            "is_draft": True,
            "certification_status": item.certification_status,
            "locked_reviewers_count": len(distinct_reviewers),
            "revision_id": revision.id,
            "excluded_from_learning": True,
        }

    @classmethod
    async def adjudicate_conflict(
        cls,
        db: AsyncSession,
        cohort_key: str,
        incident_identifier: str,
        req: GroundTruthAdjudicateRequest,
        current_user: Any,
    ) -> Dict[str, Any]:
        cohort, item, inc = await cls._resolve_cohort_item_and_incident(
            db, cohort_key, incident_identifier, current_user=current_user
        )
        if not inc:
            raise ValueError("Incident record not found.")

        reviewer_key, user_id, is_admin = _user_identity(current_user)
        if not is_admin:
            raise PermissionError("Only SOC Managers / Administrators may adjudicate dual-reviewer conflicts.")

        if item.certification_status != "CONFLICT_PENDING_ADJUDICATION":
            raise ValueError(
                f"Conflict adjudication requires status CONFLICT_PENDING_ADJUDICATION (current: {item.certification_status})."
            )

        revs = (
            await db.execute(
                select(AnalystVerdictReview).where(
                    AnalystVerdictReview.incident_id == inc.id,
                    AnalystVerdictReview.review_mode == "BENCHMARK_CERTIFICATION",
                    AnalystVerdictReview.certification_round == 1,
                    AnalystVerdictReview.is_locked.is_(True),
                )
            )
        ).scalars().all()
        prior_reviewers = {r.reviewer_id for r in revs}
        if len(prior_reviewers) < 2:
            raise ValueError("Dual-reviewer quorum of two locked reviews is required before conflict adjudication.")

        if {reviewer_key, user_id} & prior_reviewers:
            raise PermissionError(
                "INDEPENDENT_ADJUDICATION_REQUIRED: A reviewer cannot adjudicate their own conflicting review."
            )

        if req.final_verdict in ("TRUE_POSITIVE", "FALSE_POSITIVE") and req.evidence_sufficiency_status == "INSUFFICIENT":
            raise ValueError(
                "INSUFFICIENT_EVIDENCE_FOR_BINARY_CERTIFICATION: Definitive TRUE_POSITIVE or FALSE_POSITIVE "
                "certification cannot be issued when evidence_sufficiency_status is INSUFFICIENT; use INCONCLUSIVE."
            )

        rationale_clean = req.rationale.strip()
        if len(rationale_clean) < 15:
            raise ValueError("Adjudication rationale must be at least 15 characters.")
        ev_refs = [x.strip() for x in (req.evidence_references or []) if x and x.strip()]

        inv_res = await db.execute(select(Investigation).where(Investigation.incident_id == inc.id))
        inv = inv_res.scalars().first()
        if not inv:
            inv = Investigation(incident_id=inc.id, status="REVIEWED")
            db.add(inv)
            await db.flush()

        new_cert_status = "CERTIFIED_INCONCLUSIVE" if req.final_verdict == "INCONCLUSIVE" else "GT3_CERTIFIED"

        primary_rev = revs[0]
        adjudication = AnalystReviewAdjudication(
            review_id=primary_rev.id,
            incident_id=inc.id,
            adjudicator_user_id=reviewer_key,
            final_verdict=req.final_verdict,
            adjudication_rationale=rationale_clean,
            original_dispute_reason="Dual-reviewer disagreement during GT-3 benchmark certification",
        )
        db.add(adjudication)

        existing_r2 = (
            await db.execute(
                select(AnalystVerdictReview).where(
                    AnalystVerdictReview.incident_id == inc.id,
                    AnalystVerdictReview.review_mode == "BENCHMARK_CERTIFICATION",
                    AnalystVerdictReview.certification_round == 2,
                    AnalystVerdictReview.reviewer_id == reviewer_key,
                )
            )
        ).scalar_one_or_none()
        if existing_r2 is None:
            adj_review = AnalystVerdictReview(
                incident_id=inc.id,
                investigation_id=inv.id,
                rule_id=item.rule_id,
                customer=item.customer,
                reviewer_id=reviewer_key,
                analyst_verdict=req.final_verdict,
                analyst_notes=rationale_clean,
                evidence_references=ev_refs,
                blind_mode_active=True,
                ground_truth_status=new_cert_status,
                benchmark_cohort_id=cohort.cohort_key,
                certification_round=2,
                review_mode="BENCHMARK_CERTIFICATION",
                detection_correctness=req.detection_correctness,
                authorization_context=req.authorization_context,
                confidence_level=req.confidence_level,
                evidence_sufficiency_status=req.evidence_sufficiency_status,
                evidence_snapshot_hash=item.canonical_evidence_sha256 or item.raw_evidence_sha256,
                rule_snapshot_hash=item.rule_definition_sha256,
                attestation_flags={
                    "evidence_reviewed": True,
                    "no_ai_or_historical_influence": True,
                    "independent_judgment": True,
                    "blind_adjudication": True,
                },
                is_locked=True,
                is_draft=False,
                exposure_risk_flag=item.exposure_risk_flag,
                excluded_from_learning=True,
            )
            db.add(adj_review)

        item.certification_status = new_cert_status
        item.certified_verdict = req.final_verdict
        item.certification_version = int(item.certification_version or 1) + 1
        item.updated_at = utc_now()
        db.add(item)

        inv.status = "REVIEWED"
        inv.analyst_verdict = req.final_verdict
        inv.verdict_reason = rationale_clean
        inv.is_disputed = False
        inv.is_independently_verified = req.final_verdict in ("TRUE_POSITIVE", "FALSE_POSITIVE")
        db.add(inv)

        db.add(
            AuditLog(
                user_id=user_id or reviewer_key,
                username=reviewer_key,
                action="BENCHMARK_GT_CONFLICT_ADJUDICATED",
                resource_type="BENCHMARK_COHORT_ITEM",
                resource_id=item.fortisiem_incident_id,
                details={
                    "cohort_key": cohort.cohort_key,
                    "final_verdict": req.final_verdict,
                    "detection_correctness": req.detection_correctness,
                    "authorization_context": req.authorization_context,
                    "confidence_level": req.confidence_level,
                    "evidence_sufficiency_status": req.evidence_sufficiency_status,
                    "evidence_references": ev_refs,
                    "prior_reviewers": sorted(prior_reviewers),
                    "certification_status": new_cert_status,
                    "excluded_from_learning": True,
                },
            )
        )
        await db.commit()
        return {
            "success": True,
            "adjudication_id": adjudication.id,
            "certification_status": new_cert_status,
            "certified_verdict": req.final_verdict,
            "adjudicator_id": reviewer_key,
            "prior_reviewers_preserved": len(revs),
            "excluded_from_learning": True,
        }

    @classmethod
    async def reopen_and_revise_review(
        cls,
        db: AsyncSession,
        cohort_key: str,
        req: GroundTruthReopenRequest,
        current_user: Any,
    ) -> Dict[str, Any]:
        cohort = await cls._get_cohort_or_404(db, cohort_key)
        reviewer_key, user_id, is_admin = _user_identity(current_user)
        if not is_admin:
            raise PermissionError("Only Administrators may reopen locked certification reviews.")

        rev = (
            await db.execute(
                select(AnalystVerdictReview).where(AnalystVerdictReview.id == req.review_id)
            )
        ).scalar_one_or_none()
        if not rev:
            raise ValueError(f"Review '{req.review_id}' not found.")

        prev_suf = rev.evidence_sufficiency_status
        new_suf = req.new_evidence_sufficiency_status or prev_suf
        suf_note = f" [sufficiency: {prev_suf} -> {new_suf}]" if new_suf != prev_suf else ""

        revision = BenchmarkReviewRevision(
            review_id=rev.id,
            incident_id=rev.incident_id,
            previous_verdict=rev.analyst_verdict,
            new_verdict=req.new_verdict,
            previous_rationale=rev.analyst_notes,
            new_rationale=req.new_rationale.strip(),
            revised_by_user_id=reviewer_key,
            revision_reason=f"{req.revision_reason.strip()}{suf_note}",
        )
        db.add(revision)

        rev.analyst_verdict = req.new_verdict
        rev.analyst_notes = req.new_rationale.strip()
        rev.evidence_sufficiency_status = new_suf
        rev.review_version = int(rev.review_version or 1) + 1
        db.add(rev)

        # Recompute cohort item state
        item = (
            await db.execute(
                select(BenchmarkCohortItem).where(
                    BenchmarkCohortItem.cohort_id == cohort.id,
                    BenchmarkCohortItem.incident_db_id == rev.incident_id,
                )
            )
        ).scalar_one_or_none()
        if item:
            locked_revs = (
                await db.execute(
                    select(AnalystVerdictReview).where(
                        AnalystVerdictReview.incident_id == rev.incident_id,
                        AnalystVerdictReview.review_mode == "BENCHMARK_CERTIFICATION",
                        AnalystVerdictReview.is_locked.is_(True),
                    )
                )
            ).scalars().all()
            if len(locked_revs) >= 2:
                vs = {r.analyst_verdict for r in locked_revs[:2]}
                if len(vs) == 1:
                    v_only = next(iter(vs))
                    item.certification_status = "CERTIFIED_INCONCLUSIVE" if v_only == "INCONCLUSIVE" else "GT3_CERTIFIED"
                    item.certified_verdict = v_only
                else:
                    item.certification_status = "CONFLICT_PENDING_ADJUDICATION"
                    item.certified_verdict = None
            elif len(locked_revs) == 1:
                item.certification_status = "GT2_SINGLE_REVIEW"
                item.certified_verdict = None
            item.certification_version = int(item.certification_version or 1) + 1
            item.updated_at = utc_now()
            db.add(item)

        db.add(
            AuditLog(
                user_id=user_id or reviewer_key,
                username=reviewer_key,
                action="BENCHMARK_GT_REVIEW_REVISED",
                resource_type="ANALYST_VERDICT_REVIEW",
                resource_id=rev.id,
                details={
                    "previous_verdict": revision.previous_verdict,
                    "new_verdict": req.new_verdict,
                    "revision_reason": req.revision_reason,
                },
            )
        )
        await db.commit()
        return {
            "success": True,
            "revision_id": revision.id,
            "review_id": rev.id,
            "certification_status": item.certification_status if item else None,
        }

    @classmethod
    async def get_post_certification_comparison(
        cls,
        db: AsyncSession,
        cohort_key: str,
        incident_identifier: str,
        current_user: Any,
    ) -> Dict[str, Any]:
        """
        Strictly post-certification endpoint: returns AI evaluation & historical FortiSIEM
        metadata ONLY after dual-reviewer certification (`GT3_CERTIFIED` or `CERTIFIED_INCONCLUSIVE`)
        is finalized! Fails closed (403) before certification completion.
        """
        _, _, is_admin = _user_identity(current_user)
        cohort, item, inc = await cls._resolve_cohort_item_and_incident(
            db, cohort_key, incident_identifier, current_user=current_user
        )
        if item.certification_status not in ("GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE"):
            raise PermissionError(
                "POST_CERTIFICATION_LOCKED: AI predictions and historical labels remain strictly sealed "
                "until dual-reviewer GT-3 certification is completed."
            )
        if not is_admin:
            raise PermissionError(
                "ADMIN_OR_LEAD_REQUIRED: Post-certification AI comparison is restricted to Administrators and SOC Managers."
            )

        hist_gt = None
        if inc and inc.ground_truth:
            hist_gt = {
                "resolution": inc.ground_truth.resolution,
                "is_ml_generated": inc.ground_truth.is_ml_generated,
                "cleared_user": inc.ground_truth.cleared_user,
                "cleared_reason": inc.ground_truth.cleared_reason,
            }
        return {
            "cohort_key": cohort.cohort_key,
            "fortisiem_incident_id": item.fortisiem_incident_id,
            "certification_status": item.certification_status,
            "certified_human_verdict": item.certified_verdict,
            "stored_ai_verdict": inc.ai_verdict if inc else None,
            "historical_fortisiem_ground_truth": hist_gt,
        }

    @classmethod
    async def get_audit_readiness(
        cls, db: AsyncSession, cohort_key: str, current_user: Any
    ) -> Dict[str, Any]:
        cohort = await cls._get_cohort_or_404(db, cohort_key)
        progress = await cls._build_progress_counters(db, cohort, current_user)
        return {
            "cohort_key": cohort.cohort_key,
            "name": cohort.name,
            "version": cohort.version,
            "is_frozen": cohort.is_frozen,
            "excluded_from_learning": cohort.excluded_from_learning,
            "progress": progress.model_dump(),
        }

    @classmethod
    async def ensure_ais_3_0_holdout_cohort(
        cls,
        db: AsyncSession,
        target_size: int = 100,
        per_rule_cap: int = 12,
    ) -> BenchmarkCohort:
        """
        Prepares `AIS_3_0_INDEPENDENT_HOLDOUT_100` for future AIS 3.0 blind certification.
        Strictly excludes `AIS_2_6E_FROZEN_20` incidents, CrowdStrike/Prisma development rule
        families, LearningRecord/RAG precedents, and prior human-reviewed incidents, while
        deduplicating repeated campaign floods and leaving all items `GT0_UNREVIEWED`.
        """
        await cls.ensure_ais_2_6e_cohort_registered(db, load_from_zip_if_missing=False)

        c_res = await db.execute(
            select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == AIS_3_0_HOLDOUT_COHORT_ID)
        )
        cohort = c_res.scalar_one_or_none()
        if not cohort:
            cohort = BenchmarkCohort(
                cohort_key=AIS_3_0_HOLDOUT_COHORT_ID,
                name=AIS_3_0_HOLDOUT_COHORT_NAME,
                description=(
                    "Unseen multi-rule holdout benchmark cohort prepared in AIS 2.9 across >=5 "
                    "non-development detection families for independent GT-3 human certification."
                ),
                version="3.0",
                is_frozen=True,
                required_reviewers=2,
                excluded_from_learning=True,
            )
            db.add(cohort)
            await db.flush()

        existing_holdout_res = await db.execute(
            select(BenchmarkCohortItem).where(BenchmarkCohortItem.cohort_id == cohort.id)
        )
        existing_holdout = existing_holdout_res.scalars().all()
        if len(existing_holdout) >= target_size:
            return cohort

        existing_fids = {it.fortisiem_incident_id for it in existing_holdout}

        # Collect contamination exclusion sets
        other_items = (
            await db.execute(
                select(BenchmarkCohortItem).where(BenchmarkCohortItem.cohort_id != cohort.id)
            )
        ).scalars().all()
        excluded_fids = {it.fortisiem_incident_id for it in other_items}
        excluded_db_ids = {it.incident_db_id for it in other_items if it.incident_db_id}

        learned_ids = {row[0] for row in (await db.execute(select(LearningRecord.incident_id))).all()}
        reviewed_ids = {row[0] for row in (await db.execute(select(AnalystVerdictReview.incident_id))).all()}
        excluded_db_ids |= learned_ids | reviewed_ids

        # Fetch candidate incidents evenly across ALL non-CS / non-Prisma rules so
        # high-volume rules (e.g. Web Policy Violation) do not starve diverse rule families.
        all_rules = (await db.execute(select(Rule))).scalars().all()
        candidates: List[Incident] = []
        seen_inc_pks = set()
        for r_obj in all_rules:
            r_up = str(r_obj.rule_id or r_obj.event_type or "").upper()
            if "CS_SUSPICIOUS" in r_up or "CROWDSTRIKE" in r_up or "PRISMA" in r_up:
                continue
            r_cands = (
                await db.execute(
                    select(Incident)
                    .where(or_(Incident.rule_id == r_obj.id, Incident.event_type == r_obj.rule_id))
                    .options(selectinload(Incident.events), selectinload(Incident.ground_truth), selectinload(Incident.rule))
                    .order_by(Incident.created_at.desc())
                    .limit(40)
                )
            ).scalars().all()
            for inc in r_cands:
                if inc.id not in seen_inc_pks:
                    seen_inc_pks.add(inc.id)
                    candidates.append(inc)
        # Include any non-CS/Prisma incidents not linked via Rule FK
        if len(candidates) < target_size * 2:
            fallback_res = (
                await db.execute(
                    select(Incident)
                    .options(selectinload(Incident.events), selectinload(Incident.ground_truth), selectinload(Incident.rule))
                    .order_by(Incident.created_at.desc())
                    .limit(400)
                )
            ).scalars().all()
            for inc in fallback_res:
                if inc.id not in seen_inc_pks:
                    seen_inc_pks.add(inc.id)
                    candidates.append(inc)

        by_rule: Dict[str, List[Incident]] = {}
        seen_signatures = set()
        for inc in candidates:
            fid = str(inc.incident_id or "").strip()
            if not fid or fid in excluded_fids or fid in existing_fids or inc.id in excluded_db_ids:
                continue
            r_id = str((inc.rule.rule_id if inc.rule else None) or inc.event_type or "").strip()
            r_upper = r_id.upper()
            # Isolate holdout from development rule families (CrowdStrike / Prisma SASE)
            if "CS_SUSPICIOUS" in r_upper or "CROWDSTRIKE" in r_upper or "PRISMA" in r_upper:
                continue
            if not inc.events and not inc.raw_payload:
                continue
            # Deduplicate repeated campaign floods within same rule + source_ip + normalized title
            sig = (r_upper, str(inc.source_ip or ""), str(inc.title or "").strip().lower()[:80])
            if sig in seen_signatures:
                continue
            seen_signatures.add(sig)
            by_rule.setdefault(r_id or "UNKNOWN_RULE", []).append(inc)

        # Prioritize unexposed (no prior ai_verdict) within each rule bucket
        for r_id, lst in by_rule.items():
            lst.sort(key=lambda x: (0 if not x.ai_verdict else 1, -(len(x.events or [])), str(x.incident_id)))

        selected: List[Incident] = []
        rule_keys = sorted(by_rule.keys(), key=lambda k: len(by_rule[k]), reverse=True)
        per_rule_counts: Dict[str, int] = {k: 0 for k in rule_keys}
        idx_map: Dict[str, int] = {k: 0 for k in rule_keys}

        # Pass 1: Round-robin across distinct rules up to per_rule_cap
        needed = max(0, target_size - len(existing_holdout))
        while len(selected) < needed:
            progressed = False
            for rk in rule_keys:
                if len(selected) >= needed:
                    break
                if per_rule_counts[rk] >= per_rule_cap:
                    continue
                pos = idx_map[rk]
                if pos < len(by_rule[rk]):
                    selected.append(by_rule[rk][pos])
                    idx_map[rk] = pos + 1
                    per_rule_counts[rk] += 1
                    progressed = True
            if not progressed:
                break

        # Pass 2: If fewer than target_size filled under strict cap, fill remaining unique deduplicated candidates
        if len(selected) < needed:
            for rk in rule_keys:
                while len(selected) < needed and idx_map[rk] < len(by_rule[rk]):
                    selected.append(by_rule[rk][idx_map[rk]])
                    idx_map[rk] += 1

        seq_start = len(existing_holdout) + 1
        for offset, inc in enumerate(selected):
            seq = seq_start + offset
            rule_obj = inc.rule
            norm_res = EvidenceNormalizationService.normalize_incident_evidence(
                incident=inc, events=inc.events
            )
            raw_hash = _sha256_canonical(
                [
                    {
                        "event_id": ev.event_id,
                        "event_type": ev.event_type,
                        "raw_log": ev.raw_log,
                        "attributes": ev.attributes,
                    }
                    for ev in (inc.events or [])
                ]
                or inc.raw_payload
                or {"incident_id": inc.incident_id}
            )
            can_hash = _sha256_canonical([r.model_dump() for r in norm_res.records])
            rule_hash = (
                _sha256_canonical(
                    {
                        "rule_id": rule_obj.rule_id,
                        "raw_rule_text": rule_obj.raw_rule_text,
                        "pattern_logic": rule_obj.pattern_logic,
                        "parsed_metadata": rule_obj.parsed_metadata,
                    }
                )
                if rule_obj
                else None
            )
            exposure_reasons: List[str] = []
            if inc.ai_verdict:
                exposure_reasons.append("Prior operational ai_verdict masked during blind review")
            if inc.ground_truth is not None:
                exposure_reasons.append("Historical SIEM ground truth masked during blind review")

            r_id = (rule_obj.rule_id if rule_obj else None) or inc.event_type or "UNKNOWN_RULE"
            item = BenchmarkCohortItem(
                cohort_id=cohort.id,
                incident_db_id=inc.id,
                fortisiem_incident_id=str(inc.incident_id),
                rule_id=r_id,
                rule_name=(rule_obj.name if rule_obj else None) or inc.title or r_id,
                customer=inc.customer or "DEFAULT",
                is_priority=False,
                priority_rank=seq,
                eligibility_status="ELIGIBLE",
                certification_status="GT0_UNREVIEWED",
                raw_evidence_sha256=raw_hash,
                canonical_evidence_sha256=can_hash,
                rule_definition_sha256=rule_hash,
                exposure_risk_flag=bool(exposure_reasons),
                exposure_risk_reason="; ".join(exposure_reasons),
            )
            db.add(item)

        await db.commit()
        await db.refresh(cohort)
        return cohort

    @classmethod
    async def ensure_ais_4_1_dev20_cohort(cls, db: AsyncSession) -> BenchmarkCohort:
        """
        Idempotently registers the frozen 20-incident AIS 4.1 development cohort (`AIS_4_1_DEV20`)
        with `required_reviewers=1` (owner-reviewed development ground truth, strictly isolated from
        protected cohorts `AIS_2_6E_FROZEN_20`, `AIS_3_0_INDEPENDENT_HOLDOUT_100`, and `AIS_3_3_PILOT_COHORT`).
        """
        cohort = (
            await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == AIS_4_1_DEV20_COHORT_ID))
        ).scalar_one_or_none()
        if not cohort:
            cohort = BenchmarkCohort(
                cohort_key=AIS_4_1_DEV20_COHORT_ID,
                name=AIS_4_1_DEV20_COHORT_NAME,
                description=(
                    "AIS 4.1 frozen 20-incident multi-rule development benchmark cohort "
                    "(10 Demo-SOC, 10 GDC_NOC; disjoint from all protected cohorts)."
                ),
                version="4.1",
                is_frozen=True,
                required_reviewers=1,
                excluded_from_learning=True,
            )
            db.add(cohort)
            await db.flush()

        existing_items = {
            it.fortisiem_incident_id: it
            for it in (
                await db.execute(
                    select(BenchmarkCohortItem).where(BenchmarkCohortItem.cohort_id == cohort.id)
                )
            ).scalars().all()
        }

        for meta in AIS_4_1_DEV20_ITEMS:
            fid = meta["fortisiem_incident_id"]
            if fid in existing_items:
                continue

            inc = (
                await db.execute(
                    select(Incident)
                    .where(Incident.incident_id == fid)
                    .options(
                        selectinload(Incident.events),
                        selectinload(Incident.ground_truth),
                        selectinload(Incident.rule),
                    )
                )
            ).scalars().first()

            rule_obj = inc.rule if (inc and inc.rule) else None
            if not rule_obj:
                rule_obj = (
                    await db.execute(
                        select(Rule).where(
                            or_(Rule.event_type == meta["event_type"], Rule.rule_id == meta["event_type"])
                        )
                    )
                ).scalars().first()

            raw_hash = ""
            canon_hash = ""
            rule_hash = ""
            if inc:
                raw_payload_data = [
                    {
                        "event_id": ev.event_id,
                        "event_type": ev.event_type,
                        "raw_log": ev.raw_log,
                        "attributes": ev.attributes,
                    }
                    for ev in (inc.events or [])
                ] or inc.raw_payload or {"incident_id": fid}
                raw_hash = _sha256_canonical(raw_payload_data)
                try:
                    norm = EvidenceNormalizationService.normalize_incident_evidence(
                        incident=inc, events=list(inc.events or [])
                    )
                    canon_hash = _sha256_canonical([r.model_dump() for r in norm.records])
                except Exception:
                    canon_hash = raw_hash
            if rule_obj:
                rule_hash = _sha256_canonical({
                    "rule_id": rule_obj.rule_id,
                    "name": rule_obj.name,
                    "description": rule_obj.description,
                    "severity": rule_obj.severity,
                    "pattern_logic": rule_obj.pattern_logic,
                    "parsed_metadata": rule_obj.parsed_metadata,
                    "raw_rule_text": rule_obj.raw_rule_text,
                })

            exposure_reasons: List[str] = []
            if inc:
                if inc.ai_verdict:
                    exposure_reasons.append("Prior operational ai_verdict masked during blind review")
                if inc.ground_truth and inc.ground_truth.resolution:
                    exposure_reasons.append("Historical SIEM label masked during blind review")

            has_hist_gt = bool(inc and inc.ground_truth and inc.ground_truth.resolution)
            db.add(
                BenchmarkCohortItem(
                    cohort_id=cohort.id,
                    incident_db_id=inc.id if inc else None,
                    fortisiem_incident_id=fid,
                    rule_id=meta["event_type"],
                    rule_name=(rule_obj.name if rule_obj else None) or meta["rule_name"],
                    customer=(inc.customer if inc else meta["customer"]) or meta["customer"],
                    is_priority=False,
                    priority_rank=meta["sequence_order"],
                    raw_evidence_sha256=raw_hash,
                    canonical_evidence_sha256=canon_hash,
                    rule_definition_sha256=rule_hash,
                    eligibility_status="ELIGIBLE" if inc else "PENDING_INGEST",
                    certification_status="GT1_HISTORICAL_ONLY" if has_hist_gt else "GT0_UNREVIEWED",
                    exposure_risk_flag=bool(exposure_reasons),
                    exposure_risk_reason="; ".join(exposure_reasons),
                )
            )

        await db.commit()
        await db.refresh(cohort)
        return cohort

    @classmethod
    async def get_holdout_eligibility_summary(
        cls, db: AsyncSession, current_user: Any
    ) -> Dict[str, Any]:
        """Reports frozen GT-3 readiness + AIS 3.0 holdout eligibility, diversity, and contamination isolation."""
        frozen_cohort = await cls.ensure_ais_2_6e_cohort_registered(db, load_from_zip_if_missing=False)
        holdout_cohort = await cls.ensure_ais_3_0_holdout_cohort(db)

        frozen_prog = await cls._build_progress_counters(db, frozen_cohort, current_user)
        holdout_prog = await cls._build_progress_counters(db, holdout_cohort, current_user)

        frozen_items = (
            await db.execute(select(BenchmarkCohortItem).where(BenchmarkCohortItem.cohort_id == frozen_cohort.id))
        ).scalars().all()
        holdout_items = (
            await db.execute(select(BenchmarkCohortItem).where(BenchmarkCohortItem.cohort_id == holdout_cohort.id))
        ).scalars().all()

        frozen_fids = {i.fortisiem_incident_id for i in frozen_items}
        holdout_fids = {i.fortisiem_incident_id for i in holdout_items}
        rule_counts: Dict[str, int] = {}
        unexposed_count = 0
        for hi in holdout_items:
            rule_counts[hi.rule_id] = rule_counts.get(hi.rule_id, 0) + 1
            if not hi.exposure_risk_flag:
                unexposed_count += 1

        return {
            "frozen_cohort": {
                "cohort_key": frozen_cohort.cohort_key,
                "progress": frozen_prog.model_dump(),
            },
            "holdout_cohort": {
                "cohort_key": holdout_cohort.cohort_key,
                "target_size": 100,
                "actual_count": len(holdout_items),
                "shortfall": max(0, 100 - len(holdout_items)),
                "distinct_rule_families": len(rule_counts),
                "rules_breakdown": rule_counts,
                "zero_overlap_with_frozen": len(frozen_fids & holdout_fids) == 0,
                "overlap_count": len(frozen_fids & holdout_fids),
                "unexposed_count": unexposed_count,
                "progress": holdout_prog.model_dump(),
            },
        }

    @classmethod
    async def get_reconciliation_package(
        cls,
        db: AsyncSession,
        cohort_key: str,
        *,
        incident_ids: Optional[List[str]] = None,
        current_user: Any = None,
        seal_prior_human_labels: bool = True,
    ) -> Dict[str, Any]:
        """
        Generates a strict blind-review reconciliation package (NO LLM verdicts or scores exposed)
        highlighting discrepancies between verdict, analyst notes, evidence-sufficiency metadata,
        and unresolved rule/organizational dependencies. When `seal_prior_human_labels=True`,
        prior uncertified human labels are also sealed in the response to protect independent GT-3 review.
        """
        cohort = await cls._get_cohort_or_404(db, cohort_key)
        items = (
            await db.execute(
                select(BenchmarkCohortItem)
                .where(BenchmarkCohortItem.cohort_id == cohort.id)
                .order_by(BenchmarkCohortItem.priority_rank.asc(), BenchmarkCohortItem.fortisiem_incident_id.asc())
            )
        ).scalars().all()
        target_set = {str(x).strip() for x in (incident_ids or []) if str(x).strip()}
        if target_set:
            items = [it for it in items if str(it.fortisiem_incident_id) in target_set]

        packages: List[Dict[str, Any]] = []
        for it in items:
            detail = await cls.get_incident_detail(db, cohort_key, it.fortisiem_incident_id, current_user)
            my_rev = detail.my_review
            rule_def = detail.rule_definition
            inc_ov = detail.incident_overview if isinstance(detail.incident_overview, dict) else {}
            missing_evs = list(inc_ov.get("missing_evidence_summary") or inc_ov.get("missing_evidence_notes") or [])
            unresolved_deps = list(inc_ov.get("unresolved_dependencies") or [])
            resolved_deps = list(inc_ov.get("resolved_dependencies") or [])
            org_ctx_recs = list(inc_ov.get("organizational_context_records") or [])
            discrepancies: List[str] = []
            if my_rev:
                if my_rev.analyst_verdict == "INCONCLUSIVE" and my_rev.evidence_sufficiency_status == "SUFFICIENT":
                    discrepancies.append("VERDICT_INCONCLUSIVE_WITH_SUFFICIENT_METADATA")
                notes_l = (my_rev.analyst_notes or "").lower()
                if my_rev.analyst_verdict in ("FALSE_POSITIVE", "INCONCLUSIVE") and any(
                    k in notes_l for k in ("confirmation", "validate whether", "could not be established", "recommended")
                ):
                    discrepancies.append("NOTES_REQUEST_EXTERNAL_OR_OWNER_CONFIRMATION")
            rule_cond = rule_def.get("condition_summary") if isinstance(rule_def, dict) else getattr(rule_def, "condition_summary", None)
            rule_desc = rule_def.get("description") if isinstance(rule_def, dict) else getattr(rule_def, "description", None)
            is_cert_done_it = str(it.certification_status or "") in ("GT3_CERTIFIED", "CERTIFIED_INCONCLUSIVE")
            expose_rev = my_rev.model_dump(mode="json") if (my_rev and (not seal_prior_human_labels or is_cert_done_it)) else None
            packages.append({
                "fortisiem_incident_id": it.fortisiem_incident_id,
                "customer": it.customer,
                "rule_id": it.rule_id,
                "rule_name": it.rule_name,
                "raw_events_count": len(detail.raw_logs or []),
                "raw_evidence_sha256": detail.raw_evidence_sha256,
                "rule_condition_summary": rule_cond,
                "rule_description": rule_desc,
                "rule_source_type": inc_ov.get("rule_source_type"),
                "unresolved_dependencies": unresolved_deps,
                "resolved_dependencies": resolved_deps,
                "organizational_context_records": org_ctx_recs,
                "raw_events_preview": [
                    {
                        "index": lg.index,
                        "event_id": lg.event_id,
                        "event_type": lg.event_type,
                        "timestamp": lg.timestamp,
                        "source_ip": lg.source_ip,
                        "destination_ip": lg.destination_ip,
                        "host": lg.host,
                        "raw_log": (lg.raw_log or "")[:400],
                    }
                    for lg in (detail.raw_logs or [])[:5]
                ],
                "blind_review_enforced": True,
                "ai_verdict_hidden": True,
                "prior_human_labels_sealed": bool(seal_prior_human_labels and not is_cert_done_it),
                "current_review": expose_rev,
                "locked_reviewers_count": detail.locked_reviewers_count,
                "certification_status": it.certification_status,
                "discrepancies": discrepancies,
                "missing_dependency_hints": missing_evs,
                "revisions": detail.revisions,
            })

        return {
            "cohort_key": cohort.cohort_key,
            "blind_review_enforced": True,
            "prior_human_labels_sealed": bool(seal_prior_human_labels),
            "excluded_from_learning": True,
            "total_items": len(packages),
            "discrepancy_count": sum(1 for p in packages if p["discrepancies"]),
            "items": packages,
        }
