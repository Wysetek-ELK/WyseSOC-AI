# 04 — Independent Empirical Accuracy Analysis (`AIS_3_0_INDEPENDENT_HOLDOUT_100`)

## 1. Cycle 5a Holdout vs Cycle 4f DEV20 Baseline
| Metric | Cycle 4f DEV20 (`N=20`) | Cycle 5a Raw LLM (`N=100`) | Cycle 5a Validated App (`N=100`) |
|---|---:|---:|---:|
| Selective Binary Accuracy | `100.0%` (`15/15`) | `56.60%` (`30/53`, CI `43.27–69.05%`) | **`54.17%`** (`26/48`, CI `40.29–67.42%`) |
| Binary Decision Coverage | `75.0%` (`15/20`) | `56.38%` (`53/94`, CI `46.30–65.96%`) | **`51.06%`** (`48/94`, CI `41.12–60.93%`) |
| Overall Correct Verdict Yield | `75.0%` (`15/20`) | `31.91%` (`30/94`, CI `23.36–41.89%`) | **`27.66%`** (`26/94`, CI `19.63–37.44%`) |
| Incorrect Definitive Verdicts (Binary / All) | `0` / `0` | `23` (`18 FP, 5 FN`) / `24` | **`22`** (`18 FP, 4 FN`) / **`23`** |
| TP Precision / Recall / F1 | `100% / 100% / 100%` | `41.94% / 44.83% / 43.34%` | `40.00% / 41.38% / 40.68%` |
| FP Precision / Recall / F1 | `100% / 72.22% / 83.87%` | `77.27% / 26.15% / 39.08%` | `77.78% / 21.54% / 33.74%` |
| Macro F1 | `91.94%` | `41.21%` | **`37.21%`** |
| Unsupported Material Claims (`VerdictGovernanceEngine`) | `0` | `5` total | **`2`** on definitive (`5` total) |
| Operational Publication Coverage (`Gov 3.5.0`) | `0.0%` (`0/20`) | — | **`0.0%` (`0/100` autonomous; `100/100` -> `ANALYST_REVIEW`)** |

## 2. Validator, Governance & Confidence Calibration
- **Validator Transitions (`5/100` = `5.0%` rejection rate):** `1` helpful FN prevention (`15482`, `OPERATIONAL_TP_MISCLASSIFIED_AS_FP`), `4` conservative rejections of correct raw verdicts (`12609` `FP_EVIDENCE_JUSTIFICATION`, `13002`, `16145`, `16149` `CLAIM_GROUNDING` `0.5`).
- **Governance Dispositions (`VerdictGovernanceEngine 3.5.0`):** `54 REPLACE` (`32 TP -> ANALYST_REVIEW`, `22 FP -> ANALYST_REVIEW`), `43 ACCEPT` (`ANALYST_REVIEW`), `3 REPAIR` (`14263`, `15554`, `2990`). Reason codes: `HISTORICAL_RULE_VERSION_UNVERIFIED` (`53`), `INCOMPLETE_OR_UNKNOWN_POPULATION_TRIGGER_UNRESOLVED` (`43`), `CORRELATION_CONDITIONS_UNRESOLVED` (`28`), `AUTHORIZATION_MATERIALLY_UNRESOLVED` (`8`), `UNRESOLVED_RULE_DEPENDENCIES` (`6`), `VALIDATOR_REJECTED_DEFINITIVE_VERDICT` (`5`).
- **Confidence Calibration (Validated Binary GT):**
  - Model self-reported confidence `90–100` (`N=41`): **`53.66%` (`22/41`)** accuracy — severe overconfidence (`19/41` definitive errors occurred at `confidence >= 90`).
  - Model self-reported confidence `75–89` (`N=7`): **`57.14%` (`4/7`)** accuracy.
  - All `52` abstentions/escalations occurred at `confidence <= 65` (`40`: `11`, `50`: `11`, `65`: `23`, plus `7` higher-confidence validator/abstention cases). `trust_score` remained capped at `3–6/100` (`is_calibrated=false`).

