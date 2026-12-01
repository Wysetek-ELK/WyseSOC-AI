# Stage B — Target Enterprise Architecture & Decision Records

Companion canonical document: `docs/architecture/VERDICTUM_AI_ENTERPRISE_PRODUCTION_ARCHITECTURE.md` (`doc-10` in Backlog.md).
- **ADR-4.0-01:** HttpOnly session + rotating single-use refresh cookies without `localStorage` JWT persistence (`VAI-7`).
- **ADR-4.0-02:** Dual Redis (`ais40:auth:revoked:*`) + PostgreSQL (`revoked_tokens`, `users.token_invalid_before`) fail-closed token revocation.
- **ADR-4.0-03:** Centralized `tenant_scope.py` filtering across all tenant-bearing API routes; `/api/audit` restricted strictly to `Administrator`.
- **ADR-4.0-04:** Non-destructive Alembic `024` composite indexing + `get_or_build_contracts_bulk()` + tenant-isolated Redis read-through caching (`cache_service.py`).
- **ADR-4.0-05:** Preservation of Server 2 (`Qwen/Qwen3-14B-AWQ`) configuration and AIS 3.6a deterministic/governance boundaries (`VAI-4`/`VAI-5`/`VAI-45` remain honestly deferred/blocked).
