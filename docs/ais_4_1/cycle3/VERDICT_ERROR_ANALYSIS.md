# AIS 4.1 Cycle 3 — Verdict & Error Analysis (DEV20)

## 1. Resolution of Cycle 2 Validator Defects (Phase B)

| Incident | Cycle 2 Raw / Validated | Cycle 2 Defect | Cycle 3 Offline Replay | Cycle 3 Live Mode B (Runs 1–3) |
|---|---|---|---|---|
| `13445` | `FALSE_POSITIVE` -> `REQUIRES_ATTENTION` | Model put `FACT-DIST-TRAFFIC-SCOPE` in `field`; `FP_CRITERIA_UNSATISFIED` | **Resolved & Validated** `FALSE_POSITIVE` (`gr=1.0`, audit trail logged) | `REQUIRES_ATTENTION` (honest abstention on unresolved `Group@` dependencies) |
| `5530` | `FALSE_POSITIVE` -> `REQUIRES_ATTENTION` | Model wrote `Advertising:25, Shopping:3, etc.` | Retained **REJECTED** (strict `etc.` invariant preserved) | **Resolved on Attempt 1** -> `FALSE_POSITIVE (VALIDATED, gr=1.0)` across 3/3 runs |
| `21614` | `FALSE_POSITIVE` -> `REQUIRES_ATTENTION` | `telemetry.event_severity` dropped; model cited `security_event_type` | Retained **REJECTED** (no silent evidence redirection) | **Resolved on Attempt 1** -> `FALSE_POSITIVE (VALIDATED, gr=1.0)` across 3/3 runs |

## 2. True-Positive Intelligence & Honesty Gains (Phase C)

- **`5594` (`PH_RULE_CLEARTEXT_PWD_OUTBOUND`)**: Fixed compaction preservation of `network.destination_port=21`, `security.action=client-rst`, bytes (`340` sent / `594` recv), and clear `AUTHENTICATION_SECURITY` guidance. Achieved **`TRUE_POSITIVE (VALIDATED, gr=1.0)`** in Pilot 1 AND all 3/3 live benchmark runs.
- **`18988` (`PH_RULE_EXCESS_DENY_EXT_COUNTRY`)**: Achieved `TRUE_POSITIVE (VALIDATED, gr=1.0)` in Pilot 1 (`commit 0216177`), and shifted to conservative `REQUIRES_ATTENTION` (`gr=1.0`) in all 3/3 frozen runs (`commit 945888f`) when `verified_organizational_context` was empty. Root cause is missing ISP/scanner context and strict threshold neutrality rather than overflow or validator rejection.
- **`11990` (`PH_RULE_FGT_Config_Change`)**: Corrected Cycle 2's unsupported default `TRUE_POSITIVE` bias; properly abstains (`REQUIRES_ATTENTION`, `gr=1.0`) in all 3/3 runs when ITSM change context is absent.
- **`6562` (`PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST`)**: Newly validated `FALSE_POSITIVE (gr=1.0)` in all 3/3 Cycle 3 runs.

## 3. Remaining Unresolved Incidents (11 Abstentions in P1 = Honest Dependency/Context Gaps)

- **DNS (`155`, `18092`)**, **Data Transfer (`8531`, `12440`)**, **Port Scan (`12331`, `8562`, `12942`)**, **VPN Geo (`109`)**, **Config (`11990`)**, **Firewall (`13445`, `18988`)**: Zero binary hallucinations (`0` false positives, `0` false negatives). Unblocking higher yield requires FortiSIEM `Group@` lists and verified organizational context rather than weakening safety guardrails.
- **Inconclusive (`10548`, `12058`)**: `2/2` (`100%`) safely escalated to `REQUIRES_ATTENTION`.
