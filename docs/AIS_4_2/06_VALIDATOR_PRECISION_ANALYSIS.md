# 06. Independent Verdict Validator Precision Analysis

**Modified Modules:**  
- `backend/app/services/model_claim_extractor.py`  
- `backend/app/services/modular_verdict_validator.py`  
- `backend/app/services/ais32_benchmark_service.py` (`compute_validator_effectiveness()`)

---

## 1. Cycle 5a Validator Audit (`5` Rejections + `2` Narrative Defects)

| FID | Rule | GT-3 | Raw LLM | Validated App | Validator Check / Defect | Root Cause & General AIS 4.2 Fix |
|---:|---|---|---|---|---|---|
| `12609` | `PH_RULE_BOGON_TRAFFIC` | `FALSE_POSITIVE` | `FALSE_POSITIVE` (95) | `REQUIRES_ATTENTION` (`INSUFFICIENT_EVIDENCE`) | **Harmful Rejection** (`FP_EVIDENCE_JUSTIFICATION`) | Bogon traffic with 0 received bytes & 0 TI hits lacked an explicit generalized benign branch for AIS 4.2. Fixed via generalized zero-recv/zero-TI bogon branch in `ModularVerdictValidator`. |
| `13002` | `PH_Rule_MISP_MalwareIP_Inbound` | `TRUE_POSITIVE` | `TRUE_POSITIVE` (95) | `REQUIRES_ATTENTION` (`REJECTED`) | **Harmful Rejection** (`CLAIM_GROUNDING`) | Validator missed threat-intel feed corroboration embedded in primary/TOP event rows. Fixed via same-event & TOP-row threat-intel matching in `ModelClaimExtractor`. |
| `16145` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST` | `FALSE_POSITIVE` | `FALSE_POSITIVE` (95) | `REQUIRES_ATTENTION` (`REJECTED`) | **Harmful Rejection** (`CLAIM_GROUNDING`) | Negated phrase *"No threat intel or malicious intent is indicated"* was misparsed as an affirmative threat-intel claim. Fixed negated threat-intel phrase parser. |
| `16149` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST` | `FALSE_POSITIVE` | `FALSE_POSITIVE` (95) | `REQUIRES_ATTENTION` (`REJECTED`) | **Harmful Rejection** (`CLAIM_GROUNDING`) | Identical negated phrase misparse (*"No threat intel or bypass..."*) + blocked action aggregate check. Fixed in `ModelClaimExtractor`. |
| `15482` | `PH_RULE_ACCELOPS_COLLECTOR_DELAY` | `TRUE_POSITIVE` | `FALSE_POSITIVE` (95) | `REQUIRES_ATTENTION` (`REJECTED`) | **Beneficial Rejection** (`OPERATIONAL_HEALTH_SEMANTICS`) | Correctly caught FN on `OPERATIONAL_MONITORING`. Guard preserved. |
| `5597` | `PH_RULE_HIGH_SEV_SEC_IPS_OUT_DENY` | `FALSE_POSITIVE` | `TRUE_POSITIVE` (95) | `TRUE_POSITIVE` (**Missed!**) | **Missed Rejection** (`NARR-MALICIOUS_REPUTATION` UNSUPPORTED) | Narrative high-risk claim (`UNSUPPORTED` with 0 TI corroboration) failed to gate publication in Cycle 5a. Now blocks definitive publication (`PRE_PUBLICATION_HIGH_RISK_CLAIM_UNSUPPORTED`). |
| `5119` | `PH_RULE_BOGON_TRAFFIC` | `FALSE_POSITIVE` | `TRUE_POSITIVE` (95) | `TRUE_POSITIVE` (**Missed!**) | **Missed Rejection** (`NARR-ENDPOINT_COMPROMISE` UNSUPPORTED) | Unsupported `endpoint_compromise` narrative assertion failed to gate publication. Now blocks definitive publication cleanly. |

---

## 2. Cycle 5a Net Validator Contribution & AIS 4.2 Metrics Wiring

- **Cycle 5a Baseline (`compute_validator_effectiveness`):**
  - `beneficial_corrections`: `1` (`FID 15482`)
  - `harmful_rejections`: `4` (`FIDs 12609, 13002, 16145, 16149`)
  - `harmful_overrides`: `0`
  - `net_accuracy_contribution`: **`-3`**
- **Material vs Non-Material Defects:** Non-material explanation formatting or citation-count mismatches are surfaced as `warning` / `non_material_defects` without blocking grounded verdicts, while unsupported high-risk malware/C2/compromise claims always block definitive publication.
- **Verification:** `test_phase_f_validator_precision_fixes_cycle5a_defects` verifies all 6 targeted behaviors (`12609`, `13002`, `16145`, `16149`, `15482` preserved, and narrative high-risk blocking on `5597`-style unsupported compromise claims).
