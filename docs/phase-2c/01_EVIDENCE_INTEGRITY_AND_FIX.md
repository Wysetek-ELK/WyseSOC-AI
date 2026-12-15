# Phase 2c — Evidence Integrity Root Cause & Remediation

- **Deployed SHA Evaluated on Server 1:** `671d486fcdc57a18e23ac3d562e960b91fe7d82b`
- **Observed Server 1 Progress:** Phase 2b concurrency assertions at lines 195–245 **PASSED** (`6.27s -> 1.41s`), Redis tenant isolation **PASSED**, PostgreSQL startup and safeguards **PASSED** (`2 passed, 1 failed, 0 skipped` on `/tmp/phase1a_isolated_integration_20261215T140310Z_561441.txt`).
- **New Failure Target:** `backend/tests/test_phase1a_pg_redis_integration.py:363` (`assert set(gap_row[1]["observed_entities"]) == set(seven_ips[1:])` -> `KeyError: 'observed_entities'`).

---

## 1. Proven Root Cause

Inspection of `backend/app/services/manual_action_center_service.py` and `backend/tests/test_phase1a_pg_redis_integration.py` established two compounding causes (neither caused by PostgreSQL JSONB mutation tracking loss, since `reconcile_actions` assigns fresh `dict` values on `metadata_json` inserts/updates):

1. **Missing `observed_entities` Schema Key on Pending-Record `ORGANIZATIONAL_AUTHORIZATION` Action Items (`backend/app/services/manual_action_center_service.py`, `org_pending_groups` loop):**
   - `reconcile_actions()` builds `ORGANIZATIONAL_AUTHORIZATION` `ManualActionItem` rows from two loops:
     - Loop 1 (`org_pending_groups`): pending/unverified/expired `EXPLICIT_AUTHORIZATION` `OrganizationalContextRecord` rows (`dedup_key = ORG:<CONTEXT_TYPE>:<SCOPE_KEY>`).
     - Loop 2 (`cohort_auth_buckets`): uncovered observed entities across non-protected cohorts and operational incidents (`dedup_key = ORG:<CONTEXT_TYPE>:<CUSTOMER>`).
   - While Loop 2 (`cohort_auth_buckets`) and downstream consumers (`automation_governor.py`, `list_actions()`, `reconcile_historical_org_gaps()`, `OrganizationalContextService`) expect `metadata_json["observed_entities"]` and `metadata_json["observed_entities_status"]`, Loop 1 (`org_pending_groups`) previously omitted both keys.
2. **Unscoped `.fetchone()` Query in Integration Test (`backend/tests/test_phase1a_pg_redis_integration.py:359-363`):**
   - Earlier in `test_pg_transaction_rollback_concurrency_and_tenant_isolation` (line 275), the test created `exp_rec` (`PENDING`, expired, `match_pattern="172.26.30.99"`) for `PG-Tenant-A`.
   - When `reconcile_actions()` ran at lines 344 and 358, Loop 1 (`org_pending_groups`) inserted `ORG:AUTHORIZED_SCANNER:TENANT_WIDE` (`exp_rec`, without `observed_entities`) **before** Loop 2 (`cohort_auth_buckets`) inserted the 7-IP cohort gap `ORG:AUTHORIZED_SCANNER:PG-Tenant-A` (`observed_entities = seven_ips[1:]`).
   - Line 360 queried `WHERE category = 'ORGANIZATIONAL_AUTHORIZATION' AND customer = 'PG-Tenant-A'` with `.fetchone()` and no `dedup_key` filter, returning the `exp_rec` row instead of the 7-IP cohort gap row and raising `KeyError: 'observed_entities'`.

---

## 2. Full Integration Test & Assertion Audit

Audited `backend/tests/test_phase1a_pg_redis_integration.py` end-to-end:
- Production DB and Redis safeguards (`_assert_isolated_pg_target`, `_assert_isolated_redis_target`, `test_refuses_live_ai_verdict_database_and_live_redis`): intact.
- Concurrency `asyncio.gather` assertions (same-version `APPROVE`/`APPROVE` and conflicting `APPROVE`/`REVOKE`), savepoint rollback verification (`s1`), and cache invalidation checks: intact (`1` winner, `1` controlled `ValueError`, `record_version == 2`, zero `SQLSTATE` timeouts).
- Tenant isolation (`PG-Tenant-B`), revocation invalidation, and expiry rejection (`valid_until < now`): intact.
- 7-IP partial onboarding gap assertion (lines 358–364): strengthened by fetching by `dedup_key` (`ORG:AUTHORIZED_SCANNER:PG-Tenant-A` and `ORG:AUTHORIZED_SCANNER:TENANT_WIDE`) and checking both rows explicitly without weakening any assertion.

---

## 3. Minimum Evidence Integrity Correction

1. **`backend/app/services/manual_action_center_service.py` (`org_pending_groups`):**
   - Extracted actual non-wildcard entities already recorded on the underlying `OrganizationalContextRecord` rows (`metadata_json.observed_entities`, `metadata_json.allowed_ips`, `metadata_json.allowed_hosts`, `rec.match_pattern`) and persisted `"observed_entities"` (`[:20]`) and `"observed_entities_status"` (`"PENDING_RECORD"`) in `metadata`. No entities or defaults are fabricated when underlying records contain none (`[]`).
2. **`backend/tests/test_phase1a_pg_redis_integration.py`:**
   - Replaced unscoped `.fetchone()` with `dedup_key`-keyed lookup across `PG-Tenant-A` `ORGANIZATIONAL_AUTHORIZATION` rows:
     - Verifies `ORG:AUTHORIZED_SCANNER:PG-Tenant-A` is `OPEN`, has `"observed_entities"` equal to `set(seven_ips[1:])`, and marks `seven_ips[0]` as `"APPROVED"`.
     - Verifies `ORG:AUTHORIZED_SCANNER:TENANT_WIDE` (`exp_rec`) is `OPEN`, preserves `"172.26.30.99"` in `"observed_entities"`, and retains `exp_rec.id` in `"record_ids"`.

All Phase 2b concurrency protections, atomic CAS updates, tenant isolation guarantees, protected holdout exclusions, and disabled automatic incident closure remain completely preserved.
