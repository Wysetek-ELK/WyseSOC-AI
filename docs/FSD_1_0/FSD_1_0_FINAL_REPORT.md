# FSD 1.0 — Authoritative FortiSIEM Dependency Discovery, Acquisition, Verification & Export Report

- **Phase:** `FSD 1.0`
- **Target FortiSIEM Supervisor:** `172.26.26.31` (`onpremsupervisor.local`, `FortiSIEM-7.6.1.0753-7.x86_64`)
- **Cohort Scope:** `AIS_4_1_DEV20` (`Demo-SOC`, `GDC_NOC`, `Super`/`GLOBAL`)
- **Execution Origin:** Local Antigravity workstation (`SPIDER\amits`; Server 1 & Server 2 untouched)
- **Final FSD 1.0 Status:** **`PASS`** (`20/20` dependencies authoritatively verified: `17` `VERIFIED_COMPLETE`, `3` `VERIFIED_EMPTY`, `0` unresolved, `0` fabricated entries)

---

## 1. Acquisition Methods Discovery & Execution Summary

| Method | Status | Findings |
|---|---|---|
| **Method A — Native FortiSIEM API** | `INSUFFICIENT` | Identified version `FortiSIEM-7.6.1.0753-7.x86_64` and inspected deployed Jersey classes (`/namedValue/{entity}`, `/cmdb/event/type2group`, `/organization/list`). No live read-only API credentials exist locally, `172.26.26.31:443` uses a self-signed cert (`SHA-256: 403cac...9618`), and Cycle 4a `super/test` probes returned `403`/`404`/`406` on non-CMDB endpoints. |
| **Method B — FortiSIEM GUI (H5)** | `INSUFFICIENT` | Identified exact H5 endpoints (`h5/GroupResource`, `h5/EventTypeResource`, `h5/DeviceResource`, `h5/AppResource`, `h5/MiscResource`). Chrome subagent hit `net::ERR_CERT_AUTHORITY_INVALID`; `run_command` executes in an isolated `exebox` desktop so local OS GUI dialogs are not visible to the user. |
| **Method C — Authorized SSH Read-Only Discovery** | `SUCCEEDED (METADATA + CROSS-CHECK)` | Authenticated cleanly via `ssh fortisiem-server` (`antigravity_ro`, Ed25519 key). Identified FortiSIEM `7.6.1.0753-7`, REST/H5 class metadata, and `/opt/phoenix/data-definition/` CSVs (`EventTypeGroupFinal.csv`, `eventType/*.csv`, `NetworkDefn.csv`, `AppMapping.csv`, `GeoCountryGroup.csv`) for secondary verification. |
| **Method D — Read-Only PostgreSQL (`phoenixdb`)** | `SUCCEEDED (PRIMARY AUTHORITATIVE)` | Authorized by user after Methods A/B/C could not retrieve live tenant-scoped memberships. Queried `phoenixdb` via local UNIX socket inside `BEGIN TRANSACTION READ ONLY; SET LOCAL statement_timeout = '15000';` (`ph_group_version = 1025`). Acquired `20/20` authoritative dependency memberships. |

---

## 2. Authoritative Verification Summary (20/20)

