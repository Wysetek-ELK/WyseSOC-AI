# 04 — Bounded Nested Group Resolution (Phase C)

Implemented `expand_group_dependencies()` and `GroupExpansionResult` in `backend/app/services/deterministic_rule_engine.py`:
- **Recursive Expansion & Bounds:** `MAX_GROUP_EXPANSION_DEPTH = 10`, `MAX_EXPANDED_GROUP_MEMBERS = 10,000`.
- **Safety & Determinism:**
  - Cycle detection via active ancestor path (`A -> B -> A` and self-cycles `A -> A`) without false cycle alerts on diamond DAGs (`A -> B -> D`, `A -> C -> D`).
  - Deterministic member ordering and deduplication (`dict.fromkeys`).
  - Missing child-group detection in both `RuleExpressionParser.parse()` (populates `ast.unresolved_dependencies` & `ast.dependency_issues`) and `_eval_predicate_3vl()`.
  - Unsupported group expression guard (`_UNSUPPORTED_GROUP_EXPR_RE`: `NOT`, `EXCLUDE`, `!`, `AND`, `OR`, ` - `, `STAT_`, `LookupTableHas`) returning fail-closed `UNKNOWN`.
  - Tenant-aware child resolution enforced via `dependency_resolution_service.py` so cross-tenant child references cannot resolve.
- **Source-Specific Limitation:** FortiSIEM-specific inheritance overrides or dynamic exclusion syntax remain subject to authoritative Supervisor validation; unverified expressions stay blocked (`UNKNOWN`).
