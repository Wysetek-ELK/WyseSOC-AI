# AIS 4.1 Cycle 3 — Human & Infrastructure Input Required

Cycle 3 engineering objectives passed (`0%` validator rejections, `100%` selective accuracy, `100%` 3-run repeatability, verified `5594` TP intelligence, verified token accounting), **except** external data/governance prerequisites that cannot be fabricated by AI:

## 1. FortiSIEM `Group@` Dependency Resolution (`0 / 20` Resolved)

Server 1 lacks Supervisor (`172.26.26.31`) connectivity (`fortisiem_supervisor_available=false`). Supply verified FortiSIEM group membership exports or enable read-only Supervisor extraction for:

| Dependency Identifier | Type | DEV20 Incidents Blocked | Current Status |
|---|---|---:|---|
| `Group@PH_COUNTRY_GROUP_MYHOME` | REFERENCE_LIST | 109, 12058 | UNRESOLVED (0 members) |
| `Group@PH_SYS_APP_ACCELOPS` | REFERENCE_LIST | 12331, 12942, 155, 18092, 4317, 8562 | UNRESOLVED (0 members) |
| `Group@PH_SYS_APP_DNS_SERVER` | REFERENCE_LIST | 155, 18092 | UNRESOLVED (0 members) |
| `Group@PH_SYS_DEVICE_FIREWALL` | DEVICE_GROUP | 10548, 12058, 13445, 18092, 8531 | UNRESOLVED (0 members) |
| `Group@PH_SYS_DEVICE_FSM` | DEVICE_GROUP | 12331, 12942, 155, 18092, 4317, 8562 | UNRESOLVED (0 members) |
| `Group@PH_SYS_DEVICE_ROUTER_SWITCH` | DEVICE_GROUP | 18092 | UNRESOLVED (0 members) |
| `Group@PH_SYS_EVENT_BiNetflowTraffic` | EVENT_GROUP | 10548, 12058, 12331, 12440, 12942, 155, 18092, 5594, 8531, 8562 | UNRESOLVED (0 members) |
| `Group@PH_SYS_EVENT_ConfigChange` | EVENT_GROUP | 11990 | UNRESOLVED (0 members) |
| `Group@PH_SYS_EVENT_DenyNetTraffic` | EVENT_GROUP | 13445, 155, 18092, 18988 | UNRESOLVED (0 members) |
| `Group@PH_SYS_EVENT_DenyWebTraffic` | EVENT_GROUP | 22284, 5530, 6562 | UNRESOLVED (0 members) |
| `Group@PH_SYS_EVENT_NetflowTraffic` | EVENT_GROUP | 10548, 12058, 12331, 12440, 155, 18092, 5594, 8531, 8562 | UNRESOLVED (0 members) |
| `Group@PH_SYS_EVENT_PermitNetTraffic` | EVENT_GROUP | 10548, 12058, 12331, 12440, 12942, 155, 18092, 5594, 8531, 8562 | UNRESOLVED (0 members) |
| `Group@PH_SYS_EVENT_PermitWebTraffic` | EVENT_GROUP | 22284, 5530, 6562 | UNRESOLVED (0 members) |
| `Group@PH_SYS_EVENT_VPNLogoff` | EVENT_GROUP | 109 | UNRESOLVED (0 members) |
| `Group@PH_SYS_EVENT_VPNLogonSuccess` | EVENT_GROUP | 109 | UNRESOLVED (0 members) |
| `Group@PH_SYS_EVENT_WebsiteCategoryViolation` | EVENT_GROUP | 22284, 5530, 6562 | UNRESOLVED (0 members) |
| `Group@PH_SYS_NETWORK_BOGON_NET` | REFERENCE_LIST | 8531 | UNRESOLVED (0 members) |
| `Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET` | REFERENCE_LIST | 10548, 12058, 12331, 12942, 13445, 155, 18092, 18988, 5594, 8531, 8562 | UNRESOLVED (0 members) |
| `Group@PH_SYS_NETWORK_GUEST` | REFERENCE_LIST | 5594 | UNRESOLVED (0 members) |
| `Group@PH_SYS_NETWORK_PUBLIC_DNS` | REFERENCE_LIST | 155 | UNRESOLVED (0 members) |

## 2. Verified Organizational Context Records (`0` Approved Records)

Customers in `AIS_4_1_DEV20`: `Demo-SOC`, `GDC_NOC`. Please upload/approve verified records in Agent Intelligence Studio (`/agent-intelligence-studio`):
- Authorized change tickets / maintenance windows (blocks `11990` `PH_RULE_FGT_Config_Change`)
- Approved vulnerability scanners / pentest sources (blocks `8562`, `12942`, `12331`)
- Authorized internal DNS resolvers & egress/NAT exceptions (blocks `155`, `18092`, `8531`)
- Approved bulk data transfer / backup destinations (blocks `12440`, `10548`, `12058`)

## 3. Ground-Truth Owner Reconciliation & Dual-Blind GT-3 (`0 / 20` GT-3)

All 20 DEV20 labels remain `GT2_SINGLE_REVIEW` (`0` independent `GT-3` certifications). Please review and reconcile:
- `11990` (`PH_RULE_FGT_Config_Change`): currently `TRUE_POSITIVE` in GT2 without ITSM tampering/ticket evidence.
- `8531` (`PH_RULE_BOGON_TRAFFIC`), `12331` (`PH_RULE_HEAVY_TCP_PORT_SCAN`), `10548` (`PH_RULE_LARGE_OUTBOUND_XFER`, `INCONCLUSIVE`), `12058` (`PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY`, `INCONCLUSIVE`).
- Approve pre-registered AIS 3.3 pilot acceptance thresholds in Studio (`PROPOSED_PENDING_OWNER_APPROVAL`).
