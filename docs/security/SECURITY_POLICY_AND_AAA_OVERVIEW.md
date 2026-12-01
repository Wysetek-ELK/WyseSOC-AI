# Verdictum AI — Security Policy, AAA & Transport Overview

- **Canonical Security Architecture:** [SECURITY_ARCHITECTURE.md](../architecture/SECURITY_ARCHITECTURE.md) | [VERDICTUM_AI_ENTERPRISE_PRODUCTION_ARCHITECTURE.md](../architecture/VERDICTUM_AI_ENTERPRISE_PRODUCTION_ARCHITECTURE.md)
- **Last Verified:** 2026-12-01 (AIS 4.0a)

## 1. Authentication, Authorization & Accounting (AAA)

- **JWT & Session Revocation (`backend/app/utils/security.py`, `backend/app/services/token_revocation_service.py`):** HS256 JWTs bound to `jti`, `iat`, `iat_ts`, `iss="verdictum-ai"`, `aud="verdictum-ai-api"`, and `token_type`. Single-use rotating refresh tokens (`POST /api/auth/refresh`) use atomic Redis `SET NX` + DB `RevokedToken` savepoint guards so concurrent refresh replay fails closed (`401`). Logout, self-service password change, and admin role/tenant/password/status updates immediately invalidate prior sessions (`users.token_invalid_before`). Redis outages fail closed to PostgreSQL revocation tables.
- **Brute-Force Protection:** 5 failed logins in 300s trigger `429 Too Many Requests` + `Retry-After` + HMAC-signed `LOGIN_LOCKED` audit record.
- **RBAC & Multi-Tenant Isolation (`backend/app/services/tenant_scope.py`):** Non-admin users (`SOC Analyst`, `Read-Only Viewer`) are isolated to `user.customer` across incidents (including `/model-payload` and `/ai-verdict`), investigations, Sentinel chat (`req.incident_id` attachment & conversation ownership), reviews, learning profiles, prompts, evaluations, reports, and caches (`ais40:cache:*`). Platform `Administrator` routes are enforced both server-side and client-side (`AdminRouteGuard`).
- **Protected Ground-Truth Boundary:** `HistoricalGroundTruth` (`resolution`, `clearedReason`, `comments`) is excluded from `build_model_facing_payload()` and blind reviews.

## 2. Secret & Static Analysis (SAST) Controls

- **Zero Active Production Secret Exposures:** `APP_ENV=production` rejects missing, `<32`-char, or known insecure `SECRET_KEY` values (`backend/app/config.py`); non-production fallback uses an ephemeral `secrets.token_urlsafe(36)` key.
- **SAST Remediations:** Eliminated `curl | sh` / `curl | bash` remote script pipes (`deployment/scripts/install_ubuntu.sh`, `install_ollama_llm.sh`), removed `shell=True` in E2E process spawns, and replaced `client.eval(...)` with Redis `register_script()` (`EVALSHA`) in `distributed_lock.py`.

## 3. Transport Security & Encryption at Rest Posture

| Path / Store | Current Verified Status | Notes / Owner Action |
|---|---|---|
| Browser <-> Server 1 (`172.26.41.240`) | **HTTP Port 80 active (`443` closed)** | Security headers active (`X-Frame-Options: DENY`, `nosniff`, `X-Request-ID`); `COOKIE_SECURE=false` until approved TLS cert (`/etc/ssl/certs/ai-verdict.crt`) is provisioned for `deployment/nginx/ai-verdict.conf`. |
| Nginx <-> Backend/Frontend/PG/Redis | **Localhost `127.0.0.1` loopback** | Isolated within Server 1 host boundary. |
| Server 1 <-> Server 2 (`verdictum-cortex-01`) | **Unencrypted HTTP (IP-allowlisted)** | Server 2 kept unchanged; mTLS/WireGuard tunnel (`VAI-4`) deferred pending maintenance window. |
| Server 1 <-> FortiSIEM (`172.26.26.31:443`) | **HTTPS strict (`verify=True`)** | Blocked by Supervisor self-signed cert (`CN=localhost`, zero SANs); bypass prohibited. |
| Encryption at Rest | **App hashing/HMAC only** | `bcrypt` (12 rounds), `HS256` JWT, HMAC-SHA256 `AuditLog`. Host disk / PostgreSQL / backup GPG encryption requires owner infra & KMS/GPG key provisioning. |
