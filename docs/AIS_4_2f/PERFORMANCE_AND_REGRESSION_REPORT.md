# AIS 4.2f — Performance, Calibration & Regression Report

**Model Configuration:** `Qwen/Qwen3-14B-AWQ` on `verdictum-cortex-01` (vLLM `max_model_len=8192`, untouched)  
**Deployed Commit SHA:** `b616bceb61a6b7b57853bf2c899503a0cda61cde` | **Operational Publication:** `False`

---

## 1. Benchmark Comparison Summary (AIS 4.2e Baseline vs AIS 4.2f Final)

| Cohort & Profile | Mode | Completed | Truncations (1st / Final) | Raw Selective Acc | Raw Cov | Gov Selective Acc | Gov Cov | Gov Yield | TP / FP Recall (All) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| Targeted 9 (`AIS42F-TARGET9`) | `MODE_C` | `9/9` | `0 / 0` | `85.71%` (`6/7`) | `77.78%` | **`100.0%` (`6/6`)** | `66.67%` | `66.67%` | `3 TP, 3 TN, 0 FP, 0 FN` |
| `AIS_4_1_DEV20` (`AIS42E-DEV20-FINAL`) | `MODE_C` | `20/20` | `1 / 0` | `100.0%` (`15/15`) | `75.0%` | `100.0%` (`13/13`) | `65.00%` | `65.00%` | `100.0%` / `61.11%` |
| `AIS_4_1_DEV20` (`AIS42F-EQUIV`) | `MODE_B` | `20/20` | `0 / 0` | `84.62%` (`11/13`) | `65.00%` | **`100.0%` (`9/9`)** | `45.00%` | `45.00%` | `100.0%` (`2/2`) / `38.89%` (`7/18`) |
| `AIS_4_1_DEV20` (`AIS42F-CANDIDATE`) | `MODE_C` | `20/20` | `1 / 0` | `92.86%` (`13/14`) | `70.00%` | **`100.0%` (`13/13`)** | **`65.00%`** | **`65.00%`** | `100.0%` (`2/2`) / `61.11%` (`11/18`) |
| `HOLDOUT_100` (`AIS42E-H100-LIVE`, `N=94`) | `MODE_C` | `100/100` | `0 / 0` | `84.62%` (`44/52`) | `55.32%` | `85.00%` (`34/40`) | `42.55%` | `36.17%` | `37.93%` (`11/29`) / `35.38%` (`23/65`) |
| `HOLDOUT_100` (`AIS42F-H100-FINAL`, `N=94`) | `MODE_C` | `100/100` | **`0 / 0`** | `84.62%` (`33/39`) | `41.49%` | **`90.62%` (`29/32`)** | `34.04%` | `30.85%` | `37.93%` (`11/29`) / `27.69%` (`18/65`) |

---

## 2. Equivalent-Evidence Mode B vs Mode C Architectural Attribution (`AIS_4_1_DEV20`)

Comparing equivalent AIS 4.2f prompts/validators (`AIS42F-EQUIV` single-pass `MODE_B` vs `AIS42F-CANDIDATE` Four-Agent `MODE_C`) on identical `DEV20` incidents establishes clear value from Four-Agent structured understanding/investigation/verification:

- **Raw LLM Selective Accuracy:** `MODE_C` **`92.86%`** (`13/14`, `1` FP) vs `MODE_B` `84.62%` (`11/13`, `2` FPs) -> **`+8.24` pp**.
- **Governed Yield & Coverage:** `MODE_C` **`65.00%` (`13/20`)** vs `MODE_B` `45.00%` (`9/20`) -> **`+20.0` pp higher correct yield** at `100.0%` selective accuracy (`0` errors in either mode; `MODE_B` rejected `#109` & `#12942` and raw-erred on `#8531` bogon & `#13445`).
- **Token & Latency Overhead:** `MODE_C` consumed `129,515` prompt / `10,514` completion tokens (`avg_input=6,475.8`, `avg_output=525.7`) at `64.37s` mean / `105.57s` p95 latency vs `MODE_B`'s `123,116` prompt / `10,607` completion tokens (`avg_input=6,155.8`) at `61.25s` mean / `86.61s` p95 latency (`+5.2%` prompt tokens, `+3.1s` mean latency).

---

## 3. Confidence Calibration, Tokens & Latency (`AIS42F-H100-FINAL`)

### Confusion Matrices (`H100 Binary N=94`, plus `6` `INCONCLUSIVE` GT Escalated `6/6`)

- **Raw LLM:** `TP=12`, `TN=21`, `FP=5`, `FN=1`, `Abstentions=55` -> Selective Acc **`84.62%`**, Yield `35.11%`.
- **Governed Application:** `TP=11`, `TN=18`, `FP=2`, `FN=1`, `Abstentions=62` -> Selective Acc **`90.62%`** (`95% CI: 75.78%–96.76%`), Conditional TP Recall `91.67%`, Conditional FP Recall `90.00%`, Balanced Accuracy `32.81%`.
- **Untouched `INCONCLUSIVE` Cohort (`6/6`):** `6552`, `14071`, `14857`, `14856`, `14131`, `14152` all routed `100.0%` (`6/6`) to `REQUIRES_ATTENTION` (`0` unsafe definitive verdicts).

### Confidence Calibration (`AIS42F-H100-FINAL`)

| Metric / Confidence Band | Raw LLM | Governed Application | DEV20 Mode C | DEV20 Mode B |
|---|---:|---:|---:|---:|
| Expected Calibration Error (ECE) | `9.49%` | **`7.66%`** | **`5.77%`** | `6.67%` |
| Brier Score | `0.1406` | **`0.0915`** | **`0.0040`** | `0.0058` |
| `90–100%` Band Accuracy | `84.38%` (`27/32`) | **`88.89%` (`24/27`)** | `100.0%` (`12/12`) | `100.0%` (`5/5`) |
| `75–89%` Band Accuracy | `85.71%` (`6/7`) | **`100.0%` (`5/5`)** | `100.0%` (`1/1`) | `100.0%` (`1/1`) |

### Token Usage & Latency (`AIS42F-H100-FINAL`, `100/100` Incidents)

- **Prompt Tokens:** `577,887` total (`5,778.9` avg/incident; max single prompt `7,560 <= 8,192` context limit)
- **Completion Tokens:** `48,948` total (`489.5` avg/incident; `0` first-attempt/final truncations)
- **Cumulative Tokens:** `626,835`
- **Latency:** `58.53s` mean, `59.82s` median, `77.01s` p95

---

## 4. Regression Test & CI Verification

- **AIS 4.2b–4.2f Regression Suite:** `29/29` passed (`tests/test_ais_4_2f_semantic_and_validator.py`, `test_ais_4_2e_reconciliation_and_accuracy.py`, `test_ais_4_2d_contract_and_action_center.py`, `test_ais_4_2c_four_agent.py`, `test_ais_4_2b_recovery.py`).
- **Server 1 Remote Deploy Smoke Suite:** Passed (`test_ais_heavy_tcp_e2e.py`, `test_rule_learning_platform.py`, `test_api_422_remediation.py`).
- **Pilot Cohort Isolation (`AIS_3_3_PILOT_COHORT`):** Verified `0` benchmark executions, `0` learning records, `0` prompt captures, and `40/40 GT0_UNREVIEWED`.
