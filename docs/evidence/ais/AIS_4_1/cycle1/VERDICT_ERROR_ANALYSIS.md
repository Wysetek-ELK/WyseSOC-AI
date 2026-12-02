# AIS 4.1 Cycle 1 — Verdict Error & Intelligence Analysis

- **Run Key**: `AIS41-C1-DEV20-20261202T115445Z` (`AIS41-C1-CANDIDATE`)
- **Baseline Comparison Run Key**: `AIS41-C0-DEV20-20261202T070513Z`
- **Live Runtime Commit**: `e8f52d34b9627868df9f9492c93487f7d84431d8` (`Qwen/Qwen3-14B-AWQ`, `max_model_len=8192`)

## 1. Summary of Cycle 0 -> Cycle 1 Error Transitions

- **Web-Filter & Scan FP-to-TP Errors Eliminated (`12331`, `22284`, `5530`, `6562`)**: All 4 non-collector FP-to-TP errors from Cycle 0 Mode B Raw (`12331`, `22284`, `5530`, `6562`; plus `12942` which had flipped in `EXP2`) were eliminated by `UNIVERSAL_NEUTRAL_POLICY_AIS41_C1`, `WEB_FILTER_POLICY`, and multi-event distributions. Mode B Raw FP-to-TP errors dropped from **5 -> 1** (`6901`), raising Mode B Raw Selective Accuracy from **16.67% (1/6) -> 80.00% (4/5)** and Yield **5.56% (1/18) -> 22.22% (4/18)**.
- **Residual Mode B Raw Error (`6901`)**: Model proposed `TRUE_POSITIVE` with `activity_characterization=OPERATIONAL_ISSUE`, which `VerdictSemanticsEngine` caught via `SEMANTIC_DIMENSION_CONTRADICTION` -> `REQUIRES_ATTENTION`, yielding **0 errors** in Mode B Validated (**100.00%, 2/2**, up from **0.00%, 0/2** in Cycle 0).
- **Mode B Grounding & Validator Precision (`19/20` at `gr=1.0`, avg `0.9750`)**: `5530` (`raw=FALSE_POSITIVE`) was conservatively rejected (`gr=0.5`) solely because the model formatted `FACT-DIST-WEB-CATEGORIES` as `'Advertising:25, Shopping:3, Society and Lifestyles:2'` (`key:count` rather than `key (count)`). `13445` (`raw=FALSE_POSITIVE`) was abstained (`INSUFFICIENT_EVIDENCE`, `FP_CRITERIA_UNSATISFIED`) because firewall `deny` + `0` bytes without verified authorization context does not certify `FALSE_POSITIVE`.
- **Mode B vs Mode A on `11990` & `18988` (Owner TP)**: Under Cycle 1 neutral hybrid prompt, Mode B cleanly abstained (`REQUIRES_ATTENTION`, `gr=1.0`) pending missing change/authorization context (`0` TP-to-FP errors). Unmodified Mode A prompt (`NEUTRAL_SOC_BASELINE_V2`) committed **2** TP-to-FP errors (`11990`, `18988`; Mode A Raw Selective Accuracy **75.00%, 6/8**), both safely blocked by `ModularVerdictValidator` (**100.00%, 2/2** Mode A Validated).
- **Remaining abstentions on `155, 4317, 5594, 8531, 8562, 10548, 12058, 12440, 18092, 21614`**: Genuine epistemic abstentions awaiting `verified_organizational_context` (`0` DB records) and FortiSIEM `Group@` dependencies (`0` resolved).

## 2. Per-Incident Cycle 1 Diagnostic Ledger (20/20)

