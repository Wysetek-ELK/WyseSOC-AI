# AIS 4.2f — Verified Authorization Onboarding & Evidence Recovery Report

**Status:** Machine-Verifiable Inventory Reconciled; Explicit Human Authorizations Still Required (`0` Fabricated Approvals)  
**Cohorts Audited:** `AIS_4_1_DEV20`, `AIS_3_0_INDEPENDENT_HOLDOUT_100` (`AIS_3_3_PILOT_COHORT` untouched at `40/40 GT0_UNREVIEWED`)

---

## 1. Organizational Authorization Onboarding & Discovery (`MA-ORG-*`)

Read-only discovery via `POST /api/ais32/org-context/discover` (across `AIS_4_1_DEV20` and `AIS_3_0_INDEPENDENT_HOLDOUT_100`) and Manual Action Center reconciliation (`POST /api/ais32/manual-actions/reconcile?persist=true`) verified the following authoritative state in PostgreSQL:

- **Existing Approved Non-Authorizing Inventory:** `36` `APPROVED` / `VERIFIED` records categorized strictly as `VERIFIED_INVENTORY` (`ASSET_INVENTORY`, `INTERNAL_IP_RANGE`, `NETWORK_ZONE`). Per AIS 4.2e/4.2f policy, inventory records **never** grant activity authorization.
- **New Read-Only Proposals Created:** `1` new `PENDING` / `PROPOSED` tenant-isolated `ASSET_INVENTORY` proposal (`Reporting Device 172.26.26.31` for `Demo-SOC`, incident `15482`, `grants_authorization=False`); `34` duplicate inventory/LAN candidates across `DEV20` (`15`) and `H100` (`19`) were skipped cleanly without duplication.
- **Ambiguous Ownership Quarantined (`4` CMDB devices):** `172.26.26.200` (`HOST-172.26.26.200`), `172.26.26.31` (`onprem_supervisor.local`), `172.26.26.41` (`onpremworker1.local`), and `172.26.26.42` (`onpremworker2.local`) carry `raw_organization="GLOBAL"` in FortiSIEM CMDB and remain quarantined from tenant auto-assignment.
- **Expanded Gap Coverage (`DENIED` / `CLEARTEXT` Rules):** Updated `discover_proposed_context_for_cohort()` in [organizational_context_service.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py) to surface `SECURITY_POLICY` authorization requirements for `DENIED` and `CLEARTEXT` rules (`PH_RULE_ANOMALY_TRAFFIC_DENIED_*`, `PH_RULE_EXCESS_DENY_*`, `PH_RULE_HIGH_SEV_SEC_IPS_OUT_DENY`, `PH_RULE_CLEARTEXT_PWD_OUTBOUND`), and bounded `ManualActionItem.dedup_key` to `128` characters in [manual_action_center_service.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py).
- **Consolidated `MA-ORG-*` Queue:** `27` total tracked `ORGANIZATIONAL_AUTHORIZATION` actions: `24` `OPEN` tenant-isolated items (`Demo-SOC` and `GDC_NOC`) and `3` superseded legacy buckets (`MA-ORG-3ED9F5AD`, `MA-ORG-A1E6E994`, `MA-ORG-B71A1039`) cleanly transitioned to `AUTO_RESOLVED` after rule-scope consolidation. Zero `APPROVED` `EXPLICIT_AUTHORIZATION` records were fabricated.

### Consolidated Open Human Authorization Requirements (`24` Items)

| Action ID | Tenant | Policy / Context Type | Incident Impact | Scope / Evidence Required |
|---|---|---|---:|---|
| `MA-ORG-3FB6D2E8` | `Demo-SOC` | `SECURITY_POLICY` | `12` | Inbound/outbound denied & IPS deny rules |
| `MA-ORG-39F184A9` | `GDC_NOC` | `SECURITY_POLICY` | `9` | Denied outbound/inbound traffic & IPS deny policies |
| `MA-ORG-98046BEE` | `Demo-SOC` | `AUTHORIZED_SCANNER` | `8` | `PH_RULE_HEAVY_TCP_*_SCAN*` approved scanner IPs |
| `MA-ORG-F8DBEB08` | `Demo-SOC` | `AUTHORIZED_DNS_SERVER` | `8` | `PH_RULE_EXCESS_DNS_QUERY`, `PH_RULE_UNAUTH_DNS_QUERY` |
| `MA-ORG-93342357` | `GDC_NOC` | `AUTHORIZED_SCANNER` | `6` | `PH_RULE_HEAVY_TCP_PORT_SCAN` (incl. `5590`, `12333`) |
| `MA-ORG-CAAF06DD` | `Demo-SOC` | `MAINTENANCE_WINDOW` | `6` | Device outage & VPN maintenance windows |
| `MA-ORG-D38F85C8` | `Demo-SOC` | `CUSTOMER_EXCEPTION` | `4` | VPN outside-country / customer policy exceptions |
| `MA-ORG-9AC7019B` | `GDC_NOC` | `APPROVED_EXTERNAL_DESTINATION` | `4` | Approved external transfer endpoints |
| `MA-ORG-E94EC13D` | `GDC_NOC` | `AUTHORIZED_DATA_TRANSFER` | `4` | Approved high-volume outbound transfer schedules |
| `MA-ORG-042357A5` | `GDC_NOC` | `AUTHORIZED_DNS_SERVER` | `4` | Approved internal/recursive DNS resolvers |
| Remaining `14` items | `Demo-SOC` / `GDC_NOC` | `APPROVED_CONFIG_CHANGE`, `APPROVED_EXTERNAL_DESTINATION`, `AUTHORIZED_DATA_TRANSFER`, `AUTHORIZED_SCANNER`, `AUTHORIZED_DNS_SERVER`, `SECURITY_POLICY` | `1–2` each | Exact per-rule / per-host scopes enumerated in `REMAINING_MANUAL_ACTIONS.md` |

