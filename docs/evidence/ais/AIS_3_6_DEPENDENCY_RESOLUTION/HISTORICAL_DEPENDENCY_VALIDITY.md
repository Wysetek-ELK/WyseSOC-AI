# Historical vs. Current Dependency Membership Validity (`AIS 3.6`)

## 1. Current State (`0 / 8` Retrieved)
No current or historical FortiSIEM memberships have been extracted yet for any of the 8 required dependencies, and `verified_rule_version` stands at **`0 / 13,347` (`0.00%`)** in Verdictum AI (`AIS_3_3_PILOT_COHORT` frozen rule SHA matches `0 / 40`).

## 2. Critical Distinction Once Current Memberships Are Extracted
Even after the Owner extracts current group memberships from FortiSIEM 7.6.0 (`phoenixdb` or GUI export):

1. **System Event Groups (`PH_SYS_EVENT_*`):** Built-in FortiSIEM system event taxonomies generally evolve only across FortiSIEM content/parser upgrades, unless customized or cloned per tenant. However, `phoenixdb` (`ph_group` / `ph_group_item`) stores the **current mutable active state**, not an immutable temporal snapshot anchored to the pilot cohort window (`2026-11-26` to `2026-11-30`).
2. **Dynamic Infrastructure Lists (`PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET`, `PH_SYS_APP_ACCELOPS`, `PH_SYS_DEVICE_FSM`):** Subnet definitions (`GDC_NOC` vs `Demo-SOC`), FortiSIEM collector nodes, and CMDB device group membership (`PH_SYS_DEVICE_FSM`) are **tenant-sensitive and time-mutable** as devices are onboarded/decommissioned or CIDRs edited.
3. **Verdictum AI Governance Controls (`RuleDependency` & `VerdictGovernanceEngine`):**
   - `RuleDependency.version_or_snapshot` and `last_verified_at` record **retrieval timestamp** (`current`), NOT historical trigger-time truth (`2026-11-26..2026-11-30`).
   - Therefore, unless FortiSIEM audit logs (`PH_AUDIT_*`) or Owner change-control records attest that neither the 8 group memberships nor the 4 rule XMLs changed between `2026-11-26` and the export date, Verdictum AI preserves historical uncertainty (`HISTORICAL_RULE_VERSION_UNVERIFIED` / Gate `K03` = `FAIL`) unless the Owner explicitly authorizes evaluation under the Candidate Current-Authoritative Snapshot Protocol.
