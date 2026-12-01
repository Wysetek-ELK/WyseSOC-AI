# 05 — Tenant-Specific Dependency Resolution & Isolation (Phase D)

Implemented in `backend/app/services/dependency_resolution_service.py` and wired across `intelligence_package_builder.py`, `deterministic_cache.py`, `verdict_pipeline.py`, `fortisiem_xml_importer.py`, `rules.py`, `ais32_intelligence.py`, and `ais32_benchmark_service.py`.

## Tenant Propagation Chain
`Incident.customer` -> `RuleMappingService` -> `IntelligencePackageBuilder.load_fsi_rule_context()` -> `load_tenant_dependency_resolution()` -> `DeterministicRuleEngine.execute_rule()` -> `DeterministicCacheService.build_cache_key()` (`tenant_scope`, `dependency_snapshot_hash`) -> `VerdictGovernanceEngine.govern()`.

## Explicit Scope-Resolution Policies
- `GLOBAL` tenant sees only `GLOBAL` rows.
- Specific tenant (`GDC_NOC`, `Demo-SOC`) sees only `GLOBAL` and its own tenant rows (never another tenant's rows).
- Deterministic key-sorted evaluation (never relies on DB query order).
- When only `GLOBAL` exists: `GLOBAL_FALLBACK` applies unless policy is `TENANT_ONLY`.
- When both `GLOBAL` and tenant rows exist:
  - `TENANT_OVERRIDE` -> tenant replaces `GLOBAL`.
  - `TENANT_UNION_GLOBAL` -> deterministic union.
  - `GLOBAL_ONLY` -> `GLOBAL` enforced.
  - `UNSPECIFIED` -> **fails closed** (`AMBIGUOUS_TENANT_GLOBAL_INHERITANCE`) so unverified FortiSIEM inheritance semantics are never guessed.
