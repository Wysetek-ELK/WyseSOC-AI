# 01 — Final GT-3 Reconciliation (`AIS_3_0_INDEPENDENT_HOLDOUT_100`)

## Reconciliation Summary
- **Cohort:** `AIS_3_0_INDEPENDENT_HOLDOUT_100` (`is_frozen=true`, `blind_review_enforced=true`, `excluded_from_learning=true`)
- **Authoritative Database State (Server 1 PostgreSQL):**
  - `total`: **`100`** (`ELIGIBLE: 100`, `quarantined: 0`)
  - `first_reviews_completed_count`: **`100/100`** (`admin`, `Administrator`, `GLOBAL`)
  - `second_reviews_completed_count`: **`100/100`** (`analyst_b`, `SOC Analyst`, `53` prior + `47` new locked `2026-12-09T08:31:55Z–09:35:40Z`)
  - `locked_third_reviewer_adjudications`: **`45`** (`analyst_c`, `SOC_Manager`, `GLOBAL`, `24` prior + `21` new adjudicated `2026-12-09T12:14:42Z–12:52:28Z`)
  - `locked_review_rows_checked`: **`245`**, `counter_mismatch_count`: **`0`**, `db_reconciliation.status`: **`RECONCILED`**
  - `conflict_pending_adjudication`: **`0`**, `gt2_single_review`: **`0`**, `gt0_unreviewed`: **`0`**, `gt1_historical_only`: **`0`**
  - `gt3_certified`: **`94`** (`29 TRUE_POSITIVE`, `65 FALSE_POSITIVE`) | `certified_inconclusive`: **`6`** | `gt3_certified_total_count`: **`100`**
  - `ready_for_full_benchmark`: **`true`**
- **Acceptance Threshold Approval:** `status="APPROVED"`, `approved_by="admin"` (`2026-12-09T07:47:59.645520Z`, `audit_id="029a0e43-50aa-445f-a0b6-991b61953b01"`), `threshold_hash="72ffe6365a7cbf079a6e2813588b5157533e896c37b85084048ee9f5d8c8562b"`, `configuration_hash="64e08e75e936b3b530fa898e106cacadf646d2bb742ff1542082340d54a54fb4"`.

## UI Discrepancy Root Cause (`100/100` vs `94`)
- **Symptom:** The Human Review Queue GT-3 progress bar displayed **`100/100 Certified (100%)`**, whereas the **GT-3 Certified** summary card displayed **`94`**.
- **Root Cause (Certification-State Semantics & Frontend Card Aggregation):**
  - Not stale counters, not incomplete certification, and not DB corruption (`counter_mismatch_count=0`).
  - In `GroundTruthCertificationPanel.tsx`, the progress bar summed `(progress?.gt3_certified ?? 0) + (progress?.certified_inconclusive ?? 0)` (`94 + 6 = 100`), matching `gt3_certified_total_count = 100` and `AcceptanceThresholdsModal.tsx`.
  - The summary card rendered only `progress?.gt3_certified ?? 0` (`94`), excluding the `6` `CERTIFIED_INCONCLUSIVE` items.
- **Exact 6 Discrepant (`CERTIFIED_INCONCLUSIVE`) Incidents (All `Demo-SOC`, Adjudicated by `analyst_c`):**
  1. `6552` — `PH_RULE_ANOMALY_SUCCESSFUL_LOGON` (R1 `INCONCLUSIVE` vs R2 `TRUE_POSITIVE` -> `INCONCLUSIVE`)
  2. `14071` — `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` (R1 `FALSE_POSITIVE` vs R2 `TRUE_POSITIVE` -> `INCONCLUSIVE`)
  3. `14131` — `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` (R1 `FALSE_POSITIVE` vs R2 `TRUE_POSITIVE` -> `INCONCLUSIVE`)
  4. `14152` — `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` (R1 `FALSE_POSITIVE` vs R2 `TRUE_POSITIVE` -> `INCONCLUSIVE`)
  5. `14856` — `PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY` (R1 `FALSE_POSITIVE` vs R2 `TRUE_POSITIVE` -> `INCONCLUSIVE`)
  6. `14857` — `PH_RULE_LARGE_OUTBOUND_XFER` (R1 `FALSE_POSITIVE` vs R2 `TRUE_POSITIVE` -> `INCONCLUSIVE`)
- **UI Remediation Applied Locally:** Updated `frontend/src/components/review/GroundTruthCertificationPanel.tsx` (`gt3-certified-summary-card`) to display `gt3_certified_total_count` (`100`) with `(94 def · 6 inc)` breakdown, and added regression assertions in `frontend/tests/ais-3-1-ui-integrity.test.mjs` (`21/21` suites pass, `next build` passes). Zero human verdicts were modified. Server 1 remains on frozen `84fd9166` pending UPLA Gate 1/2 deployment of this UI fix.

## Tenant Isolation & Temporary Reviewer Scope Audit
- **Tenant Distribution:** `Demo-SOC: 59`, `GDC_NOC: 39`, `Super: 2`.
- **Reviewer Independence:** All `47` newly locked R2 reviews were submitted by `analyst_b` (`excluded_from_learning=true`), and all `21` newly adjudicated conflicts were finalized by `analyst_c` (`prior_reviewers=["admin", "analyst_b"]`, `excluded_from_learning=true`).
- **Scope Change Audit Finding:** `AuditLog` confirms `admin` performed `USER_UPDATE` on `analyst_b` at `2026-12-09T08:23:55.653009Z` (`updated_fields: ["customer", "email", "full_name", "is_active", "role"]`), expanding `analyst_b.customer` from `GDC_NOC` to `null` (GLOBAL) so the remaining `45 Demo-SOC + 2 Super` Round 2 reviews could be completed. Note: `users.py` logs `updated_fields` names without old/new values, and `analyst_b` **currently remains `customer: null` (GLOBAL)** as of `2026-12-09T13:01Z` (recommendation `MA-C5A-01`: restore `GDC_NOC` scope if temporary).