| # | Dependency Identifier | Type | Status | Source Rows | Exported Members / Effective Scope | Cross-Check Result |
|---:|---|---|---|---:|---:|---|
| 1 | `Group@PH_SYS_EVENT_BiNetflowTraffic` | `EVENT_GROUP` | `VERIFIED_COMPLETE` | 12 | 12 `eventType`s | `12 == 12` (`eventType/*.csv`) |
| 2 | `Group@PH_SYS_EVENT_ConfigChange` | `EVENT_GROUP` | `VERIFIED_COMPLETE` | 20,359 | 20,359 `eventType`s (18,988 direct + 1,371 across 18 child groups) | `20,359 == 20,359` (`eventType/*.csv`) |
| 3 | `Group@PH_SYS_EVENT_DenyNetTraffic` | `EVENT_GROUP` | `VERIFIED_COMPLETE` | 393 | 393 `eventType`s | `393 == 393` (`eventType/*.csv`) |
| 4 | `Group@PH_SYS_EVENT_DenyWebTraffic` | `EVENT_GROUP` | `VERIFIED_COMPLETE` | 203 | 203 `eventType`s | `203 == 203` (`eventType/*.csv`) |
| 5 | `Group@PH_SYS_EVENT_NetflowTraffic` | `EVENT_GROUP` | `VERIFIED_COMPLETE` | 4 | 4 `eventType`s | `4 == 4` (`eventType/*.csv`) |
| 6 | `Group@PH_SYS_EVENT_PermitNetTraffic` | `EVENT_GROUP` | `VERIFIED_COMPLETE` | 245 | 245 `eventType`s | `245 == 245` (`eventType/*.csv`) |
| 7 | `Group@PH_SYS_EVENT_PermitWebTraffic` | `EVENT_GROUP` | `VERIFIED_COMPLETE` | 124 | 124 `eventType`s | `124 == 124` (`eventType/*.csv`) |
| 8 | `Group@PH_SYS_EVENT_VPNLogoff` | `EVENT_GROUP` | `VERIFIED_COMPLETE` | 41 | 41 `eventType`s | `41 == 41` (`eventType/*.csv`) |
| 9 | `Group@PH_SYS_EVENT_VPNLogonSuccess` | `EVENT_GROUP` | `VERIFIED_COMPLETE` | 73 | 73 `eventType`s | `73 == 73` (`eventType/*.csv`) |
| 10 | `Group@PH_SYS_EVENT_WebsiteCategoryViolation` | `EVENT_GROUP` | `VERIFIED_COMPLETE` | 64 | 64 `eventType`s | `64 == 64` (`eventType/*.csv`) |
| 11 | `Group@PH_SYS_DEVICE_FIREWALL` | `DEVICE_GROUP` | `VERIFIED_COMPLETE` | 3 | 3 FortiOS devices (`Demo-SOC`: 2, `GDC_NOC`: 1) | Corrected Cycle 4a CMDB false positives (8 -> 3) |
| 12 | `Group@PH_SYS_DEVICE_FSM` | `DEVICE_GROUP` | `VERIFIED_COMPLETE` | 5 | 5 FortiSIEM nodes across 3 child groups (`Super`: 3, `Demo-SOC`: 1, `GDC_NOC`: 1) | Matches Cycle 4a CMDB FSM nodes (`5 == 5`) |
| 13 | `Group@PH_SYS_DEVICE_ROUTER_SWITCH` | `DEVICE_GROUP` | `VERIFIED_EMPTY` | 0 | 0 devices | Confirmed 0 rows in `ph_group_item` & `ph_device` |
| 14 | `Group@PH_SYS_NETWORK_BOGON_NET` | `REFERENCE_LIST` | `VERIFIED_COMPLETE` | 6 | 6 IPv4/IPv6 CIDR/range entries | `6 == 6` (`NetworkDefn.csv`) |
| 15 | `Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET` | `REFERENCE_LIST` | `VERIFIED_COMPLETE` | 10 | 10 IPv4/IPv6 CIDR/range entries | `10 == 10` (`NetworkDefn.csv`) |
| 16 | `Group@PH_SYS_NETWORK_GUEST` | `REFERENCE_LIST` | `VERIFIED_EMPTY` | 0 | 0 network entries | `0 == 0` (`NetworkDefn.csv`) |
| 17 | `Group@PH_SYS_NETWORK_PUBLIC_DNS` | `REFERENCE_LIST` | `VERIFIED_COMPLETE` | 1,445 | 1,445 IPv4/IPv6 CIDR/range entries | `1,445 == 1,445` (`NetworkDefn.csv`) |
| 18 | `Group@PH_SYS_APP_ACCELOPS` | `REFERENCE_LIST` | `VERIFIED_COMPLETE` | 62 | 17 `ph_app_pkg` (`GLOBAL`) + 45 `ph_app` (`Super`: 31, `Demo-SOC`: 7, `GDC_NOC`: 7 -> 5 unique IPs) | `17 == 17` (`AppMapping.csv`) + live `ph_app` |
| 19 | `Group@PH_SYS_APP_DNS_SERVER` | `REFERENCE_LIST` | `VERIFIED_COMPLETE` | 4 | 4 `ph_app_pkg` (`Microsoft DNS`, `Bind DNS`, `DNS Forwarder`, `InfoBlox NiOS`), 0 discovered server IPs | `4 == 4` (`AppMapping.csv`), 0 `ph_app` |
| 20 | `Group@PH_COUNTRY_GROUP_MYHOME` | `REFERENCE_LIST` | `VERIFIED_EMPTY` | 0 | 0 countries configured | Confirmed 0 rows in `ph_group_item` & `ph_geo_myhome` |

