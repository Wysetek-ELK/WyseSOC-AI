from typing import Optional, Dict, Any, List
from datetime import datetime
from pydantic import BaseModel


class RuleBase(BaseModel):
    rule_id: str
    name: str
    event_type: str
    description: Optional[str] = ""
    severity: Optional[str] = "MEDIUM"
    status: Optional[str] = "ACTIVE"
    data_source: Optional[str] = ""
    detection_tech: Optional[str] = ""
    evaluation_mode: Optional[str] = ""
    pattern_logic: Optional[str] = ""
    remediation: Optional[str] = ""
    raw_rule_text: Optional[str] = ""
    parsed_metadata: Optional[Dict[str, Any]] = None


class RuleCreate(RuleBase):
    pass


class RuleResponse(RuleBase):
    id: str
    siem_instance_id: Optional[str] = "default"
    organization_scope: Optional[str] = "GLOBAL"
    native_rule_id: Optional[str] = None
    source_type: Optional[str] = "UNKNOWN"
    current_version_id: Optional[str] = None
    current_version_number: Optional[int] = 0
    lifecycle_status: Optional[str] = "ACTIVE"
    parse_status: Optional[str] = "UNPARSED"
    dependency_status: Optional[str] = "UNKNOWN"
    execution_eligibility: Optional[str] = "NOT_ELIGIBLE"
    last_imported_at: Optional[datetime] = None
    incident_count: Optional[int] = 0
    production_readiness_status: Optional[str] = "INCOMPLETE"
    gates_passed_count: Optional[int] = 0
    missing_requirements_count: Optional[int] = 0
    readiness_reason: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class RuleDetailResponse(RuleResponse):
    active_version: Optional[Dict[str, Any]] = None
    dependencies: Optional[List[Dict[str, Any]]] = None
    versions_count: Optional[int] = 0


class RuleListResponse(BaseModel):
    items: List[RuleResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class RuleStatsResponse(BaseModel):
    total_rules: int = 0
    active_rules: int = 0
    inactive_rules: int = 0
    critical_rules: int = 0
    high_rules: int = 0
    medium_rules: int = 0
    low_rules: int = 0
    rules_with_incidents: int = 0
    total_linked_incidents: int = 0
    rules_with_prompt_templates: int = 0
    executable_rules: int = 0
    needs_attention_rules: int = 0
    authoritative_xml_rules: int = 0
    dependency_blocked_rules: int = 0
    unsupported_rules: int = 0
    metadata_only_rules: int = 0
    mapped_incidents_count: int = 0
    total_incidents_count: int = 0
    incident_mapping_coverage_pct: float = 0.0
