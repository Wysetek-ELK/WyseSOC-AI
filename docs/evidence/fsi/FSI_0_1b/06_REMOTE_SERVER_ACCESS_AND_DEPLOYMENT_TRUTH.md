# 06 — Remote Server Access and Deployment Truth (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part B — Task B1)
- **Date:** 2026-11-30
- **Targets:** Server 1 (`172.26.41.240`) | FortiSIEM Supervisor (`172.26.26.31`)

---

## 1. Remote Access & Deployment Verification Results

| Check | Mechanism | Observed Result | Authoritative Evidence |
|---|---|---|---|
| **Server 1 SSH (`root@172.26.41.240`)** | `ssh -i C:\Users\amits\.ssh\upla_server1_ed25519` | **`BLOCKED`** | Workstation PreToolUse hook denied execution: `UPLA Gate 2 Enforcement: Direct remote SSH/SCP/rsync/plink operation is blocked in FULL_WORKFLOW mode.` |
| **Server 1 Deployment Directory** | Inspected `.upla/config.json` + UPLA `upla-20261130-075724-439a51` `DEPLOYMENT_REPORT.md` | **`/opt/wysesoc-ai`** (confirmed; `/opt/ai-verdict` is a legacy reference) | `DEPLOYMENT_REPORT.md`: `Checked out and verified exact Git SHA 1080e2d33021085866c5a0692706e9534d04ad46 in /opt/wysesoc-ai`. |
| **Server 1 HTTP Health (`/api/health`)** | `GET http://172.26.41.240/api/health` | **`200 OK` (`healthy`)** | `environment="production"`, PostgreSQL connected (`latency_ms=1.78`), Redis reachable, Server 2 `Qwen/Qwen3-14B-AWQ` `ONLINE`. |
| **Server 1 Frontend (`:3000/login`)** | `GET http://172.26.41.240:3000/login` | **`200 OK`** | Next.js application serving login page. |
| **Server 1 Protected Diagnostic APIs** | `GET /api/fortisiem/status`, `/api/fortisiem/config`, `/api/rules/stats`, `/api/ais32/overview` | **`401 Unauthorized`** | All protected endpoints enforce JWT/cookie auth (`Authentication required. Please log in.`). No interactive Admin JWT is available in this session. |
| **FortiSIEM (`172.26.26.31:443`) TCP** | Direct TCP socket from workstation | **`CONNECTED`** | Unlike FSI 0.1's placeholder host, `172.26.26.31:443` is directly reachable over TCP from this network. |

---

## 2. Exact Access Blockers

1. **Direct Remote Server 1 Shell Blocked:** UPLA Gate 2 PreToolUse hook prohibits direct SSH execution from the workstation outside an approved Gate 2 deployment.
2. **Server 1 Protected API Auth Required:** Existing diagnostic endpoints (`/api/fortisiem/status`, `/api/fortisiem/config`, `/api/rules/stats`, `/api/ais32/overview`) require an authenticated Verdictum AI Administrator token (`401` without login).
3. **No Arbitrary Proxy Created:** Per FSI 0.1b scope restrictions, no unauthenticated proxy or command-execution endpoint was added.
