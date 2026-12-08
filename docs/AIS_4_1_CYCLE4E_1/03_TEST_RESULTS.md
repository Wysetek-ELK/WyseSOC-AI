# 03 — Test Results (AIS 4.1 Cycle 4e.1)

## Backend Pytest Verification
Command:
```powershell
.\backend\venv\Scripts\python.exe -m pytest backend/tests/test_ais_4_1_cycle4e1_adjudication.py backend/tests/test_ais_4_1_cycle4e.py backend/tests/test_ais_2_6f_certification_and_blind_review.py backend/tests/test_ais_4_0a_security_closeout.py -q
```
- **Result:** `15 passed in 25.73s` (`0` failed, `0` skipped).
- **Verified Synthetic Scenarios (`test_ais_4_1_cycle4e1_adjudication.py`):**
  1. `SOC_Manager` blocked (`403`) on `/api/users` while permitted (`200`) on `/adjudicate`; `SOC Analyst` blocked (`403`) on `/adjudicate`.
  2. Round-1 conflicting reviewer (`admin_r1`) gets `can_adjudicate=False` and `403 INDEPENDENT_ADJUDICATION_REQUIRED` on `/adjudicate`.
  3. Blind adjudication enforced while pending (`conflict_reviews=[]`, `adjudication_result=None`, `prior_conflict_verdicts_hidden=True`, `/post-certification-comparison -> 403`).
  4. `INSUFFICIENT` + binary verdict rejected (`400`); `INCONCLUSIVE` transitions to `CERTIFIED_INCONCLUSIVE`; valid binary adjudication transitions `CONFLICT_PENDING_ADJUDICATION -> GT3_CERTIFIED`, preserves both Round-1 reviews, writes `AnalystReviewAdjudication` + `AuditLog` + `certification_round=2` review, updates counters immediately, and writes `0` `LearningRecord` rows.
  5. Tenant-scoped `SOC_Manager` (`customer="Demo-SOC"`) isolated from `"TenantB"` (`403` on detail & adjudicate).
  6. 20-incident benchmark progress retains `benchmark_executed_count == 20` and `benchmark_completed_count == 20` after a later 6-incident repeatability run.

## Frontend Tests & Production Build
- `npm.cmd --prefix frontend test`: All 20 frontend test suites passed (including updated `tests/ais-3-1-ui-integrity.test.mjs`).
- `npm.cmd --prefix frontend run build`: TypeScript type check + Turbopack production build passed (`21/21` routes).
- `scripts/validate_architecture_docs.py`: `OK: Canonical architecture documentation verified`.

## UPLA Remote Deploy Verification
- UPLA Execution ID: `upla-20261208-141833-8d01fd` (`COMPLETED_FULL_WORKFLOW`), SHA `2c41bce48d67dc57ae7922bc316b7e0744589a55` deployed to Server 1 (`172.26.41.240`).
- Remote Server 1 regression tests (`test_ais_heavy_tcp_e2e.py`, `test_rule_learning_platform.py`, `test_api_422_remediation.py`), frontend `npm run build`, systemd restarts, and `/api/health` all passed.
- Server 2 GPU (`Qwen/Qwen3-14B-AWQ`) remained untouched (`models_http_status=200`).
