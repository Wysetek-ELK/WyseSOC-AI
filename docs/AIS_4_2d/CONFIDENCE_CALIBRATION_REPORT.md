# AIS 4.2d Confidence Calibration Report

**Phase:** AIS 4.2d  
**Target Model:** `Qwen/Qwen3-14B-AWQ` (`verdictum-cortex-01`)  
**Evaluation Basis:** Completed Live Benchmarks on Server 1 + Server 2  

## 1. Summary Metrics Comparison

| Run Key | Cohort | Mode | Evaluated N (GT) | ECE | Brier Score | 90-100 Confidence Band Accuracy |
|---|---|---|---:|---:|---:|---|
| `AIS42D-AIS_4_1_DEV20-MODE_C-20261211124104` | `AIS_4_1_DEV20` | Mode C (`AIS42D`, `6a6ff4f4`) | 20 (`2 TP / 18 FP`) | 5.00% | 0.0025 | 100.0% (`N = 10`) |
| `AIS42B-DEV20-CANDIDATE-R2` | `AIS_4_1_DEV20` | Mode B (AIS 4.2b ref) | 20 (`2 TP / 18 FP`) | 6.54% | 0.0056 | 100.0% (`N = 11`) |
| `AIS42B-H100-CANDIDATE` | `AIS_3_0_INDEPENDENT_HOLDOUT_100` | Mode B (AIS 4.2b ref) | 100 (`29 TP / 65 FP / 6 Inc`) | 8.90% | 0.1479 | 85.71% (`N = 28`) |

> **Scope Note:** Post-prompt-compaction commit `5394ca6aff98a3fc179f7aa1071423e9d1af7070` (`AIS42D` DEV20 R2) and the 100-incident `AIS_3_0_INDEPENDENT_HOLDOUT_100` live `MODE_C` benchmark remain pending execution (see `FOUR_AGENT_LIVE_BENCHMARK_REPORT.md` and `REMAINING_MANUAL_ACTIONS.md`).

## 2. Calibration Findings

1. **Zero Overconfident Errors in Completed Live `MODE_C` (`AIS_4_1_DEV20`):**
   - Every binary verdict emitted (`tp = 1`, `tn = 9`, `fp = 0`, `fn = 0`) was scored in the `90-100` confidence band and achieved `100.0%` precision/accuracy (`10/10`, 95% Wilson CI `[72.25%, 100.0%]`).
   - Brier score improved from `0.0056` (`AIS42B-DEV20-CANDIDATE-R2`) to `0.0025`, and Expected Calibration Error (ECE) improved from `6.54%` to `5.00%`.

2. **Conservative Abstention Behavior Preserved Under Governance:**
   - The `10` abstained incidents (`tp_abst = 1`, `fp_abst = 9`) routed cleanly to `ESCALATED` / `ANALYST_REVIEW` rather than emitting low-confidence binary guesses.
   - `Validator Rejection Rate` on `AIS42D-AIS_4_1_DEV20-MODE_C-20261211124104` dropped to `0.0%` compared to `5.0%` on `AIS42B-DEV20-CANDIDATE-R2`, confirming tighter alignment between Dynamic Prompt instructions and Independent Verdict Governance constraints.

3. **H100 Calibration Baseline vs. Pending Validation:**
   - Historical `AIS42B-H100-CANDIDATE` exhibited `8.90%` ECE, `0.1479` Brier score, and `85.71%` accuracy in the `90-100` band (`3` false positives and `4` false negatives out of `41` binary verdicts).
   - Executing the full `100`-incident live `MODE_C` run on `AIS_3_0_INDEPENDENT_HOLDOUT_100` under `5394ca6a` is required before asserting calibrated generalization at `N = 100`.
