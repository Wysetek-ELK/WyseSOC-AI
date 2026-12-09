# 05 — Verdict Error & Abstention Root-Cause Analysis (`AIS_4_1_CYCLE5A`)

## Summary of Failures (`23` Validated Definitive Errors + `46` Binary Abstentions + `5` Escalations)
- **Incorrect Definitive Verdicts (`23` Validated / `24` Raw LLM):** `18` False Positives (GT=`FALSE_POSITIVE`, pred=`TRUE_POSITIVE`), `4` Validated / `5` Raw False Negatives (GT=`TRUE_POSITIVE`, pred=`FALSE_POSITIVE`), and `1` definitive `TRUE_POSITIVE` on `CERTIFIED_INCONCLUSIVE` (`6552`).
- **Root-Cause Distribution Across `22` Binary Definitive Errors (Validated):**
  - `Missing organizational context`: **`14`** (`6` authorized VAPT incidents `5597, 1007, 1107, 5596, 5558, 5595` + `8` benign SaaS/DNS/ISP denies `10402, 10425, 10534, 10723, 11068, 13314, 4659, 14`)
  - `LLM reasoning`: **`4`** (`16164, 15166, 7002, 5119` — single-port/bogon/denied traffic over-classified as probing/compromise at `confidence=95`)
  - `Rule interpretation`: **`4`** (`7301, 11002` FN from DEV20 `PHL_INFO` log-delay prompt overfit; `16135, 12450` blocked Advertising web-filter classified as FP matching R1/R2 prose while GT-3 adjudication recorded TP)
- **Confidence Calibration Error on `CERTIFIED_INCONCLUSIVE` (`1/6`):** `6552` (`PH_RULE_ANOMALY_SUCCESSFUL_LOGON`) predicted `TRUE_POSITIVE` at `confidence=95` despite lacking user verification.
- **Validator Rejections (`5/100`):** `1` helpful FN prevention (`15482`), `4` overly conservative rejections of correct raw verdicts (`12609`, `13002`, `16145`, `16149`).
- **Justified vs Avoidable Abstentions (`46` binary + `5` inconclusive):**
  - **Justified (`19`):** `5/6` `CERTIFIED_INCONCLUSIVE` (`14071, 14131, 14152, 14856, 14857`), `8` `DATA_TRANSFER` lacking transfer authorization, `4` `UNAUTH_DNS_QUERY`, `1` `FGT_Config_Change`, `1` `ANOMALY_OUTBOUND_AGGR_DENY`.
  - **Avoidable (`27`):** `10` `NETWORK_RECONNAISSANCE` (`HEAVY_TCP_*`), `5` `ANOMALY_DNS_DEST`, `4` `WEB_POL_VIOLATION_*` (incl. `2` `CLAIM_GROUNDING` rejections), `1` `MISP_MalwareIP_Inbound` (`CLAIM_GROUNDING`), `1` `BOGON_TRAFFIC` (`FP_EVIDENCE_JUSTIFICATION`), plus `6` other avoidable FPs/TPs.
- **Strict Non-Overfitting Rule:** Zero intelligence edits were performed against `AIS_3_0_INDEPENDENT_HOLDOUT_100`. All future fixes must be tested on a fresh independent cohort.
