# AIS 4.1 Cycle 4 — Human Input & External Dependencies Required

**Status:** Dependent full-cohort benchmarks (`Mode A`, `Mode B`, `3x Mode B repeatability`) are **PAUSED** per AIS 4.1 Cycle 4 Section 4 until the three blocker classes below are supplied/approved by human operators.

---

## 1. Missing FortiSIEM `Group@` Dependencies (`17 / 20` Unresolved)

Live `POST /api/fortisiem/sync-dependencies` against `https://172.26.26.31` succeeded (`19-28ms`) and resolved **`3/20`** dependencies from FortiSIEM CMDB (`Group@PH_SYS_DEVICE_FIREWALL`, `Group@PH_SYS_DEVICE_FSM`, `Group@PH_SYS_APP_ACCELOPS`, 3 IPs each). The remaining **`17`** groups could not be extracted via REST (`406` on `/phoenix/rest/config/Domain`, `403` on `/phoenix/rest/h5/lists`, `404` on `/phoenix/rest/pub/namedValue`, `/phoenix/rest/config/eventType`, `/phoenix/rest/pub/group`).

Export real members from the FortiSIEM Supervisor UI and import via `POST /api/rules/dependencies/import-batch` (supports JSON, CSV, and FortiSIEM XML `Group`/`NamedValue`/`EventGroup`/`DeviceGroup`/`NetworkGroup`/`ApplicationGroup`):

| Dependency Identifier | Type | FortiSIEM UI Export Path | Expected Member Format |
| :--- | :--- | :--- | :--- |
| `Group@PH_COUNTRY_GROUP_MYHOME` | `REFERENCE_LIST` | Admin > Settings > System > Named Values / Network & Application Groups | IPs/CIDRs/ranges, country names/codes, or FortiSIEM Group XML |
| `Group@PH_SYS_APP_DNS_SERVER` | `REFERENCE_LIST` | Admin > Settings > System > Named Values / Network & Application Groups | IPs/CIDRs/ranges, country names/codes, or FortiSIEM Group XML |
| `Group@PH_SYS_DEVICE_ROUTER_SWITCH` | `DEVICE_GROUP` | CMDB > Groups > Device Groups (export device IP/hostname members) | Device IPs/CIDRs or CMDB XML export |
| `Group@PH_SYS_EVENT_BiNetflowTraffic` | `EVENT_GROUP` | Resources > Event Types > Groups (or Admin > General Settings > Event Groups) | EventType identifiers (CSV/XML/JSON list of exact FortiSIEM eventType values) |
| `Group@PH_SYS_EVENT_ConfigChange` | `EVENT_GROUP` | Resources > Event Types > Groups (or Admin > General Settings > Event Groups) | EventType identifiers (CSV/XML/JSON list of exact FortiSIEM eventType values) |
| `Group@PH_SYS_EVENT_DenyNetTraffic` | `EVENT_GROUP` | Resources > Event Types > Groups (or Admin > General Settings > Event Groups) | EventType identifiers (CSV/XML/JSON list of exact FortiSIEM eventType values) |
| `Group@PH_SYS_EVENT_DenyWebTraffic` | `EVENT_GROUP` | Resources > Event Types > Groups (or Admin > General Settings > Event Groups) | EventType identifiers (CSV/XML/JSON list of exact FortiSIEM eventType values) |
| `Group@PH_SYS_EVENT_NetflowTraffic` | `EVENT_GROUP` | Resources > Event Types > Groups (or Admin > General Settings > Event Groups) | EventType identifiers (CSV/XML/JSON list of exact FortiSIEM eventType values) |
| `Group@PH_SYS_EVENT_PermitNetTraffic` | `EVENT_GROUP` | Resources > Event Types > Groups (or Admin > General Settings > Event Groups) | EventType identifiers (CSV/XML/JSON list of exact FortiSIEM eventType values) |
| `Group@PH_SYS_EVENT_PermitWebTraffic` | `EVENT_GROUP` | Resources > Event Types > Groups (or Admin > General Settings > Event Groups) | EventType identifiers (CSV/XML/JSON list of exact FortiSIEM eventType values) |
| `Group@PH_SYS_EVENT_VPNLogoff` | `EVENT_GROUP` | Resources > Event Types > Groups (or Admin > General Settings > Event Groups) | EventType identifiers (CSV/XML/JSON list of exact FortiSIEM eventType values) |
| `Group@PH_SYS_EVENT_VPNLogonSuccess` | `EVENT_GROUP` | Resources > Event Types > Groups (or Admin > General Settings > Event Groups) | EventType identifiers (CSV/XML/JSON list of exact FortiSIEM eventType values) |
| `Group@PH_SYS_EVENT_WebsiteCategoryViolation` | `EVENT_GROUP` | Resources > Event Types > Groups (or Admin > General Settings > Event Groups) | EventType identifiers (CSV/XML/JSON list of exact FortiSIEM eventType values) |
| `Group@PH_SYS_NETWORK_BOGON_NET` | `REFERENCE_LIST` | Admin > Settings > System > Named Values / Network & Application Groups | IPs/CIDRs/ranges, country names/codes, or FortiSIEM Group XML |
| `Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET` | `REFERENCE_LIST` | Admin > Settings > System > Named Values / Network & Application Groups | IPs/CIDRs/ranges, country names/codes, or FortiSIEM Group XML |
| `Group@PH_SYS_NETWORK_GUEST` | `REFERENCE_LIST` | Admin > Settings > System > Named Values / Network & Application Groups | IPs/CIDRs/ranges, country names/codes, or FortiSIEM Group XML |
| `Group@PH_SYS_NETWORK_PUBLIC_DNS` | `REFERENCE_LIST` | Admin > Settings > System > Named Values / Network & Application Groups | IPs/CIDRs/ranges, country names/codes, or FortiSIEM Group XML |

