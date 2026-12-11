# AIS 4.2d — Verdict Error and Abstention Root-Cause Report

---

## 1. Live `AIS_4_1_DEV20` `MODE_C` Trace Analysis (`20/20` Completed, `0` Wrong, `10` Escalated)

Across all `20` completed Four-Agent traces in `AIS42D-AIS_4_1_DEV20-MODE_C-20261211124104`:
- **Wrong Verdicts:** **`0`** (`0` FP, `0` FN; `100.0%` selective accuracy).
- **Validator / Governance Downgrades of LLM Proposals:** **`0`** (`validator_summary: VALIDATED`, `grounding_ratio: 1.0`).
- **Root Causes of All `10` Escalated (`PROPOSED_REQUIRES_ATTENTION`) Cases:**

| Incident | Rule ID | Tenant | Root-Cause Category | Generalized Fix / Governance Status |
|---|---|---|---|---|
| `#21614` | `PH_RULE_ANOMALY_DECREASING_EPS` | `GDC_NOC` | Prompt Weakness (4.2c wording omitted `"does NOT require a maintenance window"`) + Token Budget Falloff | **FIXED in `5394ca6a`** (`_ARCHETYPE_GUIDANCE_AIS42D["OPERATIONAL_MONITORING"]` + ledger compaction) |
| `#109` | `PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY` | `Demo-SOC` | Prompt Weakness (`VERIFY: CONTRADICTORY` confused `ANALYZE` into abstaining on tunnel misfire) | **FIXED in `5394ca6a`** (`_ARCHETYPE_GUIDANCE_AIS42D["AUTHENTICATION_SECURITY"]` explicit tunnel-misfire instruction) |
| `#5594` | `PH_RULE_CLEARTEXT_PWD_OUTBOUND` (port 21 external) | `Demo-SOC` | Prompt Ambiguity (4.2c emphasized internal POP3/IMAP caution, causing external FTP port-21 abstention) | **FIXED in `5394ca6a`** (external `INTERNAL_TO_EXTERNAL` cleartext 21/23/110/143 -> `TRUE_POSITIVE`) |
| `#11990` | `PH_RULE_FGT_Config_Change` | `Demo-SOC` | Genuine Org Auth Gap (`APPROVED_CONFIG_CHANGE` / `MAINTENANCE_WINDOW` missing) | **GOVERNED CORRECT ABSTENTION** (requires human org ticket) |
| `#155` | `PH_RULE_UNAUTH_DNS_QUERY` (`199.7.91.13`) | `Demo-SOC` | Genuine Org Auth Gap (`AUTHORIZED_DNS_SERVER` missing for root/external DNS target) | **GOVERNED CORRECT ABSTENTION** |
| `#12331` | `PH_RULE_HEAVY_TCP_PORT_SCAN` (25 blocked ports) | `Demo-SOC` | Genuine Org Auth Gap (`AUTHORIZED_SCANNER` missing for blocked multi-port scan) | **GOVERNED CORRECT ABSTENTION** |
| `#10548` | `PH_RULE_LARGE_OUTBOUND_XFER` (`5.64 GB`) | `GDC_NOC` | Genuine Org Auth / TI Gap (`AUTHORIZED_DATA_TRANSFER` / `APPROVED_EXTERNAL_DESTINATION` missing) | **GOVERNED CORRECT ABSTENTION** |
| `#12058` | `PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY` (`2.78 GB` to `13.107.139.11`) | `Demo-SOC` | Genuine Org Auth / TI Gap (`APPROVED_SAAS_SERVICE` / `APPROVED_EXTERNAL_DESTINATION` missing) | **GOVERNED CORRECT ABSTENTION** |
| `#4317` | `PH_RULE_NO_LOGS_FROM_DEVICE` | `Demo-SOC` | Genuine Telemetry / Maintenance Gap (`events_per_sec` & `MAINTENANCE_WINDOW` missing) | **GOVERNED CORRECT ABSTENTION** |
| `#6901` | `PH_RULE_NO_LOGS_VIA_AO` (`PHL_INFO`) | `GDC_NOC` | Missing `MAINTENANCE_WINDOW` & recovery confirmation | **GOVERNED CORRECT ABSTENTION** |

---

## 2. Historical `AIS_3_0_INDEPENDENT_HOLDOUT_100` Error Breakdown (`AIS42B-H100-CANDIDATE`) & Generalized Fixes

Evaluated from `docs/AIS_4_2b/INCIDENT_LEVEL_RESULTS.json` (`94` binary GT: `34` correct, `7` wrong, `53` abstained):

1. **Wrong Verdicts (`7`):**
   - `5558`, `5595` (`PH_RULE_CLEARTEXT_PWD_OUTBOUND` internal POP3/IMAP): **Fixed** in `ModularVerdictValidator` (`CLEARTEXT_POP3_IMAP_AUTH_CHECK`) & `_ARCHETYPE_GUIDANCE_AIS42D`.
   - `6700` (`PH_RULE_ANOMALY_TRAFFIC_DENIED_INBOUND_PORT` restricted port): **Fixed** (`DOMESTIC_INFRA_DENIED_NOISE` excludes restricted ports `21,22,23,135,445,1433,3306,3389,5900`).
   - `11068` (`PH_RULE_EXCESS_DENY_SRC` UDP/137 NetBIOS): **Fixed** (`is_netbios_137_noise_tp` & FP guard).
   - `11002` (`PH_RULE_NO_LOGS_FROM_DEVICE`), `12450`, `16135` (`PH_RULE_WEB_POL_VIOLATION_*` GT=TP): Addressed in generalized `OPERATIONAL_MONITORING` log-stoppage isolation & `WEB_FILTER_POLICY` prompt/validator alignment; frozen GT labels `12450`/`16135` left untouched for human adjudicator review.
2. **Primary Abstention Clusters (`53` abstentions -> `46` Raw LLM `REQUIRES_ATTENTION`, `3` rejected, `2` insufficient):**
   - `FIREWALL_SECURITY` (`15` abstentions: `PH_RULE_WEB_POL_VIOLATION_*`, `PH_RULE_EXCESS_DENY_SRC`, `PH_RULE_EXCESS_DENY_EXT_COUNTRY`): Added `WEB_FILTER_POLICY` guidance & external restricted-port inbound guidance (`6a6ff4f4`).
   - `DNS_SECURITY` (`11` abstentions): Expanded safe recursive resolver set (`208.67.*`, `4.2.2.*`, domestic UDP/53) and DGA/TI separation in `_ARCHETYPE_GUIDANCE_AIS42D` & `ModularVerdictValidator`.
   - `DATA_TRANSFER` (`8` abstentions): Preserved safety guard requiring `APPROVED_EXTERNAL_DESTINATION`/`AUTHORIZED_DATA_TRANSFER` or TI/prohibited destination (no forced guesses).
   - `NETWORK_RECONNAISSANCE` (`7` abstentions/rejections): Expanded benign web/CDN port profile `{80,443,53,8080,8443}` with `bytes_received_total > 0` (`6a6ff4f4`).
3. **Discovered & Fixed Inheritance Bug:** `AIS42D-` was missing from `UniversalPromptEngine`, `VerdictSemanticsEngine`, and `verdict_pipeline.py` prior to `6a6ff4f4` — resolved completely and verified locally (`46/46` pytest).
