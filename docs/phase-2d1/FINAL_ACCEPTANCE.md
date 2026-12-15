# Phase 2d.1 — Post-Reopening Verification & Governance Closeout Status

- **Verified Deployed Commit SHA (`server-1`):** `d1aa874b4e155cb06c769d0268485636004eed57` (`upla-20261215-144536-d05928` — `DEPLOYED_AND_VERIFIED`)
- **Reported GUI State:** Administrator reopened all `29` historical organizational authorization gaps (`0` remaining `AUTO_RESOLVED`; prior bucket breakdown: `9` `REOPEN_REQUIRED`, `2` `INSUFFICIENT_EVIDENCE`, `18` `DUPLICATE_OR_OBSOLETE`).
- **`PHASE_3_READY`:** **`NO`** *(Blocked pending live execution output of the fixed consolidated read-only Server 1 command in [MANUAL_ACTIONS.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/phase-2d1/MANUAL_ACTIONS.md) and explicit Administrator dispositions on the `18` duplicates, `2` insufficient-evidence items, and `9` active onboarding gaps)*

---

## 1. Completed Code, Security & Local Verification Baseline (Preserved Without Changes)

| Workstream | Status | Verified Basis |
|---|---|---|
| **Runtime PG 16.15 / Redis Integration** | **PASS (`15/15`)** | 5 consecutive clean Server 1 runs on `db638ef8b362a52f9f6b7afb7d0188486009c7b1` (backend locking/CAS/evidence paths unchanged in `d1aa874b4e155cb06c769d0268485636004eed57`) |
| **Historical Gap Reconciliation UI & Grouping** | **DEPLOYED & PASS** | `ManualActionCenterPanel.tsx` + `api.ts` + `ManualActionCenterService.classify_historical_auto_resolved_org_gaps` / `reopen_selected_org_gaps` (`d1aa874b4e155cb06c769d0268485636004eed57`); backend `11/11` tests PASS, frontend `22/22` test files PASS, Next.js `21/21` routes PASS |
| **Non-Recurrence of Unsupported `AUTO_RESOLVED` (Task 5)** | **PASS (Verified in Code & Tests)** | `_is_authoritatively_verified_resolved()` in `manual_action_center_service.py` requires active `APPROVED` + `VERIFIED` + `has_verified_structured_provenance(rec)` before allowing `AUTO_RESOLVED`; verified via `test_phase2_four_agent_integration_compact_prompt_and_workload_reconciliation` that `reconcile_actions()` leaves reopened unverified gaps `OPEN`; all `3,867` auto-closure policies remain disabled (`is_enabled=false`) |
| **Token Rejection & Tenant Isolation Logic (Task 4)** | **PASS (Verified in Code)** | `deps.py:get_current_user` enforces `HTTP 403` when `not user.is_active` and calls `TokenRevocationService.is_token_revoked` (`HTTP 401` if `iat < token_invalid_before` or Redis `ais40:auth:user_invalid_before:{user.id}` cutoff matches); `tenant_scope.py` restricts `analyst_c` (`Demo-SOC`) & `tenant_b_user` (`GDC_NOC`) strictly to assigned customer |
| **Read-Only Operator Script Correction (Task 3)** | **COMPLETED** | Fixed in [MANUAL_ACTIONS.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/phase-2d1/MANUAL_ACTIONS.md): sync PG driver detection (`psycopg2`/`psycopg`/`pg8000`), sanitized audit output, HMAC `compute_audit_signature` check, effective token rejection verification, and superseding `OPEN` duplicate resolution mapping |

---

## 2. Live Server 1 Verification & Disposition Status (Tasks 1, 2, 4, 6, 7)

> **Why `PHASE_3_READY` remains `NO` cleanly:** Per Phase 2d.1 Task 7 (*"Certify `PHASE_3_READY = YES` only after all mandatory evidence and dispositions are verified"*), this local Windows session cannot run direct SSH queries against `server-1` PostgreSQL/Redis (blocked by UPLA `FULL_WORKFLOW`), and live output from the corrected verification command has not yet been returned.

| Check | Status | Remaining Evidence / Disposition |
|---|---|---|
| **1. Original `29` Action IDs (`status=OPEN`, notes, HMAC `MANUAL_ACTION_SELECTIVE_REOPEN` `AuditLog`)** | **PENDING LIVE SCRIPT OUTPUT** | Run the Section 1 command in [MANUAL_ACTIONS.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/phase-2d1/MANUAL_ACTIONS.md) on `server-1` and confirm `remaining_AUTO_RESOLVED_count=0`, `reopened_historical_items_found=29`, and `sig_valid=True` for all `29` |
| **2. Triage Dispositions (`9` Reopen Required / `2` Insufficient Evidence / `18` Duplicate/Obsolete)** | **PENDING ADMIN DISPOSITIONS** | Verify exact superseding `OPEN` `action_id`s printed by Section 1; Admin marks verified duplicates (`18`) resolved with superseding reference notes, runs scoped discovery / review for `2` `INSUFFICIENT_EVIDENCE` items, and onboards explicit evidence for `9` `REOPEN_REQUIRED` items (never auto-closing) |
| **3. Live Eval Users (`eval_admin`, `eval_analyst`, `eval_other`) & Reconciled Users (`analyst_c=Demo-SOC`, `tenant_b_user=GDC_NOC`)** | **PENDING LIVE SCRIPT OUTPUT** | Confirm live Section 1 output shows `active=False`, `token_invalid_before != NULL`, `effective_reject(inactive=True, pre_cutoff_jwt=True)` for all `3` eval users, `Demo-SOC=True/GDC_NOC=False` for `analyst_c`, `Demo-SOC=False/GDC_NOC=True` for `tenant_b_user`, and `USER_UPDATE` audit logs |

---

## 3. Formal Gate Summary

- **Phase 1a Governance Acceptance:** **`BLOCKED`** *(awaiting single read-only Server 1 script output confirming live `29`-row `AuditLog` signatures + `eval_*` / `analyst_c` / `tenant_b_user` DB proof)*
- **Phase 2 Final Acceptance:** **`BLOCKED`** *(awaiting Phase 1a evidence completion + Administrator triage of the `18` duplicate / `2` insufficient / `9` active reopened items)*
- **`PHASE_3_READY`:** **`NO`** *(Zero code/deployment changes needed — Phase 3 not started)*
