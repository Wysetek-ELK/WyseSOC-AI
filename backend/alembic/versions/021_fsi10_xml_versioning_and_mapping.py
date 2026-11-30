"""021_fsi10_xml_versioning_and_mapping

Revision ID: 021_fsi10_xml_versioning_and_mapping
Revises: 020_ais32a_hybrid_governance
Create Date: 2026-11-30 20:30:00.000000

FSI 1.0 schema extension:
- Extend `rules` with instance/org scope, provenance, versioning, parse/dependency status
- `rule_import_batches`: auditable import batch ledger
- `rule_versions`: immutable rule definition version history
- `rule_import_staging`: immutable staged payload for preview-to-confirm integrity
- `rule_dependencies`: external FortiSIEM group/watchlist/CMDB dependency registry
- `incident_rule_mappings`: versioned incident-to-rule mapping preserving historical truth
"""

import sqlalchemy as sa
from alembic import op

revision = "021_fsi10_xml_versioning_and_mapping"
down_revision = "020_ais32a_hybrid_governance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = set(inspector.get_table_names())
    true_default = sa.text("1" if conn.dialect.name == "sqlite" else "true")
    false_default = sa.text("0" if conn.dialect.name == "sqlite" else "false")

    # 1. Additive columns on `rules`
    if "rules" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("rules")}
        existing_indexes = {ix["name"] for ix in inspector.get_indexes("rules")}

        add_cols = [
            ("siem_instance_id", sa.Column("siem_instance_id", sa.String(128), server_default="default", nullable=False)),
            ("organization_scope", sa.Column("organization_scope", sa.String(128), server_default="GLOBAL", nullable=False)),
            ("native_rule_id", sa.Column("native_rule_id", sa.String(128), nullable=True)),
            ("source_type", sa.Column("source_type", sa.String(64), server_default="UNKNOWN", nullable=False)),
            ("current_version_id", sa.Column("current_version_id", sa.String(36), nullable=True)),
            ("current_version_number", sa.Column("current_version_number", sa.Integer(), server_default=sa.text("0"), nullable=False)),
            ("lifecycle_status", sa.Column("lifecycle_status", sa.String(32), server_default="ACTIVE", nullable=False)),
            ("parse_status", sa.Column("parse_status", sa.String(32), server_default="UNPARSED", nullable=False)),
            ("dependency_status", sa.Column("dependency_status", sa.String(32), server_default="UNKNOWN", nullable=False)),
            ("execution_eligibility", sa.Column("execution_eligibility", sa.String(40), server_default="NOT_ELIGIBLE", nullable=False)),
            ("last_imported_at", sa.Column("last_imported_at", sa.DateTime(), nullable=True)),
        ]
        for col_name, col_def in add_cols:
            if col_name not in existing_cols:
                op.add_column("rules", col_def)

        idx_defs = [
            ("ix_rules_siem_instance_id", ["siem_instance_id"]),
            ("ix_rules_organization_scope", ["organization_scope"]),
            ("ix_rules_native_rule_id", ["native_rule_id"]),
            ("ix_rules_source_type", ["source_type"]),
            ("ix_rules_current_version_id", ["current_version_id"]),
            ("ix_rules_lifecycle_status", ["lifecycle_status"]),
            ("ix_rules_parse_status", ["parse_status"]),
            ("ix_rules_instance_org_event", ["siem_instance_id", "organization_scope", "event_type"]),
        ]
        for idx_name, cols in idx_defs:
            if idx_name not in existing_indexes:
                op.create_index(idx_name, "rules", cols)

    # 2. rule_import_batches
    if "rule_import_batches" not in existing_tables:
        op.create_table(
            "rule_import_batches",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("batch_code", sa.String(64), nullable=False, unique=True),
            sa.Column("filename", sa.String(256), server_default="upload.xml", nullable=False),
            sa.Column("file_sha256", sa.String(64), nullable=False, index=True),
            sa.Column("staged_payload_sha256", sa.String(64), nullable=True),
            sa.Column("siem_instance_id", sa.String(128), server_default="default", nullable=False, index=True),
            sa.Column("organization_scope", sa.String(128), server_default="GLOBAL", nullable=False, index=True),
            sa.Column("upload_timestamp", sa.DateTime(), nullable=False, index=True),
            sa.Column("committed_at", sa.DateTime(), nullable=True),
            sa.Column("imported_by_user_id", sa.String(36), nullable=True, index=True),
            sa.Column("imported_by_username", sa.String(128), server_default="system", nullable=False),
            sa.Column("total_detected", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("new_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("unchanged_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("updated_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("metadata_upgrade_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("invalid_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("unsupported_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("conflict_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("dependency_warning_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("import_status", sa.String(32), server_default="COMMITTED", nullable=False, index=True),
            sa.Column("summary_json", sa.JSON(), nullable=False),
        )
        op.create_index("ix_rule_import_batches_batch_code", "rule_import_batches", ["batch_code"])

    # 3. rule_versions
    if "rule_versions" not in existing_tables:
        op.create_table(
            "rule_versions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("rule_db_id", sa.String(36), sa.ForeignKey("rules.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("import_batch_id", sa.String(36), sa.ForeignKey("rule_import_batches.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("version_number", sa.Integer(), nullable=False),
            sa.Column("original_xml", sa.Text(), nullable=False),
            sa.Column("raw_artifact_sha256", sa.String(64), nullable=False, index=True),
            sa.Column("canonical_definition_sha256", sa.String(64), nullable=False, index=True),
            sa.Column("parsed_representation_json", sa.JSON(), nullable=False),
            sa.Column("executable_ast_json", sa.JSON(), nullable=True),
            sa.Column("description", sa.Text(), server_default="", nullable=False),
            sa.Column("correlation_window_seconds", sa.Integer(), nullable=True),
            sa.Column("mandatory_event_filters_json", sa.JSON(), nullable=False),
            sa.Column("aggregation_conditions_json", sa.JSON(), nullable=False),
            sa.Column("grouping_attributes_json", sa.JSON(), nullable=False),
            sa.Column("correlation_operators_json", sa.JSON(), nullable=False),
            sa.Column("global_constraints", sa.Text(), nullable=True),
            sa.Column("clear_conditions_json", sa.JSON(), nullable=True),
            sa.Column("mitre_mappings_json", sa.JSON(), nullable=False),
            sa.Column("severity", sa.String(32), server_default="MEDIUM", nullable=False),
            sa.Column("source_provenance", sa.String(64), server_default="AUTHORITATIVE_XML_IMPORT", nullable=False),
            sa.Column("import_timestamp", sa.DateTime(), nullable=False),
            sa.Column("verified_effective_timestamp", sa.DateTime(), nullable=True),
            sa.Column("imported_by", sa.String(128), server_default="system", nullable=False),
            sa.Column("parser_version", sa.String(32), server_default="fsi1.0", nullable=False),
            sa.Column("parse_status", sa.String(32), server_default="UNPARSED", nullable=False, index=True),
            sa.Column("dependency_status", sa.String(32), server_default="UNKNOWN", nullable=False),
            sa.Column("execution_eligibility", sa.String(40), server_default="NOT_ELIGIBLE", nullable=False),
            sa.Column("is_active", sa.Boolean(), server_default=true_default, nullable=False, index=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("rule_db_id", "version_number", name="uq_rule_version_rule_num"),
        )
        op.create_index("ix_rule_versions_rule_canon_hash", "rule_versions", ["rule_db_id", "canonical_definition_sha256"])

    # 4. rule_import_staging
    if "rule_import_staging" not in existing_tables:
        op.create_table(
            "rule_import_staging",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("created_by_user_id", sa.String(36), nullable=True, index=True),
            sa.Column("created_by_username", sa.String(128), server_default="system", nullable=False),
            sa.Column("siem_instance_id", sa.String(128), server_default="default", nullable=False),
            sa.Column("organization_scope", sa.String(128), server_default="GLOBAL", nullable=False),
            sa.Column("filename", sa.String(256), server_default="upload.xml", nullable=False),
            sa.Column("file_sha256", sa.String(64), nullable=False, index=True),
            sa.Column("raw_xml_payload", sa.Text(), nullable=False),
            sa.Column("preview_summary_json", sa.JSON(), nullable=False),
            sa.Column("status", sa.String(32), server_default="STAGED", nullable=False, index=True),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )

    # 5. rule_dependencies
    if "rule_dependencies" not in existing_tables:
        op.create_table(
            "rule_dependencies",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("dependency_identifier", sa.String(256), nullable=False, index=True),
            sa.Column("dependency_type", sa.String(64), nullable=False, index=True),
            sa.Column("siem_instance_id", sa.String(128), server_default="default", nullable=False, index=True),
            sa.Column("organization_scope", sa.String(128), server_default="GLOBAL", nullable=False, index=True),
            sa.Column("source", sa.String(64), server_default="FORTISIEM_XML_REFERENCE", nullable=False),
            sa.Column("membership_available", sa.Boolean(), server_default=false_default, nullable=False),
            sa.Column("members_json", sa.JSON(), nullable=True),
            sa.Column("version_or_snapshot", sa.String(128), nullable=True),
            sa.Column("provenance", sa.String(128), server_default="UNVERIFIED_EXTERNAL_REFERENCE", nullable=False),
            sa.Column("last_verified_at", sa.DateTime(), nullable=True),
            sa.Column("resolution_status", sa.String(32), server_default="UNRESOLVED", nullable=False, index=True),
            sa.Column("referencing_rule_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("referencing_event_types_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("siem_instance_id", "organization_scope", "dependency_identifier", name="uq_rule_dep_scope_id"),
        )

    # 6. incident_rule_mappings
    if "incident_rule_mappings" not in existing_tables:
        op.create_table(
            "incident_rule_mappings",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("incident_db_id", sa.String(36), sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, unique=True, index=True),
            sa.Column("fortisiem_incident_id", sa.String(64), nullable=False, index=True),
            sa.Column("siem_instance_id", sa.String(128), server_default="default", nullable=False, index=True),
            sa.Column("organization_scope", sa.String(128), server_default="GLOBAL", nullable=False, index=True),
            sa.Column("incident_event_type", sa.String(128), nullable=False, index=True),
            sa.Column("resolved_rule_db_id", sa.String(36), sa.ForeignKey("rules.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("resolved_rule_version_id", sa.String(36), sa.ForeignKey("rule_versions.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("resolved_rule_version_number", sa.Integer(), nullable=True),
            sa.Column("mapping_status", sa.String(40), server_default="RULE_NOT_FOUND", nullable=False, index=True),
            sa.Column("historical_version_status", sa.String(40), server_default="NO_AUTHORITATIVE_RULE", nullable=False, index=True),
            sa.Column("mapping_rationale", sa.Text(), server_default="", nullable=False),
            sa.Column("candidate_rule_ids_json", sa.JSON(), nullable=False),
            sa.Column("mapped_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = set(inspector.get_table_names())

    for tbl in (
        "incident_rule_mappings",
        "rule_dependencies",
        "rule_import_staging",
        "rule_versions",
        "rule_import_batches",
    ):
        if tbl in existing_tables:
            op.drop_table(tbl)

    if "rules" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("rules")}
        existing_indexes = {ix["name"] for ix in inspector.get_indexes("rules")}
        for idx_name in (
            "ix_rules_instance_org_event",
            "ix_rules_parse_status",
            "ix_rules_lifecycle_status",
            "ix_rules_current_version_id",
            "ix_rules_source_type",
            "ix_rules_native_rule_id",
            "ix_rules_organization_scope",
            "ix_rules_siem_instance_id",
        ):
            if idx_name in existing_indexes:
                op.drop_index(idx_name, table_name="rules")

        cols_to_drop = [
            "last_imported_at",
            "execution_eligibility",
            "dependency_status",
            "parse_status",
            "lifecycle_status",
            "current_version_number",
            "current_version_id",
            "source_type",
            "native_rule_id",
            "organization_scope",
            "siem_instance_id",
        ]
        with op.batch_alter_table("rules") as batch_op:
            for col_name in cols_to_drop:
                if col_name in existing_cols:
                    batch_op.drop_column(col_name)