## 3. Stratification by Exposure, Duplicate Pairs & 97-Cluster Sensitivity
- **`87` Masked Historical Incidents (`83` binary GT, `4` inconclusive):** Validated selective accuracy **`53.33%` (`24/45`)**, coverage `54.22%`, yield `28.92%` (`11 TP, 13 TN, 17 FP, 4 FN, 38 ABST`). Inside the `87`: `12` with prior masked `Qwen/Qwen3-14B-AWQ` operational verdicts achieved `100%` (`2/2`) selective accuracy (`22.22%` yield); `41` with `Qwen2.5-7B` achieved `56.0%` (`14/25`); `17` with `POLICY_GUARD` achieved `27.27%` (`3/11`).
- **`13` No Detected Exposure Incidents (`11` binary GT, `2` inconclusive):** Validated selective accuracy **`66.67%` (`2/3`)**, coverage `27.27%` (`3/11`), yield `18.18%` (`2/11`: `14471` TP, `14270` TN, `15166` FP, `8` abstained, `2` GT-inconclusive escalated). Because `87/100` items carry masked prior SIEM/operational artifacts, independence claims apply cleanly to zero RAG/training leakage rather than completely naive telemetry distributions.
- **3 Duplicate Raw-Log Hash Pairs (`6` items -> `97` clusters):**
  - `4871` / `4872` (`GDC_NOC`, `LARGE_OUTBOUND_XFER*`): Both `GT=TRUE_POSITIVE`, both `RAW/VAL=REQUIRES_ATTENTION`.
  - `12116` / `12117` (`Demo-SOC`, `LARGE_OUTBOUND_XFER*`): Both `GT=TRUE_POSITIVE`, both `RAW/VAL=REQUIRES_ATTENTION`.
  - `12542` / `12543` (`GDC_NOC`, `LARGE_OUTBOUND_XFER*`): Both `GT=TRUE_POSITIVE`, both `RAW/VAL=REQUIRES_ATTENTION`.
- **97-Cluster Sensitivity (Validated):** Deduplicated (`N=97`, `91` binary GT) selective accuracy = **`54.17%` (`26/48`)**, coverage = `52.75%` (`48/91`), yield = `28.57%` (`26/91`); **2,000-resample cluster bootstrap 95% CIs:** selective accuracy `[40.00%, 68.63%]`, yield `[18.56%, 36.96%]`, coverage `[40.43%, 61.54%]`.

## 4. Per-Tenant & Per-Archetype Breakdown (Validated App)
- **Per-Tenant:** `Demo-SOC` (`N=59`, `53` binary): `57.14%` (`16/28`) selective, `52.83%` coverage, `30.19%` yield; `GDC_NOC` (`N=39`, `39` binary): `44.44%` (`8/18`) selective, `46.15%` coverage, `20.51%` yield; `Super` (`N=2`, `2` binary): `100.0%` (`2/2`) selective & yield.
- **Per-Archetype (Validated Selective / Yield):** `THREAT_INTELLIGENCE` `100% / 66.7%` (`2/2`); `DNS_SECURITY` `100% / 21.4%` (`3/3`, `11` abst); `NETWORK_RECONNAISSANCE` `100% / 15.4%` (`2/2`, `11` abst); `AUTHENTICATION_SECURITY` `77.8% / 70.0%` (`7/9`); `FIREWALL_SECURITY` `44.0% / 29.7%` (`11/25`, `12` FP, `2` FN); `OPERATIONAL_MONITORING` `33.3% / 25.0%` (`1/3`, `2` FN, `1` abst); `IPS_IDS` `0.0% / 0.0%` (`0/4`, `4` FP); `DATA_TRANSFER` `N/A / 0.0%` (`0/0`, `8` abst); `CONFIGURATION_MONITORING` `N/A / 0.0%` (`0/0`, `1` abst).