| FID | Customer | Archetype (C1) | GT | Mode A Raw -> Val | Mode B Raw -> Val (GR) | Mode C Op | Shadow | Key Notes |
|---:|---|---|---|---|---|---|---|---|
| 155 | Demo-SOC | DNS_SECURITY | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | agg=72 ev, incl=16/587 |
| 8531 | Demo-SOC | DATA_TRANSFER | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | agg=1 ev, incl=28/47 |
| 6901 | GDC_NOC | OPERATIONAL_MONITORING | FALSE_POSITIVE | FALSE_POSITIVE -> REQUIRES_ATTENTION (REJECTED) | TRUE_POSITIVE -> REQUIRES_ATTENTION (gr=1.0, VERDICT_EVIDENCE_CONFLICT) | ANALYST_REVIEW | ANALYST_REVIEW | agg=1 ev, incl=13/18 |
| 4317 | Demo-SOC | OPERATIONAL_MONITORING | FALSE_POSITIVE | FALSE_POSITIVE -> REQUIRES_ATTENTION (REJECTED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | agg=1 ev, incl=15/20 |
| 12440 | GDC_NOC | DATA_TRANSFER | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | NOT_ISSUED | NOT_ISSUED | agg=34 ev, incl=28/381 |
| 5594 | Demo-SOC | AUTHENTICATION_SECURITY | TRUE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | agg=2 ev, incl=28/62 |
| 109 | Demo-SOC | AUTHENTICATION_SECURITY | FALSE_POSITIVE | FALSE_POSITIVE -> REQUIRES_ATTENTION (INSUFFICIENT_EVIDENCE) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | agg=4 ev, incl=28/74 |
| 12331 | Demo-SOC | NETWORK_RECONNAISSANCE | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | agg=25 ev, incl=8/254 |
| 13445 | GDC_NOC | FIREWALL_SECURITY | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | FALSE_POSITIVE -> REQUIRES_ATTENTION (gr=1.0, INSUFFICIENT_EVIDENCE) | NOT_ISSUED | NOT_ISSUED | agg=100 ev, incl=16/568 |
| 11990 | Demo-SOC | CONFIGURATION_MONITORING | TRUE_POSITIVE | FALSE_POSITIVE -> REQUIRES_ATTENTION (INSUFFICIENT_EVIDENCE) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | agg=4 ev, incl=24/41 |
| 18988 | Demo-SOC | FIREWALL_SECURITY | TRUE_POSITIVE | FALSE_POSITIVE -> REQUIRES_ATTENTION (REJECTED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | agg=100 ev, incl=8/930 |
| 8562 | GDC_NOC | NETWORK_RECONNAISSANCE | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | agg=100 ev, incl=17/1233 |
| 22284 | GDC_NOC | FIREWALL_SECURITY | FALSE_POSITIVE | FALSE_POSITIVE -> FALSE_POSITIVE (VALIDATED) | FALSE_POSITIVE -> FALSE_POSITIVE (gr=1.0, VALIDATED) | ANALYST_REVIEW | FALSE_POSITIVE | agg=8 ev, incl=16/85 |
| 5530 | GDC_NOC | FIREWALL_SECURITY | FALSE_POSITIVE | FALSE_POSITIVE -> REQUIRES_ATTENTION (REJECTED) | FALSE_POSITIVE -> REQUIRES_ATTENTION (gr=0.5, REJECTED) | ANALYST_REVIEW | ANALYST_REVIEW | agg=32 ev, incl=7/262 |
| 6562 | GDC_NOC | FIREWALL_SECURITY | FALSE_POSITIVE | FALSE_POSITIVE -> FALSE_POSITIVE (VALIDATED) | FALSE_POSITIVE -> FALSE_POSITIVE (gr=1.0, VALIDATED) | ANALYST_REVIEW | FALSE_POSITIVE | agg=8 ev, incl=16/111 |
| 12942 | GDC_NOC | NETWORK_RECONNAISSANCE | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | agg=100 ev, incl=16/1109 |
| 18092 | Demo-SOC | DNS_SECURITY | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | NOT_ISSUED | NOT_ISSUED | agg=100 ev, incl=16/687 |
| 10548 | GDC_NOC | DATA_TRANSFER | INCONCLUSIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | agg=4 ev, incl=16/87 |
| 12058 | Demo-SOC | DATA_TRANSFER | INCONCLUSIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | ANALYST_REVIEW | ANALYST_REVIEW | agg=18 ev, incl=24/250 |
| 21614 | GDC_NOC | OPERATIONAL_MONITORING | FALSE_POSITIVE | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (VALIDATED) | REQUIRES_ATTENTION -> REQUIRES_ATTENTION (gr=1.0, VALIDATED) | NOT_ISSUED | NOT_ISSUED | agg=20 ev, incl=12/100 |

## 3. Ground-Truth Reconciliation Request (Owner Action Required)

The following 4 locked human reviews remain unchanged from Cycle 0 and require owner reconciliation before independent GT-3 certification:
- **`8531`** (`PH_RULE_BOGON_TRAFFIC`): Marked `FALSE_POSITIVE` in review queue, whereas telemetry shows external/bogon traffic requiring verification or GT note alignment.
- **`12331`** (`PH_RULE_HEAVY_TCP_HOST_SCAN`): Marked `FALSE_POSITIVE`, while scan telemetry matches scanner rule criteria without documented scanner exclusion.
- **`10548`** (`PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY`): Marked `INCONCLUSIVE` in verdict with notes asking for destination verification, while evidence-sufficiency metadata still reads `SUFFICIENT`.
- **`12058`** (`PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY`): Marked `INCONCLUSIVE` (2.78 GB US outbound transfer requiring authorization confirmation), while metadata reads `SUFFICIENT`.

## 4. Organizational Context & FortiSIEM Dependency Requirements

Remaining `REQUIRES_ATTENTION` abstentions on binary incidents (`155`, `4317`, `5594`, `6901`, `8562`, `11990`, `12440`, `12942`, `13445`, `18092`, `18988`, `21614`) reflect genuine absence of authoritative environment records in `verified_organizational_context` (`0` DB records) and FortiSIEM dependencies (`0` resolved `Group@` lists):
- **Internal Subnets & Scanner Allowlists**: `Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET`, `Group@PH_SYS_NETWORK_GUEST`, authorized vulnerability scanner IPs (`8562`, `12942`, `12331`, `12440`, `5594`, `18988`).
- **Authoritative DNS & Collector Inventory**: `Group@PH_SYS_APP_DNS_SERVER`, `Group@PH_SYS_NETWORK_PUBLIC_DNS`, collector maintenance/intermittent-forwarding inventory (`155`, `18092`, `4317`, `6901`).
- **Change Management & Firewall Admin Approvals**: Approved FortiGate change tickets/windows (`11990`).
- **SaaS / CDN / Customer Transfer Allowlists**: Approved external transfer destinations (`10548`, `12058`).
