# 18 — Deployment and Runtime Verification

- **UPLA Execution ID:** `upla-20261201-060857-77aa4b` (`FULL_WORKFLOW`, `profile=release`, `finalStatus=COMPLETED_FULL_WORKFLOW`)
- **Gate 1 (GitHub Sync):** Approved (`YES`) -> pushed commit `8a82eef45c2e37a37e58d7840a00555269190473` to `feature/phase3-compact-ui` (`remoteShaVerified=true`).
- **Gate 2 (Remote Deployment):** Approved (`YES`) -> deployed to `server-1` (`172.26.41.240`, `/opt/wysesoc-ai`), `deployedSha=8a82eef45c2e37a37e58d7840a00555269190473`, pre-deploy backup recorded at `/var/backups/ai-verdict/prev-sha-upla-20261201-060857-77aa4b.txt` (`prevSha=b48135f8ba894007f1a8d0a6ce7cc928b16ecbdb`).
- **Remote Verification (`server-1`):** `alembic upgrade head` (0 new migrations, `022_fsi10_pg_widen_datasource` preserved), remote `pytest` (`test_ais_heavy_tcp_e2e.py`, `test_rule_learning_platform.py`, `test_api_422_remediation.py`) PASS, `npm run build` PASS, `ai-verdict-backend.service` + `ai-verdict-frontend.service` restarted, `/api/health` returned `healthy` (PostgreSQL `1.4ms`, Redis OK, `Qwen/Qwen3-14B-AWQ` `ONLINE`, circuit `CLOSED`).
- **Post-Deploy Action Remaining (Owner):** Run `POST /api/rules/reparse` as Administrator on Server 1 to refresh stale `d510ab4` `parse_status` rows.
- **Server 2 Status:** `Qwen/Qwen3-14B-AWQ` running (`ONLINE`) and completely untouched.
