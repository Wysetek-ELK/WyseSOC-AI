# 11 — Final Live Six-Incident Benchmark (`AIS34-DEV-CYCLE2-FINAL-20261130T1150Z`)

- **Executed:** `2026-11-30` (AIS 3.4 FAST-TRACK Cycle 2 Phase 9)
- **Cohort:** `AIS_3_2_DEVELOPMENT` (`N = 6`: `21614`, `15991`, `15580`, `10`, `15657`, `106`)
- **Live Stack:** Server 1 (`172.26.41.240`, commit `1080e2d33021085866c5a0692706e9534d04ad46`) + Server 2 (`Qwen/Qwen3-14B-AWQ`, `max_model_len = 8192`, untouched)
- **Configuration:** `target_input_budget = 7424`, `reserved_completion_tokens = 768`, `thinking_enabled = false`, Cycle 2 concise Mode B schema.
- **Ground-Truth Provenance (`human_certified_sample_count = 0`):** `ML_OR_HEURISTIC_CLOSURE: 4`, `DEV_DIAGNOSTIC: 2` -> all binary accuracy & GT coverage metrics are honestly reported as `null` (`0/0 (UNDEFINED)` / `N/A — insufficient certified ground truth`).

*(Note on prior partial start: An earlier trigger `AIS34-DEV-CYCLE2-FINAL-20261130` without `incident_ids` began iterating the 100-item cohort table and stopped as `PARTIAL` (`11/100`); to maintain exact N=6 parity with Baseline `AIS34-DEV-BASE-20261130` and Cycle 1 `AIS34-DEV-CYCLE1-20261130`, `AIS34-DEV-CYCLE2-FINAL-20261130T1150Z` was executed explicitly on the canonical 6-incident development set.)*

---

## 1. Three-Way Summary (`Mode A`, `Mode B`, Derived `Mode C`)

`mode_c_derived_from_mode_b = true` (`mode_c_extra_llm_executions = 0` — Mode B and Mode C never double-count LLM inferences).

| Metric | Mode A (`MODE_A`) | Mode B (`MODE_B`, Raw LLM) | Mode C (`MODE_B` + Governance) |
|---|---:|---:|---:|
| Completed Inferences | `6/6 (100.0%)` | `6/6 (100.0%)` | Derived (`6/6`, `0` extra LLM calls) |
| Context Overflows / Upstream Failures | `0` / `0` | `0` / `0` | `0` / `0` |
| Attempt-1 Valid Structured Outputs | `6/6 (100.0%)` | **`6/6 (100.0%)`** | **`6/6 (100.0%)`** |
| First-Attempt / Final Truncations | `0` / `0` | **`0` / `0`** | **`0` / `0`** |
| Retry Rate | `0.0%` | `0.0%` | `0.0%` |
| Validator `REJECTED` / Unsupported Claims | `0.0%` / `0` | **`0.0%` / `0`** | **`0.0%` / `0`** |
| Avg Claim Grounding Ratio | `1.0` | `1.0` | `1.0` |
| Critical Evidence Dropped Count | `0` | `0` | `0` |
| `TRUE_POSITIVE` / `FALSE_POSITIVE` / `ANALYST_REVIEW` | `0 / 1 / 5` | **`5 / 0 / 1`** | **`5 / 0 / 1`** |
| Full-Cohort Decision Coverage (`N=6`) | `1/6 (16.67%)` | **`5/6 (83.33%)`** | **`5/6 (83.33%)`** |
| `ACCEPT` / `REPLACE` / `HOLD` | — | `6 / 0 / 0` | `6 / 0 / 0` |
| Published (`Definitive` / `Analyst Review`) / `NOT_ISSUED` | `6` (`1 / 5`) / `0` | **`6` (`5 / 1`) / `0`** | **`6` (`5 / 1`) / `0`** |
| `invalid_assessments_published` / `invalid_definitive_verdicts_published` | `0` / `0` | `0` / `0` | **`0` / `0`** |
| Mean Latency (ms) | `39,013.53` | `51,000.61` | `0` additional |
| Total Prompt / Completion Tokens | `20,636` / `3,006` | `29,939` / `3,025` | `0` additional |
| Certified Binary Accuracy (`human_certified_sample_count = 0`) | `null (0/0 UNDEFINED)` | `null (0/0 UNDEFINED)` | `null (0/0 UNDEFINED)` |

---

## 2. Per-Incident Telemetry Breakdown

### Mode B -> Mode C (`AIS34-DEV-CYCLE2-FINAL-20261130T1150Z`)

| Incident | Rule ID | Raw -> Validated -> Governed | Gov Action / Pub | `ptok` | `ctok` | `1st` / `Trunc` | Grounding | Critical Dropped | Latency (ms) |
|---|---|---|---:|---:|---:|---|---:|---|---:|
| `21614` | `PH_RULE_ANOMALY_DECREASING_EPS` | `TP -> TP -> TP` | `ACCEPT` / `PUBLISHED` | `7,153` | `547` | `True / False` | `1.0` | `[]` | `76,990.82` |
| `15991` | `PH_RULE_ANOMALY_DNS_DEST` | `TP -> TP -> TP` | `ACCEPT` / `PUBLISHED` | `4,287` | `489` | `True / False` | `1.0` | `[]` | `43,015.44` |
| `15580` | `PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT` | `TP -> TP -> TP` | `ACCEPT` / `PUBLISHED` | `4,411` | `540` | `True / False` | `1.0` | `[]` | `47,644.07` |
| `10` | `PH_RULE_EXCESS_DNS_QUERY` | `TP -> TP -> TP` | `ACCEPT` / `PUBLISHED` | `4,041` | `472` | `True / False` | `1.0` | `[]` | `39,042.21` |
| `106` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST` | `TP -> TP -> TP` | `ACCEPT` / `PUBLISHED` | `5,892` | `552` | `True / False` | `1.0` | `[]` | `61,481.25` |
| `15657` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` | `RA -> RA -> AR` | `ACCEPT` / `PUBLISHED` | `4,155` | `425` | `True / False` | `1.0` | `[]` | `37,829.87` |

*(Evidence completeness state across all 6 incidents: `PARTIAL_NON_CRITICAL_TRIMMED`, `critical_evidence_dropped = []` on all 6. Mode A achieved `6/6` `VALIDATED`, `5` `REQUIRES_ATTENTION`, `1` `FALSE_POSITIVE` on `106`, `ptok` `2,564–6,287`, `ctok` `371–607`, mean latency `39,013.53 ms`.)*
