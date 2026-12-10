# AIS 4.2a — Ground Truth Integrity & Security Reconciliation (Phase B / MA-42-03)

## 1. RBAC & Temporary Access Restoration (`analyst_b`)
- Restored user `analyst_b` (`acc2c1bc-ac6d-4411-a0a1-c33953fb15ca`) from temporary `GLOBAL` (`customer=null`) scope back to `customer='GDC_NOC'` via `PATCH /api/users/acc2c1bc-ac6d-4411-a0a1-c33953fb15ca` after explicit user authorization.
- Confirmed `ais42_dataset_gov`: `AIS_2_6E_FROZEN_20` (20 locked GT2), `AIS_3_0_INDEPENDENT_HOLDOUT_100` (100 frozen, 245 locked reviews, 100 GT3), `AIS_3_3_PILOT_COHORT` (40 frozen, **0 locked reviews**, untouched).

## 2. Historical GT Discrepancy Audit (`16135` & `12450`)
- Both `16135` (`PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST`, `gyanhigyan.com`, `Arts and Culture`) and `12450` (`PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST`, `ad.doubleclick.net`, `Advertising`) remain **locked `GT3_CERTIFIED` (`TRUE_POSITIVE`)** — untouched per invariance policy.
- **Root Cause**: **Reviewer rationale contradiction + security-objective interpretation ambiguity**: Reviewer 1 (`admin`) voted `FALSE_POSITIVE` (single blocked ordinary web traffic). Reviewer 2 (`analyst_b`) voted `TRUE_POSITIVE` while writing contradictory benign prose (`"no malicious activity was observed"` / `"traffic appears to be legitimate"`). Adjudicator (`analyst_c`) voted `TRUE_POSITIVE` treating blocked policy-violation attempts as requiring verification rather than benign noise. Submitted for optional manual human adjudication without silently modifying locked GT.
