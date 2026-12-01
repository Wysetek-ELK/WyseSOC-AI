# Verdictum AI — Deployment, Backup & Disaster Recovery Runbook

- **Canonical Deployment Architecture:** [DEPLOYMENT_ARCHITECTURE.md](../architecture/DEPLOYMENT_ARCHITECTURE.md)
- **Last Verified:** 2026-12-01 (AIS 4.0a)

## 1. Two-Server Topology

- **Server 1 (`verdictum-core-01`, `172.26.41.240`, `/opt/wysesoc-ai`):** Native Ubuntu systemd stack (`postgresql`, `redis-server`, `ai-verdict-backend`, `ai-verdict-worker`, `ai-verdict-scheduler`, `ai-verdict-frontend`, `nginx`). Alembic head: `024_ais40_perf_and_aaa_indexes`.
- **Server 2 (`verdictum-cortex-01`):** vLLM serving `Qwen/Qwen3-14B-AWQ` (`max_model_len=8192`). Kept unchanged; do not restart or alter GPU config without explicit authorization.

## 2. Backup & Disaster Recovery Procedures

- **PostgreSQL Backup (`deployment/scripts/backup_db.sh`):**
  - Produces `pg_dump -Fc -Z 6` (`.dump`) + `.sql.gz` + `.sha256` manifest under `/var/backups/ai-verdict` (`chmod 700` dir, `chmod 600` files, 14-day retention).
  - Covers all database-persisted state: users, `revoked_tokens`, `rules`, `rule_versions`, `rule_dependencies`, `ais32_organizational_contexts`, `incidents`, `investigations`, `analyst_verdict_reviews`, `benchmark_cohorts`, and `audit_logs`.
  - **Application Config Coverage:** `.env` (`/opt/wysesoc-ai/backend/.env`) and Nginx TLS artifacts must be backed up separately to an encrypted secrets vault by the owner.
- **Isolated PostgreSQL Restore Verification (`deployment/scripts/verify_restore_db.sh`):**
  - Verifies `.sha256` checksum and `pg_restore -l` readability, restores into an isolated temporary DB (`ai_verdict_restore_verify_<ts>`), checks `alembic_version` and core table counts, logs duration, and drops the temporary DB on exit.
- **Redis Persistence:** Redis stores ephemeral TTL caches (`ais40:cache:*`, `30s-60s`), brute-force counters (`300s`), and revocation cache mirrored in PostgreSQL `revoked_tokens`. Loss of Redis does not lose authoritative state.
- **Proposed RPO / RTO Targets (Pending Owner Approval):**
  - **RPO:** `<= 24 hours` (nightly `backup_db.sh` cron) or `<= 1 hour` once WAL archiving / hourly snapshots are enabled.
  - **RTO:** `<= 30 minutes` (`pg_restore` from verified `.dump` + `.env` restore + `systemctl restart` + `deployment/scripts/verify_server1.sh`).
- **Pending Owner Infrastructure Actions (`VAI-6`):** Provision external off-host backup volume (`EXTERNAL_BACKUP_DIR`), GPG/KMS backup encryption key, cron schedule, and execute `verify_restore_db.sh` on Server 1.

## 3. Observability & Health Verification

- Health endpoint: `GET /api/health` (DB pool/latency, Redis/Celery queue depth, Server 2 LLM reachability & circuit breaker, `psutil` host metrics) + `X-Request-ID` correlation header + `deployment/scripts/verify_server1.sh`.
