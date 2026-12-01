# 04 — Authoritative Dependency Discovery & FSI Integration Audit

## Discovery Scope Executed
1. **Backend Connector Audit (`backend/app/services/fortisiem_service.py`, `backend/app/api/fortisiem.py`):**
   - `FortiSIEMService` exposes incident queries, event retrieval, connector test/status, and health checks.
   - **No** Event Group (`Group@PH_SYS_EVENT_*`), Reference List (`Group@PH_SYS_NETWORK_*`, `Group@PH_SYS_APP_*`), Device Group (`Group@PH_SYS_DEVICE_*`), or CMDB threshold resolution sync API exists in `FortiSIEMService`.
2. **FSI 0.1b API Capability Constraints Verified:**
   - FortiSIEM host `172.26.26.31:443` presents a self-signed certificate with `CN=localhost` and no SAN.
   - OpenAPI schemas (`2627-fortisiem` on FNDN) for Event Groups / Network Groups / Device Groups are unavailable without FNDN entitlement.
   - No local workstation credential reuse or unapproved probing was performed.
3. **Local Workspace & Downloads Verification:**
   - Checked `Downloads/` (`Rule*.xml`, `reports.xml`, `CMDB+Query.json`) -> **0** EventGroup/ReferenceList/DeviceGroup membership files exist locally.
4. **Live Server 1 Dependency Registry Verified (`GET /api/rules/dependencies`):**
   - `244` total dependencies (`215` unresolved input dependencies across `112 EVENT_GROUP`, `64 REFERENCE_LIST`, `24 CMDB_THRESHOLD_ATTR`, `13 DEVICE_GROUP`, `2 REGEX_LIST_GROUP`, plus `29 DYNAMIC_WATCHLIST_OUTPUT` `OUTPUT_ONLY`, `0` resolved).
5. **Exact Predicate Usage Verified in Pilot Rules (`Rule (3).xml` & `Rule (8).xml`):**
   - `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT`: compares `srcIpAddr` against both `Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET` (`REFERENCE_LIST`) and `Group@PH_SYS_APP_ACCELOPS` (`REFERENCE_LIST`) and `Group@PH_SYS_DEVICE_FSM` (`DEVICE_GROUP`), and `eventType` against `Group@PH_SYS_EVENT_PermitNetTraffic` & `Group@PH_SYS_EVENT_BiNetflowTraffic` (`EVENT_GROUP`).
   - All 3 Pilot Web Violation rules reference `Group@PH_SYS_EVENT_DenyWebTraffic`, `Group@PH_SYS_EVENT_WebsiteCategoryViolation`, and `Group@PH_SYS_EVENT_PermitWebTraffic` (`EVENT_GROUP`).
