"""
AIS 3.2 — Database Models for Dynamic Rule Contracts, Organizational Context,
and AIS 3.2 Development/Evaluation Provenance.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.datetime_utils import utc_now


class RuleContractRecord(Base):
    """Versioned, auditable Dynamic Rule Contract persisted in PostgreSQL."""

    __tablename__ = "ais32_rule_contracts"
    __table_args__ = (
        UniqueConstraint("rule_db_id", "contract_version", name="uq_ais32_rule_contract_ver"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    contract_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    contract_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    rule_db_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("rules.id", ondelete="CASCADE"), index=True, nullable=False
    )
    fortisiem_rule_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    rule_name: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    rule_definition_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    primary_archetype: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    secondary_archetype: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    mapping_rationale: Mapped[str] = mapped_column(Text, default="", nullable=False)
    approval_state: Mapped[str] = mapped_column(String(32), default="PROVISIONAL", index=True, nullable=False)
    # PROVISIONAL, VERIFICATION_PENDING, HUMAN_APPROVAL_PENDING, CERTIFIED, APPROVED, REJECTED, EXPIRED, SUPERSEDED
    lifecycle_state: Mapped[str] = mapped_column(String(40), default="PROVISIONAL", index=True, nullable=False)
    # PROVISIONAL, DETERMINISTIC_VERIFICATION, BLOCKED, MACHINE_VERIFIED, HUMAN_APPROVAL_PENDING, CERTIFIED, ELIGIBLE_MACHINE_VERIFIED, REJECTED, STALE, EXPIRED, SUPERSEDED
    risk_tier: Mapped[str] = mapped_column(String(16), default="MEDIUM", index=True, nullable=False)
    priority_tier: Mapped[str] = mapped_column(String(8), default="P3", index=True, nullable=False)
    incident_count: Mapped[int] = mapped_column(Integer, default=0, index=True, nullable=False)
    dependency_status: Mapped[str] = mapped_column(String(32), default="UNKNOWN", index=True, nullable=False)
    batch_eligible: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    equivalence_group_key: Mapped[Optional[str]] = mapped_column(String(128), index=True, nullable=True)
    verification_summary_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    stale_reason: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    contract_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    policy_provenance: Mapped[str] = mapped_column(String(64), default="RULE_INTELLIGENCE_ENGINE_V3_2", nullable=False)
    contract_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    overrides_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    reviewer: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[str] = mapped_column(String(128), default="system", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    rule = relationship("Rule")


class OrganizationalContextRecord(Base):
    """
    Authoritative PostgreSQL store for verified, tenant-scoped organizational context
    (authorized scanners, internal IP ranges, assets, maintenance windows, exceptions, etc.).
    """

    __tablename__ = "ais32_organizational_contexts"
    __table_args__ = (
        UniqueConstraint("customer", "context_type", "dedup_hash", name="uq_ais32_org_ctx_dedup"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    customer: Mapped[str] = mapped_column(String(128), default="DEFAULT", index=True, nullable=False)
    context_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    context_value: Mapped[str] = mapped_column(String(512), nullable=False)
    match_pattern: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    dedup_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source_system: Mapped[str] = mapped_column(String(128), default="MANUAL_ADMIN", nullable=False)

    verification_status: Mapped[str] = mapped_column(String(32), default="VERIFIED", index=True, nullable=False)
    # VERIFIED, UNVERIFIED, EXPIRED, REJECTED
    approval_status: Mapped[str] = mapped_column(String(32), default="PENDING", index=True, nullable=False)
    # PENDING, APPROVED, REJECTED, REVOKED
    approved_by: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    valid_from: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    valid_until: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)
    record_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    metadata_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    created_by: Mapped[str] = mapped_column(String(128), default="system", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)


class IntelligenceExecutionRecord(Base):
    """
    AIS 3.2 execution provenance record capturing Mode A/B benchmark runs,
    paired evaluations, token budgets, semantic dimensions, and validator module diagnostics.
    """

    __tablename__ = "ais32_execution_records"
    __table_args__ = (
        UniqueConstraint("run_id", "mode", "fortisiem_incident_id", name="uq_ais32_exec_run_mode_inc"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    run_key: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    cohort_key: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    mode: Mapped[str] = mapped_column(String(16), index=True, nullable=False)  # MODE_A | MODE_B
    fortisiem_incident_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    incident_db_id: Mapped[Optional[str]] = mapped_column(String(36), index=True, nullable=True)
    rule_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    archetype: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    contract_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    contract_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    policy_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    wire_prompt_sha256: Mapped[str] = mapped_column(String(64), default="", nullable=False)

    model_identifier: Mapped[str] = mapped_column(String(128), default="Qwen/Qwen3-14B-AWQ", nullable=False)
    actual_model_returned: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    inference_request_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    gpu_provenance: Mapped[str] = mapped_column(String(64), default="LIVE_SERVER2_VLLM", nullable=False)

    execution_status: Mapped[str] = mapped_column(String(32), default="COMPLETED", index=True, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    finish_reason: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)

    raw_llm_verdict: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    validated_verdict: Mapped[str] = mapped_column(String(32), default="REQUIRES_ATTENTION", nullable=False)
    effective_operational_verdict: Mapped[str] = mapped_column(String(32), default="REQUIRES_ATTENTION", nullable=False)
    validator_status: Mapped[str] = mapped_column(String(64), default="UNVERIFIED", nullable=False)
    validator_module: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    grounding_ratio: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    trust_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    semantic_dimensions_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    token_audit_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    evidence_audit_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    org_context_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    validator_detail_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    parsed_output_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    wire_system_prompt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    wire_user_content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    raw_response_text: Mapped[str] = mapped_column(Text, default="", nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class GovernanceDecisionRecord(Base):
    """
    AIS 3.2a — Immutable Governance Audit Record separating raw LLM proposal,
    deterministic correlation/intelligence package, and governed publication outcome.
    """

    __tablename__ = "ais32a_governance_decisions"
    __table_args__ = (
        UniqueConstraint("evaluation_id", name="uq_ais32a_gov_eval_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    incident_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    evaluation_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    raw_llm_verdict: Mapped[str] = mapped_column(String(32), default="INVALID", nullable=False)
    raw_llm_response_reference: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    governance_action: Mapped[str] = mapped_column(String(16), index=True, nullable=False)  # ACCEPT | REPAIR | REPLACE | HOLD
    governed_verdict: Mapped[str] = mapped_column(String(32), index=True, nullable=False)  # TRUE_POSITIVE | FALSE_POSITIVE | ANALYST_REVIEW | NOT_ISSUED
    verdict_changed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    publication_status: Mapped[str] = mapped_column(String(24), default="PUBLISHED", index=True, nullable=False)  # PUBLISHED | NOT_ISSUED

    governance_reason_codes: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    unsupported_claims: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    corrected_claims: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    material_missing_evidence: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    repaired_explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    correlation_result_reference: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    rule_contract_version: Mapped[str] = mapped_column(String(32), default="1", nullable=False)
    intelligence_package_hash: Mapped[str] = mapped_column(String(64), index=True, default="", nullable=False)
    intelligence_package_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    model_identifier: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    validator_version: Mapped[str] = mapped_column(String(32), default="3.2a.1", nullable=False)
    governance_policy_version: Mapped[str] = mapped_column(String(32), default="3.2a.1", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True, nullable=False)


class ContractBatchCertification(Base):
    """
    AIS 4.2d — Immutable audit log for risk-based batch human certification / rejection actions.
    """

    __tablename__ = "contract_batch_certifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    batch_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    archetype: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    equivalence_group_key: Mapped[Optional[str]] = mapped_column(String(128), index=True, nullable=True)
    actor_username: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)  # CERTIFY | REJECT
    selected_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    certified_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    excluded_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rule_ids_json: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    excluded_rule_ids_json: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    contract_hashes_json: Mapped[Dict[str, str]] = mapped_column(JSON, default=dict, nullable=False)
    review_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True, nullable=False)


class ManualActionItem(Base):
    """
    AIS 4.2d — Centralized tenant-isolated Manual Action Center item.
    Consolidates rule contract certifications, org authorizations, dependency gaps,
    unsupported semantics, GT conflicts, missing evidence, and deployment gates.
    """

    __tablename__ = "manual_action_items"
    __table_args__ = (
        UniqueConstraint("customer", "dedup_key", name="uq_manual_action_tenant_dedup"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    action_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    priority: Mapped[str] = mapped_column(String(8), default="P1", index=True, nullable=False)
    customer: Mapped[str] = mapped_column(String(128), default="GLOBAL", index=True, nullable=False)
    dedup_key: Mapped[str] = mapped_column(String(128), index=True, nullable=False)

    title: Mapped[str] = mapped_column(String(256), nullable=False)
    blocking_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    required_evidence: Mapped[str] = mapped_column(Text, default="", nullable=False)
    recommended_resolution: Mapped[str] = mapped_column(Text, default="", nullable=False)
    responsible_role: Mapped[str] = mapped_column(String(128), default="SOC Administrator", nullable=False)
    navigation_path: Mapped[str] = mapped_column(String(256), default="/agent-intelligence-studio", nullable=False)

    affected_rules_json: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    affected_incidents_json: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    incident_coverage_impact: Mapped[int] = mapped_column(Integer, default=0, index=True, nullable=False)
    metadata_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    status: Mapped[str] = mapped_column(String(32), default="OPEN", index=True, nullable=False)
    # OPEN | AUTO_RESOLVED | RESOLVED | DISMISSED
    resolved_by: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    resolution_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    audit_history_json: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

