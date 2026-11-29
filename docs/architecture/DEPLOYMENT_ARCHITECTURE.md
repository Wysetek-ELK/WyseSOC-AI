# Verdictum AI — Deployment & Infrastructure Architecture (AIS 3.2b)

- **Revision:** AIS 3.2b
- **Last Verified:** 2026-11-29T10:35:00+05:30

## 1. Authoritative Server Topology

| Server | Logical Hostname | Endpoint / Path | Primary Responsibilities |
|---|---|---|---|
| **Server 1** | `verdictum-core-01` | `172.26.41.240` (`deployDir`: `/opt/wysesoc-ai`) | Nginx, Next.js `:3000`, FastAPI `:8000`, PostgreSQL, Redis `:6379`, Celery Worker, FortiSIEM Scheduler, Governance & Audit |
| **Server 2** | `verdictum-cortex-01` | `13.204.214.64:8000/v1` | vLLM OpenAI-compatible inference API serving `Qwen/Qwen3-14B-AWQ` (`max_model_len=8192`), strictly firewalled to Server 1 |

## 2. Deployment Path Reconciliation (`/opt/wysesoc-ai` vs `/opt/ai-verdict`)

- **Verified Live Production Directory**: `/opt/wysesoc-ai` (confirmed by `.upla/config.json` `deployDir` and UPLA `upla-20261129-035650-cb0fd0` deployment report).
- **Legacy Path References**: Older docs (`DEPLOYMENT.md`), `deployment/systemd/*.service`, `deployment/scripts/install_ubuntu.sh`, and `.upla/config.json` `rollbackStrategy` referenced `/opt/ai-verdict`.
- **AIS 3.2b Resolution**: Updated `deployment/scripts/rollback_server1.sh` and `deployment/scripts/verify_server1.sh` to resolve `/opt/wysesoc-ai` automatically when present (falling back to `/opt/ai-verdict`). Protected files (`deployment/systemd/*`, `.upla/config.json`) were preserved untouched per UPLA `protectedFileModification` rules and flagged for explicit operator update if needed.

## 3. UPLA Deployment Workflow & Health Gates

1. **Gate 1 (GitHub Sync)**: Pushes approved commit on `feature/phase3-compact-ui` and verifies remote SHA (`git ls-remote`).
2. **Gate 2 (Server 1 Deploy)**:
   - Records previous SHA under `/var/backups/ai-verdict/prev-sha-<exec-id>.txt`.
   - Checks out exact verified SHA in `/opt/wysesoc-ai`.
   - Runs `./venv/bin/alembic upgrade head`.
   - Runs deployment gate `pytest` (`test_ais_heavy_tcp_e2e.py`, `test_rule_learning_platform.py`, `test_api_422_remediation.py`).
   - Runs `npm run build` in `frontend/`.
   - Restarts `ai-verdict-backend.service` and `ai-verdict-frontend.service`.
   - Polls `http://127.0.0.1:3000/login` and `http://127.0.0.1:8000/api/health`.
3. **Server 2 Invariant**: Never restarted, reconfigured, or modified during application deployments.
