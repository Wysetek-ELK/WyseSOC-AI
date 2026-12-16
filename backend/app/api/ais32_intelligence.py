"""
AIS 3.2 — Universal Rule Intelligence, Dynamic Rule Contracts, Organizational Context,
Verdict Semantics, and Development Evaluation API Router.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user, require_adjudicator, require_admin, require_analyst
from app.database import AsyncSessionLocal, get_db
from app.models.ais32_intelligence import IntelligenceExecutionRecord, OrganizationalContextRecord, RuleContractRecord
from app.models.audit import AuditLog
from app.models.rule import Rule
from app.models.user import User
from app.services.ais32_benchmark_service import (
    AIS32BenchmarkService,
    AIS33_PREREGISTERED_THRESHOLDS,
    AIS_3_2_DEVELOPMENT_COHORT_ID,
    AIS_3_3_FUTURE_COHORT_ID,
    AIS_3_3_PILOT_COHORT_ID,
)
from app.services.blind_review_guard import AIS_3_0_HOLDOUT_COHORT_ID
from app.services.detection_archetype_registry import DetectionArchetypeRegistry
from app.services.modular_verdict_validator import ModularVerdictValidator
from app.services.organizational_context_service import (
    ALL_SUPPORTED_CONTEXT_TYPES,
    OrganizationalContextService,
    SUPPORTED_CONTEXT_TYPES,
)
from app.services.policy_governance import resolve_canonical_rule
from app.services.rule_intelligence_engine import RuleIntelligenceEngine
from app.services.cache_service import CacheService
from app.services.tenant_scope import (
    apply_rule_org_filter,
    effective_tenant_scope,
    enforce_customer_access,
    is_platform_admin,
    require_explicit_single_tenant,
)
from app.services.verdict_semantics_engine import VerdictSemanticsEngine
from app.utils.datetime_utils import utc_now

router = APIRouter(prefix="/ais32", tags=["AIS 3.2 Rule Intelligence"])

_ACTIVE_RUN_TASKS: Dict[str, Dict[str, Any]] = {}


def _prune_completed_run_tasks(max_completed: int = 16) -> None:
    """Bounds in-memory background task metadata and releases finished Task coroutine frames."""
    completed_keys = []
    for k, meta in list(_ACTIVE_RUN_TASKS.items()):
        t = meta.get("task")
        if meta.get("done") or (t is not None and t.done()):
            meta["done"] = True
            meta["task"] = None
            completed_keys.append((str(meta.get("started_at") or ""), k))
    if len(completed_keys) > max_completed:
        completed_keys.sort()
        for _, old_k in completed_keys[:-max_completed]:
            _ACTIVE_RUN_TASKS.pop(old_k, None)


class ThresholdDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: str = Field(..., pattern="^(APPROVE|REVOKE)$")
    notes: str = Field("", max_length=1000)
    cohort_key: Optional[str] = Field(None, min_length=1, max_length=128)


class ContractOverrideRequest(BaseModel):
    overrides: Dict[str, Any] = Field(default_factory=dict)
    approve: bool = False
    action: Optional[str] = Field(
        None,
        pattern="^(APPROVE|CERTIFY|VERIFY|TECHNICALLY_VERIFY|REJECT|REQUEST_CORRECTION|SAVE)$",
    )
    review_notes: str = ""


class OrgContextCreateRequest(BaseModel):
    customer: str = "DEFAULT"
    context_type: str
    context_value: str
    match_pattern: str = ""
    description: str = ""
    source_system: str = "MANUAL_ADMIN"
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    auto_approve: bool = False
    attestation_confirmed: bool = False
    evidence_type: Optional[str] = Field(None, max_length=64)
    authoritative_source: Optional[str] = Field(None, max_length=128)
    evidence_reference: Optional[str] = Field(None, max_length=512)


class OrgContextDecisionRequest(BaseModel):
    action: str  # APPROVE | REJECT | REVOKE | UNKNOWN | REQUEST_EVIDENCE
    reason: str = ""
    expected_record_version: Optional[int] = Field(None, ge=1)
    attestation_confirmed: bool = False
    evidence_type: Optional[str] = Field(None, max_length=64)
    authoritative_source: Optional[str] = Field(None, max_length=128)
    evidence_reference: Optional[str] = Field(None, max_length=512)


class OrgContextBatchDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    record_ids: List[str] = Field(..., min_length=1)
    action: str = Field(..., pattern="^(APPROVE|REJECT|REQUEST_EVIDENCE)$")
    reason: str = Field("", max_length=1000)
    supporting_evidence: str = Field("", max_length=1000)
    attestation_confirmed: bool = False
    evidence_type: Optional[str] = Field(None, max_length=64)
    authoritative_source: Optional[str] = Field(None, max_length=128)
    evidence_reference: Optional[str] = Field(None, max_length=512)


class OrgContextUpdateRequest(BaseModel):
    match_pattern: Optional[str] = None
    description: Optional[str] = None
    source_system: Optional[str] = None
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    metadata_json: Optional[Dict[str, Any]] = None
    clear_validity: bool = False


class OrgContextBulkImportRequest(BaseModel):
    records: List[Dict[str, Any]] = Field(default_factory=list)


class BatchContractActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_ids: List[str] = Field(..., min_length=1)
    excluded_rule_ids: List[str] = Field(default_factory=list)
    expected_contract_hashes: Dict[str, str] = Field(default_factory=dict)
    action: str = Field("CERTIFY", pattern="^(CERTIFY|REJECT)$")
    review_notes: str = Field("", max_length=1000)
    equivalence_group_key: Optional[str] = Field(None, max_length=128)


class ManualActionResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolution_status: str = Field("RESOLVED", pattern="^(RESOLVED|DISMISSED)$")
    notes: str = Field(..., min_length=3, max_length=1000)
    deployment_approval_confirmed: bool = False


class DuplicateConsolidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_ids: Optional[List[str]] = None
    customer: Optional[str] = Field(None, max_length=128)
    notes: str = Field("", max_length=1000)
    dry_run: bool = True


class ManualActionBatchApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_ids: List[str] = Field(..., min_length=1)
    reason: str = Field(..., min_length=5, max_length=1000)
    attestation_confirmed: bool = False
    evidence_type: Optional[str] = Field(None, max_length=64)
    authoritative_source: Optional[str] = Field(None, max_length=128)
    evidence_reference: Optional[str] = Field(None, max_length=512)
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    idempotency_key: Optional[str] = Field(None, max_length=128)


class ActionReEvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_type: str = Field("OPENAI_COMPATIBLE", pattern="^(OPENAI_COMPATIBLE|SIMULATED)$")
    max_incidents: int = Field(25, ge=1, le=100)
    dry_run: bool = False


class TenantProfileUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fortisiem_org_name: str = Field(..., min_length=1, max_length=128)
    fortisiem_org_id: Optional[str] = Field(None, max_length=64)
    fortisiem_domain_verified: bool = True
    business_hours: Optional[str] = Field(None, max_length=128)
    timezone_name: Optional[str] = Field("UTC", max_length=64)
    locations: Optional[List[str]] = None
    operational_environment: Optional[str] = Field(None, max_length=64)
    internal_ip_ranges: Optional[List[str]] = None
    network_zones: Optional[List[str]] = None
    critical_assets: Optional[List[str]] = None
    vulnerability_scanners: Optional[List[str]] = None
    firewalls_and_edr: Optional[List[str]] = None
    identity_accounts: Optional[List[str]] = None
    business_applications: Optional[List[str]] = None
    security_policies: Optional[List[str]] = None


class TenantDiscoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    since_timestamp: Optional[datetime] = None
    allow_live_siem_poll: bool = False
    max_incidents: int = Field(250, ge=1, le=1000)
    max_events_per_incident: int = Field(50, ge=1, le=200)
    max_api_requests: int = Field(8, ge=1, le=25)
    max_proposals: int = Field(200, ge=1, le=500)
    persist: bool = True


class AssistedOnboardingDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: str = Field(..., pattern="^(YES_AUTHORIZED|NO_NOT_AUTHORIZED|UNKNOWN_REQUEST_EVIDENCE|APPROVE|REJECT|REQUEST_EVIDENCE)$")
    record_id: Optional[str] = None
    action_id: Optional[str] = None
    selected_entities: List[str] = Field(default_factory=list)
    reason: str = Field("", max_length=1000)
    attestation_confirmed: bool = False
    evidence_type: Optional[str] = Field(None, max_length=64)
    authoritative_source: Optional[str] = Field(None, max_length=128)
    evidence_reference: Optional[str] = Field(None, max_length=512)
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    allowed_targets: Optional[List[str]] = None
    allowed_ports: Optional[List[str]] = None
    allowed_rules: Optional[List[str]] = None
    historical_period_verified: bool = False


class HistoricalGapReopenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_ids: List[str] = Field(..., min_length=1)
    approval_reason: str = Field(..., min_length=5, max_length=1000)


class TargetedRecoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer: Optional[str] = None
    action_ids: Optional[List[str]] = None
    allow_live_siem_query: bool = False
    dry_run: bool = True


@router.get("/overview")
async def get_ais32_overview(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Returns compact Agent Intelligence Studio Overview metrics without leaking protected holdout answers."""
    import asyncio
    from app.config import settings
    from app.models.rule_versioning import RuleDependency
    from app.services.ai_verdict_service import AIVerdictService
    from app.services.dependency_resolution_service import resolve_tenant_dependencies_from_rows
    from app.services.deterministic_rule_engine import classify_rule_support

    scope = effective_tenant_scope(current_user)
    cache_key = CacheService.build_key(CacheService.NS_AIS32_OVERVIEW, scope or "ADMIN_GLOBAL")
    cached_overview = CacheService.get_json(cache_key)
    if cached_overview is not None:
        return cached_overview

    rules = (
        await db.execute(apply_rule_org_filter(select(Rule), Rule.organization_scope, current_user))
    ).scalars().all()
    dep_rows = (
        await db.execute(select(RuleDependency).where(RuleDependency.membership_available == True))
    ).scalars().all()
    deps_cache: Dict[tuple[str, str], Dict[str, List[str]]] = {}

    contracts = await RuleIntelligenceEngine.get_or_build_contracts_bulk(db, list(rules))
    mapped_count = sum(1 for c, _ in contracts if c.rule_archetype != "GENERIC_UNKNOWN")
    approved_count = sum(1 for c, rec in contracts if rec and rec.approval_state in ("APPROVED", "CERTIFIED"))
    technically_verified_count = sum(
        1
        for c, rec in contracts
        if rec
        and (
            rec.approval_state in ("TECHNICALLY_VERIFIED", "MACHINE_VERIFIED", "ELIGIBLE_MACHINE_VERIFIED", "HUMAN_APPROVAL_PENDING", "APPROVED", "CERTIFIED")
            or getattr(rec, "lifecycle_state", None) in ("MACHINE_VERIFIED", "ELIGIBLE_MACHINE_VERIFIED", "HUMAN_APPROVAL_PENDING", "CERTIFIED")
        )
    )
    provisional_count = len(contracts) - approved_count
    blocked_contracts_count = sum(
        1 for c, rec in contracts if rec and getattr(rec, "lifecycle_state", None) == "BLOCKED"
    )
    stale_contracts_count = sum(
        1 for c, rec in contracts if rec and (getattr(rec, "lifecycle_state", None) == "STALE" or getattr(rec, "stale_reason", None))
    )
    batch_eligible_count = sum(
        1 for c, rec in contracts if rec and bool(getattr(rec, "batch_eligible", False))
    )

    exec_ast_count = 0
    metadata_only_count = 0
    empty_def_count = 0
    syntax_supported_count = 0
    dep_blocked_count = 0
    xml_auth_count = 0
    classification_breakdown: Dict[str, int] = {}
    for r, (c, rec) in zip(rules, contracts):
        dk = (getattr(r, "siem_instance_id", None) or "default", getattr(r, "organization_scope", None) or "GLOBAL")
        if dk not in deps_cache:
            deps_cache[dk] = resolve_tenant_dependencies_from_rows(
                dep_rows,
                siem_instance_id=dk[0],
                tenant_scope=dk[1],
            ).resolved_map
        sup = classify_rule_support(
            r,
            contract_approval_state=(rec.approval_state if rec else c.approval_state.value),
            resolved_dependencies=deps_cache[dk],
        )
        cls_lbl = sup["classification"]
        classification_breakdown[cls_lbl] = classification_breakdown.get(cls_lbl, 0) + 1
        if str(getattr(r, "source_type", "") or "").upper() == "AUTHORITATIVE_XML":
            xml_auth_count += 1
        if sup["executable"] or cls_lbl == "DEPENDENCY_REQUIRED":
            syntax_supported_count += 1
        if cls_lbl == "DEPENDENCY_REQUIRED":
            dep_blocked_count += 1
        if sup["executable"]:
            exec_ast_count += 1
        elif cls_lbl == "MISSING":
            empty_def_count += 1
        else:
            metadata_only_count += 1

    try:
        llm_online = await asyncio.wait_for(AIVerdictService.is_local_llm_available(), timeout=1.5)
    except Exception:
        llm_online = False

    protected = await AIS32BenchmarkService.verify_protected_cohorts_intact(db)
    latest_exec = (
        await db.execute(select(IntelligenceExecutionRecord).order_by(desc(IntelligenceExecutionRecord.created_at)).limit(1))
    ).scalar_one_or_none()

    latest_eval = None
    if latest_exec:
        try:
            latest_eval = await AIS32BenchmarkService.evaluate_run(db, run_key=latest_exec.run_key, mode=latest_exec.mode)
        except Exception:
            latest_eval = None

    latest_a = (
        await db.execute(
            select(IntelligenceExecutionRecord)
            .where(
                IntelligenceExecutionRecord.mode == "MODE_A",
                IntelligenceExecutionRecord.gpu_provenance == "LIVE_SERVER2_VLLM",
                IntelligenceExecutionRecord.execution_status == "COMPLETED",
            )
            .order_by(desc(IntelligenceExecutionRecord.created_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    latest_b = (
        await db.execute(
            select(IntelligenceExecutionRecord)
            .where(
                IntelligenceExecutionRecord.mode == "MODE_B",
                IntelligenceExecutionRecord.gpu_provenance == "LIVE_SERVER2_VLLM",
                IntelligenceExecutionRecord.execution_status == "COMPLETED",
            )
            .order_by(desc(IntelligenceExecutionRecord.created_at))
            .limit(1)
        )
    ).scalar_one_or_none()

    latest_three_way = None
    if latest_a and latest_b:
        try:
            latest_three_way = await AIS32BenchmarkService.evaluate_three_way_runs(
                db, run_key_a=latest_a.run_key, run_key_b=latest_b.run_key
            )
            latest_three_way["executed_at"] = latest_b.created_at.isoformat() if latest_b.created_at else None
        except Exception:
            latest_three_way = None

    payload = {
        "engine_version": RuleIntelligenceEngine.ENGINE_VERSION,
        "validator_version": ModularVerdictValidator.VALIDATOR_VERSION,
        "total_rules": len(rules),
        "mapped_rules": mapped_count,
        "approved_contracts": approved_count,
        "technically_verified_contracts": technically_verified_count,
        "provisional_contracts": provisional_count,
        "rule_contract_readiness": {
            "total": len(rules),
            "executable_ast_supported": exec_ast_count,
            "metadata_only_or_unsupported": metadata_only_count,
            "empty_definition": empty_def_count,
            "approved": approved_count,
            "provisional": provisional_count,
            "classification_breakdown": classification_breakdown,
        },
        "readiness_dimensions": {
            "xml_authoritative_rules": xml_auth_count,
            "supported_deterministic_syntax_rules": syntax_supported_count,
            "dependency_representation_supported": True,
            "executable_with_available_dependencies": exec_ast_count,
            "dependency_blocked_rules": dep_blocked_count,
            "approved_contracts": approved_count,
            "resolved_dependency_records": len(dep_rows),
        },
        "live_model_status": {
            "online": llm_online,
            "model_name": settings.LOCAL_LLM_MODEL_NAME,
            "server_name": "Verdictum Cortex",
        },
        "benchmark_cohort": (latest_three_way or {}).get("cohort_key") or "AIS_2_6E_FROZEN_20",
        "overall_acceptance_status": (
            "EMPIRICALLY_MEASURED_PENDING_SIGN_OFF" if latest_three_way else "NOT_MEASURED"
        ),
        "archetype_count": 11,
        "normalized_archetype_count": 17,
        "contract_lifecycle_summary": {
            "total_rules": len(rules),
            "certified": approved_count,
            "technically_verified": technically_verified_count,
            "provisional": provisional_count,
            "blocked": blocked_contracts_count,
            "stale": stale_contracts_count,
            "batch_eligible": batch_eligible_count,
        },
        "protected_cohorts": protected,
        "latest_three_way_summary": latest_three_way,
        "latest_run_summary": {
            "run_key": latest_eval["run_key"],
            "cohort_key": latest_eval["cohort_key"],
            "mode": latest_eval["mode"],
            "raw_llm": latest_eval["raw_llm_metrics"],
            "validated_app": latest_eval["validated_app_metrics"],
            "effective_operational": latest_eval["effective_operational_metrics"],
        } if latest_eval else None,
        "ais33_readiness": AIS32BenchmarkService.compute_ais33_holdout_plan(),
        **(await AIS32BenchmarkService.get_ais33_benchmark_readiness(db, current_user=current_user)),
    }
    CacheService.set_json(cache_key, payload, CacheService.TTL_AIS32_OVERVIEW_SECONDS)
    return payload


@router.get("/archetypes")
async def list_universal_archetypes(
    current_user: User = Depends(get_current_active_user),
):
    from app.services.rule_contract_intelligence_service import NORMALIZED_ARCHETYPE_CATALOG

    return {
        "registry_version": DetectionArchetypeRegistry.REGISTRY_VERSION,
        "canonical_archetypes": list(VerdictSemanticsEngine.list_semantic_mappings()),
        "normalized_archetypes": NORMALIZED_ARCHETYPE_CATALOG,
        "validator_modules": ModularVerdictValidator.get_module_registry(),
    }


@router.get("/semantics")
async def list_verdict_semantics(
    current_user: User = Depends(get_current_active_user),
):
    return {
        "status": "PROVISIONAL_PENDING_SOC_APPROVAL",
        "mappings": VerdictSemanticsEngine.list_semantic_mappings(),
    }


@router.get("/contracts")
async def list_rule_contracts(
    page: int = Query(1, ge=1),
    page_size: int = Query(200, ge=1, le=200),
    search: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    archetype: Optional[str] = Query(None),
    risk_tier: Optional[str] = Query(None),
    priority_tier: Optional[str] = Query(None),
    dependency_status: Optional[str] = Query(None),
    batch_eligible: Optional[bool] = Query(None),
    pending_only: bool = Query(False),
    sort_by: str = Query("incident_count"),
    sort_dir: str = Query("desc"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    from app.services.rule_contract_intelligence_service import RuleContractIntelligenceService

    return await RuleContractIntelligenceService.list_contracts_paginated(
        db,
        current_user=current_user,
        page=page,
        page_size=page_size,
        search=search,
        status_filter=status_filter,
        archetype=archetype,
        risk_tier=risk_tier,
        priority_tier=priority_tier,
        dependency_status=dependency_status,
        batch_eligible=batch_eligible,
        pending_only=pending_only,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )


@router.post("/contracts/reconcile-inventory")
async def reconcile_all_rule_contracts_endpoint(
    persist: bool = Query(True),
    limit: Optional[int] = Query(None, ge=1, le=10000),
    rule_ids: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """
    Administrator-only: executes deterministic inventory, archetype classification,
    P0-P3 incident-weighted prioritization, and 16-point technical verification across rules.
    Zero LLM calls. Preserves valid existing CERTIFIED contracts unless semantics drifted.
    """
    from app.services.rule_contract_intelligence_service import RuleContractIntelligenceService

    target_rids = [x.strip() for x in rule_ids.split(",") if x.strip()] if rule_ids else None
    return await RuleContractIntelligenceService.reconcile_all_rule_contracts(
        db, actor_username=current_user.username, persist=persist, limit=limit, rule_ids=target_rids
    )


@router.get("/contracts/priority-queue")
async def get_priority_certification_queue_endpoint(
    priority_tier: str = Query("P0", pattern="^(P0|P1|P2|P3)$"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Returns live reconciled Priority Certification Queue (certified, batch-eligible, individual review, blocked)."""
    from app.services.rule_contract_intelligence_service import RuleContractIntelligenceService

    return await RuleContractIntelligenceService.get_priority_certification_queue(
        db, current_user=current_user, priority_tier=priority_tier
    )


@router.get("/contracts/eligible-selection")
async def get_eligible_contracts_selection(
    search: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    archetype: Optional[str] = Query(None),
    risk_tier: Optional[str] = Query(None),
    priority_tier: Optional[str] = Query(None),
    dependency_status: Optional[str] = Query(None),
    pending_only: bool = Query(True),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Returns batch-eligible rule IDs and contract hashes matching the active UI filter."""
    from app.services.rule_contract_intelligence_service import RuleContractIntelligenceService

    return await RuleContractIntelligenceService.get_eligible_selection_for_filter(
        db,
        current_user=current_user,
        search=search,
        status_filter=status_filter,
        archetype=archetype,
        risk_tier=risk_tier,
        priority_tier=priority_tier,
        dependency_status=dependency_status,
        pending_only=pending_only,
    )


@router.get("/contracts/coverage-report")
async def get_rule_contract_coverage_report(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    from app.services.rule_contract_intelligence_service import RuleContractIntelligenceService

    return await RuleContractIntelligenceService.get_incident_weighted_coverage_report(
        db, current_user=current_user
    )


@router.get("/contracts/batch-groups")
async def get_batch_certification_groups(
    only_eligible: bool = Query(False),
    priority_tier: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    from app.services.rule_contract_intelligence_service import RuleContractIntelligenceService

    return await RuleContractIntelligenceService.get_batch_certification_groups(
        db, current_user=current_user, only_eligible=only_eligible, priority_tier=priority_tier
    )


@router.post("/contracts/batch-action")
async def execute_batch_contract_certification(
    req: BatchContractActionRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    from app.services.rule_contract_intelligence_service import RuleContractIntelligenceService

    if not str(req.review_notes or "").strip():
        raise HTTPException(
            status_code=400,
            detail="Mandatory review_notes are required for contract batch certification or rejection.",
        )
    try:
        return await RuleContractIntelligenceService.execute_batch_certification(
            db,
            rule_ids=req.rule_ids,
            excluded_rule_ids=req.excluded_rule_ids,
            expected_contract_hashes=req.expected_contract_hashes,
            action=req.action,
            review_notes=req.review_notes,
            actor_username=current_user.username,
            actor_user_id=getattr(current_user, "id", None),
            equivalence_group_key=req.equivalence_group_key,
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.get("/contracts/batch-history")
async def list_batch_certification_history(
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    from app.models.ais32_intelligence import ContractBatchCertification

    rows = (
        await db.execute(
            select(ContractBatchCertification).order_by(desc(ContractBatchCertification.created_at)).limit(limit)
        )
    ).scalars().all()
    return {
        "total": len(rows),
        "items": [
            {
                "batch_id": r.batch_id,
                "archetype": r.archetype,
                "equivalence_group_key": r.equivalence_group_key,
                "actor_username": r.actor_username,
                "action": r.action,
                "selected_count": r.selected_count,
                "certified_count": r.certified_count,
                "excluded_count": r.excluded_count,
                "rule_ids": r.rule_ids_json,
                "excluded_rule_ids": r.excluded_rule_ids_json,
                "review_notes": r.review_notes,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.get("/contracts/export")
async def export_rule_contracts_inventory(
    format: str = Query("json", pattern="^(json|csv)$"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    from fastapi.responses import Response
    from app.services.rule_contract_intelligence_service import RuleContractIntelligenceService

    content, media_type = await RuleContractIntelligenceService.export_inventory(
        db, current_user=current_user, fmt=format
    )
    ext = "csv" if format.lower() == "csv" else "json"
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="verdictum_rule_contracts.{ext}"'},
    )


@router.get("/contracts/{rule_identifier}")
async def get_rule_contract_detail(
    rule_identifier: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    from app.services.dependency_resolution_service import load_tenant_dependency_resolution
    from app.services.deterministic_rule_engine import classify_rule_support

    rule = await resolve_canonical_rule(db, rule_identifier)
    if not rule:
        raise HTTPException(status_code=404, detail=f"Rule '{rule_identifier}' not found.")
    rule_scope = getattr(rule, "organization_scope", None)
    if rule_scope and rule_scope not in ("GLOBAL", "DEFAULT", ""):
        enforce_customer_access(current_user, rule_scope, resource_label="rule contract")
    contract, existing_rec = await RuleIntelligenceEngine.get_or_build_contract_for_rule(db, rule)
    dep_res = await load_tenant_dependency_resolution(
        db,
        siem_instance_id=getattr(rule, "siem_instance_id", "default"),
        tenant_scope=getattr(rule, "organization_scope", "GLOBAL"),
    )
    sup = classify_rule_support(
        rule,
        contract_approval_state=contract.approval_state.value,
        resolved_dependencies=dep_res.resolved_map,
    )
    payload = contract.model_dump(mode="json")
    tech_ver = (
        dict(existing_rec.overrides_json.get("technical_verification") or {})
        if existing_rec and isinstance(existing_rec.overrides_json, dict) and existing_rec.overrides_json.get("technical_verification")
        else None
    )
    if tech_ver:
        payload["technical_verification"] = tech_ver
    payload["authoritative_definition"] = {
        "pattern_logic": rule.pattern_logic or "",
        "raw_rule_text": rule.raw_rule_text or "",
        "support_classification": sup["classification"],
        "original_definition_retrieved": sup["original_definition_retrieved"],
        "executable": sup["executable"],
        "unsupported_operators": sup["unsupported_operators"],
        "parse_errors": sup["parse_errors"],
    }
    return payload


@router.get("/contracts/{rule_identifier}/history")
async def get_rule_contract_history(
    rule_identifier: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    rule = await resolve_canonical_rule(db, rule_identifier)
    if not rule:
        raise HTTPException(status_code=404, detail=f"Rule '{rule_identifier}' not found.")
    history = await RuleIntelligenceEngine.get_contract_history(db, rule)
    return {"rule_id": rule.rule_id, "total": len(history), "history": history}


@router.post("/contracts/verify-prioritized")
async def verify_prioritized_rule_contracts(
    cohort_keys: str = Query("AIS_4_1_DEV20,AIS_3_0_INDEPENDENT_HOLDOUT_100"),
    persist: bool = Query(True),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Runs 16-point deterministic technical verification for distinct rules in prioritized cohorts (never auto-certifies)."""
    from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem

    keys = [k.strip() for k in cohort_keys.split(",") if k.strip()]
    cohorts = (await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key.in_(keys)))).scalars().all()
    cids = [c.id for c in cohorts]
    items = (await db.execute(select(BenchmarkCohortItem).where(BenchmarkCohortItem.cohort_id.in_(cids)))).scalars().all() if cids else []
    rule_ids = sorted({str(it.rule_id) for it in items if it.rule_id})
    rules = (await db.execute(select(Rule).where(or_(Rule.rule_id.in_(rule_ids), Rule.event_type.in_(rule_ids))))).scalars().all() if rule_ids else []
    results = []
    for r in rules:
        results.append(
            await RuleIntelligenceEngine.verify_contract_technically(
                db, rule=r, actor_username=current_user.username, persist=persist
            )
        )
    if persist:
        CacheService.invalidate_rule_intelligence_caches()
    return {
        "cohort_keys": keys,
        "total_verified_rules": len(results),
        "technically_verified_count": sum(1 for x in results if x["technically_verified"]),
        "verification_pending_count": sum(1 for x in results if not x["technically_verified"]),
        "items": results,
    }


@router.post("/contracts/{rule_identifier}")
async def update_or_approve_rule_contract(
    rule_identifier: str,
    req: ContractOverrideRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    rule = await resolve_canonical_rule(db, rule_identifier)
    if not rule:
        raise HTTPException(status_code=404, detail=f"Rule '{rule_identifier}' not found.")
    try:
        eff_action = req.action or ("APPROVE" if req.approve else "SAVE")
        contract, rec = await RuleIntelligenceEngine.save_contract_version(
            db,
            rule=rule,
            overrides=req.overrides,
            created_by=current_user.username,
            approve=req.approve,
            action=eff_action,
            review_notes=req.review_notes,
            reviewer=current_user.username if eff_action in ("APPROVE", "REJECT", "REQUEST_CORRECTION") else None,
        )
        db.add(
            AuditLog(
                user_id=current_user.id,
                username=current_user.username,
                action=f"RULE_CONTRACT_{eff_action}",
                resource_type="RULE_CONTRACT",
                resource_id=rec.id,
                details={
                    "rule_id": rule.rule_id,
                    "version": contract.contract_version,
                    "action": eff_action,
                    "approval_state": contract.approval_state.value,
                },
            )
        )
        await db.commit()
        if eff_action in ("APPROVE", "CERTIFY", "REJECT"):
            try:
                from app.services.manual_action_center_service import ManualActionCenterService
                await ManualActionCenterService.reconcile_actions(
                    db, actor_username=current_user.username, persist=True
                )
            except Exception:
                pass
        CacheService.invalidate_rule_intelligence_caches()
        return contract.model_dump(mode="json")
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.post("/contracts/{rule_identifier}/verify")
async def verify_rule_contract_technically(
    rule_identifier: str,
    persist: bool = Query(True),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Runs the 16-point deterministic technical verification audit on a rule contract without auto-certifying."""
    rule = await resolve_canonical_rule(db, rule_identifier)
    if not rule:
        raise HTTPException(status_code=404, detail=f"Rule '{rule_identifier}' not found.")
    res = await RuleIntelligenceEngine.verify_contract_technically(
        db, rule=rule, actor_username=current_user.username, persist=persist
    )
    if persist:
        CacheService.invalidate_rule_intelligence_caches()
    return res


@router.get("/org-context/types")
async def list_org_context_types(
    current_user: User = Depends(get_current_active_user),
):
    return {"supported_types": list(ALL_SUPPORTED_CONTEXT_TYPES)}


@router.get("/org-context")
async def list_org_context(
    customer: Optional[str] = Query(None),
    context_type: Optional[str] = Query(None),
    only_approved: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    user_cust = getattr(current_user, "customer", None)
    platform_admin = is_platform_admin(current_user)
    eff_customer = customer
    if not platform_admin:
        scoped_cust = require_explicit_single_tenant(current_user, allow_default=False)
        if customer and customer != scoped_cust:
            raise HTTPException(status_code=403, detail="Cross-tenant organizational context access denied.")
        eff_customer = scoped_cust
    rows = await OrganizationalContextService.list_records(
        db, customer=eff_customer, context_type=context_type, only_approved=only_approved
    )
    available_tenants = await OrganizationalContextService.list_available_tenants(
        db,
        user_customer=user_cust,
        is_admin=platform_admin,
    )
    return {
        "total": len(rows),
        "available_tenants": available_tenants,
        "items": [
            {
                "id": r.id,
                "customer": r.customer,
                "context_type": r.context_type,
                "context_value": r.context_value,
                "match_pattern": r.match_pattern,
                "description": r.description,
                "source_system": r.source_system,
                "verification_status": r.verification_status,
                "approval_status": r.approval_status,
                "approved_by": r.approved_by,
                "approved_at": r.approved_at.isoformat() if getattr(r, "approved_at", None) else None,
                "valid_from": r.valid_from.isoformat() if r.valid_from else None,
                "valid_until": r.valid_until.isoformat() if r.valid_until else None,
                "record_version": r.record_version,
                "metadata_json": r.metadata_json or {},
                "authorization_classification": OrganizationalContextService.classify_authorization_classification(
                    r.context_type, r.metadata_json
                ),
                "epistemic_category": OrganizationalContextService.classify_epistemic_category(
                    r.context_type, r.metadata_json, r.source_system
                ),
                "evidence_reference": ((r.metadata_json or {}).get("evidence_provenance") or {}).get("evidence_reference")
                or (r.metadata_json or {}).get("evidence_reference")
                or (r.metadata_json or {}).get("supporting_evidence")
                or r.source_system,
                "evidence_type": ((r.metadata_json or {}).get("evidence_provenance") or {}).get("evidence_type")
                or (r.metadata_json or {}).get("evidence_type"),
                "verification_method": ((r.metadata_json or {}).get("evidence_provenance") or {}).get("verification_method")
                or (r.metadata_json or {}).get("verification_method"),
                "verified_by": ((r.metadata_json or {}).get("evidence_provenance") or {}).get("verified_by")
                or r.approved_by,
                "requires_dual_signoff": bool((r.metadata_json or {}).get("requires_dual_signoff", False)),
                "approval_owner": (r.metadata_json or {}).get("approval_owner")
                or (r.metadata_json or {}).get("approving_authority")
                or r.approved_by,
                "historical_applicability": bool((r.metadata_json or {}).get("historical_applicability", False)),
                "verification_timestamp": r.approved_at.isoformat() if getattr(r, "approved_at", None) else (r.updated_at.isoformat() if getattr(r, "updated_at", None) else None),
                "created_by": getattr(r, "created_by", None),
                "created_at": r.created_at.isoformat() if getattr(r, "created_at", None) else None,
                "updated_at": r.updated_at.isoformat() if getattr(r, "updated_at", None) else None,
            }
            for r in rows
        ],
    }


@router.post("/org-context/discover")
async def discover_org_context_proposals(
    cohort_key: str = Query("AIS_4_1_DEV20"),
    include_fortisiem_cmdb: bool = Query(True),
    persist: bool = Query(True),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """
    Administrator-only: discovers candidate organizational context records from verified
    DB incident inventory and live FortiSIEM CMDB/Domain metadata, creating strictly
    PENDING / PROPOSED records for human verification and approval in the GUI.
    """
    from app.services.fortisiem_service import FortiSIEMService

    cmdb_devices: List[Dict[str, Any]] = []
    domain_records: List[Dict[str, Any]] = []
    if include_fortisiem_cmdb:
        try:
            fsi_res = await FortiSIEMService(db).acquire_dependencies_from_siem(
                customers=["Demo-SOC", "GDC_NOC", "Super"],
            )
            cmdb_devices = list(fsi_res.get("cmdb_devices") or [])
            domain_records = list(fsi_res.get("domain_records") or [])
        except Exception:
            pass
    try:
        res = await OrganizationalContextService.discover_proposed_context_for_cohort(
            db,
            cohort_key=cohort_key,
            cmdb_devices=cmdb_devices,
            domain_records=domain_records,
            created_by=current_user.username,
            persist=persist,
        )
        CacheService.invalidate_rule_intelligence_caches()
        return res
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.post("/org-context", status_code=status.HTTP_201_CREATED)
async def create_org_context(
    req: OrgContextCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_analyst),
):
    platform_admin = is_platform_admin(current_user)
    if not platform_admin:
        scoped_cust = require_explicit_single_tenant(current_user, allow_default=False)
        if req.customer != scoped_cust:
            raise HTTPException(status_code=403, detail="Cross-tenant organizational context creation denied.")
    if req.auto_approve and not platform_admin:
        raise HTTPException(status_code=403, detail="Only Administrators may auto-approve organizational context.")
    try:
        rec = await OrganizationalContextService.create_context_record(
            db,
            customer=req.customer,
            context_type=req.context_type,
            context_value=req.context_value,
            match_pattern=req.match_pattern,
            description=req.description,
            source_system=req.source_system,
            valid_from=req.valid_from,
            valid_until=req.valid_until,
            metadata_json=req.metadata_json,
            created_by=current_user.username,
            auto_approve=req.auto_approve,
            is_admin=platform_admin,
            attestation_confirmed=req.attestation_confirmed,
            evidence_type=req.evidence_type,
            authoritative_source=req.authoritative_source,
            evidence_reference=req.evidence_reference,
        )
        if rec.approval_status == "APPROVED":
            try:
                from app.services.manual_action_center_service import ManualActionCenterService
                await ManualActionCenterService.reconcile_actions(
                    db, actor_username=current_user.username, persist=True
                )
            except Exception:
                pass
        CacheService.invalidate_rule_intelligence_caches()
        return {"id": rec.id, "approval_status": rec.approval_status, "verification_status": rec.verification_status, "customer": rec.customer}
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.get("/org-context/review-queue")
async def get_org_context_review_queue(
    customer: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    eff_customer = customer
    if not is_platform_admin(current_user):
        scoped_cust = require_explicit_single_tenant(current_user, allow_default=False)
        if customer and customer != scoped_cust:
            raise HTTPException(status_code=403, detail="Cross-tenant authorization review queue access denied.")
        eff_customer = scoped_cust
    return await OrganizationalContextService.build_authorization_review_queue(
        db, customer=eff_customer
    )


@router.post("/org-context/batch-decision")
async def batch_decide_org_context(
    req: OrgContextBatchDecisionRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    try:
        res = await OrganizationalContextService.batch_decide_records(
            db,
            record_ids=req.record_ids,
            action=req.action,
            actor_username=current_user.username,
            actor_customer=getattr(current_user, "customer", None),
            is_admin=is_platform_admin(current_user),
            reason=req.reason,
            supporting_evidence=req.supporting_evidence,
            attestation_confirmed=req.attestation_confirmed,
            evidence_type=req.evidence_type,
            authoritative_source=req.authoritative_source,
            evidence_reference=req.evidence_reference,
        )
        CacheService.invalidate_rule_intelligence_caches()
        return res
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.post("/org-context/{record_id}/decision")
async def decide_org_context(
    record_id: str,
    req: OrgContextDecisionRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    try:
        rec = await OrganizationalContextService.approve_or_revoke_record(
            db,
            record_id=record_id,
            action=req.action,
            actor_username=current_user.username,
            actor_customer=getattr(current_user, "customer", None),
            is_admin=is_platform_admin(current_user),
            reason=req.reason,
            expected_record_version=req.expected_record_version,
            attestation_confirmed=req.attestation_confirmed,
            evidence_type=req.evidence_type,
            authoritative_source=req.authoritative_source,
            evidence_reference=req.evidence_reference,
        )
        try:
            from app.services.manual_action_center_service import ManualActionCenterService
            await ManualActionCenterService.reconcile_actions(
                db, actor_username=current_user.username, persist=True
            )
        except Exception:
            pass
        CacheService.invalidate_tenant_caches(getattr(rec, "customer", None))
        return {
            "id": rec.id,
            "approval_status": rec.approval_status,
            "verification_status": rec.verification_status,
            "approved_by": rec.approved_by,
            "approved_at": rec.approved_at.isoformat() if rec.approved_at else None,
            "record_version": rec.record_version,
        }
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.patch("/org-context/{record_id}")
async def update_org_context(
    record_id: str,
    req: OrgContextUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    try:
        rec = await OrganizationalContextService.update_record(
            db,
            record_id=record_id,
            actor_username=current_user.username,
            actor_customer=getattr(current_user, "customer", None),
            is_admin=is_platform_admin(current_user),
            match_pattern=req.match_pattern,
            description=req.description,
            source_system=req.source_system,
            valid_from=req.valid_from,
            valid_until=req.valid_until,
            metadata_json=req.metadata_json,
            clear_validity=req.clear_validity,
        )
        CacheService.invalidate_tenant_caches(getattr(rec, "customer", None))
        return {
            "id": rec.id,
            "approval_status": rec.approval_status,
            "verification_status": rec.verification_status,
            "record_version": rec.record_version,
        }
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.post("/org-context/import")
async def bulk_import_org_context(
    req: OrgContextBulkImportRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_analyst),
):
    platform_admin = is_platform_admin(current_user)
    if not platform_admin:
        require_explicit_single_tenant(current_user, allow_default=False)
    res = await OrganizationalContextService.import_context_records_bulk(
        db,
        records=req.records,
        actor_username=current_user.username,
        actor_customer=getattr(current_user, "customer", None),
        is_admin=platform_admin,
    )
    CacheService.invalidate_rule_intelligence_caches()
    return res


@router.get("/org-context/verification-checklist")
async def get_org_context_verification_checklist(
    cohort_key: str = Query("AIS_3_0_INDEPENDENT_HOLDOUT_100"),
    customer: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    eff_customer = customer
    if not is_platform_admin(current_user):
        scoped_cust = require_explicit_single_tenant(current_user, allow_default=False)
        if customer and customer != scoped_cust:
            raise HTTPException(status_code=403, detail="Cross-tenant checklist access denied.")
        eff_customer = scoped_cust
    try:
        return await OrganizationalContextService.generate_manual_verification_checklist(
            db, cohort_key=cohort_key, customer=eff_customer
        )
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.get("/org-context/legacy-revalidation-groups")
async def get_legacy_revalidation_groups(
    customer: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_adjudicator),
):
    eff_customer = customer
    if not is_platform_admin(current_user):
        scoped_cust = require_explicit_single_tenant(current_user, allow_default=False)
        if customer and customer != scoped_cust:
            raise HTTPException(status_code=403, detail="Cross-tenant legacy revalidation inspection denied.")
        eff_customer = scoped_cust
    return await OrganizationalContextService.build_legacy_revalidation_groups(db, customer=eff_customer)


@router.get("/org-context/{record_id}/audit-history")
async def get_org_context_audit_history(
    record_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_adjudicator),
):
    platform_admin = is_platform_admin(current_user)
    if not platform_admin:
        require_explicit_single_tenant(current_user, allow_default=False)
    try:
        history = await OrganizationalContextService.get_record_audit_history(
            db,
            record_id=record_id,
            actor_customer=getattr(current_user, "customer", None),
            is_admin=platform_admin,
        )
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    return {
        "record_id": record_id,
        "history": history,
    }


@router.get("/ais42/dataset-governance")
async def get_ais42_dataset_governance(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    return await AIS32BenchmarkService.audit_ais42_dataset_governance(db)


@router.post("/ais42/fresh-holdout/build")
async def build_ais42_fresh_holdout(
    target_min: int = Query(100, ge=20, le=300),
    target_max: int = Query(150, ge=50, le=500),
    freeze: bool = Query(True),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    return await AIS32BenchmarkService.build_ais42_fresh_holdout_cohort(
        db, target_min=target_min, target_max=target_max, freeze=freeze
    )


@router.post("/cohorts/ais33-pilot/ensure")
async def ensure_ais33_pilot_cohort(
    target_min: int = Query(20, ge=5, le=40),
    target_max: int = Query(40, ge=10, le=60),
    freeze: bool = Query(True),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    return await AIS32BenchmarkService.build_ais33_pilot_cohort(
        db,
        cohort_key=AIS_3_3_PILOT_COHORT_ID,
        target_min=target_min,
        target_max=target_max,
        freeze=freeze,
    )


@router.get("/cohorts/ais33-pilot/freeze-audit")
async def get_ais33_pilot_freeze_audit(
    cohort_key: str = Query(AIS_3_3_PILOT_COHORT_ID),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    return await AIS32BenchmarkService.audit_pilot_freeze_integrity(db, cohort_key=cohort_key)


@router.get("/acceptance-thresholds")
async def get_ais33_acceptance_thresholds(
    cohort_key: str = Query(AIS_3_0_HOLDOUT_COHORT_ID),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return await AIS32BenchmarkService.get_persisted_acceptance_thresholds(
        db,
        cohort_key=cohort_key,
        current_user=current_user,
    )


@router.post("/acceptance-thresholds/decision")
async def decide_ais33_acceptance_thresholds(
    req: ThresholdDecisionRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_adjudicator),
):
    if not AIS32BenchmarkService._is_threshold_approver(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Threshold approval requires global Administrator or SOC Lead (SOC_Manager) authority.",
        )
    try:
        res = await AIS32BenchmarkService.decide_acceptance_thresholds(
            db,
            decision=req.decision,
            actor_user_id=str(getattr(current_user, "id", "") or "") or None,
            actor_username=current_user.username,
            actor_role=str(getattr(current_user, "role", "Administrator") or "Administrator"),
            cohort_key=req.cohort_key,
            notes=req.notes,
            current_user=current_user,
        )
        CacheService.invalidate_rule_intelligence_caches()
        return res
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.post("/cohorts/development/ensure")
async def ensure_development_cohort(
    target_min: int = Query(60, ge=10, le=100),
    target_max: int = Query(100, ge=10, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    return await AIS32BenchmarkService.build_development_cohort(
        db,
        cohort_key=AIS_3_2_DEVELOPMENT_COHORT_ID,
        target_min=target_min,
        target_max=target_max,
    )


@router.post("/runs/execute")
async def execute_ais32_run(
    cohort_key: str = Query(AIS_3_2_DEVELOPMENT_COHORT_ID),
    mode: str = Query("MODE_B", pattern="^(MODE_A|MODE_B|MODE_C|FOUR_AGENT|A|B|C)$"),
    run_key: Optional[str] = Query(None),
    incident_ids: Optional[str] = Query(None),
    max_incidents: Optional[int] = Query(None, ge=1, le=100),
    max_completion_tokens: Optional[int] = Query(None, ge=256, le=2048),
    allow_provisional_gt2: bool = Query(False),
    candidate_profile: Optional[str] = Query(
        None,
        pattern="^(AIS41-C1-EXP1-PROMPT|AIS41-C1-EXP2-EVIDENCE|AIS41-C1-EXP3-VALIDATOR|AIS41-C1-CANDIDATE|AIS41-C2-EXP1-VALIDATOR|AIS41-C2-EXP2-OPSEM|AIS41-C2-EXP3-TP|AIS41-C2-EXP4-DEPS|AIS41-C2-CANDIDATE|AIS41-C3-EXP1-VALIDATOR|AIS41-C3-EXP2-TP|AIS41-C3-CANDIDATE|AIS41-C4-EXP1-EVIDENCE|AIS41-C4-CANDIDATE|AIS41-C4A-EXP1|AIS41-C4A-CANDIDATE|AIS41-C4B-STAGEC|AIS41-C4B-EXP1|AIS41-C4B-CANDIDATE|AIS41-C4C-EXP1|AIS41-C4C-CANDIDATE|AIS41-C4D-EXP1|AIS41-C4D-EXP2|AIS41-C4D-CANDIDATE|AIS41-C4E-EXP1|AIS41-C4E-CANDIDATE|AIS41-C4F-EXP1|AIS41-C4F-CANDIDATE|AIS42-ABLATION-A-RAW|AIS42-ABLATION-B-DET|AIS42-ABLATION-C-ORG|AIS42-ABLATION-D-HYBRID|AIS42-CANDIDATE|AIS42A-EXP1|AIS42A-CANDIDATE|AIS42B-EXP1|AIS42B-CANDIDATE|AIS42C-EQUIV|AIS42C-CANDIDATE|AIS42D-EQUIV|AIS42D-CANDIDATE|AIS42E-EQUIV|AIS42E-CANDIDATE|AIS42F-EQUIV|AIS42F-CANDIDATE|AIS42G-EQUIV|AIS42G-CANDIDATE|AIS42H-EQUIV|AIS42H-CANDIDATE|PHASE4-EQUIV|PHASE4-CANDIDATE)$",
    ),
    background: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    _prune_completed_run_tasks()
    if cohort_key in (AIS_3_3_PILOT_COHORT_ID, AIS_3_3_FUTURE_COHORT_ID, AIS_3_0_HOLDOUT_COHORT_ID):
        readiness = await AIS32BenchmarkService.get_ais33_benchmark_readiness(db, cohort_key=cohort_key)
        if cohort_key == AIS_3_0_HOLDOUT_COHORT_ID:
            if not readiness.get("threshold_approval_ok"):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cycle 5 holdout benchmark blocked: acceptance thresholds awaiting explicit Administrator/SOC Lead approval.",
                )
            if not allow_provisional_gt2 and not readiness.get("human_certification_ok"):
                cert = readiness.get("pilot_certification_readiness") or {}
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Cycle 5 holdout benchmark blocked: Blind GT-3 certification incomplete "
                        f"({cert.get('gt3_certified', 0)}/{cert.get('cohort_size', 0)} certified, "
                        f"{cert.get('disagreements', 0)} conflicts)."
                    ),
                )
        elif not allow_provisional_gt2 and not readiness.get("ready_for_final_benchmark"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Live AIS 3.3 benchmark blocked until mandatory readiness gates pass: "
                + "; ".join(readiness.get("blocking_reasons") or []),
            )
    target_fids = [x.strip() for x in incident_ids.split(",") if x.strip()] if incident_ids else None
    mode_norm = str(mode).upper().strip()
    mode_u = (
        "MODE_A"
        if mode_norm in ("A", "MODE_A")
        else ("MODE_C" if mode_norm in ("C", "MODE_C", "FOUR_AGENT") else "MODE_B")
    )
    eff_run_key = run_key or f"AIS32-{mode_u}-{utc_now().strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    if background:
        task_key = f"{eff_run_key}:{mode_u}"
        existing = _ACTIVE_RUN_TASKS.get(task_key)
        if existing and existing.get("task") is not None and not existing["task"].done():
            return {
                "started": False,
                "already_running": True,
                "background": True,
                "run_key": eff_run_key,
                "cohort_key": cohort_key,
                "mode": mode_u,
                "status": existing.get("queue_status", "RUNNING"),
            }

        other_active = any(
            m.get("task") is not None and not m["task"].done()
            for k, m in _ACTIVE_RUN_TASKS.items()
            if k != task_key
        )

        async def _bg_worker() -> None:
            try:
                _ACTIVE_RUN_TASKS[task_key]["queue_status"] = "WAITING_FOR_GPU_LOCK" if other_active else "RUNNING"
                async with AsyncSessionLocal() as bg_db:
                    _ACTIVE_RUN_TASKS[task_key]["queue_status"] = "RUNNING"
                    await AIS32BenchmarkService.execute_mode_run(
                        bg_db,
                        cohort_key=cohort_key,
                        mode=mode_u,
                        run_key=eff_run_key,
                        target_fids=target_fids,
                        max_incidents=max_incidents,
                        max_completion_tokens=max_completion_tokens,
                        allow_provisional_gt2=allow_provisional_gt2,
                        candidate_profile=candidate_profile,
                    )
                _ACTIVE_RUN_TASKS[task_key]["queue_status"] = "COMPLETED"
            except Exception as bg_exc:
                _ACTIVE_RUN_TASKS[task_key]["error"] = str(bg_exc)
                _ACTIVE_RUN_TASKS[task_key]["queue_status"] = "FAILED"
            finally:
                meta_cur = _ACTIVE_RUN_TASKS.get(task_key)
                if meta_cur is not None:
                    meta_cur["done"] = True
                    meta_cur["task"] = None
                _prune_completed_run_tasks()

        task = asyncio.create_task(_bg_worker())
        _ACTIVE_RUN_TASKS[task_key] = {
            "task": task,
            "run_key": eff_run_key,
            "mode": mode_u,
            "cohort_key": cohort_key,
            "started_at": utc_now().isoformat(),
            "queue_status": "QUEUED_SEQUENTIAL" if other_active else "RUNNING",
            "error": None,
        }
        return {
            "started": True,
            "background": True,
            "queued_sequentially": other_active,
            "sequential_gpu_lock_enforced": True,
            "run_key": eff_run_key,
            "cohort_key": cohort_key,
            "mode": mode_u,
            "status": "QUEUED_SEQUENTIAL" if other_active else "RUNNING",
        }
    try:
        return await AIS32BenchmarkService.execute_mode_run(
            db,
            cohort_key=cohort_key,
            mode=mode_u,
            run_key=eff_run_key,
            target_fids=target_fids,
            max_incidents=max_incidents,
            max_completion_tokens=max_completion_tokens,
            allow_provisional_gt2=allow_provisional_gt2,
            candidate_profile=candidate_profile,
        )
    except PermissionError as pe:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    except RuntimeError as re_err:
        raise HTTPException(status_code=503, detail=str(re_err))


@router.get("/runs/{run_key}/status")
async def get_ais32_run_status(
    run_key: str,
    cohort_key: Optional[str] = Query(None),
    mode: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    mode_norm_chk = None
    if mode is not None:
        ms = str(mode).upper().strip()
        mode_norm_chk = (
            "MODE_A"
            if ms in ("A", "MODE_A")
            else ("MODE_C" if ms in ("C", "MODE_C", "FOUR_AGENT") else "MODE_B")
        )
    is_bg = any(
        meta.get("run_key") == run_key
        and (mode_norm_chk is None or meta.get("mode") == mode_norm_chk)
        and meta.get("task") is not None
        and not meta["task"].done()
        for meta in _ACTIVE_RUN_TASKS.values()
    )
    status_res = await AIS32BenchmarkService.get_run_status(
        db,
        run_key=run_key,
        cohort_key=cohort_key,
        mode=mode,
        is_running_background=is_bg,
    )
    bg_errs = [
        {"mode": m_meta.get("mode"), "error": m_meta.get("error")}
        for m_meta in _ACTIVE_RUN_TASKS.values()
        if m_meta.get("run_key") == run_key and m_meta.get("error")
    ]
    if bg_errs:
        status_res["background_errors"] = bg_errs
    return status_res


@router.get("/runs/{run_key}/evaluate")
async def evaluate_ais32_run(
    run_key: str,
    mode: Optional[str] = Query(None),
    include_model_reasoning: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    try:
        return await AIS32BenchmarkService.evaluate_run(
            db, run_key=run_key, mode=mode, include_model_reasoning=include_model_reasoning
        )
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.get("/runs/{run_key}/three-way-evaluate")
async def evaluate_ais32a_three_way(
    run_key: str,
    run_key_b: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    try:
        return await AIS32BenchmarkService.evaluate_three_way_runs(db, run_key_a=run_key, run_key_b=run_key_b)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.get("/governance/decisions")
async def list_governance_decisions(
    incident_id: Optional[str] = Query(None),
    action: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_analyst),
):
    from app.models.ais32_intelligence import GovernanceDecisionRecord

    stmt = select(GovernanceDecisionRecord).order_by(desc(GovernanceDecisionRecord.created_at)).limit(limit)
    if incident_id:
        stmt = stmt.where(GovernanceDecisionRecord.incident_id == incident_id.strip())
    if action:
        stmt = stmt.where(GovernanceDecisionRecord.governance_action == action.upper().strip())
    rows = (await db.execute(stmt)).scalars().all()
    return {
        "total": len(rows),
        "items": [
            {
                "id": r.id,
                "incident_id": r.incident_id,
                "evaluation_id": r.evaluation_id,
                "raw_llm_verdict": r.raw_llm_verdict,
                "governance_action": r.governance_action,
                "governed_verdict": r.governed_verdict,
                "verdict_changed": r.verdict_changed,
                "publication_status": r.publication_status,
                "governance_reason_codes": r.governance_reason_codes,
                "unsupported_claims": r.unsupported_claims,
                "corrected_claims": r.corrected_claims,
                "material_missing_evidence": r.material_missing_evidence,
                "intelligence_package_hash": r.intelligence_package_hash,
                "model_identifier": r.model_identifier,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.get("/ais33-readiness")
async def get_ais33_readiness(
    current_user: User = Depends(get_current_active_user),
):
    return AIS32BenchmarkService.compute_ais33_holdout_plan()


@router.get("/cohorts/{cohort_key}/context-dependency-gaps")
async def get_cohort_context_and_dependency_gaps(
    cohort_key: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """
    Returns one consolidated administrative inventory of missing FortiSIEM dependencies
    and verified organizational context gaps for a development/benchmark cohort.
    """
    from app.models.analyst_feedback import BenchmarkCohort, BenchmarkCohortItem
    from app.models.rule import Rule
    from app.models.rule_versioning import RuleDependency
    from app.services.deterministic_rule_engine import extract_rule_dependencies
    from app.services.fortisiem_service import FortiSIEMService

    cohort = (
        await db.execute(select(BenchmarkCohort).where(BenchmarkCohort.cohort_key == cohort_key))
    ).scalar_one_or_none()
    if not cohort:
        raise HTTPException(status_code=404, detail=f"Cohort '{cohort_key}' not found.")

    items = (
        await db.execute(select(BenchmarkCohortItem).where(BenchmarkCohortItem.cohort_id == cohort.id))
    ).scalars().all()
    rule_ids = {str(it.rule_id) for it in items if it.rule_id}
    rules = (await db.execute(select(Rule).where(Rule.event_type.in_(rule_ids) | Rule.rule_id.in_(rule_ids)))).scalars().all()
    rule_by_key: Dict[str, Rule] = {}
    for r in rules:
        if r.event_type:
            rule_by_key[r.event_type] = r
        if r.rule_id:
            rule_by_key[r.rule_id] = r

    dep_rows = (await db.execute(select(RuleDependency))).scalars().all()
    deps_by_ident: Dict[str, List[RuleDependency]] = {}
    for d in dep_rows:
        deps_by_ident.setdefault(d.dependency_identifier, []).append(d)

    required_deps: Dict[str, List[str]] = {}
    for it in items:
        r = rule_by_key.get(str(it.rule_id))
        txt = f"{getattr(r, 'pattern_logic', '') or ''}\n{getattr(r, 'raw_rule_text', '') or ''}" if r else ""
        for ref in extract_rule_dependencies(txt):
            ident_k = ref["identifier"] if isinstance(ref, dict) else str(ref)
            required_deps.setdefault(ident_k, []).append(str(it.fortisiem_incident_id))

    resolved_list: List[Dict[str, Any]] = []
    missing_list: List[Dict[str, Any]] = []
    for ident, fids in sorted(required_deps.items()):
        alt_ident = ident[6:] if ident.startswith("Group@") else f"Group@{ident}"
        matched_rows = deps_by_ident.get(ident) or deps_by_ident.get(alt_ident) or []
        resolved_rows = [
            row for row in matched_rows
            if row.resolution_status == "RESOLVED" and row.membership_available
        ]
        primary_row = (resolved_rows[0] if resolved_rows else (matched_rows[0] if matched_rows else None))
        unique_members = sorted({
            str(m)
            for row in resolved_rows
            if isinstance(row.members_json, list)
            for m in row.members_json
        })
        app_pkgs = sorted({
            str(p)
            for row in resolved_rows
            if isinstance(getattr(row, "metadata_json", None), dict)
            for p in (row.metadata_json.get("app_packages") or [])
        })
        ver_status = (
            next(
                (
                    str(row.metadata_json.get("verification_status"))
                    for row in resolved_rows
                    if isinstance(getattr(row, "metadata_json", None), dict) and row.metadata_json.get("verification_status")
                ),
                None,
            )
            or ("VERIFIED_COMPLETE" if (unique_members or app_pkgs) else None)
        )
        scopes = sorted({str(row.organization_scope or "GLOBAL") for row in resolved_rows}) if resolved_rows else [
            primary_row.organization_scope if primary_row else "GLOBAL"
        ]
        entry = {
            "dependency_identifier": ident,
            "incident_ids": sorted(set(fids)),
            "dependency_type": primary_row.dependency_type if primary_row else "UNKNOWN",
            "resolution_status": "RESOLVED" if resolved_rows else (primary_row.resolution_status if primary_row else "UNREGISTERED"),
            "verification_status": ver_status,
            "members_count": len(unique_members),
            "app_packages_count": len(app_pkgs),
            "organization_scope": scopes[0] if len(scopes) == 1 else ", ".join(scopes),
            "organization_scopes": scopes,
        }
        if resolved_rows:
            resolved_list.append(entry)
        else:
            missing_list.append(entry)

    org_rows = (await db.execute(select(OrganizationalContextRecord))).scalars().all()
    customers = sorted({str(it.customer or "DEFAULT") for it in items})
    supervisor_status = await FortiSIEMService.check_supervisor_connectivity(timeout=4.0)
    dep_authenticity = await FortiSIEMService.verify_cohort_dependency_authenticity(db, cohort.cohort_key)
    manual_export_requirements = FortiSIEMService._build_manual_dependency_export_guide(
        [m["dependency_identifier"] for m in missing_list]
    )
    return {
        "cohort_key": cohort.cohort_key,
        "customers": customers,
        "fortisiem_supervisor_available": bool(supervisor_status.get("supervisor_available")),
        "fortisiem_supervisor_status": {
            **supervisor_status,
            "db_dependency_rows_observed": len(dep_rows),
            "resolved_cohort_dependencies": len(resolved_list),
        },
        "dependencies": {
            "required_count": len(required_deps),
            "resolved_count": len(resolved_list),
            "unresolved_count": len(missing_list),
            "resolved": resolved_list,
            "missing": missing_list,
            "authenticity_audit": dep_authenticity,
            "manual_export_requirements": manual_export_requirements,
        },
        "organizational_context": {
            "total_records_in_db": len(org_rows),
            "pending_proposed_records": sum(1 for o in org_rows if o.approval_status == "PENDING"),
            "approved_verified_records": sum(
                1 for o in org_rows if o.approval_status == "APPROVED" and o.verification_status == "VERIFIED"
            ),
            "recommended_categories": [
                {"context_type": "INTERNAL_IP_RANGE", "customers": customers},
                {"context_type": "NETWORK_ZONE", "customers": customers},
                {"context_type": "AUTHORIZED_SCANNER", "customers": customers},
                {"context_type": "ASSET_INVENTORY", "customers": customers},
                {"context_type": "APPROVED_CONFIG_CHANGE", "customers": customers},
                {"context_type": "MAINTENANCE_WINDOW", "customers": customers},
                {"context_type": "AUTHORIZED_DNS_SERVER", "customers": customers},
                {"context_type": "APPROVED_EXTERNAL_DESTINATION", "customers": customers},
                {"context_type": "AUTHORIZED_DATA_TRANSFER", "customers": customers},
                {"context_type": "CUSTOMER_EXCEPTION", "customers": customers},
                {"context_type": "SECURITY_POLICY", "customers": customers},
            ],
        },
    }


@router.get("/investigations/traces")
async def list_four_agent_investigation_traces(
    limit: int = Query(25, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Lists recent Four-Agent investigation traces strictly scoped by user tenant."""
    from app.models.four_agent import FourAgentInvestigationTrace

    stmt = select(FourAgentInvestigationTrace).order_by(desc(FourAgentInvestigationTrace.created_at)).limit(limit)
    scope = effective_tenant_scope(current_user)
    if scope is not None:
        stmt = stmt.where(FourAgentInvestigationTrace.customer == scope)
    rows = (await db.execute(stmt)).scalars().all()
    return {
        "total": len(rows),
        "operational_publication_enabled": False,
        "items": [
            {
                "trace_id": r.trace_id,
                "incident_id": r.fortisiem_incident_id,
                "customer": r.customer,
                "workflow_state": r.workflow_state,
                "execution_status": r.execution_status,
                "mode": r.mode,
                "candidate_profile": r.candidate_profile,
                "dynamic_prompt_version": r.dynamic_prompt_version,
                "retry_count": r.retry_count,
                "query_count": r.query_count,
                "total_duration_ms": r.total_duration_ms,
                "final_verdict": r.final_verdict,
                "publication_status": r.publication_status,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.get("/investigations/{incident_id}/trace")
async def get_four_agent_investigation_trace(
    incident_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Returns full stage-by-stage Four-Agent investigation trace with backend tenant enforcement."""
    from app.models.four_agent import FourAgentInvestigationTrace

    clean_id = str(incident_id).strip()
    row = (
        await db.execute(
            select(FourAgentInvestigationTrace)
            .where(FourAgentInvestigationTrace.fortisiem_incident_id == clean_id)
            .order_by(desc(FourAgentInvestigationTrace.created_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail=f"No four-agent trace found for incident '{clean_id}'.")
    enforce_customer_access(current_user, row.customer)
    return {
        "trace_id": row.trace_id,
        "incident_id": row.fortisiem_incident_id,
        "customer": row.customer,
        "workflow_state": row.workflow_state,
        "execution_status": row.execution_status,
        "mode": row.mode,
        "candidate_profile": row.candidate_profile,
        "dynamic_prompt_version": row.dynamic_prompt_version,
        "retry_count": row.retry_count,
        "query_count": row.query_count,
        "total_duration_ms": row.total_duration_ms,
        "final_verdict": row.final_verdict,
        "publication_status": row.publication_status,
        "operational_publication_enabled": False,
        "error_summary": row.error_summary,
        "stage_traces": row.stage_traces_json,
        "understand_contract": row.understand_contract_json,
        "investigate_bundle": row.investigate_bundle_json,
        "verify_context": row.verify_context_json,
        "analyze_output": row.analyze_output_json,
        "governance_output": row.governance_output_json,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.post("/investigations/{incident_id}/run-four-agent")
async def run_four_agent_investigation_endpoint(
    incident_id: str,
    provider_type: str = Query("OPENAI_COMPATIBLE"),
    allow_live_siem_query: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_analyst),
):
    """Triggers a tenant-isolated Four-Agent investigation (operational publication remains disabled)."""
    from sqlalchemy.orm import selectinload
    from app.models.incident import Incident
    from app.services.agents.orchestrator import FourAgentOrchestrator

    clean_id = str(incident_id).strip()
    inc = (
        await db.execute(
            select(Incident)
            .where(or_(Incident.incident_id == clean_id, Incident.id == clean_id))
            .options(selectinload(Incident.events), selectinload(Incident.rule))
        )
    ).scalar_one_or_none()
    if inc is None:
        raise HTTPException(status_code=404, detail=f"Incident '{clean_id}' not found.")
    enforce_customer_access(current_user, getattr(inc, "customer", None))

    res = await FourAgentOrchestrator.execute(
        db,
        incident=inc,
        rule=inc.rule,
        mode="MODE_C",
        candidate_profile="AIS42C-CANDIDATE",
        provider_type=provider_type,
        allow_live_siem_query=allow_live_siem_query,
        verify_remote_tokenize=(provider_type == "OPENAI_COMPATIBLE"),
        persist_trace=True,
    )
    await db.commit()
    return res.model_dump(mode="json")


@router.get("/evidence-preservation/{incident_id}")
async def get_preserved_evidence_snapshot(
    incident_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Returns immediate post-ingestion preserved evidence snapshot metadata (tenant-isolated)."""
    from app.models.four_agent import EvidencePreservationSnapshot

    clean_id = str(incident_id).strip()
    snap = (
        await db.execute(
            select(EvidencePreservationSnapshot)
            .where(EvidencePreservationSnapshot.fortisiem_incident_id == clean_id)
            .order_by(desc(EvidencePreservationSnapshot.created_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    if snap is None:
        raise HTTPException(status_code=404, detail=f"No preserved evidence snapshot for incident '{clean_id}'.")
    enforce_customer_access(current_user, snap.customer)
    return {
        "id": snap.id,
        "incident_id": snap.fortisiem_incident_id,
        "customer": snap.customer,
        "snapshot_sha256": snap.snapshot_sha256,
        "raw_events_sha256": snap.raw_events_sha256,
        "rule_id": snap.rule_id,
        "rule_version_number": snap.rule_version_number,
        "rule_definition_sha256": snap.rule_definition_sha256,
        "dependency_snapshot_sha256": snap.dependency_snapshot_sha256,
        "evidence_availability_status": snap.evidence_availability_status,
        "preservation_status": snap.preservation_status,
        "raw_event_count": snap.raw_event_count,
        "correlation_window": snap.correlation_window_json,
        "provenance": snap.provenance_json,
        "created_at": snap.created_at.isoformat() if snap.created_at else None,
    }


@router.post("/evidence-preservation/recover")
async def recover_preserved_evidence_cohort(
    cohort_key: Optional[str] = Query(None),
    incident_ids: Optional[str] = Query(None),
    allow_live_siem_query: bool = Query(False),
    max_incidents: int = Query(100, ge=1, le=300),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Recovers and classifies historical evidence availability into immutable snapshots without fabricating telemetry."""
    from app.services.agents.agent_investigate import EvidencePreservationService

    fids = [x.strip() for x in incident_ids.split(",") if x.strip()] if incident_ids else None
    try:
        return await EvidencePreservationService.recover_cohort_evidence(
            db,
            cohort_key=cohort_key,
            incident_ids=fids,
            allow_live_siem_query=allow_live_siem_query,
            max_incidents=max_incidents,
        )
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.get("/manual-actions")
async def list_centralized_manual_actions(
    category: Optional[str] = Query(None),
    priority: Optional[str] = Query(None),
    status_filter: Optional[str] = Query("OPEN", alias="status"),
    customer: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Returns tenant-isolated consolidated Manual Action Center queue."""
    from app.services.manual_action_center_service import ManualActionCenterService

    try:
        return await ManualActionCenterService.list_actions(
            db,
            current_user=current_user,
            category=category,
            priority=priority,
            status_filter=status_filter,
            customer=customer,
        )
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))


@router.post("/manual-actions/reconcile")
async def reconcile_centralized_manual_actions(
    persist: bool = Query(True),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Reconciles all 7 manual decision domains and auto-resolves machine-verifiable items."""
    from app.services.manual_action_center_service import ManualActionCenterService

    return await ManualActionCenterService.reconcile_actions(
        db, actor_username=current_user.username, persist=persist
    )


@router.post("/manual-actions/{action_id}/resolve")
async def resolve_centralized_manual_action(
    action_id: str,
    req: ManualActionResolveRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Marks a manual action RESOLVED or DISMISSED with explicit evidence/audit notes."""
    from app.services.manual_action_center_service import ManualActionCenterService

    try:
        return await ManualActionCenterService.resolve_action(
            db,
            action_id=action_id,
            current_user=current_user,
            resolution_status=req.resolution_status,
            notes=req.notes,
            deployment_approval_confirmed=req.deployment_approval_confirmed,
        )
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.get("/tenant-profiles")
async def list_tenant_profiles(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    from app.services.tenant_environment_profile_service import TenantEnvironmentProfileService
    if not is_platform_admin(current_user):
        require_explicit_single_tenant(current_user, allow_default=False)
    return await TenantEnvironmentProfileService.list_tenant_profiles_summary(db, current_user=current_user)


@router.get("/tenant-profiles/{customer}")
async def get_tenant_profile(
    customer: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    from app.services.tenant_environment_profile_service import TenantEnvironmentProfileService
    if not is_platform_admin(current_user):
        require_explicit_single_tenant(current_user, allow_default=False)
    try:
        return await TenantEnvironmentProfileService.get_tenant_environment_profile(
            db, customer=customer, current_user=current_user
        )
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.put("/tenant-profiles/{customer}")
async def upsert_tenant_profile(
    customer: str,
    req: TenantProfileUpsertRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    from app.services.tenant_environment_profile_service import TenantEnvironmentProfileService
    try:
        res = await TenantEnvironmentProfileService.upsert_tenant_profile(
            db,
            customer=customer,
            fortisiem_org_name=req.fortisiem_org_name,
            fortisiem_org_id=req.fortisiem_org_id,
            fortisiem_domain_verified=req.fortisiem_domain_verified,
            business_hours=req.business_hours,
            timezone_name=req.timezone_name,
            locations=req.locations,
            operational_environment=req.operational_environment,
            internal_ip_ranges=req.internal_ip_ranges,
            network_zones=req.network_zones,
            critical_assets=req.critical_assets,
            vulnerability_scanners=req.vulnerability_scanners,
            firewalls_and_edr=req.firewalls_and_edr,
            identity_accounts=req.identity_accounts,
            business_applications=req.business_applications,
            security_policies=req.security_policies,
            actor_username=current_user.username,
            actor_customer=getattr(current_user, "customer", None),
            is_admin=is_platform_admin(current_user),
        )
        CacheService.invalidate_tenant_caches(customer)
        return res
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.post("/tenant-profiles/{customer}/discover")
async def discover_tenant_environment_profile(
    customer: str,
    req: TenantDiscoveryRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    from app.services.tenant_discovery_service import TenantDiscoveryService
    try:
        res = await TenantDiscoveryService.discover_tenant_environment(
            db,
            customer=customer,
            since_timestamp=req.since_timestamp,
            allow_live_siem_poll=req.allow_live_siem_poll,
            max_incidents=req.max_incidents,
            max_events_per_incident=req.max_events_per_incident,
            max_api_requests=req.max_api_requests,
            max_proposals=req.max_proposals,
            persist=req.persist,
            actor_username=current_user.username,
        )
        CacheService.invalidate_tenant_caches(customer)
        return res
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.post("/org-context/assisted-decision")
async def decide_assisted_onboarding_endpoint(
    req: AssistedOnboardingDecisionRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    try:
        res = await OrganizationalContextService.decide_assisted_onboarding_proposal(
            db,
            decision=req.decision,
            actor_username=current_user.username,
            actor_customer=getattr(current_user, "customer", None),
            is_admin=is_platform_admin(current_user),
            record_id=req.record_id,
            action_id=req.action_id,
            selected_entities=req.selected_entities,
            reason=req.reason,
            attestation_confirmed=req.attestation_confirmed,
            evidence_type=req.evidence_type,
            authoritative_source=req.authoritative_source,
            evidence_reference=req.evidence_reference,
            valid_from=req.valid_from,
            valid_until=req.valid_until,
            allowed_targets=req.allowed_targets,
            allowed_ports=req.allowed_ports,
            allowed_rules=req.allowed_rules,
            historical_period_verified=req.historical_period_verified,
        )
        CacheService.invalidate_tenant_caches(res.get("tenant") or getattr(current_user, "customer", None))
        return res
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.get("/manual-actions/workload-optimization")
async def get_manual_actions_workload_optimization(
    customer: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    from app.services.manual_action_center_service import ManualActionCenterService
    if not is_platform_admin(current_user):
        require_explicit_single_tenant(current_user, allow_default=False)
    try:
        return await ManualActionCenterService.get_workload_optimization_summary(
            db, current_user=current_user, customer=customer
        )
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))


@router.post("/manual-actions/safe-recovery")
async def run_manual_actions_safe_recovery(
    req: TargetedRecoveryRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    from app.services.manual_action_center_service import ManualActionCenterService
    try:
        return await ManualActionCenterService.execute_safe_targeted_recovery(
            db,
            current_user=current_user,
            customer=req.customer,
            action_ids=req.action_ids,
            allow_live_siem_query=req.allow_live_siem_query,
            dry_run=req.dry_run,
        )
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))


@router.get("/manual-actions/duplicates")
async def inspect_manual_action_duplicates(
    customer: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    from app.services.manual_action_center_service import ManualActionCenterService
    try:
        return await ManualActionCenterService.inspect_duplicate_candidates(
            db, current_user=current_user, customer=customer
        )
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))


@router.post("/manual-actions/duplicates/consolidate")
async def consolidate_manual_action_duplicates(
    req: DuplicateConsolidateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    from app.services.manual_action_center_service import ManualActionCenterService
    try:
        return await ManualActionCenterService.consolidate_verified_duplicates(
            db,
            current_user=current_user,
            action_ids=req.action_ids,
            customer=req.customer,
            notes=req.notes,
            dry_run=req.dry_run,
        )
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.post("/manual-actions/batch-approve")
async def batch_approve_manual_actions(
    req: ManualActionBatchApproveRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    from app.services.manual_action_center_service import ManualActionCenterService
    try:
        return await ManualActionCenterService.safe_batch_approve_actions(
            db,
            current_user=current_user,
            action_ids=req.action_ids,
            reason=req.reason,
            attestation_confirmed=req.attestation_confirmed,
            evidence_type=req.evidence_type,
            authoritative_source=req.authoritative_source,
            evidence_reference=req.evidence_reference,
            valid_from=req.valid_from,
            valid_until=req.valid_until,
            idempotency_key=req.idempotency_key,
        )
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.post("/manual-actions/{action_id}/re-evaluate")
async def re_evaluate_manual_action_incidents(
    action_id: str,
    req: Optional[ActionReEvaluateRequest] = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_analyst),
):
    from app.services.manual_action_center_service import ManualActionCenterService
    body = req or ActionReEvaluateRequest()
    try:
        return await ManualActionCenterService.re_evaluate_affected_incidents(
            db,
            current_user=current_user,
            action_id=action_id,
            provider_type=body.provider_type,
            max_incidents=body.max_incidents,
            dry_run=body.dry_run,
        )
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.get("/manual-actions/historical-org-gaps")
async def get_historical_auto_resolved_org_gaps(
    customer: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    from app.services.manual_action_center_service import ManualActionCenterService
    try:
        return await ManualActionCenterService.classify_historical_auto_resolved_org_gaps(
            db, current_user=current_user, customer=customer
        )
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))


@router.post("/manual-actions/historical-org-gaps/reopen")
async def reopen_historical_org_gaps(
    req: HistoricalGapReopenRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    from app.services.manual_action_center_service import ManualActionCenterService
    try:
        return await ManualActionCenterService.reopen_selected_org_gaps(
            db,
            action_ids=req.action_ids,
            current_user=current_user,
            approval_reason=req.approval_reason,
        )
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
