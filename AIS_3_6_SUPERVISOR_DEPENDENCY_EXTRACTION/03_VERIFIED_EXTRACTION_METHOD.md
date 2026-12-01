# 03 — Verified Extraction Method (`BLOCKED / NOT_EXECUTED`)

- **Live SSH / PostgreSQL Extraction Status:** **`BLOCKED`** (Pending interactive IDE terminal execution of `stage1_remote.sh` -> schema verification -> Stage 2 bounded `BEGIN TRANSACTION READ ONLY` extraction).
- **Documented Supported Retrieval Paths (Verified from FortiSIEM 7.6.0 Docs & `FSI_0_1`):**
  1. **GUI CSV Export (`PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET`):** **Resources -> Networks** -> select group per org (`Global`, `GDC_NOC`, `Demo-SOC`) -> **Export -> Generate -> View** (CSV).
  2. **CMDB REST / Reports (`PH_SYS_DEVICE_FSM`):** **CMDB -> Devices -> Device Groups -> `PH_SYS_DEVICE_FSM`** (CMDB Reports CSV, or `/phoenix/rest/cmdbDeviceInfo/devices` / `/phoenix/rest/query/cmdb` after CA-signed SAN TLS cert + dedicated API user).
  3. **Vendor-Assisted / Approved Read-Only Supervisor Export (`PH_SYS_APP_ACCELOPS` & 5 `PH_SYS_EVENT_*` Groups):** Execute `stage1_remote.sh` in the authorized IDE terminal to verify `phoenixdb` schema metadata first, then extract exact members inside `BEGIN TRANSACTION READ ONLY`.