---

## 2. Verified Organizational Context (`0` Approved Records in DB)

Submit and approve verified records for customers **`Demo-SOC`** and **`GDC_NOC`** using `POST /api/ais32/org-context` + `POST /api/ais32/org-context/{record_id}/decision` (or `POST /api/ais32/org-context/import`). Only `approval_status == "APPROVED"` records are ever used by verdict generation:

1. **`AUTHORIZED_DNS_SERVER`**: Approved recursive/authoritative DNS IPs (needed for `155`, `18092`, `12440`).
2. **`INTERNAL_IP_RANGE` & `NETWORK_ZONE`**: Authoritative RFC1918/LAN/DMZ/Guest CIDRs for `Demo-SOC` and `GDC_NOC` (needed for `13445`, `18988`, `8531`, `8562`, `12331`, `12942`).
3. **`AUTHORIZED_SCANNER`**: Authorized vulnerability scanner IPs/ports (needed for `8562`, `12331`, `12942`).
4. **`APPROVED_CONFIG_CHANGE` / `MAINTENANCE_WINDOW`**: Verified ITSM change ticket / window if FortiGate change (`11990`) or VPN event (`109`) was planned.
5. **`APPROVED_EXTERNAL_DESTINATION` / `AUTHORIZED_DATA_TRANSFER`**: Authorized backup/partner external endpoints for `10548` and `12058`.
6. **`CUSTOMER_EXCEPTION` / `SECURITY_POLICY`**: Tenant-specific security policy exceptions.

---

## 3. Human Blind GT-3 Reconciliation (`8531, 12331, 10548, 12058, 11990`)

Navigate to **`http://172.26.41.240/human-review-queue`** -> select cohort **`AIS_4_1_DEV20`** and submit independent blind GT-3 certifications (AI verdicts and prior labels remain sealed in backend):

- **`8531`** (`Demo-SOC` — `PH_RULE_BOGON_TRAFFIC`, `1` raw event, `5` unresolved deps, current tier: `GT2_SINGLE_REVIEW`)
- **`12331`** (`PH_RULE_HEAVY_TCP_HOST_SCAN`, `4` unresolved deps, current tier: `GT2_SINGLE_REVIEW`)
- **`11990`** (`PH_RULE_FGT_Config_Change`, `4` raw events, `1` unresolved dep, current tier: `GT2_SINGLE_REVIEW`)
- **`10548`** (`PH_RULE_LARGE_OUTBOUND_XFER`, `4` raw events, `4` unresolved deps, current tier: `GT2_SINGLE_REVIEW`)
- **`12058`** (`PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY`, `5` raw events, `5` unresolved deps, current tier: `GT2_SINGLE_REVIEW`)
