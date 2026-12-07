# AIS 4.1 Cycle 4d — Stage B Clean Frozen DEV20 Benchmark Report

> **PROVISIONAL MEASUREMENT NOTICE:** All accuracy, recall, and yield figures below are benchmarked against frozen **GT-2 provisional human reviews** (`20/20 GT2_SINGLE_REVIEW`, `0/20 GT3_CERTIFIED`). Independent blind GT-3 certification remains deferred as an explicit final acceptance requirement. Independent holdout cohorts were **NOT** accessed.

---

## 1. Execution Configuration & Provenance

- **Run Key:** `AIS41-C4D-DEV20-FINAL-20261207T142414Z`
- **Cohort:** `AIS_4_1_DEV20` (`20` incidents: `3 TP, 15 FP, 2 INCONCLUSIVE`)
- **Candidate Profile:** `AIS41-C4D-CANDIDATE` (`AIS41_C4D_SUFFICIENCY_v4.1-c4d-sufficiency`)
- **Frozen Commit SHA (Server 1 Verified via UPLA `upla-20261207-140951-922292`):** `5ce6845bc7556eb7eadbd1b6f002d46b17145cd1`
- **Model / Server 2 Config:** `Qwen/Qwen3-14B-AWQ`, `max_model_len=8192`, sequential `concurrency=1`, `enable_thinking=False` (Server 2 untouched)
- **Raw Artifact:** [c4d_stage_b_dev20_eval.json](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/ais_4_1/CYCLE4D/raw_evidence/c4d_stage_b_dev20_eval.json)

---

## 2. Three-Tier Benchmark Results (Cycle 4c vs Cycle 4d)

| Metric | Target | Cycle 4c (`Validated`) | Cycle 4d (`Raw LLM`) | Cycle 4d (`Validated App`) | Cycle 4d (`Mode C Gov`) |
|---|---:|---:|---:|---:|---:|
| **Selective Binary Accuracy** | `>= 90%` | `100.0%` (`4/4`) | **`100.0%` (`14/14`)** | **`100.0%` (`14/14`)** *(95% CI `[78.47%, 100.0%]`)* | `N/A` (`0/0`) |
| **Binary Decision Coverage** *(N=18)* | `>= 70%` | `22.22%` (`4/18`) | **`77.78%` (`14/18`)** | **`77.78%` (`14/18`)** | `0.00%` (`0/18`) |
| **Correct Binary Verdict Yield** *(N=20 / N=18)* | `>= 65%` | `20.0%` (`4/20`) / `22.22%` | **`70.0%` (`14/20`) / `77.78%` (`14/18`)** | **`70.0%` (`14/20`) / `77.78%` (`14/18`)** | `0.00%` (`0/20`) |
| **TP Recall** | `>= 80%` | `66.67%` (`2/3`) | **`100.0%` (`3/3`)** | **`100.0%` (`3/3`)** | `0.00%` (`0/3`) |
| **FP Recall** | `>= 80%` | `13.33%` (`2/15`) | `73.33%` (`11/15`) | **`73.33%` (`11/15`)** | `0.00%` (`0/15`) |
| **TP Precision / FP Precision** | — | `100%` / `100%` | `100.0%` / `100.0%` | **`100.0%` / `100.0%`** | `N/A` |
| **Balanced Accuracy / F1** | — | — | `86.66%` / `100.0%` | **`86.66%` / `100.0%`** | `0.0%` |
| **Three-Class Agreement** *(incl. Inconc)* | — | — | `80.0%` (`16/20`) | **`80.0%` (`16/20`)** | `10.0%` (`2/20`) |
| **Evidence Grounding Mean** | `>= 95%` | `97.5%` | **`100.0%` (`1.000`)** | **`100.0%` (`1.000`, `20/20`)** | `100.0%` |
| **1st-Attempt / Final JSON Validity** | `100%` | `100.0%` | **`100.0%` / `100.0%`** | **`100.0%` (`20/20`) / `100.0%`** | `100.0%` |
| **Validator Rejection Rate** | — | `20.0%` *(Raw->Val on Retest9)* | — | **`0.0%` (`0/20`)** | — |
| **Context Overflows** | `0` | `0` | `0` | **`0`** (`max 6,582 / 8,192`) | `0` |
| **Unsupported Claims in Accepted** | `0` | `0` | — | **`0`** | `0` |

