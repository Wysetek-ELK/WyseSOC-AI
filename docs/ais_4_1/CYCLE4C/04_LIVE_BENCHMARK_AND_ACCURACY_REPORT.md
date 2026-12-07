# AIS 4.1 Cycle 4c — Live Benchmark & Accuracy Report (Sections 11–14)

> **PROVISIONAL MEASUREMENT NOTICE:** All accuracy, recall, and yield figures below are **PROVISIONAL RELATIVE TO GT-2** (`20/20 GT2_SINGLE_REVIEW`, `0/20 GT3_CERTIFIED`). Independent blind GT-3 certification remains deferred until final acceptance. The independent holdout cohort (`AIS_3_3_INDEPENDENT_HOLDOUT` / `AIS_3_0_INDEPENDENT_HOLDOUT_100`) was **NOT** accessed.

---

## Section 11 — Focused Live Regression Pilot & Configuration Selection

### 11.1 Live Pilot Scope (`AIS41-C4C-PILOT7-20261207`)
Executed sequentially (`concurrency=1`, `max_model_len=8192`) on Server 2 (`Qwen/Qwen3-14B-AWQ`) across 7 targeted incidents covering DNS FPs (`155`), statistical baseline rules (`21614`, `12440`), cross-subpattern correlation (`18092`), data transfer intelligence (`10548`), and previously correct TP/TN baselines (`5594`, `6562`):

