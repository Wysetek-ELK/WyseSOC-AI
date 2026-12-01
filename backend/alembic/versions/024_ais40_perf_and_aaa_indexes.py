"""024_ais40_perf_and_aaa_indexes

Revision ID: 024_ais40_perf_and_aaa_indexes
Revises: 023_ais36a_dependency_governance_fields
Create Date: 2026-12-01 19:10:00.000000

Non-destructive AIS 4.0 production hardening and performance migration:
1. Creates `revoked_tokens` table for JWT `jti` revocation persistence.
2. Adds nullable `users.token_invalid_before` column for session invalidation.
3. Adds targeted composite indexes on hot query paths (`incidents`, `investigations`,
   `rules`, `audit_logs`, `rule_dependencies`, `ais32_execution_records`).
Preserves all existing rows, immutable `rule_versions`, `rule_dependencies`,
`AIS_3_3_PILOT_COHORT`, and `historical_ground_truth`.
"""

from __future__ import annotations

from typing import List, Tuple
import sqlalchemy as sa
from alembic import op

revision = "024_ais40_perf_and_aaa_indexes"
down_revision = "023_ais36a_dependency_governance_fields"
branch_labels = None
depends_on = None

_COMPOSITE_INDEXES: List[Tuple[str, str, List[str]]] = (
    ("ix_incidents_customer_created_at", "incidents", ["customer", "created_at"]),
    ("ix_incidents_rule_severity", "incidents", ["rule_id", "severity"]),
    ("ix_investigations_status_updated_at", "investigations", ["status", "updated_at"]),
    ("ix_rules_scope_parse_status", "rules", ["organization_scope", "parse_status"]),
    ("ix_audit_logs_created_action", "audit_logs", ["created_at", "action"]),
    ("ix_rule_deps_siem_scope_status", "rule_dependencies", ["siem_instance_id", "organization_scope", "status"]),
    (
        "ix_ais32_exec_mode_prov_status_created",
        "ais32_execution_records",
        ["mode", "gpu_provenance", "execution_status", "created_at"],
    ),
)


def _index_exists(inspector: sa.Inspector, table_name: str, index_name: str) -> bool:
    return any(idx.get("name") == index_name for idx in inspector.get_indexes(table_name))


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = set(inspector.get_table_names())

    if "revoked_tokens" not in existing_tables:
        op.create_table(
            "revoked_tokens",
            sa.Column("id", sa.String(36), primary_key=True, nullable=False),
            sa.Column("jti", sa.String(64), nullable=False),
            sa.Column("user_id", sa.String(36), nullable=True),
            sa.Column("token_type", sa.String(16), nullable=False, server_default="access"),
            sa.Column("reason", sa.String(64), nullable=False, server_default="LOGOUT"),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("revoked_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_revoked_tokens_jti", "revoked_tokens", ["jti"], unique=True)
        op.create_index("ix_revoked_tokens_user_id", "revoked_tokens", ["user_id"], unique=False)
        op.create_index("ix_revoked_tokens_expires_at", "revoked_tokens", ["expires_at"], unique=False)

    if "users" in existing_tables:
        user_cols = {c["name"] for c in inspector.get_columns("users")}
        if "token_invalid_before" not in user_cols:
            op.add_column("users", sa.Column("token_invalid_before", sa.DateTime(), nullable=True))

    inspector = sa.inspect(conn)
    existing_tables = set(inspector.get_table_names())
    for idx_name, tbl_name, cols in _COMPOSITE_INDEXES:
        if tbl_name not in existing_tables:
            continue
        tbl_cols = {c["name"] for c in inspector.get_columns(tbl_name)}
        if not all(c in tbl_cols for c in cols):
            continue
        if not _index_exists(inspector, tbl_name, idx_name):
            op.create_index(idx_name, tbl_name, cols, unique=False)


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = set(inspector.get_table_names())

    for idx_name, tbl_name, _ in reversed(_COMPOSITE_INDEXES):
        if tbl_name in existing_tables and _index_exists(inspector, tbl_name, idx_name):
            op.drop_index(idx_name, table_name=tbl_name)

    if "users" in existing_tables:
        user_cols = {c["name"] for c in inspector.get_columns("users")}
        if "token_invalid_before" in user_cols:
            op.drop_column("users", "token_invalid_before")

    if "revoked_tokens" in existing_tables:
        for idx_name in ("ix_revoked_tokens_expires_at", "ix_revoked_tokens_user_id", "ix_revoked_tokens_jti"):
            if _index_exists(inspector, "revoked_tokens", idx_name):
                op.drop_index(idx_name, table_name="revoked_tokens")
        op.drop_table("revoked_tokens")
