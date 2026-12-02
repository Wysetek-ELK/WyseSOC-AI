# AIS 4.1 Cycle 0 — Live LLM Baseline Benchmark Final Report

- **Benchmark Run ID**: `AIS41-C0-DEV20-20261202T070513Z`
- **Cohort**: `AIS_4_1_DEV20` (`DEVELOPMENT_BENCHMARK_NOT_FOR_PRODUCTION_CERTIFICATION`)
- **Application Commit**: `b26f15b36d32cf7b4440f376152f80ad13bf2828` (`http://172.26.41.240`)
- **Inference Model**: `Qwen/Qwen3-14B-AWQ` on `verdictum-cortex-01` (`vLLM 0.33.0`, `max_model_len=8192`, unchanged)
- **F1 Convention**: Harmonic mean of TP Precision (`TP / (TP + FP)`) and end-to-end TP Class Recall (`TP / All supported human TP`).

## 1. Execution & Ground-Truth Status

- **Development Cohort**: 20/20 incidents (10 `Demo-SOC`, 10 `GDC_NOC`, 20 distinct rules, 18 XML / 2 non-XML, 20 MEDIUM severity).
- **Protected Cohort Isolation**: Verified intact (`AIS_2_6E_FROZEN_20`: 20, `AIS_3_0_INDEPENDENT_HOLDOUT_100`: 100, `AIS_3_3_PILOT_COHORT`: 40); 0 ID overlap, 0 raw hash overlap, 0 label leakage.
- **Locked Human Reviews**: 20/20 (`reviewer_id=admin`, blind review enforced, excluded from RAG/learning, `0/20` independent GT-3 certification).
- **Human Ground Truth Distribution (All 20)**:
  - `TRUE_POSITIVE`: **3** (`5594`, `11990`, `18988`)
  - `FALSE_POSITIVE`: **15** (of which **2** — `8531`, `12331` — have documented GT quality concerns)
  - `INCONCLUSIVE`: **2** (`10548`, `12058` — both tagged `SUFFICIENT` in metadata despite notes requiring confirmation)
  - Detection Correctness: **20/20 `MATCHED`**
- **Live GPU Executions**: **20/20** Mode A + **20/20** Mode B = **40/40** live requests (`0` failures, `0` retries, `0` overflows, `0` truncations, `100%` first-attempt valid JSON); **20/20** Mode C derived deterministically (`0` extra GPU requests).

## 2. Three-Way Baseline Accuracy Table

### A. Full Owner-Reviewed Binary Population (`N_BINARY = 18`: 3 TP, 15 FP; `N_INCONCLUSIVE = 2`)

| Metric | Mode A (Raw LLM) | Mode B (Raw Hybrid) | Mode C (Governed Hybrid) |
|---|---|---|---|
| Correct binary decisions | 6 | 1 | 0 |
| Incorrect binary decisions | 1 | 5 | 0 |
| Selective binary accuracy | 6/7 (85.71%) | 1/6 (16.67%) | 0/0 (UNDEFINED) |
| Binary decision coverage | 7/18 (38.89%) | 6/18 (33.33%) | 0/18 (0.00%) |
| Correct decision yield | 6/18 (33.33%) | 1/18 (5.56%) | 0/18 (0.00%) |
| TP precision | 0/0 (UNDEFINED) | 1/6 (16.67%) | 0/0 (UNDEFINED) |
| TP recall (end-to-end) | 0/3 (0.00%) | 1/3 (33.33%) | 0/3 (0.00%) |
| FP recall (end-to-end) | 6/15 (40.00%) | 0/15 (0.00%) | 0/15 (0.00%) |
| F1 score | 0.00% | 22.22% | 0.00% |
| TP-to-FP errors | 1 | 0 | 0 |
| FP-to-TP errors | 0 | 5 | 0 |
| Correct abstentions (on INCONCLUSIVE) | 2/2 | 2/2 | 2/2 |
| Incorrect abstentions (on binary GT) | 11/18 | 12/18 | 18/18 (incl. 4 HOLD) |
| Unsupported definitive verdicts on INCONCLUSIVE | 0/2 | 0/2 | 0/2 |
| Structured output validity | 20/20 (100.00%) | 20/20 (100.00%) | 20/20 (100.00%) |
| Average inference latency | 55685.33 ms (med 51611.18) | 65221.23 ms (med 65301.18) | 0 extra ms (derived) |
| Token usage (prompt / completion) | 99813 / 11100 (avg 4990.6 / 555) | 124958 / 10193 (avg 6247.9 / 509.6) | 0 extra tokens |

