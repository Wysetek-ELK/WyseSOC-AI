# Phase 2a Report 1 — Root Cause Analysis & Concurrency Remediation

- **Baseline SHA at Entry:** `0bd13768a9ad0f0292833807aa6c0e00ef36016f`
- **Failing Runtime Evidence:** `/tmp/phase1a_isolated_integration_20261215T130528Z_559934.txt` (`2 passed, 1 failed, 0 skipped` on Server 1 PostgreSQL 16.15 + native Redis + Python 3.12).
- **Failing Assertion:** `tests/test_phase1a_pg_redis_integration.py:195` (`assert len(successes) == 1` — actual `2` successful `OrganizationalContextRecord` approvals).

---

## 1. Proven Root Causes

1. **Non-Atomic Read-Check-Write under PostgreSQL `READ COMMITTED` (`organizational_context_service.py`):**
   - `approve_or_revoke_record()` previously executed a plain `SELECT * FROM ais32_organizational_contexts WHERE id = :id` without `FOR UPDATE`, checked `int(rec.record_version) != int(expected_record_version)` in Python, and then executed an ORM `UPDATE ... WHERE id = :id` without checking `record_version = initial_version` in SQL.
   - Under PostgreSQL 16.15's default `READ COMMITTED` isolation level, two concurrent `asyncio.gather()` sessions (`sx1`, `sx2`) both read `record_version = 1` before either committed, both passed the Python version check, and after `sx1` committed (`record_version = 2`), `sx2`'s unguarded `UPDATE ... WHERE id = :id` overwrote the row cleanly without raising a conflict (`len(successes) == 2`).
   - Additionally, without `.execution_options(populate_existing=True)`, long-lived sessions (`expire_on_commit=False`) could read a stale identity-map version after external session commits.
2. **Latent Parameter Mismatch in `test_phase1a_pg_redis_integration.py:306`:**
   - The 7-IP reconciliation step passed `actor_is_admin=True, actor_username="admin_pg"` to `OrganizationalContextService.create_context_record()`, which accepts `is_admin` and `created_by`.
3. **Unsupported `initdb -q` & Missing Startup Failure Guards (`phase1a_isolated_integration_tests.sh`):**
   - PostgreSQL 16 `initdb` does not accept `-q` in either the root (`su -s /bin/sh postgres`) or non-root branch, and missing `|| { ...; exit 2; }` guards allowed initialization/startup failures to proceed instead of halting immediately.

---

## 2. Implemented Remediation

| File | Remediation Applied |
|---|---|
| [organizational_context_service.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py) | Added `.with_for_update().execution_options(populate_existing=True)` row locking to `approve_or_revoke_record()`, `update_record()`, and `batch_decide_records()`. Added atomic Compare-And-Swap SQL `UPDATE ... WHERE id = :id AND record_version = :initial_version` checking `rowcount == 1` (raising `ValueError` conflict otherwise) before committing `AuditLog` + refreshing ORM state. |
| [test_phase1a_pg_redis_integration.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/tests/test_phase1a_pg_redis_integration.py) | Preserved all existing assertions without weakening; added concurrent conflicting `APPROVE` vs `REVOKE` assertion on `expected_record_version=1`; fixed `create_context_record(..., created_by="admin_pg", is_admin=True)` keyword args at line 296. |
| [phase1a_isolated_integration_tests.sh](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/phase-1a-governance-closeout/phase1a_isolated_integration_tests.sh) | Removed unsupported `initdb -q` from both root and non-root branches (`>/dev/null`), added immediate `exit 2` failure handlers on `initdb`, `pg_ctl start` (dumping `pg.log`), `psql CREATE DATABASE`, and `redis-server` startup, while preserving isolated ports (`55432`/`16379`), DB/Redis identity checks, and cleanup. |
| [test_phase2_tenant_intelligence.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/tests/test_phase2_tenant_intelligence.py) | Added `test_phase2a_concurrency_cas_duplicate_rollback_and_cache_consistency` covering duplicate prevention, concurrent conflicting `APPROVE` vs `REVOKE`, and cache consistency. |
