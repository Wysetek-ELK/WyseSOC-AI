# 05 — Authoritative Rule Dependency Resolution

- **Status:** `BLOCKED` (Inventory complete; `0/215` input dependencies resolved — requires FortiSIEM CMDB/Group exports)
- **Live Registry (`GET /api/rules/dependencies`):** `244` total (`215` `UNRESOLVED` input deps: `112 EVENT_GROUP`, `64 REFERENCE_LIST`, `24 CMDB_THRESHOLD_ATTR`, `13 DEVICE_GROUP`, `2 REGEX_LIST_GROUP`; plus `29 OUTPUT_ONLY` dynamic watchlists).
- **Existing Connector Reuse (`FortiSIEMService`):** Confirmed `https://172.26.26.31` integration covers incident/event polling only (no CMDB/EventGroup API connector; TLS cert self-signed `CN=localhost`). Manual export + `/api/rules/dependencies/{id}/resolve` is required.
- **Pilot Cohort (`AIS_3_3_PILOT_COHORT`) Blocking Dependencies (8 total):**
  1. `Group@PH_SYS_EVENT_DenyWebTraffic` (`EVENT_GROUP`) — 28 pilot incidents
  2. `Group@PH_SYS_EVENT_WebsiteCategoryViolation` (`EVENT_GROUP`) — 28 pilot incidents
  3. `Group@PH_SYS_EVENT_PermitWebTraffic` (`EVENT_GROUP`) — 28 pilot incidents
  4. `Group@PH_SYS_EVENT_PermitNetTraffic` (`EVENT_GROUP`) — 12 pilot incidents
  5. `Group@PH_SYS_EVENT_BiNetflowTraffic` (`EVENT_GROUP`) — 12 pilot incidents
  6. `Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET` (`REFERENCE_LIST`) — 12 pilot incidents
  7. `Group@PH_SYS_APP_ACCELOPS` (`REFERENCE_LIST`) — 12 pilot incidents
  8. `Group@PH_SYS_DEVICE_FSM` (`DEVICE_GROUP`) — 12 pilot incidents
