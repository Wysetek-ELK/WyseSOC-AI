# Phase 2d Report 2 — Assisted Administrative Reconciliation & Simplification Checklist

- **Evidence Policy:** This report separates **verified facts** (from existing Phase 1a/2 audit records and source code) from **live Server 1 DB state** (currently inaccessible directly from this local Windows session because the UPLA `FULL_WORKFLOW` hook blocks direct `ssh root@172.26.41.240` and no attached Server 1 `[OBS-01c]`/`[OBS-02b]`/`users`/`audit_logs` dump was supplied).
- **No Unauthorized Live Mutations:** Zero accounts reactivated, zero credentials created, zero audit records deleted, zero authorizations approved, and zero historical gaps reopened automatically.

---

## 1. Task 2 — Evaluation User Governance (`eval_admin`, `eval_analyst`, `eval_other`)

| Account | Known Record & Prior Admin Action | Verified Code Controls (`users.py`, `deps.py`, `TokenRevocationService`) | Live Server 1 Verification Status |
| :--- | :--- | :--- | :--- |
| `eval_admin` (`u-admin-eval-test`) | Test fixture; **Admin GUI deactivation completed** in prior cycle | `PATCH /api/users/{id}` sets `is_active=False`, writes `token_invalid_before` + Redis invalidation key (`token_revocation_service.py:122`), and records `USER_UPDATE` in `AuditLog` | **UNVERIFIED LIVE / FAIL** *(live DB `is_active`, `token_invalid_before`, `audit_logs`, and Redis invalidation state not supplied locally)* |
| `eval_analyst` (`u-analyst-eval-test`) | Test fixture; **Admin GUI deactivation completed** in prior cycle | Same enforced path (`deps.py:58-75` rejects inactive users & tokens issued before `token_invalid_before`) | **UNVERIFIED LIVE / FAIL** *(same)* |
| `eval_other` (`u-other-tenant-eval-test`) | Test fixture; **Admin GUI deactivation completed** in prior cycle | Same enforced path (`is_active=False`, `token_invalid_before`, `AuditLog` preserved) | **UNVERIFIED LIVE / FAIL** *(same)* |

**Discrepancy Requiring Human / Operator Verification:** Confirm on live Server 1 PostgreSQL (`users` + `audit_logs`) that all three accounts show `is_active = false`, non-null `token_invalid_before`, zero lingering privileged sessions, and intact `USER_UPDATE` audit logs. Do not reactivate or delete audit rows.

---

## 2. Task 3 — Tenant Access Reconciliation (`analyst_c`, `tenant_b_user`)

| Account | Known Server 1 Identity (`OBS-02` Baseline) | Enforced Isolation Rules (`tenant_scope.py`, `users.py`) | Pending Administrator Decision |
| :--- | :--- | :--- | :--- |
| `analyst_c` (`ea270284-a10c-493e-91cd-fd7377066dd0`) | `SOC_Manager`; adjudicated `10/20` `AIS_4_1_DEV20` blind GT-3 conflicts; flagged in `OBS-02` unassigned/`DEFAULT` tenant check | Non-admin accounts with `NULL`/`DEFAULT`/`GLOBAL` customer fail closed across all endpoints (`403`/`PermissionError`). `SOC_Manager` cross-tenant access is denied unless scoped to a valid customer. | **UNVERIFIED LIVE / FAIL** — Inspect current `users.customer` + `audit_logs` on Server 1 and explicitly assign authorized tenant (never infer tenant solely from historical incident counts) or confirm intended status via GUI (`PATCH /api/users/{id}`). |
| `tenant_b_user` (`295523f1-2dd2-4e2c-8f5e-c70595bdb193`) | Runtime non-admin account flagged in `OBS-02` (`4` invalid non-admin tenant assignments) | Non-admin users cannot access other tenants or approve org contexts. | **UNVERIFIED LIVE / FAIL** — Inspect live `role`/`customer`/`is_active` on Server 1 and either assign intended tenant or deactivate via `/governance-access` (`PATCH /api/users/{id}`). |

---

## 3. Task 4 — Historical Authorization Gap Reconciliation (`29` `AUTO_RESOLVED` Gaps)

### Live Baseline Summary vs Missing Per-Row Detail
- **Confirmed Aggregate Metrics (from `02_RUNTIME_CONTEXT_IMPACT_REPORT.md`):**
  - Total historically `AUTO_RESOLVED` `ORGANIZATIONAL_AUTHORIZATION` rows on Server 1: **`29`** (`27` `P0`, `2` `P1`, `29` with `0` context references, `29` with `reconciliation_status = UNSET`, `10` with `0` recorded entities).
  - Active explicit authorizations in `ais32_organizational_contexts`: **`0`** (all `100` live records are `63` `SECURITY_POLICY`, `26` `ASSET_INVENTORY`, and `11` `INTERNAL_IP_RANGE` with `0` explicit authorizations).
  - Total open manual action workload baseline recorded prior to triage: **`1,437`** open items (plus **`11`** open org gaps).
