# AIS 4.1 Cycle 4d — Prompt Token Optimization & Validation Comparison

> **Context Window Guardrail:** Server 2 (`Qwen/Qwen3-14B-AWQ`) enforces an `8,192`-token context limit (`max_model_len=8192`). Cycle 4d enforces compact prompt budget discipline without losing mandatory telemetry, rule semantics, or provenance.

---

## 1. Prompt & Pipeline Optimizations Applied (`AIS41-C4D-CANDIDATE`)

Implemented in [universal_prompt_engine.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/universal_prompt_engine.py), [evidence_sufficiency_engine.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/evidence_sufficiency_engine.py), [model_claim_extractor.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/model_claim_extractor.py), [reasoning_integrity_engine.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/reasoning_integrity_engine.py), and [modular_verdict_validator.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/modular_verdict_validator.py):

1. **Eliminated Non-Authorizing & Publication-Only Prompt Noise (`AIS41_C4D_SUFFICIENCY_v4.1-c4d-sufficiency`):**
   - Replaced verbose `Authorizes Activity: False` (`ASSET_INVENTORY` / `INTERNAL_IP_RANGE` matched boilerplate) with explicit `Authorization Requirement: NOT_APPLICABLE` when pre-LLM sufficiency determines authorization is irrelevant, preserving `Authorization State` strictly when authorization is material.
   - Removed publication-only `HISTORICAL_RULE_VERSION_UNVERIFIED` warnings from analytical Mode B reasoning prompts (retained in downstream Mode C governance).
   - Replaced unrelated archetype rules with single target-archetype guidance (`_ARCHETYPE_GUIDANCE_C4D`), compact `SECTION 2: EVIDENCE SUFFICIENCY & ARCHETYPE`, and deduplicated canonical evidence capped cleanly at 16 high-signal distinct records plus 1 compact event without redundant `rawMessage` / `rule_contract_summary` / `verified_intelligence_package` wrappers.
2. **Evidence & Grounding Fidelity Fixes:**
   - Restored `if use_prompt_c3:` critical-field retention under `use_prompt_c4d` (previously skipped via `elif` whenever `ordered_facts` existed), preserving `telemetry.event_severity`, `telemetry.events_per_sec`, `network.bytes_in`, `network.bytes_out`, and `webcategory`.
   - Suppressed incident-wrapper `EV-*-PAYLOAD-telemetry_event_severity_category` (`LOW`/`MEDIUM`) whenever event-level `telemetry.event_severity` (`PHL_INFO`) or `telemetry.event_severity_category` exists — eliminating Retry Attempt-2 output truncations seen on `4317` and `21614` (`1st-attempt JSON validity: 100.0%`, `0` retries).
   - Fixed FortiGate attribute normalization (`cfgpath`, `cfgobj`, `cfgattr`, `ui`, `logdesc`, `phlogdetail`, `jobname`, `xauthuser`) and aggregate field aliases (`events_per_sec_metrics`, `distinct_destination_ip_count`), plus negated-phrase safe handling (`"no denied flows"`) in `ReasoningIntegrityEngine` and `disabl` / `external resource` grammatical matching in `ModularVerdictValidator`.

---

## 2. Token Consumption & Latency Comparison (Cycle 4c vs Cycle 4d DEV20)

| Aggregate Metric | Cycle 4c Combined (`DEV20 + Retest9`) | Cycle 4d Clean Frozen (`AIS41-C4D-DEV20-FINAL-20261207T142414Z`) | Delta |
|---|---:|---:|---:|
| **Prompt Tokens (Total, N=20)** | `149,806` | **`111,838`** | **`-25.34%`** |
| **Mean Prompt Tokens / Incident** | `7,490.3` | **`5,591.9`** | **`-25.34%`** |
| **Max Single-Request Prompt Tokens** | `7,492` (`700` headroom) | **`6,582`** (`1,610` headroom) | **`-910` tokens** |
| **Completion Tokens (Total, N=20)** | `11,085` (`554.3` avg) | **`9,360` (`468.0` avg)** | **`-15.56%`** |
| **Cumulative Tokens (`Prompt + Completion`)** | `160,891` | **`121,198`** | **`-24.67%`** |
| **Context Overflows (`> 8,192`)** | `0` | **`0`** | `0` |
| **Retries / Failed GPU Calls** | `1` retry (`12331`) / `0` | **`0` retries / `0` failed** | **`0.0%` retry rate** |
| **1st-Attempt / Final JSON Validity** | `100.0%` / `100.0%` | **`100.0%` (`20/20`) / `100.0%` (`20/20`)** | Preserved |
| **Claim Grounding Ratio (Mean)** | `0.975` (`97.5%`) | **`1.000` (`100.0%`, `20/20`)** | **`+2.5 pp`** |
| **Mean Inference Latency** | `110.07s` | **`53.68s`** (`median 53.48s, p95 65.86s`) | **`-51.23%`** |

