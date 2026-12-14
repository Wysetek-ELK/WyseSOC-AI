# Remaining Human Manual Actions (Actionable Queue)

Every open blocker below reflects an explicit human governance, authorization, or external FortiSIEM access requirement. Zero items were dismissed administratively.

## 1. Organizational Authorizations & Policy Approvals (`13` Open `MA-ORG-*` + `87` Review Queue Items)
**UI Navigation:** `Agent Intelligence Studio -> Organizational Intelligence -> Review Queue` (or `Manual Action Center -> ORGANIZATIONAL_AUTHORIZATION`)

| Action ID | Priority | Customer / Scope | Description | Required Evidence / Resolution |
|---|---|---|---|---|
| `MA-ORG-07EAFF6D` | P0 | `Tenant-Scoped` | [Demo-SOC] Onboard AUTHORIZED_SCANNER (9 incident(s)) | Upload change ticket / scanner allowlist / DNS server / vendor exception & approve via Batch Decision or Gap Prefill. |
| `MA-ORG-966448F4` | P0 | `Tenant-Scoped` | [Demo-SOC] Onboard AUTHORIZED_DNS_SERVER (8 incident(s)) | Upload change ticket / scanner allowlist / DNS server / vendor exception & approve via Batch Decision or Gap Prefill. |
| `MA-ORG-8F749D5F` | P0 | `Tenant-Scoped` | [Demo-SOC] Onboard MAINTENANCE_WINDOW (6 incident(s)) | Upload change ticket / scanner allowlist / DNS server / vendor exception & approve via Batch Decision or Gap Prefill. |
| `MA-ORG-8CE16BF8` | P0 | `Tenant-Scoped` | [GDC_NOC] Onboard AUTHORIZED_DATA_TRANSFER (5 incident(s)) | Upload change ticket / scanner allowlist / DNS server / vendor exception & approve via Batch Decision or Gap Prefill. |
| `MA-ORG-C1F63EB5` | P0 | `Tenant-Scoped` | [GDC_NOC] Onboard APPROVED_EXTERNAL_DESTINATION (5 incident(s)) | Upload change ticket / scanner allowlist / DNS server / vendor exception & approve via Batch Decision or Gap Prefill. |
| `MA-ORG-1E01E488` | P0 | `Tenant-Scoped` | [GDC_NOC] Onboard AUTHORIZED_SCANNER (4 incident(s)) | Upload change ticket / scanner allowlist / DNS server / vendor exception & approve via Batch Decision or Gap Prefill. |
| `MA-ORG-7274E4C2` | P0 | `Tenant-Scoped` | [Demo-SOC] Onboard CUSTOMER_EXCEPTION (4 incident(s)) | Upload change ticket / scanner allowlist / DNS server / vendor exception & approve via Batch Decision or Gap Prefill. |
| `MA-ORG-B61171F3` | P0 | `Tenant-Scoped` | [Demo-SOC] Onboard APPROVED_EXTERNAL_DESTINATION (3 incident(s)) | Upload change ticket / scanner allowlist / DNS server / vendor exception & approve via Batch Decision or Gap Prefill. |
| `MA-ORG-28D1971C` | P0 | `Tenant-Scoped` | [Demo-SOC] Onboard AUTHORIZED_DATA_TRANSFER (3 incident(s)) | Upload change ticket / scanner allowlist / DNS server / vendor exception & approve via Batch Decision or Gap Prefill. |
| `MA-ORG-E60BB4A9` | P0 | `Tenant-Scoped` | [GDC_NOC] Onboard AUTHORIZED_DNS_SERVER (3 incident(s)) | Upload change ticket / scanner allowlist / DNS server / vendor exception & approve via Batch Decision or Gap Prefill. |
| `MA-ORG-3F099E66` | P0 | `Tenant-Scoped` | [Demo-SOC] Onboard APPROVED_CONFIG_CHANGE (2 incident(s)) | Upload change ticket / scanner allowlist / DNS server / vendor exception & approve via Batch Decision or Gap Prefill. |
| `MA-ORG-376B0512` | P1 | `Tenant-Scoped` | [Demo-SOC] Approve/verify SECURITY_POLICY organizational authorization (39 record(s)) | Upload change ticket / scanner allowlist / DNS server / vendor exception & approve via Batch Decision or Gap Prefill. |
| `MA-ORG-86A211B7` | P1 | `Tenant-Scoped` | [GDC_NOC] Approve/verify SECURITY_POLICY organizational authorization (24 record(s)) | Upload change ticket / scanner allowlist / DNS server / vendor exception & approve via Batch Decision or Gap Prefill. |

