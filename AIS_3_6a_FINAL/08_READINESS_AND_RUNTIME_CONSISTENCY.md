# 08 — Readiness & Runtime Consistency (Phase H & O)

## Reconciled Findings
- `classify_rule_support()` in `deterministic_rule_engine.py` now accepts `resolved_dependencies`, and `/api/ais32/overview`, `/api/ais32/contracts/{rule_identifier}`, and `AIS32BenchmarkService.get_ais33_benchmark_readiness()` pass tenant-resolved dependencies into `classify_rule_support()`.
- Previously observed 2-rule difference on live Server 1 between `GET /api/rules/stats` (`3,263`) and `GET /api/ais32/overview` (`3,261`) reflects persisted `AUTHORITATIVE_XML` `Rule.parse_status` vs live `classify_rule_support()` across all 3,862 rules (including 3 non-XML custom rules and 3 `ScheduledSQL_Spike_*` rules).
- `GET /api/ais32/overview` now exposes `readiness_dimensions` separating XML authoritative rules, deterministic syntax support, dependency representation support (`True`), dependency availability, approved contracts, and resolved dependency records.
- `POST /api/rules/dependencies/{dep_id}/resolve` now updates referencing rules using each rule's own `organization_scope`, preventing a single-tenant dependency resolution (`GDC_NOC`) from falsely marking a `GLOBAL` rule globally `EXECUTABLE`.

## Before vs After Operational Counts (Zero Manipulation)
- Operational counts remain unchanged: `3,862` total rules, `3,859` XML, `3,263` executable, `510` dependency-blocked, `86` unsupported/partial, `3` metadata-only, `0/8` priority deps resolved, `14/13,347` (`0.10%`) executable incident coverage, `0/13,347` historical rule validity verified.
- Engineering capability counts: typed IP/CIDR/range `SUPPORTED`, nested `Group@` `SUPPORTED`, tenant-aware resolution `SUPPORTED`, offline validation `SUPPORTED`, resource limits `ENFORCED`.
