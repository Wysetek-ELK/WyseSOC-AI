# Phase 15 — Server 1 Controlled Deployment & Runtime Verification

- **UPLA Workflow:** `FULL_WORKFLOW` (`release` profile) — Execution ID [`upla-20261201-045045-fabc27`](../upla/upla-20261201-045045-fabc27/FINAL_EXECUTION_SUMMARY.md)
- **Gate 1 (GitHub Sync):** Approved (`YES`) -> Pushed & verified remote SHA `e06ef07a125c81b7b0dabab48927e36c06043ca7` on `origin/feature/phase3-compact-ui`
- **Gate 2 (Server 1 Deploy):** Approved (`YES`) -> Deployed to `server-1` (`root@172.26.41.240`, `/opt/wysesoc-ai`)
  - Pre-deploy backup recorded at `/var/backups/ai-verdict/prev-sha-upla-20261201-045045-fabc27.txt`
  - `alembic upgrade head` PASSED (applied pending FSI 1.0 migrations `021` & `022`)
  - Remote backend checks (`test_ais_heavy_tcp_e2e.py`, `test_rule_learning_platform.py`, `test_api_422_remediation.py`) PASSED
  - Remote Next.js `npm run build` PASSED
  - `systemctl restart ai-verdict-backend.service ai-verdict-frontend.service` & localhost health loop PASSED
- **External Workstation HTTP Verification (Post-Restart):**
  - `GET http://172.26.41.240/api/health` -> `200 OK` (PostgreSQL `3.27ms`, Redis `healthy`, `local_llm=Qwen/Qwen3-14B-AWQ`, `current_s2_health=ONLINE`, `circuit_breaker_state=CLOSED`)
  - `GET /login` -> `200`
  - `GET /detection-intelligence` -> `200`
  - `GET /agent-intelligence-studio` -> `200`
  - `GET /human-review-queue` -> `200`
- **Server 2 Status:** Untouched (`Qwen/Qwen3-14B-AWQ`, `max_model_len=8192`).
