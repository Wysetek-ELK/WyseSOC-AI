# AIS 4.1 Cycle 4d — Stage A Controlled Pilot Comparison

> **PROVISIONAL MEASUREMENT NOTICE:** Pilot metrics below are benchmarked against frozen **GT-2 provisional reviews** (`0/20` GT-3). Executed sequentially (`concurrency=1`, `Qwen/Qwen3-14B-AWQ`, `max_model_len=8192`) without modifying Server 2 or touching independent holdout cohorts.

---

## 1. Stage A Scope (`AIS41-C4D-PILOT-20261207T093644Z`)

Stage A re-evaluated the **10 previously abstained DEV20 incidents** (`8531, 6901, 12440, 13445, 8562, 4317, 109, 11990, 5530, 21614` = `1` GT-2 TP, `9` GT-2 FPs) using `AIS41-C4D-CANDIDATE` to validate Cycle 4d verdict semantics isolation, archetype routing fixes, and pre-LLM sufficiency assessment prior to full DEV20 execution.

- **Raw Evidence:** [c4d_stage_a_pilot_eval.json](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/ais_4_1/CYCLE4D/raw_evidence/c4d_stage_a_pilot_eval.json)

---

## 2. Cycle 4c Baseline vs Cycle 4d Stage A (Three Tiers)

| Metric | Cycle 4c (`Pilot 7`) | Cycle 4c (`DEV20 Combined`, N=20) | Cycle 4d Stage A (`Pilot 10`, N=10) |
|---|---:|---:|---:|
| **Raw LLM Selective Accuracy** | `100.0%` (`2/2`) | `80.0%` (`4/5`) | **`100.0%` (`9/9`)** |
| **Raw LLM Binary Coverage** | `33.33%` (`2/6`) | `27.78%` (`5/18`) | **`90.00%` (`9/10`)** |
| **Validated App Selective Accuracy** | `100.0%` (`2/2`) | `100.0%` (`4/4`) | **`100.0%` (`7/7`)** |
| **Validated App Binary Coverage** | `33.33%` (`2/6`) | `22.22%` (`4/18`) | **`70.00%` (`7/10`)** |
| **Mode C Automated Binary Publication** | `0.00%` (`0/6`) | `0.00%` (`0/18`) | `0.00%` (`0/10`, `HISTORICAL_RULE_VERSION_UNVERIFIED`) |
| **TP Recall (Validated App)** | `100.0%` (`1/1`) | `66.67%` (`2/3`) | **`100.0%` (`1/1`: `11990` recovered)** |
| **FP Recall (Validated App)** | `100.0%` (`1/1`) | `13.33%` (`2/15`) | **`66.67%` (`6/9` on formerly abstained FPs)** |
| **1st-Attempt / Final JSON Validity** | `100.0%` / `100.0%` | `100.0%` / `100.0%` | **`100.0%` (`10/10`) / `100.0%` (`10/10`)** |
| **Context Overflows** | `0` | `0` | **`0`** (`max_single=7,277 / 8,192`) |
| **Mean Latency / Inference** | `112.84s` | `110.07s` | **`63.37s`** (`-42.4%` vs DEV20 combined) |
| **Peak Server 1 RAM** | — | `98.5%` | **`80.4%` (`12.34 GB / 15.36 GB`)** |

---

## 3. Per-Incident Stage A Outcome & Findings

| Inc ID | Rule ID | Archetype | GT-2 | Raw LLM | Validated App | Grnd | Tokens (`P+C`) | Lat (`s`) | Stage A Finding |
|---:|---|---|---|---|---|---:|---:|---:|---|
| `11990` | `PH_RULE_FGT_Config_Change` | `CONFIGURATION_MONITORING` | `TP` | `TP` | **`TP`** | `1.0` | `5,860+489` | `58.2` | Recovered security-control disablement (`enable->disable` on `system.external-resource`) |
| `8531` | `PH_RULE_BOGON_TRAFFIC` | `FIREWALL_SECURITY` | `FP` | `FP` | **`FP`** | `1.0` | `6,493+425` | `60.1` | Recovered single RFC5737 test-net timeout (`192.0.2.50`, `bytes_in=0`) |
| `6901` | `PH_RULE_NO_LOGS_VIA_AO` | `OPERATIONAL_MONITORING` | `FP` | `FP` | **`FP`** | `1.0` | `4,690+486` | `46.2` | Recovered `PHL_INFO` log-delay notice (`NOT_APPLICABLE` auth) |
| `4317` | `PH_RULE_NO_LOGS_FROM_DEVICE` | `OPERATIONAL_MONITORING` | `FP` | `FP` | **`FP`** | `1.0` | `5,173+505` | `51.4` | Recovered `PHL_INFO` collector delay notice |
| `13445` | `PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT` | `FIREWALL_SECURITY` | `FP` | `FP` | **`FP`** | `1.0` | `7,176+474` | `71.1` | Recovered internal 0-byte denied noise |
| `109` | `PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY` | `AUTHENTICATION_SECURITY` | `FP` | `FP` | **`FP`** | `1.0` | `6,805+475` | `66.9` | Recovered `ipsec-tunnel-up/down` misfire FP |
| `5530` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` | `FIREWALL_SECURITY` | `FP` | `FP` | **`FP`** | `1.0` | `6,921+476` | `68.4` | Recovered blocked consumer web-filter traffic |
| `12440` | `PH_RULE_ANOMALY_DNS_DEST` | `DNS_SECURITY` | `FP` | `FP` | `REQUIRES_ATTENTION` | `1.0` | `7,277+510` | `74.8` | Validator rejected (`FP_CRITERIA_UNSATISFIED`: needed public resolver rule refinement before Stage B) |
| `21614` | `PH_RULE_ANOMALY_DECREASING_EPS` | `OPERATIONAL_MONITORING` | `FP` | `FP` | `REQUIRES_ATTENTION` | `0.5` | `5,840+522` | `59.7` | Validator rejected (`UNSUPPORTED_PREDICATE` / `UNSUPPORTED_CLAIM`: exposed EPS aliasing & payload severity issue fixed prior to Stage B) |
| `8562` | `PH_RULE_HEAVY_TCP_HOST_SCAN` | `NETWORK_RECONNAISSANCE` | `FP` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `0.5` | `7,254+544` | `77.0` | Abstained conservatively on `100`-event cap (`REQUIRES_ATTENTION`); drove HTTP browsing vs port-sweep separation prior to Stage B |

### Key Stage A -> Stage B Improvements Triggered
1. Relaxed public-resolver DNS validation (`8.8.8.8, 1.1.1.1, ...`) in `modular_verdict_validator.py` (`12440`) with negated tunneling checks.
2. Added HTTP/HTTPS browsing lifecycle discrimination (`<=15%` transient timeouts and `0` denies vs multi-port probing) (`8562`) and negated-phrase handling in `ReasoningIntegrityEngine`.
3. Eliminated `-PAYLOAD-telemetry_event_severity_category` shadowing & `ordered_facts` branch disconnection in `universal_prompt_engine.py` (`21614`/`4317`), driving full Stage B validation on frozen commit `899895fe6ae9ff463a8308d65c0ff3bc8f0ba0d0`.