> **Governance Integrity Preserved:** All `20/20` Mode C automated outcomes remained fail-closed (`ANALYST_REVIEW`, `0%` automated binary publication) because `HISTORICAL_RULE_VERSION_UNVERIFIED` remains `0/20` unverified by human review. Zero unsupported claims, zero FPs (`FP=0`), and zero FNs (`FN=0`) were emitted.

---

## 3. Incident-Level Results (All 20 Frozen DEV20 Incidents)

| Inc ID | Rule ID | Archetype | GT-2 (Prov) | C4c Val | C4d Raw -> Validated | Grnd | Att | Tokens (`P+C`) | Lat |
|---:|---|---|---|---|---|---:|---:|---:|---:|
| `5594` | `PH_RULE_CLEARTEXT_PWD_OUTBOUND` | `AUTHENTICATION_SECURITY` | `TP` | `TP` | **`TP -> TP`** | `1.0` | `1` | `5,484+522` | `56.1s` |
| `18988` | `PH_RULE_EXCESS_DENY_EXT_COUNTRY` | `FIREWALL_SECURITY` | `TP` | `TP` | **`TP -> TP`** | `1.0` | `1` | `6,251+451` | `58.7s` |
| `11990` | `PH_RULE_FGT_Config_Change` | `CONFIGURATION_MONITORING` | `TP` | `RA` | **`TP -> TP`** *(Recovered)* | `1.0` | `1` | `4,653+507` | `47.5s` |
| `22284` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST` | `WEB_FILTER_POLICY` | `FP` | `FP` | **`FP -> FP`** | `1.0` | `1` | `5,303+461` | `50.4s` |
| `6562` | `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST` | `WEB_FILTER_POLICY` | `FP` | `FP` | **`FP -> FP`** | `1.0` | `1` | `5,405+374` | `45.5s` |
| `6901` | `PH_RULE_NO_LOGS_VIA_AO` | `OPERATIONAL_MONITORING` | `FP` | `RA` | **`FP -> FP`** *(Recovered)* | `1.0` | `1` | `4,350+496` | `44.1s` |
| `4317` | `PH_RULE_NO_LOGS_FROM_DEVICE` | `OPERATIONAL_MONITORING` | `FP` | `RA` | **`FP -> FP`** *(Recovered)* | `1.0` | `1` | `4,566+505` | `45.7s` |
| `21614` | `PH_RULE_ANOMALY_DECREASING_EPS` | `OPERATIONAL_MONITORING` | `FP` | `RA` | **`FP -> FP`** *(Recovered)* | `1.0` | `1` | `4,762+451` | `45.4s` |
| `13445` | `PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT` | `FIREWALL_SECURITY` | `FP` | `RA` | **`FP -> FP`** *(Recovered)* | `1.0` | `1` | `5,578+458` | `53.6s` |
| `8531` | `PH_RULE_BOGON_TRAFFIC` | `FIREWALL_SECURITY` | `FP` | `RA` | **`FP -> FP`** *(Recovered)* | `1.0` | `1` | `5,424+464` | `51.6s` |
| `5530` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` | `WEB_FILTER_POLICY` | `FP` | `RA` | **`FP -> FP`** *(Recovered)* | `1.0` | `1` | `6,040+447` | `56.4s` |
| `109` | `PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY` | `AUTHENTICATION_SECURITY` | `FP` | `RA` | **`FP -> FP`** *(Recovered)* | `1.0` | `1` | `5,344+491` | `52.4s` |
| `12440` | `PH_RULE_ANOMALY_DNS_DEST` | `DNS_SECURITY` | `FP` | `RA` | **`FP -> FP`** *(Recovered)* | `1.0` | `1` | `5,592+476` | `54.0s` |
| `18092` | `PH_RULE_EXCESS_DNS_QUERY` | `DNS_SECURITY` | `FP` | `RA` | **`FP -> FP`** *(Recovered)* | `1.0` | `1` | `5,730+439` | `53.4s` |
| `155` | `PH_RULE_UNAUTH_DNS_QUERY` | `DNS_SECURITY` | `FP` | `RA` | `RA -> RA` *(Material Auth)* | `1.0` | `1` | `6,366+478` | `61.4s` |
| `12331` | `PH_RULE_HEAVY_TCP_PORT_SCAN` | `NETWORK_RECONNAISSANCE` | `FP` | `RA` | `RA -> RA` *(Material Auth)* | `1.0` | `1` | `6,324+414` | `57.5s` |
| `8562` | `PH_RULE_HEAVY_TCP_HOST_SCAN` | `NETWORK_RECONNAISSANCE` | `FP` | `RA` | `RA -> RA` *(Conservative)* | `1.0` | `1` | `6,539+512` | `65.9s` |
| `12942` | `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | `NETWORK_RECONNAISSANCE` | `FP` | `RA` | `RA -> RA` *(Conservative)* | `1.0` | `1` | `6,582+468` | `63.1s` |
| `10548` | `PH_RULE_LARGE_OUTBOUND_XFER` | `DATA_TRANSFER` | `INC` | `RA` | `RA -> RA` *(Correct Inc)* | `1.0` | `1` | `5,698+526` | `58.5s` |
| `12058` | `PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY` | `DATA_TRANSFER` | `INC` | `RA` | `RA -> RA` *(Correct Inc)* | `1.0` | `1` | `5,847+420` | `52.5s` |

*(Abbreviations: `TP=TRUE_POSITIVE`, `FP=FALSE_POSITIVE`, `RA=REQUIRES_ATTENTION`, `INC=INCONCLUSIVE`.)*

---

## 4. Section 9 Priority Incident Root-Cause Audit

- **Operational Monitoring (`6901, 4317, 21614`):** All `3/3` recovered cleanly to **`FALSE_POSITIVE`** (`+3` FP recall) once authorization irrelevance (`NOT_APPLICABLE`), `PHL_INFO` severity preservation, EPS aliasing, and `-PAYLOAD-` wrapper suppression were resolved.
- **Firewall & Network (`13445, 8531, 12331, 8562, 12942`):** `13445` (internal `0`-byte deny noise) and `8531` (single RFC5737 `192.0.2.50` timeout) recovered cleanly to **`FALSE_POSITIVE`**. `12331` (25 restricted ports, timeouts, `0` bytes received) properly remained **`REQUIRES_ATTENTION`** lacking `AUTHORIZED_SCANNER`. `8562` and `12942` also remained conservatively **`REQUIRES_ATTENTION`** on the frozen `5ce6845bc` pass because `Qwen/Qwen3-14B-AWQ` weighed `72` / `60` distinct destination IPs and mixed connection teardowns without verified scanner/proxy context (yielding `0` risky FPs; `11/15 = 73.33%` FP recall overall vs `>=80%` target).
- **Application, DNS & Auth (`5530, 109, 155, 12440, 18092`):** `5530` (blocked consumer Advertising/Shopping web filter), `109` (`FortiGate-ipsec-tunnel-up/down` + `VERIFIED_EMPTY` `PH_COUNTRY_GROUP_MYHOME`), `12440` (`8.8.8.8` / `1.1.1.1` public DNS), and `18092` (`8.8.8.8` symmetric DNS) all recovered to **`FALSE_POSITIVE`**. Notice `155` stopped emitting the false Cycle 4c raw `TRUE_POSITIVE` ("wrong raw TP") and consistently abstained (`REQUIRES_ATTENTION`) across `33` disparate external DNS destinations lacking `AUTHORIZED_DNS_SERVER`.
- **Firewall Config Change (`11990`):** Recovered cleanly from Cycle 4c abstention to **`TRUE_POSITIVE`** (`100%` grounded via `config.change_attribute = status[enable->disable]` on `config.object_path = system.external-resource` by `rohitp` on `GDC-MSSP-FW2`, restoring TP recall to **`100.0%` `3/3`**).
- **Data Transfer (`10548, 12058`):** Preserved honestly as **`REQUIRES_ATTENTION`** (`5.64 GB` to `172.40.20.250` and `2.79 GB` out-of-country) pending `AUTHORIZED_DATA_TRANSFER` / `APPROVED_EXTERNAL_DESTINATION` verification.
