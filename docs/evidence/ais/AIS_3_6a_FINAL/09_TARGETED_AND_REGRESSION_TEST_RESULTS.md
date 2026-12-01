# 09 — Targeted and Regression Test Results (Phase I)

| Suite / Tool | Command | Result | Status |
|---|---|---|---|
| AIS 3.6a Defect Reproduction (Pre-Fix) | `pytest tests/test_ais_3_6a_defect_reproduction.py -v` | 3 failed in 1.47s (reproduced Defects A, B, C) | REPRODUCED |
| AIS 3.6a Defect Reproduction + Migrations (Post-Fix) | `pytest tests/test_ais_3_6a_defect_reproduction.py tests/test_database_migrations.py -v` | 6 passed in 5.31s | **PASS** |
| AIS 3.6a Mandatory Regression Matrix | `pytest tests/test_ais_3_6a_regression_matrix.py -v` | 6 passed in 5.72s | **PASS** |
| Backend Batch 1 (17 suites: AIS 3.6a, 3.6, 3.5, 3.4, 3.3a, 3.2a, FSI 1.0, migrations, readiness, grounding, GT isolation, blind review, phase1 security, auth, zip guard) | `pytest ... -q` | **104 passed, 0 failed, 0 skipped** in 94.49s | **PASS** |
| Backend Batch 2 (4 suites: AIS 3.2b, 3.3 closeout, heavy TCP e2e, rule parser) | `pytest ... -q` | **28 passed, 0 failed, 0 skipped** in 38.73s | **PASS** |
| **Total Backend Executed** | **21 suites** | **132 passed, 0 failed, 0 skipped** | **PASS** |
| Frontend Test Suites | `npm.cmd --prefix frontend test -- --watchAll=false` | **19 suites passed, 0 failed** | **PASS** |
| Frontend Production Build | `npm.cmd --prefix frontend run build` | **32/32 routes compiled**, 0 TS errors | **PASS** |
| Architecture Consistency Validator | `python scripts/validate_architecture_docs.py` | Verified (`sha256={ARCH_SHA[:16]}...`) | **PASS** |
| Frontend ESLint | `npm.cmd --prefix frontend run lint` | 694 problems (440 errors, 254 warnings) — pre-existing `VAI-19` debt | **PRE_EXISTING_DEBT** |
| `ruff` / `pip-audit` | Checked in `backend/venv` | Not installed in environment | **NOT_VERIFIED** |
