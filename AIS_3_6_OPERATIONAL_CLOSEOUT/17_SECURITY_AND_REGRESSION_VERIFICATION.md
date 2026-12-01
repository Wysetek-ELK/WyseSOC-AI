# 17 — Security, Isolation & Automated Regression Verification

## Verified Post-Edit Test Suites (`SOC-AI-Agent`)

| Suite / Tool | Command & Scope | Verified Outcome | Status |
|---|---|---|---|
| Backend targeted `pytest` | 14 suites (`test_ais_3_6_readiness.py`, `test_ais_3_5_readiness.py`, `test_ais_3_4_fasttrack.py`, `test_ais_3_2a_hybrid_governance.py`, `test_ais_3_3a_readiness.py`, `test_production_readiness_engine.py`, `test_v1_2_targeted_verification.py`, `test_fsi_1_0_xml_lifecycle.py`, `test_ground_truth_isolation.py`, `test_structured_output_and_injection.py`, `test_phase1_security_controls.py`, `test_ais_2_6f_certification_and_blind_review.py`, `test_auth.py`, `test_zip_guard.py`) | **87 passed, 0 failed** in 77.92s | **PASS** |
| Frontend Jest suite | `npm.cmd --prefix frontend test -- --watchAll=false` | **19 suites passed, 0 failed** | **PASS** |
| Architecture consistency check | `.\backend\venv\Scripts\python.exe scripts/validate_architecture_docs.py` | `OK: Canonical architecture documentation verified (sha256=c58e8ca87102805f...)` | **PASS** |
| `ruff` | Checked in `backend\venv` & PATH | Tool not installed in workspace environment | **NOT VERIFIED** |
| `pip-audit` | Checked in `backend\venv` & PATH | Tool not installed in workspace environment | **NOT VERIFIED** |

## Non-Negotiable Constraints Verification
- **Zero code modifications:** `0` backend/frontend source files altered during closeout continuation (`Server 1` code `8a82eef45c` untouched).
- **Server 2 (`Qwen/Qwen3-14B-AWQ`) untouched:** Never restarted, reconfigured, or switched.
- **No synthetic ground truth or GT-to-prompt leakage:** Verified across both automated test suites and live `AIS36-DEV-20261201073348Z` telemetry.
