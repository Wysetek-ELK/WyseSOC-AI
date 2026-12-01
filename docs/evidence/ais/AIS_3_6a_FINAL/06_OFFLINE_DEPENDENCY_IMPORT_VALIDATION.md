# 06 — Offline Dependency Model & Import Validation (Phase E & F)

## Model & Migration (`023_ais36a_dependency_governance_fields`)
`RuleDependency` (`rule_dependencies`) extended non-destructively with:
`group_type`, `scope_resolution_policy`, `membership_expression`, `source_revision`, `effective_from`, `effective_until`, `extracted_at`, `validation_status`, `approval_state`, `membership_checksum`, and `metadata_json`. All existing records, dependency identities, XML definitions, and immutable `rule_versions` are preserved.

## Offline Validation & Synthetic Isolation
- `OfflineDependencyValidator.validate_payload()` and `POST /api/rules/dependencies/validate-offline` detect: invalid identifiers/types, invalid IPs/CIDRs/reversed or mixed-family ranges, duplicate/empty members, missing child groups, cyclic groups, unauthorized tenant scopes, missing/unverified provenance, invalid effective date windows, unsupported expressions, checksum mismatches, and `SYNTHETIC_TEST_ONLY` markers.
- Passing validation NEVER marks a dependency `RESOLVED`: `/validate-offline` is non-persistent (`resolution_status="UNRESOLVED"`), and `POST /api/rules/dependencies/{dep_id}/resolve` supports `stage_only=true` while requiring `approval_state="APPROVED"` and verified non-synthetic provenance for resolution.
- Isolated fixtures stored exclusively in `backend/tests/fixtures/ais_3_6a_synthetic_dependencies.json` (`SYNTHETIC_TEST_ONLY`, RFC 5737/3849 ranges). Operational database has 0 synthetic records.
