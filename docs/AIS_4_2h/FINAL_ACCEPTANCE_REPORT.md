# AIS 4.2h Final Acceptance Report

- **Phase:** AIS 4.2h — Priority Certification UI Simplification, Assisted Authorization Approval, FortiSIEM API Capability Diagnostics, Evidence Recovery & Definitive Verdict Coverage Optimization
- **Deployed Server 1 SHA:** `c71186b683c116092703bced48a185a96d3747e7` (`feat/vim-1.0-infrastructure-monitoring`)
- **Model Identifier:** `Qwen/Qwen3-14B-AWQ` (`verdictum-cortex-01`, untouched)
- **Operational Verdict Publication:** `False` (`NOT_ISSUED` enforced across all governed runs)

---

## 1. Acceptance Declarations

| Track | Status | Basis |
|---|---|---|
| **Implementation Acceptance** | **PASS** | Priority Certification Queue (P0–P3), search, multi-group/individual/Select-All-Eligible, mandatory review notes & confirmation modal; Assisted Org Authorization Queue (tenant grouping, auth-type filter, impact sort, overlap detection, editable scope, 4-tier epistemic split, confirmation modal); Manual Action Center 5-bucket workflow reconciliation; empirical FortiSIEM API capability matrix & `/api/fortisiem/diagnostics` probe; `51/51` backend pytest, `3/3` AIS 4.2h UI tests + `npm test`, `next build`, and Server 1 route/API verification all passing. |
| **Intelligence Acceptance** | **FAIL** | H100 (`AIS42H-H100-CERT`, `100/100` completed) validated selective accuracy `86.11%` (`31/36`), decision coverage `38.30%` (`36/94`), correct verdict yield `32.98%` (`31/94`), TP recall `31.03%` (`9/29`), FP recall `33.85%` (`22/65`). Both recall gates (`>=80%`) and selective accuracy (`>=90%`) remain unsatisfied. |
| **AIS 4.3 Readiness** | **BLOCKED** | Kept `BLOCKED` pending resolution of 13 consolidated `MA-ORG-*` organizational authorizations, 6 remaining `Group@` FortiSIEM dependencies, 2 missing/purged FortiSIEM raw-event incidents (`15554`, `10721`), 19 uncertified P0 rules, and validator over-rejection tuning on `NETWORK_RECONNAISSANCE`. |

---

## 2. Before / After Benchmark Comparison (`MODE_C`, Four-Agent Pipeline)

### A. Holdout 100 (`AIS_3_0_INDEPENDENT_HOLDOUT_100`)

| Metric | Target | AIS 4.2g Validated (`AIS42G-H100-REG`) | AIS 4.2h Raw LLM (`AIS42H-H100-CERT`) | AIS 4.2h Validated (`AIS42H-H100-CERT`) | Gate Status |
|---|---:|---:|---:|---:|---|
| Selective Accuracy | >= 90.0% | 94.12% (32/34) | 76.36% (42/55) | **86.11% (31/36)** | **FAIL** |
| Decision Coverage (`N=94`) | >= 70.0% | 36.17% (34/94) | 58.51% (55/94) | **38.30% (36/94)** | **FAIL** |
| Correct Verdict Yield (`N=94`) | >= 63.0% | 34.04% (32/94) | 44.68% (42/94) | **32.98% (31/94)** | **FAIL** |
| TP Recall (`N=29`) | >= 80.0% | 37.93% (11/29) | 37.93% (11/29) | **31.03% (9/29)** | **FAIL** |
| FP Recall (`N=65`) | >= 80.0% | 32.31% (21/65) | 47.69% (31/65) | **33.85% (22/65)** | **FAIL** |
| Inconclusive Escalation (`N=6`) | 100.0% | 100.0% (6/6) | 50.0% (3/6) | **66.67% (4/6)** *(100% governed)* | **FAIL (Validated) / PASS (Governed)** |
| Unsupported Claims (Definitive Governed Output) | 0 | 0 | 1 (raw) | **0 governed** *(14341 rejected)* | **PASS** |
| Final Truncations | 0 | 0 | 0 | **0** | **PASS** |
| Mean Latency / Cumulative Tokens | — | — | 66,868.81 ms / 717,695 tok | 66,868.81 ms / 717,695 tok | Observed |

- **Calibration (`AIS42H-H100-CERT`, N=36 definitive):** `ECE = 6.39%`, `Brier = 0.1214` (`90-100%` band: `88.89%` `[24/27]`; `80-90%` band: `77.78%` `[7/9]`).
- **Validator Interventions (H100):** `20.0%` validator rejection rate (`19/95` non-pass transitions: `11` `FALSE_POSITIVE -> REQUIRES_ATTENTION`, `9` `TRUE_POSITIVE -> REQUIRES_ATTENTION` across rejected/insufficient/contradiction), yielding `+9.75%` selective accuracy uplift over raw LLM (`76.36% -> 86.11%`) with `8` beneficial corrections, `0` harmful overrides, and `11` harmful rejections (`9` `NETWORK_RECONNAISSANCE` valid FPs `11055, 13960, 13218, 2990, 14175, 4470, 4660, 14205, 14217` + `14073` + `12450`).
- **Validated Binary Mismatches (5/36) & Governed Handling:** `15596` (FP->TP), `10099` (FP->TP), `5558` (FP->TP), `5595` (FP->TP), `6700` (TP->FP). All 5 plus both validated `INCONCLUSIVE->TRUE_POSITIVE` cases (`14071`, `14152`) were downgraded cleanly to `ANALYST_REVIEW` by `VerdictGovernanceEngine`.

### B. DEV20 Regression (`AIS_4_1_DEV20`, `AIS42H-DEV20-FINAL`)

| Metric | AIS 4.2g Validated | AIS 4.2h Raw (`AIS42H-DEV20-FINAL`) | AIS 4.2h Validated (`AIS42H-DEV20-FINAL`) |
|---|---:|---:|---:|
| Selective Accuracy | 100.0% | 83.33% (10/12) | **100.0% (8/8)** |
| Decision Coverage (`N=20`) | 65.0% | 60.0% (12/20) | **40.0% (8/20)** |
| Correct Verdict Yield | 65.0% | 50.0% (10/20) | **40.0% (8/20)** |
| TP Recall (`N=2`) / FP Recall (`N=18`) | 100.0% / 61.11% | 50.0% / 50.0% | **50.0% / 38.89%** |
| Unsupported Claims / Truncations | 0 / 0 | 0 / 0 | **0 / 0** |

---

## 3. Protected Cohort & Security Integrity Verification

- `AIS_4_2_INDEPENDENT_HOLDOUT`: 150 unseen incidents preserved (`0` LLM exposures).
- `AIS_3_3_PILOT_COHORT`: 40 frozen incidents (`40/40 GT0`, `0` locked reviews, `0` LLM exposures).
- Tenant isolation, RBAC (`require_role`), Server 2 `Qwen/Qwen3-14B-AWQ` non-modification, and `operational_verdict_publication_enabled=False` verified intact.
