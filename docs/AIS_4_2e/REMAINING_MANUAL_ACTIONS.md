# AIS 4.2e — Remaining Manual Actions (Human Decision Queue)

All machine-verifiable reconciliations, contract checks, FortiSIEM REST probes, telemetry snapshot recoveries, and live Mode B/C benchmarks are **complete**. Only genuinely human-owned governance decisions and external FortiSIEM exports remain:

1. **P0 Rule Contract Batch Certification (`31` Rules = `99.94%` Historical Incident Coverage):**
   - Certify the `31` P0 contracts (including the `5` reopened `MA-CERT-*` actions: `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST`, `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT`, `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES`, `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST`, `PH_RULE_FGT_Config_Change`) in **Agent Intelligence Studio -> Rule Contracts** (`batch-action`) after verifying each rule's semantic mapping and evidence requirements.
2. **Organizational Authorization Onboarding (`23` Deduplicated `MA-ORG-*` Actions):**
   - Provide authoritative supporting tickets/change records (`POST /api/ais32/org-context` / Studio Manual Action Center) across `Demo-SOC` and `GDC_NOC` for:
     - `AUTHORIZED_SCANNER` (`MA-ORG-98046BEE`, `MA-ORG-93342357`, `MA-ORG-E1C2FA82`, `MA-ORG-CC443BB9`, etc.)
     - `AUTHORIZED_DNS_SERVER` (`MA-ORG-F8DBEB08`, `MA-ORG-042357A5`, `MA-ORG-850B01D9`, etc.)
     - `SECURITY_POLICY` (`MA-ORG-3ED9F5AD`, `MA-ORG-A1E6E994`, etc.)
     - `AUTHORIZED_DATA_TRANSFER` / `APPROVED_EXTERNAL_DESTINATION` (`MA-ORG-E94EC13D`, `MA-ORG-9AC7019B`, `MA-ORG-515FB40F`, `MA-ORG-64C456BF`)
     - `APPROVED_CONFIG_CHANGE` / `MAINTENANCE_WINDOW` / `CUSTOMER_EXCEPTION` (`MA-ORG-254B2E5B`, `MA-ORG-CAAF06DD`, `MA-ORG-D38F85C8`)
3. **FortiSIEM UI Manual Group Exports (`6` H100 `Group@` Dependencies, Blocked on REST `403/404/406`):**
   - Export verified members from FortiSIEM `172.26.26.31` UI and upload via `POST /api/rules/dependencies/import-batch`:
     - `Group@PH_SYS_DEVICE_Server` (`CMDB > Groups > Device Groups`)
     - `Group@PH_SYS_EVENT_CodeInjectionExploit` (`Resources > Event Types > Groups`)
     - `Group@PH_SYS_EVENT_HostLogonFailure`
     - `Group@PH_SYS_EVENT_HostLogonSuccess`
     - `Group@PH_SYS_EVENT_MultipleHostLogonFailure`
     - `Group@PH_SYS_MAL_IP_MISP` (`Resources / CMDB Groups`)
4. **Maintenance Window / Raw Log Exports (DEV20 `#4317`, `#6901` & H100 `evs=0` Cases):**
   - Supply verified maintenance change tickets or collector recovery confirmations for log-stoppage alerts `#4317` / `#6901` (DEV20) and `#11002` / `#7301` (H100), and historical FortiSIEM raw event exports if still retained on archival storage for `#14259`, `#13947`, `#16135`, `#14263`, `#15554`.
5. **Pre-AIS 4.3 Intelligence Fixes & Pilot Certification (`AIS_3_3_PILOT_COHORT`):**
   - Keep `AIS_3_3_PILOT_COHORT` frozen (`40/40` `GT0_UNREVIEWED`) until blind GT-3 review (`40` items), pilot contracts (`4`), and H100 accuracy regressions (`#5558`/`#5595`, `#1107`, `#15570`, `#6700`) are remediated and re-validated.
