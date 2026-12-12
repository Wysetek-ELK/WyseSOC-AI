# AIS 4.2e — Organizational Authorization & Dependency Reconciliation Report

---

## 1. Organizational Authorization Reconciliation (`25` Unresolved Buckets vs `36` Approved Inventory Records)

- **Approved Inventory Records (`ais32_organizational_contexts`):** **`36` `APPROVED` `VERIFIED_INVENTORY`** (`Demo-SOC: 17`, `GDC_NOC: 14`, `Super: 5`), **`0` `EXPLICIT_AUTHORIZATION`**.
- **Strict Non-Conflation Guarantee:** Every reconciled authorization request enforces `inventory_grants_authorization = False`. Internal RFC-1918 IP membership or verified inventory assets never grant authorization for scanning, config changes, external transfers, or unauthorized DNS resolvers.
- **Deduplication Fix Deployed (`manual_action_center_service.py`):** Previously `ManualActionCenterService` only scanned `OrganizationalContextRecord` (`PENDING`/`EXPIRED`), yielding **`0` `ORGANIZATIONAL_AUTHORIZATION` items**. AIS 4.2e scans active frozen cohorts (`AIS_4_1_DEV20`, `AIS_3_0_INDEPENDENT_HOLDOUT_100`, `AIS_3_3_PILOT_COHORT`) via `generate_manual_verification_checklist`, deduplicates buckets by `(tenant, context_type, activity_scope)`, and links cross-cohort affected incidents.
- **Reconciliation Outcome (`POST /api/ais32/manual-actions/reconcile?persist=true`):** Generated **`23` deduplicated `OPEN` `ORGANIZATIONAL_AUTHORIZATION` requests** (`MA-ORG-*`) across `Demo-SOC` and `GDC_NOC` from the `25` raw cohort buckets (`13` H100 + `12` DEV20 compressed into `23` unique scoped keys; **`2` eligible items auto-resolved** during reconciliation).

