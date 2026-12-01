# Stage C — AAA Security, Headers & Multi-Tenant Isolation Verification

Verified by `backend/tests/test_ais_4_0_enterprise_security.py` (5/5 PASS) and `frontend/tests/ais-4-0-ui.test.mjs` (3/3 PASS):
1. JWT claims bind `jti`, `iat`, `iat_ts`, `iss="verdictum-ai"`, `aud="verdictum-ai-api"`, `token_type`.
2. Refresh tokens rejected on access routes (`401`); `/api/auth/refresh` rotates refresh JTIs and blocks replay (`401`).
3. `/logout`, `/change-password`, and admin user edits (`PATCH /api/users/{id}`) revoke active/prior sessions immediately.
4. Brute-force protection returns `429 Too Many Requests` + `Retry-After` after 5 failures and records HMAC-signed `LOGIN_LOCKED`.
5. Cross-tenant IDOR & RBAC tests confirm `SOC Analyst` receives `403` on `/api/audit` and cross-tenant investigations/trust assessments, while `/dashboard/metrics`, `/rules/stats`, `/ais32/overview`, `/tokens/analytics`, `/telemetry/timeline`, `/imports/jobs` isolate strictly to `user.customer`.
6. Response headers enforce `X-Request-ID`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store` on `/api/auth`, and zero `/api/api/*` duplicates.
