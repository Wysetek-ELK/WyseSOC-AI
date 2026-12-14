# Remaining Manual Actions & Exact UI Navigation (AIS 4.2h)

Reconciled live on Server 1 (`172.26.41.240`) after `POST /api/ais32/manual-actions/reconcile?persist=true`:
- **Total Items Tracked:** `1,519` (`1,451` `OPEN`, `68` `AUTO_RESOLVED` covering `24,075` incidents)
- **Open by Priority:** `P0 = 39`, `P1 = 191`, `P2 = 3`, `P3 = 1,218`

---

## 1. Priority P0 Actions Ready for Immediate Human Review (39 Open)

### A. Rule Contract Certification (`19` Pending Review + `4` Blocked P0 Rules)
- **UI Navigation:** `/agent-intelligence-studio` -> **Rule Contracts & Batch Cert** tab -> **Priority Certification Queue (`P0`)**
- **Actionable Items:**
  - **14 batch-eligible P0 contracts (`216` incidents):** Use **Select All Eligible (Active Filter)** -> click **Certify Selected** -> enter review notes in confirmation dialog -> confirm (`98.53% -> 99.42%` incident-weighted coverage).
  - **5 P0 contracts requiring individual review (`122` incidents):** Review rule AST & statistical thresholds individually before approving.
  - **4 P0 contracts `BLOCKED` (`20` incidents):** Resolve upstream `Group@` dependencies / missing XML first.

### B. Consolidated Organizational Authorization Gaps (`13` `MA-ORG-*` Open Actions: `11` P0 + `2` P1)
- **UI Navigation:** `/agent-intelligence-studio` -> **Organizational Context Registry** -> **Review Queue (`?subview=review_queue`)**
- **11 P0 Onboarding Actions:**
  1. `MA-ORG-07EAFF6D` (`Demo-SOC`) — `AUTHORIZED_SCANNER` (`9` incidents)
  2. `MA-ORG-966448F4` (`Demo-SOC`) — `AUTHORIZED_DNS_SERVER` (`8` incidents)
  3. `MA-ORG-8F749D5F` (`Demo-SOC`) — `MAINTENANCE_WINDOW` (`6` incidents)
  4. `MA-ORG-8CE16BF8` (`GDC_NOC`) — `AUTHORIZED_DATA_TRANSFER` (`5` incidents)
  5. `MA-ORG-C1F63EB5` (`GDC_NOC`) — `APPROVED_EXTERNAL_DESTINATION` (`5` incidents)
  6. `MA-ORG-1E01E488` (`GDC_NOC`) — `AUTHORIZED_SCANNER` (`4` incidents)
  7. `MA-ORG-7274E4C2` (`Demo-SOC`) — `CUSTOMER_EXCEPTION` (`4` incidents)
  8. `MA-ORG-B61171F3` (`Demo-SOC`) — `APPROVED_EXTERNAL_DESTINATION` (`3` incidents)
  9. `MA-ORG-28D1971C` (`Demo-SOC`) — `AUTHORIZED_DATA_TRANSFER` (`3` incidents)
  10. `MA-ORG-E60BB4A9` (`GDC_NOC`) — `AUTHORIZED_DNS_SERVER` (`3` incidents)
  11. `MA-ORG-3F099E66` (`Demo-SOC`) — `APPROVED_CONFIG_CHANGE` (`2` incidents)
- **2 P1 Technical Permission Verification Batches (`63` `SECURITY_POLICY` proposals):**
  1. `MA-ORG-376B0512` (`Demo-SOC`, `39` records) — Use tenant group `Demo-SOC` -> **Select Compatible** -> review evidence preview / edit scope -> **Approve Selected**.
  2. `MA-ORG-86A211B7` (`GDC_NOC`, `24` records) — Use tenant group `GDC_NOC` -> **Select Compatible** -> review evidence preview / edit scope -> **Approve Selected**.

### C. FortiSIEM External Access / Dependency & Evidence Gaps (`197` Items in `REQUIRES_EXTERNAL_FORTISIEM_ACCESS`)
- **UI Navigation:** `/detection-intelligence` (Dependencies & Imports) and `/agent-intelligence-studio?tab=overview&subview=manual_actions`
- **6 Remaining `Group@` Dependencies (`MA-DEP-*`, including `MA-DEP-1DA57262` at P0):** Export manually from FortiSIEM Supervisor UI (`CMDB > Groups > Device Groups` and `Resources > Event Types > Groups` / `MISP IP list`) for `PH_SYS_DEVICE_Server`, `PH_SYS_EVENT_HostLogonFailure`, `PH_SYS_EVENT_MultipleHostLogonFailure`, `Group@PH_SYS_EVENT_HostLogonSuccess`, `PH_SYS_EVENT_CodeInjectionExploit`, `PH_SYS_MAL_IP_MISP`, then import via `POST /api/rules/dependencies/import-batch`.
- **2 Remaining Missing H100 Incident Raw-Event Records (`MA-EVID-1D86A439` Demo-SOC, `MA-EVID-6019B9A8` GDC_NOC; H100 IDs `15554`, `10721`):** Supervisor returned `HTTP 400 Could not find this incident` (purged/aged out on FortiSIEM); supply archival FortiSIEM export if retained externally or mark permanently irrecoverable.

### D. Remaining Lower-Priority / Evidence / Deployment Items
- **Additional Evidence / Semantics (`22` items, `REQUIRES_ADDITIONAL_EVIDENCE`):** Includes `11` `UNSUPPORTED_RULE_SEMANTICS` rules requiring authoritative XML import or semantic mapping (`/detection-intelligence`).
- **Deployment Approval (`1` `DEPLOYMENT_APPROVAL`):** AIS 4.3 production rollout remains strictly `BLOCKED` until AIS 4.3 acceptance thresholds and certification gates pass.