| Action ID | Priority | Scoped Authorization Request | Affected Incidents | Inventory vs Auth |
|---|---|---|---|---|
| `MA-ORG-3ED9F5AD` | `P0` | `[Demo-SOC] Onboard explicit SECURITY_POLICY authorization (8 incident(s))` | `8` (`11068, 1107, 13021, 14, 141...`) | `inv=17, auth=False` |
| `MA-ORG-98046BEE` | `P0` | `[Demo-SOC] Onboard explicit AUTHORIZED_SCANNER authorization (8 incident(s))` | `8` (`11055, 12333, 13218, 14175, 14205...`) | `inv=17, auth=False` |
| `MA-ORG-F8DBEB08` | `P0` | `[Demo-SOC] Onboard explicit AUTHORIZED_DNS_SERVER authorization (8 incident(s))` | `8` (`11535, 13934, 14093, 14272, 155...`) | `inv=17, auth=False` |
| `MA-ORG-CAAF06DD` | `P0` | `[Demo-SOC] Onboard explicit MAINTENANCE_WINDOW authorization (6 incident(s))` | `6` (`109, 11990, 11992, 14270, 6826...`) | `inv=17, auth=False` |
| `MA-ORG-93342357` | `P0` | `[GDC_NOC] Onboard explicit AUTHORIZED_SCANNER authorization (6 incident(s))` | `6` (`22251, 22259, 22279, 22286, 22287...`) | `inv=14, auth=False` |
| `MA-ORG-D38F85C8` | `P0` | `[Demo-SOC] Onboard explicit CUSTOMER_EXCEPTION authorization (4 incident(s))` | `4` (`109, 14270, 6826, 6834`) | `inv=17, auth=False` |
| `MA-ORG-042357A5` | `P0` | `[GDC_NOC] Onboard explicit AUTHORIZED_DNS_SERVER authorization (4 incident(s))` | `4` (`12609, 4685, 5119, 8714`) | `inv=14, auth=False` |
| `MA-ORG-E94EC13D` | `P0` | `[GDC_NOC] Onboard explicit AUTHORIZED_DATA_TRANSFER authorization (4 incident(s))` | `4` (`12542, 12543, 4871, 4872`) | `inv=14, auth=False` |
| `MA-ORG-9AC7019B` | `P0` | `[GDC_NOC] Onboard explicit APPROVED_EXTERNAL_DESTINATION authorization (4 incident(s))` | `4` (`12542, 12543, 4871, 4872`) | `inv=14, auth=False` |
| `MA-ORG-A1E6E994` | `P0` | `[GDC_NOC] Onboard explicit SECURITY_POLICY authorization (3 incident(s))` | `3` (`13314, 4659, 8777`) | `inv=14, auth=False` |
| `MA-ORG-254B2E5B` | `P0` | `[Demo-SOC] Onboard explicit APPROVED_CONFIG_CHANGE authorization (2 incident(s))` | `2` (`11990, 11992`) | `inv=17, auth=False` |
| `MA-ORG-64C456BF` | `P0` | `[Demo-SOC] Onboard explicit APPROVED_EXTERNAL_DESTINATION authorization (2 incident(s))` | `2` (`12116, 12117`) | `inv=17, auth=False` |
| `MA-ORG-515FB40F` | `P0` | `[Demo-SOC] Onboard explicit AUTHORIZED_DATA_TRANSFER authorization (2 incident(s))` | `2` (`12116, 12117`) | `inv=17, auth=False` |
| `MA-ORG-E1C2FA82` | `P0` | `[Demo-SOC] Onboard explicit AUTHORIZED_SCANNER authorization (2 incident(s))` | `2` (`15818, 15884`) | `inv=17, auth=False` |
| `MA-ORG-850B01D9` | `P0` | `[GDC_NOC] Onboard explicit AUTHORIZED_DNS_SERVER authorization (2 incident(s))` | `2` (`12440, 8562`) | `inv=14, auth=False` |
| `MA-ORG-CC443BB9` | `P0` | `[GDC_NOC] Onboard explicit AUTHORIZED_SCANNER authorization (2 incident(s))` | `2` (`4470, 4660`) | `inv=14, auth=False` |
| `MA-ORG-124E112F` | `P0` | `[GDC_NOC] Onboard explicit AUTHORIZED_SCANNER authorization (2 incident(s))` | `2` (`12942, 8562`) | `inv=14, auth=False` |
| `MA-ORG-BF79BEA0` | `P0` | `[Demo-SOC] Onboard explicit AUTHORIZED_SCANNER authorization (1 incident(s))` | `1` (`12331`) | `inv=17, auth=False` |
| `MA-ORG-80C5B6F4` | `P0` | `[Demo-SOC] Onboard explicit AUTHORIZED_DATA_TRANSFER authorization (1 incident(s))` | `1` (`12058`) | `inv=17, auth=False` |
| `MA-ORG-B71A1039` | `P0` | `[Demo-SOC] Onboard explicit SECURITY_POLICY authorization (1 incident(s))` | `1` (`18988`) | `inv=17, auth=False` |
| `MA-ORG-CB56A314` | `P0` | `[GDC_NOC] Onboard explicit APPROVED_EXTERNAL_DESTINATION authorization (1 incident(s))` | `1` (`10548`) | `inv=14, auth=False` |
| `MA-ORG-A6CC35D0` | `P0` | `[GDC_NOC] Onboard explicit AUTHORIZED_DATA_TRANSFER authorization (1 incident(s))` | `1` (`10548`) | `inv=14, auth=False` |
| `MA-ORG-E4C051D4` | `P0` | `[Demo-SOC] Onboard explicit APPROVED_EXTERNAL_DESTINATION authorization (1 incident(s))` | `1` (`12058`) | `inv=17, auth=False` |

---

## 2. Live FortiSIEM Dependency & Telemetry Recovery (`https://172.26.26.31`)

