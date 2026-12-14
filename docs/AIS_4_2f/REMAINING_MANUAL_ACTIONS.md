# AIS 4.2f — Remaining Human & Operational Actions (Consolidated & Prioritized)

> All machine-verifiable inventory reconciliation, contract drift invalidation, validator/semantic precision fixes, and read-only organizational discovery have been executed first. Only genuine human governance decisions, authoritative FortiSIEM exports, and external environment approvals remain below.

---

## Priority 1 (P0) — Organizational Activity Authorizations (`24` Open `MA-ORG-*` Requests)

Zero `APPROVED` `EXPLICIT_AUTHORIZATION` records exist (`36` existing `APPROVED` records and `1` new `PENDING` `172.26.26.31` proposal are strictly non-authorizing `VERIFIED_INVENTORY`). Tenant owners must approve/deny each in **Agent Intelligence Studio -> Organizational Intelligence** (`POST /api/ais32/org-context`):

### Top High-Impact Tenant Requests (`Demo-SOC` & `GDC_NOC`)

| Action ID | Tenant | Context Type | Incident Impact | Required Evidence |
|---|---|---|---:|---|
| `MA-ORG-3FB6D2E8` | `Demo-SOC` | `SECURITY_POLICY` | `12` | Policy/firewall rule approval covering denied inbound/outbound & IPS deny (`PH_RULE_ANOMALY_TRAFFIC_DENIED_*`, `PH_RULE_EXCESS_DENY_*`, `PH_RULE_HIGH_SEV_SEC_IPS_OUT_DENY`) |
| `MA-ORG-39F184A9` | `GDC_NOC` | `SECURITY_POLICY` | `9` | Policy/firewall rule approval for denied outbound/inbound/IPS deny rules |
| `MA-ORG-98046BEE` | `Demo-SOC` | `AUTHORIZED_SCANNER` | `8` | Approved VAPT / security scanner IP schedule covering `PH_RULE_HEAVY_TCP_*_SCAN*` |
| `MA-ORG-F8DBEB08` | `Demo-SOC` | `AUTHORIZED_DNS_SERVER` | `8` | Approved authoritative/recursive DNS server list for `PH_RULE_EXCESS_DNS_QUERY` / `UNAUTH_DNS_QUERY` |
| `MA-ORG-93342357` | `GDC_NOC` | `AUTHORIZED_SCANNER` | `6` | Approved scanner register for `PH_RULE_HEAVY_TCP_PORT_SCAN` (incl. `#5590`, `#12333`) |
| `MA-ORG-CAAF06DD` | `Demo-SOC` | `MAINTENANCE_WINDOW` | `6` | Change/maintenance window register for outage (`#4317`, `#11002`) & VPN events |
| `MA-ORG-D38F85C8` | `Demo-SOC` | `CUSTOMER_EXCEPTION` | `4` | Customer exceptions for outside-country VPN / permitted protocols |
| `MA-ORG-9AC7019B` | `GDC_NOC` | `APPROVED_EXTERNAL_DESTINATION` | `4` | Approved external transfer destinations (`PH_RULE_LARGE_OUTBOUND_XFER*`) |
| `MA-ORG-E94EC13D` | `GDC_NOC` | `AUTHORIZED_DATA_TRANSFER` | `4` | Approved business bulk data-transfer workflows (`PH_RULE_LARGE_OUTBOUND_XFER*`) |
| `MA-ORG-042357A5` | `GDC_NOC` | `AUTHORIZED_DNS_SERVER` | `4` | Approved tenant DNS resolvers (`PH_RULE_EXCESS_DNS_QUERY` / `UNAUTH_DNS_QUERY`) |

### Remaining Scoped Requests (`14` Items, `1–2` Incidents Each)

