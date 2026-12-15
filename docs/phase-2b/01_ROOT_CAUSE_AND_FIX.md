# Phase 2b — PostgreSQL Concurrency Root Cause & Remediation

- **Baseline Deployed Commit Under Investigation:** `e7147339132da33bfe70f8cd7e2eb157851d826d`
- **Target Scope:** Resolve `tests/test_phase1a_pg_redis_integration.py::test_pg_transaction_rollback_concurrency_and_tenant_isolation` failure (`2 passed, 1 failed, 0 skipped`, `assert len(successes) == 1` with `0` successes and runtime jump from `1.39s` to `6.27s`) without adding features, weakening assertions, removing concurrency locks, or increasing timeouts.

---

## 1. Proven Root Cause

In commit `e7147339132da33bfe70f8cd7e2eb157851d826d`, two interacting issues caused the `5000ms` `lock_timeout` starvation (`1.39s -> 6.27s`, `0` successes):

1. **Pre-savepoint `FOR UPDATE` lock leak in `OrganizationalContextService.batch_decide_records()` (`backend/app/services/organizational_context_service.py`):**
   - `batch_decide_records()` executed `select(OrganizationalContextRecord)...with_for_update()` on `[r1, r2]` **before** entering `async with db.begin_nested():`.
   - When the test invoked `batch_decide_records(s1, record_ids=[r1.id, r2.id], action="APPROVE", ...)` where `r2` was `REVOKED`, `ValueError` aborted only the savepoint (`ROLLBACK TO SAVEPOINT`).
   - Because `r1`/`r2` had been locked via `SELECT ... FOR UPDATE` in `s1`'s **outer transaction** prior to `begin_nested()`, PostgreSQL released neither the `s1` outer transaction nor the row locks on `r1`/`r2`.
2. **Unreleased session transaction in test orchestration (`backend/tests/test_phase1a_pg_redis_integration.py`):**
   - After catching `ValueError` from `batch_decide_records(s1, ...)`, `s1` remained open in an idle uncommitted transaction while `asyncio.gather(_approve_once(), _approve_once())` launched sessions `sx1` and `sx2` against `r1.id`.
   - Both `sx1` and `sx2` blocked waiting for `s1`'s unreleased `FOR UPDATE` row lock on `r1` until PostgreSQL's `lock_timeout=5000ms` terminated both (`SQLSTATE 55P03`), leaving `len(successes) == 0` instead of `1` success + `1` controlled conflict.

### Secondary Interaction Resolved During Local Validation
- Adding unconditional `await db.rollback()` inside `approve_or_revoke_record()` / `update_record()` on pre-CAS business validation errors (`ValueError` / `PermissionError`) or zero-row CAS updates expired already-committed ORM instances in caller sessions (causing `MissingGreenlet` in shared-session suites) and, in shared single-connection `StaticPool` test fixtures, aborted sibling uncommitted coroutines.
- Scoping `await db.rollback()` strictly to post-CAS failures (`wrote_mutation=True`) preserves committed ORM state on validation/CAS rejection while still rolling back partial mutations if commit/flush fails.

---

## 2. Implemented Remediation

### A. `backend/app/services/organizational_context_service.py`
1. **`batch_decide_records()`:**
   - Removed `.with_for_update()` from the initial outer `SELECT` and added deterministic ordering (`.order_by(OrganizationalContextRecord.id.asc())`) to prevent multi-row deadlock inversions.
   - Row locks (`with_for_update()`) are acquired inside `async with db.begin_nested():` via `approve_or_revoke_record(..., commit=False)` so savepoint rollback (`ROLLBACK TO SAVEPOINT`) aborts subtransaction row locks safely.
   - Added `started_tx_here = not db.in_transaction()` guard so failures roll back any transaction initiated by `batch_decide_records()` (`if started_tx_here and db.in_transaction(): await db.rollback()`).
2. **`approve_or_revoke_record()` & `update_record()`:**
   - Retained `SELECT ... FOR UPDATE` + `.execution_options(populate_existing=True)` + atomic Compare-And-Swap (`UPDATE ... WHERE id = :id AND record_version = :initial_version`, verifying `rowcount == 1`), deterministic `record_version = initial_version + 1`, and strictly post-commit `invalidate_tenant_cache()`.
   - Tracked `wrote_mutation` so `await db.rollback()` is invoked on exception only after a row mutation has occurred (`wrote_mutation and db.in_transaction()`).

### B. `backend/tests/test_phase1a_pg_redis_integration.py`
- Preserved strict `assert len(successes) == 1` and controlled `ValueError` assertions (no assertion weakening or timeout increases).
- Added explicit `await s1.commit()` transaction boundary after `batch_decide_records` rollback verification before launching concurrent `asyncio.gather` sessions, and `await sx.commit()` after `SET search_path`.
- Added explicit verification that failed `batch_decide_records` does **not** bump tenant cache version (`ver_after_fail == ver_before_fail`), while successful concurrent commit advances `record_version == 2` and bumps tenant cache version cleanly.
- Added SQLSTATE / unexpected-exception diagnostics on both concurrent `APPROVE`/`APPROVE` and `APPROVE`/`REVOKE` `asyncio.gather` checks so any lock timeout or unexpected `DBAPIError` fails loudly with SQLSTATE detail.

### C. `backend/tests/test_phase2_tenant_intelligence.py`
- Updated `test_phase2a_concurrency_cas_duplicate_rollback_and_cache_consistency` to verify deterministic stale-version CAS conflict (`expected_record_version=1` after winning `REVOKE` -> `version=2`), duplicate rejection, batch rollback preservation, and zero cache invalidation on failed transactions.

---

## 3. Security & Architecture Constraints Preserved
- Fail-closed tenant isolation across all context CRUD, batch, and action center operations.
- Method A / Method B evidence provenance and maker-checker dual sign-off intact.
- Protected holdout cohorts excluded; automatic incident closure remains disabled.
- `docs/phase-1a-governance-closeout/phase1a_isolated_integration_tests.sh` retains isolated ports (`55432` PG / `16379` Redis), non-production DB guards, and `initdb` fix from Phase 2a (`bash -n` syntax verified cleanly).