---

## 2. Unresolved Benchmark Dependencies (`6` H100 `Group@` Items)

Inspection of `GET /api/ais32/cohorts/AIS_3_0_INDEPENDENT_HOLDOUT_100/context-dependency-gaps`, `docs/FSD_1_0/UNRESOLVED_DEPENDENCIES.json`, and FortiSIEM CMDB/API discovery confirms that out of `26` H100 rule dependencies, `20` are resolved (`18` authoritative XML/group exports + `2` CMDB-inferred) and the following **`6` remain permanently `UNRESOLVED` (`0` members)** without supervisor UI/privileged export:

| Dependency Identifier | Type | Referenced H100 Incidents | Recoverable Without Privileged Supervisor Access? | Runtime Impact Under AIS 4.2f |
|---|---|---|---:|---|
| `Group@PH_SYS_DEVICE_Server` | `DEVICE_GROUP` | `880` (`GT=TP`) | No (absent from FSD 1.0/1.1 exports; FortiSIEM REST returns `403/404/406`) | **Non-blocking for `#880`**: telemetry confirms repeated failed logons -> `#880` recovered **`TRUE_POSITIVE`** |
| `Group@PH_SYS_EVENT_HostLogonFailure` | `EVENT_GROUP` | `880` (`GT=TP`) | No | Telemetry (`PH_AUDIT_USER_LOGIN_FAILURE`) suffices -> `#880` **`TRUE_POSITIVE`** |
| `Group@PH_SYS_EVENT_MultipleHostLogonFailure` | `EVENT_GROUP` | `880` (`GT=TP`) | No | Telemetry suffices -> `#880` **`TRUE_POSITIVE`** |
| `Group@PH_SYS_EVENT_CodeInjectionExploit` | `EVENT_GROUP` | `1007` | No | Fails closed when `CodeInjectionExploit` membership is required without TI |
| `Group@PH_SYS_EVENT_HostLogonSuccess` | `EVENT_GROUP` | `6552` (`GT=INCONCLUSIVE`) | No | Properly escalated (`REQUIRES_ATTENTION`) |
| `Group@PH_SYS_MAL_IP_MISP` | `REFERENCE_LIST` | `13002`, `8601`, `9069` (`GT=TP`) | Partial (SIEM already matched MISP rule; watchlist content unexported) | **Non-blocking**: all `3/3` (`13002`, `8601`, `9069`) pass as **`TRUE_POSITIVE`** |

Prior unsuccessful FortiSIEM REST probes (`403/404/406` documented in AIS 4.2e) were **not** repeated.

---

## 3. Missing Raw Events & Operational Maintenance Evidence (`4317`, `6901`, `11002`, `7301`)

Inspection of `EvidencePreservationSnapshot` (`GET /api/ais32/evidence-preservation/{id}`) established the exact telemetry vs context state:

- **`4317` (`PH_RULE_NO_LOGS_FROM_DEVICE`, `Demo-SOC`, `DEV20 GT=FP`)** & **`11002` (`PH_RULE_NO_LOGS_FROM_DEVICE`, `H100 GT=TP`)**: Both have `evidence_availability_status = "EVIDENCE_PRESENT"` (`raw_event_count = 1`), containing a **single `PH_DEV_MON_LOG_DEVICE_DELAY_HIGH` alert-notice meta-event** with zero crash/stoppage error logs and zero authoritative `MAINTENANCE_WINDOW` or subsequent recovery records.
- **`6901` (`PH_RULE_NO_LOGS_VIA_AO`, `GDC_NOC`, `DEV20 GT=FP`)** & **`7301` (`PH_RULE_NO_LOGS_VIA_AO`, `H100 GT=FP`)**: Both contain a **single `PH_DEV_MON_LOG_ALL_DEVICE_DELAY_HIGH` collector-delay notice** (`raw_event_count = 1`) with identical ambiguity (same telemetry, opposite GT between `11002` `TP` and `4317`/`6901`/`7301` `FP`). AIS 4.2f refuses to guess and routes all 4 to `REQUIRES_ATTENTION`.
- **Irreducible Missing-Event Cohort (`H100` `db_events = 0` & Missing Action Fields):** Across H100 (`N=94` binary), `24` incidents have `db_events = 0` (trigger payload summary only, raw SIEM events purged/unarchived) and `2` additional webfilter incidents (`16133`, `16163`) lack `security.action` alongside identical `TP` case `16135`. Without FortiSIEM historical archive restoration, those gaps represent **permanently unavailable telemetry** rather than recoverable pipeline failures.
