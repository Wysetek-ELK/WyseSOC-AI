# 10 — Security and Tenant Isolation Verification (Phase J)

- **Tenant Isolation:** Verified across `GLOBAL`, `GDC_NOC`, and `Demo-SOC` in `load_fsi_rule_context()`, `resolve_tenant_dependencies_from_rows()`, `GET /api/rules/dependencies`, `GET /api/rules/{identifier}`, `POST /api/rules/dependencies/{dep_id}/resolve` (HTTP 403 cross-tenant rejection), and `POST /api/rules/dependencies/validate-offline`.
- **Resource & DoS Bounds:** Enforced `MAX_GROUP_EXPANSION_DEPTH = 10`, `MAX_EXPANDED_GROUP_MEMBERS = 10,000`, cycle detection with ancestor tracking, diamond DAG memoization, and regex length guard (`<= 512`).
- **Cache Poisoning & Stale Snapshot Protection:** `DeterministicCacheService.build_cache_key` now binds `tenant_scope`, `dependency_snapshot_hash`, `EVALUATOR_VERSION`, `GOVERNANCE_POLICY_VERSION`, and full `resolved_deps` values inside `ctx_ver`.
- **Synthetic Injection Prevention:** `SYNTHETIC_TEST_ONLY` fixtures are rejected by `OfflineDependencyValidator` (`allow_synthetic=False`), `POST /api/rules/dependencies/{dep_id}/resolve` (HTTP 400 + DB rollback), and `resolve_tenant_dependencies_from_rows()`.
- **GT & Governance Isolation:** `test_ground_truth_isolation.py`, `test_phase1_security_controls.py`, `test_ais_2_6f_certification_and_blind_review.py`, and `test_structured_output_and_injection.py` all passed inside the 132-test regression run.
- **Unverified Tools:** `ruff` and `pip-audit` are not installed in `backend/venv` (`NOT_VERIFIED`, tracked in `VAI-3`). Frontend ESLint has 694 pre-existing problems (`VAI-19`), zero introduced by AIS 3.6a.
