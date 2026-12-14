# AIS 4.2g Final Acceptance Report

- **Phase:** AIS 4.2g — Automated Organizational Intelligence Discovery, Assisted Authorization Onboarding, Manual Action Reconciliation, FortiSIEM Evidence Recovery, Rule Contract Closeout & Definitive Verdict Coverage Optimization
- **Overall Acceptance Verdict:** **`FAIL`** (Trustworthiness, Integrity & Safety Gates: **`PASS`**; AIS 4.3 Readiness: **`BLOCKED`**)
- **Deployed Server 1 SHA:** `f1fc8ba0fcd53bc03a284ad68f50b46215c8097d` (preceded by `23f013a608a6ddc8717dcc53b512c150ae5b0000`, UPLA executions `upla-20261214-060912-e5a61e` & `upla-20261214-062241-a5b3aa`)
- **Model Retained:** `Qwen/Qwen3-14B-AWQ` on Server 2 (untouched)
- **Operational Verdict Publication:** `DISABLED` (`operational_verdict_publication_enabled=False`)
- **Git Index Issue Resolution:** Investigated `upla-20261214-045207-bc2e5b` index write failure; confirmed transient Windows/OneDrive `.git/index` file-lock race after `690876ed` had already committed AIS 4.2f artifacts cleanly. `.git/index` was unlocked and all AIS 4.2g commits (`23f013a6`, `f1fc8ba0`) synced and verified cleanly.

---

## 1. Benchmark Comparison Summary