## 2. Priority Rule Contract Certifications (`21` Pending P0 Contracts; `16` Batch-Eligible)
**UI Navigation:** `Agent Intelligence Studio -> Rule Intelligence -> Batch Certification (Priority Filter: P0)` (or `Manual Action Center -> RULE_CONTRACT_CERTIFICATION`, Priority `P0`)

- **Batch 1 (Ready Now — `16` P0 contracts):** All `16` equivalence groups satisfy `16/16` deterministic verification checks and have resolved dependencies (`PH_RULE_EXCESS_DNS_QUERY`, `PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY`, `PH_RULE_LARGE_OUTBOUND_XFER`, `PH_RULE_HEAVY_TCP_HOST_SCAN`, `PH_RULE_EXCESS_DENY_EXT_COUNTRY`, `PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY`, `PH_RULE_CLEARTEXT_PWD_OUTBOUND`, `PH_RULE_UNAUTH_DNS_QUERY`, `PH_RULE_EXCESS_DENY_SRC`, `PH_RULE_CS_SUSPICIOUS_ACTIVITY`, `PH_RULE_BOGON_TRAFFIC`, `PH_RULE_HEAVY_TCP_PORT_SCAN`, `PH_RULE_NO_LOGS_FROM_DEVICE`, `PH_RULE_HIGH_SEV_SEC_IPS_OUT_DENY`, `PH_RULE_NO_LOGS_VIA_AO`, `PH_RULE_ACCELOPS_COLLECTOR_DELAY`). Associating human certification auto-reconciles their `16` `MA-CERT-*` actions.
- **Individual Review (`5` P0 contracts):** Anomaly baseline rules (`PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT`, `PH_RULE_ANOMALY_DNS_DEST`, `PH_RULE_ANOMALY_DECREASING_EPS`, `PH_RULE_ANOMALY_TRAFFIC_DENIED_INBOUND_PORT`, `PH_RULE_ANOMALY_OUTBOUND_AGGR_DENY`).
- *(Zero manual certification needed for the remaining `3,826` zero-incident P3 rules unless future incidents occur on them.)*

## 3. External FortiSIEM Privileges & Raw Event / Dependency Export (`6` P0 `Group@` + `38` H100 Raw Events)
**UI Navigation:** `Manual Action Center -> FORTISIEM_DEPENDENCY_GAP` (and FortiSIEM Admin Console / Offline Importer)
- Provision read-only event & group-export privileges on FortiSIEM `172.26.26.31` (or supply offline FortiSIEM XML/CSV export via `POST /api/rules/dependencies/validate-offline`) for the `6` H100 P0 groups (`Group@PH_SYS_MAL_IP_MISP` [`17`], `PH_SYS_DEVICE_Server`, `PH_SYS_EVENT_HostLogonFailure`, `PH_SYS_EVENT_MultipleHostLogonFailure`, `PH_SYS_EVENT_HostLogonSuccess`, `PH_SYS_EVENT_CodeInjectionExploit`) and the `38` H100 `PERMISSION_DENIED` (`db_events=0`) triggering-event windows.

## 4. Independent Evaluation & Pilot Certification (Dataset Governance)
**UI Navigation:** `Agent Intelligence Studio -> Ground Truth Certification`
- Blind human GT-3 certification of frozen unseen holdout **`AIS_4_2_INDEPENDENT_HOLDOUT`** (`150` incidents, `17` rules) before running unseen evaluation.
- Protected **`AIS_3_3_PILOT_COHORT`** (`40/40` `GT0_UNREVIEWED`, `0` LLM exposures) and **`operational_verdict_publication_enabled=False`** (`DEPLOYMENT_APPROVAL`) remain locked until all AIS 4.2/4.3 gates pass.
