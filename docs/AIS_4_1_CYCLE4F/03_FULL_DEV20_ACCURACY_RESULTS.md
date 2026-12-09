# 03 — Full DEV20 Accuracy Results (`20/20` GT-3 Certified)

## Terminology Clarification
- **SOC Verdict Labels:** `TRUE_POSITIVE` (confirmed security/operational threat), `FALSE_POSITIVE` (confirmed benign/non-threat), `REQUIRES_ATTENTION` / `ANALYST_REVIEW` (abstention/escalation).
- **Statistical Confusion Matrix (against GT-3 binary labels: 2 TP, 18 FP, 0 INCONCLUSIVE):** `TP` = GT TP predicted TP; `TN` = GT FP predicted FP; `FP` = GT FP predicted TP (incorrect definitive TP); `FN` = GT TP predicted FP (missed threat); `Abstentions` = `REQUIRES_ATTENTION` / `ANALYST_REVIEW`.

## Cross-Cycle DEV20 Comparison (Validated Application Layer, `N=20` GT-3)
| Metric | Cycle 4e Baseline (`C4D`) | Cycle 4e Optimized (`C4E`) | Cycle 4f Final (`C4F`) |
|---|---|---|---|
| Certified Accuracy Eligible | `20/20` (`2 TP, 18 FP, 0 Inc`) | `20/20` (`2 TP, 18 FP, 0 Inc`) | `20/20` (`2 TP, 18 FP, 0 Inc`) |
| Selective Binary Accuracy | `92.86%` (`13/14`) | `93.75%` (`15/16`) | **`100.0%` (`15/15`)** |
| Overall Correct Verdict Yield | `65.0%` (`13/20`) | `75.0%` (`15/20`) | **`75.0%` (`15/20`)** |
| Decision Coverage | `70.0%` (`14/20`) | `80.0%` (`16/20`) | **`75.0%` (`15/20`)** |
| Confusion Matrix (`TP / TN / FP / FN / ABST`) | `2 / 11 / 1 / 0 / 6` | `2 / 13 / 1 / 0 / 4` | **`2 / 13 / 0 / 0 / 5`** |
| Incorrect Definitive Verdicts | `1/14` (`7.14%`) | `1/16` (`6.25%`) | **`0/15` (`0.0%`)** |
| Abstention Rate (All / Justified) | `30.0%` (`6/20`) | `20.0%` (`4/20`) | **`25.0%` (`5/20`, `5/5` justified)** |
| TP Precision / Recall / F1 | `66.67%` (`2/3`) / `100.0%` (`2/2`) / `80.0%` | `66.67%` (`2/3`) / `100.0%` (`2/2`) / `80.0%` | **`100.0%` (`2/2`) / `100.0%` (`2/2`) / `100.0%`** |
| FP Precision / Recall / F1 | `100.0%` (`11/11`) / `61.11%` (`11/18`) / `75.86%` | `100.0%` (`13/13`) / `72.22%` (`13/18`) / `83.87%` | **`100.0%` (`13/13`) / `72.22%` (`13/18`) / `83.87%`** |
| Macro F1 Score | `77.93%` | `81.94%` | **`91.94%`** |
| Unsupported Material Claims (`VerdictGovernanceEngine`) | `3` (`22284,5530,6562`) | `3` (`22284,5530,6562`) | **`0`** |
| Validator Rejection Rate / Avg Claim Grounding | `0.0%` / `1.0` | `0.0%` / `0.975` | `0.0%` / `0.975` |
| Runtime Completion / Overflows / Retries | `20/20` (`100%`) / `0` / `0` | `20/20` (`100%`) / `0` / `0` | `20/20` (`100%`) / `0` / `0` |

