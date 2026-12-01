# FortiSIEM 7.6.0 Authoritative Dependency Source Discovery

- **Timestamp:** `2026-12-01T14:43:00+05:30`
- **FortiSIEM Supervisor Host:** `https://172.26.26.31` (FortiSIEM 7.6.0 Enterprise/Service Provider deployment with Organizations including `Global`, `GDC_NOC`, `Demo-SOC`)
- **Verdictum AI Live Application:** `http://172.26.41.240` (`verdictum-core-01`, verified at commit `32bdd14c1835446d1feabea76c9f38dfaab4b4f5`)
- **Retrieval Result:** **`0 / 8` dependencies retrieved** (fail-closed preserved; `0` synthetic or heuristic memberships created)

## 1. Sources & Interfaces Audited (Read-Only)

| Source / Interface Inspected | Scope Checked | Result | Exact Empirical Finding |
|---|---|---|---|
| Local Rule XML Exports (`21` files in `Downloads/Rule*.xml`) | `Rule.xml` .. `Rule (20).xml` | **0 definitions** | `17` files reference `Group@PH_SYS_*` symbolically inside `<SingleEvtConstr>`, but **`0` group definition XML elements** (`<Groups>`, `<EventGroup>`, etc.) exist in rule XMLs. Corrected exact predicate check: `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` evaluates `srcIpAddr IN (Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET)`. |
| Local CMDB / Report Files | `reports.xml`, `FortiSIEM 7.6 FortiSIEM 7.6.0 CMDB+Query.json`, `fixtures/Incident json.zip` | **0 definitions** | `reports.xml` holds 1 CMDB Report (`PH_CMDB_Report_ANALYTICS_1` `Active Rules`); `CMDB+Query.json` is an empty OpenAPI stub (`{"paths": []}`); `fixtures/` contains sample incidents only. |
| Verdictum AI Connector (`backend/app/services/fortisiem_service.py`) | Lines 1–2991 + `backend/app/api/fortisiem.py` | **No Group API** | Implements `/pub/incident`, `/pub/incident/triggeringEvents`, `/incident/incidentDetail`, `/query/eventQuery`, `/incident/external`, and disabled `fetch_rule_from_siem()` probes. Has **zero** EventGroup, NetworkGroup, ApplicationGroup, DeviceGroup, or CMDB query implementation. |
| Verdictum AI Dependency Workflow (`backend/app/api/rules.py:662-795`) | `GET /api/rules/dependencies`, `POST /api/rules/dependencies/{dep_id}/resolve` | **`0 / 244` resolved** | Live authenticated post-deploy check (`32bdd14c`) confirmed `244` tracked entries (`215` `UNRESOLVED` input deps, `29` `OUTPUT_ONLY`, `0` `RESOLVED`). Resolution requires Administrator-supplied verified member lists via `/dependencies/{dep_id}/resolve`. |
| FortiSIEM Supervisor Strict TLS Probe (`172.26.26.31:443`) | `ssl.create_default_context()` (`verify=True`, 0 credentials sent) | **TLS FAIL** | TCP connects, but strict TLS verification fails with `SSLCertVerificationError: certificate verify failed: self-signed certificate` (`CN=localhost`, `O=Fortinet`, zero SAN entries). Requirements 5 & 7 forbid `verify=False` / `-k`, credential extraction (`super/test`), or auth bypass. |
| FortiSIEM 7.6.0 Official Documentation & Capabilities (`docs.fortinet.com` + `FSI_0_1`) | GUI & Public REST APIs (`/phoenix/rest/...`) | **Mechanism Split** | 1) `PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET`: GUI **Resources -> Networks -> Export (CSV)** or CMDB Query. 2) `PH_SYS_DEVICE_FSM`: **CMDB -> Devices -> Device Groups**, CMDB Reports CSV, or `/phoenix/rest/cmdbDeviceInfo/devices` / `/phoenix/rest/query/cmdb` (after trusted CA cert & auth). 3) `PH_SYS_APP_ACCELOPS` & all 5 `PH_SYS_EVENT_*` Event Groups: Stored authoritatively in Supervisor PostgreSQL **`phoenixdb`** (`ph_group`, `ph_group_item`, `ph_event_type`); public docs show **no** one-click Event Group export button and **no** public `/pub/` EventGroup REST API. |

## 2. Decision Recorded Under Requirement 5

Privileged Supervisor read-only `psql` access (`phoenixdb`) and/or Owner FortiSIEM GUI CSV exports + trusted TLS/credential provisioning were formally documented and presented to the Owner via `ask_question`. The Owner selected closing **AIS 3.6 Targeted Dependency Extraction** with documented blockers, manual GUI procedures, and the exact Requirement 5 read-only Supervisor SQL protocol preserved below.
