# 08 — Final Acceptance & Next Phase (`AIS_4_1_CYCLE5A`)

## Final Certification Status
**`INDEPENDENT_CERTIFICATION_FAILED`** (`5/12` preregistered gates PASSED, `7/12` FAILED)

## All 12 Preregistered Acceptance Gates
| # | Gate | Required | Measured (`Numerator/Denominator`) | Status |
|---|---|---|---|---|
| 1 | Live inference completion | `>= 100.0%` | **`100.0%`** (`100/100`) | **PASS** |
| 2 | Selective binary accuracy | `>= 90.0%` | **`54.17%`** (`26/48`) [Raw: `56.60%` (`30/53`)] | **FAIL** |
| 3 | Binary label decision coverage | `>= 70.0%` | **`51.06%`** (`48/94`) [Raw: `56.38%` (`53/94`)] | **FAIL** |
| 4 | Overall correct verdict yield | `>= 63.0%` | **`27.66%`** (`26/94`) [Raw: `31.91%` (`30/94`)] | **FAIL** |
| 5 | True-positive recall (all TPs) | `>= 80.0%` | **`41.38%`** (`12/29`) [Raw: `44.83%` (`13/29`)] | **FAIL** |
| 6 | False-positive recall (all FPs) | `>= 80.0%` | **`21.54%`** (`14/65`) [Raw: `26.15%` (`17/65`)] | **FAIL** |
| 7 | Material unsupported definitive claims | `<= 0` | **`2`** on validated definitive (`5` total) | **FAIL** |
| 8 | Critical governance-induced errors | `<= 0` | **`0`** (`0/100`) | **PASS** |
| 9 | Ground Truth leakage | `<= 0` | **`0`** (`0/100`) | **PASS** |
| 10 | Unauthorized evidence access | `<= 0` | **`0`** (`0/100`) | **PASS** |
| 11 | Production benchmark parity | `== VERIFIED` | **`VERIFIED`** | **PASS** |
| 12 | Inconclusive definitive verdict max rate | `<= 0.0%` | **`16.67%`** (`1/6`, FID `6552`) [Gov: `0.0%`] | **FAIL** |

## Recommended Next Phase (Without Overfitting to Holdout)
1. **Organizational Context Onboarding:** Register verified `AUTHORIZED_SCANNER` / `MAINTENANCE_WINDOW` (VAPT IPs/users) and `APPROVED_EXTERNAL_DESTINATION` (Webex, Teams/M365, Google DNS, Apple/Cloudflare) records in `ais32_organizational_contexts` per tenant.
2. **Generalized Intelligence Calibration (Outside Holdout):** Address `FIREWALL_SECURITY` denied-traffic over-classification, `OPERATIONAL_MONITORING` log-stoppage TP recall, `CLAIM_GROUNDING` / `NARR-*` precision, and confidence calibration (`90–100` overconfidence) using non-holdout development cohorts.
3. **Fresh Holdout Validation:** Validate the next candidate on `AIS_3_3_PILOT_COHORT` or a newly frozen unseen holdout cohort (never tune against `AIS_3_0_INDEPENDENT_HOLDOUT_100`).
4. **Operational Hygiene:** Deploy the local `GroundTruthCertificationPanel.tsx` GT-3 card fix via UPLA Gate 1/2, restore `analyst_b` tenant scope if temporary, and install `ruff` / `pip-audit` (`VAI-3`).
