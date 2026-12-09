# AIS 4.1 Cycle 4f.1 — Acceptance Threshold Approval Enablement (`AIS_3_0_INDEPENDENT_HOLDOUT_100`)

## 1. Root-Cause Investigation Summary
- **Backend / Database (Existing):** `AIS33_PREREGISTERED_THRESHOLDS`, `GET /api/ais32/acceptance-thresholds`, and `POST /api/ais32/acceptance-thresholds/decision` already existed in `ais32_intelligence.py` + `ais32_benchmark_service.py` backed by `AuditLog` (`resource_type="AIS33_ACCEPTANCE_THRESHOLDS"`).
- **UI & Governance Gaps Identified:**
  1. The global landing toolbar **`Agent Intelligence Studio -> More Actions`** lacked an **Acceptance Thresholds** entry (the only prior button was an inline toggle inside rule-level `Ais32IntelligencePanel` scoped to `AIS_3_3_PILOT_COHORT`).
  2. `POST /api/ais32/acceptance-thresholds/decision` allowed only `require_admin` (excluding `SOC_Manager` / SOC Lead), lacked `cohort_id` and frozen intelligence `configuration_hash` binding, lacked explicit schema protection (`extra="forbid"`) against unexpected body fields, lacked DB GT-3 reconciliation for `AIS_3_0_INDEPENDENT_HOLDOUT_100` with tenant isolation, and `AIS32` / `AIS31` live benchmark runners did not enforce threshold approval before executing against `AIS_3_0_INDEPENDENT_HOLDOUT_100`.

## 2. Implemented Changes (Zero Duplicate Modules)
- **Backend (`ais32_benchmark_service.py`, `ais31_benchmark_service.py`, `ais32_intelligence.py`, `ground_truth.py`):**
  - Added `AIS32BenchmarkService.get_frozen_cycle5_configuration()` binding `AIS41-C4F-CANDIDATE` (`AIS41_C4F_TRUSTWORTHY_v4.1-c4f-trustworthy`), `Qwen/Qwen3-14B-AWQ`, validator/governance `3.5.0`, deterministic evaluator `3.6.1`, `threshold_hash` (`72ffe6365a7cbf079a6e2813588b5157533e896c37b85084048ee9f5d8c8562b`), and canonical `configuration_hash` (`64e08e75e936b3b530fa898e106cacadf646d2bb742ff1542082340d54a54fb4`).
  - Added `AIS32BenchmarkService.get_cohort_gt3_reconciliation()` reusing `GroundTruthCertificationService._build_progress_counters()` to reconcile `BenchmarkCohortItem` states against locked `AnalystVerdictReview` (`review_mode="BENCHMARK_CERTIFICATION"`) rows with strict `effective_tenant_scope()` isolation and blind label non-exposure.
  - Enabled `Administrator`, `SuperAdmin`, and global-scoped `SOC_Manager` approval/revocation via `require_adjudicator` + `_is_threshold_approver()`, persisting `timestamp`, `approver_username`, `approver_role`, `approver_user_id`, `cohort_id`, `threshold_hash`, `configuration_hash`, and `notes` in `AuditLog`. Rejects unauthorized roles (`403`), tenant-restricted non-global managers (`403`), and modified/unexpected fields (`extra="forbid"` -> `422`), and auto-invalidates approvals on hash mismatch.
  - Enforced explicit threshold approval (HTTP `409 Conflict` / `PermissionError`) before live execution on `AIS_3_0_INDEPENDENT_HOLDOUT_100` across both `AIS32BenchmarkService.execute_mode_run` (`POST /api/ais32/runs/execute`) and `AIS31BenchmarkService.create_or_resume_run` (`POST /api/ground-truth/ais31/cohorts/{cohort_key}/runs`).
- **Frontend (`AcceptanceThresholdsModal.tsx`, `agent-intelligence-studio/page.tsx`, `Ais32IntelligencePanel.tsx`, `api.ts`):**
  - Added **`Acceptance Thresholds`** under `Agent Intelligence Studio -> More Actions` opening the read-only Cycle 5 modal displaying all **12 preregistered Cycle 5 thresholds** from `08_FINAL_ACCEPTANCE_AND_CYCLE5_READINESS.md`, frozen `AIS41-C4F-CANDIDATE` / `Qwen/Qwen3-14B-AWQ` hashes, live DB-reconciled `AIS_3_0_INDEPENDENT_HOLDOUT_100` GT-3 counters & tenant scope, authorized Admin / SOC Lead approval/revocation controls, and persistent audit log history.

## 3. Verification Results (Pre-Deploy Local Regression + Live Deploy Target)
- **Backend Pytest (10 suites):** `62 passed` (`0` failed, `0` skipped), including `test_ais_4_1_cycle4f1_thresholds.py` (`test_ais_4_1_cycle4f`, `test_ais_3_5_readiness`, `test_ais_3_4_fasttrack`, `test_ais_3_3_closeout`, `test_ais_3_1_holdout_benchmark`, `test_ais_2_4a_tp_grounding`, `test_ais_2_4_regression`, `test_ais_2_3b_1_regression`, `test_ais_2_3a_integrity`). *(Note: standalone `test_ais_3_2_universal_intelligence.py` has a pre-existing unrelated `len(SUPPORTED_CONTEXT_TYPES) == 17` failure where count is `18`.)*
- **Frontend Tests & Production Build:** `21/21` `.mjs` unit test suites pass (`tests/ais-4-1-cycle4f1-thresholds.test.mjs` included); `npm run build` (`21/21` Next.js routes) passes cleanly.
- **Architecture Docs:** `validate_architecture_docs.py` `OK` (`sha256=a5467245a1744c6c...`).

## 4. Exact UI Navigation & Remaining Manual Actions
- **UI Navigation for Owner Sign-Off (`MA-03`):**
  1. Log in as Global `Administrator` (`admin`) or open Agent Intelligence Studio.
  2. Navigate to **`/agent-intelligence-studio`** (**Agent Intelligence Studio**).
  3. Click **`More Actions`** (top-right toolbar) -> **`Acceptance Thresholds`** (direct deep-link: `/agent-intelligence-studio?tab=acceptance_thresholds`).
  4. Review the 12 read-only Cycle 5 thresholds, frozen `AIS41-C4F-CANDIDATE` / `Qwen/Qwen3-14B-AWQ` `configuration_hash`, and live `AIS_3_0_INDEPENDENT_HOLDOUT_100` DB GT-3 reconciliation, enter optional justification notes, and click **`Approve Acceptance Thresholds`**.
- **Remaining Manual Actions Before Cycle 5 Execution:**
  1. **`MA-01` (Critical):** Complete the remaining **79** 2nd blind human reviews on `AIS_3_0_INDEPENDENT_HOLDOUT_100` (`/human-review-queue`).
  2. **`MA-02` (Critical):** Adjudicate the **5** pending conflicts (`16164, 15540, 14471, 15166, 5590`) on `AIS_3_0_INDEPENDENT_HOLDOUT_100` (`/human-review-queue`).
  3. **`MA-03` (High):** Explicitly approve Cycle 5 acceptance thresholds via `Agent Intelligence Studio -> More Actions -> Acceptance Thresholds`.
