"""025_ais42c_four_agent_and_evidence_preservation

Revision ID: 025_ais42c_four_agent_and_evidence_preservation
Revises: 024_ais40_perf_and_aaa_indexes
Create Date: 2026-12-11 08:15:00.000000

Non-destructive AIS 4.2c migration:
1. Creates `evidence_preservation_snapshots` for immediate tenant-scoped post-ingestion preservation.
2. Creates `four_agent_investigation_traces` for durable Understand->Investigate->Verify->Analyze->Govern trace persistence.
Preserves all existing rows, rule_versions, AIS_3_3_PILOT_COHORT, and historical_ground_truth.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "025_ais42c_four_agent_and_evidence_preservation"
down_revision = "024_ais40_perf_and_aaa_indexes"
branch_labels = None
depends_on = None


def _index_exists(inspector: sa.Inspector, table_name: str, index_name: str) -> bool:
    return any(idx.get("name") == index_name for idx in inspector.get_indexes(table_name))


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = set(inspector.get_table_names())

    if "evidence_preservation_snapshots" not in existing_tables:
        op.create_table(
            "evidence_preservation_snapshots",
            sa.Column("id", sa.String(36), primary_key=True, nullable=False),
            sa.Column("incident_db_id", sa.String(36), sa.ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True),
            sa.Column("fortisiem_incident_id", sa.String(64), nullable=False),
            sa.Column("customer", sa.String(128), nullable=False, server_default="DEFAULT"),
            sa.Column("snapshot_sha256", sa.String(64), nullable=False),
            sa.Column("raw_events_sha256", sa.String(64), nullable=False, server_default=""),
            sa.Column("rule_id", sa.String(128), nullable=False, server_default=""),
            sa.Column("rule_version_number", sa.Integer(), nullable=True),
            sa.Column("rule_definition_sha256", sa.String(64), nullable=False, server_default=""),
            sa.Column("dependency_snapshot_sha256", sa.String(64), nullable=False, server_default=""),
            sa.Column("evidence_availability_status", sa.String(64), nullable=False, server_default="EVIDENCE_NOT_RETRIEVED"),
            sa.Column("preservation_status", sa.String(32), nullable=False, server_default="PRESERVED"),
            sa.Column("raw_event_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("incident_attributes_json", sa.JSON(), nullable=False),
            sa.Column("raw_events_json", sa.JSON(), nullable=False),
            sa.Column("dependency_members_json", sa.JSON(), nullable=False),
            sa.Column("correlation_window_json", sa.JSON(), nullable=False),
            sa.Column("org_context_snapshot_json", sa.JSON(), nullable=False),
            sa.Column("provenance_json", sa.JSON(), nullable=False),
            sa.Column("retention_expires_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("customer", "fortisiem_incident_id", "snapshot_sha256", name="uq_ev_pres_tenant_inc_sha"),
        )
        op.create_index("ix_ev_pres_inc_db_id", "evidence_preservation_snapshots", ["incident_db_id"], unique=False)
        op.create_index("ix_ev_pres_fsi_id", "evidence_preservation_snapshots", ["fortisiem_incident_id"], unique=False)
        op.create_index("ix_ev_pres_customer", "evidence_preservation_snapshots", ["customer"], unique=False)
        op.create_index("ix_ev_pres_sha256", "evidence_preservation_snapshots", ["snapshot_sha256"], unique=False)
        op.create_index("ix_ev_pres_avail", "evidence_preservation_snapshots", ["evidence_availability_status"], unique=False)
        op.create_index("ix_ev_pres_customer_created", "evidence_preservation_snapshots", ["customer", "created_at"], unique=False)

    if "four_agent_investigation_traces" not in existing_tables:
        op.create_table(
            "four_agent_investigation_traces",
            sa.Column("id", sa.String(36), primary_key=True, nullable=False),
            sa.Column("trace_id", sa.String(64), nullable=False),
            sa.Column("incident_db_id", sa.String(36), sa.ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True),
            sa.Column("fortisiem_incident_id", sa.String(64), nullable=False),
            sa.Column("customer", sa.String(128), nullable=False, server_default="DEFAULT"),
            sa.Column("workflow_state", sa.String(32), nullable=False, server_default="INCIDENT_RECEIVED"),
            sa.Column("execution_status", sa.String(32), nullable=False, server_default="RUNNING"),
            sa.Column("mode", sa.String(16), nullable=False, server_default="MODE_C"),
            sa.Column("candidate_profile", sa.String(64), nullable=True),
            sa.Column("dynamic_prompt_version", sa.String(64), nullable=False, server_default=""),
            sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("query_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("total_duration_ms", sa.Float(), nullable=False, server_default="0"),
            sa.Column("final_verdict", sa.String(32), nullable=False, server_default="REQUIRES_ATTENTION"),
            sa.Column("publication_status", sa.String(32), nullable=False, server_default="NOT_ISSUED"),
            sa.Column("error_summary", sa.Text(), nullable=True),
            sa.Column("stage_traces_json", sa.JSON(), nullable=False),
            sa.Column("understand_contract_json", sa.JSON(), nullable=False),
            sa.Column("investigate_bundle_json", sa.JSON(), nullable=False),
            sa.Column("verify_context_json", sa.JSON(), nullable=False),
            sa.Column("analyze_output_json", sa.JSON(), nullable=False),
            sa.Column("governance_output_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_four_agent_trace_id", "four_agent_investigation_traces", ["trace_id"], unique=True)
        op.create_index("ix_four_agent_inc_db_id", "four_agent_investigation_traces", ["incident_db_id"], unique=False)
        op.create_index("ix_four_agent_fsi_id", "four_agent_investigation_traces", ["fortisiem_incident_id"], unique=False)
        op.create_index("ix_four_agent_customer", "four_agent_investigation_traces", ["customer"], unique=False)
        op.create_index("ix_four_agent_state", "four_agent_investigation_traces", ["workflow_state"], unique=False)
        op.create_index("ix_four_agent_status", "four_agent_investigation_traces", ["execution_status"], unique=False)
        op.create_index("ix_four_agent_customer_created", "four_agent_investigation_traces", ["customer", "created_at"], unique=False)
        op.create_index("ix_four_agent_inc_state", "four_agent_investigation_traces", ["fortisiem_incident_id", "workflow_state"], unique=False)


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = set(inspector.get_table_names())
    if "four_agent_investigation_traces" in existing_tables:
        op.drop_table("four_agent_investigation_traces")
    if "evidence_preservation_snapshots" in existing_tables:
        op.drop_table("evidence_preservation_snapshots")
