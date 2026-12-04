# FSD 1.1 — Existing Architecture & Implementation Audit

- **Phase:** FSD 1.1
- **Generated At (UTC):** `2026-12-04T15:14:59.091183+00:00`
- **Scope:** Authoritative reuse of Verdictum AI storage, validator, importer, rule engine, prompt composition, and cohort audit modules without duplicate services or schemas.

## Audited & Reused Existing Modules

1. **Storage (`backend/app/models/rule_versioning.py`, Migration `023_ais36a_dependency_governance_fields.py`):**
   - `RuleDependency` table (`uq_rule_dep_scope_id` on `(siem_instance_id, organization_scope, dependency_identifier)`).
   - Stores `dependency_type`, `group_type`, `scope_resolution_policy`, `members_json`, `version_or_snapshot`, `source_revision`, `provenance`, `effective_from`, `effective_until`, `extracted_at`, `validation_status`, `approval_state`, `membership_checksum`, `metadata_json` (JSON), `resolution_status`.
   - Zero schema migrations required; existing `metadata_json` stores typed `verification_status`, `app_packages`, `app_instances`, `host_ips`, `nested_children`, `source_org_id`, `source_org_name`, and bounded `snapshot_history` (last 10 versions).
2. **Importer & API (`backend/app/api/rules.py`):**
   - Existing endpoints `GET /api/rules/dependencies`, `POST /api/rules/dependencies/validate-offline`, `POST /api/rules/dependencies/{dep_id}/resolve`, `POST /api/rules/dependencies/import-batch`, `POST /api/rules/reparse`, `GET /api/rules/{identifier}`.
   - Extended in-place with `verification_status`, typed application fields, shared `_apply_validated_dependency_update()` helper, atomic batch rollback (`atomic: bool = True`), idempotent upsert (`create_if_missing: bool = True`), snapshot version history, and `POST /api/rules/dependencies/{dep_id}/rollback`.
3. **Validation & Tenant Resolution (`backend/app/services/dependency_resolution_service.py`):**
   - Reused `OfflineDependencyValidator`, `resolve_tenant_dependencies_from_rows`, and `load_tenant_dependency_resolution`.
4. **Deterministic Engine & Evidence Assembly (`backend/app/services/deterministic_rule_engine.py`, `intelligence_package_builder.py`, `evidence_intelligence_service.py`, `verdict_pipeline.py`):**
   - Reused `DeterministicRuleEngine` (`EVALUATOR_VERSION = "3.6.1"`), `expand_group_dependencies`, `IntelligencePackageBuilder.load_fsi_rule_context`, and `IntelligencePackageBuilder.build_package`.
5. **Prompt Safety & Cohort Diagnostics (`backend/app/services/universal_prompt_engine.py`, `fortisiem_service.py`, `backend/app/api/ais32_intelligence.py`):**
   - Reused `UniversalPromptEngine.compose_prompt` (maintaining strict `8192`-token ceiling and no bulk group injection), `FortiSIEMService.verify_cohort_dependency_authenticity`, and `/api/ais32/cohorts/{cohort_key}/context-dependency-gaps`.
