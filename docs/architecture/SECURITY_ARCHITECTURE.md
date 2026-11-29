# Verdictum AI — Security Architecture (AIS 3.2b)

- **Revision:** AIS 3.2b
- **Last Verified:** 2026-11-29T10:35:00+05:30

## 1. Implemented Security Controls

1. **Authentication (`backend/app/utils/security.py`, `backend/app/api/auth.py`)**:
   - Password hashing: `bcrypt` (12 salt rounds).
   - Session tokens: `HS256` JWT (`ACCESS_TOKEN_EXPIRE_MINUTES=480`) returned as Bearer token and `HttpOnly`, `SameSite=lax` cookie (`ai_verdict_session`).
   - Production startup validator (`settings.validate_security()`) blocks weak, short (`<32` chars), or default `SECRET_KEY` values (`AV-014`).
2. **Authorization / RBAC (`backend/app/api/deps.py`)**:
   - Enforces `Administrator`, `SOC Analyst`, and `Viewer` permissions. Benchmark execution (`/api/ais32/runs/execute`), evaluation (`/evaluate`, `/three-way-evaluate`), contract approval, and org context approvals require `Administrator`.
3. **Tenant Isolation**:
   - Non-admin users are scoped to `user.customer` for incident visibility, organizational context records, and rule learning profiles (`403` on cross-tenant requests).
4. **Ground Truth Isolation & Blind Review (`blind_review_guard.py`)**:
   - Recursively strips closure/resolution/comments/confidence keys (`sanitize_blind_review_payload`, `HistoricalGroundTruthValidator.sanitize_incident_for_inference`).
   - Masks AI verdicts and historical labels in `blind_review=true` mode for all roles including Admins.
5. **Prompt Injection Defense (`intelligence_package_builder.py`, `universal_prompt_engine.py`)**:
   - Wraps untrusted telemetry inside `<UNTRUSTED_INCIDENT_DATA>` delimiters and detects embedded override instructions (`detect_prompt_injection_signals()`).
6. **Production Mock Rejection (`verdict_pipeline.py`)**:
   - Unconditionally forbids `SIMULATED` model fallback when `APP_ENV=production`.
7. **Upload & Ingestion Guards (`config.py`, `imports.py`)**:
   - Enforces 50 MB upload cap, 250 MB ZIP uncompressed cap, 2,000 file limit, and 50x compression ratio limit.

## 2. Known Security Gaps & Proposed Future Controls

- **Server 1 -> Server 2 Transport (`VAI-4`)**: Currently plaintext HTTP over firewall-restricted IP (`13.204.214.64:8000`). Proposed: TLS/mTLS Nginx/Envoy proxy or WireGuard VPC tunnel.
- **Token Rotation (`VAI-7`)**: Fixed 8h JWT without refresh token rotation. Proposed: Short-lived access token + rotating refresh token.
- **Automated Off-Host Encrypted Backups (`VAI-6`)**: Currently manual/local script only.
- **Dev Endpoint Isolation**: `/api/dev/*` routes are excluded when `APP_ENV=production` (verified in `test_phase1_security_controls.py`).
