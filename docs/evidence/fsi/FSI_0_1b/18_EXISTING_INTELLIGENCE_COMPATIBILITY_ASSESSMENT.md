# 18 — Existing Intelligence Compatibility Assessment (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part D — Task D4)
- **Date:** 2026-11-30

---

## 1. Compatibility Assessment Against `DeterministicRuleEngine` (`EVALUATOR_VERSION = "3.2a.1"`)

Inspected `backend/app/services/deterministic_rule_engine.py` (`RuleExpressionParser`, `DeterministicRuleEngine`) and `FortiSIEMService._parse_xml_rule()` (`backend/app/services/fortisiem_service.py:438-570`):

| Rule Characteristic (`R01`–`R10`) | Live Sample Status | Offline Engine Compatibility Classification | Technical Evidence from Code |
|---|---|---|---|
| **R01 Single-event filter** | `NOT_TESTED` | **`DIRECTLY_COMPATIBLE`** *(once XML parsed)* | `_parse_xml_rule()` extracts `SingleEvtConstr` -> `IF ...`; `RuleExpressionParser` handles `=`, `!=`, `IN`, `NOT IN`, `IS NULL`, `IS NOT NULL`, `>`, `>=`, `<`, `<=`, `RANGE`, `CONTAINS`, `REGEXP`, `MATCHES`, `AND`/`OR`/`NOT`. |
| **R02 Aggregation & threshold** | `NOT_TESTED` | **`DIRECTLY_COMPATIBLE`** *(once XML parsed)* | `_parse_xml_rule()` extracts `GroupEvtConstr` -> `WHERE ...`; `RuleExpressionParser` parses `COUNT`, `COUNT_DISTINCT`, `SUM`, `MIN`, `MAX`, `AVG`. |
| **R03 Multiple `<SubPattern>` blocks** | `NOT_TESTED` | **`PARSER_EXTENSION_REQUIRED` / `UNSUPPORTED_RULE_TYPE`** | `_parse_xml_rule()` naively joins all `SubPattern` `SingleEvtConstr` with `AND` (`line 521`), losing subpattern names/join keys; `_UNSUPPORTED_OPERATOR_PATTERNS` flags `CROSS_SUBPATTERN_JOIN` and `FOLLOWED BY` as `UNSUPPORTED`. |
| **R04 Time-window correlation** | `NOT_TESTED` | **`DIRECTLY_COMPATIBLE`** *(single-subpattern)* | `_parse_window_seconds()` supports `Time window: Ns`, `Window`, `Within`, and `in any N second time window`. |
| **R05 Nested mandatory `WHERE` conditions** | `NOT_TESTED` | **`DIRECTLY_COMPATIBLE`** | Recursive-descent `RuleExpressionParser` handles nested parentheses respecting `NOT > AND > OR`. |
| **R06 `<Exception>` / exclusion clauses** | `NOT_TESTED` | **`PARSER_EXTENSION_REQUIRED`** | `_parse_xml_rule()` ignores `<Exception>` / `<Exclusion>` XML elements completely. |
| **R07 Watchlist dependency** | `NOT_TESTED` | **`EXTERNAL_DEPENDENCY_REQUIRED` + `PARSER_EXTENSION_REQUIRED`** | `_parse_xml_rule()` does not extract `<WatchList>` references; live watchlist values require `/phoenix/rest/watchlist/*` enrichment. |
| **R08 Lookup-table dependency** | `NOT_TESTED` | **`EXTERNAL_DEPENDENCY_REQUIRED` + `DETERMINISTIC_SUPPORT_REQUIRED`** | `RuleExpressionParser` does not evaluate `LookupTableGet`/`LookupTableHas`; requires `/phoenix/rest/pub/lookupTable` + evaluator support. |
| **R09 / R10 Built-in / Org-scoped rules** | `NOT_TESTED` | **`PARSER_EXTENSION_REQUIRED`** | `_parse_xml_rule()` ignores `<CustomerScope>`/`<OrgInclude>`/`<OrgExclude>` and `Rule.rule_id` lacks org scoping. |

**Governance Invariant Preserved:** Successful correlation reproduction establishes `detection_validity` only — never independent maliciousness — preserving `VerdictGovernanceEngine` (`Principle 15 & 16`).
