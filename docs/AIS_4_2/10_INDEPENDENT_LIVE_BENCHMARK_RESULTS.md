# 10. Independent Live Benchmark Results (AIS 4.2 Fresh Holdout)

**Execution Status:** **`NOT_EXECUTED_AWAITING_HUMAN_CERTIFICATION_AND_DEPLOY`**

---

## 1. Why AIS 4.2 Independent Results Are Pending

Strict Verdictum AI rules prohibit simulating GPU inference, inferring unseen scores from Cycle 5a or unit tests, or running independent certification before:
1. Code changes pass UPLA Gate 1 (`git push`) and Gate 2 (`server-1` deployment).
2. Tenant owners verify real organizational context (`MA-42-04`).
3. Phase H development/ablation convergence is frozen on Server 1/2 (`MA-42-05`).
4. `AIS_4_2_FRESH_HOLDOUT` (`>=100` unseen incidents) is frozen and blindly GT-3 certified by human analysts (`MA-42-06`).

---

## 2. Baseline Carry-Forward (AIS 4.1 Cycle 5a on Now-Exposed `AIS_3_0_INDEPENDENT_HOLDOUT_100`)

Until Phase I runs on `AIS_4_2_FRESH_HOLDOUT`, only the verified Cycle 5a baseline (`5/12` gates passed) can be reported as empirically measured live GPU performance:
- Raw LLM Selective Accuracy: `56.60%` (`30/53`)
- Validated Selective Accuracy: `54.17%` (`26/48`; Required `>=90%`)
- Binary Decision Coverage: `51.06%` (`48/94`; Required `>=70%`)
- Correct Verdict Yield: `27.66%` (`26/94`; Required `>=63%`)
- TP Recall: `41.38%` (`12/29`; Required `>=80%`)
- FP Recall: `21.54%` (`14/65`; Required `>=80%`)
- Material Unsupported Definitive Claims: `2` (Required `0`)
- Inconclusive Definitive Rate: `16.67%` (`1/6`; Required `0%`)
- Governed Operational Binary Coverage: `0.00%` (`0/94`)