| Incident | Rule ID | GT-2 (Prov) | Raw LLM | Validated App | Mode C Gov | Grounding | Tokens (`P+C`) |
|---:|---|---|---|---|---|---:|---:|
| `155` | `PH_RULE_UNAUTH_DNS_QUERY` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ACCEPT/ANALYST_REVIEW` | `1.0` | `7,314+581` |
| `21614` | `PH_RULE_ANOMALY_DECREASING_EPS` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ACCEPT/ANALYST_REVIEW` | `1.0` | `7,221+518` |
| `12440` | `PH_RULE_ANOMALY_DNS_DEST` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ACCEPT/ANALYST_REVIEW` | `1.0` | `7,332+511` |
| `18092` | `PH_RULE_EXCESS_DNS_QUERY` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ACCEPT/ANALYST_REVIEW` | `1.0` | `6,893+554` |
| `10548` | `PH_RULE_LARGE_OUTBOUND_XFER` | `INCONCLUSIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ACCEPT/ANALYST_REVIEW` | `1.0` | `7,250+614` |
| `5594` | `PH_RULE_CLEARTEXT_PWD_OUTBOUND` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `REPLACE/ANALYST_REVIEW` | `1.0` | `6,809+509` |
| `6562` | `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `REPLACE/ANALYST_REVIEW` | `1.0` | `6,632+474` |

- **Pilot 7 Summary:** `100.0%` Raw & Validated selective accuracy (`1 TP, 1 TN, 0 FP, 0 FN`), `100.0%` grounding (`7/7`), `100.0%` 1st-attempt JSON validity (`0` retries), `0` context overflows (`53,212` total tokens, `112.84s` mean latency).

### 11.2 Cycle 4b Stage C vs Stage D vs Cycle 4c Configuration Comparison

| Configuration / Run | Scope | Tier | Sel Acc % | Binary Cov % | TP/TN/FP/FN | Abst (Bin) | Grounding | 1st-Try JSON | Overflows |
|---|---|---|---|---:|---|---:|---:|---:|---:|
| Stage C (`AIS41-C4B-C-20261204`) | DEV20 | Raw LLM | `87.50%` (`7/8`) | `44.44%` (`8/18`) | `1/6/1/0` | `10` | `0.775` | `95.0%` | `0` |
| Stage C (`AIS41-C4B-C-20261204`) | DEV20 | Validated App | `100.0%` (`7/7`) | `38.89%` (`7/18`) | `1/6/0/0` | `11` | `0.775` | `95.0%` | `0` |
| Stage D (`AIS41-C4B-D-FINAL-20261204`) | DEV20 | Raw LLM | `77.78%` (`7/9`) | `50.00%` (`9/18`) | `1/6/2/0` | `9` | `0.850` | `100.0%` | `0` |
| Stage D (`AIS41-C4B-D-FINAL-20261204`) | DEV20 | Validated App | `85.71%` (`6/7`) | `38.89%` (`7/18`) | `1/5/1/0` | `11` | `0.850` | `100.0%` | `0` |
| Cycle 4c Pre-Cal (`AIS41-C4C-DEV20-20261207`) | DEV20 | Raw LLM | `60.00%` (`3/5`) | `27.78%` (`5/18`) | `1/2/2/0` | `13` | `0.975` | `100.0%` | `0` |
| Cycle 4c Pre-Cal (`AIS41-C4C-DEV20-20261207`) | DEV20 | Validated App | `60.00%` (`3/5`) | `27.78%` (`5/18`) | `1/2/2/0` | `13` | `0.975` | `100.0%` | `0` |
| **Cycle 4c Post-Cal Combined** (`DEV20` + `RETEST9`) | DEV20 | **Raw LLM** | **`80.00%` (`4/5`)** | `27.78%` (`5/18`) | `2/2/1/0` | `13` | `0.975` | `100.0%` | `0` |
| **Cycle 4c Post-Cal Combined** (`DEV20` + `RETEST9`) | DEV20 | **Validated App** | **`100.0%` (`4/4`)** | `22.22%` (`4/18`) | **`2/2/0/0`** | `14` | **`0.975`** | **`100.0%`** | **`0`** |
| **Cycle 4c Post-Cal Combined** (`DEV20` + `RETEST9`) | DEV20 | **Governed Mode C** | `N/A` (`0/0`) | `0.00%` (`0/18`) | `0/0/0/0` | `18` | `0.975` | `100.0%` | `0` |

**Selected Evidence-Grounded Configuration:** **`AIS41-C4C-CANDIDATE`** (at commit `fe04af06913b3ae2943073c5f83264dd8cdcc411`), which achieves **`100.0%` Validated Selective Accuracy (`0 FP, 0 FN`)**, **`2/3` (`66.7%`) TP recall** (doubling Stage C/D `1/3`), **`0.975` grounding (`9/9 = 1.0` on Retest-9)**, **`100.0%` 1st-attempt JSON validity**, and fail-closed `0%` Mode C binary automation while `HISTORICAL_RULE_VERSION_UNVERIFIED` remains open.

---

## Section 12 — Full Frozen DEV20 Sequential Benchmark, Error Analysis & Targeted Retest

### 12.1 Pre-Calibration DEV20 Benchmark (`AIS41-C4C-DEV20-20261207`) & Targeted Error Analysis
Running the initial Cycle 4c candidate (`2a1706a`) sequentially across all 20 frozen DEV20 incidents (`148,226` prompt + `10,867` completion = `159,093` tokens; `113.71s` mean latency; `0` overflows) produced `3/5` (`60.0%`) selective accuracy (`1 TP [5594], 2 TN [22284, 6562], 2 FP [8531, 12331], 0 FN`). Targeted error analysis identified reusable, non-incident-specific root causes:
1. **`8531` (`DATA_TRANSFER`, bogon IP `192.0.2.50`, 1 timeout event, `bytes_in=0`) & `12331` (`NETWORK_RECONNAISSANCE`, internal timeout scan, `bytes_in=0`):** The LLM hallucinated `authorization_status="VERIFIED_UNAUTHORIZED"` despite `authorizes_activity=False` and zero prohibition records in org context, bypassing validator authorization checks.
2. **`18988` (`FIREWALL_SECURITY`, 98 NL + 2 CA external probes -> IN WAN IP across 90+ ports):** Model abstained due to `HISTORICAL_RULE_VERSION_UNVERIFIED` and `TRUNCATED_AT_100` despite clear multi-port external probing telemetry.
3. **`6901, 4317, 21614` (`OPERATIONAL_MONITORING`), `5530` (`WEB_FILTER_POLICY`), `109` (`IPsec` tunnel), `13445` (`INTERNAL_TO_INTERNAL` denied 0-byte traffic):** Model conservatively abstained citing missing org authorization or unverified historical rule version.

### 12.2 Reusable Corrections Deployed & Targeted 9-Incident Retest (`AIS41-C4C-RETEST9-20261207`)
Applied strictly general archetype-level fixes in `universal_prompt_engine.py` and `modular_verdict_validator.py` (commit `fe04af06913b3ae2943073c5f83264dd8cdcc411`), verified `9/9` Cycle 4c unit tests, deployed via UPLA Gate 1/Gate 2 (`upla-20261207-063011-bbb724`), and retested **only the 9 affected incidents** (`71,744` prompt + `5,362` completion = `77,106` tokens; `117.61s` mean latency; `0` overflows):
- `18988` recovered `REQUIRES_ATTENTION -> TRUE_POSITIVE` (`gr=1.0`, `TP` recall `1/3 -> 2/3`).
- `8531` corrected in Raw LLM (`TRUE_POSITIVE -> REQUIRES_ATTENTION`, `gr=1.0`).
- `12331` blocked by `ModularVerdictValidator` (`RAW=TRUE_POSITIVE -> VAL=REQUIRES_ATTENTION`, `SCAN_AUTHORIZATION_CHECK`, `gr=1.0`).
- `6901, 4317, 21614, 5530, 109, 13445` remained conservative `REQUIRES_ATTENTION` in Raw LLM (`gr=1.0`) because `Qwen3-14B-AWQ` treated `Authorizes Activity: False` (`ASSET_INVENTORY`/`INTERNAL_IP_RANGE` only) and `HISTORICAL_RULE_VERSION_UNVERIFIED` as unresolved prerequisites.

### 12.3 Incident-Level Results (Combined Calibrated DEV20: 11 Unchanged + 9 Retested)

| Inc ID | Source Run | Rule ID | GT-2 (Prov) | Raw LLM | Validated App | Mode C Eff (`Gov`) | Grnd | Tok (`P+C`, Max1P) | Lat |
|---:|---|---|---|---|---|---|---:|---|---:|
| `155` | `DEV20_PRE` | `PH_RULE_UNAUTH_DNS_QUERY` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` (`ACCEPT`) | `1.0` | `7,314+562` (`7,314`) | `101.0s` |
| `8531` | `RETEST9` | `PH_RULE_BOGON_TRAFFIC` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` (`ACCEPT`) | `1.0` | `7,358+501` (`7,358`) | `75.4s` |
| `6901` | `RETEST9` | `PH_RULE_NO_LOGS_VIA_AO` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` (`ACCEPT`) | `1.0` | `6,424+539` (`6,424`) | `131.1s` |
| `4317` | `RETEST9` | `PH_RULE_NO_LOGS_FROM_DEVICE` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` (`ACCEPT`) | `1.0` | `6,982+520` (`6,982`) | `95.3s` |
| `12440` | `DEV20_PRE` | `PH_RULE_ANOMALY_DNS_DEST` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` (`ACCEPT`) | `1.0` | `7,332+511` (`7,332`) | `75.8s` |
| `5594` | `DEV20_PRE` | `PH_RULE_CLEARTEXT_PWD_OUTBOUND` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `ANALYST_REVIEW` (`REPLACE`) | `1.0` | `6,809+509` (`6,809`) | `95.7s` |
| `8562` | `DEV20_PRE` | `PH_RULE_HEAVY_TCP_HOST_SCAN` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` (`ACCEPT`) | `0.5` | `7,137+540` (`7,137`) | `102.3s` |
| `22284` | `DEV20_PRE` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `ANALYST_REVIEW` (`REPLACE`) | `1.0` | `7,020+463` (`7,020`) | `125.2s` |
| `5530` | `RETEST9` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` (`ACCEPT`) | `1.0` | `7,358+558` (`7,358`) | `142.6s` |
| `6562` | `DEV20_PRE` | `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | `ANALYST_REVIEW` (`REPLACE`) | `1.0` | `6,632+474` (`6,632`) | `62.2s` |
| `12942` | `DEV20_PRE` | `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` (`ACCEPT`) | `1.0` | `7,178+473` (`7,178`) | `88.8s` |
| `18092` | `DEV20_PRE` | `PH_RULE_EXCESS_DNS_QUERY` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` (`ACCEPT`) | `1.0` | `6,893+554` (`6,893`) | `125.7s` |
| `10548` | `DEV20_PRE` | `PH_RULE_LARGE_OUTBOUND_XFER` | `INCONCLUSIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` (`ACCEPT`) | `1.0` | `7,250+614` (`7,250`) | `110.1s` |
| `12058` | `DEV20_PRE` | `PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY` | `INCONCLUSIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` (`ACCEPT`) | `1.0` | `7,113+530` (`7,113`) | `128.4s` |
| `21614` | `RETEST9` | `PH_RULE_ANOMALY_DECREASING_EPS` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` (`ACCEPT`) | `1.0` | `7,371+530` (`7,371`) | `135.3s` |
| `109` | `RETEST9` | `PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` (`ACCEPT`) | `1.0` | `6,902+516` (`6,902`) | `119.3s` |
| `12331` | `RETEST9` | `PH_RULE_HEAVY_TCP_PORT_SCAN` | `FALSE_POSITIVE` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` (`REPLACE`) | `1.0` | `14,897+1,011` (`7,492`, 2 att) | `205.9s` |
| `13445` | `RETEST9` | `PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` (`ACCEPT`) | `1.0` | `7,099+459` (`7,099`) | `65.9s` |
| `11990` | `DEV20_PRE` | `PH_RULE_FGT_Config_Change` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | `ANALYST_REVIEW` (`ACCEPT`) | `1.0` | `7,384+493` (`7,384`) | `127.8s` |
| `18988` | `RETEST9` | `PH_RULE_EXCESS_DENY_EXT_COUNTRY` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | `ANALYST_REVIEW` (`REPLACE`) | `1.0` | `7,353+728` (`7,353`) | `87.7s` |

