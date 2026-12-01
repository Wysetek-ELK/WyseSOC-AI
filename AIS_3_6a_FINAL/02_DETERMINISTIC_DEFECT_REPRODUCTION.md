# 02 — Deterministic Defect Reproduction (Phase A)

All three defects reported in `AIS_3_6_SUPERVISOR_DEPENDENCY_EXTRACTION/05_TENANT_SCOPE_AND_NESTED_GROUP_VALIDATION.md` were reproduced with failing tests in `backend/tests/test_ais_3_6a_defect_reproduction.py` **prior** to any code modifications (`3 failed in 1.47s`).

## Defect A — Incorrect CIDR and IP-Range Membership Evaluation
- **Module:** `backend/app/services/deterministic_rule_engine.py:840-843` (`_eval_predicate_3vl`)
- **Previous Behavior:** `IN` and `NOT_IN` evaluated strictly via `obs_l in exp_l` lowercase string equality.
- **Root Cause:** No IP-attribute awareness or `ipaddress` CIDR/range parsing in `IN`/`NOT_IN`.
- **Reproducible Failing Test:** `test_repro_defect_a_cidr_and_ip_range_membership` (`10.20.30.40 IN 10.0.0.0/8` returned `NOT_SATISFIED`; `10.20.30.105 NOT IN 10.20.30.104/29` returned `SATISFIED`).
- **Verdict Impact:** `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` (`srcIpAddr NOT IN (Group@PH_SYS_APP_ACCELOPS,Group@PH_SYS_DEVICE_FSM) AND srcIpAddr IN (Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET)`) would fail to match internal CIDRs and fail to exclude AccelOps/FSM CIDR ranges.
- **Minimum Correction:** Typed IP/CIDR/IP-range evaluation restricted strictly to IP attributes while preserving exact string matching for `eventType` and non-IP attributes.

## Defect B — Incomplete Nested Group Expansion
- **Module:** `backend/app/services/deterministic_rule_engine.py:342-348, 779-791`
- **Previous Behavior:** Single-hop `Group@` lookup only; `RuleExpressionParser.parse()` checked only top-level `dependency_refs`.
- **Root Cause:** Absence of bounded recursive group expansion and missing-child propagation.
- **Reproducible Failing Test:** `test_repro_defect_b_nested_group_expansion` (2-hop `Group@Parent -> Group@Child` returned `NOT_SATISFIED`; `NOT IN` with missing child `Group@MissingChild` returned `RULE_SATISFIED` instead of `UNKNOWN`).
- **Verdict Impact:** False positive satisfaction on `NOT IN` when a parent group contains an unexpanded child reference.
- **Minimum Correction:** `expand_group_dependencies()` with cycle detection, depth bound (`10`), member bound (`10,000`), diamond DAG memoization, and unsupported expression guards wired into both parser and evaluator.

## Defect C — Incorrect Tenant-Specific Dependency Selection & Cache Isolation
- **Modules:** `intelligence_package_builder.py:116-127`, `rules.py:712-769, 1056-1072`, `verdict_pipeline.py:751-775`, `deterministic_cache.py`
- **Previous Behavior:** `load_fsi_rule_context()` filtered `RuleDependency.organization_scope` by `Rule.organization_scope` (`GLOBAL`), ignoring `incident.customer` (`GDC_NOC`, `Demo-SOC`), and merged rows in query order; `get_rule_detail()` omitted scope filtering; `DeterministicCacheService` hashed only dependency keys without values, snapshot digests, or tenant scope.
- **Reproducible Failing Test:** `test_repro_defect_c_tenant_dependency_and_cache_isolation` (`load_fsi_rule_context` returned `{}` for `GDC_NOC` incident on `GLOBAL` rule).
- **Minimum Correction:** Canonical `dependency_resolution_service.py` using `incident.customer`, deterministic sorting, explicit inheritance policies, fail-closed ambiguity handling, API tenant filtering, and `tenant_scope` + `dependency_snapshot_hash` cache key binding.
