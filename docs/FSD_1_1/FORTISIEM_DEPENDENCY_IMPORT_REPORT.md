# FSD 1.1 — Authoritative FortiSIEM Dependency Import Report

- **Target Environment:** Server 1 UAT (`http://172.26.41.240`, SHA `dc3d42033d2c1805305eac39e941ac4f9859610d`)
- **Authoritative Input:** [`docs/FSD_1_0/FORTISIEM_DEPENDENCY_EXPORT.json`](../FSD_1_0/FORTISIEM_DEPENDENCY_EXPORT.json) (`FSD_1_0_FINAL.zip` ZIP/SHA-256 verified)
- **FortiSIEM Source:** Supervisor `172.26.26.31` (`FortiSIEM-7.6.1.0753-7.x86_64`, `ph_group_version:1025`)

## Live Server 1 UAT Execution Results

| Check / Step | Observed Outcome |
|---|---|
| Pre-import UAT cohort baseline (`/context-dependency-gaps`) | `required_count=20`, `resolved_count=2` (CMDB-inferred non-authoritative), `unresolved_count=18`, `authoritative_group_count=0` |
| Initial `POST /api/rules/dependencies/import-batch` (`25` scoped records) | HTTP `200`, `resolved_count=25`, `unchanged_count=0`, `error_count=0`, `rolled_back=false` |
| Idempotency re-run `POST /api/rules/dependencies/import-batch` | HTTP `200`, `resolved_count=25`, `unchanged_count=25`, `error_count=0`, `rolled_back=false` |
| Stale CMDB `PH_SYS_DEVICE_FIREWALL` (`GLOBAL`) purge via authoritative `VERIFIED_EMPTY` | HTTP `200`, `resolved_count=1`, `members_count=0`, `verification_status=VERIFIED_EMPTY` (`0` CMDB entries remaining across cohort) |
| Authoritative Rule Reparse (`POST /api/rules/reparse`) | HTTP `200`, `evaluator_version=3.6.1`, `total_reparsed=3859`, `updated_count=159`, breakdown: `EXECUTABLE=3407`, `DEPENDENCY_REQUIRED=366`, `PARTIALLY_SUPPORTED=57`, `UNSUPPORTED=29` |
| Post-import UAT cohort baseline (`/context-dependency-gaps`) | `required_count=20`, `resolved_count=20`, `unresolved_count=0`, `authoritative_group_count=20`, `cmdb_inferred_count=0` |

## Imported Scoped Records Summary (26 Resolved Records on Server 1: 25 FSD 1.0 Scopes + 1 Authoritative `GLOBAL` Empty Firewall Marker)

- `10` Event Groups (`GLOBAL`, `VERIFIED_COMPLETE`): `BiNetflowTraffic` (12), `ConfigChange` (20,359), `DenyNetTraffic` (393), `DenyWebTraffic` (203), `NetflowTraffic` (4), `PermitNetTraffic` (245), `PermitWebTraffic` (124), `VPNLogoff` (41), `VPNLogonSuccess` (73), `WebsiteCategoryViolation` (64).
- `3` Device Groups:
  - `Group@PH_SYS_DEVICE_FIREWALL`: `Demo-SOC` (2), `GDC_NOC` (1), `GLOBAL` (0 `VERIFIED_EMPTY`).
  - `Group@PH_SYS_DEVICE_FSM`: `Demo-SOC` (1), `GDC_NOC` (1), `GLOBAL` (`source_org_id=1`/`Super`, 3 shared FortiSIEM nodes).
  - `Group@PH_SYS_DEVICE_ROUTER_SWITCH`: `GLOBAL` (0 `VERIFIED_EMPTY`).
- `7` Reference Lists:
  - `Group@PH_COUNTRY_GROUP_MYHOME`: `GLOBAL` (0 `VERIFIED_EMPTY`).
  - `Group@PH_SYS_APP_ACCELOPS`: `Demo-SOC` (1 host IP + 17 packages), `GDC_NOC` (1 host IP + 17 packages), `GLOBAL` (`source_org_id=1`/`Super`, 3 host IPs + 17 packages).
  - `Group@PH_SYS_APP_DNS_SERVER`: `GLOBAL` (4 packages, 0 host IPs, `VERIFIED_COMPLETE`).
  - `Group@PH_SYS_NETWORK_BOGON_NET`: `GLOBAL` (6 CIDRs).
  - `Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET`: `GLOBAL` (10 RFC1918 CIDRs/IPs).
  - `Group@PH_SYS_NETWORK_GUEST`: `GLOBAL` (0 `VERIFIED_EMPTY`).
  - `Group@PH_SYS_NETWORK_PUBLIC_DNS`: `GLOBAL` (1,445 IPs/CIDRs).
