# 10 — Deterministic Engine Extensions & Parser Validation

- **Extensions (`backend/app/services/deterministic_rule_engine.py`):**
  - Added `CONTAIN` / `NOT CONTAIN` operator normalization cleanly aligned with `CONTAINS` / `NOT_CONTAINS`.
  - Fixed FortiSIEM XML `REGEXP ("...")` wrapping without corrupting inline regex flags such as `(?i)(MicrosoftEdge|onedrive)`.
  - Fixed `_OP_PATTERN` to accept zero-space symbolic predicates seen in native exports (`threatLevel="Questionable"`, `eventType ="Cisco_ACI_Fault_Record"`).
  - Updated `COUNT_DISTINCT` evaluation to resolve canonical event attributes via `_resolve_event_attr()`.
  - Added `extract_rule_dependencies()`, fail-closed `Group@` resolution, and `RuleExpressionParser.to_ast_dict()`.
- **Full `Rule (1).xml` (`200` Rules) Stage-1 Parse Results (`RULE_PARSER_VALIDATION_RESULTS.json`):**
  - `EXECUTABLE` (`COMPLETE_AND_EXECUTABLE` / `ELIGIBLE`): **182** (`91.0%`)
  - `DEPENDENCY_REQUIRED` (`BLOCKED_MISSING_DEPENDENCY`): **15** (`7.5%`)
  - `PARTIALLY_SUPPORTED` (`BLOCKED_UNSUPPORTED_SYNTAX`): **2** (`1.0%`)
  - `UNSUPPORTED` (`BLOCKED_UNSUPPORTED_SYNTAX`): **1** (`0.5%`, uses `FOLLOWED_BY`)
  - `INVALID`: **0** (`0.0%`)
