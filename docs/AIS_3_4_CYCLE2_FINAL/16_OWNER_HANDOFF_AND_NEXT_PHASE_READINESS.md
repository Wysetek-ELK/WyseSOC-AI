# 16 — Owner Handoff & AIS 3.5 Next-Phase Readiness Plan

- **Prepared:** `2026-11-30` (Close of AIS 3.4 FAST-TRACK Cycle 2 of 2)
- **Current Operating Mode:** Strict Advisory / Human-in-the-Loop (`automation_eligibility = DISABLED`, `auto_incident_closure_allowed = false`)

---

## 1. Completed Foundation Ready for Owner Review

- Server 1 (`172.26.41.240`, commit `1080e2d3`) + Server 2 (`Qwen/Qwen3-14B-AWQ`, untouched) verified end-to-end with `100%` first-attempt valid Mode A & Mode B/C execution (`6/6`, `0` truncations, `0` overflows, `0` invalid publications).
- `AIS_3_3_PILOT_COHORT` (`40` previously unseen incidents, `membership_sha256: 301a762333b4a2e9d1a34258a1683b91f5f0e565c4aa7b042d5a0fc7e36cb57a`, `0` prior exposure) is frozen and waiting for human certification.

---

## 2. Explicit Owner / SOC Engineering Prerequisites Before AIS 3.5 Pilot Execution

| Priority | Action Needed | Backlog ID | Blocking Effect |
|---:|---|---|---|
| **P0** | Import authoritative FortiSIEM XML rule definitions for the remaining `43/47` rules (especially `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST` & `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` in Pilot). | `VAI-8` | Currently only `4/47` rules have full executable AST (`COMPLETE_AND_EXECUTABLE`). |
| **P0** | Review & explicitly `APPROVE` dynamic rule contracts (`DynamicRuleContractInspector`) in `/agent-intelligence-studio`. | `VAI-15.2` | `0/47` contracts approved (`0/4` pilot rules approved). |
| **P0** | Populate and approve tenant organizational context records (authorized scanners, maintenance windows, approved software/IPs). | `VAI-15.3` | `0` approved records in `ais32_organizational_contexts`. |
| **P0** | Conduct blind dual-reviewer GT-3 labeling (`Human Review Queue`) across all `40` `AIS_3_3_PILOT_COHORT` items and adjudicate any disagreements. | `VAI-22` | `0/40` certified (`GT0_UNREVIEWED = 40`). |
| **P0** | Explicitly review & sign off `AIS33_PREREGISTERED_THRESHOLDS` (`Approve Thresholds` in UI / `/api/ais32/acceptance-thresholds/decision`). | `VAI-31.3` | Persisted decision currently `false` (`PROPOSED_PENDING_OWNER_APPROVAL`). |
| **P1** | Resolve pre-existing frontend ESLint errors (`VAI-19`), install `ruff`/`pip-audit` (`VAI-3`), and address infra hardening (`VAI-4` TLS, `VAI-5` GPU telemetry, `VAI-6` off-host PG backups). | `VAI-3..7`, `VAI-19` | Operational hygiene & production readiness. |

---

## 3. Recommended AIS 3.5 Decision Gate

Once `VAI-8`, `VAI-15.2`, `VAI-15.3`, `VAI-22` (`40/40` GT-3), and threshold sign-off pass, `/api/ais32/overview` will transition `ready_for_final_benchmark` from `false` (`BLOCKED_PENDING_GATES`) to `true`, authorizing live empirical accuracy evaluation on `AIS_3_3_PILOT_COHORT` and subsequent `N >= 240` (`>= 60` TPs) scale holdout qualification (`VAI-23`, `VAI-24`).
