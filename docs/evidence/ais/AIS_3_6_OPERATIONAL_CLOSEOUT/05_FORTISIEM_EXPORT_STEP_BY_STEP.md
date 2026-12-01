# 05 — FortiSIEM 7.6.0 Manual Dependency Export Step-by-Step Guide (Owner Runbook)

Because automatic EventGroup/CMDB API sync is blocked without FNDN schemas/authorized REST endpoints, the Owner / FortiSIEM Admin can export **only the 8 Pilot Dependencies** first to immediately unlock **97.84% of all database incidents (13,059 / 13,347)** and **100% of `AIS_3_3_PILOT_COHORT` (40 / 40)**.

## Step 1 — Log into FortiSIEM 7.6.0 Super (`https://172.26.26.31`)

Verify you select **Organization Scope = `Global`** (and inspect tenant overrides for **`Demo-SOC`** and **`GDC_NOC`** where applicable).

## Step 2 — Export the 5 Event Groups (`EVENT_GROUP`)

Navigate to **ADMIN -> Device Support -> Event Types** (or **Resources -> Event Types / Event Groups**):
Locate and export/copy exact member `eventType` strings for each:
1. `PH_SYS_EVENT_DenyWebTraffic` *(used by 3 Pilot Web Policy rules = 12,920 DB incidents)*
2. `PH_SYS_EVENT_WebsiteCategoryViolation` *(12,920 DB incidents)*
3. `PH_SYS_EVENT_PermitWebTraffic` *(12,920 DB incidents)*
4. `PH_SYS_EVENT_PermitNetTraffic` *(used by Heavy TCP Host Scan = 246 DB incidents)*
5. `PH_SYS_EVENT_BiNetflowTraffic` *(246 DB incidents)*

## Step 3 — Export the 2 Reference Lists & 1 Device Group (`PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT`)

1. **`Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET` (`REFERENCE_LIST`):**
   - Navigate to **Resources -> Networks** (and **CMDB -> Groups / Network Groups**).
   - Export CIDR blocks / IP ranges for **`Demo-SOC`** and **`GDC_NOC`**.
2. **`Group@PH_SYS_APP_ACCELOPS` (`REFERENCE_LIST`):**
   - Navigate to **Resources -> Applications** (or **Device Support -> Applications**).
   - Export exact IP addresses / hostnames for AccelOps/FortiSIEM collector & supervisor nodes.
3. **`Group@PH_SYS_DEVICE_FSM` (`DEVICE_GROUP`):**
   - Navigate to **CMDB -> Devices -> Device Groups -> `PH_SYS_DEVICE_FSM`**.
   - Export member device IPs / hostnames.

## Step 4 — Upload Memberships into Verdictum AI (`/detection-intelligence`)

1. Open `http://172.26.41.240/detection-intelligence`.
2. Open the **Rule Dependencies** drawer/tab, filter to `UNRESOLVED`, select each of the 8 dependencies above, paste the exact exported members list, attach snapshot metadata/organization scope, and submit (`POST /api/rules/dependencies/{dependency_id}/resolve`).
3. Re-run `POST /api/rules/reparse` and verify `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` and the 3 `PH_RULE_WEB_POL_VIOLATION_*` rules transition to `EXECUTABLE` (`ELIGIBLE`).
4. **Full structured machine-readable export specs:** See [FORTISIEM_DEPENDENCY_EXPORT_REQUIREMENTS.json](FORTISIEM_DEPENDENCY_EXPORT_REQUIREMENTS.json).
