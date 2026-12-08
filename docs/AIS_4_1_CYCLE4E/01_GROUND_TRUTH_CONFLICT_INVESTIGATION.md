# 01 — Ground Truth Conflict Investigation (AIS 4.1 Cycle 4e)

## Executive Summary
- **Cohort:** `AIS_4_1_DEV20` (`20` frozen incidents).
- **GT-3 Certified (valid dual agreement preserved):** `10/20` (155, 8531, 6901, 4317, 12440, 5594, 109, 12331, 18988, 8562).
- **Conflicts Investigated Individually:** `10/20` (13445, 11990, 22284, 5530, 6562, 12942, 18092, 10548, 12058, 21614).
- **Backend & Reviewer Verification:** `0` duplicate review records (`20` Round-1 `admin` reviews on 2026-12-02 + `20` Round-2 `analyst_b` reviews on 2026-12-08), `100%` distinct reviewer independence across all 20 incidents, `0` backend verdict normalization defects.
- **UI Defect Root-Caused & Fixed:** `GroundTruthCertificationPanel.tsx` previously initialized `humanVerdict` to `"TRUE_POSITIVE"`, lacked verdict-rationale mismatch checks, and omitted `SOC_Manager` from UI adjudication permission checks. Fixed in commit `564ea115` without altering historical human reviews.
- **Adjudication Integrity:** `0` conflicts auto-resolved by LLM verdicts. All `10` remain `CONFLICT_PENDING_ADJUDICATION` requiring independent 3rd-reviewer / `SOC_Manager` adjudication.

## Per-Incident Conflict Breakdown

| Incident | Rule ID | R1 (`admin`) | R2 (`analyst_b`) | Origin Category | Finding Summary |
|---|---|---|---|---|---|
| `13445` | `PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT` | `FALSE_POSITIVE` | `TRUE_POSITIVE` | `VERDICT_SEMANTIC_OR_CLERICAL_MISMATCH` | Reviewer 2 (analyst_b) notes state blocks reached only 70-100 denied requests and 'no further action is needed', contradicting TRUE_POSITIVE submission. |
| `11990` | `PH_RULE_FGT_Config_Change` | `TRUE_POSITIVE` | `INCONCLUSIVE` | `GENUINE_HUMAN_DISAGREEMENT` | Reviewer 1 (admin) marked TRUE_POSITIVE citing user 'rohitp' disabling FortiGate external resource 'Test'; Reviewer 2 (analyst_b) marked INCONCLUSIVE citing user listed as 'N/A' and unverified identity. |
| `22284` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST` | `FALSE_POSITIVE` | `TRUE_POSITIVE` | `VERDICT_SEMANTIC_OR_CLERICAL_MISMATCH` | Reviewer 2 (analyst_b) notes confirm 'non-malicious background or user activity, and no further action is required', contradicting TRUE_POSITIVE submission. |
| `5530` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` | `FALSE_POSITIVE` | `TRUE_POSITIVE` | `POLICY_VS_SECURITY_INTERPRETATION_DIFFERENCE` | Reviewer 1 (admin) marked FALSE_POSITIVE (blocked non-malicious browsing); Reviewer 2 (analyst_b) wrote 'True Positive - Policy Violation' despite confirming 'No indicators of malware, phishing, command-and-control communication, or system compromise'. |
| `6562` | `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST` | `FALSE_POSITIVE` | `TRUE_POSITIVE` | `VERDICT_SEMANTIC_OR_CLERICAL_MISMATCH` | Reviewer 2 (analyst_b) notes confirm Google target blocked by firewall with 'No malicious activity... no further action is required', contradicting TRUE_POSITIVE. |
| `12942` | `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | `FALSE_POSITIVE` | `TRUE_POSITIVE` | `UI_CLERICAL_MISMATCH` | Reviewer 2 (analyst_b) notes explicitly state 'this alert has been determined to be a False Positive, and the activity is considered expected business traffic', contradicting submitted TRUE_POSITIVE (UI previously pre-selected TRUE_POSITIVE default). |
| `18092` | `PH_RULE_EXCESS_DNS_QUERY` | `FALSE_POSITIVE` | `TRUE_POSITIVE` | `VERDICT_SEMANTIC_OR_CLERICAL_MISMATCH` | Reviewer 2 (analyst_b) notes state user connecting to Google DNS 8.8.8.8 and 'no further action is required', contradicting TRUE_POSITIVE. |
| `10548` | `PH_RULE_LARGE_OUTBOUND_XFER` | `INCONCLUSIVE` | `TRUE_POSITIVE` | `RATIONALE_VERDICT_MISMATCH_AND_INSUFFICIENT_AUTH` | Reviewer 1 (admin) marked INCONCLUSIVE requiring authorization for 57-min VPN SSH session; Reviewer 2 (analyst_b) wrote 'Destination ip found to be clean and it belong T-MOBILE nothing malicious' yet submitted TRUE_POSITIVE. |
| `12058` | `PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY` | `INCONCLUSIVE` | `FALSE_POSITIVE` | `GENUINE_HUMAN_DISAGREEMENT` | Reviewer 1 (admin) marked INCONCLUSIVE requiring transfer purpose verification for 69.9 MB outbound transfer to 13.107.139.11; Reviewer 2 (analyst_b) marked FALSE_POSITIVE solely because IP belongs to Microsoft. |
| `21614` | `PH_RULE_ANOMALY_DECREASING_EPS` | `FALSE_POSITIVE` | `TRUE_POSITIVE` | `POLICY_VS_OPERATIONAL_RECOVERY_INTERPRETATION_DIFFERENCE` | Reviewer 1 (admin) marked FALSE_POSITIVE (expected off-hours volume); Reviewer 2 (analyst_b) wrote 'As this alert is True Positive but as of now the events are comming as expected' (equating rule trigger with TP). |

## UI Adjudication Navigation
- Sign in as an independent 3rd reviewer or `SOC_Manager` (neither `admin` nor `analyst_b`).
- Open `/human-review-queue` -> Cohort `AIS_4_1_DEV20` -> Filter `Conflict` -> Select each of the `10` incident IDs -> Submit final verdict via **Conflict Adjudication**.