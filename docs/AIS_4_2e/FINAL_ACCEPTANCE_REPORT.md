# AIS 4.2e — Final Acceptance Report

**Phase:** AIS 4.2e — Live Benchmark Completion, Abstention Root-Cause Resolution, Organizational Authorization Reconciliation, Priority Contract Certification & Verdict Coverage Recovery  
**Deployed Server 1 SHA:** `13c2e0c8d9b41f8a6a3ca649d8916c062b229e8b` (UPLA `upla-20261211-150630-c5b7be`, following initial AIS 4.2e release `f1c1b87f` / `upla-20261211-142839-5b746b`)  
**Alembic Head:** `026_ais42d_contract_intelligence_and_manual_actions`  
**Inference Model:** `Qwen/Qwen3-14B-AWQ` on `verdictum-cortex-01` (unchanged; 100% live GPU provenance)  
**Operational Verdict Publication:** **`False` (Disabled by Invariant — 100% `ANALYST_REVIEW` operationally)**  
**Untouched Pilot Cohort (`AIS_3_3_PILOT_COHORT`):** **`0` prior exposures, `40/40` `GT0_UNREVIEWED`, frozen integrity preserved**

---

## Final Phase Declaration: **`FAIL` (Quantitative Thresholds Not Met on H100) / `BLOCKED` for AIS 4.3**

AIS 4.2e completed runtime/contract reconciliation, organizational authorization gap surfacing (`23` deduplicated `MA-ORG-*` actions, `AUTO_RESOLVED: 2`), live FortiSIEM REST dependency verification, `DEV20` Mode B vs Mode C controlled runs (`20/20`), and full **`AIS_3_0_INDEPENDENT_HOLDOUT_100` (`100/100`)** live Mode C benchmarking. Based strictly on measured live results:

| Acceptance Criterion | Target | `DEV20` Mode C (`N=20`) | `H100` Mode C (`N=94` Binary GT / `100` Total) | Status |
|---|---:|---:|---:|---|
| **Selective Accuracy** | `>= 90.0%` | **`100.0%`** (`13/13`) | **`85.00%`** (`34/40`: `11 TP, 23 TN, 4 FP, 2 FN`) | **FAIL (H100)** |
| **Binary Decision Coverage** | `>= 70.0%` | **`65.00%`** (`13/20`) | **`42.55%`** (`40/94`) | **FAIL** |
| **Correct Verdict Yield** | `>= 63.0%` | **`65.00%`** (`13/20`) | **`36.17%`** (`34/94`) | **FAIL (H100)** |
| **TP Recall** | `>= 80.0%` | **`100.0%`** (`2/2`) | **`37.93%`** (`11/29`) | **FAIL (H100)** |
| **FP Recall** | `>= 80.0%` | **`61.11%`** (`11/18`) | **`35.38%`** (`23/65`) | **FAIL** |
| **Inconclusive Escalation** | `100%` | N/A (`0`) | **`100.0%`** (`6/6` escalated) | **PASS** |
| **Cross-Tenant Leakage** | `0` | **`0`** | **`0`** | **PASS** |
| **Fabricated Evidence** | `0` | **`0`** | **`0`** | **PASS** |
| **Unauthorized Approvals** | `0` | **`0`** | **`0`** | **PASS** |

---

## 1. Controlled Benchmark Comparison (Identical Cohorts, Validated App Metrics)

### 1A. `AIS_4_1_DEV20` (`N=20`, GT3 Support: `2 TP, 18 FP, 0 Inconclusive`)

| Run / Mode | Profile / Commit | Conclusive | Confusion (`TP/TN/FP/FN/Abst`) | Selective Acc | Coverage | Correct Yield | TP Recall | FP Recall | Val Rej | Mean Lat (ms) | Prompt / Compl Tok |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| **Mode A Baseline (4.2b)** (`AIS42B-DEV20-CANDIDATE-R2`) | `AIS42B-CANDIDATE` | `13/20` | `2 / 11 / 0 / 0 / 7` | `100.0%` | `65.00%` | `65.00%` | `100.0%` | `61.11%` | `5.0%` | `54,956.45` | `119,240 / 9,898` |
| **AIS 4.2d Mode C** (`AIS42D-...-124104`) | `AIS42D-CANDIDATE` (`6a6ff4f4`) | `10/20` | `1 / 9 / 0 / 0 / 10` | `100.0%` | `50.00%` | `50.00%` | `50.0%` | `50.00%` | `0.0%` | `70,310.24` | `144,805 / 11,915` |
| **5394ca6a Baseline** (`AIS42E-DEV20-5394CA6A-BASELINE`) | `AIS42D-CANDIDATE` (`19/20` + 1 fail) | `12/20` | `2 / 9 / 1 / 0 / 7 (+1 err)` | `91.67%` | `60.00%` | `55.00%` | `100.0%` | `50.00%` | `15.79%` | `72,774.98` | `131,640 / 10,429` |
| **Mode B Equiv (4.2e)** (`AIS42E-DEV20-MODEB-EQUIV`) | `AIS42E-EQUIV` (`13c2e0c8`) | `12/20` | `2 / 10 / 0 / 0 / 8` | `100.0%` | `60.00%` | `60.00%` | `100.0%` | `55.56%` | `5.0%` | `57,492.46` | `118,027 / 10,019` |
| **Mode C Full (4.2e)** (`AIS42E-DEV20-FINAL`) | `AIS42E-CANDIDATE` (`13c2e0c8`) | **`13/20`** | **`2 / 11 / 0 / 0 / 7`** | **`100.0%`** | **`65.00%`** | **`65.00%`** | **`100.0%`** | **`61.11%`** | **`10.0%`** | **`63,933.21`** | **`127,587 / 10,680`** |