- **H100 Cohort Dependency Summary (`/api/ais32/cohorts/AIS_3_0_INDEPENDENT_HOLDOUT_100/context-dependency-gaps`):**
  - **`20 / 26` resolved** (`76.92%`), **`6 / 26` unresolved**.
  - FortiSIEM Supervisor latency: **`23–25 ms`** (reachable, authenticated).
- **Live REST Sync Probe (`POST /api/fortisiem/sync-dependencies` targeting the `6` unresolved `Group@` IDs):**
  - `/phoenix/rest/cmdbDeviceInfo/devices`: **`200 OK` (`4` `GLOBAL` lab CMDB hosts: `172.26.26.200`, `172.26.26.31`, `172.26.26.41`, `172.26.26.42`)** — does not supply tenant `Group@PH_SYS_DEVICE_Server` membership for `Demo-SOC` / `GDC_NOC`.
  - **All Group / EventType / Watchlist REST endpoints denied or unsupported (`resolved_count = 0, unresolved_count = 6`):**

| Probed Endpoint | Parameter / Accept | HTTP Status | Bytes |
|---|---|---:|---:|
| `/phoenix/rest/config/Domain` | `application/xml` | `406` | `1114` |
| `/phoenix/rest/config/Domain` | `application/json` | `406` | `1114` |
| `/phoenix/rest/config/domain` | `application/xml` | `406` | `1114` |
| `/phoenix/rest/organization/all` | `application/xml` | `404` | `3925` |
| `/phoenix/rest/organization/all` | `application/json` | `404` | `3925` |
| `/phoenix/rest/cmdbDeviceInfo/devices` | `default` | `200` | `1386` |
| `/phoenix/rest/watchlist/all` | `application/xml` | `406` | `1114` |
| `/phoenix/rest/h5/lists` | `application/json` | `403` | `980` |
| `/phoenix/rest/pub/namedValue` | `application/xml` | `404` | `3925` |
| `/phoenix/rest/namedValue/all` | `application/xml` | `406` | `1114` |
| `/phoenix/rest/config/eventType` | `application/xml` | `404` | `3925` |
| `/phoenix/rest/pub/eventType` | `application/xml` | `404` | `3925` |
| `/phoenix/rest/resource/eventType` | `application/xml` | `404` | `3925` |
| `/phoenix/rest/pub/group` | `application/xml` | `404` | `3925` |
| `/phoenix/rest/group/all` | `application/xml` | `404` | `3925` |
| `/phoenix/rest/pub/rule` | `application/xml` | `406` | `1114` |
| `/phoenix/rest/config/rule` | `application/xml` | `404` | `3925` |

- **Unresolved `6` H100 Dependencies Confirmed Requiring Manual FortiSIEM UI Export:**
  1. `Group@PH_SYS_DEVICE_Server` (`DEVICE_GROUP` — `CMDB > Groups > Device Groups`)
  2. `Group@PH_SYS_EVENT_CodeInjectionExploit` (`EVENT_GROUP` — `Resources > Event Types > Groups`)
  3. `Group@PH_SYS_EVENT_HostLogonFailure` (`EVENT_GROUP`)
  4. `Group@PH_SYS_EVENT_HostLogonSuccess` (`EVENT_GROUP`)
  5. `Group@PH_SYS_EVENT_MultipleHostLogonFailure` (`EVENT_GROUP`)
  6. `Group@PH_SYS_MAL_IP_MISP` (`REFERENCE_LIST` — `Resources / CMDB Groups`)
- **Telemetry Recovery (`POST /api/ais32/evidence-preservation/recover?allow_live_siem_query=true`):**
  - `AIS_4_1_DEV20`: **`20 / 20` `EVIDENCE_PRESENT`** (all raw event snapshots verified & SHA-256 sealed).
  - `AIS_3_0_INDEPENDENT_HOLDOUT_100`: **`100 / 100` `EVIDENCE_PRESENT`** snapshot coverage (`0` newly recoverable raw logs from FortiSIEM; `5` incidents including `#14259`, `#13947`, `#16135`, `#14263`, `#15554` retain `local_db_event_count=0` with `1` preserved incident-summary snapshot).
