# 12 — Server 1 Deployment & Runtime Verification (Phase N)

- **Pre-Deployment Live Baseline Verified (`http://172.26.41.240/api/health`):**
  - Server 1 (`verdictum-core-01`) `status = healthy`, `environment = production`, `version = 1.0.0`, PostgreSQL `healthy` (`16.19ms`), Redis `healthy`, `Qwen/Qwen3-14B-AWQ` `ONLINE`, `circuit_breaker_state = CLOSED`.
  - Server 1 currently deployed code commit: `8a82eef45c2e37a37e58d7840a00555269190473` (prior to AIS 3.6a edits).
- **AIS 3.6a Deployment Status:** **Awaiting Explicit UPLA Gate 1 (GitHub) and Gate 2 (Server 1 Deployment) Owner Approvals** (Gate `E17`).
- **Deployment Scope When Approved:**
  - Migration `023_ais36a_dependency_governance_fields` (additive nullable/defaulted columns on `rule_dependencies`; preserves all 244 dependency rows, 3,862 rules, 13,347 incidents, and immutable `rule_versions`).
  - Backend services & APIs (`backend/app/...`); zero frontend code edits; zero Server 2 changes.
  - Rollback point: `8a82eef45c2e37a37e58d7840a00555269190473` + `alembic downgrade 022_fsi10_pg_widen_datasource` + `deployment/scripts/rollback_server1.sh`.
- **Server 2 Verification:** `Qwen/Qwen3-14B-AWQ` on `verdictum-cortex-01` remained running and untouched throughout AIS 3.6a.
- **FortiSIEM Verification:** Zero Supervisor SSH, DB, TLS-bypass, or credential-discovery actions attempted.
