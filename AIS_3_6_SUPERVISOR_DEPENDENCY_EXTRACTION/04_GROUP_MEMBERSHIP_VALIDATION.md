# 04 — Group Membership Validation (`NOT_EXECUTED — 0/8 Retrieved`)

- **Validation Status:** **`NOT_EXECUTED`** (`0 / 8` dependencies retrieved; `0` synthetic or inferred memberships created).
- **Pre-Verified XML Expression Context (From Authoritative Imported Rules `Rule (3).xml` & `Rule (8).xml`):**
  - `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT`: `ipProto = 6 AND eventType IN (Group@PH_SYS_EVENT_PermitNetTraffic) AND eventType NOT IN (Group@PH_SYS_EVENT_BiNetflowTraffic) AND srcIpAddr NOT IN (Group@PH_SYS_APP_ACCELOPS,Group@PH_SYS_DEVICE_FSM) AND srcIpAddr IN (Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET)` -> confirms `PH_SYS_APP_ACCELOPS` & `PH_SYS_DEVICE_FSM` & `PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET` are compared against **`srcIpAddr`** (IP/CIDR representation required; substituting device names or app names is invalid).
  - 3 Pilot Web Violation Rules (`PH_RULE_WEB_POL_VIOLATION_*`): `(eventType IN (Group@PH_SYS_EVENT_DenyWebTraffic,Group@PH_SYS_EVENT_WebsiteCategoryViolation) AND webCategory IS NOT NULL) OR (eventType IN (Group@PH_SYS_EVENT_PermitWebTraffic) AND webCategory IN ("Malicious Websites"))` -> confirms exact `eventType` identifiers required.
