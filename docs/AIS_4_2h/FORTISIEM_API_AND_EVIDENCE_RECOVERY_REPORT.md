# FortiSIEM API Capability Diagnostics & Historical Evidence Recovery Report (AIS 4.2h)

- **FortiSIEM Target Host:** `https://172.26.26.31` (FortiSIEM 7.6.0, Supervisor)
- **Authentication Mechanism:** `HTTP_BASIC_MULTI_TENANT` (`super/test`, TLS verify disabled as configured)
- **Live Probe Endpoints Verified:** `GET /api/fortisiem/diagnostics` (`200 OK`), `POST /api/fortisiem/sync-dependencies`, `POST /api/ais32/evidence-preservation/recover?cohort_key=AIS_3_0_INDEPENDENT_HOLDOUT_100&allow_live_siem_query=true`

---

## 1. Empirical FortiSIEM API Capability Matrix

Root causes were separated strictly by HTTP status, `Accept` media negotiation, and supervisor response payload — without misclassifying `400`, `404`, or `406` responses as permissions failures.

| Capability | Endpoint | Method | Accept Header | Status | Empirical Root Cause | Verified Resolution / Action |
|---|---|---|---|---:|---|---|
| Incident list | `/phoenix/rest/pub/incident` | `GET` | `application/json` | `200` | `SUPPORTED_WORKING` (`total=48,620`) | Reused directly by connector. |
| Incident filter query | `/phoenix/rest/pub/incident` | `POST` | `application/json` | `400` | `RETENTION_LIMITATION` (`Incident query time range is required`) | Supply explicit time range or use `GET /pub/incident`. |
| Legacy incident detail | `/phoenix/rest/incident/incidentDetail` | `GET` | `application/xml, application/json` | `404` | `INVALID_ENDPOINT` (absent in FortiSIEM 7.6.0) | Replaced by `/pub/incident` + `/pub/incident/triggeringEvents`. |
| Async triggering events start (pub) | `/phoenix/rest/pub/incident/triggeringEvents/start` | `GET` | `application/json, text/plain, */*` | `200` | `SUPPORTED_WORKING` on active incident `31216` (`queryId=129101`); `400` on absent/purged `5597`, `15554` (`Invalid Incident Id`) | Added `timeFrom`/`timeTo` window + async `/start -> /progress -> /result` polling in `FortiSIEMService._fetch_paginated_triggering_events`. |
| Async triggering events start (legacy) | `/phoenix/rest/incident/triggeringEvents/start` | `GET` | `application/json, text/plain, */*` | `404` | `INVALID_ENDPOINT` | Deprecated in favor of `/pub/incident/triggeringEvents/start`. |
| Sync triggering events (pub) | `/phoenix/rest/pub/incident/triggeringEvents` | `GET` | `application/json` | `200` | `SUPPORTED_WORKING` (`388,742` bytes on `31216`); `400` (`Could not find this incident <id>`) when aged out (`5597`, `15554`, `10721`) | Reused with pagination (`start`/`limit`) + window params (`timeFrom`/`timeTo`), recovering 36 missing H100 incidents. |
| Sync triggering events (legacy) | `/phoenix/rest/incident/triggeringEvents` | `GET` | `application/json, application/xml` | `403` | `INSUFFICIENT_PERMISSION` (`User is not authorized to access this resource.`) | Bypassed cleanly using `/phoenix/rest/pub/incident/triggeringEvents`. |
| Domains / Organizations | `/phoenix/rest/config/Domain` | `GET` | `*/*` (`text/xml`) | `200` | `SUPPORTED_WORKING` (returns 5 orgs: `system`, `service`, `Super`, `Demo-SOC`, `GDC_NOC`); `Accept: application/xml` only returned `406` | Negotiate `*/*` fallback in connector (`organization/list` returned `406` with `application/json`). |
| CMDB devices & schema | `/phoenix/rest/cmdbDeviceInfo/devices`, `/phoenix/rest/query/cmdb/schema` | `GET` | `application/json, application/xml` | `200` | `SUPPORTED_WORKING` (`10` CMDB devices; `35,231`-byte schema) | Reused for CMDB discovery & device-group inference (`Group@PH_SYS_DEVICE_FIREWALL`, `PH_SYS_DEVICE_FSM`). |
| Watchlists & lookup tables | `/phoenix/rest/watchlist/all`, `/phoenix/rest/pub/lookupTable` | `GET` | `application/json` | `200` | `SUPPORTED_WORKING` (`Accept: application/xml` on `/watchlist/all` returned `406`) | Switch `Accept` to `application/json` cleanly. |
| Named values | `/phoenix/rest/namedValue/all` | `GET` | `application/json` | `406` | `INVALID_QUERY_OR_FORMAT` (`Not Acceptable`) | Not usable via JSON; requires UI export or supported media type. |
| Rule & Group definitions | `/phoenix/rest/pub/rule`, `/phoenix/rest/h5/lists` | `GET` | `application/json` | `403` | `INSUFFICIENT_PERMISSION` (`403 Forbidden`) | Requires elevated FortiSIEM RBAC read role or manual XML/CSV export. |
| Group endpoints (`pub/group`, `group/all`, `config/eventType`, `pub/eventType`, `config/rule`) | Multiple | `GET` | `application/xml` | `404` | `INVALID_ENDPOINT` (not exposed on 7.6.0 REST API) | Offline Supervisor UI export + `POST /api/rules/dependencies/import-batch`. |
| Event query v1 / v2 | `/phoenix/rest/query/eventQuery`, `/phoenix/rest/pub/v2/query/eventQuery` | `POST` | XML / JSON | `500` / `415` | `eventQuery` v1 timed-range parameter formatting (`For input string: "..."`); v2 XML body vs `application/json` `Content-Type` mismatch (`415`) | Async & sync `/pub/incident/triggeringEvents` satisfied 36/38 missing H100 recoveries without `eventQuery`. |

