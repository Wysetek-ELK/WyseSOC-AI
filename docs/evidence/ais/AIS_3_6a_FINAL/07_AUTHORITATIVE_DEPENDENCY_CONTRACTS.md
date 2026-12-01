# 07 — Eight Pending Authoritative Dependency Contracts (Phase G)

All 8 priority `PH_SYS_*` dependencies remain `0/8` resolved (`BLOCKED_EXTERNAL_ACCESS`). Zero member values have been fabricated. See [FORTISIEM_DEPENDENCY_IMPORT_TEMPLATE.json](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/AIS_3_6a_FINAL/FORTISIEM_DEPENDENCY_IMPORT_TEMPLATE.json) and [FORTISIEM_FUTURE_IMPORT_RUNBOOK.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/AIS_3_6a_FINAL/FORTISIEM_FUTURE_IMPORT_RUNBOOK.md).

| # | Identifier | Type | Referencing Pilot Rules | Target Attribute | Required Representation | Tenant Scopes |
|---|---|---|---|---|---|---|
| 1 | `Group@PH_SYS_EVENT_DenyWebTraffic` | `EVENT_GROUP` | 3 Web Violation rules | `eventType` | Exact FortiSIEM `eventType` strings (+ nested child groups if any) | `GLOBAL`, `GDC_NOC`, `Demo-SOC` |
| 2 | `Group@PH_SYS_EVENT_WebsiteCategoryViolation` | `EVENT_GROUP` | 3 Web Violation rules | `eventType` | Exact FortiSIEM `eventType` strings | `GLOBAL`, `GDC_NOC`, `Demo-SOC` |
| 3 | `Group@PH_SYS_EVENT_PermitWebTraffic` | `EVENT_GROUP` | 3 Web Violation rules | `eventType` | Exact FortiSIEM `eventType` strings | `GLOBAL`, `GDC_NOC`, `Demo-SOC` |
| 4 | `Group@PH_SYS_EVENT_PermitNetTraffic` | `EVENT_GROUP` | `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | `eventType` | Exact FortiSIEM `eventType` strings | `GLOBAL`, `GDC_NOC`, `Demo-SOC` |
| 5 | `Group@PH_SYS_EVENT_BiNetflowTraffic` | `EVENT_GROUP` | `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | `eventType` | Exact FortiSIEM `eventType` strings | `GLOBAL`, `GDC_NOC`, `Demo-SOC` |
| 6 | `Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET` | `REFERENCE_LIST` (`NETWORK_GROUP`) | `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | `srcIpAddr` | Exact IPv4/IPv6, strict CIDRs, inclusive ranges, nested `Group@` | `GLOBAL`, `GDC_NOC`, `Demo-SOC` (policy verified on Supervisor) |
| 7 | `Group@PH_SYS_APP_ACCELOPS` | `REFERENCE_LIST` (`APPLICATION_GROUP`) | `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | `srcIpAddr` | IPv4/IPv6, CIDRs, ranges, or nested `Group@` (app display names invalid for `srcIpAddr`) | `GLOBAL`, `GDC_NOC`, `Demo-SOC` |
| 8 | `Group@PH_SYS_DEVICE_FSM` | `DEVICE_GROUP` | `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | `srcIpAddr` | IPv4/IPv6, CIDRs, ranges, or nested `Group@` (device names invalid unless IP-resolved) | `GLOBAL`, `GDC_NOC`, `Demo-SOC` |

Every import requires: `siem_instance_id`, `organization_scope`, `scope_resolution_policy`, `provenance`, `source_revision`, `version_or_snapshot`, `extracted_at`, `effective_from`/`effective_until` (if scoped historically), `membership_checksum`, and explicit `approval_state="APPROVED"`.
