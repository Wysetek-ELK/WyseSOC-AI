# Phase 5 — Deterministic Rule Engine Validation

- **Hardened `RuleExpressionParser` & `DeterministicRuleEngine` (`EVALUATOR_VERSION=3.5.0`):**
  - `_mask_quoted_literals()` prevents quoted `where`/`Window`/`GROUP BY` inside `REGEXP` patterns from truncating `IF`/`WHERE` sections (`0/3,864` invalid rules).
  - Tracked inner quotes inside `IN (...)`/`BETWEEN (...)` token scans.
  - Added `STATISTICAL_BASELINE_FUNCTION` (`STAT_AVG`, `STAT_STDDEV`) and `EXTERNAL_LOOKUP_FUNCTION` (`LookupTableHas`) detection, `BETWEEN`/`NOT BETWEEN`, and multi-`WHERE OR`/`AND` aggregate execution.
- Validated synthetic 3VL fixtures for all 3 Web Policy pilot rules across unresolved `Group@` (`PARTIAL`), satisfied, deficit (`2 < 5`), and unmapped filter scenarios in [test_ais_3_5_readiness.py](../../backend/tests/test_ais_3_5_readiness.py).
- **Results:** [PILOT_RULE_READINESS.json](PILOT_RULE_READINESS.json), [PILOT_RULE_EXECUTION_TEST_RESULTS.json](PILOT_RULE_EXECUTION_TEST_RESULTS.json)
