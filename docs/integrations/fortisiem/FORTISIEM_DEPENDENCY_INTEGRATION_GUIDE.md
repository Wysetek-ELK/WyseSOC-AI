# FortiSIEM 7.6.0 Authoritative Dependency Integration Guide

- **Status:** Deferred External Dependency (`BLOCKED_EXTERNAL_ACCESS`, `VAI-45`, `0 / 8` resolved)
- **Supervisor Target:** `172.26.26.31` (FortiSIEM 7.6.0)
- **TLS Status:** Self-signed Supervisor certificate (`CN=localhost`, zero SANs); strict TLS validation is enforced (`verify=False` is prohibited).

## 1. Preserved Unresolved Priority Dependencies (`0 / 8`)

1. `PH_SYS_EVENT_DenyWebTraffic`
2. `PH_SYS_EVENT_WebsiteCategoryViolation`
3. `PH_SYS_EVENT_PermitWebTraffic`
4. `PH_SYS_EVENT_PermitNetTraffic`
5. `PH_SYS_EVENT_BiNetflowTraffic`
6. `PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET`
7. `PH_SYS_APP_ACCELOPS`
8. `PH_SYS_DEVICE_FSM`

All 8 remain fail-closed (`UNRESOLVED`). Synthetic or heuristic group memberships are strictly prohibited.

## 2. Import & Resolution Procedures

- **Verdictum AI UI / API Import:** Administrators resolve exported memberships per tenant via `GET /api/rules/dependencies` and `POST /api/rules/dependencies/{dep_id}/resolve` (`backend/app/api/rules.py`).
- **Authorized Discovery & Export Runbooks:**
  - [03_VERIFIED_EXTRACTION_METHOD.md](../../evidence/ais/AIS_3_6_SUPERVISOR_DEPENDENCY_EXTRACTION/03_VERIFIED_EXTRACTION_METHOD.md) — Read-only Supervisor `phoenixdb` (`ph_group`, `ph_group_item`, `ph_event_type`) extraction protocol.
  - [05_FORTISIEM_EXPORT_STEP_BY_STEP.md](../../evidence/ais/AIS_3_6_OPERATIONAL_CLOSEOUT/05_FORTISIEM_EXPORT_STEP_BY_STEP.md) — FortiSIEM GUI CSV export procedure (Network/Device groups) and import verification.
  - [FORTISIEM_SOURCE_DISCOVERY.md](../../evidence/ais/AIS_3_6_DEPENDENCY_RESOLUTION/FORTISIEM_SOURCE_DISCOVERY.md) — Interface and capability audit.
- **FSI Discovery Evidence:** [FSI_0_1](../../evidence/fsi/FSI_0_1/), [FSI_0_1b](../../evidence/fsi/FSI_0_1b/), [FSI_1_0](../../evidence/fsi/FSI_1_0/).

## 3. Prerequisites to Unblock Empirical Intelligence Acceptance

1. Validated TLS trust chain for Supervisor (`172.26.26.31`) or authorized GUI CSV / read-only `phoenixdb` export (sanitized, stored outside GitHub).
2. Authoritative dependency import (`8/8` resolved) and rule contract approval.
3. Tenant organizational context onboarding (`VAI-15.3`).
4. Independent dual blind human GT-3 certification (`VAI-22`, `VAI-42`, `AIS_3_3_PILOT_COHORT`, 40 incidents).
5. Owner approval for acceptance thresholds and protected pilot execution (`VAI-24`, `VAI-25`, `VAI-43`).
