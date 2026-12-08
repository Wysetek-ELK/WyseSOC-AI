# 06 — Baseline vs Optimized Live GPU Benchmark Comparison

- **Baseline Run:** `AIS41-C4E-BASELINE-20261208T123710Z` (`AIS41-C4D-CANDIDATE`, `1107.13s`)
- **Optimized Run:** `AIS41-C4E-OPTIMIZED-20261208T130551Z` (`AIS41-C4E-CANDIDATE`, `1131.39s`, deployed commit `564ea115`)
- **Evaluation Population:** Identical `10` GT-3 certified incidents (`155, 8531, 6901, 4317, 12440, 5594, 109, 12331, 18988, 8562`). The `10` unresolved conflict incidents ran for diagnostics (`20/20` total GPU executions per pass) and were excluded from certified accuracy.

## Empirical Comparison Table (`validated_verdict`, GT-3 Certified `N=10`)
| Metric | Baseline (`C4D`) | Optimized (`C4E`) | Delta |
|---|---|---|---|
| Selective Binary Accuracy | `7/7` (`100.0%`) | `8/8` (`100.0%`) | `0.00%` (100% preserved) |
| Decision Coverage | `7/10` (`70.0%`) | `8/10` (`80.0%`) | `+10.00%` (`+1` certified resolved: `8562`) |
| Correct Verdict Yield | `7/10` (`70.0%`) | `8/10` (`80.0%`) | `+10.00%` |
| Abstention Rate | `3/10` (`30.0%`) | `2/10` (`20.0%`) | `-10.00%` |
| Confusion Matrix (TP/TN/FP/FN/ABST) | `2/5/0/0/3` | `2/6/0/0/2` | `+1 TN`, `0` errors |
| TP Precision / Recall | `2/2` (`100.0%`) / `2/2` (`100.0%`) | `2/2` (`100.0%`) / `2/2` (`100.0%`) | `0.00%` (100% preserved) |
| FP Precision / Overall FP Recall | `5/5` (`100.0%`) / `5/8` (`62.5%`) | `6/6` (`100.0%`) / `6/8` (`75.0%`) | `+12.50%` Overall FP Recall |
| TP F1 / FP F1 | `100.0%` / `76.92%` | `100.0%` / `85.71%` | `+8.79%` FP F1 |
| Incorrect Definitive Verdicts | `0/7` (`0.0%`) | `0/8` (`0.0%`) | `0` |
| Validator Rejection Rate | `0/10` (`0.0%`) | `0/10` (`0.0%`) | `0.0%` |
| Unsupported Claims (`unsupported_claim_total`) | `0` (GT-3) / `3` (all-20 raw) | `0` (GT-3 & all-20) | `-3` across all-20 |
| Mean Inference Latency (GT-3) | `55368.43 ms` | `55077.43 ms` | `-291.0 ms` |
| Tokens (Prompt / Completion, GT-3) | `56240 / 4809` | `56437 / 4761` | `+197 / -48` |
| Runtime Success / Overflows / Retries (All 20) | `20/20` / `0` / `0` | `20/20` / `0` / `0` | `100%` |
| Governed Effective Operational (`MODE_B` AIS 3.5 replay gate) | `ANALYST_REVIEW` `10/10` | `ANALYST_REVIEW` `10/10` | Fail-closed safety preserved (`HISTORICAL_RULE_VERSION_UNVERIFIED`) |

## Diagnostic Conflict Population Observation (`N=10`, Excluded from Certified Accuracy)
- Coverage improved from `7/10` to `8/10` as browsing scan `12942` moved from `REQUIRES_ATTENTION` to `FALSE_POSITIVE` (matching Reviewer 1 & Reviewer 2's written rationale), while `10548` & `12058` safely remained `REQUIRES_ATTENTION`.

## 3x Sequential GPU Verdict Repeatability (`N=6 x 3 = 18` Runs)
| Incident | GT-3 Label | R1 | R2 | R3 | Confidence | Agreement |
|---|---|---|---|---|---|---|
| `5594` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `95` | `3/3 (100%)` |
| `18988` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `95` | `3/3 (100%)` |
| `8562` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `95` | `3/3 (100%)` |
| `155` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `65` | `3/3 (100%)` |
| `6901` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `95` | `3/3 (100%)` |
| `12331` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `65` | `3/3 (100%)` |

- **Total Repeatability Agreement:** `18/18` (`6/6` incidents `100.0%` identical verdict + confidence across `3` independent sequential GPU passes).