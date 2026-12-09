"""
AIS 3.2a — Versioned Machine-Readable Verified Intelligence Package & Structured Governance Schemas.

Separates deterministic technical evidence & rule execution facts from advisory LLM reasoning
and independent application-level verdict governance.
"""

from __future__ import annotations

import hashlib
import json
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


def canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str, ensure_ascii=True).encode("utf-8")


def canonical_sha256(obj: Any) -> str:
    if isinstance(obj, str):
        return hashlib.sha256(obj.encode("utf-8")).hexdigest()
    return hashlib.sha256(canonical_json_bytes(obj)).hexdigest()


class FieldValueState(str, Enum):
    MISSING = "MISSING"
    EXPLICIT_NULL = "EXPLICIT_NULL"
    EMPTY = "EMPTY"
    ZERO = "ZERO"
    INVALID = "INVALID"
    UNVERIFIED = "UNVERIFIED"
    CONFLICTING = "CONFLICTING"
    VERIFIED = "VERIFIED"


class ThreeValuedStatus(str, Enum):
    SATISFIED = "SATISFIED"
    NOT_SATISFIED = "NOT_SATISFIED"
    UNKNOWN = "UNKNOWN"


class PopulationStatus(str, Enum):
    COMPLETE = "COMPLETE"
    INCOMPLETE = "INCOMPLETE"
    UNKNOWN = "UNKNOWN"
    CONFLICTING = "CONFLICTING"


class SemanticSupportStatus(str, Enum):
    SUPPORTED = "SUPPORTED"
    PARTIAL = "PARTIAL"
    UNSUPPORTED = "UNSUPPORTED"


class GovernanceAction(str, Enum):
    ACCEPT = "ACCEPT"
    REPAIR = "REPAIR"
    REPLACE = "REPLACE"
    HOLD = "HOLD"


class GovernedClassification(str, Enum):
    TRUE_POSITIVE = "TRUE_POSITIVE"
    FALSE_POSITIVE = "FALSE_POSITIVE"
    ANALYST_REVIEW = "ANALYST_REVIEW"
    NOT_ISSUED = "NOT_ISSUED"  # Publication blocked by HOLD


class ClaimSupportStatus(str, Enum):
    SUPPORTED = "SUPPORTED"
    CONTRADICTED = "CONTRADICTED"
    UNSUPPORTED = "UNSUPPORTED"
    GENERAL_KNOWLEDGE = "GENERAL_KNOWLEDGE"
    UNKNOWN = "UNKNOWN"


class NormalizedEventEvidence(BaseModel):
    evidence_id: str
    incident_id: str
    raw_event_ref: str
    raw_event_hash: str
    source_system: str = "FortiSIEM"
    device_identity: Optional[str] = None
    raw_event_type: Optional[str] = None
    normalized_event_type: Optional[str] = None
    normalization_mapping_provenance: str = "UNMAPPED_RAW_ONLY"
    source_ip: Optional[str] = None
    destination_ip: Optional[str] = None
    source_port: Optional[int] = None
    destination_port: Optional[int] = None
    protocol: Optional[str] = None
    destination_country: Optional[str] = None
    destination_hostname: Optional[str] = None
    website_category: Optional[str] = None
    website_category_id: Optional[str] = None
    firewall_action: Optional[str] = None
    direction: Optional[str] = None
    firewall_policy_id: Optional[str] = None
    profile: Optional[str] = None
    bytes_sent: Optional[int] = None
    bytes_received: Optional[int] = None
    device_timestamp: Optional[str] = None
    device_timestamp_epoch_ns: Optional[int] = None
    original_eventtime_ns: Optional[int] = None
    event_receive_timestamp_ms: Optional[int] = None
    timezone: Optional[str] = None
    parsing_status: str = "PARSED_OK"
    field_availability: Dict[str, FieldValueState] = Field(default_factory=dict)
    evidence_provenance: str = "SOURCE_RECORDED"
    evidence_limitations: List[str] = Field(default_factory=list)
    raw_attributes: Dict[str, Any] = Field(default_factory=dict)


class VerifiedTechnicalFact(BaseModel):
    fact_id: str
    fact_type: str
    fact_value: Any
    unit: Optional[str] = None
    evidence_references: List[str] = Field(default_factory=list)
    derivation_method: str
    verification_status: str = "VERIFIED"  # VERIFIED | UNKNOWN | CONFLICTING | UNVERIFIED
    parser_version: str = "3.2a.1"
    rule_version: Optional[str] = None


class QualifyingCountBounds(BaseModel):
    observed_event_count: int = 0
    observed_distinct_source_count: int = 0
    confirmed_qualifying_event_count: Optional[int] = None
    confirmed_qualifying_source_count: Optional[int] = None
    potentially_qualifying_event_count: int = 0
    minimum_possible_qualifying_sources: int = 0
    maximum_possible_qualifying_sources: int = 0
    required_threshold: Optional[int] = None
    threshold_operator: Optional[str] = None
    minimum_threshold_deficit: Optional[int] = None


