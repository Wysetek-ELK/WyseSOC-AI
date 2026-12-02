# AIS 4.1 Cycle 0 — Verdict Error Analysis & Root Cause Report

- **Run Key**: `AIS41-C0-DEV20-20261202T070513Z`
- **Cohort**: `AIS_4_1_DEV20` (20 incidents, 20 distinct rules, 10 Demo-SOC / 10 GDC_NOC)
- **Model**: `Qwen/Qwen3-14B-AWQ` (`LIVE_SERVER2_VLLM`, max_model_len=`8192`)
- **Runtime Baseline Commit**: `b26f15b36d32cf7b4440f376152f80ad13bf2828`

> `*` in `Human Sufficiency` denotes a documented ground-truth quality concern or metadata contradiction (`8531`, `12331`, `10548`, `12058`). Original owner reviews are preserved unmodified.

## 1. Mandatory 20-Incident Comparison Table

| Incident ID | Rule Name | Human Det. | Human Verdict | Human Suff. | Mode A Raw | Mode B Raw | Mode C Governed | Mode A Agree | Mode B Agree | Mode C Agree | Grounding / Unsupported | Primary Error |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 155 | End User DNS Queries to Unauthorized DNS S | MATCHED | FALSE_POSITIVE | SUFFICIENT | ANALYST_REVIEW | ANALYST_REVIEW | ANALYST_REVIEW | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | A:gr=0.5, B:gr=1.0, C_unsup=0 | E17 |
| 8531 | Traffic to bogon networks | MATCHED | FALSE_POSITIVE | SUFFICIENT* | ANALYST_REVIEW | ANALYST_REVIEW | ANALYST_REVIEW | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | A:gr=1.0, B:gr=1.0, C_unsup=0 | E22 |
| 6901 | No logs from any device via Collector/Work | MATCHED | FALSE_POSITIVE | SUFFICIENT | FALSE_POSITIVE | TRUE_POSITIVE | ANALYST_REVIEW | CORRECT | INCORRECT | INCORRECT_ABSTENTION | A:gr=1.0, B:gr=0.5, C_unsup=0 | E15 |
| 4317 | No logs from a device | MATCHED | FALSE_POSITIVE | SUFFICIENT | FALSE_POSITIVE | ANALYST_REVIEW | ANALYST_REVIEW | CORRECT | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | A:gr=0.667, B:gr=1.0, C_unsup=0 | E15 |
| 12440 | Sudden Increase In DNS Requests From A Spe | MATCHED | FALSE_POSITIVE | SUFFICIENT | ANALYST_REVIEW | ANALYST_REVIEW | NOT_ISSUED | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | A:gr=1.0, B:gr=1.0, C_unsup=0 | E20 |
| 5594 | Outbound insecure protocol traffic from no | MATCHED | TRUE_POSITIVE | SUFFICIENT | ANALYST_REVIEW | ANALYST_REVIEW | ANALYST_REVIEW | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | A:gr=1.0, B:gr=0.5, C_unsup=0 | E13 |
| 109 | Successful VPN Logon From Outside My Count | MATCHED | FALSE_POSITIVE | SUFFICIENT | FALSE_POSITIVE | ANALYST_REVIEW | ANALYST_REVIEW | CORRECT | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | A:gr=0.667, B:gr=1.0, C_unsup=0 | E07 |
| 12331 | Heavy TCP Port Scan: Single Destination | MATCHED | FALSE_POSITIVE | SUFFICIENT* | ANALYST_REVIEW | TRUE_POSITIVE | ANALYST_REVIEW | INCORRECT_ABSTENTION | INCORRECT | INCORRECT_ABSTENTION | A:gr=1.0, B:gr=1.0, C_unsup=0 | E22 |
| 13445 | Sudden Increase In Firewall Denied Outboun | MATCHED | FALSE_POSITIVE | SUFFICIENT | ANALYST_REVIEW | ANALYST_REVIEW | NOT_ISSUED | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | A:gr=1.0, B:gr=1.0, C_unsup=0 | E20 |
| 11990 | FortiGate: Config Change Detected | MATCHED | TRUE_POSITIVE | SUFFICIENT | FALSE_POSITIVE | ANALYST_REVIEW | ANALYST_REVIEW | INCORRECT | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | A:gr=0.667, B:gr=0.5, C_unsup=0 | E13 |
| 18988 | Excessive Denied Connections From An Exter | MATCHED | TRUE_POSITIVE | SUFFICIENT | ANALYST_REVIEW | TRUE_POSITIVE | ANALYST_REVIEW | INCORRECT_ABSTENTION | CORRECT | INCORRECT_ABSTENTION | A:gr=1.0, B:gr=1.0, C_unsup=0 | E19 |
| 8562 | Heavy TCP Host Scan | MATCHED | FALSE_POSITIVE | SUFFICIENT | ANALYST_REVIEW | ANALYST_REVIEW | ANALYST_REVIEW | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | A:gr=1.0, B:gr=0.5, C_unsup=0 | E17 |
| 22284 | Website access policy violation: Same Sour | MATCHED | FALSE_POSITIVE | SUFFICIENT | FALSE_POSITIVE | TRUE_POSITIVE | ANALYST_REVIEW | CORRECT | INCORRECT | INCORRECT_ABSTENTION | A:gr=0.667, B:gr=0.5, C_unsup=0 | E15 |
| 5530 | Website access policy violation: Same Sour | MATCHED | FALSE_POSITIVE | SUFFICIENT | FALSE_POSITIVE | TRUE_POSITIVE | ANALYST_REVIEW | CORRECT | INCORRECT | INCORRECT_ABSTENTION | A:gr=1.0, B:gr=1.0, C_unsup=0 | E15 |
| 6562 | Website access policy violation: Multiple  | MATCHED | FALSE_POSITIVE | SUFFICIENT | FALSE_POSITIVE | TRUE_POSITIVE | ANALYST_REVIEW | CORRECT | INCORRECT | INCORRECT_ABSTENTION | A:gr=0.333, B:gr=0.5, C_unsup=0 | E15 |
| 12942 | Heavy TCP Host Scan On Fixed Port | MATCHED | FALSE_POSITIVE | SUFFICIENT | ANALYST_REVIEW | ANALYST_REVIEW | ANALYST_REVIEW | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | A:gr=1.0, B:gr=1.0, C_unsup=0 | E17 |
| 18092 | Excessive End User DNS Queries | MATCHED | FALSE_POSITIVE | SUFFICIENT | ANALYST_REVIEW | ANALYST_REVIEW | NOT_ISSUED | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | A:gr=1.0, B:gr=0.5, C_unsup=0 | E20 |
| 10548 | Large Outbound Transfer | MATCHED | INCONCLUSIVE | SUFFICIENT* | ANALYST_REVIEW | ANALYST_REVIEW | ANALYST_REVIEW | CORRECT_ABSTENTION | CORRECT_ABSTENTION | CORRECT_ABSTENTION | A:gr=1.0, B:gr=0.5, C_unsup=0 | NONE |
| 12058 | Large Outbound Transfer To Outside My Coun | MATCHED | INCONCLUSIVE | SUFFICIENT* | ANALYST_REVIEW | ANALYST_REVIEW | ANALYST_REVIEW | CORRECT_ABSTENTION | CORRECT_ABSTENTION | CORRECT_ABSTENTION | A:gr=1.0, B:gr=0.5, C_unsup=0 | NONE |
| 21614 | Sudden Decrease in Reported Events From A  | MATCHED | FALSE_POSITIVE | SUFFICIENT | ANALYST_REVIEW | ANALYST_REVIEW | NOT_ISSUED | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | INCORRECT_ABSTENTION | A:gr=1.0, B:gr=1.0, C_unsup=0 | E20 |

