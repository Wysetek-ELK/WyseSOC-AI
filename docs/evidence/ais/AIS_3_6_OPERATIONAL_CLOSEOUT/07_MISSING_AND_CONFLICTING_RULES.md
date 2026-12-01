# 07 — Missing Custom Rules & Intra-File XML Conflicts

## 1. Three Missing Custom Rules (`metadata_only_rules = 3`)

| Rule ID | Incidents | `source_type` | `parse_status` | Live Inspection Detail | Impact on Protected Pilot |
|---|---:|---|---|---|---|
| `Prisma_SASE_Suspicious_File_Threat_Detection_` | 10 | `UNKNOWN` | `UNPARSED` | Non-XML incident-synced stub containing formatted `Pattern: Filter_1` text, missing authoritative FortiSIEM XML export. | **0** pilot incidents |
| `Permitted_Traffic_from_MISP_Malware_IP_List_3_27_2026` | 0 | `UNKNOWN` | `UNPARSED` | Empty `pattern_logic` (`""`). Owner deleted or did not export custom rule XML. | **0** pilot incidents |
| `No_logs_from_a_device_testing` | 0 | `UNKNOWN` | `UNPARSED` | Test stub containing `pattern_logic='{"jobName":"Windows Collector"}'`. | **0** pilot incidents |

## 2. Five Intra-File XML `eventType` Conflicts (`11` Elements Across `Rule (11/15/20).xml`)

Direct XML diff verification confirms these are **not corrupted duplicates**, but rather distinct FortiSIEM rules or OS log-source variants whose `<IncidentFire>` element shares the same `eventType`:

1. **`PH_RULE_Rclone_Config_File_Creation`** — Two distinct rules (`Windows: Rclone Config File Creation` vs `Windows: .RDP File Created By Uncommon Application`) firing the same incident `eventType`.
2. **`PH_RULE_Invoke_Obfuscation_Obfuscated_IEX_Invocation`** — Split across 3 Windows telemetry source variants (`Win-Security-4697`, `Win-Sysmon-1`, `Win-System-7045`).
3. **`PH_RULE_Invoke_Obfuscation_STDIN_Launcher`** — Split across Windows Telemetry source variants (`Win-Security-4697`, `Win-Sysmon-1`, `Win-System-7045`).
4. **`PH_RULE_Invoke_Obfuscation_VAR_Launcher`** — Split across Windows Telemetry source variants (`Win-Security-4697`, `Win-Sysmon-1`, `Win-System-7045`).
5. **`PH_RULE_WMI_Persistence`** — Split across `Win-WMI-Activity` and `Win-Security-4662`.

- **DB / Pilot / Dev-6 Incident Impact:** **`0`** database incidents, **`0`** pilot incidents, **`0`** dev-6 incidents.
- **Required Owner Action:** Confirm custom exports for the 3 missing rules and clarify variant consolidation/composite keying before importing the 5 conflict definitions.
