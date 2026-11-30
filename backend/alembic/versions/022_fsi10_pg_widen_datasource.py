"""022_fsi10_pg_widen_datasource

Revision ID: 022_fsi10_pg_widen_datasource
Revises: 021_fsi10_xml_versioning_and_mapping
Create Date: 2026-11-30 21:45:00.000000

Widens rules.data_source from VARCHAR(256) to TEXT because native FortiSIEM GUI
XML bundles (e.g., PH_RULE_BRUTEFORCE_LOGON_SUCCESS = 603 chars) exceed 256 chars.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "022_fsi10_pg_widen_datasource"
down_revision = "021_fsi10_xml_versioning_and_mapping"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    if conn.dialect.name == "sqlite":
        with op.batch_alter_table("rules") as batch_op:
            batch_op.alter_column(
                "data_source",
                existing_type=sa.String(length=256),
                type_=sa.Text(),
                existing_nullable=False,
            )
    else:
        op.alter_column(
            "rules",
            "data_source",
            existing_type=sa.String(length=256),
            type_=sa.Text(),
            existing_nullable=False,
        )


def downgrade() -> None:
    conn = op.get_bind()
    if conn.dialect.name == "sqlite":
        with op.batch_alter_table("rules") as batch_op:
            batch_op.alter_column(
                "data_source",
                existing_type=sa.Text(),
                type_=sa.String(length=256),
                existing_nullable=False,
            )
    else:
        op.alter_column(
            "rules",
            "data_source",
            existing_type=sa.Text(),
            type_=sa.String(length=256),
            existing_nullable=False,
        )