---

## 3. Per-Incident Token & Compaction Breakdown

| Inc ID | Rule ID | Pre-Compaction Est. | C4c Prompt | C4d Prompt | Reduction | C4d Comp | C4d Lat |
|---:|---|---:|---:|---:|---:|---:|---:|
| `12331` | `PH_RULE_HEAVY_TCP_PORT_SCAN` | `80,617` | `14,897` *(2 att)* | `6,324` | `-57.5%` | `414` | `57.5s` |
| `11990` | `PH_RULE_FGT_Config_Change` | `16,644` | `7,384` | `4,653` | `-37.0%` | `507` | `47.5s` |
| `21614` | `PH_RULE_ANOMALY_DECREASING_EPS` | `35,336` | `7,371` | `4,762` | `-35.4%` | `451` | `45.4s` |
| `4317` | `PH_RULE_NO_LOGS_FROM_DEVICE` | `10,262` | `6,982` | `4,566` | `-34.6%` | `505` | `45.7s` |
| `6901` | `PH_RULE_NO_LOGS_VIA_AO` | `9,208` | `6,424` | `4,350` | `-32.3%` | `496` | `44.1s` |
| `8531` | `PH_RULE_BOGON_TRAFFIC` | `15,686` | `7,358` | `5,424` | `-26.3%` | `464` | `51.6s` |
| `22284` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST` | `33,647` | `7,020` | `5,303` | `-24.5%` | `461` | `50.4s` |
| `12440` | `PH_RULE_ANOMALY_DNS_DEST` | `117,572` | `7,332` | `5,592` | `-23.7%` | `476` | `54.0s` |
| `109` | `PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY` | `24,813` | `6,902` | `5,344` | `-22.6%` | `491` | `52.4s` |
| `13445` | `PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT` | `188,430` | `7,099` | `5,578` | `-21.4%` | `458` | `53.6s` |
| `10548` | `PH_RULE_LARGE_OUTBOUND_XFER` | `28,844` | `7,250` | `5,698` | `-21.4%` | `526` | `58.5s` |
| `5594` | `PH_RULE_CLEARTEXT_PWD_OUTBOUND` | `20,115` | `6,809` | `5,484` | `-19.5%` | `522` | `56.1s` |
| `6562` | `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST` | `38,433` | `6,632` | `5,405` | `-18.5%` | `374` | `45.5s` |
| `5530` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` | `87,209` | `7,358` | `6,040` | `-17.9%` | `447` | `56.4s` |
| `12058` | `PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY` | `76,435` | `7,113` | `5,847` | `-17.8%` | `420` | `52.5s` |
| `18092` | `PH_RULE_EXCESS_DNS_QUERY` | `223,128` | `6,893` | `5,730` | `-16.9%` | `439` | `53.4s` |
| `18988` | `PH_RULE_EXCESS_DENY_EXT_COUNTRY` | `245,944` | `7,353` | `6,251` | `-15.0%` | `451` | `58.7s` |
| `155` | `PH_RULE_UNAUTH_DNS_QUERY` | `179,586` | `7,314` | `6,366` | `-13.0%` | `478` | `61.4s` |
| `8562` | `PH_RULE_HEAVY_TCP_HOST_SCAN` | `342,052` | `7,137` | `6,539` | `-8.4%` | `512` | `65.9s` |
| `12942` | `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | `321,242` | `7,178` | `6,582` | `-8.3%` | `468` | `63.1s` |
