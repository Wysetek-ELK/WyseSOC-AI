# 15 — Regression & Test Execution Report

- **FSI 1.0 Targeted Suite (`test_fsi_1_0_xml_lifecycle.py`):** **4/4 PASSED** (`test_fsi10_actual_rule1_xml_full_lifecycle`, `test_fsi10_security_xml_attacks_rbac_org_isolation_and_audit`, `test_fsi10_metadata_upgrade_conflicts_dependencies_mapping_and_prompt_isolation`, `test_fsi10_parser_contain_regexp_and_count_distinct`).
- **Backend Regression Suites (21 Suites, 145 Collected):** **144 PASSED, 1 PRE-EXISTING FAILURE** (`test_fortisiem_continuous_sync.py::test_ai_verdict_service_direct`, documented pre-existing `DRAFT_NOT_APPROVED` failure since AIS 3.3). **0 new FSI 1.0 regressions** (includes `test_ais_3_2b_validation.py`, `test_ais_3_3_closeout.py`, `test_ais_3_4_fasttrack.py`, `test_database_migrations.py`, `test_fortisiem_pull.py`, `test_phase1_security_controls.py`, `test_structured_output_and_injection.py`, `test_zip_guard.py`, `test_auth.py`).
- **Frontend Unit Tests (`npm.cmd --prefix frontend test`):** **19/19 test files PASSED** (`exit 0`, including `production-readiness.test.mjs`, `compact-redesign-v1.test.mjs`, `v1_2_2b_security_integrity.test.mjs`).
- **Frontend Production Build (`npm.cmd --prefix frontend run build`):** **32/32 routes compiled**, `0` TypeScript errors (`exit 0`).
- **Alembic Migration Verification:** Upgrade `001 -> 021` on clean isolated SQLite DB, `016 -> 021` on cloned `ai_verdict.db`, and downgrade/re-upgrade `021 -> 020 -> 021` on isolated DB passed (`exit 0`).
- **Architectural Validation (`scripts/validate_architecture_docs.py`):** **PASSED** (`exit 0`, sha256 `a6489823922577609f59f7377412cacc691485d2fae271c2ca48dc193b877ad3`).
- **Note on Excluded Suites:** `backend/tests/e2e_browser/` was excluded locally because `playwright` is not installed in `backend/venv`.