class GroupCorrelationResult(BaseModel):
    group_key: Dict[str, Any] = Field(default_factory=dict)
    event_ids: List[str] = Field(default_factory=list)
    event_count: int = 0
    distinct_source_count: int = 0
    maximum_possible_qualifying_sources: int = 0
    confirmed_qualifying_source_count: Optional[int] = None
    window_span_ns: Optional[int] = None
    within_time_window: ThreeValuedStatus = ThreeValuedStatus.UNKNOWN
    aggregate_satisfied: ThreeValuedStatus = ThreeValuedStatus.UNKNOWN


class CorrelationExecutionResult(BaseModel):
    evaluator_version: str = "3.2a.1"
    rule_id: str
    rule_version: str = "1"
    rule_definition_hash: str = ""
    rule_semantic_support: SemanticSupportStatus = SemanticSupportStatus.SUPPORTED
    contract_approval_status: str = "PROVISIONAL"
    unsupported_operators: List[str] = Field(default_factory=list)
    unresolved_dependencies: List[str] = Field(default_factory=list)
    deterministic_status: str = "INSUFFICIENT_EVIDENCE"
    historical_version_status: Optional[str] = None
    branch_evaluations: Dict[str, ThreeValuedStatus] = Field(default_factory=dict)
    raw_compatibility_evaluations: Dict[str, ThreeValuedStatus] = Field(default_factory=dict)
    confirmed_normalized_event_filter: ThreeValuedStatus = ThreeValuedStatus.UNKNOWN
    supplied_event_rule_reproduction: ThreeValuedStatus = ThreeValuedStatus.UNKNOWN
    original_fortisiem_trigger_validity: ThreeValuedStatus = ThreeValuedStatus.UNKNOWN
    detection_objective_assessment: str = "UNRESOLVED"
    evidence_population_completeness: PopulationStatus = PopulationStatus.UNKNOWN
    qualifying_bounds: QualifyingCountBounds = Field(default_factory=QualifyingCountBounds)
    observed_destination_groups: int = 0
    group_results: List[GroupCorrelationResult] = Field(default_factory=list)
    aggregation_results: Dict[str, Any] = Field(default_factory=dict)
    time_window_seconds: Optional[int] = None
    deterministic_summary: Dict[str, Any] = Field(default_factory=dict)


class PopulationCompletenessResult(BaseModel):
    status: PopulationStatus = PopulationStatus.UNKNOWN
    supplied_raw_event_count: int = 0
    retrieved_investigation_event_count: Optional[int] = None
    original_triggering_count: Optional[int] = None
    pagination_complete: Optional[bool] = None
    truncated: bool = False
    missing_pages: List[int] = Field(default_factory=list)
    retrieval_errors: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)
    provenance_notes: List[str] = Field(default_factory=list)


class VerifiedIntelligencePackage(BaseModel):
    schema_version: str = "3.2a.1"
    incident_reference: Dict[str, Any] = Field(default_factory=dict)
    rule_reference: Dict[str, Any] = Field(default_factory=dict)
    evidence_manifest: Dict[str, Any] = Field(default_factory=dict)
    normalized_evidence: List[NormalizedEventEvidence] = Field(default_factory=list)
    verified_technical_facts: List[VerifiedTechnicalFact] = Field(default_factory=list)
    correlation_execution: CorrelationExecutionResult
    population_completeness: PopulationCompletenessResult = Field(default_factory=PopulationCompletenessResult)
    verified_organizational_context: Dict[str, Any] = Field(default_factory=dict)
    verified_security_intelligence: Dict[str, Any] = Field(default_factory=dict)
    material_unknowns: List[str] = Field(default_factory=list)
    input_conflicts: List[str] = Field(default_factory=list)
    unsupported_semantics: List[str] = Field(default_factory=list)
    analytical_stage_assessment: Dict[str, Any] = Field(default_factory=dict)
    package_integrity: Dict[str, Any] = Field(default_factory=dict)


class GovernanceAuditRecord(BaseModel):
    incident_id: str
    evaluation_id: str
    raw_llm_verdict: str
    raw_llm_response_reference: str = ""
    governance_action: GovernanceAction
    governed_verdict: GovernedClassification
    verdict_changed: bool = False
    publication_status: str = "PUBLISHED"  # PUBLISHED | NOT_ISSUED
    governance_reason_codes: List[str] = Field(default_factory=list)
    unsupported_claims: List[Dict[str, Any]] = Field(default_factory=list)
    corrected_claims: List[Dict[str, Any]] = Field(default_factory=list)
    material_missing_evidence: List[str] = Field(default_factory=list)
    repaired_explanation: Optional[str] = None
    correlation_result_reference: str = ""
    rule_contract_version: str = ""
    intelligence_package_hash: str = ""
    model_identifier: str = ""
    prompt_version: str = ""
    validator_version: str = "3.2a.1"
    governance_policy_version: str = "3.2a.1"
    created_at: str = ""
