# AIS 4.1 Cycle 2 — Verdict Error & Intelligence Analysis

- **Run Key**: `AIS41-C2-DEV20-20261202T162618Z` (`AIS41-C2-CANDIDATE`)
- **Baseline Comparisons**: Cycle 0 (`AIS41-C0-DEV20-20261202T070513Z`) & Cycle 1 (`AIS41-C1-DEV20-20261202T115445Z`)
- **Live Runtime Commit**: `1e02578bfe885ea032c09815c67369e5e1ac8f35` (`Qwen/Qwen3-14B-AWQ`, `max_model_len=8192`)

## 1. Summary of Cycle 1 -> Cycle 2 Intelligence & Error Transitions

- **Zero Binary Misclassifications in Mode B (Raw & Validated)**: Mode B Raw committed **0 FP-to-TP errors** (down from 5 in Cycle 0 and 1 in Cycle 1) and **0 TP-to-FP errors**, while increasing decided binary coverage on `P1 (N_BINARY=18)` from **5/18 (27.78%) -> 8/18 (44.44%)** and Selective Binary Accuracy from **80.00% (4/5) -> 100.00% (8/8)**.
- **Mode B Validated Surpasses Mode A (First Time Across Cycles 0–2)**: Mode B Validated achieved **5/5 (100.00%)** selective accuracy and **5/18 (27.78%)** decision yield (**2.5×** Cycle 1's 11.11% yield), outperforming Mode A Validated (**4/4, 22.22% yield**, `0` TP recall) and improving TP recall from **0/3 -> 1/3 (33.33%)** (`11990` Validated `TRUE_POSITIVE`). Mode A Raw committed **1 TP-to-FP error** (`11990`), safely blocked by `ModularVerdictValidator`.
- **Operational Collector Monitoring & RFC1918 Internal Firewall Noise Resolved in Raw Inference**: `6901` (`PH_DEV_MON_LOG_ALL_DEVICE_DELAY_HIGH`), `4317` (`PH_DEV_MON_LOG_DEVICE_DELAY_HIGH`), `21614` (`PH_SYSTEM_IP_EVENTS_PER_SEC`), and `13445` (`INTERNAL_TO_INTERNAL` RFC1918 TCP/7680 denied traffic) all produced correct raw `FALSE_POSITIVE` verdicts. Both `6901` and `4317` passed validation (`VALIDATED`, `gr=1.0`).
- **Why 3 Correct Raw `FALSE_POSITIVE` Decisions (`13445`, `5530`, `21614`) Were Rejected by `ModularVerdictValidator`**:
  1. **`13445`** (`gr=1.0`, `INSUFFICIENT_EVIDENCE` / `FP_CRITERIA_UNSATISFIED`): Both claims grounded cleanly against `FACT-DIST-TRAFFIC-SCOPE` and `FACT-DIST-BYTES-SENT`, but the model placed the literal fact ID string `"FACT-DIST-TRAFFIC-SCOPE"` in the JSON `field` attribute instead of `"traffic_scope_distribution"`, so the validator's field-name whitelist missed the match.
  2. **`5530`** (`gr=0.5`, `REJECTED` / `EVIDENCE_VALUE_MISMATCH`): `FACT-DIST-BYTES-RECV` (`0`) passed, while the second claim appended literal `", etc."` to `"Advertising:25, Shopping:3, etc."` on `FACT-DIST-WEB-CATEGORIES`.
  3. **`21614`** (`gr=0.5`, `REJECTED` / `EVIDENCE_VALUE_MISMATCH`): `telemetry.events_per_sec = 6.96` passed, while the `PHL_INFO` severity claim cited `security_event_type` instead of `FACT-DIST-SEVERITIES` or the severity record.
- **Epistemic Abstentions Remaining in Mode B**:
  - **TP Abstentions (`5594`, `18988`)**: Note that in Phase G targeted runs both `5594` and `18988` achieved Validated `TRUE_POSITIVE`, whereas in the full run `5594` (no `verified_organizational_context` whitelist for external FTP) and `18988` (after restoring strict neutrality/evidence balance) abstained conservatively under `REQUIRES_ATTENTION`.
  - **FP & INCONCLUSIVE Abstentions (`155`, `8531`, `12440`, `109`, `12331`, `8562`, `12942`, `18092`, `10548`, `12058`)**: Driven by `0` records in `organizational_context_records`, `0/20` resolved FortiSIEM `Group@` reference lists, and `0/4` owner reconciliations.

## 2. Per-Incident Cycle 2 Diagnostic Ledger (20/20)

| FID | Customer | Archetype (C2) | GT | Mode A Raw -> Val | Mode B Raw -> Val (GR) | Mode C Op | Shadow | Key Notes |
|---:|---|---|---|---|---|---|---|---|
| 155 | Demo-SOC | DNS_SECURITY | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | fc=NONE, tok=6977 |
| 8531 | Demo-SOC | DATA_TRANSFER | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | fc=NONE, tok=7286 |
| 6901 | GDC_NOC | OPERATIONAL_MONITORING | FALSE_POSITIVE | FALSE_POSITIVE -> REQUIRES_ATTENTION (REJECTED) | FALSE_POSITIVE -> FALSE_POSITIVE (gr=1.0, VALIDATED) | ANALYST_REVIEW | FALSE_POSITIVE | fc=NONE, tok=5244 |
| 4317 | Demo-SOC | OPERATIONAL_MONITORING | FALSE_POSITIVE | FALSE_POSITIVE -> FALSE_POSITIVE (VALIDATED) | FALSE_POSITIVE -> FALSE_POSITIVE (gr=1.0, VALIDATED) | ANALYST_REVIEW | FALSE_POSITIVE | fc=NONE, tok=5710 |
| 12440 | GDC_NOC | DATA_TRANSFER | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | NOT_ISSUED | NOT_ISSUED | fc=NONE, tok=7138 |
| 5594 | Demo-SOC | AUTHENTICATION_SECURITY | TRUE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | fc=NONE, tok=7183 |
| 109 | Demo-SOC | AUTHENTICATION_SECURITY | FALSE_POSITIVE | FALSE_POSITIVE -> REQUIRES_ATTENTION (REJECTED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | fc=NONE, tok=7363 |
| 12331 | Demo-SOC | NETWORK_RECONNAISSANCE | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | fc=NONE, tok=7154 |
| 13445 | GDC_NOC | FIREWALL_SECURITY | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | FALSE_POSITIVE -> REQUIRES_ATTENTION (gr=1.0, INSUFFICIENT_EVIDENCE) | NOT_ISSUED | NOT_ISSUED | fc=FP_EVIDENCE_JUSTIFICATION, tok=7198 |
| 11990 | Demo-SOC | CONFIGURATION_MONITORING | TRUE_POSITIVE | FALSE_POSITIVE -> REQUIRES_ATTENTION (INSUFFICIENT_EVIDENCE) | TRUE_POSITIVE -> TRUE_POSITIVE (gr=1.0, VALIDATED) | ANALYST_REVIEW | TRUE_POSITIVE | fc=NONE, tok=6707 |
| 18988 | Demo-SOC | FIREWALL_SECURITY | TRUE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | fc=NONE, tok=6595 |
| 8562 | GDC_NOC | NETWORK_RECONNAISSANCE | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=0.5, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | fc=NONE, tok=7099 |
| 22284 | GDC_NOC | FIREWALL_SECURITY | FALSE_POSITIVE | FALSE_POSITIVE -> FALSE_POSITIVE (VALIDATED) | FALSE_POSITIVE -> FALSE_POSITIVE (gr=1.0, VALIDATED) | ANALYST_REVIEW | FALSE_POSITIVE | fc=NONE, tok=7154 |
| 5530 | GDC_NOC | FIREWALL_SECURITY | FALSE_POSITIVE | FALSE_POSITIVE -> FALSE_POSITIVE (VALIDATED) | FALSE_POSITIVE -> REQUIRES_ATTENTION (gr=0.5, REJECTED) | ANALYST_REVIEW | ANALYST_REVIEW | fc=CLAIM_GROUNDING, tok=6981 |
| 6562 | GDC_NOC | FIREWALL_SECURITY | FALSE_POSITIVE | FALSE_POSITIVE -> FALSE_POSITIVE (VALIDATED) | FALSE_POSITIVE -> FALSE_POSITIVE (gr=1.0, VALIDATED) | ANALYST_REVIEW | FALSE_POSITIVE | fc=NONE, tok=7297 |
| 12942 | GDC_NOC | NETWORK_RECONNAISSANCE | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=0.5, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | fc=NONE, tok=7124 |
| 18092 | Demo-SOC | DNS_SECURITY | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | NOT_ISSUED | NOT_ISSUED | fc=NONE, tok=6980 |
| 10548 | GDC_NOC | DATA_TRANSFER | INCONCLUSIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | fc=NONE, tok=7308 |
| 12058 | Demo-SOC | DATA_TRANSFER | INCONCLUSIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | fc=NONE, tok=7424 |
| 21614 | GDC_NOC | OPERATIONAL_MONITORING | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | FALSE_POSITIVE -> REQUIRES_ATTENTION (gr=0.5, REJECTED) | NOT_ISSUED | NOT_ISSUED | fc=CLAIM_GROUNDING, tok=6695 |

## 3. Ground-Truth Reconciliation Status (`GROUND_TRUTH_RECONCILIATION.json`)

All 4 locked owner reviews identified in Cycle 0/1 remain pending owner action (`0/4` reconciled; zero automatic mutation performed):
- **`8531`** (`PH_RULE_BOGON_TRAFFIC`): `FALSE_POSITIVE`, `evidence_sufficiency_status=SUFFICIENT`, notes request firewall team confirmation.
- **`12331`** (`PH_RULE_HEAVY_TCP_HOST_SCAN`): `FALSE_POSITIVE`, `evidence_sufficiency_status=SUFFICIENT`, notes observe 25-port scan with no scanner exception.
- **`10548`** (`PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY`): `INCONCLUSIVE`, `evidence_sufficiency_status=SUFFICIENT` (discrepancy flagged).
- **`12058`** (`PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY`): `INCONCLUSIVE`, `evidence_sufficiency_status=SUFFICIENT` (discrepancy flagged).
