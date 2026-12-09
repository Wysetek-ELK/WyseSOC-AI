# 04 — Final Verdict Error, Unsupported Claim & Abstention Analysis

## Summary of Issues Identified After Full 20/20 GT-3 Reconciliation
1. **Incident `11990` (`PH_RULE_FGT_Config_Change`) — Incorrect Definitive `TRUE_POSITIVE` in `C4D` & `C4E` (FIXED in `C4F`):**
   - **Taxonomy:** `Deterministic validation` + `Prompt ambiguity or bias` + `Verdict semantics`.
   - **Root Cause:** Raw logs show `user="rohitp"`, `ui="GUI(172.26.27.51)"`, `level="information"`, `cfgpath="system.external-resource"`, `cfgobj="Test"`, `cfgattr="status[enable->disable]"`. Cycle 4d had promoted `external-resource` + `enable->disable` into `has_affirmative_tampering=True` before `11990` was GT-3 certified, causing both LLM and Validator to emit `TRUE_POSITIVE` despite `authorization_status="UNKNOWN"` and `missing_decisive_evidence=["APPROVED_CONFIG_CHANGE", "MAINTENANCE_WINDOW"]`. Blind 3rd-reviewer adjudication by `analyst_c` certified `11990` as `FALSE_POSITIVE` (administrative GUI config edit, not an attack).
   - **Cycle 4f Generalized Resolution:** Under `AIS41-C4F-CANDIDATE`, removed the `external-resource` auto-tampering heuristic in `ModularVerdictValidator` and calibrated `UniversalPromptEngine` (`CONFIGURATION_MONITORING`) so only core enforcement disablement (`firewall.policy`, `system.admin`, `antivirus`, `ips`, `log.`) or rogue actors trigger `TRUE_POSITIVE` without change approval; unverified administrative object edits fail closed to `REQUIRES_ATTENTION` (`0` incorrect definitive verdicts in `C4F`).
2. **Incidents `22284`, `5530`, `6562` (`WEB_FILTER_POLICY`) — False `NARR-BLOCKED-FALLACY` (`unsupported_claim_total=3` in `C4D`/`C4E`, FIXED in `C4F`):**
   - **Taxonomy:** `Deterministic validation` / `Operational governance` (`IndependentClaimVerifier`).
   - **Root Cause:** `verdict_governance_engine.py` regex `r"(?:blocked|denied).*?(?:...|no\s+threat)"` matched across sentences into `"No threat intel matches"`, falsely marking 3 valid `WEB_FILTER_POLICY` FPs as `CONTRADICTED`.
   - **Cycle 4f Generalized Resolution:** Restricted `NARR-BLOCKED-FALLACY` to same-sentence fallacy assertions and excluded factual `"no threat intel"` / `"no threat matches"` statements (`unsupported_claim_total`: `3 -> 0`).
3. **Incident `12331` (`PH_RULE_HEAVY_TCP_PORT_SCAN`) — Justified Abstention & Grounding Ratio (`0.5` in `C4E`/`C4F`):**
   - **Taxonomy:** `Organizational context` (abstention) + `Validator behavior` (claim extraction format).
   - **Root Cause & Verification:** Source `172.27.29.50` scanned `25` restricted ports (`timeout`, `0` received bytes) with no `AUTHORIZED_SCANNER` record in `ais32_organizational_contexts` -> abstention (`REQUIRES_ATTENTION`) is strictly justified. `ModelClaimExtractor.compare_evidence_values()` was enhanced for numeric+unit strings (`"0 bytes" == "0"`); the remaining `0.5` on `12331` occurred because Claim 1 cited `EV-12331-SCAN_SUMMARY-scan_tcp_behavior_summary` with `asserted_value="25 distinct ports"` against a multi-metric summary string rather than `FACT-DIST-DEST-PORT-COUNT`. Zero unsupported claims were flagged by `VerdictGovernanceEngine`.
4. **Incident `155` (`PH_RULE_UNAUTH_DNS_QUERY`) — Justified Abstention:**
   - **Taxonomy:** `Organizational context` + `Evidence sufficiency`.
   - **Finding:** Queries to `33` disparate external DNS IPs with no `AUTHORIZED_DNS_SERVER` record in `ais32_organizational_contexts`. Assuming external DNS authorization without verified organizational records is prohibited; `REQUIRES_ATTENTION` is preserved.
5. **Incidents `10548` & `12058` (`DATA_TRANSFER`) — Justified Abstentions:**
   - **Taxonomy:** `Organizational context`.
   - **Finding:** Large outbound transfers (`5.64 GB` / `69.9 MB`) lack `AUTHORIZED_DATA_TRANSFER` / `APPROVED_EXTERNAL_DESTINATION` records. Preserved `REQUIRES_ATTENTION` without guessing benignity from IP ownership.
6. **Incident `109` (`PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY`) — Layer Separation:**
   - **Finding:** `ModularVerdictValidator` accepted `FALSE_POSITIVE` (`FortiGate-ipsec-tunnel-up` + `Group@PH_COUNTRY_GROUP_...` `VERIFIED_EMPTY`), while `VerdictGovernanceEngine` escalated to `ANALYST_REVIEW` (`AUTHORIZATION_MATERIALLY_UNRESOLVED`) because `AUTHENTICATION_SECURITY` is in `_MANDATORY_AUTH_ARCHETYPES` without verified user travel context.
