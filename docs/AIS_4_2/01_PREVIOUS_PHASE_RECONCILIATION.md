# 01. Previous Phase Reconciliation and Integrity Audit (AIS 4.1 Cycle 5a Baseline)

**Audit Timestamp:** `2026-12-09T21:18:00+05:30`  
**Baseline Run:** `AIS41-C5A-HOLDOUT100-20261209T130526Z` (`docs/AIS_4_1_CYCLE5A/`)  
**Cohort:** `AIS_3_0_INDEPENDENT_HOLDOUT_100` (`N=100`: `29 TRUE_POSITIVE`, `65 FALSE_POSITIVE`, `6 INCONCLUSIVE`)

---

## 1. Cryptographic Integrity & Frozen Configuration Verification

- **`SHA256SUMS.txt` Verification:** `14/14` artifacts verified with **`0` mismatches**.
- **Prompt Version & Frozen Config Hashes:** `AIS41_C4F_TRUSTWORTHY_v4.1-c4f-trustworthy` (`configuration_hash=64e08e75e936b3b530fa898e106cacadf646d2bb742ff1542082340d54a54fb4`, `threshold_hash=72ffe6365a7cbf079a6e2813588b5157533e896c37b85084048ee9f5d8c8562b`, `inference_sealed_sha256=9bf48757dc0d84e3a06f42088c724ac975f8ba96ac98a94be345aab34974f9f4`)
- **Candidate Model:** `Qwen/Qwen3-14B-AWQ` on Server 2 (`http://13.204.214.64:8000/v1`, `vllm_version=0.33.0`, `max_model_len=8192`)
- **Live Benchmark Completion:** `100/100` (`100.0%`), `wall_time_s = 5116.01` (`2026-12-09T13:05:26.487350+00:00` -> `2026-12-09T14:30:42.494870+00:00`), `mean_latency_ms = 50170.00` ms
- **Ground Truth Leakage & Protected Pilot Integrity:** `0` ground truth leakage detected; `AIS_3_3_PILOT_COHORT` (40 incidents) remained unexposed (`0` runs/evaluations).

---

## 2. Confusion Matrices, Metric Denominators & 12 Acceptance Gates

All Cycle 5a confusion matrices and denominators in `FINAL_EVIDENCE.json` and `CONFUSION_MATRIX.json` reconcile exactly with row-level `INCIDENT_LEVEL_RESULTS.json`:

| Metric | Raw LLM | Validated Application | Governed Operational | Required Gate |
|---|---:|---:|---:|---:|
| Definitive Binary Verdicts (`n/94`) | 53 (`56.38%`) | 48 (`51.06%`) | 0 (`0.00%`) | `>=70%` |
| Correct Definitive (`TP+TN`) | 30 (`13 TP + 17 TN`) | 26 (`12 TP + 14 TN`) | 0 | — |
| Incorrect Definitive (`FP+FN`) | 23 (`18 FP + 5 FN`) | 22 (`18 FP + 4 FN`) | 0 | — |
| Validated Selective Accuracy | `56.60%` | **`54.17%`** | `N/A` (0 definitive) | **`>=90.0%`** |
| Correct Verdict Yield (`n/94`) | `31.91%` | **`27.66%`** | `0.00%` | **`>=63.0%`** |
| TP Recall (`TP/29`) | `44.83%` (`13/29`) | **`41.38%`** (`12/29`) | `0.00%` | **`>=80.0%`** |
| FP Recall (`TN/65`) | `26.15%` (`17/65`) | **`21.54%`** (`14/65`) | `0.00%` | **`>=80.0%`** |
| Binary Abstentions (`n/94`) | 41 (`11 TP + 30 FP`) | 46 (`13 TP + 33 FP`) | 94 | — |
| Inconclusive Definitive Rate (`n/6`) | `16.67%` (`1/6`, FID `6552`) | **`16.67%`** (`1/6`, FID `6552`) | `0.00%` (`0/6`) | **`0.0%`** |
| Material Unsupported Claims | — | **`2`** (FIDs `5597`, `5119`) | `0` | **`0`** |

