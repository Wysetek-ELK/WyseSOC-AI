# 07 — Protected Cohort & Ground-Truth Integrity Audit

- **Generated:** `2026-11-30` (AIS 3.4 FAST-TRACK Cycle 2)
- **Verification Scope:** Pre-deployment code & Cycle 1 database audit baseline (read-only protected cohort audit; re-verified post-deployment in Phase 10).

---

## 1. Protected & Non-Development Cohorts (Untouched)

All protected evaluation cohorts remain completely isolated from Cycle 2 development tuning, learning, and inference execution:

| Cohort / Partition | Count | Freeze / Isolation Status | GT Provenance / Certification State | Prior Exposure / Leak Checks |
|---|---:|---|---|---|
| `AIS_2_6E_FROZEN_20` | `20` | `is_frozen = true`, `excluded_from_learning = true` | `gt2 = 20`, `gt3 = 0` (`historical_masked_count = 20`) | Never executed in Cycle 2 (`unexposed_count = 0`) |
| `AIS_3_0_INDEPENDENT_HOLDOUT_100` | `100` | `is_frozen = true`, `excluded_from_learning = true` | `gt2 = 100`, `gt3 = 0` (`historical_masked_count = 100`) | Never executed in Cycle 2 (`unexposed_count = 0`) |
| `LOCKED_TEST` | `29` | `blind_isolation_enforced = true`, `related_cluster_overlap_with_non_locked = 0` | `0 TP / 29 FP`; `17` independent human investigation, `1` locked blind review, `29` empty/placeholder `cleared_user` | Historical exposure (`6` benchmark, `17` learning, `28` prompt capture, `0` strictly unexposed); untouched in Cycle 2 |
| `AIS_3_3_PILOT_COHORT` | `40` | `membership_frozen = true` (`sha256: 301a762333b4a2e9d1a34258a1683b91f5f0e565c4aa7b042d5a0fc7e36cb57a`) | `GT0_UNREVIEWED: 40` (`0/40` blind GT-3 certified) | `prior_exposure: 0`, `historical_labels_present_and_masked: 24`, `blind_review_enforced = true` |

---

## 2. Historical Non-Locked & Development Cohort Partitioning

| Partition / Cohort | Total | Human TP | Human FP | Classification & Leakage Rules |
|---|---:|---:|---:|---|
| `TRAIN` | `62` | `6` | `56` | Historical partition; isolated from `LOCKED_TEST` cluster overlap (`0`) |
| `TUNING` | `28` | `1` | `27` | Historical partition; isolated from `LOCKED_TEST` cluster overlap (`0`) |
| `CALIBRATION` | `19` | `1` | `18` | Historical partition; isolated from `LOCKED_TEST` cluster overlap (`0`) |
| `AIS_3_2_DEVELOPMENT` (`6` live incidents) | `6` | `0` certified | `0` certified | `4` `ML_OR_HEURISTIC_CLOSURE`, `2` `DEV_DIAGNOSTIC` (`human_gt_verdict = UNREVIEWED`); never exposed in prompts (`cleared_reason` masked) |

---

## 3. Pilot Cohort Blocking Reasons (Inherited Unmodified)

From read-only `GET /api/ais32/cohorts/ais33-pilot/freeze-audit`:
1. Authoritative pilot rule definitions missing (`2/4`: `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST`, `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES`).
2. Pilot rule contracts awaiting approval (`0/4`).
3. No approved production organizational context records registered (`0/0`).
4. Blind GT-3 certification incomplete (`0/40` certified, `0` disagreements).
5. Preregistered acceptance thresholds awaiting explicit owner approval (`persisted_in_db = false`, `approved_by = null`, `threshold_hash = 72ffe6365a7cbf079a6e2813588b5157533e896c37b85084048ee9f5d8c8562b`).