*(Note: After `ModularVerdictValidator`, Mode A Validated dropped from 6/7 to 1/1 (`5530`, 5.56% yield); Mode B Validated dropped from 1/6 to 0/2 (`12331`, `5530` — both FP-to-TP errors, 0.00% accuracy/yield).)*

### B. Evidence-Certified Binary Sensitivity Subset (`N_BINARY = 16`, excluding `8531` & `12331` GT concerns)

- **Mode A (Raw)**: Selective Accuracy **6/7 (85.71%)**, Coverage **7/16 (43.75%)**, Yield **6/16 (37.50%)**, TP Recall **0/3 (0.00%)**, FP Recall **6/13 (46.15%)**.
- **Mode B (Raw)**: Selective Accuracy **1/5 (20.00%)**, Coverage **5/16 (31.25%)**, Yield **1/16 (6.25%)**, TP Recall **1/3 (33.33%)**, FP Recall **0/13 (0.00%)**, F1 **25.00%**.
- **Mode C (Governed)**: Selective Accuracy **UNDEFINED (0/0)**, Coverage **0/16 (0.00%)**, Yield **0/16 (0.00%)**.

## 3. Core LLM vs Hybrid vs Governed Comparison

1. **Hybrid Context (Mode B) Reduced Accuracy vs Core LLM (Mode A)**: Selective accuracy fell from **85.71% -> 16.67%**, and Correct Decision Yield fell from **33.33% -> 5.56%**. Mode B increased input token consumption by **+25.2%** (`124,958` vs `99,813`), forcing stricter canonical record trimming (`6.04%` retained vs `8.52%`) and introducing severe FP-to-TP prompt bias on `FIREWALL_SECURITY` and `OPERATIONAL_MONITORING` rules when organizational context is empty.
2. **Governance (Mode C) Prevented Errors at the Cost of 100% Binary Coverage Loss**: Mode C blocked all **5** Mode B FP-to-TP errors (`6901`, `12331`, `22284`, `5530`, `6562`), **0** invalid definitive verdicts were published, and **2/2** `INCONCLUSIVE` incidents were preserved as `ANALYST_REVIEW`. However, Mode C also suppressed Mode B's **1** correct `TRUE_POSITIVE` (`18988`), held **4** statistical/partial incidents (`12440`, `13445`, `18092`, `21614`), and escalated **100%** of binary cases (`0/18` coverage).
3. **Weakest Pipeline Components**: (a) `VerdictGovernanceEngine` + `ModularVerdictValidator` hard-blocking (`HISTORICAL_RULE_VERSION_UNVERIFIED`, `UNRESOLVED_RULE_DEPENDENCIES`, `SEMANTIC_DIMENSION_CONTRADICTION`, strict `CLAIM_GROUNDING`), (b) `UNIVERSAL_BASE_POLICY_V32` / `VerdictSemanticsEngine` FP-to-TP bias on web-filter & operational alerts, and (c) multi-event canonical compaction dropping >91% of records before inference.

## 4. Cycle 1 Readiness & Decision

- **BASELINE BENCHMARK**: `COMPLETE`
- **EMPIRICAL DEVELOPMENT ACCURACY**:
  - Mode A (Raw): **85.71%** selective (`6/7`), **33.33%** yield (`6/18`)
  - Mode B (Raw): **16.67%** selective (`1/6`), **5.56%** yield (`1/18`)
  - Mode C (Governed): **UNDEFINED** selective (`0/0`), **0.00%** yield (`0/18`)
- **CYCLE 1 OPTIMIZATION READINESS**: `READY`
- **PRODUCTION INTELLIGENCE ACCEPTANCE**: `NOT ESTABLISHED`

---
`AIS_4_1_CYCLE0_COMPLETE`
`AWAITING_CYCLE1_APPROVAL`
