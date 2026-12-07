# AIS 4.1 Cycle 4d — Final Acceptance Summary & Recommendations

- **Cycle Status:** **`DEVELOPMENTAL_OPTIMIZATION_COMPLETE_WITH_OPEN_ACCEPTANCE_PREREQUISITES`**
- **Frozen Commit SHA (Deployed on Server 1):** `5ce6845bc7556eb7eadbd1b6f002d46b17145cd1` (`UPLA upla-20261207-140951-922292`)
- **Model / Runtime:** `Qwen/Qwen3-14B-AWQ` on Server 2 (`max_model_len=8192`, sequential `concurrency=1`, Server 2 untouched)
- **Provisional Benchmark Notice:** Accuracy, recall, and yield figures are **PROVISIONAL RELATIVE TO GT-2** (`20/20 GT2_SINGLE_REVIEW`, `0/20 GT3_CERTIFIED`). Independent holdout cohorts (`AIS_3_3_INDEPENDENT_HOLDOUT` / `AIS_3_0_INDEPENDENT_HOLDOUT_100`) were **NOT** accessed.

---

## 1. Cycle 4c -> Cycle 4d Outcome Comparison & Target Gate Matrix

| Acceptance Criterion | Target | Cycle 4c Baseline | Cycle 4d Measured (`DEV20`, N=20) | Gate Status |
|---|---:|---:|---:|---|
| **Validated Selective Accuracy** | `>= 90%` | `100.0%` (`4/4`) | **`100.0%` (`14/14`: `3 TP, 11 TN, 0 FP, 0 FN`)** | **`PASS` (Provisional GT-2)** |
| **Raw LLM Selective Accuracy** | — | `80.0%` (`4/5`) | **`100.0%` (`14/14`)** | **`PASS` (`+20.0 pp`)** |
| **Binary Decision Coverage** *(N=18)* | `>= 70%` | `22.22%` (`4/18`) | **`77.78%` (`14/18`)** | **`PASS` (`+55.56 pp`)** |
| **Correct Binary Verdict Yield** *(N=20 / N=18)* | `>= 65%` | `20.0%` (`4/20`) | **`70.0%` (`14/20`) / `77.78%` (`14/18`)** | **`PASS` (`+50.0 pp` full cohort)** |
| **TP Recall** | `>= 80%` | `66.67%` (`2/3`) | **`100.0%` (`3/3`: `5594, 18988, 11990`)** | **`PASS` (`+33.33 pp`)** |
| **FP Recall** | `>= 80%` | `13.33%` (`2/15`) | **`73.33%` (`11/15`)** | **`GAP (-6.67 pp)`** *(4 FPs abstained safely: `155, 12331, 8562, 12942`; `0` false verdicts)* |
| **Evidence Grounding Mean** | `>= 95%` | `97.5%` | **`100.0%` (`1.000`, `20/20`)** | **`PASS` (`+2.5 pp`)** |
| **JSON Validity (1st-Try & Final)** | `100%` | `100.0%` | **`100.0%` (`20/20`)**, `0` retries | **`PASS`** |
| **Verdict Repeatability (`5×3`)** | `100%` | `100.0%` (`5/5`) | **`100.0%` (`5/5` raw & validated, `15/15` identical)** | **`PASS`** |
| **Context Overflow** | `0` | `0` (`max 7,492`) | **`0` (`max 6,582 / 8,192`)** | **`PASS`** |
| **Prompt Token Reduction** | `>= 20%` | `149,806` | **`111,838` (`-25.34%`)** | **`PASS`** |
| **Unsupported Claims in Accepted** | `0` | `0` | **`0`** | **`PASS`** |
| **Automated Binary Publication (Mode C)** | Fail-Closed | `0%` (`0/18`) | **`0%` (`0/18`, `HISTORICAL_RULE_VERSION_UNVERIFIED`)** | **`GOVERNANCE PRESERVED`** |
| **GT-3 Independent Dual Certification** | `20/20` | `0/20` | **`0/20`** *(Human prerequisite open)* | **`OPEN_ACCEPTANCE_PREREQUISITE`** |
| **Server 1 Benchmark Completion** | Stable | `98.5%` + worker restarts | **`20/20` single-pass (`0` errors, `0` restarts)** *(transient OS peak `98.7%` -> `70.9%`)* | **`PASS_WITH_OPS_NOTE`** |

---

## 2. Clean Freeze Artifacts

- All Cycle 4d deliverables are documented under [docs/ais_4_1/CYCLE4D/](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/ais_4_1/CYCLE4D/BENCHMARK_RESULTS.json), accompanied by raw evidence in `raw_evidence/` (`c4d_stage_a_pilot_eval.json`, `c4d_stage_b_iter1_eval.json`, `c4d_stage_b_iter2_eval.json`, `c4d_stage_b_dev20_eval.json`, `c4d_stage_c_repeatability.json`), `BENCHMARK_RESULTS.json`, `ACCEPTANCE_GATE_MATRIX.json`, `FINAL_EVIDENCE.json`, `SHA256SUMS.txt`, and `AIS_4_1_CYCLE4D_FINAL.zip`.

---

## 3. Concise Recommendations (No Automatic Next Cycle Initiated)

1. **Complete Owner Action Requests ([HUMAN_ACTION_REQUIRED.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/ais_4_1/CYCLE4D/HUMAN_ACTION_REQUIRED.md)):** Provide `AUTHORIZED_DNS_SERVER` (`155`) and `AUTHORIZED_SCANNER` (`12331`) context in `Demo-SOC`, plus optional NAT/proxy role clarification for `8562/12942` in `GDC_NOC`, which cleanly unlocks `>=80%` FP recall without loosening unknown-scanner safety guards.
2. **Complete Independent Blind GT-3 Certification & Historical Rule Effective Verification:** Complete `20/20` Reviewer-2 blind GT-3 certification and verify SIEM rule effective dates before holdout testing or Mode C binary automation.
3. **Server 1 OS Memory Headroom Tuning:** Evaluate reducing `uvicorn` workers (e.g., `4 -> 2` with `MALLOC_TRIM_THRESHOLD_`) or increasing VM RAM beyond `15.36 GB` so multi-worker peak RSS stays comfortably below `85%`.
