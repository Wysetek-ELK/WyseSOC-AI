# 18 — Final Acceptance & AIS 4.0 Engineering Readiness (Phase Q)

## Decision Summary
- **AIS 3.6a Engineering Acceptance:** **PASS (Local Engineering Complete; Gate `E17` Server 1 Deploy Pending Explicit UPLA Gate 1/2 Approval)** — 19/20 engineering gates `PASS`, 1/20 (`E17`) awaiting owner Gate 1/2 deployment approval.
- **Operational Intelligence Readiness:** **BLOCKED** (`0/8` authoritative dependencies, `0/4` pilot rules executable, `0/40` blind GT-3, `0/4` pilot contracts, `0` org context).
- **Protected Pilot (`AIS_3_3_PILOT_COHORT`) GO/NO-GO:** **NO-GO** (`11 PASS`, `1 PARTIAL_WARNING`, `8 FAIL`).
- **AIS 4.0 Engineering Development Readiness:** **READY** (parallel production architecture development may begin once AIS 3.6a code is reviewed/deployed, preserving the frozen `AIS_3_6a_FROZEN_ENGINEERING_BASELINE`).
- **Production Release Readiness:** **BLOCKED** until operational intelligence acceptance (`K03`–`K08`, `K13`, `K20`) and AIS 4.0 hardening complete.

## AIS 4.0 Production Architecture Boundaries Audited (No Broad AIS 4.0 Changes Applied in 3.6a)
| Domain | Current Baseline Observed | AIS 4.0 Target Boundary |
|---|---|---|
| Authentication & Session | HS256 JWT (8h TTL), bcrypt 12 rounds, `change-password` | Refresh token rotation (`VAI-7`), stricter session revocation |
| Authorization, RBAC & Tenant Isolation | `require_admin`/`require_analyst`, `user.customer` isolation + AIS 3.6a tenant dep resolver | Unified policy enforcement across all legacy/new endpoints |
| Accounting & Audit (AAA) | `AuditLog` with optional `AUDIT_SIGNING_KEY` HMAC | Comprehensive AAA coverage & immutable audit export |
| API Security & Route Hygiene | `main.py` mounts `/api` + `/api/v1`; `health.py` exposes `/health` & `/api/health` | Clean duplicate mounts (`VAI-20`), security headers, rate limiting |
| Frontend & UI Simplification | Next.js 16.4.5 (32 routes), 694 pre-existing ESLint issues | Clean ESLint gate (`VAI-19`), retire legacy 7-tab AIS view (`VAI-26`) |
| PostgreSQL, Redis & Backups | PG `pool_size=20`, Alembic `023`, Redis `redis://127.0.0.1:6379/0` | Automated off-host `pg_dump -Fc` / WAL (`VAI-6`), Redis ACL/TLS |
| Encryption in Transit / Secrets | Nginx TLS ingress; Server 1<->2 HTTP; FortiSIEM `FORTISIEM_VERIFY_SSL=false` | Server 1<->2 mTLS/VPC (`VAI-4`), FortiSIEM CA SAN TLS, secret rotation |
| Background Jobs & Observability | Celery queues (`live_triage`, `simulation_replay`, `maintenance`), `fortisiem_scheduler` | Scheduler/Celery Beat alignment (`VAI-21`), Server 2 NVML/DCGM telemetry (`VAI-5`) |
| Dead Code & Performance | CCA 1.0 audit complete; `VAI-17` batch cleanup pending | Dead-code removal (`VAI-17`) without altering frozen baseline |