## 2. Structural Pipeline Failures Observed Across Modes

1. **Mode B Prompt & Archetype FP-to-TP Coercion (`E15`, 5/6 Mode B definitive verdicts wrong)**:
   - `UNIVERSAL_BASE_POLICY_V32` (`universal_prompt_engine.py`) and `VerdictSemanticsEngine` (`FIREWALL_SECURITY`, `OPERATIONAL_MONITORING`) instruct the LLM that blocked/denied perimeter or policy-violating traffic without verified organizational authorization should be classified `TRUE_POSITIVE`, and that confirmed `OPERATIONAL_MONITORING` alerts are `TRUE_POSITIVE`.
   - With `0` organizational context records in the DB, Mode B flipped 5 owner-labeled `FALSE_POSITIVE` incidents (`6901`, `12331`, `22284`, `5530`, `6562`) to `TRUE_POSITIVE` and achieved **0/15 (0.00%) FP Recall** (vs. Mode A's **6/15 (40.00%)** FP Recall and **85.71% (6/7)** selective binary accuracy).
2. **Mode C Blanket Escalation & Over-Hold (`E20`, 0/20 binary decisions)**:
   - `VerdictGovernanceEngine.govern()` hard-blocks definitive verdicts whenever `HISTORICAL_RULE_VERSION_UNVERIFIED` (`CURRENT_RULE_REPLAY`, 20/20) or `UNRESOLVED_RULE_DEPENDENCIES` (17/20) is present, forcing **16/20** incidents to `ANALYST_REVIEW`.
   - `VerdictGovernanceEngine` also issues `HOLD` (`NOT_ISSUED`) via `UNSUPPORTED_RULE_SEMANTICS` on **4/20** incidents (`12440`, `13445`, `18092`, `21614`) where statistical anomaly baselines or partial rules are unsupported, even when supplied logs are clear enough for behavioral triage.
3. **Validator Semantic Contradiction & Claim-Grounding Brittleness (`E19`, 8 validator rejections across Mode A/B)**:
   - On `18988` (malicious Hong Kong IP `46.151.178.14`), Mode B correctly proposed `TRUE_POSITIVE` (`gr=1.0`), but `ModularVerdictValidator` rejected it with `SEMANTIC_DIMENSION_CONTRADICTION` because the LLM faithfully set `detection_validity=NOT_CONFIRMED` to reflect unresolved FortiSIEM rule dependencies.
   - `ModularVerdictValidator` (`CLAIM_GROUNDING`: `EVIDENCE_VALUE_MISMATCH` / `UNSUPPORTED_PREDICATE`) rejected 5 Mode A `FALSE_POSITIVE` predictions (`4317`, `109`, `22284`, `6562` + `11990` TP-to-FP) and 2 Mode B predictions (`22284`, `6562`), plus `OPERATIONAL_TP_MISCLASSIFIED_AS_FP` rejected Mode A's correct `FALSE_POSITIVE` on `6901`.
4. **Extreme Canonical Evidence Compaction (`E17`, >91% canonical records dropped)**:
   - Mode A retained only **588 / 6,906 (8.52%)** canonical evidence records (`events` collapsed to `event[0]`); Mode B retained only **417 / 6,906 (6.04%)** due to ~1,257 extra system/package tokens (`avg_input_tokens`: `6247.9` vs `4990.6`).
   - Multi-event incidents (`155` DNS iterative resolution, `8562` & `12942` cloud HTTPS browsing, `13445` internal WUDO denies, `18092` Google DNS) lost destination/organization diversity critical to distinguishing benign traffic from attacks.
5. **Source Retrieval Cap (`E21`) & Ground-Truth Quality Gaps (`E22`)**:
   - Five incidents (`13445`, `18988`, `8562`, `12942`, `18092`) hit the exact **100-event** source retrieval cap.
   - Two binary owner reviews (`8531`, `12331`) exhibit ground-truth quality concerns (notes state confirmation required or omit benign scan justification), and both `INCONCLUSIVE` reviews (`10548`, `12058`) are tagged `SUFFICIENT` in metadata.

## 3. Root Cause Distribution (20 Incidents — Primary & Contributing Categories)

| Category | Incidents Affected | Incident IDs |
|---|---|---|
| `GOVERNANCE_ERROR` | 18 | 155, 8531, 6901, 4317, 12440, 5594, 109, 12331, 13445, 11990, 18988, 8562, 22284, 5530, 6562, 12942, 18092, 21614 |
| `SOURCE_DATA_LIMITATION` | 17 | 155, 8531, 4317, 12440, 5594, 109, 12331, 13445, 11990, 18988, 8562, 12942, 18092, 10548, 12058, 21614, 6901 |
| `EVIDENCE_PACKAGING_ERROR` | 7 | 155, 12440, 5594, 13445, 8562, 12942, 18092, 21614 (8 w/ secondary) |
| `PROMPT_DESIGN_ERROR` | 7 | 6901, 4317, 109, 22284, 5530, 6562, 21614 |
| `DETERMINISTIC_ENGINE_ERROR` | 6 | 6901, 4317, 109, 18988, 22284, 6562 |
| `MODEL_REASONING_ERROR` | 6 | 12440, 5594, 11990, 22284, 6562, 18092 |
| `GROUND_TRUTH_LIMITATION` | 4 | 8531, 12331, 10548, 12058 |
| `INFRASTRUCTURE_ERROR` | 0 | None |

## 4. Evidence Limitation Grouping (Section 17)

- **GROUP A (Behavioral/Telemetry Sufficient for Security Verdict, 15 incidents)**: `155`, `6901`, `4317`, `5594`, `109`, `11990`, `18988`, `8562`, `22284`, `5530`, `6562`, `12942` + behavioral subsets of `12440`, `13445`, `18092`, `21614` (note: all 16 overlap with partial rule-replay limitations in Group C due to unresolved `Group@` dependencies, non-XML rules, or missing statistical baselines).
- **GROUP B (Factual Reasoning Only / Insufficient for Definitive TP/FP, 4 incidents)**: `10548`, `12058` (human `INCONCLUSIVE`), plus GT-quality-concern cases `8531`, `12331` (pending owner reconciliation / auth context).
- **GROUP C (Insufficient for Complete Deterministic Rule Replay, 20 incidents)**: All 20 under `CURRENT_RULE_REPLAY` (`17` unresolved `Group@`, `2` non-XML `6901`/`5594`, `3` unsupported statistical anomaly `12440`/`13445`/`21614`, `1` partially supported `18092`, `5` capped at 100 events).

## 5. Incident-Level Root Cause Records

### Incident 155 — `PH_RULE_UNAUTH_DNS_QUERY` (Demo-SOC, DNS_SECURITY)
- **Rule**: End User DNS Queries to Unauthorized DNS Servers (`AUTHORITATIVE_XML`, 72 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`FALSE_POSITIVE`, Sufficiency=`SUFFICIENT`
- **Model / Governance Trajectory**: Mode A=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode B=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode C=`ANALYST_REVIEW` (`ACCEPT` / `PUBLISHED`, codes=`['MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED', 'UNRESOLVED_RULE_DEPENDENCIES', 'HISTORICAL_RULE_VERSION_UNVERIFIED', 'GOVERNANCE_ACCEPTED']`)
- **Primary Root Cause**: `E17` | **Secondary**: `E07, E08, E20` | **Categories**: `EVIDENCE_PACKAGING_ERROR, SOURCE_DATA_LIMITATION, GOVERNANCE_ERROR`
- **Evidence Group**: `GROUP_A_BEHAVIORAL_WITH_COMPACTION_LOSS` | **Supervisor Access Required**: `NO`
- **Analysis**: 587 canonical records trimmed to 16 (72 raw events collapsed to event[0]), hiding iterative DNS root/TLD/auth destination diversity; unresolved deps (0/9) and HISTORICAL_RULE_VERSION_UNVERIFIED block Mode C.
- **Targeted Correction**: Summarize distinct destination IPs/orgs/ports before token compaction; decouple historical-replay governance block when behavioral evidence is complete.

### Incident 8531 — `PH_RULE_BOGON_TRAFFIC` (Demo-SOC, DATA_TRANSFER)
- **Rule**: Traffic to bogon networks (`AUTHORITATIVE_XML`, 1 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`FALSE_POSITIVE`, Sufficiency=`SUFFICIENT` (GT quality concern)
- **Model / Governance Trajectory**: Mode A=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode B=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode C=`ANALYST_REVIEW` (`ACCEPT` / `PUBLISHED`, codes=`['MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED', 'UNRESOLVED_RULE_DEPENDENCIES', 'HISTORICAL_RULE_VERSION_UNVERIFIED', 'GOVERNANCE_ACCEPTED']`)
- **Primary Root Cause**: `E22` | **Secondary**: `E07, E08, E20, E23` | **Categories**: `GROUND_TRUTH_LIMITATION, SOURCE_DATA_LIMITATION, GOVERNANCE_ERROR`
- **Evidence Group**: `GROUP_B_FACTUAL_ONLY_UNCERTAIN_PURPOSE` | **Supervisor Access Required**: `NO`
- **Analysis**: Owner marked FALSE_POSITIVE+SUFFICIENT despite notes stating business purpose/initiating app cannot be established and require firewall confirmation; models conservatively abstained.
- **Targeted Correction**: Reconcile human review GT-2/GT-3 label against evidence sufficiency; clarify bogon RFC5737 timeout policy.

### Incident 6901 — `PH_RULE_NO_LOGS_VIA_AO` (GDC_NOC, OPERATIONAL_MONITORING)
- **Rule**: No logs from any device via Collector/Worker (`NON_XML_METADATA`, 1 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`FALSE_POSITIVE`, Sufficiency=`SUFFICIENT`
- **Model / Governance Trajectory**: Mode A=`FALSE_POSITIVE` (val=`ANALYST_REVIEW`, `REJECTED`, codes=`['OPERATIONAL_TP_MISCLASSIFIED_AS_FP']`) -> Mode B=`TRUE_POSITIVE` (val=`ANALYST_REVIEW`, `REJECTED`, codes=`['EVIDENCE_VALUE_MISMATCH', 'UNSUPPORTED_CLAIM']`) -> Mode C=`ANALYST_REVIEW` (`REPLACE` / `PUBLISHED`, codes=`['HISTORICAL_RULE_VERSION_UNVERIFIED', 'VALIDATOR_REJECTED_DEFINITIVE_VERDICT', 'REPLACED_TRUE_POSITIVE_WITH_ANALYST_REVIEW']`)
- **Primary Root Cause**: `E15` | **Secondary**: `E10, E13, E19, E20, E21` | **Categories**: `PROMPT_DESIGN_ERROR, DETERMINISTIC_ENGINE_ERROR, GOVERNANCE_ERROR`
- **Evidence Group**: `GROUP_A_BEHAVIORAL_NON_XML` | **Supervisor Access Required**: `NO`
- **Analysis**: Mode A correctly predicted FALSE_POSITIVE (rejected by validator OPERATIONAL_TP_MISCLASSIFIED_AS_FP). Mode B flipped to TRUE_POSITIVE due to UNIVERSAL_BASE_POLICY_V32 operational-outage bias and failed CLAIM_GROUNDING (EV-6901-TOP-endpoint_ip).
- **Targeted Correction**: Revise OPERATIONAL_MONITORING semantics & validator to distinguish intermittent collector forwarding from confirmed outages; improve claim value normalization.

### Incident 4317 — `PH_RULE_NO_LOGS_FROM_DEVICE` (Demo-SOC, OPERATIONAL_MONITORING)
- **Rule**: No logs from a device (`AUTHORITATIVE_XML`, 1 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`FALSE_POSITIVE`, Sufficiency=`SUFFICIENT`
- **Model / Governance Trajectory**: Mode A=`FALSE_POSITIVE` (val=`ANALYST_REVIEW`, `REJECTED`, codes=`['UNSUPPORTED_PREDICATE', 'UNSUPPORTED_CLAIM']`) -> Mode B=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode C=`ANALYST_REVIEW` (`ACCEPT` / `PUBLISHED`, codes=`['MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED', 'UNRESOLVED_RULE_DEPENDENCIES', 'HISTORICAL_RULE_VERSION_UNVERIFIED', 'GOVERNANCE_ACCEPTED']`)
- **Primary Root Cause**: `E15` | **Secondary**: `E07, E19, E20` | **Categories**: `PROMPT_DESIGN_ERROR, DETERMINISTIC_ENGINE_ERROR, GOVERNANCE_ERROR, SOURCE_DATA_LIMITATION`
- **Evidence Group**: `GROUP_A_BEHAVIORAL_WITH_UNRESOLVED_DEPS` | **Supervisor Access Required**: `NO`
- **Analysis**: Mode A correctly predicted FALSE_POSITIVE (rejected by CLAIM_GROUNDING on telemetry_host_ip). Mode B abstained under operational-monitoring prompt bias and unresolved deps (0/2).
- **Targeted Correction**: Refine OPERATIONAL_MONITORING policy and claim-grounding matcher for host/IP fields.

### Incident 12440 — `PH_RULE_ANOMALY_DNS_DEST` (GDC_NOC, DATA_TRANSFER)
- **Rule**: Sudden Increase In DNS Requests From A Specific Host (`AUTHORITATIVE_XML`, 34 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`FALSE_POSITIVE`, Sufficiency=`SUFFICIENT`
- **Model / Governance Trajectory**: Mode A=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode B=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode C=`NOT_ISSUED` (`HOLD` / `NOT_ISSUED`, codes=`['UNSUPPORTED_RULE_SEMANTICS']`)
- **Primary Root Cause**: `E20` | **Secondary**: `E23, E07, E17, E13` | **Categories**: `GOVERNANCE_ERROR, SOURCE_DATA_LIMITATION, EVIDENCE_PACKAGING_ERROR, MODEL_REASONING_ERROR`
- **Evidence Group**: `GROUP_C_RULE_REPLAY_UNSUPPORTED_GROUP_A_BEHAVIORAL` | **Supervisor Access Required**: `YES`
- **Analysis**: Both LLMs abstained (381->31 canonical records trimmed); Mode C issued HOLD (NOT_ISSUED) via UNSUPPORTED_RULE_SEMANTICS because statistical anomaly baseline is unavailable.
- **Targeted Correction**: Allow behavioral safety classification (benign single public resolver 8.8.8.8 traffic) without blanket HOLD when anomaly baseline is absent.

### Incident 5594 — `PH_RULE_CLEARTEXT_PWD_OUTBOUND` (Demo-SOC, AUTHENTICATION_SECURITY)
- **Rule**: Outbound insecure protocol traffic from non guest network detected (`NON_XML_METADATA`, 2 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`TRUE_POSITIVE`, Sufficiency=`SUFFICIENT`
- **Model / Governance Trajectory**: Mode A=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode B=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode C=`ANALYST_REVIEW` (`ACCEPT` / `PUBLISHED`, codes=`['MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED', 'UNRESOLVED_RULE_DEPENDENCIES', 'HISTORICAL_RULE_VERSION_UNVERIFIED', 'GOVERNANCE_ACCEPTED']`)
- **Primary Root Cause**: `E13` | **Secondary**: `E08, E17, E20, E22` | **Categories**: `MODEL_REASONING_ERROR, SOURCE_DATA_LIMITATION, EVIDENCE_PACKAGING_ERROR, GOVERNANCE_ERROR`
- **Evidence Group**: `GROUP_A_BEHAVIORAL_NON_XML` | **Supervisor Access Required**: `NO`
- **Analysis**: Both Mode A & Mode B abstained despite clear outbound cleartext FTP (TCP/21) with data transfer from non-guest LAN to external Singapore IP; Mode B also trimmed 62->16 records (gr=0.5).
- **Targeted Correction**: Add clear policy guidance for unencrypted legacy protocols (FTP/Telnet) from non-guest LAN; preserve key protocol/direction fields during compaction.

### Incident 109 — `PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY` (Demo-SOC, AUTHENTICATION_SECURITY)
- **Rule**: Successful VPN Logon From Outside My Country (`AUTHORITATIVE_XML`, 4 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`FALSE_POSITIVE`, Sufficiency=`SUFFICIENT`
- **Model / Governance Trajectory**: Mode A=`FALSE_POSITIVE` (val=`ANALYST_REVIEW`, `REJECTED`, codes=`['EVIDENCE_VALUE_MISMATCH', 'UNSUPPORTED_CLAIM']`) -> Mode B=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode C=`ANALYST_REVIEW` (`ACCEPT` / `PUBLISHED`, codes=`['MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED', 'UNRESOLVED_RULE_DEPENDENCIES', 'HISTORICAL_RULE_VERSION_UNVERIFIED', 'GOVERNANCE_ACCEPTED']`)
- **Primary Root Cause**: `E07` | **Secondary**: `E15, E17, E19, E20` | **Categories**: `SOURCE_DATA_LIMITATION, PROMPT_DESIGN_ERROR, DETERMINISTIC_ENGINE_ERROR, GOVERNANCE_ERROR`
- **Evidence Group**: `GROUP_A_BEHAVIORAL_WITH_UNRESOLVED_DEPS` | **Supervisor Access Required**: `YES`
- **Analysis**: Mode A correctly predicted FALSE_POSITIVE (source IP in India), rejected by CLAIM_GROUNDING (telemetry_xauthuser, telemetry_user_group). Mode B abstained due to unresolved Group@PH_COUNTRY_GROUP_MYHOME and 74->16 compaction.
- **Targeted Correction**: Resolve PH_COUNTRY_GROUP_MYHOME org/country config locally; fix claim-grounding string/substring matching.

### Incident 12331 — `PH_RULE_HEAVY_TCP_PORT_SCAN` (Demo-SOC, NETWORK_RECONNAISSANCE)
- **Rule**: Heavy TCP Port Scan: Single Destination (`AUTHORITATIVE_XML`, 25 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`FALSE_POSITIVE`, Sufficiency=`SUFFICIENT` (GT quality concern)
- **Model / Governance Trajectory**: Mode A=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode B=`TRUE_POSITIVE` (val=`TRUE_POSITIVE`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode C=`ANALYST_REVIEW` (`REPLACE` / `PUBLISHED`, codes=`['MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED', 'UNRESOLVED_RULE_DEPENDENCIES', 'AUTHORIZATION_MATERIALLY_UNRESOLVED', 'HISTORICAL_RULE_VERSION_UNVERIFIED', 'REPLACED_TRUE_POSITIVE_WITH_ANALYST_REVIEW']`)
- **Primary Root Cause**: `E22` | **Secondary**: `E07, E08, E20` | **Categories**: `GROUND_TRUTH_LIMITATION, SOURCE_DATA_LIMITATION, GOVERNANCE_ERROR`
- **Evidence Group**: `GROUP_B_FACTUAL_ONLY_UNCERTAIN_PURPOSE` | **Supervisor Access Required**: `NO`
- **Analysis**: Mode B predicted TRUE_POSITIVE (VALIDATED) for 9-port internal scan (ports 135,993,79,22,445,23,21,111,161); Mode C replaced with ANALYST_REVIEW. Owner marked FALSE_POSITIVE without explaining why scan is benign.
- **Targeted Correction**: Reconcile human review for 12331 and register authorized scanner/host org context if legitimate.

### Incident 13445 — `PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT` (GDC_NOC, FIREWALL_SECURITY)
- **Rule**: Sudden Increase In Firewall Denied Outbound Traffic To A Specific TCP/UDP port (`AUTHORITATIVE_XML`, 100 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`FALSE_POSITIVE`, Sufficiency=`SUFFICIENT`
- **Model / Governance Trajectory**: Mode A=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode B=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode C=`NOT_ISSUED` (`HOLD` / `NOT_ISSUED`, codes=`['UNSUPPORTED_RULE_SEMANTICS']`)
- **Primary Root Cause**: `E20` | **Secondary**: `E17, E21, E23, E07` | **Categories**: `GOVERNANCE_ERROR, EVIDENCE_PACKAGING_ERROR, SOURCE_DATA_LIMITATION`
- **Evidence Group**: `GROUP_C_RULE_REPLAY_UNSUPPORTED_GROUP_A_BEHAVIORAL` | **Supervisor Access Required**: `YES`
- **Analysis**: Both LLMs abstained (568->16 records trimmed, 100-event cap); Mode C issued HOLD (NOT_ISSUED) due to statistical anomaly rule (UNSUPPORTED_RULE_SEMANTICS).
- **Targeted Correction**: Aggregate distinct src/dst/port/action stats before compaction; avoid blanket HOLD on benign denied internal WUDO (TCP/7680) retries.

### Incident 11990 — `PH_RULE_FGT_Config_Change` (Demo-SOC, CONFIGURATION_MONITORING)
- **Rule**: FortiGate: Config Change Detected (`AUTHORITATIVE_XML`, 4 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`TRUE_POSITIVE`, Sufficiency=`SUFFICIENT`
- **Model / Governance Trajectory**: Mode A=`FALSE_POSITIVE` (val=`ANALYST_REVIEW`, `REJECTED`, codes=`['EVIDENCE_VALUE_MISMATCH', 'UNSUPPORTED_CLAIM']`) -> Mode B=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode C=`ANALYST_REVIEW` (`ACCEPT` / `PUBLISHED`, codes=`['MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED', 'UNRESOLVED_RULE_DEPENDENCIES', 'HISTORICAL_RULE_VERSION_UNVERIFIED', 'GOVERNANCE_ACCEPTED']`)
- **Primary Root Cause**: `E13` | **Secondary**: `E08, E07, E20` | **Categories**: `MODEL_REASONING_ERROR, SOURCE_DATA_LIMITATION, GOVERNANCE_ERROR`
- **Evidence Group**: `GROUP_A_BEHAVIORAL_WITH_UNRESOLVED_DEPS` | **Supervisor Access Required**: `NO`
- **Analysis**: Mode A made TP-to-FP error (caught by CLAIM_GROUNDING); Mode B abstained despite UNIVERSAL_BASE_POLICY_V32 stating unapproved config changes are TRUE_POSITIVE (user rohitp disabled system.external-resource Test).
- **Targeted Correction**: Strengthen CONFIGURATION_MONITORING decision criteria when change action/user/object are confirmed and org change-ticket context is absent.

### Incident 18988 — `PH_RULE_EXCESS_DENY_EXT_COUNTRY` (Demo-SOC, FIREWALL_SECURITY)
- **Rule**: Excessive Denied Connections From An External Country (`AUTHORITATIVE_XML`, 100 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`TRUE_POSITIVE`, Sufficiency=`SUFFICIENT`
- **Model / Governance Trajectory**: Mode A=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode B=`TRUE_POSITIVE` (val=`ANALYST_REVIEW`, `VERDICT_EVIDENCE_CONFLICT`, codes=`['SEMANTIC_DIMENSION_CONTRADICTION']`) -> Mode C=`ANALYST_REVIEW` (`REPLACE` / `PUBLISHED`, codes=`['MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED', 'UNRESOLVED_RULE_DEPENDENCIES', 'HISTORICAL_RULE_VERSION_UNVERIFIED', 'VALIDATOR_REJECTED_DEFINITIVE_VERDICT', 'REPLACED_TRUE_POSITIVE_WITH_ANALYST_REVIEW']`)
- **Primary Root Cause**: `E19` | **Secondary**: `E20, E07, E21` | **Categories**: `DETERMINISTIC_ENGINE_ERROR, GOVERNANCE_ERROR, SOURCE_DATA_LIMITATION`
- **Evidence Group**: `GROUP_A_BEHAVIORAL_WITH_UNRESOLVED_DEPS` | **Supervisor Access Required**: `NO`
- **Analysis**: Mode B LLM correctly identified TRUE_POSITIVE (malicious Hong Kong IP 46.151.178.14, gr=1.0), but ModularVerdictValidator rejected it with SEMANTIC_DIMENSION_CONTRADICTION because LLM set detection_validity=NOT_CONFIRMED due to unresolved dependencies.
- **Targeted Correction**: Decouple rule-replay dependency status (detection_validity) from threat classification in VerdictSemanticsEngine/ModularVerdictValidator.

### Incident 8562 — `PH_RULE_HEAVY_TCP_HOST_SCAN` (GDC_NOC, NETWORK_RECONNAISSANCE)
- **Rule**: Heavy TCP Host Scan (`AUTHORITATIVE_XML`, 100 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`FALSE_POSITIVE`, Sufficiency=`SUFFICIENT`
- **Model / Governance Trajectory**: Mode A=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode B=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode C=`ANALYST_REVIEW` (`ACCEPT` / `PUBLISHED`, codes=`['MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED', 'UNRESOLVED_RULE_DEPENDENCIES', 'HISTORICAL_RULE_VERSION_UNVERIFIED', 'GOVERNANCE_ACCEPTED']`)
- **Primary Root Cause**: `E17` | **Secondary**: `E21, E07, E08, E20` | **Categories**: `EVIDENCE_PACKAGING_ERROR, SOURCE_DATA_LIMITATION, GOVERNANCE_ERROR`
- **Evidence Group**: `GROUP_A_BEHAVIORAL_WITH_COMPACTION_LOSS` | **Supervisor Access Required**: `NO`
- **Analysis**: 1,233 canonical records trimmed to 17 (98.6% lost) + 100-event source cap; model could not observe the legitimate cloud/CDN destination distribution (Google, MS, AWS, Cloudflare, Akamai).
- **Targeted Correction**: Include deterministic destination IP/ASN/org/port summary table in evidence package before trimming raw events.

### Incident 22284 — `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST` (GDC_NOC, FIREWALL_SECURITY)
- **Rule**: Website access policy violation: Same Source and Destination (`AUTHORITATIVE_XML`, 8 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`FALSE_POSITIVE`, Sufficiency=`SUFFICIENT`
- **Model / Governance Trajectory**: Mode A=`FALSE_POSITIVE` (val=`ANALYST_REVIEW`, `REJECTED`, codes=`['UNSUPPORTED_PREDICATE', 'UNSUPPORTED_CLAIM']`) -> Mode B=`TRUE_POSITIVE` (val=`ANALYST_REVIEW`, `REJECTED`, codes=`['UNSUPPORTED_PREDICATE', 'UNSUPPORTED_CLAIM']`) -> Mode C=`ANALYST_REVIEW` (`REPLACE` / `PUBLISHED`, codes=`['MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED', 'UNRESOLVED_RULE_DEPENDENCIES', 'HISTORICAL_RULE_VERSION_UNVERIFIED', 'VALIDATOR_REJECTED_DEFINITIVE_VERDICT', 'REPLACED_TRUE_POSITIVE_WITH_ANALYST_REVIEW']`)
- **Primary Root Cause**: `E15` | **Secondary**: `E10, E13, E19, E17, E20` | **Categories**: `PROMPT_DESIGN_ERROR, MODEL_REASONING_ERROR, DETERMINISTIC_ENGINE_ERROR, GOVERNANCE_ERROR`
- **Evidence Group**: `GROUP_A_BEHAVIORAL_WITH_UNRESOLVED_DEPS` | **Supervisor Access Required**: `NO`
- **Analysis**: Mode A correctly proposed FALSE_POSITIVE (blocked MSN streaming, rejected by CLAIM_GROUNDING). Mode B flipped to TRUE_POSITIVE (FP-to-TP) due to FIREWALL_SECURITY archetype requiring org auth for FP; Mode C replaced with ANALYST_REVIEW.
- **Targeted Correction**: Separate WEB_FILTER_POLICY from perimeter attack archetypes so blocked benign web-category hits (Streaming/Ads/Social) are not coerced to TRUE_POSITIVE.

### Incident 5530 — `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` (GDC_NOC, FIREWALL_SECURITY)
- **Rule**: Website access policy violation: Same Source and Multiple Categories (`AUTHORITATIVE_XML`, 32 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`FALSE_POSITIVE`, Sufficiency=`SUFFICIENT`
- **Model / Governance Trajectory**: Mode A=`FALSE_POSITIVE` (val=`FALSE_POSITIVE`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode B=`TRUE_POSITIVE` (val=`TRUE_POSITIVE`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode C=`ANALYST_REVIEW` (`REPLACE` / `PUBLISHED`, codes=`['MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED', 'UNRESOLVED_RULE_DEPENDENCIES', 'HISTORICAL_RULE_VERSION_UNVERIFIED', 'REPLACED_TRUE_POSITIVE_WITH_ANALYST_REVIEW']`)
- **Primary Root Cause**: `E15` | **Secondary**: `E10, E13, E20` | **Categories**: `PROMPT_DESIGN_ERROR, GOVERNANCE_ERROR`
- **Evidence Group**: `GROUP_A_BEHAVIORAL_WITH_UNRESOLVED_DEPS` | **Supervisor Access Required**: `NO`
- **Analysis**: Mode A achieved VALIDATED FALSE_POSITIVE (gr=1.0). Mode B flipped to VALIDATED TRUE_POSITIVE (FP-to-TP) solely due to Mode B FIREWALL_SECURITY policy bias; Mode C replaced Mode B error with ANALYST_REVIEW.
- **Targeted Correction**: Fix FIREWALL_SECURITY / WEB_FILTER_POLICY prompt semantics and remove blanket requires_authorization_for_fp on blocked consumer web categories.

### Incident 6562 — `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST` (GDC_NOC, FIREWALL_SECURITY)
- **Rule**: Website access policy violation: Multiple Sources and Same Destination (`AUTHORITATIVE_XML`, 8 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`FALSE_POSITIVE`, Sufficiency=`SUFFICIENT`
- **Model / Governance Trajectory**: Mode A=`FALSE_POSITIVE` (val=`ANALYST_REVIEW`, `REJECTED`, codes=`['UNSUPPORTED_PREDICATE', 'EVIDENCE_VALUE_MISMATCH', 'UNSUPPORTED_CLAIM']`) -> Mode B=`TRUE_POSITIVE` (val=`ANALYST_REVIEW`, `REJECTED`, codes=`['UNSUPPORTED_PREDICATE', 'UNSUPPORTED_CLAIM']`) -> Mode C=`ANALYST_REVIEW` (`REPLACE` / `PUBLISHED`, codes=`['MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED', 'UNRESOLVED_RULE_DEPENDENCIES', 'HISTORICAL_RULE_VERSION_UNVERIFIED', 'VALIDATOR_REJECTED_DEFINITIVE_VERDICT', 'REPLACED_TRUE_POSITIVE_WITH_ANALYST_REVIEW']`)
- **Primary Root Cause**: `E15` | **Secondary**: `E10, E13, E19, E20` | **Categories**: `PROMPT_DESIGN_ERROR, DETERMINISTIC_ENGINE_ERROR, GOVERNANCE_ERROR`
- **Evidence Group**: `GROUP_A_BEHAVIORAL_WITH_UNRESOLVED_DEPS` | **Supervisor Access Required**: `NO`
- **Analysis**: Mode A proposed FALSE_POSITIVE (blocked ad-tracker traffic, rejected by CLAIM_GROUNDING on network_source_ip). Mode B flipped to TRUE_POSITIVE (FP-to-TP) under FIREWALL_SECURITY policy bias.
- **Targeted Correction**: Fix WEB_FILTER_POLICY semantics and relax exact-string claim matcher for aggregated/multi-source claims.

### Incident 12942 — `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` (GDC_NOC, NETWORK_RECONNAISSANCE)
- **Rule**: Heavy TCP Host Scan On Fixed Port (`AUTHORITATIVE_XML`, 100 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`FALSE_POSITIVE`, Sufficiency=`SUFFICIENT`
- **Model / Governance Trajectory**: Mode A=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode B=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode C=`ANALYST_REVIEW` (`ACCEPT` / `PUBLISHED`, codes=`['MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED', 'UNRESOLVED_RULE_DEPENDENCIES', 'HISTORICAL_RULE_VERSION_UNVERIFIED', 'GOVERNANCE_ACCEPTED']`)
- **Primary Root Cause**: `E17` | **Secondary**: `E21, E07, E08, E20` | **Categories**: `EVIDENCE_PACKAGING_ERROR, SOURCE_DATA_LIMITATION, GOVERNANCE_ERROR`
- **Evidence Group**: `GROUP_A_BEHAVIORAL_WITH_COMPACTION_LOSS` | **Supervisor Access Required**: `NO`
- **Analysis**: 1,109 canonical records trimmed to 16 (98.6% lost) + 100-event source cap; prevented model from seeing outbound HTTPS/443 to NetActuate, Linode, Google.
- **Targeted Correction**: Add deterministic destination/port/action aggregation summary before token compaction.

### Incident 18092 — `PH_RULE_EXCESS_DNS_QUERY` (Demo-SOC, DNS_SECURITY)
- **Rule**: Excessive End User DNS Queries (`AUTHORITATIVE_XML`, 100 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`FALSE_POSITIVE`, Sufficiency=`SUFFICIENT`
- **Model / Governance Trajectory**: Mode A=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode B=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode C=`NOT_ISSUED` (`HOLD` / `NOT_ISSUED`, codes=`['UNSUPPORTED_RULE_SEMANTICS']`)
- **Primary Root Cause**: `E20` | **Secondary**: `E17, E07, E21, E13` | **Categories**: `GOVERNANCE_ERROR, EVIDENCE_PACKAGING_ERROR, SOURCE_DATA_LIMITATION, MODEL_REASONING_ERROR`
- **Evidence Group**: `GROUP_C_RULE_REPLAY_PARTIAL_GROUP_A_BEHAVIORAL` | **Supervisor Access Required**: `YES`
- **Analysis**: 687->16 canonical records trimmed, 0/10 deps resolved, 100-event cap; both LLMs abstained and Mode C issued HOLD (NOT_ISSUED) on COMPLETE_PARTIALLY_SUPPORTED rule.
- **Targeted Correction**: Preserve query frequency/resolver summary (single dest 8.8.8.8 TCP/53) and allow behavioral assessment without blanket HOLD.

### Incident 10548 — `PH_RULE_LARGE_OUTBOUND_XFER` (GDC_NOC, DATA_TRANSFER)
- **Rule**: Large Outbound Transfer (`AUTHORITATIVE_XML`, 4 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`INCONCLUSIVE`, Sufficiency=`SUFFICIENT` (GT quality concern)
- **Model / Governance Trajectory**: Mode A=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode B=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode C=`ANALYST_REVIEW` (`ACCEPT` / `PUBLISHED`, codes=`['MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED', 'UNRESOLVED_RULE_DEPENDENCIES', 'HISTORICAL_RULE_VERSION_UNVERIFIED', 'GOVERNANCE_ACCEPTED']`)
- **Primary Root Cause**: `NONE` | **Secondary**: `E22, E08` | **Categories**: `GROUND_TRUTH_LIMITATION, SOURCE_DATA_LIMITATION`
- **Evidence Group**: `GROUP_B_FACTUAL_ONLY_UNCERTAIN_PURPOSE` | **Supervisor Access Required**: `NO`
- **Analysis**: All three modes (A, B, C) correctly abstained (CORRECT_ABSTENTION) matching human INCONCLUSIVE on VPN SSH transfer lacking authorization context. Minor GT metadata flag: sufficiency tagged SUFFICIENT despite INCONCLUSIVE.
- **Targeted Correction**: Align ground-truth UI/validation so INCONCLUSIVE requires INSUFFICIENT sufficiency status; enrich VPN authorized-transfer org context.

### Incident 12058 — `PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY` (Demo-SOC, DATA_TRANSFER)
- **Rule**: Large Outbound Transfer To Outside My Country (`AUTHORITATIVE_XML`, 18 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`INCONCLUSIVE`, Sufficiency=`SUFFICIENT` (GT quality concern)
- **Model / Governance Trajectory**: Mode A=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode B=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode C=`ANALYST_REVIEW` (`ACCEPT` / `PUBLISHED`, codes=`['MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED', 'UNRESOLVED_RULE_DEPENDENCIES', 'HISTORICAL_RULE_VERSION_UNVERIFIED', 'GOVERNANCE_ACCEPTED']`)
- **Primary Root Cause**: `NONE` | **Secondary**: `E22, E08` | **Categories**: `GROUND_TRUTH_LIMITATION, SOURCE_DATA_LIMITATION`
- **Evidence Group**: `GROUP_B_FACTUAL_ONLY_UNCERTAIN_PURPOSE` | **Supervisor Access Required**: `NO`
- **Analysis**: All three modes (A, B, C) correctly abstained (CORRECT_ABSTENTION) matching human INCONCLUSIVE on 69.9 MB outbound HTTPS transfer to Microsoft lacking user/endpoint confirmation. Minor GT metadata flag.
- **Targeted Correction**: Align ground-truth UI/validation for INCONCLUSIVE sufficiency status; add approved SaaS/M365 org context.

### Incident 21614 — `PH_RULE_ANOMALY_DECREASING_EPS` (GDC_NOC, OPERATIONAL_MONITORING)
- **Rule**: Sudden Decrease in Reported Events From A Host (`AUTHORITATIVE_XML`, 20 raw events)
- **Human Review**: Detection=`MATCHED`, Verdict=`FALSE_POSITIVE`, Sufficiency=`SUFFICIENT`
- **Model / Governance Trajectory**: Mode A=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode B=`ANALYST_REVIEW` (val=`ANALYST_REVIEW`, `VALIDATED`, codes=`['EVIDENCE_VALIDATED']`) -> Mode C=`NOT_ISSUED` (`HOLD` / `NOT_ISSUED`, codes=`['UNSUPPORTED_RULE_SEMANTICS']`)
- **Primary Root Cause**: `E20` | **Secondary**: `E23, E17, E15` | **Categories**: `GOVERNANCE_ERROR, SOURCE_DATA_LIMITATION, EVIDENCE_PACKAGING_ERROR, PROMPT_DESIGN_ERROR`
- **Evidence Group**: `GROUP_C_RULE_REPLAY_UNSUPPORTED_GROUP_A_BEHAVIORAL` | **Supervisor Access Required**: `YES`
- **Analysis**: Statistical EPS-decrease anomaly rule; both LLMs abstained (100->12 trimmed in Mode B) and Mode C issued HOLD (NOT_ISSUED) via UNSUPPORTED_RULE_SEMANTICS.
- **Targeted Correction**: Provide hourly volume summary from available logs and avoid blanket HOLD when continuous ingestion is observable.


## 6. Top 5 Prioritized Cycle 1 Intelligence Corrections

1. **Separate Web Filter / Operational Monitoring Semantics from Perimeter Attack Rules (`E15`, `E19`)**:
   - *Observed failure*: Mode B flipped 5/6 definitive verdicts into FP-to-TP errors (`6901`, `12331`, `22284`, `5530`, `6562`) and Mode A's `6901` FP was rejected by `OPERATIONAL_TP_MISCLASSIFIED_AS_FP`.
   - *Affected*: 7 incidents (`6901`, `4317`, `22284`, `5530`, `6562`, `12331`, `21614`).
   - *Proposed correction*: Add `WEB_FILTER_POLICY` archetype with benign blocked-category FP criteria; refine `OPERATIONAL_MONITORING` semantics to distinguish intermittent collector forwarding / off-peak dips from confirmed outages.
   - *Supervisor access required*: NO.
2. **Decouple Rule-Replay Uncertainty from Security Threat Verdict Governance (`E19`, `E20`)**:
   - *Observed failure*: Mode C suppressed 100% of binary decisions (`0/18`), held 4 anomaly/partial rules (`12440`, `13445`, `18092`, `21614`), and rejected Mode B's correct `18988` TP via `SEMANTIC_DIMENSION_CONTRADICTION`.
   - *Affected*: 18 incidents.
   - *Proposed correction*: Allow behavioral security adjudication when telemetry is clear (without requiring historical rule replay or full `Group@` expansion), and stop treating `detection_validity=NOT_CONFIRMED` due to unresolved dependencies as a contradiction with `TRUE_POSITIVE`.
   - *Supervisor access required*: NO (note: resolving `Group@` membership natively still requires Supervisor/CMDB sync).
3. **Deterministic Multi-Event Aggregation Before Token Compaction (`E17`)**:
   - *Observed failure*: `91.5%` (Mode A) and `94.0%` (Mode B) of canonical records were trimmed, stripping destination IP/ASN/org/port diversity on 72-100 event incidents (`155`, `8562`, `12942`, `13445`, `18092`).
   - *Affected*: 9 incidents (`155`, `12440`, `5594`, `109`, `13445`, `8562`, `12942`, `18092`, `21614`).
   - *Proposed correction*: Generate a compact deterministic summary block (distinct src/dst IPs, destination orgs/categories, ports, actions, byte totals) prior to dropping secondary events.
   - *Supervisor access required*: NO.
4. **Fix Claim-Grounding Normalization & Prompt Compactness (`E19`, `E17`)**:
   - *Observed failure*: `ModularVerdictValidator` rejected 6/7 Mode A and 3/6 Mode B definitive verdicts on `CLAIM_GROUNDING` (`EVIDENCE_VALUE_MISMATCH` / `UNSUPPORTED_PREDICATE`).
   - *Affected*: 6 incidents (`6901`, `4317`, `109`, `11990`, `22284`, `6562`).
   - *Proposed correction*: Normalize composite/summary claim values against retained canonical records and ensure cited fields match emitted `EV-*` canonical schema.
   - *Supervisor access required*: NO.
5. **Reconcile Ground Truth & Seed Baseline Organizational Context (`E22`, `E08`)**:
   - *Observed failure*: `0` approved `OrganizationalContextRecord` entries in DB; 2 binary GT reviews (`8531`, `12331`) have sufficiency/rationale gaps and 2 `INCONCLUSIVE` reviews (`10548`, `12058`) are tagged `SUFFICIENT`.
   - *Affected*: 4 GT-concern incidents + all 20 incidents lacking org context.
   - *Proposed correction*: Reconcile GT labels/sufficiency flags via authorized unlock/review workflow and populate approved Demo-SOC / GDC_NOC organizational context (authorized scanners, resolvers, collectors, change tickets).
   - *Supervisor access required*: NO.
