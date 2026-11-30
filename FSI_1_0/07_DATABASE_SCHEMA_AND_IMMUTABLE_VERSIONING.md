# 07 — Database Schema & Immutable Rule Versioning

- **Alembic Migration `021_fsi10_xml_versioning_and_mapping`** (`down_revision = "020_ais32a_hybrid_governance"`):
  - Verified upgrade `001 -> 021` on clean isolated SQLite DB, `016 -> 021` on cloned `ai_verdict.db`, and downgrade/re-upgrade `021 -> 020 -> 021`.
- **Extended `rules` Table (`backend/app/models/rule.py`):** Added `siem_instance_id`, `organization_scope`, `native_rule_id`, `source_type`, `current_version_id`, `current_version_number`, `lifecycle_status`, `parse_status`, `dependency_status`, `execution_eligibility`, `last_imported_at`, and `ix_rules_instance_org_event`.
- **New Tables (`backend/app/models/rule_versioning.py`):**
  1. `rule_import_batches`: tracks `batch_code`, `filename`, `file_sha256`, counts (`new`, `updated`, `metadata_upgrade`, `unchanged`, `invalid`, `unsupported`, `conflict`, `dependency_warning`), and operator provenance.
  2. `rule_import_staging`: staged raw XML payload + SHA-256 preview summary with expiration (`2h`) and single-use `CONFIRMED` lock.
  3. `rule_versions`: append-only immutable version records storing `original_xml`, `raw_artifact_sha256`, `canonical_definition_sha256`, `parsed_representation_json`, `executable_ast_json`, correlation/window/clear/MITRE fields; enforced by SQLAlchemy `before_update` guard rejecting mutations to any immutable field.
  4. `rule_dependencies`: tracks `Group@`, `DynWatchLists`, and `DeviceToCMDBAttr` membership availability & references.
  5. `incident_rule_mappings`: links incidents to rules/versions with explicit `mapping_status` and `historical_version_status`.
