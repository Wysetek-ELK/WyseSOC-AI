# Live Sequential LLM Benchmark Iterations Report

All runs executed strictly sequentially (`concurrency = 1`) exclusively against Server 2 **`Qwen/Qwen3-14B-AWQ`** (`temperature=0.0`, `top_p=1.0`, `enable_thinking=False`). Labels are **PROVISIONAL RELATIVE TO GT-2** (`0/20 GT3_CERTIFIED`).

## 1. Cross-Stage Comparison Table

| Stage & Run Key | Exec % | JSON Valid % | 1st-Try Valid % | Binary Cov % | Sel Acc % | Yield % | TP/TN/FP/FN | Abstain | Cumul Tokens | Mean Lat |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|
| Stage A: C3 Mode A (Validated) | 100.0% | 100.0% | N/A | 27.78% | 100.0% | 27.78% | 0/5/0/0 | 13 | 132,061 | 111.8s |
| Stage A: C3 Mode B (Raw LLM) | 100.0% | 100.0% | N/A | 38.89% | 100.0% | 38.89% | 1/6/0/0 | 11 | 147,630 | 110.8s |
| Stage A: C3 Mode B (Validated) | 100.0% | 100.0% | N/A | 38.89% | 100.0% | 38.89% | 1/6/0/0 | 11 | 147,630 | 110.8s |
| Stage B: C4B Pilot 5 (Validated) | 100.0% | 100.0% | 100.0% | 0.0% | N/A | 0.0% | 0/0/0/0 | 5 | 45,964 | 125.3s |
| Stage C: C4B Initial 20 (Raw LLM) | 100.0% | 100.0% | 95.0% | 44.44% | 87.5% | 38.89% | 1/6/1/0 | 10 | 172,502 | 133.1s |
| Stage C: C4B Initial 20 (Validated) | 100.0% | 100.0% | 95.0% | 38.89% | 100.0% | 38.89% | 1/6/0/0 | 11 | 172,502 | 133.1s |
| Stage D: C4B Final 20 (Raw LLM) | 100.0% | 100.0% | 100.0% | 50.0% | 77.78% | 38.89% | 1/6/2/0 | 9 | 171,187 | 121.0s |
| Stage D: C4B Final 20 (Validated) | 100.0% | 100.0% | 100.0% | 38.89% | 85.71% | 33.33% | 1/5/1/0 | 11 | 171,187 | 121.0s |
| Stage D: C4B Final 20 (Mode C) | 100.0% | 100.0% | 100.0% | 0.0% | N/A | 0.0% | 0/0/0/0 | 18 | 171,187 | 121.0s |

## 2. Stage D Optimization Applied Between Stage C and Stage D Final (`42ec4c6a`)

1. **`ModelClaimExtractor`:** Added prefix-stripped `FACT-DIST-*` fallback for `network.destination_ip_distribution` / `network.destination_port_distribution` + exact single-country `FACT-DIST-DEST-COUNTRIES` matching -> raised `claim_grounding_ratio_avg` from `0.775 -> 0.850` and cut Incident `155` retries (`14,529 -> 6,793` prompt tokens).
2. **`VerdictGovernanceEngine`:** Permitted `FACT-DIST-*` IDs inside claim `evidence_ids` -> eliminated false `Invalid or cross-incident evidence reference` removals (`109`, `10548`, `12058`).
3. **`UniversalPromptEngine`:** Annotated resolved dependencies explicitly (`[VERIFIED_COMPLETE]` / `[AUTHORITATIVE VERIFIED_EMPTY]`) and fixed `tokenize_method: vllm_tokenize_api` telemetry -> raised `first_attempt_validity_pct` from `95.0% -> 100.0%`.

## 3. Stage D Final Per-Incident Results (`AIS41-C4B-D-FINAL-20261204`)

| Inc ID | Rule ID | GT-2 (Prov) | Raw LLM | Validated App | Mode C Eff | Validator | Gov Action | Grounding | Tok (P+C) | Latency |
|---|---|---|---|---|---|---|---|---:|---:|---:|
| `155` | `PH_RULE_UNAUTH_DNS_QUERY` | `FALSE_POSITIVE` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `ANALYST_REVIEW` | `VALIDATED` | `REPLACE` | 1.0 | 6793+573 | 77.6s |
| `8531` | `PH_RULE_BOGON_TRAFFIC` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` | `VALIDATED` | `ACCEPT` | 1.0 | 7250+483 | 110.7s |
| `6901` | `PH_RULE_NO_LOGS_VIA_AO` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `ANALYST_REVIEW` | `VALIDATED` | `REPLACE` | 1.0 | 5714+479 | 93.8s |
| `13445` | `PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `NOT_ISSUED` | `VALIDATED` | `HOLD` | 1.0 | 7319+460 | 109.8s |
| `6562` | `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `ANALYST_REVIEW` | `VALIDATED` | `REPLACE` | 1.0 | 7173+473 | 96.8s |
| `4317` | `PH_RULE_NO_LOGS_FROM_DEVICE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `ANALYST_REVIEW` | `VALIDATED` | `REPLACE` | 1.0 | 6197+507 | 100.0s |
| `12331` | `PH_RULE_HEAVY_TCP_PORT_SCAN` | `FALSE_POSITIVE` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` | `REJECTED` | `REPLACE` | 0.5 | 7394+756 | 132.4s |
| `11990` | `PH_RULE_FGT_Config_Change` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` | `VALIDATED` | `ACCEPT` | 1.0 | 6946+508 | 107.9s |
| `5530` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `ANALYST_REVIEW` | `VALIDATED` | `REPLACE` | 1.0 | 7274+515 | 151.9s |
| `12440` | `PH_RULE_ANOMALY_DNS_DEST` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `NOT_ISSUED` | `VALIDATED` | `HOLD` | 1.0 | 6922+506 | 108.1s |
| `5594` | `PH_RULE_CLEARTEXT_PWD_OUTBOUND` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `ANALYST_REVIEW` | `VALIDATED` | `REPLACE` | 1.0 | 13522+1189 | 237.1s |
| `109` | `PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` | `VALIDATED` | `ACCEPT` | 1.0 | 7218+504 | 111.3s |
| `18988` | `PH_RULE_EXCESS_DENY_EXT_COUNTRY` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` | `VALIDATED` | `ACCEPT` | 1.0 | 6912+506 | 107.3s |
| `8562` | `PH_RULE_HEAVY_TCP_HOST_SCAN` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` | `VALIDATED` | `ACCEPT` | 0.5 | 6867+519 | 108.0s |
| `22284` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `ANALYST_REVIEW` | `VALIDATED` | `REPLACE` | 1.0 | 6767+515 | 175.6s |
| `12942` | `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` | `VALIDATED` | `ACCEPT` | 0.5 | 6906+494 | 102.8s |
| `18092` | `PH_RULE_EXCESS_DNS_QUERY` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `NOT_ISSUED` | `VALIDATED` | `HOLD` | 1.0 | 7316+531 | 110.4s |
| `10548` | `PH_RULE_LARGE_OUTBOUND_XFER` | `INCONCLUSIVE` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` | `REJECTED` | `REPLACE` | 0.5 | 14109+1209 | 161.0s |
| `12058` | `PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY` | `INCONCLUSIVE` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` | `REJECTED` | `REPLACE` | 0.5 | 13280+1101 | 108.8s |
| `21614` | `PH_RULE_ANOMALY_DECREASING_EPS` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `NOT_ISSUED` | `REJECTED` | `HOLD` | 0.5 | 6953+527 | 109.3s |
