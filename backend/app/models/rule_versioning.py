"""
FSI 1.0 — Authoritative FortiSIEM XML Rule Versioning, Import Batch Provenance,
External Dependency Registry, Staging Preview, and Versioned Incident-to-Rule Mapping.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.datetime_utils import utc_now


class RuleImportBatch(Base):
    """Auditable record of each authoritative FortiSIEM XML rule import execution."""

    __tablename__ = "rule_import_batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    batch_code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    filename: Mapped[str] = mapped_column(String(256), default="upload.xml", nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    staged_payload_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    siem_instance_id: Mapped[str] = mapped_column(String(128), default="default", index=True, nullable=False)
    organization_scope: Mapped[str] = mapped_column(String(128), default="GLOBAL", index=True, nullable=False)
    upload_timestamp: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True, nullable=False)
    committed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    imported_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    imported_by_username: Mapped[str] = mapped_column(String(128), default="system", nullable=False)

    total_detected: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    new_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unchanged_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    metadata_upgrade_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    invalid_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unsupported_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    conflict_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    dependency_warning_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    import_status: Mapped[str] = mapped_column(String(32), default="COMMITTED", index=True, nullable=False)
    summary_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class RuleVersion(Base):
    """
    Immutable authoritative rule definition version.
    Once created, original XML, hashes, parsed AST, and provenance MUST NEVER be mutated.
    Only `is_active` may be toggled on explicit administrator version activation/rollback.
    """

    __tablename__ = "rule_versions"
    __table_args__ = (
        UniqueConstraint("rule_db_id", "version_number", name="uq_rule_version_rule_num"),
        Index("ix_rule_versions_rule_canon_hash", "rule_db_id", "canonical_definition_sha256"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    rule_db_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("rules.id", ondelete="CASCADE"), index=True, nullable=False
    )
    import_batch_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("rule_import_batches.id", ondelete="SET NULL"), index=True, nullable=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)

    original_xml: Mapped[str] = mapped_column(Text, nullable=False)
    raw_artifact_sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    canonical_definition_sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)

    parsed_representation_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    executable_ast_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)

    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    correlation_window_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    mandatory_event_filters_json: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    aggregation_conditions_json: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    grouping_attributes_json: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    correlation_operators_json: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    global_constraints: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    clear_conditions_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    mitre_mappings_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    severity: Mapped[str] = mapped_column(String(32), default="MEDIUM", nullable=False)

    source_provenance: Mapped[str] = mapped_column(String(64), default="AUTHORITATIVE_XML_IMPORT", nullable=False)
    import_timestamp: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    verified_effective_timestamp: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    imported_by: Mapped[str] = mapped_column(String(128), default="system", nullable=False)
    parser_version: Mapped[str] = mapped_column(String(32), default="fsi1.0", nullable=False)

    parse_status: Mapped[str] = mapped_column(String(32), default="UNPARSED", index=True, nullable=False)
    dependency_status: Mapped[str] = mapped_column(String(32), default="UNKNOWN", nullable=False)
    execution_eligibility: Mapped[str] = mapped_column(String(40), default="NOT_ELIGIBLE", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)

    rule = relationship("Rule")


_IMMUTABLE_RULE_VERSION_FIELDS = (
    "rule_db_id",
    "import_batch_id",
    "version_number",
    "original_xml",
    "raw_artifact_sha256",
    "canonical_definition_sha256",
    "parsed_representation_json",
    "executable_ast_json",
    "description",
    "correlation_window_seconds",
    "mandatory_event_filters_json",
    "aggregation_conditions_json",
    "grouping_attributes_json",
    "correlation_operators_json",
    "global_constraints",
    "clear_conditions_json",
    "mitre_mappings_json",
    "severity",
    "source_provenance",
    "import_timestamp",
    "verified_effective_timestamp",
    "imported_by",
    "parser_version",
    "parse_status",
    "dependency_status",
    "execution_eligibility",
)


@event.listens_for(RuleVersion, "before_update")
def _enforce_rule_version_immutability(mapper, connection, target):
    from sqlalchemy import inspect as sa_inspect

    state = sa_inspect(target)
    for field_name in _IMMUTABLE_RULE_VERSION_FIELDS:
        hist = state.attrs[field_name].history
        if hist.has_changes():
            raise ValueError(
                f"Immutable RuleVersion field '{field_name}' cannot be modified after creation; create a new version instead."
            )


class RuleImportStaging(Base):
    """
    Immutable staged XML payload created during import preview and verified by SHA-256
    at administrator confirmation to guarantee preview-to-commit integrity.
    """

    __tablename__ = "rule_import_staging"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    created_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    created_by_username: Mapped[str] = mapped_column(String(128), default="system", nullable=False)
    siem_instance_id: Mapped[str] = mapped_column(String(128), default="default", nullable=False)
    organization_scope: Mapped[str] = mapped_column(String(128), default="GLOBAL", nullable=False)
    filename: Mapped[str] = mapped_column(String(256), default="upload.xml", nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    raw_xml_payload: Mapped[str] = mapped_column(Text, nullable=False)
    preview_summary_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="STAGED", index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class RuleDependency(Base):
    """
    Tracks external FortiSIEM dependencies referenced by imported XML rules
    (Event Groups, Device Groups, Static/Dynamic Watchlists, CMDB Threshold Attributes).
    """

    __tablename__ = "rule_dependencies"
    __table_args__ = (
        UniqueConstraint(
            "siem_instance_id",
            "organization_scope",
            "dependency_identifier",
            name="uq_rule_dep_scope_id",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    dependency_identifier: Mapped[str] = mapped_column(String(256), index=True, nullable=False)
    dependency_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    group_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    siem_instance_id: Mapped[str] = mapped_column(String(128), default="default", index=True, nullable=False)
    organization_scope: Mapped[str] = mapped_column(String(128), default="GLOBAL", index=True, nullable=False)
    scope_resolution_policy: Mapped[str] = mapped_column(String(32), default="UNSPECIFIED", nullable=False)
    source: Mapped[str] = mapped_column(String(64), default="FORTISIEM_XML_REFERENCE", nullable=False)
    membership_available: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    members_json: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    membership_expression: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    version_or_snapshot: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    source_revision: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    provenance: Mapped[str] = mapped_column(String(128), default="UNVERIFIED_EXTERNAL_REFERENCE", nullable=False)
    effective_from: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    effective_until: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    extracted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    validation_status: Mapped[str] = mapped_column(String(32), default="UNVALIDATED", nullable=False)
    approval_state: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)
    membership_checksum: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    resolution_status: Mapped[str] = mapped_column(String(32), default="UNRESOLVED", index=True, nullable=False)
    referencing_rule_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    referencing_event_types_json: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)


class IncidentRuleMapping(Base):
    """
    Versioned incident-to-rule association table.
    Preserves historical incidents, raw logs, analyst ground truth, and prior verdict artifacts
    while tracking mapping status and historical rule version verification certainty.
    """

    __tablename__ = "incident_rule_mappings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    incident_db_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("incidents.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    fortisiem_incident_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    siem_instance_id: Mapped[str] = mapped_column(String(128), default="default", index=True, nullable=False)
    organization_scope: Mapped[str] = mapped_column(String(128), default="GLOBAL", index=True, nullable=False)
    incident_event_type: Mapped[str] = mapped_column(String(128), index=True, nullable=False)

    resolved_rule_db_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("rules.id", ondelete="SET NULL"), index=True, nullable=True
    )
    resolved_rule_version_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("rule_versions.id", ondelete="SET NULL"), index=True, nullable=True
    )
    resolved_rule_version_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    mapping_status: Mapped[str] = mapped_column(String(40), default="RULE_NOT_FOUND", index=True, nullable=False)
    historical_version_status: Mapped[str] = mapped_column(
        String(40), default="NO_AUTHORITATIVE_RULE", index=True, nullable=False
    )
    mapping_rationale: Mapped[str] = mapped_column(Text, default="", nullable=False)
    candidate_rule_ids_json: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)

    mapped_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    incident = relationship("Incident")
    rule = relationship("Rule")
    rule_version = relationship("RuleVersion")
