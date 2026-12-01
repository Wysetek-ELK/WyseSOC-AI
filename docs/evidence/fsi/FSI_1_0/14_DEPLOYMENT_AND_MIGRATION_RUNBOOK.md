# 14 — Deployment & Migration Runbook (Server 1 `/opt/wysesoc-ai`)

- **Governance:** Managed strictly under UPLA `FULL_WORKFLOW` (`upla-github-sync` Gate 1 -> `upla-remote-deploy` Gate 2). Direct workstation SSH is blocked by hook outside Gate 2.
- **Pre-Deploy Steps on Server 1 (`/opt/wysesoc-ai`):**
  1. Run DB backup before schema upgrade (`deployment/scripts/backup_db.sh` -> `/var/backups/ai-verdict/`).
  2. Pull approved GitHub commit on branch `feature/phase3-compact-ui` (`git rev-parse HEAD` verified against Gate 1 remote SHA).
  3. Install `defusedxml>=0.7.1` in backend virtualenv (`pip install -r backend/requirements.txt`).
  4. Apply Alembic migration cleanly: `alembic upgrade head` (reaches `021_fsi10_xml_versioning_and_mapping`).
  5. Rebuild & restart frontend (`npm run build` -> `ai-verdict-frontend.service`) and restart backend/workers/scheduler (`ai-verdict-backend.service`, `ai-verdict-worker.service`, `ai-verdict-scheduler.service`).
- **Post-Deploy Verification:**
  1. Verify `/api/health` (`200 OK`, PostgreSQL, Redis, Server 2 `Qwen/Qwen3-14B-AWQ` `ONLINE`).
  2. Reconcile PostgreSQL rule baseline & upload `Rule (1).xml` (`200` rules) via staged preview/confirm on Server 1.
  3. Verify UI `/detection-intelligence`, re-run `Rule (1).xml` idempotency, run `RuleMappingService.reconcile_incidents()`, and run limited Server 2 `Qwen/Qwen3-14B-AWQ` smoke check.
- **Rollback:** `alembic downgrade 020_ais32a_hybrid_governance` + `deployment/scripts/rollback_server1.sh` (non-destructive additive schema).
