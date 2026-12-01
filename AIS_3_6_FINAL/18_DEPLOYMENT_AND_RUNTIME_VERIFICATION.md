# 18 — Deployment and Runtime Verification

- **Server 1 Current Live Commit:** `e06ef07a125c81b7b0dabab48927e36c06043ca7` (`upla-20261201-045045-fabc27`)
- **AIS 3.6 Targeted Fixes Status:** Implemented and verified locally (`backend/app/api/rules.py`, `backend/app/schemas/rule.py`, `backend/app/services/ais32_benchmark_service.py`, `backend/app/services/verdict_semantics_engine.py`, `frontend/src/app/detection-intelligence/page.tsx`, `frontend/src/lib/api.ts`, `backend/tests/test_ais_3_6_readiness.py`); zero Alembic migrations required (`022_fsi10_pg_widen_datasource` unchanged); awaiting UPLA Gate 1 (GitHub) and Gate 2 (Server 1 `/opt/wysesoc-ai`) approval to deploy, followed by `POST /api/rules/reparse`.
- **Server 2 Status:** `Qwen/Qwen3-14B-AWQ` running and completely unchanged.
