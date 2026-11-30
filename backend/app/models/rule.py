import uuid
from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, Dict, Any, List
from sqlalchemy import String, Text, DateTime, JSON, Integer, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class Rule(Base):
    __tablename__ = "rules"
    __table_args__ = (
        Index("ix_rules_instance_org_event", "siem_instance_id", "organization_scope", "event_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    rule_id: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    siem_instance_id: Mapped[str] = mapped_column(String(128), default="default", nullable=False, index=True)
    organization_scope: Mapped[str] = mapped_column(String(128), default="GLOBAL", nullable=False, index=True)
    native_rule_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(256), index=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    severity: Mapped[str] = mapped_column(String(32), default="MEDIUM", index=True)
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE", index=True)
    source_type: Mapped[str] = mapped_column(String(64), default="UNKNOWN", nullable=False, index=True)
    current_version_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    current_version_number: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    lifecycle_status: Mapped[str] = mapped_column(String(32), default="ACTIVE", nullable=False, index=True)
    parse_status: Mapped[str] = mapped_column(String(32), default="UNPARSED", nullable=False, index=True)
    dependency_status: Mapped[str] = mapped_column(String(32), default="UNKNOWN", nullable=False)
    execution_eligibility: Mapped[str] = mapped_column(String(40), default="NOT_ELIGIBLE", nullable=False)
    last_imported_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    data_source: Mapped[str] = mapped_column(String(256), default="")
    detection_tech: Mapped[str] = mapped_column(String(128), default="")
    evaluation_mode: Mapped[str] = mapped_column(String(64), default="")
    pattern_logic: Mapped[str] = mapped_column(Text, default="")
    remediation: Mapped[str] = mapped_column(Text, default="")
    raw_rule_text: Mapped[str] = mapped_column(Text, default="")
    parsed_metadata: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    # Relationships
    incidents: Mapped[List["Incident"]] = relationship("Incident", back_populates="rule")