### A. Targeted 4-Incident H100 Verification (`AIS42G-TARGETED-4B`, Mode C)
| Incident ID | Rule ID | Ground Truth | AIS 4.2f Validated | AIS 4.2g Raw LLM | AIS 4.2g Validated | Validator Status |
|---|---|---|---|---|---|---|
| `14270` | `PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `FALSE_POSITIVE` | **`FALSE_POSITIVE`** | `VALIDATED` |
| `6826` | `PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `FALSE_POSITIVE` | **`FALSE_POSITIVE`** | `VALIDATED` |
| `6834` | `PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `FALSE_POSITIVE` | **`FALSE_POSITIVE`** | `VALIDATED` |
| `5590` | `PH_RULE_HEAVY_TCP_PORT_SCAN` | `FALSE_POSITIVE` | `TRUE_POSITIVE` *(err)* | `TRUE_POSITIVE` | **`REQUIRES_ATTENTION`** | `INSUFFICIENT_EVIDENCE` (`SCAN_AUTHORIZATION_CHECK`) |

### B. DEV20 Regression (`AIS_4_1_DEV20`, `N=20`, Mode C)
| Metric | AIS 4.2f (`AIS42F-DEV20`) | AIS 4.2g (`AIS42G-DEV20-REG`) | Delta |
|---|---:|---:|---:|
| Validated Selective Accuracy | `100.0%` (`13/13`) | **`100.0%` (`13/13`)** | `0.00 pp` |
| Raw LLM Selective Accuracy | `92.86%` (`13/14`) | `92.86%` (`13/14`) | `0.00 pp` |
| Decision Coverage | `65.0%` (`13/20`) | `65.0%` (`13/20`) | `0.00 pp` |
| Correct Verdict Yield | `65.0%` (`13/20`) | `65.0%` (`13/20`) | `0.00 pp` |
| TP Recall / FP Recall | `100.0% (2/2)` / `61.11% (11/18)` | `100.0% (2/2)` / `61.11% (11/18)` | `0.00 pp` |
| Final Truncations | `0` | `0` | `0` |

### C. H100 Regression Cohort (`AIS_3_0_INDEPENDENT_HOLDOUT_100`, Reclassified `REGRESSION_COHORT`, `N=100`, Binary `N=94`, Inconclusive `N=6`)
| Metric | Target Gate | AIS 4.2f Validated | AIS 4.2g Raw LLM | AIS 4.2g Validated | Delta (4.2f -> 4.2g) | Gate Status |
|---|---:|---:|---:|---:|---:|---|
| Selective Binary Accuracy | >= 90.0% | `90.62%` (`29/32`) | `84.62%` (`33/39`) | **`94.12%` (`32/34`)** | **+3.50 pp** | **`PASS`** |
| Decision Coverage (Binary) | >= 70.0% | `34.04%` (`32/94`) | `41.49%` (`39/94`) | **`36.17%` (`34/94`)** | **+2.13 pp** | **`FAIL`** |
| Correct Verdict Yield (Binary) | >= 63.0% | `30.85%` (`29/94`) | `35.11%` (`33/94`) | **`34.04%` (`32/94`)** | **+3.19 pp** | **`FAIL`** |
| TP Recall (`N=29`) | >= 80.0% | `37.93%` (`11/29`) | `41.38%` (`12/29`) | `37.93%` (`11/29`) | `0.00 pp` | **`FAIL`** |
| FP Recall (`N=65`) | >= 80.0% | `27.69%` (`18/65`) | `32.31%` (`21/65`) | **`32.31%` (`21/65`)** | **+4.62 pp** | **`FAIL`** |
| Inconclusive Escalation (`N=6`) | 100% | `100.0%` (`6/6`) | `100.0%` (`6/6`) | **`100.0%` (`6/6`)** | `0.00 pp` | **`PASS`** |
| Errors (`FP+FN` on Binary) | <= 10% | `3` (`15166`, `5590`, `12450`) | `6` (`5 FP`, `1 FN`) | **`2`** (`15166`, `12450`) | **-1 error** | `PASS` |
| Calibration ECE / Brier | Low | `7.66%` / `0.0915` | `9.49%` / `0.1406` | **`3.97%` / `0.0598`** | **-3.69 pp / -0.0317** | `PASS` |
| Final Truncations | `0` | `0` | `0` | **`0`** | `0` | **`PASS`** |

- **Validator Net Contribution (`AIS42G-H100-REG`):** `+3` (`4` beneficial corrections [`5590`, `1107`, `12333`, `10534`], `1` cautious `14471` [`CLEARTEXT_POP3_IMAP_AUTH_CHECK` on `db_events=0`], `0` harmful overrides, `0` IPsec false rejections), raising selective accuracy `+9.50 pp` (`84.62%` -> `94.12%`).
- **Remaining 2 Definitive Errors:** `15166` (`PH_RULE_ANOMALY_TRAFFIC_DENIED_INBOUND_PORT` GT=`FALSE_POSITIVE`, predicted `TRUE_POSITIVE` due to outbound traffic conflict) and `12450` (`PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST` GT=`TRUE_POSITIVE`, predicted `FALSE_POSITIVE` due to identical telemetry vs 6 GT-FP incidents). Neither can be solved without unprincipled GT mutation or incident hardcoding.
- **Unseen Evaluation Cohort (`AIS_4_2_INDEPENDENT_HOLDOUT`):** Frozen `150` unseen incidents across `17` unique rules (`120 GDC_NOC`, `30 Demo-SOC`), `manifest_sha256=3605846de7029e00e66868ce40b558016b63f58efd2e455ddcf3c9c8cfcf8c83`, `0` FID/hash overlap with B1 regression (`DEV20+H100`) and B3 protected pilot (`AIS_3_3_PILOT_COHORT`). Not executed yet pending blind GT-3 human certification (`requires_blind_gt3_certification=True`).
- **Protected Pilot Cohort (`AIS_3_3_PILOT_COHORT`):** Untouched (`40/40` `GT0_UNREVIEWED`, `membership_sha256=301a762333b4a2e9d1a34258a1683b91f5f0e565c4aa7b042d5a0fc7e36cb57a`, `0` LLM exposures).

---

## 2. Root Cause Summary of the 60 Binary Abstentions
- **`29 / 60` (`PERMISSION_DENIED`, `db_events=0`):** Missing original/correlated raw events in local PostgreSQL; FortiSIEM `172.26.26.31` returned HTTP `403` / `400` / `406` on event/triggering-event REST APIs for `super/test`.
- **`31 / 60` (`EVIDENCE_RECOVERED`, `db_events>0`):** Evidence is present, but definitive verdicts remain safely blocked awaiting **explicit human organizational authorizations** (authorized scanners, DNS servers, external destinations/data transfers, maintenance windows, change tickets, customer exceptions — tracked in the `13` deduplicated `MA-ORG-*` actions) and the `21` pending P0 rule contracts.

---

## 3. Acceptance Gate Matrix & AIS 4.3 Decision
| Selective Accuracy >= 90% | >= 90.0% | 94.12% (32/34) | **PASS** |
| Decision Coverage (Binary N=94) >= 70% | >= 70.0% | 36.17% (34/94) | **FAIL** |
| Correct Verdict Yield (Binary N=94) >= 63% | >= 63.0% | 34.04% (32/94) | **FAIL** |
| TP Recall >= 80% | >= 80.0% | 37.93% (11/29) | **FAIL** |
| FP Recall >= 80% | >= 80.0% | 32.31% (21/65) | **FAIL** |
| Inconclusive Escalation = 100% | 100.0% (6/6) | 100.0% (6/6) | **PASS** |
| Zero Fabricated Evidence / Synthetic Auth | 0 | 0 | **PASS** |
| Zero Tenant Leakage | 0 | 0 | **PASS** |
| Zero Governance / Auth Bypass | 0 | 0 | **PASS** |
| Zero Harmful Validator Overrides/Rejections (IPsec/Total) | 0 | 0 overrides, 0 IPsec rejections | **PASS** |
| Zero Final Truncations | 0 | 0 | **PASS** |
| No Stale Resolved Manual Actions | 0 | 0 (6 stale P0 MA-CERT & 53 obsolete/dup auto-resolved cleanly) | **PASS** |
| Unseen Holdout & Pilot Cohort Integrity Preserved | Preserved | AIS_4_2_INDEPENDENT_HOLDOUT (150, 0 overlap) & AIS_3_3_PILOT_COHORT (40/40 GT0, 0 LLM exposures) | **PASS** |

**Decision:** **FAIL (AIS 4.3 Remains `BLOCKED`)** — Safety, accuracy (`94.12%`), validator integrity, calibration (`3.97%` ECE), manual action reconciliation, and dataset isolation all `PASS`, while quantitative recall/coverage/yield (`36.17%` coverage, `34.04%` yield, `37.93%` TP recall, `32.31%` FP recall) remain blocked on external human approvals, FortiSIEM privileged raw-event export, and FortiSIEM group dependency extraction.
