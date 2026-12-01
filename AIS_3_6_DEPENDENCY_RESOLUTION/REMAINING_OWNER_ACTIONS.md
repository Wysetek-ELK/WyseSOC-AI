# Remaining Owner & Vendor-Assisted Procedures for Authoritative Dependency Retrieval

Because `0 / 8` dependencies could be extracted locally or via strict-TLS public APIs without violating safety/credential rules, the Owner must choose one of the two supported remediation paths below, followed by Verdictum AI ingestion.

---

## Option 1 — Privileged Read-Only Supervisor `phoenixdb` Extraction (All 8 Groups in One Pass)

Per Execution Requirement 5, exact read-only operation specification:
- **Target Host:** FortiSIEM Supervisor `172.26.26.31` (read-only operator SSH session, NO DB/config writes).
- **Required Privileges:** OS login permitting `psql -U phoenix -d phoenixdb` **read-only `SELECT`** execution (no `INSERT`/`UPDATE`/`DELETE`, no service restarts).
- **Risks & Mitigations:** Read-only metadata `SELECT` places negligible CPU load on Supervisor PostgreSQL; tenant subnet/IP inventory exposure is mitigated by storing CSV/JSON outputs strictly in `AIS_3_6_DEPENDENCY_RESOLUTION/VERIFIED_DEPENDENCY_EXPORTS/` (non-public local store) with SHA-256 checksums and omitting credentials.

**Exact Read-Only SQL Queries to Execute (`psql -U phoenix -d phoenixdb`):**
```sql
-- 1. Inspect group headers & customer scope for all 8 required PH_SYS_* groups
SELECT id, name, display_name, type, cust_org_id, description
FROM ph_group
WHERE name IN (
  'PH_SYS_EVENT_DenyWebTraffic',
  'PH_SYS_EVENT_WebsiteCategoryViolation',
  'PH_SYS_EVENT_PermitWebTraffic',
  'PH_SYS_EVENT_PermitNetTraffic',
  'PH_SYS_EVENT_BiNetflowTraffic',
  'PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET',
  'PH_SYS_APP_ACCELOPS',
  'PH_SYS_DEVICE_FSM'
);

-- 2. Inspect group-item relationships & child group nesting
SELECT g.name AS parent_group, gi.id, gi.item_id, gi.cust_org_id
FROM ph_group g
JOIN ph_group_item gi ON gi.group_id = g.id
WHERE g.name IN (
  'PH_SYS_EVENT_DenyWebTraffic',
  'PH_SYS_EVENT_WebsiteCategoryViolation',
  'PH_SYS_EVENT_PermitWebTraffic',
  'PH_SYS_EVENT_PermitNetTraffic',
  'PH_SYS_EVENT_BiNetflowTraffic',
  'PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET',
  'PH_SYS_APP_ACCELOPS',
  'PH_SYS_DEVICE_FSM'
);

-- 3. Inspect EventType table mapping for the 5 Event Groups (inspect schema first with \d ph_event_type)
\d ph_event_type
```
*(Note: Because Fortinet schema details vary slightly across 7.x builds, run `\d ph_group`, `\d ph_group_item`, `\d ph_event_type` first in read-only `psql` to resolve exact join keys into `ph_drq_*` / device / network tables, including nested child groups.)*

---

## Option 2 — FortiSIEM 7.6.0 GUI Export + Trusted TLS REST API Remediation

1. **TLS & API Prerequisites (for automated CMDB / Device Group retrieval):**
   - Replace self-signed `CN=localhost` certificate on `172.26.26.31:443` with an internal CA-signed cert containing `SAN=IP:172.26.26.31`, install CA root on Server 1, and provision a dedicated read-only OAuth2/API user (do NOT reuse `super/test` over `verify_ssl=false`).
   - Download official FortiSIEM 7.6.0 OpenAPI JSON (`2627-fortisiem`) from FNDN if REST CMDB queries will be automated.
2. **Manual GUI Export Steps by Group:**
   - **`PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET`:** FortiSIEM GUI -> **Resources -> Networks** -> select `PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET` (check `Global`, `GDC_NOC`, `Demo-SOC`) -> **Export -> Generate -> View** (save CSV).
   - **`PH_SYS_DEVICE_FSM`:** FortiSIEM GUI -> **CMDB -> Devices -> Device Groups -> `PH_SYS_DEVICE_FSM`** (export via CMDB Reports CSV or `GET /phoenix/rest/cmdbDeviceInfo/devices` once TLS/auth exist).
   - **`PH_SYS_APP_ACCELOPS` & 5 `PH_SYS_EVENT_*` Groups:** Inspect in **Resources -> Applications** and **Admin -> Device Support -> Event Types** (or extract via Option 1 `phoenixdb` read-only query / Fortinet Support assistance if GUI export lacks raw member export).

---

## Verdictum AI Import Step (After Obtaining Verified Exports)

1. Save raw exports + SHA-256 manifest inside `AIS_3_6_DEPENDENCY_RESOLUTION/VERIFIED_DEPENDENCY_EXPORTS/`.
2. Log into `http://172.26.41.240/detection-intelligence` -> **Dependencies** -> resolve each of the 8 dependencies (`POST /api/rules/dependencies/{{dep_id}}/resolve`) with `provenance="ADMIN_VERIFIED_EXPORT"` and snapshot tag.
3. Run `POST /api/rules/reparse` and verify `4 / 4` pilot rules transition to `EXECUTABLE` / `ELIGIBLE`.
4. Then finish remaining pilot gates (`K03`, `K05`, `K06`, `K07`–`K08`, `K13`, `K20`) before launching `AIS_3_3_PILOT_COHORT`.