- **Live Gap:** **0/29 individual gap rows** could be retrieved or audited row-by-row from this Windows session because Server 1 `manual_action_items` rows were neither attached in workspace logs nor reachable over SSH under UPLA `FULL_WORKFLOW`. Because Server 1 holds `0` active explicit authorizations, **0 of the 29 rows can be validly closed on authorization proof today**, and exact split across `DUPLICATE_OR_OBSOLETE` vs `STILL_UNRESOLVED` vs `INSUFFICIENT_HISTORICAL_EVIDENCE` awaits running read-only classification against Server 1.
- **Zero-Code Automated Grouping & Assisted Batch Triage Already Deployed (`db638ef8b362a52f9f6b7afb7d0188486009c7b1`):**
  - Read-only classifier endpoint: `GET /api/ais32/manual-actions/historical-org-gaps` (`ManualActionCenterService.classify_historical_auto_resolved_org_gaps`, returns `items`, `classification_counts`, and `selective_reopen_candidates` across the 4 buckets without modifying records; missing entity details alone never prove obsolescence).
  - Controlled batch reopen endpoint (admin-only, explicit `approval_reason` >= 5 chars, HMAC-signed `AuditLog` + `audit_history_json` preservation): `POST /api/ais32/manual-actions/historical-org-gaps/reopen`.
  - No individual incident observations are ever promoted to authorization proof.

---

## 4. Task 5 — Consolidated Administrative UX Checklist (Existing UI & Services Only)

> **Outstanding Manual / Verification Work Remaining:** `3` governance reconciliation workflows covering the live `eval_*` verification, `2` tenant-account decisions (`analyst_c`, `tenant_b_user`), and the `29` historical `AUTO_RESOLVED` gap dispositions (plus downstream onboarding/certification in the `1,437` + `11` Phase 2 operational backlog). `MANUAL_ACTIONS_REQUIRED` is **not** `0`.

| # | Exact Navigation Path / Endpoint | Required Role | Pending Decision / Check | Supporting Evidence to Inspect | Recommended Action | Acceptance Criteria |
|---|---|---|---|---|---|---|
| **1** | **Operator SSH Shell on `server-1`** (`/opt/wysesoc-ai`) -> `bash docs/phase-1a-governance-closeout/phase1a_server1_readonly_diagnostics.sh /opt/wysesoc-ai` | Host Operator + Admin Review | Capture read-only `[OBS-01c]`, `[OBS-02b]`, `users` (`eval_*`, `analyst_c`, `tenant_b_user`), & `audit_logs` evidence | Server 1 PostgreSQL (`BEGIN TRANSACTION READ ONLY`) & Redis bounded `SCAN` | Run existing hardened read-only diagnostic script (exit `0`, mode `0600`) | Sanitized report shows `is_active=false` & `token_invalid_before != NULL` + `USER_UPDATE` audit logs for all `3` `eval_*` users, current state for `analyst_c`/`tenant_b_user`, and all `29` `[OBS-01c]` rows |
| **2** | **UI:** `/governance-access` (`Users` & `Audit Logs` tabs) -> **API:** `PATCH /api/users/{user_id}` | `Administrator` (`is_platform_admin`) | Assign verified customer scope or deactivate `analyst_c` (`ea270284-...`) & `tenant_b_user` (`295523f1-...`); confirm `eval_*` revocation | `[OBS-02b]` output + `GT-3` adjudication history (`analyst_c`) | Assign authorized tenant `customer` via GUI Edit User (never raw SQL), triggering automatic `TokenRevocationService.invalidate_user_sessions` & `USER_UPDATE` audit log | `0` active non-admin accounts with `NULL`/`DEFAULT`/`GLOBAL`/unassigned customer; `AuditLog` entries verified |
| **3** | **UI:** `/agent-intelligence-studio?tab=manual_actions` & `/agent-intelligence-studio?tab=organizational_intelligence` -> **API:** `GET /api/ais32/manual-actions/historical-org-gaps` & `POST .../reopen` | `Administrator` / `SuperAdmin` | Triage the `29` historically `AUTO_RESOLVED` org gaps (`0` currently covered by explicit auth) | `[OBS-01c]` + `GET /api/ais32/manual-actions/historical-org-gaps` output (`classification`, `affected_rules`, `affected_incidents_count`) | Review `STILL_UNRESOLVED` (`selective_reopen_candidates`); submit explicit `approval_reason` to `.../reopen` only for genuinely unresolved active gaps; route any valid entity onboarding via assisted Method B (`attestation_confirmed=True` + real ITSM/change ticket) | `29/29` gaps explicitly reconciled (`VALID_RESOLUTION` / `DUPLICATE_OR_OBSOLETE` / reopened `OPEN` / scoped re-discovery), HMAC `AuditLog` signed, zero auto-approvals |

```json
{
  "manual_actions_required_zero": false,
  "administrative_workflows_pending": 3,
  "evaluation_users_checked": {
    "accounts": ["eval_admin", "eval_analyst", "eval_other"],
    "code_and_gui_deactivation_confirmed": true,
    "live_server1_token_audit_verified": "FAIL_UNVERIFIED_LIVE"
  },
  "tenant_reconciliation": {
    "accounts": ["analyst_c", "tenant_b_user"],
    "live_server1_verified": "FAIL_UNVERIFIED_LIVE"
  },
  "historical_org_gaps": {
    "total": 29,
    "reviewed_row_by_row_locally": 0,
    "requiring_human_decisions": "UNVERIFIED_PENDING_LIVE_OBS_01C_EXPORT_UP_TO_29",
    "read_only_classifier_endpoint": "GET /api/ais32/manual-actions/historical-org-gaps",
    "controlled_reopen_endpoint": "POST /api/ais32/manual-actions/historical-org-gaps/reopen"
  }
}
```
