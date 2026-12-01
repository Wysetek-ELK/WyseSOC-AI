# 11 — Fresh Live GPU Development Regression (`AIS36-DEV-20261201073348Z`)

- **Run Key:** `AIS36-DEV-20261201073348Z`
- **Cohort:** `AIS_3_2_DEVELOPMENT` (`6` incidents)
- **Inference Endpoint:** Live Server 2 `Qwen/Qwen3-14B-AWQ` (`http://13.204.214.64:8000/v1`, `verdictum-cortex-01`, `max_model_len=8192`, `enable_thinking=false`, `allow_mock_fallback=false`)
- **Mode C Derivation:** Derived deterministically from Mode B (`0` additional GPU calls)
- **Empirical Ground-Truth Scope:** `human_certified_sample_count = 0` (`4 ML_OR_HEURISTIC_CLOSURE`, `2 DEV_DIAGNOSTIC`). Accuracy/recall against human GT-3 are formally **`UNDEFINED`**. Gate `K14` passes on operational/safety/structured-output execution verification.

## Comparative Summary (Mode A vs Mode B vs Mode C)

| Metric | Mode A Standalone | Mode B Validated Hybrid | Mode C Governed Hybrid |
|---|---:|---:|---:|
| Completed Requests | 6/6 (100%) | 6/6 (100%) | 6/6 (100%) |
| 1st-Attempt Structured Validity | 6/6 (100%) | 6/6 (100%) | 6/6 (100%) |
| Truncations / Overflow Rejections | 0 / 0 | 0 / 0 | 0 / 0 |
| Validator Rejections (`schema_rejection_count`) | 0 | 1 (inc `106`) | 1 |
| Mean Claim Grounding Ratio | 1 | 0.9167 | 0.9167 |
| Total Prompt / Completion Tokens | 26155 / 3106 | 30520 / 2695 | Derived from Mode B |
| Mean Latency (ms) | 82335.36 | 92324.56 | 0 extra GPU ms |
| Governance Actions (`HOLD` / `ACCEPT` / `REPLACE`) | N/A | N/A | 4 / 1 / 1 |
| Published Definitive Verdicts | 1 (`106` FP) | 1 validated abstention (`REQUIRES_ATTENTION`) | **0** (`0` unsafe) |

## Per-Incident Mode A / Mode B / Mode C Transitions

| Incident | Rule ID | Mode A | Mode B Raw -> Validated | Mode C Governed | Governance Reason Codes |
|---|---|---|---|---|---|
| `21614` | `PH_RULE_ANOMALY_DECREASING_EPS` | REQUIRES_ATTENTION | `ANALYST_REVIEW` -> REQUIRES_ATTENTION | **`HOLD` -> `NOT_ISSUED`** (`NOT_ISSUED`) | `UNSUPPORTED_RULE_SEMANTICS` |
| `15991` | `PH_RULE_ANOMALY_DNS_DEST` | REQUIRES_ATTENTION | `ANALYST_REVIEW` -> REQUIRES_ATTENTION | **`HOLD` -> `NOT_ISSUED`** (`NOT_ISSUED`) | `UNSUPPORTED_RULE_SEMANTICS` |
| `15657` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` | REQUIRES_ATTENTION | `ANALYST_REVIEW` -> REQUIRES_ATTENTION | **`ACCEPT` -> `ANALYST_REVIEW`** (`PUBLISHED`) | `MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED, UNRESOLVED_RULE_DEPENDENCIES, HISTORICAL_RULE_VERSION_UNVERIFIED, GOVERNANCE_ACCEPTED` |
| `10` | `PH_RULE_EXCESS_DNS_QUERY` | REQUIRES_ATTENTION | `ANALYST_REVIEW` -> REQUIRES_ATTENTION | **`HOLD` -> `NOT_ISSUED`** (`NOT_ISSUED`) | `UNSUPPORTED_RULE_SEMANTICS` |
| `15580` | `PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT` | REQUIRES_ATTENTION | `ANALYST_REVIEW` -> REQUIRES_ATTENTION | **`HOLD` -> `NOT_ISSUED`** (`NOT_ISSUED`) | `UNSUPPORTED_RULE_SEMANTICS` |
| `106` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST` | FALSE_POSITIVE | `TRUE_POSITIVE` -> REQUIRES_ATTENTION | **`REPLACE` -> `ANALYST_REVIEW`** (`PUBLISHED`) | `MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED, UNRESOLVED_RULE_DEPENDENCIES, HISTORICAL_RULE_VERSION_UNVERIFIED, VALIDATOR_REJECTED_DEFINITIVE_VERDICT, REPLACED_TRUE_POSITIVE_WITH_ANALYST_REVIEW` |