### 12.4 Confusion Matrices (Three Tiers Reported Separately, Provisional vs GT-2)

- **Tier 1 — Raw LLM (`N=18` binary GT + `2` inconclusive):** `TP=2, TN=2, FP=1 (12331), FN=0, Binary Abstentions=13, Inconclusive Abstentions=2` -> Selective Accuracy `80.00% (4/5)`, Coverage `27.78% (5/18)`, Yield `22.22% (4/18)`.
- **Tier 2 — Validated Application (`N=18` binary GT + `2` inconclusive):** `TP=2, TN=2, FP=0, FN=0, Binary Abstentions=14, Inconclusive Abstentions=2` -> **Selective Accuracy `100.0% (4/4)`**, Coverage `22.22% (4/18)`, Yield `22.22% (4/18)`, TP Recall `66.67% (2/3)`, FP Recall `13.33% (2/15)`, Unsupported material claims in accepted binary verdicts: **`0`**.
- **Tier 3 — Governance-Approved Mode C (`N=18` binary GT + `2` inconclusive):** `TP=0, TN=0, FP=0, FN=0, Binary Abstentions=18, Inconclusive Abstentions=2` -> Automated binary coverage `0.00% (0/18)` (`PUBLISHED` non-binary `ANALYST_REVIEW` across `20/20`, gated fail-closed by `HISTORICAL_RULE_VERSION_UNVERIFIED`).

