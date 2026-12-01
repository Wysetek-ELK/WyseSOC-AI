# 08 — Effective Configuration and Secure Credential Reuse (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part B — Task B3)
- **Date:** 2026-11-30

---

## 1. How the Deployed Connector Resolves Effective Configuration

Audited in `backend/app/config.py` and `backend/app/services/fortisiem_service.py:2283-2536`:
1. **Startup:** `Settings` (`pydantic-settings`) loads `backend/.env` and OS environment variables (`FORTISIEM_HOST`, `FORTISIEM_USERNAME`, `FORTISIEM_PASSWORD`, `FORTISIEM_VERIFY_SSL`, `FORTISIEM_TIMEOUT`, `FORTISIEM_MOCK_FALLBACK`). In `APP_ENV=production`, `Settings.model_post_init()` forces `FORTISIEM_MOCK_FALLBACK = False`.
2. **Cross-Worker Sync:** `FortiSIEMService.sync_runtime_settings()` reads `backend/fortisiem_config_state.json` (which intentionally **excludes** `FORTISIEM_PASSWORD`).
3. **Critical Multi-Worker Credential Finding:** `FortiSIEMService.update_config()` writes non-secret settings to `fortisiem_config_state.json` and `backend/.env`, and **explicitly refuses to write `FORTISIEM_PASSWORD` to `.env`** (`line 2489`). Consequently, if the password was entered via the Agent Configuration UI rather than pre-populated in `/opt/wysesoc-ai/backend/.env`, it exists **only in memory of the single Uvicorn worker** that handled `POST /api/fortisiem/config`, and is NOT shared with the other 3 Uvicorn workers, `ai-verdict-worker.service` (Celery), or `ai-verdict-scheduler.service`!

---

## 2. Non-Secret Effective Configuration Status

```json
{
  "supervisor_configured": true,
  "supervisor_url_reported_by_admin": "https://172.26.26.31",
  "username_reported_by_admin": "super/test",
  "timeout_seconds": 25,
  "fixture_fallback_enabled": false,
  "verify_ssl_reported": false,
  "credential_present_on_server1": true,
  "credential_reusable_from_workstation": false,
  "blocker": "Server 1 SSH blocked by UPLA Gate 2 PreToolUse hook; Server 1 protected APIs return 401 Unauthorized without interactive Admin JWT."
}
```

Per FSI 0.1b policy, **no credentials were printed, extracted, or requested via unauthorized channels**. Authenticated live requests against `172.26.26.31` are therefore **BLOCKED** pending authorized Server 1 runtime execution or read-only credential provisioning alongside trusted TLS.
