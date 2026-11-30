# 14 — Alternative Rule Endpoint Live Validation (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part C — Task C5)
- **Date:** 2026-11-30
- **Target Endpoint:** `GET /phoenix/rest/dataRequest/rule`
- **Live Execution Status:** **`NOT_TESTED / BLOCKED`**

---

## 1. Live & Support Findings

- **Live Test Status:** **`NOT_TESTED` (`BLOCKED`)** — cannot safely execute an authenticated read against `https://172.26.26.31/phoenix/rest/dataRequest/rule` due to:
  1. Unverified self-signed `CN=localhost` TLS certificate (no SAN) on `172.26.26.31`.
  2. Unavailable credential reuse (`super/test` isolated on Server 1).
  3. Unbounded payload risk: `GET /phoenix/rest/dataRequest/rule` without documented pagination/filtering parameters may dump the entire production rule set in a single response.
- **Documentation & Support Findings (Verified Offline):**
  - Appears in Fortinet Knowledge Base troubleshooting workflows (instructing admins to log into the web UI first), **not** in the public Integration API (`/pub/`) specification.
  - High upgrade-compatibility risk on FortiSIEM 7.6.0 (Angular 21.2.18 UI rewrite + Fortinet's Basic Auth deprecation path toward `/pub/` OAuth 2.0 tokens).
- **Fortinet TAC Questions Prepared (Must Be Resolved Before Any Production Use):**
  1. Is `GET /phoenix/rest/dataRequest/rule` an officially supported external integration API in FortiSIEM 7.6.0?
  2. Does it accept OAuth 2.0 Bearer tokens from `/phoenix/rest/pub/security/oauth/token` with a least-privilege read-only role (without browser session cookies)?
  3. Does it support single-rule filtering or pagination (`ruleId`, `custId`, `start`, `size`) to avoid unbounded dumps?
  4. Does FortiSIEM 7.6.0 expose `rule_xml` via `POST /phoenix/rest/query/cmdb` or any `/pub/` rule endpoint instead?
