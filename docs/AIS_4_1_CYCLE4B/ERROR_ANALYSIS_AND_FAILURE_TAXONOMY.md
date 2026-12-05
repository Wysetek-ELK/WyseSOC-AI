# Error Analysis & Failure Taxonomy Report (DEV20 Cycle 4b)

## 1. Taxonomy Breakdown Across Stage D Final (`20/20`)

| Outcome Category | Incidents | Root Cause & Governance Behavior |
|---|---|---|
| **Correct True Positive (Validated)** | `5594` (1/3 GT2 TPs) | Permitted outbound FTP cleartext (`port 21`, 84B/44B bidirectional exchange). Raw `TP` -> Validated `TP`; Mode C replaced to `ANALYST_REVIEW` pending `AUTHORIZATION_MATERIALLY_UNRESOLVED`. |
| **Correct False Positive (Validated)** | `4317`, `6901`, `5530`, `6562`, `22284` (5/15 GT2 FPs) | Informational collector delay (`4317`, `6901`) and blocked consumer web categories (`5530`, `6562`, `22284`). Raw `FP` -> Validated `FP` (`5/5`); Mode C replaced pending `HISTORICAL_RULE_VERSION_UNVERIFIED` / org authorization. |
| **False Positive Escalation Error** | `155` (1/15 GT2 FPs) | Outbound UDP/53 DNS to 33 public resolvers; raw LLM predicted `TRUE_POSITIVE` and grounded via Stage D `FACT-DIST-DEST-IP-TOP`. Mode C Governance caught & replaced (`HISTORICAL_RULE_VERSION_UNVERIFIED`) preventing escalation. |
| **Honest Uncertainty on Incomplete Trigger Population** | `18988` (GT2 TP), `8562` (FP), `12942` (FP) | Upstream `pub/incident/triggeringEvents` 100-event cap vs rule thresholds (`>=500`, `>=200`, `>=100`). Model & governance appropriately abstained (`REQUIRES_ATTENTION` / `ANALYST_REVIEW`). |
| **Honest Uncertainty Pending Approved Org Context** | `8531` (FP), `11990` (TP), `109` (FP), `12331` (FP), `10548` (INCONC), `12058` (INCONC) | Zero approved org context records (`0/27`) prevented confirming DNS/scanner/change-ticket authorization (`109` also showed lingering uncertainty on `PH_COUNTRY_GROUP_MYHOME` despite `AUTHORITATIVE VERIFIED_EMPTY`). Validator rejected `12331` (`UNSUPPORTED_PREDICATE`), `10548` (`EVIDENCE_VALUE_MISMATCH`), `12058` (`EVIDENCE_REFERENCE_NOT_FOUND`). |
| **Unsupported Rule Boundaries (Hold)** | `12440`, `13445`, `18092`, `21614` (4/20) | Statistical baseline (`STAT_AVG`/`STAT_STDDEV`) and cross-subpattern join rules cleanly held (`HOLD -> NOT_ISSUED`, even when raw `21614` guessed `FALSE_POSITIVE`). |