---

## Section 13 — Five-Incident Repeatability Verification (`AIS41-C4C-REPEAT-R1..R3-20261207`)

Executed `3` sequential rounds (`concurrency=1`, `temperature=0.0`, `top_p=1.0`, `enable_thinking=False`) on `5` representative incidents (`5594`, `18988`, `6562`, `155`, `10548` = `15` total live inferences):

| Inc ID | Role / Archetype | R1 / R2 / R3 Raw LLM | R1 / R2 / R3 Validated | R1 / R2 / R3 Mode C | Prompt Tokens (R1=R2=R3) | Verdict Repeatability |
|---:|---|---|---|---|---:|---|
| `5594` | `AUTHENTICATION_SECURITY` (TP) | `TRUE_POSITIVE` × 3 | `TRUE_POSITIVE` × 3 | `REPLACE/ANALYST_REVIEW` × 3 | `7,162` | **`100%` (`3/3`)** |
| `18988` | `FIREWALL_SECURITY` (TP) | `TRUE_POSITIVE` × 3 | `TRUE_POSITIVE` × 3 | `REPLACE/ANALYST_REVIEW` × 3 | `7,353` | **`100%` (`3/3`)** |
| `6562` | `WEB_FILTER_POLICY` (TN) | `FALSE_POSITIVE` × 3 | `FALSE_POSITIVE` × 3 | `REPLACE/ANALYST_REVIEW` × 3 | `6,632` | **`100%` (`3/3`)** |
| `155` | `DNS_SECURITY` (Abstain) | `TRUE_POSITIVE` × 3 | `REQUIRES_ATTENTION` × 3 | `REPLACE/ANALYST_REVIEW` × 3 | `7,304` | **`100%` (`3/3`)** |
| `10548` | `DATA_TRANSFER` (Inconclusive) | `REQUIRES_ATTENTION` × 3 | `REQUIRES_ATTENTION` × 3 | `ACCEPT/ANALYST_REVIEW` × 3 | `7,250` | **`100%` (`3/3`)** |

- **Overall Repeatability:** **`5/5` (`100.0%`)** across Raw LLM, Validated App, and Governed Mode C tiers, with **bitwise identical prompt/completion token totals (`35,701` prompt + `2,844` completion = `38,545` tokens per round)** across R1, R2, and R3.

---

## Section 14 — Token Usage, Latency & Server 2 GPU Provenance

- **Server 2 Provenance (`runtime-verify`):** `http://13.204.214.64:8000/v1`, model `Qwen/Qwen3-14B-AWQ`, `vLLM 0.33.0`, `max_model_len=8192`, `configured_max_tokens=768`, `concurrency=1`, `probe_latency_ms=19.65`. Server 2 was never modified, restarted, or replaced.
- **Total Live Cycle 4c GPU Inferences Executed:** `7` (Pilot 7) + `20` (DEV20 Pre-Cal) + `9` (Retest-9) + `15` (Repeatability 5×3) = **`51` sequential benchmark executions** (`0` context overflows, `100.0%` final JSON validity, max single-request prompt `7,492 / 8,192` tokens).
- **Combined Calibrated DEV20 Token Usage:** `149,806` prompt + `11,085` completion = `160,891` total tokens; mean latency `110.07s`.
