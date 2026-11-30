# 08 — External Dependency Registry & Fail-Closed Handling

- **Extracted External Dependencies (`Rule (1).xml`, 200 Rules):** `40` `RuleDependency` records persisted across `17` rules (`UNRESOLVED_RULE_DEPENDENCIES.json`):
  - `Group@...` (`EVENT_GROUP` & `DEVICE_GROUP`, e.g., `Group@PH_SYS_EVENT_DomainAccountLocked`, `Group@PH_SYS_DEVICE_Network`)
  - `DynWatchLists` (`DYNAMIC_WATCHLIST_OUTPUT`, e.g., `PH_DYNLIST_ACCT_LOCKOUT`, `PH_DYNLIST_MALWARE_FOUND`)
  - `DeviceToCMDBAttr:...` (`CMDB_THRESHOLD_ATTR`, e.g., `ACIHealthScoreThreshCrit`, `ACIHealthScoreThreshWarn`)
- **Fail-Closed Deterministic Execution (`backend/app/services/deterministic_rule_engine.py`):**
  - Unresolved `Group@` or `DeviceToCMDBAttr` dependencies never guess membership: `Rule.parse_status = "DEPENDENCY_REQUIRED"`, `execution_eligibility = "BLOCKED_MISSING_DEPENDENCY"`, and predicate evaluation returns `ThreeValuedStatus.UNKNOWN` with `UNRESOLVED_DEPENDENCY` recorded in `CorrelationExecutionResult.unresolved_dependencies`.
  - When administrators resolve dependency membership via `POST /api/rules/dependencies/{dep_id}/resolve` (`membership_available = True`, `members_json = [...]`), `DeterministicRuleEngine` automatically evaluates multi-item `Group@` membership via AST.
- **Stage-1 Count Breakdown:** `15` rules strictly `DEPENDENCY_REQUIRED`; `2` additional rules have `UNRESOLVED_DEPENDENCIES` alongside partial/unsupported operators (`17` total dependency warnings).
