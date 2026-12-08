# 01 — Root Cause Analysis (AIS 4.1 Cycle 4e.1)

## Problem Statement
When independent third reviewer `analyst_c` opened pending conflict incidents in `AIS_4_1_DEV20` on the Human Review Queue (`/human-review-queue`), the UI displayed `"Dual-reviewer quorum already locked for this incident."` with all verdict controls disabled and no visible **Conflict Adjudication** panel. Meanwhile, cohort progress counters dropped `Bench Executed` / `Bench Completed` from `20` to `6` after the 6-incident repeatability run.

## Root Causes Identified
1. **User Role Mismatch (`analyst_c`):** On Server 1 (`GET /api/users`), `analyst_c` (`ea270284-a10c-493e-91cd-fd7377066dd0`) had `role = "SOC Analyst"` instead of `"SOC_Manager"`, because `backend/app/schemas/auth.py` (`UserCreate` / `UserUpdate`) rejected `"SOC_Manager"` (`pattern="^(Administrator|SOC Analyst|Read-Only Viewer)$"`).
2. **Backend RBAC Dependency Exclusion (`backend/app/api/deps.py` & `ground_truth.py`):** `require_admin` (`get_admin_user = require_role(["Administrator"])`) and `require_analyst` (`require_role(["Administrator", "SOC Analyst"])`) both excluded `"SOC_Manager"` (and `"SuperAdmin"`), blocking `/adjudicate`, `/reviews/reopen`, and `/post-certification-comparison` even when service-layer `_user_identity()` allowed `"SOC_Manager"`.
3. **Frontend Visibility & Lock Message Confusion (`GroundTruthCertificationPanel.tsx`):** Because `isAdmin` was `false` for `analyst_c`, Section 6 (`{certification_status === "CONFLICT_PENDING_ADJUDICATION" && isAdmin}`) was hidden completely, leaving only Section 5's disabled verdict buttons and `"Dual-reviewer quorum already locked for this incident."`.
4. **Missing Blind Adjudication & Incomplete Adjudication Form:**
   - Pre-Cycle-4e.1 `get_incident_detail()` exposed `conflict_reviews` (R1/R2 verdicts & notes) and sibling `revisions` to admins/adjudicators *before* binding adjudication was locked, violating blind adjudication.
   - `GroundTruthAdjudicateRequest` and the UI form lacked `confidence_level`, `evidence_sufficiency_status`, and UI inputs for `detection_correctness`, `authorization_context`, `evidence_references`, and blind attestations, and defaulted `adjVerdict` to `"TRUE_POSITIVE"`.
5. **Benchmark Progress Counter Regression (`_load_latest_benchmark_statuses`):** The AIS 3.2/4.1 fallback queried only the single newest `IntelligenceExecutionRecord.run_key` (`AIS41-C4E-REPEAT-R3-*`, `6` incidents), overwriting the earlier `20`-incident `AIS41-C4E-OPTIMIZED-*` progress (`20/20` -> `6/20`).
