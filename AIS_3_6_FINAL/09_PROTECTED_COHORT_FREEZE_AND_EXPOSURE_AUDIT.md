# 09 — Protected Cohort Freeze and Exposure Audit

- **Status:** `PASS` (Integrity & Zero Exposure Verified; Threshold Approval Pending)
- **Cohort:** `AIS_3_3_PILOT_COHORT` (`is_frozen=true`, `cohort_size=40`).
- **Membership SHA-256:** `301a762333b4a2e9d1a34258a1683b91f5f0e565c4aa7b042d5a0fc7e36cb57a` (verified live; resolves previous null offline report).
- **Raw Evidence Hashes:** `40/40` matched, `0` mismatched.
- **Exposure Audit:** `0` benchmark executions, `0` `LearningRecord`, `0` `ActualLLMPromptCapture`, `0` exposure-flagged items (`16` `VERIFIED_NO_DETECTED_EXPOSURE`, `24` `HISTORICAL_LABEL_EXISTS_BUT_MASKED`).
- **Thresholds Status:** `PROPOSED_PENDING_OWNER_APPROVAL` (`persisted_in_db=false`). Note: Codebase `AIS33_PREREGISTERED_THRESHOLDS` specifies `>=90%` selective accuracy, `>=70%` coverage, `>=80%` TP/FP recall, while AIS 3.5/3.6 proposal specifies `>=85%` accuracy, `>=60%` coverage, `>=95%` TP recall, `0` FN on TP — owner must reconcile and approve before pilot execution.
