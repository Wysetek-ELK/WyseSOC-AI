# 08 — Automated Regression, Security & Build Verification Results

- **Generated:** `2026-11-30` (AIS 3.4 FAST-TRACK Cycle 2)
- **Execution Mode:** Isolated pytest (mocked LLM transport for offline tests; `fortisiem` state isolated from repo) + Next.js unit tests & production TypeScript build. No live Server 2 LLM calls were claimed as test passes here.

---

## 1. Backend Regression & Security Test Suites (`16` suites, `99 passed`, `0 failed`)

Command executed:
```powershell
.\backend\venv\Scripts\python.exe -m pytest backend\tests\test_ais_3_4_fasttrack.py backend\tests\test_ais_3_3a_readiness.py backend\tests\test_ais_3_3_closeout.py backend\tests\test_ais_3_2a_hybrid_governance.py backend\tests\test_ais_3_2b_validation.py backend\tests\test_ais_3_2_universal_intelligence.py backend\tests\test_context_window_8k_16k.py backend\tests\test_token_budgeting.py backend\tests\test_llm_config.py backend\tests\test_model_provider.py backend\tests\test_structured_output_and_injection.py backend\tests\test_independent_verdict_validator.py backend\tests\test_evidence_compaction_and_chunking.py backend\tests\test_phase1_security_controls.py backend\tests\test_ground_truth_isolation.py backend\tests\test_zip_guard.py -v --tb=short
```

Result: **`99 passed in 118.68s (0:01:58)`** (`0 failed`, `0 skipped`).

### Cycle 2 Regression Coverage Verified (`backend/tests/test_ais_3_4_fasttrack.py`)
1. `test_cycle2_incident_106_truncated_tp_never_accepted_or_published`:
   - Reproduces truncated `TRUE_POSITIVE` on `Incident 106` -> validates `ModularVerdictValidator` returns `TRUNCATED_OUTPUT` / `REQUIRES_ATTENTION`, and `VerdictGovernanceEngine.govern` returns `HOLD` / `NOT_ISSUED` (NEVER `ACCEPT` or `PUBLISHED` `TRUE_POSITIVE`).
   - Verifies validator rejection on valid JSON forces `REPLACE -> ANALYST_REVIEW`.
   - Verifies `critical_evidence_dropped` forces `HOLD -> NOT_ISSUED`.
2. `test_cycle2_valid_tp_and_fp_controls_still_accepted`:
   - Confirms genuine complete grounded `TRUE_POSITIVE` and `FALSE_POSITIVE` payloads pass `VALIDATED` and `ACCEPT -> PUBLISHED` without forced abstention.
3. `test_cycle2_shared_budget_bounded_retry_and_invalid_pub_reconciliation`:
   - Verifies `LLMConfigService.resolve_runtime_token_budget` allocates `7168/1024`, `6656/1536`, and `6144/2048` cleanly.
   - Verifies bounded corrective retry recovers from Attempt-1 truncation while preserving `first_attempt_truncations == 1` and `first_attempt_valid == False` alongside `final_attempt_valid == True`.
   - Verifies `compute_governance_effectiveness` reconciles Cycle 1 incident `106` trace to `invalid_assessments_published == 1` and `invalid_definitive_verdicts_published == 1`.

*(Note on `test_ais_3_2_universal_intelligence.py`: `test_ais32_cohort_isolation_benchmark_metrics_and_api_rbac` was updated to assert `full_cohort_decision_coverage_pct == 100.0` and `decision_coverage_pct is None` / `human_certified_sample_count == 0` when seeded with unreviewed `DEV_DIAGNOSTIC` fixtures, matching AIS 3.4 provenance rules.)*

---

## 2. Frontend Unit Tests & Production Build

- **Unit Tests:** `npm.cmd --prefix frontend test` — **19 test files passed, 0 failed, 0 skipped**.
- **Production Build:** `npm.cmd --prefix frontend run build` — **exit code 0** (`Next.js 16.4.5 (Turbopack)`, TypeScript check clean, `32/32` routes generated).

---

## 3. Toolchain & Static Analysis Status

- Python linter (`ruff`): **Not installed** in `backend\venv` (tracked in Backlog `VAI-3`; not falsely reported as passing).
- Frontend ESLint (`npm.cmd --prefix frontend run lint`): Pre-existing repository-wide TypeScript `@typescript-eslint/no-explicit-any` debt (tracked in Backlog `VAI-19`). Cycle 2 change in `Ais32IntelligencePanel.tsx` used typed parameter `val: unknown` on `formatMetricPct` to avoid introducing new `any` violations.
