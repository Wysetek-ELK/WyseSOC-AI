"""020_ais32a_hybrid_governance

Revision ID: 020_ais32a_hybrid_governance
Revises: 019_sentinel_chat_persistence
Create Date: 2026-11-29 09:00:00.000000

Additive, non-destructive schema extension for AIS 3.2a:
- `ais32a_governance_decisions`: immutable audit records linking raw LLM proposals,
  VerifiedIntelligencePackage hashes/snapshots, and ACCEPT/REPAIR/REPLACE/HOLD decisions.
"""

import sqlalchemy as sa
from alembic import op

revision = "020_ais32a_hybrid_governance"
down_revision = "019_sentinel_chat_persistence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = set(inspector.get_table_names())
    false_default = sa.text("0" if conn.dialect.name == "sqlite" else "false")

    if "ais32a_governance_decisions" not in existing_tables:
        op.create_table(
            "ais32a_governance_decisions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("incident_id", sa.String(64), nullable=False, index=True),
            sa.Column("evaluation_id", sa.String(64), nullable=False, index=True),
            sa.Column("raw_llm_verdict", sa.String(32), server_default="INVALID", nullable=False),
            sa.Column("raw_llm_response_reference", sa.String(128), server_default="", nullable=False),
            sa.Column("governance_action", sa.String(16), nullable=False, index=True),
            sa.Column("governed_verdict", sa.String(32), nullable=False, index=True),
            sa.Column("verdict_changed", sa.Boolean(), server_default=false_default, nullable=False),
            sa.Column("publication_status", sa.String(24), server_default="PUBLISHED", nullable=False, index=True),
            sa.Column("governance_reason_codes", sa.JSON(), nullable=False),
            sa.Column("unsupported_claims", sa.JSON(), nullable=False),
            sa.Column("corrected_claims", sa.JSON(), nullable=False),
            sa.Column("material_missing_evidence", sa.JSON(), nullable=False),
            sa.Column("repaired_explanation", sa.Text(), nullable=True),
            sa.Column("correlation_result_reference", sa.String(128), server_default="", nullable=False),
            sa.Column("rule_contract_version", sa.String(32), server_default="1", nullable=False),
            sa.Column("intelligence_package_hash", sa.String(64), server_default="", nullable=False, index=True),
            sa.Column("intelligence_package_json", sa.JSON(), nullable=False),
            sa.Column("model_identifier", sa.String(128), server_default="", nullable=False),
            sa.Column("prompt_version", sa.String(64), server_default="", nullable=False),
            sa.Column("validator_version", sa.String(32), server_default="3.2a.1", nullable=False),
            sa.Column("governance_policy_version", sa.String(32), server_default="3.2a.1", nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, index=True),
            sa.UniqueConstraint("evaluation_id", name="uq_ais32a_gov_eval_id"),
        )


def downgrade() -> None:
    op.drop_table("ais32a_governance_decisions")
