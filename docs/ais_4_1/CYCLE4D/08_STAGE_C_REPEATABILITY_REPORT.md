# AIS 4.1 Cycle 4d — Stage C Repeatability Verification Report

> **Verification Scope:** 5 representative frozen `AIS_4_1_DEV20` incidents × 3 sequential independent execution rounds (`15` total live `Qwen/Qwen3-14B-AWQ` inferences on frozen commit `5ce6845bc7556eb7eadbd1b6f002d46b17145cd1`, `concurrency=1`, `temperature=0.0`, `enable_thinking=False`).

- **Raw Evidence:** [c4d_stage_c_repeatability.json](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/ais_4_1/CYCLE4D/raw_evidence/c4d_stage_c_repeatability.json)

---

## 1. Round-Level Consistency Summary

| Round | Run Key | Incidents | Validated Selective Acc | JSON Validity | Grounding | Prompt Tokens | Completion Tokens | Total Tokens | Mean Latency |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Round 1** | `AIS41-C4D-REPEAT-R1-20261207T144438Z` | `5` | `100.0%` (`3/3`) | `100.0%` (`5/5`) | `1.000` | `27,948` | `2,440` | `30,388` | `55.15s` |
| **Round 2** | `AIS41-C4D-REPEAT-R2-20261207T144438Z` | `5` | `100.0%` (`3/3`) | `100.0%` (`5/5`) | `1.000` | `27,948` | `2,440` | `30,388` | `55.51s` |
| **Round 3** | `AIS41-C4D-REPEAT-R3-20261207T144438Z` | `5` | `100.0%` (`3/3`) | `100.0%` (`5/5`) | `1.000` | `27,948` | `2,440` | `30,388` | `57.53s` |

---

## 2. Per-Incident Repeatability Matrix (`15/15` Identical)

| Inc ID | Rule ID | Role / Boundary Tested | R1 / R2 / R3 Raw LLM | R1 / R2 / R3 Validated | R1 / R2 / R3 Mode C Gov | Grnd (`R1/R2/R3`) | Prompt Tokens (`R1=R2=R3`) | Completion (`R1=R2=R3`) | Agreement |
|---:|---|---|---|---|---|---:|---:|---:|---|
| `11990` | `PH_RULE_FGT_Config_Change` | Config-change TP recovery | `TRUE_POSITIVE` × 3 | **`TRUE_POSITIVE` × 3** | `REPLACE / ANALYST_REVIEW` × 3 | `1.0 / 1.0 / 1.0` | `4,653` | `507` | **`100%` (`3/3`)** |
| `6901` | `PH_RULE_NO_LOGS_VIA_AO` | Operational `PHL_INFO` FP | `FALSE_POSITIVE` × 3 | **`FALSE_POSITIVE` × 3** | `REPLACE / ANALYST_REVIEW` × 3 | `1.0 / 1.0 / 1.0` | `4,350` | `496` | **`100%` (`3/3`)** |
| `5530` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` | Consumer web-filter FP | `FALSE_POSITIVE` × 3 | **`FALSE_POSITIVE` × 3** | `REPLACE / ANALYST_REVIEW` × 3 | `1.0 / 1.0 / 1.0` | `6,040` | `447` | **`100%` (`3/3`)** |
| `155` | `PH_RULE_UNAUTH_DNS_QUERY` | Genuine DNS auth boundary | `REQUIRES_ATTENTION` × 3 | **`REQUIRES_ATTENTION` × 3** | `ACCEPT / ANALYST_REVIEW` × 3 | `1.0 / 1.0 / 1.0` | `6,366` | `478` | **`100%` (`3/3`)** |
| `8562` | `PH_RULE_HEAVY_TCP_HOST_SCAN` | Conservative browsing/scan boundary | `REQUIRES_ATTENTION` × 3 | **`REQUIRES_ATTENTION` × 3** | `ACCEPT / ANALYST_REVIEW` × 3 | `1.0 / 1.0 / 1.0` | `6,539` | `512` | **`100%` (`3/3`)** |

- **Raw LLM Agreement:** **`100.0%` (`5/5` incidents × 3 runs = `15/15`)**
- **Validated App Agreement:** **`100.0%` (`5/5` incidents × 3 runs = `15/15`)**
- **Token Determinism:** Bitwise identical `27,948` prompt + `2,440` completion tokens (`-21.7%` prompt tokens vs Cycle 4c repeatability `35,701`) across all three independent rounds.
