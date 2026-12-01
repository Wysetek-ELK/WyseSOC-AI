# 10 — UPLA Deployment & Runtime Verification

- **Generated:** `2026-11-30` (AIS 3.4 FAST-TRACK Cycle 2 Phase 8)
- **UPLA Execution ID:** `upla-20261130-075724-439a51`
- **Repository & Branch:** `https://github.com/Wysetek-ELK/WyseSOC-AI.git` (`feature/phase3-compact-ui`)
- **Deployed Git Commit SHA:** `1080e2d33021085866c5a0692706e9534d04ad46`
- **Previous Deployed App Commit SHA:** `9a2856b3a95d3b36c4706d131bbafa3d03207c53` (`facd4b303db64f6e368ff9f1bd28e7992898893d` docs HEAD)

---

## 1. Human Approvals & Governance Gates

1. **Pre-Release Governance (`release` profile):** `WARNING` (`0` blocking reasons; `0` new security findings; all `16` backend suites `99/99` passed; `19/19` frontend test files & `next build` passed).
2. **Human Approval Gate 1 (GitHub):** Explicitly approved (`YES`), approval `apr-ede156e6c45f`, remote SHA `1080e2d33021085866c5a0692706e9534d04ad46` verified (`SYNCED_AND_VERIFIED`).
3. **Human Approval Gate 2 (Deployment):** Explicitly approved (`YES`), approval `apr-b63fe44c3d7c`, bound to `server-1@1080e2d33021085866c5a0692706e9534d04ad46`.

---

## 2. Server 1 (`172.26.41.240`) Deployment Verification (`DEPLOYED_AND_VERIFIED`)

Executed via UPLA SSH engine on `server-1` (`/opt/wysesoc-ai`, `staging`):
- Pre-deploy SHA backup recorded at `/var/backups/ai-verdict/prev-sha-upla-20261130-075724-439a51.txt` (`prevSha = 9a2856b3a95d3b36c4706d131bbafa3d03207c53`).
- Exact checkout verified: `deployedSha = 1080e2d33021085866c5a0692706e9534d04ad46`.
- `alembic upgrade head`: **OK** (no pending schema migrations).
- Server-side backend smoke pytest (`test_ais_heavy_tcp_e2e.py`, `test_rule_learning_platform.py`, `test_api_422_remediation.py`): **OK**.
- Server-side frontend production build (`npm run build`): **OK**.
- Systemd services restarted & verified active: `ai-verdict-backend.service`, `ai-verdict-frontend.service`.
- Local health checks passed: `http://127.0.0.1:8000/api/health` and `http://127.0.0.1:3000/login`.

---

## 3. Server 2 (`Verdictum Cortex`) Non-Modification Confirmation

- Server 2 (`Qwen/Qwen3-14B-AWQ`, `vLLM`, `max_model_len = 8192`) was **not targeted, modified, restarted, resized, or touched** during deployment.