## Layer Breakdown for Cycle 4f Final (`AIS41-C4F-FINAL-20261208T154527Z`)
1. **Raw LLM Verdict:** `100.0%` (`15/15`) selective accuracy, `75.0%` (`15/20`) decision coverage, `0` incorrect definitive verdicts, `0` unsupported material claims.
2. **Independently Validated Verdict:** Identical to Raw LLM (`0.0%` validator rejection rate because calibrated prompt & validator aligned cleanly on `11990` abstention): `100.0%` (`15/15`) selective accuracy, `75.0%` (`15/20`) yield & coverage, `100.0%` TP F1, `83.87%` FP F1, `91.94%` Macro F1.
3. **Final Governed Operational Verdict (Historical Replay):** `0/20` (`0.0%`) autonomous publication coverage (`20/20` routed to `ANALYST_REVIEW` — `14` `HISTORICAL_RULE_VERSION_UNVERIFIED`, `5` `INCOMPLETE_OR_UNKNOWN_POPULATION_TRIGGER_UNRESOLVED`, `1` `AUTHORIZATION_MATERIALLY_UNRESOLVED`).

## Incident-Level Outcomes (All 20 Incidents)
| FID | Rule ID | GT-3 | Baseline (`C4D`) Val | Optimized (`C4E`) Val | Final (`C4F`) Raw / Val | Final (`C4F`) Governed | Grounding |
|---|---|---|---|---|---|---|---|
| `155` | `PH_RULE_UNAUTH_DNS_QUERY` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` / `REQUIRES_ATTENTION` | `ANALYST_REVIEW` | `1.0` |
| `8531` | `PH_RULE_BOGON_TRAFFIC` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` / `FALSE_POSITIVE` | `ANALYST_REVIEW` | `1.0` |
| `6901` | `PH_RULE_NO_LOGS_VIA_AO` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` / `FALSE_POSITIVE` | `ANALYST_REVIEW` | `1.0` |
| `4317` | `PH_RULE_NO_LOGS_FROM_DEVICE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` / `FALSE_POSITIVE` | `ANALYST_REVIEW` | `1.0` |
| `12440` | `PH_RULE_ANOMALY_DNS_DEST` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` / `FALSE_POSITIVE` | `ANALYST_REVIEW` | `1.0` |
| `5594` | `PH_RULE_CLEARTEXT_PWD_OUTBOUND` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `TRUE_POSITIVE` / `TRUE_POSITIVE` | `ANALYST_REVIEW` | `1.0` |
| `109` | `PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` / `FALSE_POSITIVE` | `ANALYST_REVIEW` | `1.0` |
| `12331` | `PH_RULE_HEAVY_TCP_PORT_SCAN` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` / `REQUIRES_ATTENTION` | `ANALYST_REVIEW` | `0.5` |
| `13445` | `PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` / `FALSE_POSITIVE` | `ANALYST_REVIEW` | `1.0` |
| `11990` | `PH_RULE_FGT_Config_Change` | `FALSE_POSITIVE` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` / `REQUIRES_ATTENTION` | `ANALYST_REVIEW` | `1.0` |
| `18988` | `PH_RULE_EXCESS_DENY_EXT_COUNTRY` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `TRUE_POSITIVE` / `TRUE_POSITIVE` | `ANALYST_REVIEW` | `1.0` |
| `8562` | `PH_RULE_HEAVY_TCP_HOST_SCAN` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `FALSE_POSITIVE` | `FALSE_POSITIVE` / `FALSE_POSITIVE` | `ANALYST_REVIEW` | `1.0` |
| `22284` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` / `FALSE_POSITIVE` | `ANALYST_REVIEW` | `1.0` |
| `5530` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` / `FALSE_POSITIVE` | `ANALYST_REVIEW` | `1.0` |
| `6562` | `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` / `FALSE_POSITIVE` | `ANALYST_REVIEW` | `1.0` |
| `12942` | `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `FALSE_POSITIVE` | `FALSE_POSITIVE` / `FALSE_POSITIVE` | `ANALYST_REVIEW` | `1.0` |
| `18092` | `PH_RULE_EXCESS_DNS_QUERY` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` / `FALSE_POSITIVE` | `ANALYST_REVIEW` | `1.0` |
| `10548` | `PH_RULE_LARGE_OUTBOUND_XFER` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` / `REQUIRES_ATTENTION` | `ANALYST_REVIEW` | `1.0` |
| `12058` | `PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` / `REQUIRES_ATTENTION` | `ANALYST_REVIEW` | `1.0` |
| `21614` | `PH_RULE_ANOMALY_DECREASING_EPS` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` / `FALSE_POSITIVE` | `ANALYST_REVIEW` | `1.0` |
