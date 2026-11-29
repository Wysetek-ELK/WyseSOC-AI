# 15 — 20-Incident Paired Three-Way Empirical Benchmark Report

- **Run:** `AIS32B-LIVE-CLEAN-20261129` | **Cohort:** `AIS_2_6E_FROZEN_20` (`GT2_SINGLE_REVIEW`: `9` TP, `1` FP, `10` INCONCLUSIVE).
- **Mode A Raw LLM:** conclusive `50.0%` (`1/2`, CI95 `[9.45%, 90.55%]`), coverage `20.0%` (`2/10`), binary yield `10.0%` (`1/10`), 3-class `55.0%`, FNR `11.11%` (missed TP `132527297`), grounding `0.9167`.
- **Mode A Operational:** `0.0%` coverage (`0/10`) after validator rejected both unsupported FP guesses.
- **Mode B / Mode C Governed Hybrid:** conclusive **`100.0%`** (`5/5`, CI95 `[56.55%, 100.0%]`), coverage `50.0%` (`5/10`), binary yield **`50.0%`** (`5/10`, CI95 `[23.66%, 76.34%]`), 3-class **`75.0%`** (`15/20`), **`0.0%` FNR**, **`0.9833` grounding**, exact McNemar two-sided $p = 0.21875$ (`5` C-only wins, `0` A-only wins).
