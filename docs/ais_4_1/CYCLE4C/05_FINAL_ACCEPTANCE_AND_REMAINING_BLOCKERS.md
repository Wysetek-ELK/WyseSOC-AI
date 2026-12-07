# AIS 4.1 Cycle 4c — Final Acceptance & Remaining Blockers (Section 15)

- **Overall Cycle 4c Status:** **`DEVELOPMENTAL_CHECKPOINT_COMPLETE_WITH_OPEN_ACCEPTANCE_BLOCKERS`**
- **Provisional Ground Truth Notice:** All accuracy, recall, and yield results in Cycle 4c are **PROVISIONAL RELATIVE TO GT-2** (`20/20 GT2_SINGLE_REVIEW`). Independent blind **GT-3** certification (`0/20`) remains preserved as a mandatory final acceptance gate.
- **Independent Holdout Preservation:** `AIS_3_3_INDEPENDENT_HOLDOUT` (`AIS_3_0_INDEPENDENT_HOLDOUT_100`) was **NOT** accessed, evaluated, or modified.

---

## 1. Proposed Developmental Targets vs Measured Cycle 4c Outcomes (Provisional vs GT-2)

| Criterion | Target | Measured (`AIS41-C4C-CANDIDATE`, Combined DEV20 + Repeatability) | Status | Notes |
|---|---:|---:|---|---|
| **Validated Selective Accuracy** | `>= 90%` | **`100.0%` (`4/4`: `2 TP, 2 TN, 0 FP, 0 FN`)** | **`PASS` (Provisional GT-2)** | Zero false positives or false negatives in Validated App tier |
| **Binary Decision Coverage** | `>= 70%` | **`22.22%` (`4/18`)** *(Raw LLM: `27.78%` `5/18`)* | **`FAIL` (Abstention Gap)** | `14/18` binary GT items abstained due to missing org activity-authorization, missing historical baselines, or conservative LLM abstention under `HISTORICAL_RULE_VERSION_UNVERIFIED` |
| **TP Recall** | `>= 80%` | **`66.67%` (`2/3`: `5594, 18988`; `11990` abstained)** | **`FAIL` (Gap: `11990`)** | `11990` (`PH_RULE_FGT_Config_Change`) honestly abstained lacking verified ITSM change ticket / prohibition record |
| **FP Recall** | `>= 80%` | **`13.33%` (`2/15`: `22284, 6562`)** | **`FAIL` (Abstention Gap)** | `13/15` GT-2 FPs abstained safely (`REQUIRES_ATTENTION`), `0` FPs emitted |
| **Evidence Grounding** | `>= 95%` | **`97.5%` combined (`19/20` at `1.0`, `8562` abstention `0.5`; `100%` on Retest-9)** | **`PASS`** | Zero fabricated evidence citations in decisive verdicts |
| **JSON Validity** | `100%` | **`100.0%` (`51/51` executions; `100%` 1st-attempt valid)** | **`PASS`** | Zero schema/parse failures |
| **Verdict Repeatability** | `100%` | **`100.0%` (`5/5` × `3` runs = `15/15` identical)** | **`PASS`** | Bitwise identical `35,701` prompt + `2,844` completion tokens per round |
| **Context Overflow** | `0` | **`0` (`0/51`, max single prompt `7,492 / 8,192`)** | **`PASS`** | Strictly within Server 2 `8192`-token limit |
| **Unsupported Material Claims in Accepted Verdicts** | `0` | **`0`** | **`PASS`** | Every accepted decisive verdict (`5594, 18988, 22284, 6562`) grounded at `1.0` |

---

## 2. Unresolved Acceptance & Production Blockers (Accurately Recorded)

1. **GT-3 Independent Dual-Blind Certification (`0/20` Completed — Acceptance Blocker):**
   - All 20 `AIS_4_1_DEV20` items remain at `GT2_SINGLE_REVIEW` with `4` open single-reviewer discrepancies (`8531, 18092, 10548, 12058`). A second independent human reviewer must complete blind certification (and adjudicate any disputes) before holdout or production acceptance.
2. **Historical Rule Version Effective-Date Verification (`0/20` Verified — Mode C Blocker):**
   - All 20 DEV20 rules are `AUTHORITATIVE_XML_IMPORT` v1 (`import_timestamp=2026-12-01`), with `verified_effective_timestamp=None`. Consequently, Mode C governance strictly blocks automated binary publication (`0/18` = `0.0%` automated binary; `20/20` routed to `ANALYST_REVIEW` via `HISTORICAL_RULE_VERSION_UNVERIFIED`).
3. **Missing Organizational Activity-Authorization Records (`0` Section 3B Records — Coverage Blocker):**
   - Although `27/27` `ASSET_INVENTORY` (`20`) and `INTERNAL_IP_RANGE` (`7`) records are `APPROVED`, they legitimately do **not** authorize DNS resolvers (`155, 18092`), external data transfers (`10548, 12058`), vulnerability scanners (`8562, 12942, 12331`), or FortiGate configuration changes (`11990`). Without tenant-scoped `AUTHORIZED_DNS_SERVER`, `AUTHORIZED_SCANNER`, `APPROVED_EXTERNAL_DESTINATION`, `AUTHORIZED_DATA_TRANSFER`, or `APPROVED_CONFIG_CHANGE` records, decisive coverage cannot reach `>= 70%` without violating anti-fabrication rules.
4. **Missing Historical Statistical Baselines (`12440, 13445, 21614`) & Expired Upstream FortiSIEM Retention (`18988, 8562, 12942`):**
   - Live read-only FortiSIEM queries returned `0` upstream events (`EMPTY_UPSTREAM`) for the Nov 2026 incidents `18988, 8562, 12942`, and FortiSIEM historical `STAT_AVG`/`STAT_STDDEV` baselines (`113`, `107`, `116`) are unavailable in frozen snapshots, keeping deterministic checks honestly at `INSUFFICIENT_EVIDENCE`.
5. **Conservative LLM Abstention on Non-Auth-Dependent FPs (`6901, 4317, 21614, 5530, 109, 13445`):**
   - Even with `AIS41-C4C-CANDIDATE` calibration, `Qwen/Qwen3-14B-AWQ` conservatively abstained on `PHL_INFO` operational alerts (`6901, 4317, 21614`), blocked web categories (`5530`), IPsec tunnel-up/down (`109`), and internal 0-byte denied traffic (`13445`) when seeing `Authorizes Activity: False` and `HISTORICAL_RULE_VERSION_UNVERIFIED` in the prompt (`0` FPs, but lower coverage `22.22%` vs Stage C `38.89%`).
6. **Server 1 Worker Memory Pressure During Long Sequential Loops:**
   - During long 20-incident runs, Server 1 memory climbed to `98.5%` (`15.13/15.36 GB`), causing worker restarts (`HTTP 500` / `WinError 10054`) until memory freed back to `64.7%`. Resumable per-incident synchronous execution completed cleanly, but long-lived worker memory growth on Server 1 should be monitored before unattended batch runs.

---

## 3. Holdout & Next-Cycle Policy

- **Holdout Decision:** **`HOLD_OUT_DEFERRED`** — Do not execute `AIS_3_3_INDEPENDENT_HOLDOUT` until GT-3 certification, historical rule version verification, and organizational activity-authorization onboarding are resolved.
- **Cycle Termination:** No additional development cycle is initiated automatically.
