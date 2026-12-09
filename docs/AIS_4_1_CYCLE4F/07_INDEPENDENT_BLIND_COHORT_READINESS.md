# 07 — Independent Blind Benchmark Cohort Readiness (Phase G)

## Live Cohort Comparison (`AIS_3_0_INDEPENDENT_HOLDOUT_100` vs `AIS_3_3_PILOT_COHORT`)
| Metric | `AIS_3_0_INDEPENDENT_HOLDOUT_100` (Proposed Primary Cycle 5) | `AIS_3_3_PILOT_COHORT` (Separate) |
|---|---|---|
| Total Incidents | `100` | `40` |
| 1st Reviews Completed | `0` / `100` | `0` / `40` |
| 2nd Reviews Completed | `0` / `100` (`16` agreed + `5` conflicts) | `0` / `40` |
| GT-3 Certified | **`16`** (`79` GT-2 awaiting 2nd review) | **`0`** (`40` GT-0 unreviewed) |
| Pending Conflicts | `5` | `0` |
| Quarantined | `0` | `0` |
| Confirmed Exposure | `0` (`{'HISTORICAL_LABEL_EXISTS_BUT_MASKED': 87, 'VERIFIED_NO_DETECTED_EXPOSURE': 13}`) | `0` (`{'HISTORICAL_LABEL_EXISTS_BUT_MASKED': 24, 'VERIFIED_NO_DETECTED_EXPOSURE': 16}`) |
| Rule-Family Diversity | **`30` distinct rules** | `4` distinct rules (`22` single web-pol rule) |
| Tenant Distribution | `{'Demo-SOC': 59, 'GDC_NOC': 39, 'Super': 2}` | `{'Demo-SOC': 11, 'GDC_NOC': 29}` |
| DEV20 Incident ID Overlap | `0` (`[]`) | `0` (`[]`) |
| DEV20 Evidence SHA-256 Overlap | `0` (`raw_evidence_sha256` & `raw_logs_sha256` disjoint) | Disjoint membership (`0` ID overlap) |
| Internal Near-Duplicate Raw Logs | `3` exact `raw_logs_sha256` dupes (`6` cross-rule flagged) | `2` raw_event hash mismatches (`15884`, `15818`) |
| Blind Review & RAG/Learning Exclusion | `blind_review_enforced=true`, `excluded_from_learning=true` | `blind_review_enforced=true`, `excluded_from_learning=true` |
| Independent Accuracy Eligibility | **Not yet ready** (`84` incidents require 2nd review/adjudication for 100/100 GT-3) | **Not ready** (`0/40` reviewed; low rule diversity) |

## Strategy & Isolation Guarantees
- **Primary Cycle 5 Cohort:** `AIS_3_0_INDEPENDENT_HOLDOUT_100` (`30` rules, `3` tenants, `0` DEV20 overlap, `0` confirmed exposure, `100` 1st reviews already done).
- **Pilot Cohort Kept Separate:** `AIS_3_3_PILOT_COHORT` (`40` incidents across only `4` rules) remains separated and blocked pending human review and threshold approval.
- **Zero Holdout Exposure:** Zero holdout GT labels were queried, inspected, or used in any Cycle 4f prompt, validator, or governance change.
