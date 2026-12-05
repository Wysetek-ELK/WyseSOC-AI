# Production Readiness & AIS 3.3 Holdout Gate Decision

- **Decision:** **`HOLD_OUT_BLOCKED_PENDING_CERTIFICATION`**
- **Verified Engineering Readiness (`PASS`):**
  - `20/20` DEV20 FortiSIEM dependencies authoritatively resolved & verified (`0` unresolved, `0` CMDB inferred, Section 4A/4B/4C defects closed).
  - `100%` live execution & first-attempt JSON validity (`20/20`), `0` overflows (`max_prompt_tokens = 7394 / 8192`), `100%` remote `/tokenize` parity.
  - `100%` repeatability across `5 incidents × 3 runs`.
  - `50/50` automated backend AIS & Cycle 4b regression tests passed.
- **Blocking Criteria for `AIS_3_3_INDEPENDENT_HOLDOUT` (`OPEN — Human / Governance Required`):**
  1. **Blind GT-3 Certification:** `0/20` DEV20 certified (`4` discrepancies open); `0/40` `AIS_3_3_PILOT_COHORT` certified.
  2. **Organizational Context Sign-Off:** `0/27` approved (`27 PENDING` in Studio UI); missing approved `AUTHORIZED_DNS_SERVER`, `AUTHORIZED_SCANNER`, `APPROVED_CONFIG_CHANGE`, and `APPROVED_EXTERNAL_DESTINATION` records keep authorization checks `UNKNOWN`.
  3. **Rule Contracts & Threshold Approvals:** `0/4` pilot rule contracts approved; preregistered acceptance thresholds status = `PROPOSED_PENDING_OWNER_APPROVAL`.
  4. **Selective Calibration Targets (vs Preregistered Thresholds):** Current DEV20 Validated App coverage (`38.89%` vs `>=70%` target), selective accuracy (`85.71%` vs `>=90%` target), TP recall (`33.33%` vs `>=80%`), and FP recall (`33.33%` vs `>=80%`) reflect missing org context & upstream `100`-event pagination caps, plus `1` DNS FP risk (`155`) caught by Mode C Governance (`REPLACE -> ANALYST_REVIEW`).
