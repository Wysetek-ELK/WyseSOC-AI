"""026_ais42d_contract_intelligence_and_manual_actions

Revision ID: 026_ais42d_contract_intelligence_and_manual_actions
Revises: 025_ais42c_four_agent_and_evidence_preservation
Create Date: 2026-12-11 15:10:00.000000

Non-destructive AIS 4.2d migration:
1. Extends `ais32_rule_contracts` with indexed lifecycle, risk, priority, incident-volume,
   dependency-status, batch-eligibility, equivalence-group, verification summary, and stale columns.
2. Creates `contract_batch_certifications` for risk-based batch certification audit trails.
3. Creates `manual_action_items` for the centralized tenant-isolated Manual Action Center.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "026_ais42d_contract_intelligence_and_manual_actions"
down_revision = "025_ais42c_four_agent_and_evidence_preservation"
branch_labels = None
depends_on = None


def _col_names(inspector: sa.Inspector, table_name: str) -> set[str]:
    return {c["name"] for c in inspector.get_columns(table_name)}


def _index_names(inspector: sa.Inspector, table_name: str) -> set[str]:
    return {idx["name"] for idx in inspector.get_indexes(table_name) if idx.get("name")}


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = set(inspector.get_table_names())

    if "ais32_rule_contracts" in existing_tables:
        cols = _col_names(inspector, "ais32_rule_contracts")
        idxs = _index_names(inspector, "ais32_rule_contracts")

        new_cols = [
            ("lifecycle_state", sa.Column("lifecycle_state", sa.String(40), nullable=False, server_default="PROVISIONAL")),
            ("risk_tier", sa.Column("risk_tier", sa.String(16), nullable=False, server_default="MEDIUM")),
            ("priority_tier", sa.Column("priority_tier", sa.String(8), nullable=False, server_default="P3")),
            ("incident_count", sa.Column("incident_count", sa.Integer(), nullable=False, server_default="0")),
            ("dependency_status", sa.Column("dependency_status", sa.String(32), nullable=False, server_default="UNKNOWN")),
            ("batch_eligible", sa.Column("batch_eligible", sa.Boolean(), nullable=False, server_default=sa.false())),
            ("equivalence_group_key", sa.Column("equivalence_group_key", sa.String(128), nullable=True)),
            ("verification_summary_json", sa.Column("verification_summary_json", sa.JSON(), nullable=True)),
            ("stale_reason", sa.Column("stale_reason", sa.String(256), nullable=True)),
        ]
        for cname, col in new_cols:
            if cname not in cols:
                op.add_column("ais32_rule_contracts", col)

        idx_specs = [
            ("ix_ais32_rc_lifecycle_state", ["lifecycle_state"]),
            ("ix_ais32_rc_risk_tier", ["risk_tier"]),
            ("ix_ais32_rc_priority_tier", ["priority_tier"]),
            ("ix_ais32_rc_incident_count", ["incident_count"]),
            ("ix_ais32_rc_dependency_status", ["dependency_status"]),
            ("ix_ais32_rc_batch_eligible", ["batch_eligible"]),
            ("ix_ais32_rc_equiv_group", ["equivalence_group_key"]),
        ]
        for iname, icols in idx_specs:
            if iname not in idxs:
                op.create_index(iname, "ais32_rule_contracts", icols, unique=False)

    if "contract_batch_certifications" not in existing_tables:
        op.create_table(
            "contract_batch_certifications",
            sa.Column("id", sa.String(36), primary_key=True, nullable=False),
            sa.Column("batch_id", sa.String(64), nullable=False),
            sa.Column("archetype", sa.String(64), nullable=False),
            sa.Column("equivalence_group_key", sa.String(128), nullable=True),
            sa.Column("actor_username", sa.String(128), nullable=False),
            sa.Column("action", sa.String(32), nullable=False),
            sa.Column("selected_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("certified_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("excluded_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("rule_ids_json", sa.JSON(), nullable=False),
            sa.Column("excluded_rule_ids_json", sa.JSON(), nullable=False),
            sa.Column("contract_hashes_json", sa.JSON(), nullable=False),
            sa.Column("review_notes", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_cbc_batch_id", "contract_batch_certifications", ["batch_id"], unique=True)
        op.create_index("ix_cbc_archetype", "contract_batch_certifications", ["archetype"], unique=False)
        op.create_index("ix_cbc_equiv", "contract_batch_certifications", ["equivalence_group_key"], unique=False)
        op.create_index("ix_cbc_created", "contract_batch_certifications", ["created_at"], unique=False)

    if "manual_action_items" not in existing_tables:
        op.create_table(
            "manual_action_items",
            sa.Column("id", sa.String(36), primary_key=True, nullable=False),
            sa.Column("action_id", sa.String(64), nullable=False),
            sa.Column("category", sa.String(64), nullable=False),
            sa.Column("priority", sa.String(8), nullable=False, server_default="P1"),
            sa.Column("customer", sa.String(128), nullable=False, server_default="GLOBAL"),
            sa.Column("dedup_key", sa.String(128), nullable=False),
            sa.Column("title", sa.String(256), nullable=False),
            sa.Column("blocking_reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("required_evidence", sa.Text(), nullable=False, server_default=""),
            sa.Column("recommended_resolution", sa.Text(), nullable=False, server_default=""),
            sa.Column("responsible_role", sa.String(128), nullable=False, server_default="SOC Administrator"),
            sa.Column("navigation_path", sa.String(256), nullable=False, server_default="/agent-intelligence-studio"),
            sa.Column("affected_rules_json", sa.JSON(), nullable=False),
            sa.Column("affected_incidents_json", sa.JSON(), nullable=False),
            sa.Column("incident_coverage_impact", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.Column("status", sa.String(32), nullable=False, server_default="OPEN"),
            sa.Column("resolved_by", sa.String(128), nullable=True),
            sa.Column("resolved_at", sa.DateTime(), nullable=True),
            sa.Column("resolution_notes", sa.Text(), nullable=False, server_default=""),
            sa.Column("audit_history_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("customer", "dedup_key", name="uq_manual_action_tenant_dedup"),
        )
        op.create_index("ix_ma_action_id", "manual_action_items", ["action_id"], unique=True)
        op.create_index("ix_ma_category", "manual_action_items", ["category"], unique=False)
        op.create_index("ix_ma_priority", "manual_action_items", ["priority"], unique=False)
        op.create_index("ix_ma_customer", "manual_action_items", ["customer"], unique=False)
        op.create_index("ix_ma_dedup_key", "manual_action_items", ["dedup_key"], unique=False)
        op.create_index("ix_ma_impact", "manual_action_items", ["incident_coverage_impact"], unique=False)
        op.create_index("ix_ma_status", "manual_action_items", ["status"], unique=False)
        op.create_index("ix_ma_created", "manual_action_items", ["created_at"], unique=False)


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = set(inspector.get_table_names())

    if "manual_action_items" in existing_tables:
        op.drop_table("manual_action_items")
    if "contract_batch_certifications" in existing_tables:
        op.drop_table("contract_batch_certifications")
    if "ais32_rule_contracts" in existing_tables:
        cols = _col_names(inspector, "ais32_rule_contracts")
        idxs = _index_names(inspector, "ais32_rule_contracts")
        for iname in (
            "ix_ais32_rc_equiv_group",
            "ix_ais32_rc_batch_eligible",
            "ix_ais32_rc_dependency_status",
            "ix_ais32_rc_incident_count",
            "ix_ais32_rc_priority_tier",
            "ix_ais32_rc_risk_tier",
            "ix_ais32_rc_lifecycle_state",
        ):
            if iname in idxs:
                op.drop_index(iname, table_name="ais32_rule_contracts")
        for cname in (
            "stale_reason",
            "verification_summary_json",
            "equivalence_group_key",
            "batch_eligible",
            "dependency_status",
            "incident_count",
            "priority_tier",
            "risk_tier",
            "lifecycle_state",
        ):
            if cname in cols:
                op.drop_column("ais32_rule_contracts", cname)
