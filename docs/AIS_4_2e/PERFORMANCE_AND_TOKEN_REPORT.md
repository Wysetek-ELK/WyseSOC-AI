# AIS 4.2e — Prompt Optimization, Token Consumption, Latency & Calibration Report

---

## 1. Prompt & Inference Optimizations Deployed (`v4.2e-four-agent`)

Without adding any LLM calls (preserving single-pass `Understand → Investigate → Verify → DynamicPromptEngine → Analyze → Govern` per incident):
1. Sub-budget header/envelope token reservation (`eff_budget - 150`) preventing 7.4k+ overflow/near-limit retries.
2. Removal of redundant `Prohibited Assumptions` blocks and capped canonical records (`canon_cap=12`).
3. Compact reusable archetype guidance preventing `deterministic_browsing_profile` hallucinated field mismatches (`#12942`, `#2990`, `#11055` dropped to **`0` failures** on `13c2e0c8`).

---

## 2. Measured Token, Latency & Throughput Comparison

| Run | Cohort | GPU Requests | Retries | 1st-Attempt Valid | Truncations | Prompt Tokens (Total / Avg) | Compl Tokens (Total / Avg) | Mean / Median / P95 Latency (ms) | Est. Daily Throughput |
|---|---|---:|---:|---:|---:|---|---|---|---:|
| `AIS42B-DEV20-CANDIDATE-R2` (Mode A/4.2b) | `DEV20` | 21 | 1 | `95.0%` | 1 -> 0 | `119,240` / `5,962.0` | `9,898` / `494.9` | `54,956 / 56,533 / 76,203` | `1,572.2` |
| `AIS42D-AIS_4_1_DEV20-MODE_C` (4.2d) | `DEV20` | 23 | 3 | `90.0%` | 2 -> 0 | `144,805` / `7,240.2` | `11,915` / `595.8` | `70,310 / 66,519 / 104,978` | `1,228.8` |
| `AIS42E-DEV20-5394CA6A-BASELINE` (`19/20`) | `DEV20` | 22 | 3 | `84.2%` | — | `131,640` / `6,928.4` | `10,429` / `548.9` | `72,775 / 67,108 / 115,960` | `1,187.2` |
| `AIS42E-DEV20-MODEB-EQUIV` (4.2e Mode B) | `DEV20` | **20** | **0** | **`100.0%`** | **0** | `118,027` / `5,901.4` | `10,019` / `501.0` | `57,492 / 57,574 / 73,538` | `1,502.8` |
| **`AIS42E-DEV20-FINAL` (4.2e Mode C)** | **`DEV20`** | **21** | **1** | **`95.0%`** | **1 -> 0** | **`127,587` / `6,379.4`** | **`10,680` / `534.0`** | **`63,933 / 64,215 / 105,465`** | **`1,351.4`** |
| `AIS42B-H100-CANDIDATE` (4.2b) | `H100` | — | — | — | — | `579,671` / `5,796.7` | `50,531` / `505.3` | `57,972 / — / —` | `1,490.2` |
| **`AIS42E-H100-LIVE` (4.2e Mode C)** | **`H100`** | **100** | **0** | **`100.0%`** | **0** | **`569,402` / `5,694.0`** | **`48,673` / `486.7`** | **`57,199 / 57,300 / 75,944`** | **`1,510.5`** |

- **DEV20 Delta (4.2d -> 4.2e Mode C):** Prompt tokens **`-11.89%`** (`-17,218` tokens), retries **`-66.7%`** (`3` -> `1`), mean latency **`-9.07%`** (`-6.38 s/incident`), throughput **`+10.0%`**.
- **H100 Delta (4.2b -> 4.2e Mode C):** First-attempt validity **`100.0%` (`100/100`)**, **`0` retries**, prompt tokens **`-1.77%`** (`-10,269`), completion tokens **`-3.68%`**, mean latency improved (`57,972` -> `57,199 ms`).

---

## 3. Confidence Calibration (Raw Model Confidence on Conclusive Validated Verdicts)

- **`AIS42E-DEV20-FINAL` (`N=13`):** `ECE = 0.0500`, `Brier = 0.0025` (`[80–100%]`: `n=13`, avg conf `95.0%`, empirical acc `100.0%`).
- **`AIS42E-DEV20-MODEB-EQUIV` (`N=12`):** `ECE = 0.0667`, `Brier = 0.0058`.
- **`AIS42E-H100-LIVE` (`N=40`):** `ECE = 0.1025`, `Brier = 0.1330` (`[60–80%]`: `n=2`, avg conf `75.0%`, emp acc `100.0%`; `[80–100%]`: `n=38`, avg conf `93.68%`, emp acc `84.21%` — mild overconfidence on high-confidence predictions where the 6 errors occurred; trust calibration layer remains explicitly marked uncalibrated `<30` verified per-rule samples).