- **`Demo-SOC`:** `MA-ORG-254B2E5B` (`APPROVED_CONFIG_CHANGE`, `2`), `MA-ORG-64C456BF` (`APPROVED_EXTERNAL_DESTINATION`, `2`), `MA-ORG-515FB40F` (`AUTHORIZED_DATA_TRANSFER`, `2`), `MA-ORG-9D5CF3ED` (`SECURITY_POLICY`, `2`), `MA-ORG-E1C2FA82` (`AUTHORIZED_SCANNER`, `2`), `MA-ORG-E4C051D4` (`APPROVED_EXTERNAL_DESTINATION`, `1`), `MA-ORG-80C5B6F4` (`AUTHORIZED_DATA_TRANSFER`, `1`), `MA-ORG-BF79BEA0` (`AUTHORIZED_SCANNER`, `1`)
- **`GDC_NOC`:** `MA-ORG-124E112F` (`AUTHORIZED_SCANNER`, `2`), `MA-ORG-CC443BB9` (`AUTHORIZED_SCANNER`, `2`), `MA-ORG-850B01D9` (`AUTHORIZED_DNS_SERVER`, `2`), `MA-ORG-CB56A314` (`APPROVED_EXTERNAL_DESTINATION`, `1`), `MA-ORG-A6CC35D0` (`AUTHORIZED_DATA_TRANSFER`, `1`), `MA-ORG-EB89E0D3` (`SECURITY_POLICY`, `1`)
- **Quarantined Ambiguous CMDB Devices (`4`):** Confirm tenant ownership before assignment for `172.26.26.200`, `172.26.26.31` (`onprem_supervisor.local` — plus `PENDING` proposal `b256ed57` on `Demo-SOC`), `172.26.26.41`, and `172.26.26.42`.

---

## Priority 2 (P0) — Rule Contract Re-Certification & Missing SIEM Exports (`27 + 4` P0 Rules)

1. **Re-certify the `6` semantically updated `V2` contracts (`24,016`+ incidents):**
   `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST`, `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT`, `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES`, `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST`, `PH_RULE_FGT_Config_Change`, `PH_RULE_ACCOUNT_LOCKOUT_SYSTEM` (invalidated from `CERTIFIED V2` to `HUMAN_APPROVAL_PENDING` due to `SEMANTIC_CONTRACT_HASH_CHANGED`).
2. **Certify remaining `21` deterministically verified `P0` contracts** in **Agent Intelligence Studio -> Rule Contracts**.
3. **Resolve the `4` Blocked `P0` Rules & `6` Unresolved H100 Dependencies (`Group@`):**
   - `PH_Rule_MISP_MalwareIP_Inbound` (`Group@PH_SYS_MAL_IP_MISP` export; currently non-blocking on MISP TP evaluation)
   - `PH_RULE_EXCESS_FAILED_LOGON_SERVER` (`Group@PH_SYS_DEVICE_Server`, `PH_SYS_EVENT_HostLogonFailure`, `PH_SYS_EVENT_MultipleHostLogonFailure`)
   - `PH_RULE_ANOMALY_SUCCESSFUL_LOGON` (`Group@PH_SYS_EVENT_HostLogonSuccess`)
   - `PH_RULE_IPS_SQL_INJECTION` (`Group@PH_SYS_EVENT_CodeInjectionExploit`)

---

## Priority 3 (P0/P1) — Missing Historical Raw Telemetry & Ground Truth Quality

1. **Restore Missing Raw SIEM Events (`24` H100 `db_events = 0` incidents + `2` missing `security.action` webfilter records):** Re-ingest full `incident_events` / raw FortiGate logs from authoritative FortiSIEM archive for unrecoverable `db_events=0` records (`5558`, `5595`, `14471`, `16133`, `16163`, etc.).
2. **Adjudicate Identical-Telemetry GT Conflicts:** Review documented GT pairs (`#6700` TP vs `#15166` FP; `#12450` TP vs 6 identical Advertising blocked `FP` cases; `#11002` TP vs `#4317`/`#6901`/`#7301` FP) under independent GT-3 quality audit.

---

## Priority 4 (P1) — Protected Pilot Gate & Release Sign-Off (AIS 4.3 Blocked)

- **Pilot Cohort (`AIS_3_3_PILOT_COHORT`, `40/40 GT0_UNREVIEWED`):** Complete independent blind dual-reviewer + third-reviewer GT-3 certification (`0/40` certified; untouched in AIS 4.2f).
- **Acceptance Threshold Approval (`MA-DEPLOY-DC0A2083`):** Explicitly sign off thresholds in Agent Intelligence Studio before any Cycle 5 / Pilot live gate execution.
- **Keep Disabled:** Operational verdict publication (`operational_verdict_publication_enabled=False`) must remain disabled until coverage (`>=70%`), yield (`>=63%`), and recall (`>=80%`) meet preregistered targets.
