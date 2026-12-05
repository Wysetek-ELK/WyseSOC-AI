import os
import re
from datetime import datetime
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile, File, Form
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, desc
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models.user import User
from app.models.rule import Rule
from app.models.incident import Incident
from app.models.prompt import RulePrompt
from app.models.rule_intelligence import RuleIntelligenceSnapshot
from app.models.policy_quality import PolicyQualityAssessmentRecord
from app.models.rule_learning import RuleLearningProfile
from app.models.rule_versioning import (
    RuleImportBatch,
    RuleVersion,
    RuleDependency,
    IncidentRuleMapping,
)
from app.schemas.rule import RuleResponse, RuleDetailResponse, RuleListResponse, RuleStatsResponse
from app.schemas.fortisiem import FortiSIEMRuleSyncResponse
from app.api.deps import get_current_user, require_role
from app.services.audit_service import AuditService
from app.services.cache_service import CacheService
from app.services.fortisiem_xml_importer import FortiSIEMXmlImportService
from app.services.rule_mapping_service import RuleMappingService
from app.services.tenant_scope import apply_customer_filter, effective_tenant_scope
from app.utils.datetime_utils import to_naive_utc, utc_now

router = APIRouter(prefix="/rules", tags=["SIEM Rules"])


def _sanitize_upload_filename(raw_name: Optional[str]) -> str:
    raw_str = str(raw_name or "upload.xml").replace("\\", "/").strip()
    if ".." in raw_str.split("/"):
        raise HTTPException(status_code=400, detail="Invalid filename (path traversal rejected).")
    clean = os.path.basename(raw_str).strip()
    if not clean:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    return clean[:256]


def _allowed_org_scopes(user: User) -> Optional[List[str]]:
    cust = (getattr(user, "customer", None) or "").strip()
    if cust and cust.upper() != "GLOBAL":
        return ["GLOBAL", cust]
    if user.role == "Administrator":
        return None
    return ["GLOBAL"]


def _enforce_org_scope_access(user: User, target_scope: str) -> str:
    scope = (target_scope or "GLOBAL").strip() or "GLOBAL"
    allowed = _allowed_org_scopes(user)
    if allowed is not None and scope not in allowed:
        raise HTTPException(
            status_code=403,
            detail=f"Organization isolation violation: access to scope '{scope}' is denied.",
        )
    return scope


