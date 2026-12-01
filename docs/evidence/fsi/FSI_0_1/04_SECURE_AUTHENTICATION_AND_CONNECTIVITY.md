# 04 — Secure Authentication and Connectivity Validation

- **Phase:** `FSI 0.1`
- **Date:** 2026-11-30
- **Live Probe ID:** `FSI01-LOCAL-DNS-PROBE-20261130T1323Z`
- **Connectivity Status:** **BLOCKED** (Placeholder Supervisor Host + Missing Live Credentials / TLS Trust Bundle)

---

## 1. FortiSIEM 7.6.0 Authentication Mechanisms Investigated

| Mechanism | FortiSIEM 7.6.0 Support | Documentation Findings | Security & Production Assessment |
|---|---|---|---|
| **OAuth 2.0 Client Credentials Grant** | **Supported** (7.5.1+ / 7.6.0) | Endpoint: `/phoenix/rest/pub/security/oauth/token`. Request includes `grant_type="client_credentials"`, `client_id`, `client_secret` (public docs show `GET` with JSON body; verify `POST` in FNDN 7.6.0 spec). Returns `{access_token, token_type: "Bearer", expires_in: 3600}`. | **Preferred for Verdictum AI.** Avoids transmitting long-lived passwords per request; aligns with Fortinet's announced future deprecation of Basic Auth on public APIs. |
| **OAuth 2.0 Refresh Token Grant** | **Supported** (7.5.0+) | Introduced in FortiSIEM 7.5.0 via `Admin > Settings > System > API Token` (requires **OAuth Token** role privilege). | Suitable, though Client Credentials is cleaner for headless server-to-server daemon sync. |
| **API Token Lifecycle & Org Scoping** | **Supported** (7.5.0+ / 7.6.0) | Tokens inherit the creating user's RBAC permissions and organization scope. Fortinet docs specify **Org Full Admin** (logged directly into the target org, not switched from `super`) creates org-scoped tokens. | **Important:** Verify whether a `super` read-only role or per-org read-only service role is needed to read rules across MSP customer organizations. |
| **HTTP Basic Authentication** | **Supported (Legacy / Backward Compatibility)** | Format: `super/<username>:<password>` (Enterprise / Global) or `<org_name>/<username>:<password>` (Multi-tenant). Currently the ONLY method implemented in `FortiSIEMService`. | **Transitional only.** Fortinet documentation notes Basic Auth is slated for future deprecation on public REST APIs. |
| **Browser Session Cookies (`JSESSIONID` / UI Auth)** | **Internal Web UI Only** | Used by Angular GUI (`7.6.0`) and internal `/phoenix/rest/dataRequest/*` calls. | **STRICTLY PROHIBITED** for Verdictum AI production integration (violates least privilege, session expiry, and non-scraping invariants). |
| **TLS & Certificate Requirements** | **HTTPS Mandatory in Production** | FortiSIEM Supervisor listens on HTTPS (`443`). Existing Verdictum code defaults `FORTISIEM_VERIFY_SSL = false`. | **Blocker for Production:** Production must enforce `verify=True` with an uploaded Enterprise/FortiSIEM CA bundle (`FORTISIEM_CA_BUNDLE_PATH`). |

---

## 2. Verification of Candidate OAuth Endpoint (`/phoenix/rest/pub/security/oauth/token`)

- **Documentation Verification:** Confirmed in official Fortinet FortiSIEM 7.5.1/7.6.0 documentation (`API Token` / `OAuth Authentication` guides) as a supported public endpoint (`/pub/security/oauth/token`).
- **Pending Verification (Requires FNDN Spec + Live 7.6.0 Supervisor):**
  - Confirm exact HTTP method supported in 7.6.0 (`GET` with JSON body as shown in KB examples vs `POST` `application/x-www-form-urlencoded` or `application/json`, since some HTTP proxies/load balancers strip `GET` request bodies).
  - Confirm exact token TTL (`expires_in: 3600` documented) and revocation behavior.
  - Confirm whether internal endpoints (if ever evaluated, e.g., `/phoenix/rest/dataRequest/rule`) accept OAuth Bearer tokens or reject them.

---

## 3. Connectivity & Environment Validation Results

### A. Workstation Local Configuration (`backend/.env` & `backend/test_fortisiem_config_state.json`)
- `FORTISIEM_HOST`: `https://siem-supervisor.example.org` (RFC 2606 reserved example domain)
- `FORTISIEM_USERNAME`: `svc_soc_ai`
- `FORTISIEM_VERIFY_SSL`: `false`
- `FORTISIEM_MOCK_FALLBACK`: `true`
- **Read-Only DNS Probe (`2026-11-30T13:23:15Z`):** `socket.getaddrinfo("siem-supervisor.example.org", 443)` failed with `gaierror: [Errno 11001] getaddrinfo failed`.

### B. Server 1 (`verdictum-core-01`, `172.26.41.240`)
- `GET http://172.26.41.240/api/health` returned `HTTP 200 OK` (`status: "healthy"`, `environment: "production"`).
- Server 1's FortiSIEM configuration (`/api/fortisiem/config`, `/api/fortisiem/status`) is protected by Administrator JWT authentication (`401 Unauthorized` unauthenticated, per `VAI-33.1`), and direct SSH to Server 1 is governed by UPLA Gate 2. No unauthorized authentication attempts were made.

---

## 4. Exact Blockers Preventing Live Validation

1. **No Live FortiSIEM 7.6.0 Supervisor Host Reachable:** Local environment uses placeholder `siem-supervisor.example.org`; workstation has no FortiSIEM Supervisor IP/FQDN or network route configured.
2. **No Read-Only Service Account or OAuth Client Credentials:** Neither `client_id`/`client_secret` (with OAuth Token + read-only rule/CMDB/incident permissions) nor a dedicated read-only service account password is available.
3. **No FortiSIEM TLS CA Certificate:** No trusted CA certificate bundle is provisioned for `verify_ssl=True` verification.

*(All secret values remain redacted; zero credentials were written to reports or Git.)*
