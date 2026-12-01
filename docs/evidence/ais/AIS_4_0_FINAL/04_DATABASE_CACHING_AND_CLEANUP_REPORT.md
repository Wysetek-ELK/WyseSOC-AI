# Stage D–F — Database Indexing, Redis Caching, Background Workers & Cleanup

- **Alembic `024_ais40_perf_and_aaa_indexes`:** Tested `023 -> 024 -> 023 -> head` non-destructively (`test_ais_4_0_performance_and_cache.py`), adding `revoked_tokens`, `users.token_invalid_before`, and 7 composite indexes without touching existing data or frozen cohorts.
- **Query Count & Speedup:** `RuleIntelligenceEngine.get_or_build_contracts_bulk()` executes strictly `2` SQL `SELECT` queries (`test_bulk_contracts_prefetch_eliminates_n_plus_1_queries`), measuring `357.47ms -> 40.86ms` (`8.75x` speedup on `N=200` rules in memory).
- **Celery Beat (`VAI-21`):** Configured `cleanup-expired-auth-and-locks-every-15m` in `celery_app.py` -> `maintenance` queue (`cleanup_expired_auth_and_locks_task`).
- **Safe Dead-Code Cleanup (`VAI-17` & `VAI-19`):** Deleted 13 shadowed legacy route wrappers (`32 -> 21` App Router routes) + `PhasePlaceholder.tsx`, `CompactGovernancePanels.tsx`, and 5 unused template SVGs. Modified frontend files pass ESLint with `0` errors; repo-wide ESLint reduced from `694` (`440E/254W`) to `637` (`410E/227W`).
