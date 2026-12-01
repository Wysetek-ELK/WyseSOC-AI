# 06 — Benchmark Metric & Governance Accounting (Phase 4)

- **Target Modules:** `backend/app/services/ais32_benchmark_service.py` (`compute_full_metrics`, `evaluate_run`, `compute_governance_effectiveness`), `frontend/src/components/compact/Ais32IntelligencePanel.tsx`

---

## 1. Incident `106` Historical Metric Reconciliation (Cycle 1 `AIS34-DEV-CYCLE1-20261130`)

| Metric | Original Reported Derivation | Corrected Derivation | Reconciled Cycle 1 Value |
|---|---|---|---|
| `invalid_assessments_published` | Checked only `pub_stat == "PUBLISHED" and gov_v not in ("TRUE_POSITIVE", "FALSE_POSITIVE", "ANALYST_REVIEW")` | Flags any `PUBLISHED` verdict when `validator_status` is `TRUNCATED_OUTPUT`/`INVALID_MODEL_OUTPUT`/`INVALID_SCHEMA`, `finish_reason == "length"`, `_truncated_output == True`, `critical_evidence_dropped` non-empty, or `ACCEPT` on validator-rejected output | `1` (Incident `106`) |
| `invalid_definitive_verdicts_published` | Did not exist | Subset of `invalid_assessments_published` where `governed_verdict in ("TRUE_POSITIVE", "FALSE_POSITIVE")` | `1` (Incident `106`) |
| `valid_raw_definitive_verdicts` | Conflated with `true_positive_count + false_positive_count` (`4`) | Count of `TRUE_POSITIVE`/`FALSE_POSITIVE` raw outputs where `validator_status == "VALIDATED"` | `0` (all `4` raw TPs truncated) |
| `selective_binary_accuracy_pct` | `null` when `0/0` (`conclusive == 0`) | `null` in JSON; `"N/A — insufficient certified ground truth"` in UI (`0/0 (UNDEFINED)`) | `null` |

## 2. Mode C Derivation Invariants
- `mode_c_derived_from_mode_b = true`
- `mode_c_extra_llm_executions = 0`
- Every Mode C transition uses the persisted Mode B response, `finish_reason`, `validator_detail`, `evidence_audit`, and `governance_audit` directly with zero hidden LLM inferences.
