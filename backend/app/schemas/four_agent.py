"""
AIS 4.2c — Explicit Typed Input/Output Schemas for the Four-Agent Investigation Architecture.

Pipeline:
  Incident Received
    -> Agent 1 (UNDERSTAND, Deterministic) -> InvestigationRequirementsContract
    -> Agent 2 (INVESTIGATE, Tool-Driven) -> InvestigationEvidenceBundle
    -> Agent 3 (VERIFY, Deterministic) -> VerifiedInvestigationContext (or targeted AcquisitionRequest -> Agent 2)
    -> Agent 4 (ANALYZE, LLM-Assisted via Dynamic Prompt Engine) -> AgentAnalyzeOutput
    -> Independent Verdict Governance -> Governed Output (TP | FP | ANALYST_REVIEW | NOT_ISSUED)
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class WorkflowStageName(str, Enum):
    INCIDENT_RECEIVED = "INCIDENT_RECEIVED"
    UNDERSTAND = "UNDERSTAND"
    INVESTIGATE = "INVESTIGATE"
    VERIFY = "VERIFY"
    ANALYZE = "ANALYZE"
    VERDICT_GOVERNANCE = "VERDICT_GOVERNANCE"
    COMPLETED = "COMPLETED"
    ESCALATED = "ESCALATED"
    FAILED = "FAILED"


class WorkflowExecutionStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    ESCALATED = "ESCALATED"
    RETRYING = "RETRYING"
    FAILED = "FAILED"
    TIMED_OUT = "TIMED_OUT"


class IncidentCategory(str, Enum):
    SECURITY = "SECURITY"
    POLICY = "POLICY"
    OPERATIONAL = "OPERATIONAL"
    AVAILABILITY = "AVAILABILITY"


class EvidenceAvailabilityClass(str, Enum):
    """Phase D six-state historical evidence availability taxonomy + EVIDENCE_PRESENT."""

    EVIDENCE_PRESENT = "EVIDENCE_PRESENT"
    CONFIRMED_RETENTION_EXPIRY = "CONFIRMED_RETENTION_EXPIRY"
    INCORRECT_QUERY_SCOPE = "INCORRECT_QUERY_SCOPE"
    CONNECTOR_OR_PERMISSION_FAILURE = "CONNECTOR_OR_PERMISSION_FAILURE"
    EVIDENCE_NOT_RETRIEVED = "EVIDENCE_NOT_RETRIEVED"
    GENUINE_ZERO_OBSERVED_EVENTS = "GENUINE_ZERO_OBSERVED_EVENTS"
    CONFIRMED_NON_OCCURRENCE = "CONFIRMED_NON_OCCURRENCE"


class VerificationState(str, Enum):
    """Phase E six-state deterministic evidence verification taxonomy."""

    VERIFIED = "VERIFIED"
    PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
    MISSING = "MISSING"
    CONFLICTING = "CONFLICTING"
    UNAVAILABLE = "UNAVAILABLE"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class RuleConditionSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    clause_id: str
    attribute: str = ""
    operator: str = ""
    expected_values: List[str] = Field(default_factory=list)
    mandatory: bool = True
    subpattern_name: Optional[str] = None
    dependency_ref: Optional[str] = None


class InvestigationRequirementsContract(BaseModel):
    """
    Agent 1 (UNDERSTAND) deterministic output.
    Explicitly omits any preliminary verdict so subsequent investigation is never biased.
    """

    model_config = ConfigDict(extra="forbid")

    incident_id: str
    incident_db_id: Optional[str] = None
    tenant_scope: str
    tenant_valid: bool = True
    incident_timestamp_utc: Optional[str] = None

    rule_id: str
    rule_name: str = ""
    rule_version_number: Optional[int] = None
    rule_definition_sha256: str = ""
    historical_version_status: str = "HISTORICAL_RULE_VERSION_UNVERIFIED"
    certification_status: str = "PROVISIONAL"
    archetype: str = "GENERIC_UNKNOWN"
    incident_category: IncidentCategory = IncidentCategory.SECURITY

    detection_objective: str = ""
    detection_validity_vs_maliciousness_note: str = (
        "Rule trigger confirms detection pattern match only; maliciousness, policy violation, "
        "or operational failure must be established independently from verified evidence and authorization."
    )
    mandatory_conditions: List[RuleConditionSpec] = Field(default_factory=list)
    optional_conditions: List[RuleConditionSpec] = Field(default_factory=list)
    subpatterns: List[str] = Field(default_factory=list)
    subpattern_operator: Optional[str] = None
    aggregation_grouping: List[str] = Field(default_factory=list)
    threshold_requirements: Dict[str, Any] = Field(default_factory=dict)
    correlation_window_seconds: Optional[int] = None

    mandatory_evidence_requirements: List[str] = Field(default_factory=list)
    optional_evidence_requirements: List[str] = Field(default_factory=list)
    required_dependencies: List[str] = Field(default_factory=list)
    organizational_context_requirements: List[str] = Field(default_factory=list)
    relevant_investigation_tools: List[str] = Field(default_factory=list)
    applicable_verdict_criteria: Dict[str, Any] = Field(default_factory=dict)
    known_uncertainties_and_limitations: List[str] = Field(default_factory=list)
    tenant_intelligence_requirements: Dict[str, Any] = Field(default_factory=dict)
    contract_id: Optional[str] = None
    contract_hash: Optional[str] = None
    rule_specific_intelligence_available: bool = False
    correlation_summary: str = ""
    dependency_types: Dict[str, str] = Field(default_factory=dict)
    detection_vs_authorization_boundary: str = ""


class EvidenceProvenanceRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    evidence_item_id: str
    category: str  # RAW_EVENT | INCIDENT_ATTR | HISTORICAL_QUERY | RELATED_INCIDENT | ASSET | ORG_CONTEXT | DEPENDENCY | THREAT_INTEL | BASELINE
    tenant_scope: str
    source: str
    collection_time_utc: str
    applicable_event_time_utc: Optional[str] = None
    integrity_sha256: str
    reliability_limitations: List[str] = Field(default_factory=list)
    summary: str = ""


class EvidenceAcquisitionRequest(BaseModel):
    """Targeted reinvestigation request emitted by Agent 3 or Governance to Agent 2."""

    model_config = ConfigDict(extra="ignore")

    request_id: str
    requested_by: str = "AGENT_3_VERIFY"
    target_type: str  # RAW_EVENTS | DEPENDENCIES | ORG_CONTEXT | ASSET_CMDB | RELATED_INCIDENTS | BASELINE
    missing_fields: List[str] = Field(default_factory=list)
    missing_dependencies: List[str] = Field(default_factory=list)
    query_scope: Dict[str, Any] = Field(default_factory=dict)
    reason: str
    priority: str = "HIGH"


class InvestigationEvidenceBundle(BaseModel):
    """Agent 2 (INVESTIGATE) output containing acquired evidence with full provenance."""

    model_config = ConfigDict(extra="ignore")

    incident_id: str
    tenant_scope: str
    preservation_snapshot_id: Optional[str] = None
    preservation_snapshot_sha256: Optional[str] = None
    evidence_availability_class: EvidenceAvailabilityClass = EvidenceAvailabilityClass.EVIDENCE_NOT_RETRIEVED
    availability_detail: str = ""

    raw_events: List[Dict[str, Any]] = Field(default_factory=list)
    incident_attributes: Dict[str, Any] = Field(default_factory=dict)
    historical_query_results: List[Dict[str, Any]] = Field(default_factory=list)
    related_incidents: List[Dict[str, Any]] = Field(default_factory=list)
    assets_and_cmdb: List[Dict[str, Any]] = Field(default_factory=list)
    resolved_dependencies: Dict[str, List[str]] = Field(default_factory=dict)
    dependency_metadata: Dict[str, Any] = Field(default_factory=dict)
    unresolved_dependencies: List[str] = Field(default_factory=list)
    dependency_conflicts: Dict[str, str] = Field(default_factory=dict)
    organizational_context: Dict[str, Any] = Field(default_factory=dict)
    tenant_environment_summary: Dict[str, Any] = Field(default_factory=dict)
    security_policies: List[Dict[str, Any]] = Field(default_factory=list)
    change_tickets_and_maintenance: List[Dict[str, Any]] = Field(default_factory=list)
    threat_intelligence: List[Dict[str, Any]] = Field(default_factory=list)
    historical_baselines: Dict[str, Any] = Field(default_factory=dict)
    rule_provenance: Dict[str, Any] = Field(default_factory=dict)
    historical_version_status: Optional[str] = None
    rag_precedents_block: str = ""

    provenance_records: List[EvidenceProvenanceRecord] = Field(default_factory=list)
    tools_invoked: List[str] = Field(default_factory=list)
    queries_executed: int = 0
    retrieval_metadata: Dict[str, Any] = Field(default_factory=dict)
    limitations: List[str] = Field(default_factory=list)


class EvidenceVerificationItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    dimension: str
    state: VerificationState
    material: bool = True
    detail: str
    evidence_refs: List[str] = Field(default_factory=list)


class VerifiedInvestigationContext(BaseModel):
    """Agent 3 (VERIFY) deterministic output passed to Agent 4."""

    model_config = ConfigDict(extra="ignore")

    incident_id: str
    tenant_scope: str
    verification_passed: bool = False
    requires_reinvestigation: bool = False
    targeted_requests: List[EvidenceAcquisitionRequest] = Field(default_factory=list)

    dimension_results: List[EvidenceVerificationItem] = Field(default_factory=list)
    verified_count: int = 0
    partially_verified_count: int = 0
    missing_count: int = 0
    conflicting_count: int = 0
    unavailable_count: int = 0
    not_applicable_count: int = 0

    material_gaps: List[str] = Field(default_factory=list)
    non_material_gaps: List[str] = Field(default_factory=list)
    authoritative_conflicts: List[str] = Field(default_factory=list)
    unsupported_assumptions_blocked: List[str] = Field(default_factory=list)

    intelligence_package_dict: Dict[str, Any] = Field(default_factory=dict)
    intelligence_package_sha256: str = ""
    sufficiency_state: str = "INSUFFICIENT"
    supports_definitive_verdict: bool = False
    authorization_state: str = "UNKNOWN"
    context_sha256: str = ""


class AgentAnalyzeOutput(BaseModel):
    """Agent 4 (ANALYZE) required structured output schema (Phase F)."""

    model_config = ConfigDict(extra="ignore")

    proposed_verdict: str  # TRUE_POSITIVE | FALSE_POSITIVE | REQUIRES_ATTENTION
    incident_classification: str = "SECURITY_EVENT"
    detection_validity: str = "UNCONFIRMED"
    security_significance: str = "MEDIUM"
    supporting_evidence_references: List[str] = Field(default_factory=list)
    contradictory_evidence: List[str] = Field(default_factory=list)
    missing_material_evidence: List[str] = Field(default_factory=list)
    authorization_assessment: str = "UNKNOWN"
    reasoning_summary: str = ""
    proposed_confidence: float = 0.0
    escalation_requirements: List[str] = Field(default_factory=list)
    recommended_analyst_actions: List[str] = Field(default_factory=list)
    supporting_claims: List[Dict[str, Any]] = Field(default_factory=list)
    dynamic_prompt_version: str = ""
    rule_instruction_cache_key: str = ""
    raw_llm_payload: Dict[str, Any] = Field(default_factory=dict)


class StageExecutionTrace(BaseModel):
    model_config = ConfigDict(extra="ignore")

    stage: WorkflowStageName
    status: WorkflowExecutionStatus
    started_at_utc: str
    completed_at_utc: str
    duration_ms: float
    tenant_scope: str
    retry_count: int = 0
    inputs_summary: Dict[str, Any] = Field(default_factory=dict)
    outputs_summary: Dict[str, Any] = Field(default_factory=dict)
    evidence_acquired_count: int = 0
    evidence_gaps: List[str] = Field(default_factory=list)
    verification_results: Dict[str, Any] = Field(default_factory=dict)
    errors_and_recovery: List[str] = Field(default_factory=list)
    final_stage_decision: str = ""


class FourAgentWorkflowResult(BaseModel):
    """Complete end-to-end result of the Four-Agent Intelligence Orchestrator."""

    model_config = ConfigDict(extra="ignore")

    trace_id: str
    incident_id: str
    tenant_scope: str
    workflow_state: WorkflowStageName
    execution_status: WorkflowExecutionStatus
    mode: str = "MODE_C"
    candidate_profile: Optional[str] = None
    retry_count: int = 0
    query_count: int = 0
    total_duration_ms: float = 0.0

    requirements_contract: Optional[InvestigationRequirementsContract] = None
    evidence_bundle: Optional[InvestigationEvidenceBundle] = None
    verified_context: Optional[VerifiedInvestigationContext] = None
    analyze_output: Optional[AgentAnalyzeOutput] = None
    governance_decision: Dict[str, Any] = Field(default_factory=dict)
    validator_summary: Dict[str, Any] = Field(default_factory=dict)
    stage_traces: List[StageExecutionTrace] = Field(default_factory=list)

    final_verdict: str = "REQUIRES_ATTENTION"
    publication_status: str = "NOT_ISSUED"
    operational_publication_enabled: bool = False
    applied_intelligence_refs: List[Dict[str, Any]] = Field(default_factory=list)
    closure_eligibility: Dict[str, Any] = Field(default_factory=dict)
    error_summary: Optional[str] = None