**Total authoritative `ph_group_item` memberships acquired:** **`23,053`** (`21,518` Event Group + `8` Device Group + `1,461` Network + `66` Application + `0` Country), with `0` duplicates, `0` orphan IDs, and `0` unresolved dependencies.

---

## 3. Verdictum AI Import Compatibility & Documented Incompatibilities

Per FSD 1.0 scope restrictions, Verdictum AI's importer (`POST /api/rules/dependencies/import-batch` and `OfflineDependencyValidator`) was **not modified**. The following schema incompatibilities were identified for subsequent Verdictum AI integration:

1. **Empty Authoritative Groups Rejected (`INCOMPLETE_EMPTY_MEMBERS_LIST`):** `OfflineDependencyValidator` rejects `members=[]`, blocking valid `VERIFIED_EMPTY` groups (`Group@PH_COUNTRY_GROUP_MYHOME`, `Group@PH_SYS_DEVICE_ROUTER_SWITCH`, `Group@PH_SYS_NETWORK_GUEST`).
2. **Application-Package vs. IP Mismatch (`Group@PH_SYS_APP_DNS_SERVER`):** `OfflineDependencyValidator.is_ip_typed_dependency()` enforces IP/CIDR syntax on `PH_SYS_APP_*`, rejecting the 4 authoritative DNS package names while also rejecting `[]` (0 discovered DNS server IPs in `ph_app`).
3. **Expanded Group Cap (`Group@PH_SYS_EVENT_ConfigChange`):** Effective membership is `20,359` `eventType`s (`18,988` direct + `1,371` nested), exceeding `MAX_EXPANDED_GROUP_MEMBERS = 10000` in `deterministic_rule_engine.py` if expanded via nested `Group@` links.
4. **Tenant-Only Device Group (`Group@PH_SYS_DEVICE_FIREWALL`):** Members reside solely under `Demo-SOC` (`2`) and `GDC_NOC` (`1`), with `0` members in `GLOBAL` (`cust_org_id=0/1`). Importer must ingest tenant-scoped entries rather than expecting a `GLOBAL` list.

---

## 4. Final Acceptance Matrix

| Acceptance criterion | Target | Actual | Status |
|---|---:|---:|---|
| Required dependencies identified | 20/20 | 20/20 | **PASS** |
| Event groups verified | 10/10 | 10/10 (`VERIFIED_COMPLETE`) | **PASS** |
| Device groups verified | 3/3 | 3/3 (`2 VERIFIED_COMPLETE`, `1 VERIFIED_EMPTY`) | **PASS** |
| Reference lists verified | 7/7 | 7/7 (`5 VERIFIED_COMPLETE`, `2 VERIFIED_EMPTY`) | **PASS** |
| Authoritative membership verification | 100% | 100% (`20/20`) | **PASS** |
| Dependency provenance coverage | 100% | 100% (`20/20`) | **PASS** |
| Fabricated membership entries | 0 | 0 | **PASS** |
| Unauthorized operations | 0 | 0 | **PASS** |
| FortiSIEM modifications | 0 | 0 | **PASS** |
| Verdictum AI modifications | 0 | 0 | **PASS** |
| LLM executions | 0 | 0 | **PASS** |

---

## 5. Generated Deliverables (`docs/FSD_1_0/`)

- [DEPENDENCY_INVENTORY.json](DEPENDENCY_INVENTORY.json)
- [EVENT_GROUP_MEMBERSHIPS.json](EVENT_GROUP_MEMBERSHIPS.json)
- [DEVICE_GROUP_MEMBERSHIPS.json](DEVICE_GROUP_MEMBERSHIPS.json)
- [REFERENCE_LIST_MEMBERSHIPS.json](REFERENCE_LIST_MEMBERSHIPS.json)
- [FORTISIEM_DEPENDENCY_EXPORT.json](FORTISIEM_DEPENDENCY_EXPORT.json)
- [DEPENDENCY_VERIFICATION_MATRIX.json](DEPENDENCY_VERIFICATION_MATRIX.json)
- [ACQUISITION_PROVENANCE.json](ACQUISITION_PROVENANCE.json)
- [UNRESOLVED_DEPENDENCIES.json](UNRESOLVED_DEPENDENCIES.json)
- [FSD_1_0_FINAL_REPORT.md](FSD_1_0_FINAL_REPORT.md)
- [SHA256SUMS.txt](SHA256SUMS.txt)
- `evidence/` (sanitized `phoenixdb` CSVs and `data_definition` cross-check)
- `FSD_1_0_FINAL.zip`