async def _require_rule_admin(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    if current_user.role != "Administrator":
        try:
            await AuditService(db).log(
                action="RULE_ACCESS_DENIED",
                user_id=current_user.id,
                username=current_user.username,
                entity_type="RULE_MANAGEMENT",
                entity_id=request.url.path,
                details={"role": current_user.role, "method": request.method, "path": request.url.path},
                ip_address=request.client.host if request.client else None,
            )
        except Exception:
            pass
        raise HTTPException(
            status_code=403,
            detail=f"Access denied. Required role: Administrator (Your role: {current_user.role})",
        )
    return current_user


class XmlPreviewJsonRequest(BaseModel):
    bundle_text: str = Field(..., description="FortiSIEM XML rule export content")
    filename: str = Field("upload.xml")
    siem_instance_id: str = Field("default")
    organization_scope: str = Field("GLOBAL")


class XmlConfirmRequest(BaseModel):
    preview_token: str = Field(..., description="Staging preview token returned by /rules/xml/preview")
    expected_file_sha256: Optional[str] = Field(None)
    organization_scope: Optional[str] = Field(None)


class DependencyResolveRequest(BaseModel):
    members: List[str] = Field(..., description="Verified list of member values (eventTypes, IPs, CIDRs, ranges, or nested Group@ refs)")
    version_or_snapshot: Optional[str] = Field(None)
    provenance: str = Field("ADMIN_VERIFIED_EXPORT")
    dependency_type: Optional[str] = Field(None)
    group_type: Optional[str] = Field(None)
    organization_scope: Optional[str] = Field(None)
    scope_resolution_policy: str = Field("UNSPECIFIED")
    source_revision: Optional[str] = Field(None)
    effective_from: Optional[datetime] = Field(None)
    effective_until: Optional[datetime] = Field(None)
    extracted_at: Optional[datetime] = Field(None)
    membership_expression: Optional[str] = Field(None)
    membership_checksum: Optional[str] = Field(None)
    approval_state: str = Field("APPROVED")
    stage_only: bool = Field(False)
    verification_status: Optional[str] = Field(None)
    app_packages: Optional[List[Any]] = Field(None)
    app_instances: Optional[List[Any]] = Field(None)
    host_ips: Optional[List[str]] = Field(None)
    nested_children: Optional[List[Any]] = Field(None)
    source_org_id: Optional[int] = Field(None)
    source_org_name: Optional[str] = Field(None)


class OfflineDependencyValidateRequest(BaseModel):
    dependency_identifier: str
    dependency_type: str = Field("REFERENCE_LIST")
    group_type: Optional[str] = Field(None)
    siem_instance_id: str = Field("default")
    organization_scope: str = Field("GLOBAL")
    scope_resolution_policy: str = Field("UNSPECIFIED")
    provenance: str = Field(...)
    source: Optional[str] = Field(None)
    members: List[str] = Field(default_factory=list)
    version_or_snapshot: Optional[str] = Field(None)
    source_revision: Optional[str] = Field(None)
    effective_from: Optional[datetime] = Field(None)
    effective_until: Optional[datetime] = Field(None)
    extracted_at: Optional[datetime] = Field(None)
    membership_expression: Optional[str] = Field(None)
    membership_checksum: Optional[str] = Field(None)
    approval_state: str = Field("PENDING")
    resolution_status: Optional[str] = Field(None)
    verification_status: Optional[str] = Field(None)
    app_packages: Optional[List[Any]] = Field(None)
    app_instances: Optional[List[Any]] = Field(None)
    host_ips: Optional[List[str]] = Field(None)
    nested_children: Optional[List[Any]] = Field(None)
    target_attributes: Optional[List[str]] = Field(None)
    strict_provenance: bool = Field(False)
    known_groups: Optional[Dict[str, Optional[List[str]]]] = Field(None)


def _compute_rule_production_readiness(
    rule: Rule,
    rp: Optional[RulePrompt],
    snap: Optional[RuleIntelligenceSnapshot],
    latest_qa: Optional[PolicyQualityAssessmentRecord],
    prof: Optional[RuleLearningProfile],
) -> tuple[str, int, int, str]:
    """Compute unified Production Readiness status, gate count, missing count, and human-readable reason."""
    versions = rp.versions if (rp and rp.versions) else []
    active_v = next((v for v in versions if v.id == rp.active_version_id), None) if (rp and rp.active_version_id) else None
    target_v = active_v or (versions[0] if versions else None)
    is_target_approved = target_v is not None and target_v.status == "APPROVED"
    is_suspended = bool(rp and getattr(rp, "ai_execution_suspended", False))
    is_revoked = any(v.status == "REVOKED" for v in versions) or bool(active_v and active_v.status == "REVOKED")

    archetype = snap.primary_archetype if snap else "UNKNOWN"
    completeness = snap.definition_status if snap else "INCOMPLETE"

    gates_passed = 0
    if latest_qa and latest_qa.gate_results:
        gates_passed = sum(
            1 for g in latest_qa.gate_results.values()
            if (g.get("status") if isinstance(g, dict) else getattr(g, "status", "")) == "PASSED"
        )
    elif is_target_approved:
        gates_passed = 8

    qa_blockers = list(latest_qa.blocking_issues) if (latest_qa and latest_qa.blocking_issues) else []
    qa_blocker_cnt = len(qa_blockers)

    ps = str(getattr(rule, "parse_status", "") or "UNPARSED").upper().strip()
    ds = str(getattr(rule, "dependency_status", "") or "UNKNOWN").upper().strip()
    src = str(getattr(rule, "source_type", "") or "UNKNOWN").upper().strip()
    has_pattern = bool((getattr(rule, "pattern_logic", "") or "").strip())

    if ps == "UNSUPPORTED":
        return (
            "BLOCKED",
            gates_passed,
            max(1, qa_blocker_cnt),
            "Unsupported correlation syntax (requires analyst review)",
        )
    if ps == "DEPENDENCY_REQUIRED" or ds == "UNRESOLVED_DEPENDENCIES":
        return (
            "BLOCKED",
            gates_passed,
            max(1, qa_blocker_cnt),
            "Unresolved external Group@/CMDB dependencies",
        )
    if ps == "PARTIALLY_SUPPORTED":
        return (
            "BLOCKED",
            gates_passed,
            max(1, qa_blocker_cnt),
            "Partially supported correlation syntax or unresolved dependencies",
        )
    if ps in ("METADATA_ONLY", "INVALID") or (ps == "UNPARSED" and src != "AUTHORITATIVE_XML" and not has_pattern):
        return (
            "INCOMPLETE",
            gates_passed,
            max(1, qa_blocker_cnt),
            "Authoritative FortiSIEM XML definition missing or unparsed",
        )

    is_incomplete = (
        archetype in ("UNKNOWN", None, "")
        or completeness in ("INCOMPLETE", "UNKNOWN")
        or any("G1" in str(b) or "DEFINITION" in str(b) for b in qa_blockers)
    )

    if is_incomplete:
        reason = str(qa_blockers[0]) if qa_blockers else "Rule intelligence snapshot or G1 definition incomplete"
        return "INCOMPLETE", gates_passed, max(1, qa_blocker_cnt), reason
    if is_suspended or is_revoked:
        reason = getattr(rp, "suspension_reason", None) or "AI execution suspended or policy revoked"
        return "BLOCKED", gates_passed, max(1, qa_blocker_cnt), str(reason)
    if qa_blocker_cnt > 0:
        return "BLOCKED", gates_passed, qa_blocker_cnt, str(qa_blockers[0])
    if is_target_approved and gates_passed == 8 and rule.status == "ACTIVE" and not is_suspended:
        return "ACTIVE", gates_passed, 0, "Approved policy active and enabled"
    if is_target_approved and gates_passed == 8:
        return "APPROVED", gates_passed, 0, "Approved policy (SIEM rule inactive)"
    if is_target_approved and gates_passed < 8:
        return "BLOCKED", gates_passed, max(1, 8 - gates_passed), f"Missing {8 - gates_passed} quality gate(s)"
    if (
        latest_qa
        and latest_qa.approval_eligible
        and gates_passed == 8
        and not is_incomplete
        and prof
        and prof.total_analyst_reviews >= 100
        and (getattr(prof, "wilson_lower_bound", None) or 0.0) >= 0.96
    ):
        return "READY_FOR_APPROVAL", gates_passed, 0, "All 8 gates and statistical evidence verified"
    if prof and prof.total_analyst_reviews > 0:
        return (
            "LEARNING",
            gates_passed,
            max(1, 8 - gates_passed) if gates_passed < 8 else 1,
            f"Collecting verified analyst reviews ({prof.total_analyst_reviews}/100)",
        )
    if gates_passed > 0:
        missing_g = max(0, 8 - gates_passed)
        return (
            "VALIDATING",
            gates_passed,
            missing_g if missing_g > 0 else 1,
            f"Quality validation in progress ({gates_passed}/8 gates)" if missing_g > 0 else "Awaiting analyst certification / approval",
        )
    return "INCOMPLETE", gates_passed, 1, "Policy quality validation not yet completed"


@router.get("", response_model=RuleListResponse)
async def list_rules(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    search: Optional[str] = Query(None),
    severity: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    parse_status: Optional[str] = Query(None),
    readiness: Optional[str] = Query(None),
    organization_scope: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    allowed_scopes = _allowed_org_scopes(current_user)
    if organization_scope:
        _enforce_org_scope_access(current_user, organization_scope)

    inc_count_subq = (
        select(Incident.rule_id, func.count(Incident.id).label("inc_count"))
        .group_by(Incident.rule_id)
        .subquery()
    )

    query = select(Rule, func.coalesce(inc_count_subq.c.inc_count, 0).label("incident_count")).outerjoin(
        inc_count_subq, Rule.id == inc_count_subq.c.rule_id
    )
    count_query = select(func.count(Rule.id))

    if allowed_scopes is not None:
        query = query.where(Rule.organization_scope.in_(allowed_scopes))
        count_query = count_query.where(Rule.organization_scope.in_(allowed_scopes))
    if organization_scope:
        query = query.where(Rule.organization_scope == organization_scope.strip())
        count_query = count_query.where(Rule.organization_scope == organization_scope.strip())
    if severity:
        query = query.where(Rule.severity == severity.upper())
        count_query = count_query.where(Rule.severity == severity.upper())
    if status:
        query = query.where(Rule.status == status.upper())
        count_query = count_query.where(Rule.status == status.upper())
    if parse_status:
        ps_u = parse_status.upper().strip()
        if ps_u == "NEEDS_ATTENTION":
            attn = ["DEPENDENCY_REQUIRED", "PARTIALLY_SUPPORTED", "UNSUPPORTED", "INVALID", "METADATA_ONLY", "UNPARSED"]
            query = query.where(Rule.parse_status.in_(attn))
            count_query = count_query.where(Rule.parse_status.in_(attn))
        else:
            query = query.where(Rule.parse_status == ps_u)
            count_query = count_query.where(Rule.parse_status == ps_u)
    if search:
        st = f"%{search.strip()}%"
        search_filter = or_(
            Rule.name.ilike(st),
            Rule.rule_id.ilike(st),
            Rule.event_type.ilike(st),
            Rule.description.ilike(st),
            Rule.data_source.ilike(st),
        )
        query = query.where(search_filter)
        count_query = count_query.where(search_filter)

    total = (await db.execute(count_query)).scalar_one()

    query = query.order_by(desc(func.coalesce(inc_count_subq.c.inc_count, 0)), Rule.name)
    if not category and not readiness:
        query = query.offset((page - 1) * page_size).limit(page_size)

    rows = (await db.execute(query)).all()

    rule_ids = [rule.id for rule, _ in rows]
    prompts_map: Dict[str, RulePrompt] = {}
    snaps_map: Dict[str, RuleIntelligenceSnapshot] = {}
    qa_map: Dict[str, PolicyQualityAssessmentRecord] = {}
    profiles_map: Dict[str, RuleLearningProfile] = {}

    if rule_ids:
        p_res = await db.execute(
            select(RulePrompt).where(RulePrompt.rule_id.in_(rule_ids)).options(selectinload(RulePrompt.versions))
        )
        for rp in p_res.scalars().all():
            prompts_map[rp.rule_id] = rp

        s_res = await db.execute(
            select(RuleIntelligenceSnapshot).where(RuleIntelligenceSnapshot.rule_id.in_(rule_ids))
        )
        for snap in s_res.scalars().all():
            snaps_map[snap.rule_id] = snap

        qa_res = await db.execute(
            select(PolicyQualityAssessmentRecord)
            .where(PolicyQualityAssessmentRecord.rule_id.in_(rule_ids))
            .order_by(desc(PolicyQualityAssessmentRecord.evaluated_at))
        )
        for qa in qa_res.scalars().all():
            if qa.rule_id not in qa_map:
                qa_map[qa.rule_id] = qa

        prof_res = await db.execute(
            select(RuleLearningProfile).where(RuleLearningProfile.rule_id.in_(rule_ids))
        )
        for prof in prof_res.scalars().all():
            if prof.rule_id not in profiles_map:
                profiles_map[prof.rule_id] = prof

    items: List[RuleResponse] = []
    for rule, inc_count in rows:
        rule_cat = str((rule.parsed_metadata or {}).get("category") or "Security")
        if category and rule_cat.lower() != category.strip().lower():
            continue

        rp = prompts_map.get(rule.id)
        snap = snaps_map.get(rule.id)
        latest_qa = qa_map.get(rule.id)
        prof = profiles_map.get(rule.id)

        readiness_status, gates_passed, missing_cnt, readiness_reason = _compute_rule_production_readiness(
            rule, rp, snap, latest_qa, prof
        )

        if readiness and readiness.upper() != "ALL":
            target_r = readiness.upper().strip()
            if target_r == "BLOCKED" and readiness_status not in ("BLOCKED", "INCOMPLETE"):
                continue
            elif target_r != "BLOCKED" and readiness_status != target_r:
                continue

        items.append(
            RuleResponse(
                id=rule.id,
                rule_id=rule.rule_id,
                siem_instance_id=rule.siem_instance_id,
                organization_scope=rule.organization_scope,
                native_rule_id=rule.native_rule_id,
                source_type=rule.source_type,
                current_version_id=rule.current_version_id,
                current_version_number=rule.current_version_number,
                lifecycle_status=rule.lifecycle_status,
                parse_status=rule.parse_status,
                dependency_status=rule.dependency_status,
                execution_eligibility=rule.execution_eligibility,
                last_imported_at=rule.last_imported_at,
                name=rule.name,
                event_type=rule.event_type,
                description=rule.description,
                severity=rule.severity,
                status=rule.status,
                data_source=rule.data_source,
                detection_tech=rule.detection_tech,
                evaluation_mode=rule.evaluation_mode,
                pattern_logic=rule.pattern_logic,
                remediation=rule.remediation,
                raw_rule_text=rule.raw_rule_text,
                parsed_metadata=rule.parsed_metadata,
                incident_count=inc_count,
                production_readiness_status=readiness_status,
                gates_passed_count=gates_passed,
                missing_requirements_count=missing_cnt,
                readiness_reason=readiness_reason,
                created_at=rule.created_at,
                updated_at=rule.updated_at,
            )
        )

    if category or readiness:
        total = len(items)
        start = (page - 1) * page_size
        items = items[start : start + page_size]

    total_pages = (total + page_size - 1) // page_size if total > 0 else 1
    return RuleListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/stats", response_model=RuleStatsResponse)
async def get_rule_stats(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    scope = effective_tenant_scope(current_user)
    cache_key = CacheService.build_key(CacheService.NS_RULES_STATS, scope or "ADMIN_GLOBAL")
    cached = CacheService.get_json(cache_key)
    if cached is not None:
        return RuleStatsResponse.model_validate(cached)

    allowed_scopes = _allowed_org_scopes(current_user)
    rule_q = select(Rule.status, Rule.severity, Rule.parse_status, Rule.source_type)
    if allowed_scopes is not None:
        rule_q = rule_q.where(Rule.organization_scope.in_(allowed_scopes))
    rows = (await db.execute(rule_q)).all()

    total_rules = len(rows)
    active_rules = sum(1 for r in rows if r.status == "ACTIVE")
    inactive_rules = max(0, total_rules - active_rules)
    critical_rules = sum(1 for r in rows if r.severity == "CRITICAL")
    high_rules = sum(1 for r in rows if r.severity == "HIGH")
    medium_rules = sum(1 for r in rows if r.severity == "MEDIUM")
    low_rules = sum(1 for r in rows if r.severity == "LOW")

    executable_rules = sum(1 for r in rows if r.parse_status == "EXECUTABLE")
    authoritative_xml_rules = sum(1 for r in rows if r.source_type == "AUTHORITATIVE_XML")
    dependency_blocked_rules = sum(1 for r in rows if r.parse_status == "DEPENDENCY_REQUIRED")
    unsupported_rules = sum(1 for r in rows if r.parse_status in ("UNSUPPORTED", "PARTIALLY_SUPPORTED", "INVALID"))
    metadata_only_rules = sum(1 for r in rows if r.parse_status in ("METADATA_ONLY", "UNPARSED"))
    needs_attention_rules = total_rules - executable_rules

    inc_cov_q = await db.execute(
        apply_customer_filter(
            select(
                func.count(func.distinct(Incident.rule_id)).label("covered_rules"),
                func.count(Incident.id).label("total_incidents"),
            ).where(Incident.rule_id.is_not(None)),
            Incident.customer,
            current_user,
        )
    )
    inc_row = inc_cov_q.one()
    rules_with_incidents = inc_row.covered_rules or 0
    total_linked_incidents = inc_row.total_incidents or 0

    tot_inc = (
        await db.execute(apply_customer_filter(select(func.count(Incident.id)), Incident.customer, current_user))
    ).scalar_one() or 0
    mapping_cov = await RuleMappingService(db).get_coverage_metrics()
    mapped_inc_cnt = mapping_cov["total_incident_mapping"]["numerator"]
    cov_pct = mapping_cov["total_incident_mapping"]["pct"]

    rules_with_prompts = (await db.execute(select(func.count(func.distinct(RulePrompt.rule_id))))).scalar_one() or 0

    resp = RuleStatsResponse(
        total_rules=total_rules,
        active_rules=active_rules,
        inactive_rules=inactive_rules,
        critical_rules=critical_rules,
        high_rules=high_rules,
        medium_rules=medium_rules,
        low_rules=low_rules,
        rules_with_incidents=rules_with_incidents,
        total_linked_incidents=total_linked_incidents,
        rules_with_prompt_templates=rules_with_prompts,
        executable_rules=executable_rules,
        needs_attention_rules=needs_attention_rules,
        authoritative_xml_rules=authoritative_xml_rules,
        dependency_blocked_rules=dependency_blocked_rules,
        unsupported_rules=unsupported_rules,
        metadata_only_rules=metadata_only_rules,
        mapped_incidents_count=mapped_inc_cnt,
        total_incidents_count=tot_inc,
        incident_mapping_coverage_pct=cov_pct,
    )
    CacheService.set_json(cache_key, resp.model_dump(mode="json"), CacheService.TTL_RULES_STATS_SECONDS)
    return resp


@router.post("/xml/preview")
async def preview_xml_rules_upload(
    request: Request,
    file: Optional[UploadFile] = File(None),
    files: Optional[List[UploadFile]] = File(None),
    bundle_text: Optional[str] = Form(None),
    filename: Optional[str] = Form(None),
    siem_instance_id: str = Form("default"),
    organization_scope: str = Form("GLOBAL"),
    current_user: User = Depends(_require_rule_admin),
    db: AsyncSession = Depends(get_db),
):
    """Administrator-only: non-mutating preview of one or more FortiSIEM XML files or text payload."""
    upload_list: List[UploadFile] = []
    if files:
        upload_list.extend([f for f in files if f is not None])
    if file is not None:
        upload_list.append(file)

    raw_bytes: bytes | str
    eff_filename = filename or "upload.xml"
    eff_instance = siem_instance_id
    eff_scope = organization_scope

    if upload_list:
        _enforce_org_scope_access(current_user, eff_scope)
        file_pairs = [
            (_sanitize_upload_filename(f.filename), await f.read())
            for f in upload_list
        ]
        try:
            return await FortiSIEMXmlImportService(db).preview_xml_files(
                file_pairs,
                siem_instance_id=eff_instance,
                organization_scope=eff_scope,
                user_id=current_user.id,
                username=current_user.username,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    elif bundle_text is not None:
        eff_filename = _sanitize_upload_filename(eff_filename)
        raw_bytes = bundle_text
    else:
        try:
            body = await request.json()
            req_obj = XmlPreviewJsonRequest(**body)
            raw_bytes = req_obj.bundle_text
            eff_filename = _sanitize_upload_filename(req_obj.filename)
            eff_instance = req_obj.siem_instance_id
            eff_scope = req_obj.organization_scope
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid XML preview request: {exc}")

    _enforce_org_scope_access(current_user, eff_scope)
    try:
        return await FortiSIEMXmlImportService(db).preview_xml_import(
            raw_bytes,
            filename=eff_filename,
            siem_instance_id=eff_instance,
            organization_scope=eff_scope,
            user_id=current_user.id,
            username=current_user.username,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/xml/confirm")
async def confirm_xml_rules_import(
    request: Request,
    req: XmlConfirmRequest,
    current_user: User = Depends(_require_rule_admin),
    db: AsyncSession = Depends(get_db),
):
    """Administrator-only: confirms and commits an immutable staged XML preview payload."""
    if req.organization_scope:
        _enforce_org_scope_access(current_user, req.organization_scope)
    try:
        res_xml = await FortiSIEMXmlImportService(db).confirm_staged_import(
            req.preview_token,
            expected_file_sha256=req.expected_file_sha256,
            organization_scope=req.organization_scope,
            user_id=current_user.id,
            username=current_user.username,
            ip_address=request.client.host if request.client else None,
        )
        CacheService.invalidate_rule_intelligence_caches()
        return res_xml
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/xml/import")
async def import_xml_rules_direct(
    request: Request,
    req: XmlPreviewJsonRequest,
    current_user: User = Depends(_require_rule_admin),
    db: AsyncSession = Depends(get_db),
):
    """Administrator-only: direct transactional FortiSIEM XML import."""
    eff_filename = _sanitize_upload_filename(req.filename)
    eff_scope = _enforce_org_scope_access(current_user, req.organization_scope)
    try:
        res_xml = await FortiSIEMXmlImportService(db).commit_xml_bundle(
            req.bundle_text,
            filename=eff_filename,
            siem_instance_id=req.siem_instance_id,
            organization_scope=eff_scope,
            user_id=current_user.id,
            username=current_user.username,
            ip_address=request.client.host if request.client else None,
        )
        CacheService.invalidate_rule_intelligence_caches()
        return res_xml
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/xml/import-history")
async def list_xml_import_history(
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    allowed_scopes = _allowed_org_scopes(current_user)
    q = select(RuleImportBatch).order_by(desc(RuleImportBatch.upload_timestamp)).limit(limit)
    if allowed_scopes is not None:
        q = q.where(RuleImportBatch.organization_scope.in_(allowed_scopes))
    batches = (await db.execute(q)).scalars().all()
    return {
        "total": len(batches),
        "items": [
            {
                "id": b.id,
                "batch_code": b.batch_code,
                "filename": b.filename,
                "file_sha256": b.file_sha256,
                "siem_instance_id": b.siem_instance_id,
                "organization_scope": b.organization_scope,
                "upload_timestamp": b.upload_timestamp.isoformat() if b.upload_timestamp else None,
                "committed_at": b.committed_at.isoformat() if b.committed_at else None,
                "imported_by_username": b.imported_by_username,
                "total_detected": b.total_detected,
                "new_count": b.new_count,
                "unchanged_count": b.unchanged_count,
                "updated_count": b.updated_count,
                "metadata_upgrade_count": b.metadata_upgrade_count,
                "invalid_count": b.invalid_count,
                "unsupported_count": b.unsupported_count,
                "conflict_count": b.conflict_count,
                "dependency_warning_count": b.dependency_warning_count,
                "import_status": b.import_status,
                "summary": b.summary_json,
            }
            for b in batches
        ],
    }


@router.get("/xml/import-history/{batch_id}")
async def get_xml_import_batch_detail(
    batch_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    batch = (
        await db.execute(
            select(RuleImportBatch).where(
                or_(RuleImportBatch.id == batch_id, RuleImportBatch.batch_code == batch_id)
            )
        )
    ).scalar_one_or_none()
    if not batch:
        raise HTTPException(status_code=404, detail="Import batch not found.")
    _enforce_org_scope_access(current_user, batch.organization_scope)
    return {
        "id": batch.id,
        "batch_code": batch.batch_code,
        "filename": batch.filename,
        "file_sha256": batch.file_sha256,
        "staged_payload_sha256": batch.staged_payload_sha256,
        "siem_instance_id": batch.siem_instance_id,
        "organization_scope": batch.organization_scope,
        "upload_timestamp": batch.upload_timestamp.isoformat() if batch.upload_timestamp else None,
        "committed_at": batch.committed_at.isoformat() if batch.committed_at else None,
        "imported_by_username": batch.imported_by_username,
        "total_detected": batch.total_detected,
        "new_count": batch.new_count,
        "unchanged_count": batch.unchanged_count,
        "updated_count": batch.updated_count,
        "metadata_upgrade_count": batch.metadata_upgrade_count,
        "invalid_count": batch.invalid_count,
        "unsupported_count": batch.unsupported_count,
        "conflict_count": batch.conflict_count,
        "dependency_warning_count": batch.dependency_warning_count,
        "import_status": batch.import_status,
        "summary": batch.summary_json,
    }


@router.get("/dependencies")
async def list_rule_dependencies(
    resolution_status: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    allowed_scopes = _allowed_org_scopes(current_user)
    q = select(RuleDependency).order_by(desc(RuleDependency.referencing_rule_count), RuleDependency.dependency_identifier)
    if allowed_scopes is not None:
        q = q.where(RuleDependency.organization_scope.in_(allowed_scopes))
    if resolution_status:
        q = q.where(RuleDependency.resolution_status == resolution_status.upper())
    deps = (await db.execute(q)).scalars().all()
    return {
        "total": len(deps),
        "unresolved_input_count": sum(1 for d in deps if d.resolution_status == "UNRESOLVED"),
        "resolved_count": sum(1 for d in deps if d.resolution_status == "RESOLVED"),
        "output_only_count": sum(1 for d in deps if d.resolution_status == "OUTPUT_ONLY"),
        "items": [
            {
                "id": d.id,
                "dependency_identifier": d.dependency_identifier,
                "dependency_type": d.dependency_type,
                "group_type": getattr(d, "group_type", None),
                "siem_instance_id": d.siem_instance_id,
                "organization_scope": d.organization_scope,
                "scope_resolution_policy": getattr(d, "scope_resolution_policy", "UNSPECIFIED"),
                "source": d.source,
                "membership_available": d.membership_available,
                "members_count": len(d.members_json or []),
                "members": d.members_json,
                "membership_expression": getattr(d, "membership_expression", None),
                "version_or_snapshot": d.version_or_snapshot,
                "source_revision": getattr(d, "source_revision", None),
                "provenance": d.provenance,
                "effective_from": d.effective_from.isoformat() if getattr(d, "effective_from", None) else None,
                "effective_until": d.effective_until.isoformat() if getattr(d, "effective_until", None) else None,
                "extracted_at": d.extracted_at.isoformat() if getattr(d, "extracted_at", None) else None,
                "last_verified_at": d.last_verified_at.isoformat() if d.last_verified_at else None,
                "validation_status": getattr(d, "validation_status", "UNVALIDATED"),
                "approval_state": getattr(d, "approval_state", "PENDING"),
                "membership_checksum": getattr(d, "membership_checksum", None),
                "resolution_status": d.resolution_status,
                "verification_status": (
                    (getattr(d, "metadata_json", None) or {}).get("verification_status")
                    if isinstance(getattr(d, "metadata_json", None), dict)
                    else None
                ),
                "app_packages_count": (
                    len((getattr(d, "metadata_json", None) or {}).get("app_packages") or [])
                    if isinstance(getattr(d, "metadata_json", None), dict)
                    else 0
                ),
                "host_ips_count": (
                    len((getattr(d, "metadata_json", None) or {}).get("host_ips") or [])
                    if isinstance(getattr(d, "metadata_json", None), dict)
                    else 0
                ),
                "referencing_rule_count": d.referencing_rule_count,
                "referencing_event_types": d.referencing_event_types_json,
            }
            for d in deps
        ],
    }


@router.post("/dependencies/validate-offline")
async def validate_rule_dependency_offline(
    req: OfflineDependencyValidateRequest,
    current_user: User = Depends(_require_rule_admin),
):
    """
    Administrator-only: validates a dependency payload offline without mutating the database
    or marking any dependency resolved. Rejects synthetic test fixtures and invalid provenance/IPs/cycles.
    """
    from app.services.dependency_resolution_service import OfflineDependencyValidator

    _enforce_org_scope_access(current_user, req.organization_scope)
    allowed_scopes = _allowed_org_scopes(current_user)
    result = OfflineDependencyValidator.validate_payload(
        req.model_dump(),
        known_groups=req.known_groups,
        authorized_scopes=allowed_scopes,
        allow_synthetic=False,
        strict_provenance=req.strict_provenance,
    )
    return {
        **result,
        "persisted": False,
        "resolution_status": "UNRESOLVED",
    }


def _apply_validated_dependency_update(
    dep: RuleDependency,
    val_res: Dict[str, Any],
    item_meta: Dict[str, Any],
    now: datetime,
    *,
    source: Optional[str] = None,
) -> bool:
    """Applies validated dependency memberships & typed metadata idempotently, recording rollback snapshot history."""
    clean_members = list(val_res["canonical_members"])
    new_checksum = str(val_res["membership_checksum"])
    new_ver_status = str(val_res.get("verification_status") or "VERIFIED_COMPLETE")
    new_pkgs = list(val_res.get("app_packages") or [])
    new_host_ips = list(val_res.get("host_ips") or [])

    existing_meta = dict(getattr(dep, "metadata_json", None) or {})
    old_pkgs = list(existing_meta.get("app_packages") or [])
    old_ver_status = str(existing_meta.get("verification_status") or "")
    unchanged = (
        dep.resolution_status == "RESOLVED"
        and bool(dep.membership_available)
        and dep.membership_checksum == new_checksum
        and old_ver_status == new_ver_status
        and old_pkgs == new_pkgs
        and list(dep.members_json or []) == clean_members
        and dep.scope_resolution_policy == val_res["scope_resolution_policy"]
    )
    if unchanged:
        dep.last_verified_at = now
        return False

    history: List[Dict[str, Any]] = list(existing_meta.get("snapshot_history") or [])
    if dep.resolution_status == "RESOLVED" and dep.members_json is not None:
        history.append({
            "snapshot_version": dep.version_or_snapshot or "previous",
            "source_revision": dep.source_revision,
            "provenance": dep.provenance,
            "scope_resolution_policy": dep.scope_resolution_policy,
            "membership_checksum": dep.membership_checksum,
            "verification_status": old_ver_status or "UNVERIFIED",
            "members_json": list(dep.members_json or []),
            "app_packages": old_pkgs,
            "host_ips": list(existing_meta.get("host_ips") or []),
            "saved_at": now.isoformat(),
        })
        history = history[-10:]

    dep.dependency_type = item_meta.get("dependency_type") or dep.dependency_type
    dep.group_type = item_meta.get("group_type") or getattr(dep, "group_type", None) or dep.dependency_type
    dep.scope_resolution_policy = val_res["scope_resolution_policy"]
    if item_meta.get("membership_expression") is not None:
        dep.membership_expression = item_meta.get("membership_expression")
    dep.source_revision = item_meta.get("source_revision") or dep.source_revision
    dep.effective_from = to_naive_utc(item_meta.get("effective_from"))
    dep.effective_until = to_naive_utc(item_meta.get("effective_until"))
    if item_meta.get("extracted_at") is not None:
        dep.extracted_at = to_naive_utc(item_meta.get("extracted_at"))
    if source:
        dep.source = source
    dep.validation_status = val_res["validation_status"]
    dep.membership_checksum = new_checksum
    dep.version_or_snapshot = item_meta.get("version_or_snapshot") or now.strftime("snap-%Y%m%dT%H%M%SZ")
    dep.provenance = str(item_meta.get("provenance") or dep.provenance or "ADMIN_VERIFIED_EXPORT")
    dep.members_json = clean_members
    dep.membership_available = True
    dep.approval_state = "APPROVED"
    dep.resolution_status = "RESOLVED"
    dep.last_verified_at = now
    dep.updated_at = now

    new_meta = {
        **existing_meta,
        "verification_status": new_ver_status,
        "app_packages": new_pkgs,
        "app_package_records": list(val_res.get("app_package_records") or []),
        "app_instances": list(val_res.get("app_instances") or []),
        "host_ips": new_host_ips,
        "nested_group_refs": list(val_res.get("nested_group_refs") or []),
        "warnings": list(val_res.get("warnings") or []),
        "snapshot_history": history,
    }
    if item_meta.get("nested_children") is not None:
        new_meta["nested_children"] = list(item_meta.get("nested_children") or [])
    if item_meta.get("source_org_id") is not None:
        new_meta["source_org_id"] = item_meta.get("source_org_id")
    if item_meta.get("source_org_name") is not None:
        new_meta["source_org_name"] = item_meta.get("source_org_name")
    dep.metadata_json = new_meta
    return True


@router.post("/dependencies/{dep_id}/resolve")
async def resolve_rule_dependency(
    dep_id: str,
    req: DependencyResolveRequest,
    request: Request,
    current_user: User = Depends(_require_rule_admin),
    db: AsyncSession = Depends(get_db),
):
    """Administrator-only: validates and applies verified group/watchlist members with tenant isolation."""
    from app.services.dependency_resolution_service import (
        OfflineDependencyValidator,
        load_tenant_dependency_resolution,
    )
    from app.services.deterministic_rule_engine import RuleExpressionParser

    dep = (
        await db.execute(select(RuleDependency).where(RuleDependency.id == dep_id))
    ).scalar_one_or_none()
    if not dep:
        q_ident = select(RuleDependency).where(RuleDependency.dependency_identifier == dep_id)
        if req.organization_scope:
            q_ident = q_ident.where(RuleDependency.organization_scope == req.organization_scope.strip())
        matches = (await db.execute(q_ident.order_by(RuleDependency.organization_scope.asc()))).scalars().all()
        if len(matches) > 1:
            raise HTTPException(
                status_code=400,
                detail="Multiple tenant-scoped dependency records match this identifier; supply exact dependency UUID or organization_scope.",
            )
        dep = matches[0] if matches else None

    if not dep:
        raise HTTPException(status_code=404, detail="Dependency record not found.")
    _enforce_org_scope_access(current_user, dep.organization_scope)

    approval_u = str(req.approval_state or "APPROVED").upper().strip()
    if not req.stage_only and approval_u != "APPROVED":
        raise HTTPException(
            status_code=400,
            detail="Authoritative dependency resolution requires approval_state='APPROVED' (use stage_only=true to validate without resolving).",
        )

    # Load existing tenant-authorized resolved groups to detect nested cycles/missing children
    existing_tenant_res = await load_tenant_dependency_resolution(
        db,
        siem_instance_id=dep.siem_instance_id,
        tenant_scope=dep.organization_scope,
    )
    val_res = OfflineDependencyValidator.validate_payload(
        {
            "dependency_identifier": dep.dependency_identifier,
            "dependency_type": req.dependency_type or dep.dependency_type,
            "group_type": req.group_type or getattr(dep, "group_type", None) or dep.dependency_type,
            "siem_instance_id": dep.siem_instance_id,
            "organization_scope": dep.organization_scope,
            "scope_resolution_policy": req.scope_resolution_policy,
            "provenance": req.provenance,
            "source": dep.source,
            "members": req.members,
            "version_or_snapshot": req.version_or_snapshot,
            "source_revision": req.source_revision,
            "effective_from": req.effective_from,
            "effective_until": req.effective_until,
            "extracted_at": req.extracted_at,
            "membership_expression": req.membership_expression,
            "membership_checksum": req.membership_checksum,
            "approval_state": "PENDING" if req.stage_only else approval_u,
            "verification_status": req.verification_status,
            "app_packages": req.app_packages,
            "app_instances": req.app_instances,
            "host_ips": req.host_ips,
            "nested_children": req.nested_children,
        },
        known_groups=existing_tenant_res.resolved_map if existing_tenant_res.resolved_map else None,
        authorized_scopes=_allowed_org_scopes(current_user),
        allow_synthetic=False,
        strict_provenance=False,
    )
    if not val_res["valid"]:
        raise HTTPException(
            status_code=400,
            detail=f"Dependency validation failed: {'; '.join(val_res['errors'])}",
        )

    clean_members = val_res["canonical_members"]
    now = utc_now()
    if req.stage_only:
        dep.scope_resolution_policy = val_res["scope_resolution_policy"]
        dep.group_type = req.group_type or getattr(dep, "group_type", None) or dep.dependency_type
        dep.membership_expression = req.membership_expression
        dep.source_revision = req.source_revision
        dep.effective_from = to_naive_utc(req.effective_from)
        dep.effective_until = to_naive_utc(req.effective_until)
        dep.extracted_at = to_naive_utc(req.extracted_at)
        dep.validation_status = val_res["validation_status"]
        dep.membership_checksum = val_res["membership_checksum"]
        dep.version_or_snapshot = req.version_or_snapshot or now.strftime("snap-%Y%m%dT%H%M%SZ")
        dep.provenance = req.provenance
        dep.updated_at = now
        dep.approval_state = "PENDING"
        dep.membership_available = False
        dep.resolution_status = "UNRESOLVED"
        dep.metadata_json = {
            **(getattr(dep, "metadata_json", None) or {}),
            "staged_members_count": len(clean_members),
            "staged_checksum": val_res["membership_checksum"],
            "staged_verification_status": val_res.get("verification_status"),
            "warnings": val_res["warnings"],
        }
        await db.commit()
        return {
            "success": True,
            "staged_only": True,
            "dependency_id": dep.id,
            "dependency_identifier": dep.dependency_identifier,
            "organization_scope": dep.organization_scope,
            "validation_status": dep.validation_status,
            "approval_state": dep.approval_state,
            "resolution_status": dep.resolution_status,
            "verification_status": val_res.get("verification_status"),
            "membership_checksum": dep.membership_checksum,
            "members_count": len(clean_members),
            "rules_updated": 0,
        }

    _apply_validated_dependency_update(
        dep,
        val_res,
        {
            "dependency_type": req.dependency_type,
            "group_type": req.group_type,
            "membership_expression": req.membership_expression,
            "source_revision": req.source_revision,
            "effective_from": req.effective_from,
            "effective_until": req.effective_until,
            "extracted_at": req.extracted_at,
            "version_or_snapshot": req.version_or_snapshot,
            "provenance": req.provenance,
            "nested_children": req.nested_children,
            "source_org_id": req.source_org_id,
            "source_org_name": req.source_org_name,
        },
        now,
    )
    await db.flush()

    updated_rules = 0
    scope_cache: Dict[str, Dict[str, List[str]]] = {}
    for et in (dep.referencing_event_types_json or []):
        r_obj = (
            await db.execute(
                select(Rule).where(
                    Rule.event_type == et,
                    Rule.siem_instance_id == dep.siem_instance_id,
                )
            )
        ).scalars().first()
        if not r_obj or not r_obj.pattern_logic:
            continue
        r_scope = (r_obj.organization_scope or "GLOBAL").strip() or "GLOBAL"
        if r_scope not in scope_cache:
            t_res = await load_tenant_dependency_resolution(
                db,
                siem_instance_id=dep.siem_instance_id,
                tenant_scope=r_scope,
            )
            scope_cache[r_scope] = t_res.resolved_map
        ast = RuleExpressionParser.parse(et, r_obj.pattern_logic, resolved_dependencies=scope_cache[r_scope])
        if not ast.unsupported_operators and not ast.parse_errors and not ast.unresolved_dependencies:
            r_obj.parse_status = "EXECUTABLE"
            r_obj.dependency_status = "RESOLVED"
            r_obj.execution_eligibility = "ELIGIBLE"
            updated_rules += 1
        elif not ast.unresolved_dependencies:
            r_obj.dependency_status = "RESOLVED"

    await db.commit()

    await AuditService(db).log(
        action="RULE_DEPENDENCY_RESOLVED",
        user_id=current_user.id,
        username=current_user.username,
        entity_type="RULE_DEPENDENCY",
        entity_id=dep.id,
        details={
            "dependency_identifier": dep.dependency_identifier,
            "organization_scope": dep.organization_scope,
            "scope_resolution_policy": dep.scope_resolution_policy,
            "membership_checksum": dep.membership_checksum,
            "members_count": len(clean_members),
            "rules_updated": updated_rules,
        },
        ip_address=request.client.host if request.client else None,
    )
    CacheService.invalidate_rule_intelligence_caches()

    return {
        "success": True,
        "dependency_id": dep.id,
        "dependency_identifier": dep.dependency_identifier,
        "organization_scope": dep.organization_scope,
        "scope_resolution_policy": dep.scope_resolution_policy,
        "validation_status": dep.validation_status,
        "approval_state": dep.approval_state,
        "membership_checksum": dep.membership_checksum,
        "resolution_status": dep.resolution_status,
        "members_count": len(clean_members),
        "rules_updated": updated_rules,
    }


class DependencyBatchItem(BaseModel):
    dependency_identifier: str = Field(..., max_length=160)
    members: List[str] = Field(default_factory=list)
    dependency_type: Optional[str] = None
    group_type: Optional[str] = None
    siem_instance_id: str = "default"
    organization_scope: str = "GLOBAL"
    scope_resolution_policy: str = "GLOBAL_FALLBACK"
    provenance: str = "ADMIN_VERIFIED_EXPORT"
    version_or_snapshot: Optional[str] = None
    source_revision: Optional[str] = None
    extracted_at: Optional[datetime] = None
    effective_from: Optional[datetime] = None
    effective_until: Optional[datetime] = None
    membership_expression: Optional[str] = None
    membership_checksum: Optional[str] = None
    approval_state: str = "APPROVED"
    verification_status: Optional[str] = None
    app_packages: Optional[List[Any]] = None
    app_instances: Optional[List[Any]] = None
    host_ips: Optional[List[str]] = None
    nested_children: Optional[List[Any]] = None
    source_org_id: Optional[int] = None
    source_org_name: Optional[str] = None


class DependencyBatchImportRequest(BaseModel):
    items: List[DependencyBatchItem] = Field(default_factory=list)
    verdictum_import_items: Optional[List[DependencyBatchItem]] = None
    csv_text: Optional[str] = Field(None, max_length=500000, description="Columns: dependency_identifier,organization_scope,members_pipe_or_semicolon,provenance")
    xml_text: Optional[str] = Field(None, max_length=500000, description="FortiSIEM exported Group XML (<Group name=...><Member>...</Member></Group>)")
    organization_scope: str = "GLOBAL"
    provenance: str = "FORTISIEM_AUTHORIZED_EXPORT"
    atomic: bool = Field(True, description="Roll back entire batch if any dependency validation fails.")
    create_if_missing: bool = Field(True, description="Idempotently create missing RuleDependency rows during authoritative import.")


class DependencyRollbackRequest(BaseModel):
    target_version: Optional[str] = Field(None, description="Optional previous snapshot_version to restore; defaults to latest snapshot.")


@router.post("/dependencies/{dep_id}/rollback")
async def rollback_rule_dependency(
    dep_id: str,
    request: Request,
    req: Optional[DependencyRollbackRequest] = None,
    current_user: User = Depends(_require_rule_admin),
    db: AsyncSession = Depends(get_db),
):
    """Administrator-only: rolls back a RuleDependency to its prior verified snapshot."""
    dep = (await db.execute(select(RuleDependency).where(RuleDependency.id == dep_id))).scalar_one_or_none()
    if not dep:
        matches = (
            await db.execute(
                select(RuleDependency)
                .where(RuleDependency.dependency_identifier == dep_id)
                .order_by(RuleDependency.organization_scope.asc())
            )
        ).scalars().all()
        if len(matches) > 1:
            raise HTTPException(status_code=400, detail="Multiple tenant-scoped dependency records match; supply exact UUID.")
        dep = matches[0] if matches else None
    if not dep:
        raise HTTPException(status_code=404, detail="Dependency record not found.")
    _enforce_org_scope_access(current_user, dep.organization_scope)

    meta = dict(getattr(dep, "metadata_json", None) or {})
    history = list(meta.get("snapshot_history") or [])
    if not history:
        raise HTTPException(status_code=400, detail="No rollback snapshot history available for this dependency.")

    target_ver = req.target_version if req else None
    snap_idx = len(history) - 1
    if target_ver:
        found = [i for i, h in enumerate(history) if h.get("snapshot_version") == target_ver]
        if not found:
            raise HTTPException(status_code=404, detail=f"Snapshot version '{target_ver}' not found in rollback history.")
        snap_idx = found[-1]

    snap = history[snap_idx]
    now = utc_now()
    dep.members_json = list(snap.get("members_json") or [])
    dep.version_or_snapshot = snap.get("snapshot_version")
    dep.source_revision = snap.get("source_revision")
    dep.provenance = snap.get("provenance") or dep.provenance
    dep.scope_resolution_policy = snap.get("scope_resolution_policy") or dep.scope_resolution_policy
    dep.membership_checksum = snap.get("membership_checksum")
    dep.membership_available = True
    dep.resolution_status = "RESOLVED"
    dep.updated_at = now
    meta["verification_status"] = snap.get("verification_status") or "VERIFIED_COMPLETE"
    meta["app_packages"] = list(snap.get("app_packages") or [])
    meta["host_ips"] = list(snap.get("host_ips") or [])
    meta["snapshot_history"] = history[:snap_idx]
    dep.metadata_json = meta

    await db.commit()
    await AuditService(db).log(
        action="RULE_DEPENDENCY_ROLLED_BACK",
        user_id=current_user.id,
        username=current_user.username,
        entity_type="RULE_DEPENDENCY",
        entity_id=dep.id,
        details={
            "dependency_identifier": dep.dependency_identifier,
            "organization_scope": dep.organization_scope,
            "restored_version": dep.version_or_snapshot,
            "restored_members_count": len(dep.members_json or []),
        },
        ip_address=request.client.host if request.client else None,
    )
    CacheService.invalidate_rule_intelligence_caches()
    return {
        "success": True,
        "dependency_id": dep.id,
        "dependency_identifier": dep.dependency_identifier,
        "organization_scope": dep.organization_scope,
        "restored_version": dep.version_or_snapshot,
        "verification_status": meta["verification_status"],
        "members_count": len(dep.members_json or []),
        "membership_checksum": dep.membership_checksum,
    }


@router.post("/dependencies/import-batch")
async def import_rule_dependencies_batch(
    req: DependencyBatchImportRequest,
    request: Request,
    current_user: User = Depends(_require_rule_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Administrator-only: batch-imports verified FortiSIEM Group@/reference-list memberships from JSON, CSV,
    or safe defusedxml XML exports through OfflineDependencyValidator with tenant isolation, atomic rollback, and zero fabrication.
    """
    import csv
    import io
    import re as _re
    from app.services.dependency_resolution_service import (
        OfflineDependencyValidator,
        load_tenant_dependency_resolution,
    )

    batch_items: List[DependencyBatchItem] = list(req.items)
    if not batch_items and req.verdictum_import_items:
        batch_items.extend(req.verdictum_import_items)

    if req.csv_text and req.csv_text.strip():
        reader = csv.DictReader(io.StringIO(req.csv_text.strip()))
        for row in reader:
            ident = str(row.get("dependency_identifier") or row.get("group") or "").strip()
            if not ident:
                continue
            raw_m = str(row.get("members") or row.get("members_pipe_or_semicolon") or "").strip()
            mem_list = [x.strip() for x in _re.split(r"[|;,\s]+", raw_m) if x.strip()]
            batch_items.append(
                DependencyBatchItem(
                    dependency_identifier=ident,
                    members=mem_list,
                    dependency_type=row.get("dependency_type"),
                    organization_scope=(row.get("organization_scope") or req.organization_scope or "GLOBAL").strip(),
                    provenance=(row.get("provenance") or req.provenance or "CSV_EXPORT").strip(),
                )
            )

    if req.xml_text and req.xml_text.strip():
        if _re.search(r"<!\s*(?:DOCTYPE|ENTITY|ELEMENT|ATTLIST|NOTATION)\b", req.xml_text, _re.IGNORECASE):
            raise HTTPException(status_code=400, detail="Unsafe XML declaration rejected.")
        try:
            from defusedxml import ElementTree as DefusedET
            root = DefusedET.fromstring(
                req.xml_text.strip().encode("utf-8"),
                forbid_dtd=True,
                forbid_entities=True,
                forbid_external=True,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid XML dependency payload: {exc}")
        group_tags = ("Group", "NamedValue", "EventGroup", "DeviceGroup", "NetworkGroup", "ApplicationGroup", "group", "namedValue")
        group_elems: List[Any] = []
        if root.tag.split("}")[-1] in group_tags:
            group_elems.append(root)
        for tag in group_tags:
            group_elems.extend(root.findall(f".//{tag}"))
        seen_xml_elems = set()
        for grp in group_elems:
            if id(grp) in seen_xml_elems:
                continue
            seen_xml_elems.add(id(grp))
            gname = str(
                grp.attrib.get("name")
                or grp.attrib.get("id")
                or grp.findtext("name")
                or grp.findtext("Name")
                or ""
            ).strip()
            if not gname:
                continue
            ident = gname if gname.startswith("Group@") else f"Group@{gname}"
            mem_list: List[str] = []
            for mtag in ("Member", "member", "value", "Value", "ip", "IP", "eventType", "EventType", "item"):
                for m in grp.findall(f".//{mtag}"):
                    if m.text and str(m.text).strip():
                        mem_list.append(str(m.text).strip())
            if not mem_list and grp.attrib.get("members"):
                mem_list = [x.strip() for x in str(grp.attrib["members"]).split(",") if x.strip()]
            if not mem_list and grp.findtext("values"):
                mem_list = [x.strip() for x in _re.split(r"[,;\s]+", str(grp.findtext("values"))) if x.strip()]
            mem_list = list(dict.fromkeys(mem_list))
            batch_items.append(
                DependencyBatchItem(
                    dependency_identifier=ident,
                    members=mem_list,
                    dependency_type=str(grp.attrib.get("type") or "").strip() or None,
                    organization_scope=str(grp.attrib.get("organization_scope") or grp.attrib.get("organization") or req.organization_scope or "GLOBAL").strip(),
                    provenance=req.provenance,
                )
            )

    if not batch_items:
        raise HTTPException(status_code=400, detail="No dependency items supplied.")

    resolved_items: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    allowed_scopes = _allowed_org_scopes(current_user)
    now = utc_now()
    unchanged_count = 0

    for item in batch_items:
        eff_scope = (item.organization_scope or "GLOBAL").strip() or "GLOBAL"
        eff_siem = (item.siem_instance_id or "default").strip() or "default"
        _enforce_org_scope_access(current_user, eff_scope)
        clean_id = item.dependency_identifier.strip()
        alt_id = clean_id[6:] if clean_id.startswith("Group@") else f"Group@{clean_id}"
        dep = (
            await db.execute(
                select(RuleDependency).where(
                    RuleDependency.dependency_identifier == clean_id,
                    RuleDependency.organization_scope == eff_scope,
                    RuleDependency.siem_instance_id == eff_siem,
                )
            )
        ).scalars().first()
        if not dep:
            dep = (
                await db.execute(
                    select(RuleDependency).where(
                        RuleDependency.dependency_identifier == alt_id,
                        RuleDependency.organization_scope == eff_scope,
                        RuleDependency.siem_instance_id == eff_siem,
                    )
                )
            ).scalars().first()
        if not dep:
            if not req.create_if_missing and eff_scope == "GLOBAL":
                errors.append({"dependency_identifier": clean_id, "organization_scope": eff_scope, "error": "Matching RuleDependency record not found in DB."})
                continue
        existing_tenant_res = await load_tenant_dependency_resolution(
            db, siem_instance_id=eff_siem, tenant_scope=eff_scope
        )
        candidate_id = dep.dependency_identifier if dep else (clean_id if clean_id.startswith("Group@") else f"Group@{clean_id}")
        inferred_type = item.dependency_type or (dep.dependency_type if dep else (
            "EVENT_GROUP" if "PH_SYS_EVENT_" in clean_id
            else ("DEVICE_GROUP" if "PH_SYS_DEVICE_" in clean_id else "REFERENCE_LIST")
        ))
        val_res = OfflineDependencyValidator.validate_payload(
            {
                "dependency_identifier": candidate_id,
                "dependency_type": inferred_type,
                "group_type": item.group_type or (getattr(dep, "group_type", None) if dep else None) or inferred_type,
                "siem_instance_id": eff_siem,
                "organization_scope": eff_scope,
                "scope_resolution_policy": item.scope_resolution_policy,
                "provenance": item.provenance,
                "source": "FORTISIEM_BATCH_IMPORT",
                "members": item.members,
                "version_or_snapshot": item.version_or_snapshot or now.strftime("snap-%Y%m%dT%H%M%SZ"),
                "source_revision": item.source_revision or item.version_or_snapshot or "manual-export",
                "extracted_at": item.extracted_at or now,
                "effective_from": item.effective_from,
                "effective_until": item.effective_until,
                "membership_expression": item.membership_expression,
                "membership_checksum": item.membership_checksum,
                "approval_state": item.approval_state,
                "verification_status": item.verification_status,
                "app_packages": item.app_packages,
                "app_instances": item.app_instances,
                "host_ips": item.host_ips,
                "nested_children": item.nested_children,
            },
            known_groups=existing_tenant_res.resolved_map or None,
            authorized_scopes=allowed_scopes,
            allow_synthetic=False,
            strict_provenance=True,
        )
        if not val_res["valid"]:
            errors.append({"dependency_identifier": candidate_id, "organization_scope": eff_scope, "error": "; ".join(val_res["errors"])})
            continue

        if not dep and eff_scope != "GLOBAL":
            global_dep = (
                await db.execute(
                    select(RuleDependency).where(
                        RuleDependency.dependency_identifier.in_([clean_id, alt_id]),
                        RuleDependency.organization_scope == "GLOBAL",
                        RuleDependency.siem_instance_id == eff_siem,
                    )
                )
            ).scalars().first()
            if global_dep:
                dep = RuleDependency(
                    dependency_identifier=global_dep.dependency_identifier,
                    dependency_type=item.dependency_type or global_dep.dependency_type,
                    group_type=item.group_type or getattr(global_dep, "group_type", None) or item.dependency_type or global_dep.dependency_type,
                    siem_instance_id=eff_siem,
                    organization_scope=eff_scope,
                    referencing_rule_count=global_dep.referencing_rule_count,
                    referencing_event_types_json=list(global_dep.referencing_event_types_json or []),
                )
                db.add(dep)
        if not dep:
            if not req.create_if_missing:
                errors.append({"dependency_identifier": clean_id, "organization_scope": eff_scope, "error": "Matching RuleDependency record not found in DB."})
                continue
            dep = RuleDependency(
                dependency_identifier=candidate_id,
                dependency_type=inferred_type,
                group_type=item.group_type or inferred_type,
                siem_instance_id=eff_siem,
                organization_scope=eff_scope,
                source="FORTISIEM_BATCH_IMPORT",
                referencing_rule_count=0,
                referencing_event_types_json=[],
            )
            db.add(dep)

        changed = _apply_validated_dependency_update(
            dep,
            val_res,
            {
                "dependency_type": item.dependency_type,
                "group_type": item.group_type,
                "membership_expression": item.membership_expression,
                "source_revision": item.source_revision or item.version_or_snapshot or "manual-export",
                "effective_from": item.effective_from,
                "effective_until": item.effective_until,
                "extracted_at": item.extracted_at or now,
                "version_or_snapshot": item.version_or_snapshot or now.strftime("snap-%Y%m%dT%H%M%SZ"),
                "provenance": item.provenance,
                "nested_children": item.nested_children,
                "source_org_id": item.source_org_id,
                "source_org_name": item.source_org_name,
            },
            now,
            source="FORTISIEM_BATCH_IMPORT",
        )
        await db.flush()
        if not changed:
            unchanged_count += 1
        resolved_items.append({
            "dependency_id": dep.id,
            "dependency_identifier": dep.dependency_identifier,
            "organization_scope": dep.organization_scope,
            "verification_status": val_res.get("verification_status"),
            "members_count": len(dep.members_json or []),
            "app_packages_count": len(val_res.get("app_packages") or []),
            "membership_checksum": dep.membership_checksum,
            "unchanged": not changed,
        })

    if req.atomic and errors:
        await db.rollback()
        await AuditService(db).log(
            action="RULE_DEPENDENCY_BATCH_IMPORT_ROLLED_BACK",
            user_id=current_user.id,
            username=current_user.username,
            entity_type="RULE_DEPENDENCY",
            entity_id="batch",
            details={"rolled_back": True, "error_count": len(errors), "errors": errors[:10]},
            ip_address=request.client.host if request.client else None,
        )
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Atomic dependency batch import rolled back due to validation errors.",
                "rolled_back": True,
                "error_count": len(errors),
                "errors": errors,
            },
        )

    await db.commit()
    await AuditService(db).log(
        action="RULE_DEPENDENCY_BATCH_IMPORT",
        user_id=current_user.id,
        username=current_user.username,
        entity_type="RULE_DEPENDENCY",
        entity_id="batch",
        details={
            "resolved_count": len(resolved_items),
            "unchanged_count": unchanged_count,
            "error_count": len(errors),
        },
        ip_address=request.client.host if request.client else None,
    )
    CacheService.invalidate_rule_intelligence_caches()
    return {
        "resolved_count": len(resolved_items),
        "unchanged_count": unchanged_count,
        "error_count": len(errors),
        "rolled_back": False,
        "resolved": resolved_items,
        "errors": errors,
    }


@router.post("/reparse")
async def reparse_authoritative_rules(
    request: Request,
    current_user: User = Depends(_require_rule_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Administrator-only: idempotently refreshes Rule.parse_status, Rule.dependency_status,
    and Rule.execution_eligibility for existing AUTHORITATIVE_XML rules using the current
    RuleExpressionParser and resolved RuleDependency memberships without mutating immutable RuleVersion rows.
    """
    from app.services.dependency_resolution_service import resolve_tenant_dependencies_from_rows
    from app.services.deterministic_rule_engine import EVALUATOR_VERSION, RuleExpressionParser

    dep_rows = (
        await db.execute(select(RuleDependency).where(RuleDependency.membership_available == True))
    ).scalars().all()
    resolved_cache: Dict[tuple[str, str], Dict[str, List[str]]] = {}

    rules = (
        await db.execute(select(Rule).where(Rule.source_type == "AUTHORITATIVE_XML"))
    ).scalars().all()

    updated = 0
    breakdown: Dict[str, int] = {}
    for r in rules:
        pat = (r.pattern_logic or "").strip()
        et = (r.event_type or r.rule_id or "").strip()
        siem_id = r.siem_instance_id or "default"
        org_scope = r.organization_scope or "GLOBAL"
        cache_k = (siem_id, org_scope)
        if cache_k not in resolved_cache:
            resolved_cache[cache_k] = resolve_tenant_dependencies_from_rows(
                dep_rows,
                siem_instance_id=siem_id,
                tenant_scope=org_scope,
            ).resolved_map
        resolved_map = resolved_cache[cache_k]

        if not et or not pat:
            new_ps = "INVALID" if not et else "METADATA_ONLY"
            new_ds = "UNKNOWN"
            new_elig = "METADATA_ONLY" if et else "NOT_ELIGIBLE"
        else:
            ast = RuleExpressionParser.parse(et, pat, resolved_dependencies=resolved_map)
            if ast.unsupported_operators or (ast.parse_errors and not (ast.if_root or ast.where_aggs)):
                new_ps = "PARTIALLY_SUPPORTED" if (ast.if_root or ast.where_aggs) and ast.unsupported_operators else "UNSUPPORTED"
                new_ds = "UNRESOLVED_DEPENDENCIES" if ast.unresolved_dependencies else ("NONE_REQUIRED" if not ast.dependency_refs else "RESOLVED")
                new_elig = "BLOCKED_UNSUPPORTED_SYNTAX"
            elif ast.parse_errors:
                new_ps = "INVALID"
                new_ds = "UNRESOLVED_DEPENDENCIES" if ast.unresolved_dependencies else "NONE_REQUIRED"
                new_elig = "NOT_ELIGIBLE"
            elif ast.unresolved_dependencies:
                new_ps = "DEPENDENCY_REQUIRED"
                new_ds = "UNRESOLVED_DEPENDENCIES"
                new_elig = "BLOCKED_MISSING_DEPENDENCY"
            else:
                new_ps = "EXECUTABLE"
                new_ds = "RESOLVED" if ast.dependency_refs else "NONE_REQUIRED"
                new_elig = "ELIGIBLE"

        breakdown[new_ps] = breakdown.get(new_ps, 0) + 1
        if r.parse_status != new_ps or r.dependency_status != new_ds or r.execution_eligibility != new_elig:
            r.parse_status = new_ps
            r.dependency_status = new_ds
            r.execution_eligibility = new_elig
            meta = dict(r.parsed_metadata or {})
            meta["parse_status"] = new_ps
            meta["dependency_status"] = new_ds
            meta["execution_eligibility"] = new_elig
            meta["parser_evaluator_version"] = EVALUATOR_VERSION
            r.parsed_metadata = meta
            updated += 1

    await db.commit()
    await AuditService(db).log(
        action="RULE_REPARSE_EXECUTED",
        user_id=current_user.id,
        username=current_user.username,
        entity_type="RULE_MANAGEMENT",
        entity_id="ALL_AUTHORITATIVE_XML",
        details={
            "evaluator_version": EVALUATOR_VERSION,
            "total_reparsed": len(rules),
            "updated_count": updated,
            "status_breakdown": breakdown,
        },
        ip_address=request.client.host if request.client else None,
    )
    CacheService.invalidate_rule_intelligence_caches()
    return {
        "success": True,
        "evaluator_version": EVALUATOR_VERSION,
        "total_reparsed": len(rules),
        "updated_count": updated,
        "status_breakdown": breakdown,
    }


@router.get("/mapping/coverage")
async def get_rule_mapping_coverage(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cov = await RuleMappingService(db).get_coverage_metrics()
    mappings = (await db.execute(select(IncidentRuleMapping).order_by(desc(IncidentRuleMapping.updated_at)).limit(100))).scalars().all()
    return {
        "coverage": cov,
        "recent_mappings": [
            {
                "incident_db_id": m.incident_db_id,
                "fortisiem_incident_id": m.fortisiem_incident_id,
                "incident_event_type": m.incident_event_type,
                "resolved_rule_db_id": m.resolved_rule_db_id,
                "resolved_rule_version_number": m.resolved_rule_version_number,
                "mapping_status": m.mapping_status,
                "historical_version_status": m.historical_version_status,
                "mapping_rationale": m.mapping_rationale,
            }
            for m in mappings
        ],
    }


@router.post("/mapping/reconcile")
async def reconcile_incident_rule_mappings(
    current_user: User = Depends(_require_rule_admin),
    db: AsyncSession = Depends(get_db),
):
    return await RuleMappingService(db).reconcile_incidents()


@router.post("/sync/fortisiem", response_model=FortiSIEMRuleSyncResponse)
async def sync_rules_from_fortisiem(
    current_user: User = Depends(require_role(["Administrator", "SOC Analyst"])),
    db: AsyncSession = Depends(get_db),
):
    """
    Legacy compatibility route: synchronizes metadata from recent incidents.
    Authoritative rule definitions are managed through FortiSIEM XML imports.
    """
    from app.services.fortisiem_service import FortiSIEMService
    service = FortiSIEMService(db)
    result = await service.sync_all_rules_from_siem()
    return FortiSIEMRuleSyncResponse(**result)


@router.get("/{identifier}/versions")
async def get_rule_versions(
    identifier: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rule = (
        await db.execute(
            select(Rule).where(or_(Rule.id == identifier, Rule.rule_id == identifier, Rule.event_type == identifier))
        )
    ).scalars().first()
    if not rule:
        raise HTTPException(status_code=404, detail=f"SIEM Rule '{identifier}' not found")
    _enforce_org_scope_access(current_user, rule.organization_scope)

    vers = (
        await db.execute(
            select(RuleVersion)
            .where(RuleVersion.rule_db_id == rule.id)
            .order_by(desc(RuleVersion.version_number))
        )
    ).scalars().all()
    return {
        "rule_id": rule.id,
        "event_type": rule.event_type,
        "current_version_id": rule.current_version_id,
        "current_version_number": rule.current_version_number,
        "total_versions": len(vers),
        "versions": [
            {
                "id": v.id,
                "version_number": v.version_number,
                "is_active": v.is_active,
                "raw_artifact_sha256": v.raw_artifact_sha256,
                "canonical_definition_sha256": v.canonical_definition_sha256,
                "parse_status": v.parse_status,
                "dependency_status": v.dependency_status,
                "execution_eligibility": v.execution_eligibility,
                "severity": v.severity,
                "correlation_window_seconds": v.correlation_window_seconds,
                "mandatory_event_filters": v.mandatory_event_filters_json,
                "aggregation_conditions": v.aggregation_conditions_json,
                "grouping_attributes": v.grouping_attributes_json,
                "correlation_operators": v.correlation_operators_json,
                "global_constraints": v.global_constraints,
                "clear_conditions": v.clear_conditions_json,
                "mitre_mappings": v.mitre_mappings_json,
                "source_provenance": v.source_provenance,
                "import_timestamp": v.import_timestamp.isoformat() if v.import_timestamp else None,
                "verified_effective_timestamp": v.verified_effective_timestamp.isoformat() if v.verified_effective_timestamp else None,
                "imported_by": v.imported_by,
                "parser_version": v.parser_version,
                "original_xml": v.original_xml,
            }
            for v in vers
        ],
    }


@router.post("/{identifier}/versions/{version_id}/activate")
async def activate_rule_version_endpoint(
    identifier: str,
    version_id: str,
    request: Request,
    current_user: User = Depends(_require_rule_admin),
    db: AsyncSession = Depends(get_db),
):
    rule = (
        await db.execute(
            select(Rule).where(or_(Rule.id == identifier, Rule.rule_id == identifier, Rule.event_type == identifier))
        )
    ).scalars().first()
    if not rule:
        raise HTTPException(status_code=404, detail=f"SIEM Rule '{identifier}' not found")
    _enforce_org_scope_access(current_user, rule.organization_scope)

    try:
        return await FortiSIEMXmlImportService(db).activate_rule_version(
            identifier,
            version_id,
            user_id=current_user.id,
            username=current_user.username,
            ip_address=request.client.host if request.client else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/{identifier}", response_model=RuleDetailResponse)
async def get_rule_detail(
    identifier: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Rule).where(
        or_(Rule.id == identifier, Rule.rule_id == identifier, Rule.event_type == identifier)
    )
    rule = (await db.execute(stmt)).scalars().first()
    if not rule:
        raise HTTPException(status_code=404, detail=f"SIEM Rule '{identifier}' not found")
    _enforce_org_scope_access(current_user, rule.organization_scope)

    inc_stmt = select(func.count(Incident.id)).where(
        or_(Incident.rule_id == rule.id, Incident.event_type == rule.event_type)
    )
    inc_count = (await db.execute(inc_stmt)).scalar_one()

    vers = (
        await db.execute(
            select(RuleVersion)
            .where(RuleVersion.rule_db_id == rule.id)
            .order_by(desc(RuleVersion.version_number))
        )
    ).scalars().all()
    active_ver = next((v for v in vers if v.id == rule.current_version_id), None) or (vers[0] if vers else None)

    allowed_scopes = _allowed_org_scopes(current_user)
    dep_stmt = select(RuleDependency).where(RuleDependency.siem_instance_id == rule.siem_instance_id)
    if allowed_scopes is not None:
        dep_stmt = dep_stmt.where(RuleDependency.organization_scope.in_(allowed_scopes))
    all_deps = (
        await db.execute(dep_stmt.order_by(RuleDependency.dependency_identifier.asc(), RuleDependency.organization_scope.asc()))
    ).scalars().all()
    rule_deps = [
        {
            "id": d.id,
            "dependency_identifier": d.dependency_identifier,
            "dependency_type": d.dependency_type,
            "organization_scope": d.organization_scope,
            "scope_resolution_policy": getattr(d, "scope_resolution_policy", "UNSPECIFIED"),
            "resolution_status": d.resolution_status,
            "validation_status": getattr(d, "validation_status", "UNVALIDATED"),
            "approval_state": getattr(d, "approval_state", "PENDING"),
            "membership_available": d.membership_available,
            "members_count": len(d.members_json or []),
        }
        for d in all_deps
        if rule.event_type in (d.referencing_event_types_json or [])
    ]

    rp = (
        await db.execute(
            select(RulePrompt).where(RulePrompt.rule_id == rule.id).options(selectinload(RulePrompt.versions))
        )
    ).scalar_one_or_none()
    snap = (
        await db.execute(select(RuleIntelligenceSnapshot).where(RuleIntelligenceSnapshot.rule_id == rule.id))
    ).scalar_one_or_none()
    latest_qa = (
        await db.execute(
            select(PolicyQualityAssessmentRecord)
            .where(PolicyQualityAssessmentRecord.rule_id == rule.id)
            .order_by(desc(PolicyQualityAssessmentRecord.evaluated_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    prof = (
        await db.execute(select(RuleLearningProfile).where(RuleLearningProfile.rule_id == rule.id))
    ).scalar_one_or_none()
    readiness_status, gates_passed, missing_cnt, readiness_reason = _compute_rule_production_readiness(
        rule, rp, snap, latest_qa, prof
    )

    return RuleDetailResponse(
        id=rule.id,
        rule_id=rule.rule_id,
        siem_instance_id=rule.siem_instance_id,
        organization_scope=rule.organization_scope,
        native_rule_id=rule.native_rule_id,
        source_type=rule.source_type,
        current_version_id=rule.current_version_id,
        current_version_number=rule.current_version_number,
        lifecycle_status=rule.lifecycle_status,
        parse_status=rule.parse_status,
        dependency_status=rule.dependency_status,
        execution_eligibility=rule.execution_eligibility,
        last_imported_at=rule.last_imported_at,
        name=rule.name,
        event_type=rule.event_type,
        description=rule.description,
        severity=rule.severity,
        status=rule.status,
        data_source=rule.data_source,
        detection_tech=rule.detection_tech,
        evaluation_mode=rule.evaluation_mode,
        pattern_logic=rule.pattern_logic,
        remediation=rule.remediation,
        raw_rule_text=rule.raw_rule_text,
        parsed_metadata=rule.parsed_metadata,
        incident_count=inc_count,
        production_readiness_status=readiness_status,
        gates_passed_count=gates_passed,
        missing_requirements_count=missing_cnt,
        readiness_reason=readiness_reason,
        created_at=rule.created_at,
        updated_at=rule.updated_at,
        versions_count=len(vers),
        dependencies=rule_deps,
        active_version=(
            {
                "id": active_ver.id,
                "version_number": active_ver.version_number,
                "raw_artifact_sha256": active_ver.raw_artifact_sha256,
                "canonical_definition_sha256": active_ver.canonical_definition_sha256,
                "parse_status": active_ver.parse_status,
                "dependency_status": active_ver.dependency_status,
                "execution_eligibility": active_ver.execution_eligibility,
                "correlation_window_seconds": active_ver.correlation_window_seconds,
                "mandatory_event_filters": active_ver.mandatory_event_filters_json,
                "aggregation_conditions": active_ver.aggregation_conditions_json,
                "grouping_attributes": active_ver.grouping_attributes_json,
                "correlation_operators": active_ver.correlation_operators_json,
                "global_constraints": active_ver.global_constraints,
                "clear_conditions": active_ver.clear_conditions_json,
                "mitre_mappings": active_ver.mitre_mappings_json,
                "parsed_representation": active_ver.parsed_representation_json,
                "original_xml": active_ver.original_xml,
                "import_timestamp": active_ver.import_timestamp.isoformat() if active_ver.import_timestamp else None,
                "verified_effective_timestamp": active_ver.verified_effective_timestamp.isoformat() if active_ver.verified_effective_timestamp else None,
                "imported_by": active_ver.imported_by,
            }
            if active_ver
            else None
        ),
    )


@router.get("/{identifier}/compiled-policy")
async def get_rule_compiled_policy(
    identifier: str,
    execution_mode: str = Query("LIVE"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Returns the unified nine-section compiled investigation policy (P3-REQ-01)."""
    stmt = select(Rule).where(
        or_(Rule.id == identifier, Rule.rule_id == identifier, Rule.event_type == identifier)
    )
    rule = (await db.execute(stmt)).scalars().first()
    if not rule:
        raise HTTPException(status_code=404, detail=f"SIEM Rule '{identifier}' not found")
    _enforce_org_scope_access(current_user, rule.organization_scope)

    from app.services.prompt_studio_service import PromptStudioService
    svc = PromptStudioService(db)
    compiled = await svc.compile_active_policy(rule.id, execution_mode=execution_mode)
    return compiled.model_dump()


@router.get("/{identifier}/calibration-report")
async def get_rule_calibration_report(
    identifier: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Returns the empirical evaluation and honest calibration report for a rule (P3-REQ-07)."""
    stmt = select(Rule).where(
        or_(Rule.id == identifier, Rule.rule_id == identifier, Rule.event_type == identifier)
    )
    rule = (await db.execute(stmt)).scalars().first()
    if not rule:
        raise HTTPException(status_code=404, detail=f"SIEM Rule '{identifier}' not found")
    _enforce_org_scope_access(current_user, rule.organization_scope)

    from app.services.calibration_evaluation_service import CalibrationEvaluationService
    report = await CalibrationEvaluationService.generate_rule_calibration_report(db, rule.id)
    return report.model_dump()


class RuleDefinitionImportRequest(BaseModel):
    definition_text: str = Field(..., description="Authoritative XML or JSON rule definition content")
    format_type: str = Field("XML", description="Format: 'XML' or 'JSON'")


@router.post("/{identifier}/import-definition")
async def import_rule_definition(
    identifier: str,
    payload: RuleDefinitionImportRequest,
    request: Request,
    current_user: User = Depends(_require_rule_admin),
    db: AsyncSession = Depends(get_db),
):
    """Administrator-only: imports authoritative FortiSIEM XML/JSON rule definition."""
    from app.services.fortisiem_service import FortiSIEMService
    svc = FortiSIEMService(db)
    result = await svc.import_authoritative_rule_definition(
        rule_identifier=identifier,
        definition_text=payload.definition_text,
        format_type=payload.format_type,
        user_id=current_user.id,
        username=current_user.username,
    )
    if not result or not result.get("success"):
        raise HTTPException(status_code=400, detail="Failed to import authoritative rule definition.")
    return result


class RuleVersionEffectiveVerifyRequest(BaseModel):
    verified_effective_timestamp: str = Field(..., description="UTC ISO-8601 timestamp when rule was verified active on SIEM")
    verification_source: str = Field(..., min_length=3, max_length=128, description="Source proving historical effective date (e.g. FORTISIEM_SIEM_AUDIT)")
    evidence_note: str = Field(..., min_length=5, max_length=1000, description="Supporting justification/provenance note")


class BulkRuleVersionEffectiveVerifyRequest(BaseModel):
    rule_identifiers: List[str] = Field(..., min_length=1, max_length=200)
    verified_effective_timestamp: str = Field(..., description="UTC ISO-8601 timestamp verified active on SIEM")
    verification_source: str = Field(..., min_length=3, max_length=128)
    evidence_note: str = Field(..., min_length=5, max_length=1000)


def _parse_utc_naive(raw_ts: str):
    from datetime import datetime, timezone
    val = str(raw_ts or "").strip()
    if not val:
        raise HTTPException(status_code=400, detail="verified_effective_timestamp is required.")
    try:
        iso_v = val[:-1] + "+00:00" if val.endswith("Z") else val
        dt = datetime.fromisoformat(iso_v)
        return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid ISO-8601 timestamp '{val}': {exc}") from exc


async def _create_verified_effective_version(
    db: AsyncSession,
    rule: Rule,
    prior: "RuleVersion",
    eff_ts,
    verification_source: str,
    evidence_note: str,
    username: str,
):
    from sqlalchemy import func
    from app.models.rule_versioning import RuleVersion
    from app.services.rule_mapping_service import RuleMappingService
    from app.utils.datetime_utils import utc_now

    max_v = (
        await db.execute(
            select(func.max(RuleVersion.version_number)).where(RuleVersion.rule_db_id == rule.id)
        )
    ).scalar() or 0
    next_num = int(max_v) + 1
    existing_vers = (
        await db.execute(select(RuleVersion).where(RuleVersion.rule_db_id == rule.id))
    ).scalars().all()
    for ev in existing_vers:
        ev.is_active = False

    src_clean = re.sub(r"[^A-Za-z0-9_.:-]", "_", verification_source.strip())[:48]
    prov = f"{prior.source_provenance}|EFFECTIVE_VERIFIED:{username}:{src_clean}"[:128]
    new_rv = RuleVersion(
        rule_db_id=rule.id,
        import_batch_id=prior.import_batch_id,
        version_number=next_num,
        original_xml=prior.original_xml,
        raw_artifact_sha256=prior.raw_artifact_sha256,
        canonical_definition_sha256=prior.canonical_definition_sha256,
        parsed_representation_json=dict(prior.parsed_representation_json or {}),
        executable_ast_json=dict(prior.executable_ast_json or {}),
        description=prior.description,
        correlation_window_seconds=prior.correlation_window_seconds,
        mandatory_event_filters_json=list(prior.mandatory_event_filters_json or []),
        aggregation_conditions_json=list(prior.aggregation_conditions_json or []),
        grouping_attributes_json=list(prior.grouping_attributes_json or []),
        correlation_operators_json=list(prior.correlation_operators_json or []),
        global_constraints=prior.global_constraints,
        clear_conditions_json=list(prior.clear_conditions_json or []),
        mitre_mappings_json=dict(prior.mitre_mappings_json or {}),
        severity=prior.severity,
        source_provenance=prov,
        import_timestamp=utc_now(),
        verified_effective_timestamp=eff_ts,
        imported_by=username,
        parser_version=prior.parser_version,
        parse_status=prior.parse_status,
        dependency_status=prior.dependency_status,
        execution_eligibility=prior.execution_eligibility,
        is_active=True,
    )
    db.add(new_rv)
    await db.flush()
    rule.current_version_id = new_rv.id
    rule.current_version_number = next_num
    rule.updated_at = utc_now()
    meta = dict(rule.parsed_metadata or {})
    meta["effective_verification"] = {
        "verified_effective_timestamp": eff_ts.isoformat() + "Z",
        "verification_source": verification_source,
        "evidence_note": evidence_note,
        "verified_by": username,
        "version_number": next_num,
    }
    rule.parsed_metadata = meta
    reconciled = await RuleMappingService(db).reconcile_incidents(
        siem_instance_id=rule.siem_instance_id or "default",
        organization_scope=rule.organization_scope,
    )
    return new_rv, reconciled


@router.post("/versions/verify-effective")
async def bulk_verify_rule_versions_effective(
    payload: BulkRuleVersionEffectiveVerifyRequest,
    current_user: User = Depends(_require_rule_admin),
    db: AsyncSession = Depends(get_db),
):
    """Administrator-only: creates new immutable RuleVersions with verified_effective_timestamp and reconciles incident mappings."""
    from app.models.rule_versioning import RuleVersion

    eff_ts = _parse_utc_naive(payload.verified_effective_timestamp)
    results = []
    for ident in payload.rule_identifiers:
        clean = str(ident).strip()
        rule = (
            await db.execute(
                select(Rule).where(or_(Rule.id == clean, Rule.rule_id == clean, Rule.event_type == clean))
            )
        ).scalars().first()
        if not rule or not rule.current_version_id:
            results.append({"identifier": clean, "status": "SKIPPED_NO_VERSION"})
            continue
        prior = (
            await db.execute(select(RuleVersion).where(RuleVersion.id == rule.current_version_id))
        ).scalar_one_or_none()
        if not prior:
            results.append({"identifier": clean, "status": "SKIPPED_NO_VERSION"})
            continue
        new_rv, rec = await _create_verified_effective_version(
            db, rule, prior, eff_ts, payload.verification_source, payload.evidence_note, current_user.username
        )
        results.append({
            "identifier": clean,
            "rule_id": rule.rule_id,
            "status": "VERIFIED",
            "new_version_id": new_rv.id,
            "new_version_number": new_rv.version_number,
            "verified_effective_timestamp": eff_ts.isoformat() + "Z",
            "reconciled": rec,
        })
    await db.commit()
    return {"verified_count": sum(1 for r in results if r["status"] == "VERIFIED"), "results": results}


@router.post("/{identifier}/versions/{version_id}/verify-effective")
async def verify_rule_version_effective(
    identifier: str,
    version_id: str,
    payload: RuleVersionEffectiveVerifyRequest,
    current_user: User = Depends(_require_rule_admin),
    db: AsyncSession = Depends(get_db),
):
    """Administrator-only: creates a new immutable RuleVersion with verified_effective_timestamp and reconciles incident mappings."""
    from app.models.rule_versioning import RuleVersion

    eff_ts = _parse_utc_naive(payload.verified_effective_timestamp)
    rule = (
        await db.execute(
            select(Rule).where(or_(Rule.id == identifier, Rule.rule_id == identifier, Rule.event_type == identifier))
        )
    ).scalars().first()
    if not rule:
        raise HTTPException(status_code=404, detail=f"SIEM Rule '{identifier}' not found")
    prior = (
        await db.execute(
            select(RuleVersion).where(RuleVersion.id == version_id, RuleVersion.rule_db_id == rule.id)
        )
    ).scalar_one_or_none()
    if not prior:
        raise HTTPException(status_code=404, detail=f"RuleVersion '{version_id}' not found for rule '{identifier}'")

    new_rv, rec = await _create_verified_effective_version(
        db, rule, prior, eff_ts, payload.verification_source, payload.evidence_note, current_user.username
    )
    await db.commit()
    return {
        "rule_id": rule.rule_id,
        "prior_version_id": prior.id,
        "new_version_id": new_rv.id,
        "new_version_number": new_rv.version_number,
        "verified_effective_timestamp": eff_ts.isoformat() + "Z",
        "reconciled": rec,
    }