- **Acceptance Gates Result (Cycle 5a):** **`5/12` passed**; **`7/12` failed**.

---

## 3. Reconciliation of Abstention Accounting Discrepancy

- In Cycle 5a `docs/AIS_4_1_CYCLE5A/04_INDEPENDENT_ACCURACY_ANALYSIS.md`, prose referred to *"All 52 abstentions/escalations occurred at confidence <= 65 (40: 11, 50: 11, 65: 23, plus 7 higher-confidence validator/abstention cases)"*.
- Exact row-level reconciliation against `INCIDENT_LEVEL_RESULTS.json` shows **`51`** non-definitive validated outputs (`46` binary abstentions + `5` inconclusive escalations = `51`; plus `1` inconclusive definitive FID `6552` and `48` binary definitive = `100` total):
  - `model_confidence == 40`: `11`
  - `model_confidence == 50`: `11`
  - `model_confidence == 65`: `23`
  - `model_confidence == 75`: `1` (FID `4685`)
  - `model_confidence == 95`: `5` (the `5` validator rejections: FIDs `12609`, `13002`, `15482`, `16145`, `16149`)
- `CONFUSION_MATRIX.json` explicitly lists `inc_def` (`1` for Raw/Validated, `0` for Governed) and `inc_esc` (`5` for Raw/Validated, `6` for Governed) across all 3 layers matching `FINAL_EVIDENCE.json`. Locked Cycle 5a records remain untouched; exact reconciled figures are preserved here.

---

## 4. Investigation of Reported GT Adjudication Discrepancies (`16135` and `12450`)

- **FID `16135`** (`PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST`, `GDC_NOC`): LLM classified `FALSE_POSITIVE` (`conf=85`), validated layer retained `FALSE_POSITIVE`, governed layer replaced with `ANALYST_REVIEW`. Cycle 5a RCA noted: *"Model classified blocked Advertising web-filter as FP (matching R1/R2 prose), while GT-3 adjudication recorded TRUE_POSITIVE."*
- **FID `12450`** (`PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST`, `GDC_NOC`): LLM classified `FALSE_POSITIVE` (`conf=95`), validated layer retained `FALSE_POSITIVE`, governed layer replaced with `ANALYST_REVIEW`. Cycle 5a RCA noted the same discrepancy between R1/R2 blocked-advertising policy rationale and GT-3 `TRUE_POSITIVE` adjudication.
- **Compliance & Separation Action:** Locked human GT-3 verdicts were **NOT** modified. Inspecting the underlying PostgreSQL `analyst_verdict_reviews` / `analyst_review_adjudications` rows on Server 1 requires authenticated Server 1 DB/admin access and, if warranted, an authorized independent GT re-review workflow (`MA-42-03`).

---

## 5. `analyst_b` Scope & Cycle 5a UI Deployment Status

- **`analyst_b` Temporary `GLOBAL` Scope:** Cycle 5a evidence (`docs/AIS_4_1_CYCLE5/01_PRE_EXECUTION_VERIFICATION.md`, `MA-C5A-01`) verified `analyst_b` (`user_id=24`, role `ANALYST`) had `customer` changed to `null` (`GLOBAL`) at `2026-12-09T08:23:55.653009Z` for cross-tenant GT certification, and restoration remained pending post-Cycle 5a. Live Server 1 DB verification/restoration via UPLA/authorized DBA is tracked in `MA-42-03`.
- **Cycle 5a GT-3 UI Fix Deployment:** `docs/upla/upla-20261209-144046-e07af9/DEPLOYMENT_REPORT.md` confirms commit `bdf79dab639b81b3f9242ca42cc3bc3ca3da426` (containing `GroundTruthCertificationPanel.tsx` showing `94 def · 6 inc`) was deployed and built on Server 1 (`172.26.41.240`). HTTP GET checks during AIS 4.2 returned `200 OK` on `/human-review-queue` and `/agent-intelligence-studio`.
