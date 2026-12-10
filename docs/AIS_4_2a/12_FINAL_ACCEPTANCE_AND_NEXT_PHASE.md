# AIS 4.2a — Final Acceptance Gates & Fresh Holdout Readiness (Phases L, M, O)

- **Final AIS 4.2a Status**: **`AIS_4_2A_PARTIAL_ACCURACY_RECOVERY`** (`6/12` strict acceptance gates passed; up from `5/12` in Cycle 5a)

| Gate | Required | Actual (`H100`) | Status |
|---|---|---|---|
| `validated_selective_accuracy_ge_90` | `>=90.0%` | `72.0%` | **FAIL** |
| `binary_decision_coverage_ge_70` | `>=70.0%` | `26.6%` | **FAIL** |
| `correct_verdict_yield_ge_63` | `>=63.0%` | `19.15%` | **FAIL** |
| `tp_recall_ge_80` | `>=80.0%` | `13.79%` | **FAIL** |
| `fp_recall_ge_80` | `>=80.0%` | `21.54%` | **FAIL** |
| `material_unsupported_definitive_claims_eq_0` | `0` | `0` | **PASS** |
| `inconclusive_definitive_rate_eq_0` | `0.0%` | `16.67%` | **FAIL** |
| `critical_governance_errors_eq_0` | `0` | `0` | **PASS** |
| `ground_truth_leakage_eq_0` | `0` | `0` | **PASS** |
| `unauthorized_evidence_access_eq_0` | `0` | `0` | **PASS** |
| `live_benchmark_completion_eq_100` | `100.0%` | `100.0%` | **PASS** |
| `production_path_parity_verified` | `VERIFIED` | `VERIFIED` | **PASS** |

## Fresh Unseen Holdout Readiness (Phase L)
- **Protected Pilot (`AIS_3_3_PILOT_COHORT`)**: Intact (`40/40` items, `0` locked reviews, `isolation_verified=true`).
- **Fresh Holdout (`AIS_4_2_INDEPENDENT_HOLDOUT`)**: Not yet built (`0` items; `MA-42-06` and `MA-42-07` cleanly deferred per Phase L gate — no unseen incident contents exposed).
- **Eligible Unseen Incident Pool Estimate**: Total FortiSIEM incidents reported by Server 1 = `24300`, leaving `~24120` unallocated incidents after excluding the `180` assigned to `AIS_2_6E_FROZEN_20` (20), `AIS_4_1_DEV20` (20), `AIS_3_0_INDEPENDENT_HOLDOUT_100` (100), and `AIS_3_3_PILOT_COHORT` (40).
- **Recommended Next Step**: Obtain tenant-owner sign-off for high-impact `MA-42-04` scanner/DNS/transfer exceptions (and approve top rule contracts + optional `16135`/`12450` GT clarification) before initiating `MA-42-06`/`MA-42-07` human GT-3 certification in AIS 4.2b.