---

## 2. Historical Evidence Recovery (`AIS_3_0_INDEPENDENT_HOLDOUT_100`)

Using the resolved `/phoenix/rest/pub/incident/triggeringEvents` and async `/pub/incident/triggeringEvents/start` paths, plus the fixed `EvidencePreservationSnapshot` reuse in `AgentInvestigate` / `AgentVerify` / `UniversalPromptEngine`:

| Evidence Category | Count | Details |
|---|---:|---|
| Previously existing local DB events | **62** | Already stored in `incident_events` prior to AIS 4.2h |
| Newly recovered from FortiSIEM live API | **36** | **28** multi-event incidents (up to 100 events each) + **8** single-event incidents recovered into immutable `EvidencePreservationSnapshot` records (`100/100` `EVIDENCE_PRESENT`, `98/100` `EVIDENCE_RECOVERED`) |
| Remaining blocked / absent on Supervisor | **2** | Incidents **`15554`** (`GDC_NOC`) and **`10721`** (`GDC_NOC`) — `/pub/incident/triggeringEvents` returns `HTTP 400 Could not find this incident` (`RETENTION_LIMITATION` / purged on FortiSIEM) and legacy `/incident/triggeringEvents` returns `403` |

---

## 3. Six Remaining `Group@` Dependencies & Manual Steps

Probing `POST /api/fortisiem/sync-dependencies` explicitly for the 6 remaining dependencies confirmed `0/6` are exposed via REST (`/pub/group` = `404`, `/pub/rule` = `403`):

1. `Group@PH_SYS_DEVICE_Server` (`DEVICE_GROUP`) — Export from **CMDB > Groups > Device Groups** (`Device IPs/CIDRs or CMDB XML export`).
2. `Group@PH_SYS_EVENT_HostLogonFailure` (`EVENT_GROUP`) — Export from **Resources > Event Types > Groups**.
3. `Group@PH_SYS_EVENT_MultipleHostLogonFailure` (`EVENT_GROUP`) — Export from **Resources > Event Types > Groups**.
4. `Group@PH_SYS_EVENT_HostLogonSuccess` (`EVENT_GROUP`) — Export from **Resources > Event Types > Groups**.
5. `Group@PH_SYS_EVENT_CodeInjectionExploit` (`EVENT_GROUP`) — Export from **Resources > Event Types > Groups**.
6. `Group@PH_SYS_MAL_IP_MISP` (`REFERENCE_LIST`) — Export from **Resources / CMDB Groups / Threat Intel Lists**.

Import all exported member sets into Verdictum AI via `POST /api/rules/dependencies/import-batch` (or **Detection Intelligence > Dependencies & Rule Imports**).
