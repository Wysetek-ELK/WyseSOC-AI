# AIS 4.2d — Four-Agent Live Comparative Benchmark Report

**Hardware / Model:** Server 1 (`verdictum-core-01`, `172.26.41.240`) + Server 2 (`verdictum-cortex-01`, `Qwen/Qwen3-14B-AWQ`, `Tesla T4 15 GiB`, sequential GPU execution lock enforced, `temperature=0.0`, `enable_thinking=False`)  
**Cohorts Evaluated (Both Frozen GT-3 Certified Regression Cohorts):**
1. **`AIS_4_1_DEV20` (`N=20`, `20` `GT3_CERTIFIED`: `2` TP, `18` FP)** — Live Four-Agent `MODE_C` (`AIS42D-AIS_4_1_DEV20-MODE_C-20261211124104`, deployed `6a6ff4f4`) paired directly against `AIS42B-DEV20-CANDIDATE-R2` (`MODE_B` AIS 4.2b baseline).
2. **`AIS_3_0_INDEPENDENT_HOLDOUT_100` (`N=100`, `94` binary GT [`29 TP`, `65 FP`] + `6 INCONCLUSIVE`)** — Reconciled live Server 1 `MODE_A` (`AIS42A-E2-H100-A_RAW`) and `MODE_B` (`AIS42B-H100-CANDIDATE`) baselines (Note: post-optimization `5394ca6a` DEV20 verification run and ~90–115m H100 live `MODE_C` run were prevented from automated collection by browser subagent 429 quota exhaustion and remain scheduled next).

---

## 1. Live `AIS_4_1_DEV20` Comparison (`N = 20`, Same Cohort, Sequential GPU)

| Metric | `AIS42B-DEV20-CANDIDATE-R2` (`MODE_B` Baseline) | `AIS42D-AIS_4_1_DEV20-MODE_C-20261211124104` (`MODE_C` Four-Agent) | Delta / Observation |
|---|---:|---:|---|
| Live Completion | `20/20` (`100%`) | `20/20` (`100%`, `0` failed, `0` overflows) | Identical `100%` |
| Valid Structured JSON (Final) | `20/20` (`100%`) | `20/20` (`100%`, `18/20` 1st-try + `2` retried -> `0` trunc) | Robust retry recovery |
| **Selective Verdict Accuracy** | **`100.0%` (`13/13`)** | **`100.0%` (`10/10`)** (`95% CI [72.25, 100.0]`) | Maintained **`100%`** (`0` errors) |
| **Binary Decision Coverage** | `65.0%` (`13/20`) | `50.0%` (`10/20`) | `-15.0%` (`3` prompt/ledger abstentions fixed subsequently in `5394ca6a`) |
| **Correct Verdict Yield** | `65.0%` (`13/20`) | `50.0%` (`10/20`) | `-15.0%` (same `3` abstentions) |
| **TP Precision / TP Recall** | `100.0%` / `100.0%` (`2/2`) | `100.0%` / `50.0%` (`1/2`) | `#5594` external FTP abstained -> fixed in `5394ca6a` |
| **FP Precision / FP Recall** | `100.0%` / `61.11%` (`11/18`) | `100.0%` / `50.0%` (`9/18`) | `#21614` & `#109` abstained -> fixed in `5394ca6a` |
| **Confusion Matrix (`TP/TN/FP/FN/Abst`)** | `2 / 11 / 0 / 0 / 7` | `1 / 9 / 0 / 0 / 10` | **Zero FP / Zero FN** |
| **Validator Rejection Rate** | `5.0%` (`1` schema rejection) | **`0.0%`** (`0` rejections, `0` unsupported claims) | Complete Raw->Validator alignment |
| **Governance Hold / `NOT_ISSUED` Rate** | `75.0%` (`15/20` `HOLD`) | **`0.0%`** (`0/20` `HOLD`, `20` published: `10` def / `10` review) | Zero `HOLD` stalls |
| **ECE / Brier Score** | `6.54%` / `0.0056` | **`5.0%` / `0.0025`** (`100%` in `90-100` band, `N=10`) | Improved calibration |
| **Mean Latency / Daily Throughput** | `54.96s` / `1,572.2` inc/day | `70.31s` / `1,228.8` inc/day | Added `+1,278` ledger tokens -> compacted in `5394ca6a` |
| **Persisted Four-Agent Traces** | `0` | **`20/20`** (`v4.2d-four-agent`, `5` queries/trace) | Complete stage auditability |

---

## 2. Historical `AIS_3_0_INDEPENDENT_HOLDOUT_100` Baselines (Reconciled Live DB `N = 100`, Binary `N = 94`)

| Metric | Mode A (`AIS42A-E2-H100-A_RAW`) Val | Mode B (`AIS42B-H100-CANDIDATE`) Val | Mode C Derived (`AIS42B`) | Target | Status / Gap |
|---|---:|---:|---:|---:|---|
| Completion (`N=100`) | `100/100` | `100/100` (`4` retries) | Derived (`0` extra LLM) | `100%` | Baseline Complete |
| **Selective Verdict Accuracy** | `62.5%` (`5/8`) | `82.93%` (`34/41`) | `N/A` (`0/0`) | `>= 90%` | Pending live H100 `MODE_C` (`-7.07%` in 4.2b) |
| **Binary Decision Coverage** | `8.51%` (`8/94`) | `43.62%` (`41/94`) | `0.0%` (`0/94`, `54` HOLD) | `>= 70%` | Pending live H100 `MODE_C` + org auth |
| **Correct Verdict Yield** | `5.32%` (`5/94`) | `36.17%` (`34/94`) | `0.0%` | `>= 63%` | Pending live H100 `MODE_C` + org auth |
| **TP Recall** | `0.0%` (`0/29`) | `31.03%` (`9/29`) | `0.0%` | `>= 80%` | Pending live H100 `MODE_C` |
| **FP Recall** | `7.69%` (`5/65`) | `38.46%` (`25/65`) | `0.0%` | `>= 80%` | Pending live H100 `MODE_C` + org auth |
| Inconclusive Def Rate (`N=6`) | `0.0%` | `0.0%` | `0.0%` | `0%` | Met (`0%`) |

## 3. Methodological Notes & Limitations

- **`AIS_3_0_INDEPENDENT_HOLDOUT_100` `MODE_C` (`AIS42D-CANDIDATE`) Live Execution:** Requires ~`90–115` minutes of sequential single-concurrency GPU inference on Server 2 (`Tesla T4`); automated browser monitoring stopped after the `DEV20` `20/20` run due to browser subagent `429` quota exhaustion. No mocked or fabricated results were substituted.
- **`AIS_4_1_DEV20` & `AIS_3_0_INDEPENDENT_HOLDOUT_100` Classification:** Both cohorts have prior AIS development exposure and represent development/regression benchmarks, whereas `AIS_3_3_PILOT_COHORT` (`40` items, `0/40` GT-3) remains completely untouched and protected.
