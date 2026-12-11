"""
AIS 4.2c — Durable Execution Trace & Immediate Evidence Preservation Database Models.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.utils.datetime_utils import utc_now


class EvidencePreservationSnapshot(Base):
    """
    Immutable tenant-scoped snapshot captured immediately after incident ingestion.
    Preserves raw events, incident attributes, rule version/hash, dependency memberships,
    correlation-window telemetry, and organizational context at incident occurrence time.
    """

    __tablename__ = "evidence_preservation_snapshots"
    __table_args__ = (
        UniqueConstraint("customer", "fortisiem_incident_id", "snapshot_sha256", name="uq_ev_pres_tenant_inc_sha"),
        Index("ix_ev_pres_customer_created", "customer", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    incident_db_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("incidents.id", ondelete="SET NULL"), index=True, nullable=True
    )
    fortisiem_incident_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    customer: Mapped[str] = mapped_column(String(128), default="DEFAULT", index=True, nullable=False)
    snapshot_sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    raw_events_sha256: Mapped[str] = mapped_column(String(64), default="", nullable=False)

    rule_id: Mapped[str] = mapped_column(String(128), default="", index=True, nullable=False)
    rule_version_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    rule_definition_sha256: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    dependency_snapshot_sha256: Mapped[str] = mapped_column(String(64), default="", nullable=False)

    evidence_availability_status: Mapped[str] = mapped_column(
        String(64), default="EVIDENCE_NOT_RETRIEVED", index=True, nullable=False
    )
    preservation_status: Mapped[str] = mapped_column(String(32), default="PRESERVED", nullable=False)
    raw_event_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    incident_attributes_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    raw_events_json: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    dependency_members_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    correlation_window_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    org_context_snapshot_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    provenance_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    retention_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class FourAgentInvestigationTrace(Base):
    """
    Durable per-incident audit trail for the AIS 4.2c Four-Agent Intelligence Orchestrator.
    Enables Agent Intelligence Studio timeline visualization and idempotent recovery.
    """

    __tablename__ = "four_agent_investigation_traces"
    __table_args__ = (
        Index("ix_four_agent_customer_created", "customer", "created_at"),
        Index("ix_four_agent_inc_state", "fortisiem_incident_id", "workflow_state"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    trace_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    incident_db_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("incidents.id", ondelete="SET NULL"), index=True, nullable=True
    )
    fortisiem_incident_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    customer: Mapped[str] = mapped_column(String(128), default="DEFAULT", index=True, nullable=False)

    workflow_state: Mapped[str] = mapped_column(String(32), default="INCIDENT_RECEIVED", index=True, nullable=False)
    execution_status: Mapped[str] = mapped_column(String(32), default="RUNNING", index=True, nullable=False)
    mode: Mapped[str] = mapped_column(String(16), default="MODE_C", nullable=False)
    candidate_profile: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    dynamic_prompt_version: Mapped[str] = mapped_column(String(64), default="", nullable=False)

    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    query_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_duration_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    final_verdict: Mapped[str] = mapped_column(String(32), default="REQUIRES_ATTENTION", nullable=False)
    publication_status: Mapped[str] = mapped_column(String(32), default="NOT_ISSUED", nullable=False)
    error_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    stage_traces_json: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    understand_contract_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    investigate_bundle_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    verify_context_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    analyze_output_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    governance_output_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)
