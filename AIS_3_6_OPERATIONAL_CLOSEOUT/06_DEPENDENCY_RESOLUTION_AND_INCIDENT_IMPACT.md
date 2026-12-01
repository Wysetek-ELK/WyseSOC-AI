# 06 — Dependency Resolution Status & Incident-Weighted Impact Analysis

## Executive Finding (80/20 Pareto Discovery)

- **Total dependencies registered:** `244` (`215` unresolved input deps + `29` output-only watchlists + `0` resolved).
- **189 of the 215 unresolved input dependencies** currently affect **`0` database incidents**.
- Only **`26` unresolved input dependencies** affect any database incidents at all.
- **Resolving just the 8 Pilot Dependencies unlocks `6` correlation rules covering `13,059 / 13,347` (`97.84%`) database incidents and `40 / 40` (`100%`) of `AIS_3_3_PILOT_COHORT`.**

## Complete Ranked Impact Table (`26` Nonzero-Incident Dependencies)

| Rank | Dependency Identifier | Type | Referencing Rules | Affected Incidents | Pilot Cohort? | Dev-6 Cohort? |
|---:|---|---|---:|---:|:---:|:---:|
| 1 | `Group@PH_SYS_EVENT_DenyWebTraffic` | `EVENT_GROUP` | 15 | 12920 | YES | YES |
| 2 | `Group@PH_SYS_EVENT_PermitWebTraffic` | `EVENT_GROUP` | 25 | 12920 | YES | YES |
| 3 | `Group@PH_SYS_EVENT_WebsiteCategoryViolation` | `EVENT_GROUP` | 3 | 12920 | YES | YES |
| 4 | `Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET` | `REFERENCE_LIST` | 192 | 297 | YES | YES |
| 5 | `Group@PH_SYS_EVENT_BiNetflowTraffic` | `EVENT_GROUP` | 113 | 246 | YES | YES |
| 6 | `Group@PH_SYS_EVENT_PermitNetTraffic` | `EVENT_GROUP` | 109 | 246 | YES | YES |
| 7 | `Group@PH_SYS_APP_ACCELOPS` | `REFERENCE_LIST` | 19 | 176 | YES | YES |
| 8 | `Group@PH_SYS_DEVICE_FSM` | `DEVICE_GROUP` | 19 | 176 | YES | YES |
| 9 | `Group@PH_SYS_EVENT_NetflowTraffic` | `EVENT_GROUP` | 106 | 114 | No | YES |
| 10 | `Group@PH_SYS_DEVICE_FIREWALL` | `DEVICE_GROUP` | 27 | 105 | No | YES |
| 11 | `Group@PH_SYS_EVENT_DenyNetTraffic` | `EVENT_GROUP` | 55 | 88 | No | YES |
| 12 | `Group@PH_SYS_EVENT_ConfigChange` | `EVENT_GROUP` | 1 | 70 | No | No |
| 13 | `Group@PH_COUNTRY_GROUP_MYHOME` | `REFERENCE_LIST` | 5 | 24 | No | No |
| 14 | `Group@PH_SYS_APP_DNS_SERVER` | `REFERENCE_LIST` | 5 | 23 | No | YES |
| 15 | `Group@PH_SYS_DEVICE_ROUTER_SWITCH` | `DEVICE_GROUP` | 5 | 18 | No | YES |
| 16 | `Group@PH_SYS_NETWORK_GUEST` | `REFERENCE_LIST` | 1 | 12 | No | No |
| 17 | `Group@PH_SYS_EVENT_VPNLogoff` | `EVENT_GROUP` | 1 | 6 | No | No |
| 18 | `Group@PH_SYS_EVENT_VPNLogonSuccess` | `EVENT_GROUP` | 5 | 6 | No | No |
| 19 | `Group@PH_SYS_NETWORK_PUBLIC_DNS` | `REFERENCE_LIST` | 2 | 5 | No | No |
| 20 | `Group@PH_SYS_NETWORK_BOGON_NET` | `REFERENCE_LIST` | 1 | 4 | No | No |
| 21 | `Group@PH_SYS_MAL_IP_MISP` | `REFERENCE_LIST` | 2 | 3 | No | No |
| 22 | `Group@PH_SYS_DEVICE_Server` | `DEVICE_GROUP` | 32 | 1 | No | No |
| 23 | `Group@PH_SYS_EVENT_CodeInjectionExploit` | `EVENT_GROUP` | 1 | 1 | No | No |
| 24 | `Group@PH_SYS_EVENT_HostLogonFailure` | `EVENT_GROUP` | 11 | 1 | No | No |
| 25 | `Group@PH_SYS_EVENT_HostLogonSuccess` | `EVENT_GROUP` | 10 | 1 | No | No |
| 26 | `Group@PH_SYS_EVENT_MultipleHostLogonFailure` | `EVENT_GROUP` | 4 | 1 | No | No |

## Fail-Closed Verification

Because `0` memberships are currently resolved, Verdictum AI keeps all `510` dependency-required rules fail-closed (`DEPENDENCY_REQUIRED` / `BLOCKED_MISSING_DEPENDENCY`) and enforces Mode C downgrade to `ANALYST_REVIEW` / `NOT_ISSUED` (verified live on incident `106` in `AIS36-DEV-20261201073348Z`).
