# 27 — Final Feasibility Decision & Next Phase (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part H — Section 31)
- **Date:** 2026-11-30
- **Primary Feasibility Decision:** **`Decision G — LIVE_DISCOVERY_BLOCKED`**

---

## 1. Evidence Summary Supporting `Decision G — LIVE_DISCOVERY_BLOCKED`

1. **Part A (Existing Rule-Fetching Code Audit):** **YES — Verdictum AI partially contains rule-fetching code**, notably `FortiSIEMService.fetch_rule_from_siem()` (`backend/app/services/fortisiem_service.py:829-889`), called by `sync_all_rules_from_siem()`, `pull_rule_and_register()`, and `IngestionService._auto_create_rule_from_incident()`. However, it probes 8 unverified GET URLs (`/pub/rule*`, `/config/rule*`, `/incident/ruleDetail`), swallows `401/403` errors, lacks CMDB Query (`/query/cmdb/schema`, `/query/cmdb`), and `_auto_create_rule_from_incident()` still falls back to writing runtime `incidentDetail` into `Rule.pattern_logic`.
2. **Part B (Remote Parity & TLS Validation):** Local `HEAD` matches Server 1's UPLA-deployed SHA `1080e2d3` in `/opt/wysesoc-ai` with 100% backend/frontend code parity. FortiSIEM `172.26.26.31:443` is TCP-reachable (`CONNECTED`), unlike FSI 0.1's placeholder host.
3. **Why Live Validation Is Blocked (`LIVE_DISCOVERY_BLOCKED`):**
   - **Blocker 1 (TLS Trust & SAN Mismatch):** `172.26.26.31:443` presents a factory self-signed certificate (`CN=localhost, O=Fortinet`) with **zero SANs** (`SSLCertVerificationError`). `verify=False` / `curl -k` are prohibited.
   - **Blocker 2 (Credential Reuse / Remote Access):** Server 1 remote shell is blocked by the UPLA Gate 2 PreToolUse hook, and Server 1 protected APIs (`/api/fortisiem/*`, `/api/rules/stats`, `/api/ais32/overview`) return `401 Unauthorized` without an interactive Verdictum AI Admin JWT.
   - **Blocker 3 (FNDN OpenAPI Contract):** `FortiSIEM 7.6 FortiSIEM 7.6.0 CMDB+Query.json` contains `{"paths": []}`, and FNDN `2627-fortisiem` requires authenticated access.

---

## 2. Minimum Administrator Actions to Unblock (`Do NOT repeat offline audit`)

1. **Provision Trusted TLS Certificate on `172.26.26.31`:** Install an internal CA-signed certificate bearing `SAN=IP:172.26.26.31` (and Supervisor FQDN) and supply the CA PEM bundle.
2. **Provision Read-Only Discovery Credentials (or Authenticated Server 1 Admin JWT):** Create a dedicated read-only OAuth 2.0 client (`client_id`/`client_secret`) on FortiSIEM (`Admin > Settings > System > API Token`) OR authorize an authenticated Server 1 read-only diagnostic execution.
3. **Supply FNDN OpenAPI Export + 10 Reference GUI XMLs:** Download the full `2627-fortisiem` 7.6.0 OpenAPI spec and export 10 representative rules (`R01`–`R10`) from FortiSIEM GUI (`Resources > Rules > Export`).

---

## 3. Recommended Next Phase

Execute the **bounded live unblock check** (TLS + `/phoenix/rest/query/cmdb/schema` + `/phoenix/rest/query/cmdb` + 10-rule XML comparison) once the 3 items above are supplied, while continuing **`VAI-8` (Authoritative GUI XML Import)** for immediate AIS 3.3a readiness, **before** starting **`FSI 1.0`** implementation.