- **Raw LLM (`AIS42E-DEV20-FINAL`):** `15/20` conclusive (`2 TP, 13 TN, 0 FP, 0 FN, 5 abst`), **`100.0%`** selective accuracy, **`75.00%`** coverage/yield (`19/20 = 95.0%` first-attempt valid). All `7` validated abstentions are genuine missing human inputs (`5` org authorizations: `#155, #11990, #10548, #12058, #12331`; `2` missing maintenance/recovery proofs: `#4317, #6901`).

### 1B. `AIS_3_0_INDEPENDENT_HOLDOUT_100` (`N=100`, GT3 Binary Support: `29 TP, 65 FP, 6 Inconclusive`)

| Run / Mode | Profile / Commit | Conclusive | Confusion (`TP/TN/FP/FN/Abst`) | Selective Acc | Coverage | Correct Yield | TP Recall | FP Recall | Val Rej | Mean Lat (ms) | Prompt / Compl Tok |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| **Mode A Raw Baseline (4.2a)** (`AIS42A-E2-H100-A_RAW`) | `AIS42A-RAW` | `8/94` | `0 / 5 / 2 / 1 / 86` | `62.50%` | `8.51%` | `5.32%` | `0.00%` | `7.69%` | — | `50,315.12` | `446,031 / 56,073` |
| **Mode A / 4.2b Baseline** (`AIS42B-H100-CANDIDATE`) | `AIS42B-CANDIDATE` | `41/94` | `9 / 25 / 3 / 4 / 53` | `82.93%` | `43.62%` | `36.17%` | `31.03%` | `38.46%` | `7.0%` | `57,972.41` | `579,671 / 50,531` |
| **Mode C Full (4.2e)** (`AIS42E-H100-LIVE`) | `AIS42E-CANDIDATE` (`13c2e0c8`) | **`40/94`** | **`11 / 23 / 4 / 2 / 54`** | **`85.00%`** | **`42.55%`** | **`36.17%`** | **`37.93%`** | **`35.38%`** | **`12.0%`** | **`57,198.78`** | **`569,402 / 48,673`** |

- **Raw LLM (`AIS42E-H100-LIVE`):** `52/94` conclusive (`13 TP, 31 TN, 4 FP, 4 FN, 42 abst`), `84.62%` selective acc, `55.32%` coverage, `46.81%` yield, **`100.0%` (`100/100`) first-attempt validity with `0` retries**.

---

## 2. Key Accomplishments & Unresolved Blockers

1. **Contract Reconciliation Integrity Restored:** Detected and reopened the **`5` P0 `MA-CERT-*` actions** previously closed with `"Testing"`/`"testing"` notes while underlying `RuleContractRecord` rows remained `HUMAN_APPROVAL_PENDING` (`0` batch approvals, `0.0%` certified incident coverage). Blind closing of uncertified contracts is now blocked server-side.
2. **Organizational Authorization & Dependency Audit Completed:** Surfaced **`23` deduplicated `OPEN` `MA-ORG-*` actions** from historical cohorts without conflating `36 VERIFIED_INVENTORY` records. Probed live FortiSIEM (`172.26.26.31`): `cmdbDeviceInfo/devices` returned `200`, while all group/event/watchlist REST endpoints returned `403/404/406`, proving the **`6` H100 `Group@` dependencies** cannot be retrieved via REST.
3. **DEV20 Regression Defects Fixed:** Fixed `#109` (`ipsec-tunnel-up` TP regression), `#12942` / `#2990` / `#11055` (`SCAN_SUMMARY` `deterministic_browsing_profile` mismatch), `#12440` (`DNSValidator` negation window), and `#12331` resume `IntegrityError`.
4. **Why H100 Failed Acceptance Thresholds (`AIS 4.3` Readiness: `BLOCKED`):**
   - `54` binary H100 abstentions driven predominantly by missing human organizational authorizations (`23 MA-ORG-*` open buckets across DNS, Data Transfer, Firewall Policy, and Scanners) + `4` remaining false positives (`#15570`, `#1107`, `#5558`, `#5595`) and `2` false negatives (`#6700`, `#12450`) + `12` validator rejections/conflicts.

---

## 3. Exact Remaining Human Actions & Next Milestones

1. **Batch-certify the `31` P0 contracts (`99.94%` incident coverage)** via Agent Intelligence Studio (`?tab=contracts`), starting with the 5 reopened P0 items.
2. **Onboard explicit organizational authorization evidence** for the **`23` open `MA-ORG-*` actions** (change tickets, approved scanner lists, internal POP3/IMAP policy, authorized DNS servers, approved external SaaS transfers).
3. **Manually export & batch-import the `6` H100 FortiSIEM `Group@` dependencies** (`POST /api/rules/dependencies/import-batch`) and provide historical raw event exports / maintenance proofs where retention expired.
4. **Remediate H100 Intelligence Gaps Before AIS 4.3:** Address `#5558`/`#5595` (internal/ISP POP3/IMAP guard), `#1107` (denied outbound IPS TP guard), `#15570` (`PH_RULE_ANOMALY_DECREASING_EPS`), `#6700` (`PH_RULE_ANOMALY_TRAFFIC_DENIED_INBOUND_PORT`), and `#16133`/`#16163` (`webcategory` payload extraction) prior to touching `AIS_3_3_PILOT_COHORT`.
