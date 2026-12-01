"""023_ais36a_dependency_governance_fields

Revision ID: 023_ais36a_dependency_governance_fields
Revises: 022_fsi10_pg_widen_datasource
Create Date: 2026-12-01 18:05:00.000000

Extends `rule_dependencies` with non-destructive governance, provenance,
effective-window, checksum, expression, and scope-resolution policy columns
preserving all existing dependency records and identities.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "023_ais36a_dependency_governance_fields"
down_revision = "022_fsi10_pg_widen_datasource"
branch_labels = None
depends_on = None

_NEW_COLUMNS = (
    ("group_type", lambda: sa.Column("group_type", sa.String(64), nullable=True)),
    ("scope_resolution_policy", lambda: sa.Column("scope_resolution_policy", sa.String(32), server_default="UNSPECIFIED", nullable=False)),
    ("membership_expression", lambda: sa.Column("membership_expression", sa.Text(), nullable=True)),
    ("source_revision", lambda: sa.Column("source_revision", sa.String(128), nullable=True)),
    ("effective_from", lambda: sa.Column("effective_from", sa.DateTime(), nullable=True)),
    ("effective_until", lambda: sa.Column("effective_until", sa.DateTime(), nullable=True)),
    ("extracted_at", lambda: sa.Column("extracted_at", sa.DateTime(), nullable=True)),
    ("validation_status", lambda: sa.Column("validation_status", sa.String(32), server_default="UNVALIDATED", nullable=False)),
    ("approval_state", lambda: sa.Column("approval_state", sa.String(32), server_default="PENDING", nullable=False)),
    ("membership_checksum", lambda: sa.Column("membership_checksum", sa.String(64), nullable=True)),
    ("metadata_json", lambda: sa.Column("metadata_json", sa.JSON(), nullable=True)),
)


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "rule_dependencies" not in set(inspector.get_table_names()):
        return
    existing_cols = {c["name"] for c in inspector.get_columns("rule_dependencies")}
    for col_name, col_factory in _NEW_COLUMNS:
        if col_name not in existing_cols:
            op.add_column("rule_dependencies", col_factory())


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "rule_dependencies" not in set(inspector.get_table_names()):
        return
    existing_cols = {c["name"] for c in inspector.get_columns("rule_dependencies")}
    for col_name, _ in reversed(_NEW_COLUMNS):
        if col_name in existing_cols:
            op.drop_column("rule_dependencies", col_name)
