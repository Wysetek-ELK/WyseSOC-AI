# 10 — FortiSIEM Native API Contract Verification (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part C — Task C1)
- **Date:** 2026-11-30
- **FSI 0.1 Reuse:** Builds directly on `FSI_0_1/02_FORTISIEM_7_6_API_CAPABILITY_INVENTORY.md` and `FSI_0_1/03_OPENAPI_AND_SWAGGER_EVIDENCE_AUDIT.md`.

---

## 1. Contract Verification Status (FortiSIEM 7.6.0)

- **FNDN Portal (`https://fndn.fortinet.net/index.php?/fortiapi/2627-fortisiem/`):** Requires authenticated FNDN account; inaccessible from automated session.
- **Supplied Swagger (`FortiSIEM 7.6 FortiSIEM 7.6.0 CMDB+Query.json`):** Contains only `{"paths": []}` (19 bytes) — unusable as an endpoint/request schema contract.
- **Confirmed from Public Fortinet Docs (`docs.fortinet.com`):**
  - Public CMDB Query APIs (7.1.0–7.6.0): `GET /phoenix/rest/query/cmdb/schema`, `POST /phoenix/rest/query/cmdb` (`cmdbReportQueryRes`).
  - Public OAuth 2.0 (7.5.1–7.6.0): `GET /phoenix/rest/pub/security/oauth/token` (`client_credentials` grant).
  - Public Incident/Event APIs: `/phoenix/rest/pub/incident`, `/phoenix/rest/pub/incident/triggeringEvents`, `/phoenix/rest/query/eventQuery`, `/pub/v2/query/events/structured` (new in 7.6.0).
  - **Absent from Public Docs:** `/phoenix/rest/pub/rule`, `/phoenix/rest/config/rule`, `/phoenix/rest/incident/ruleDetail` (currently probed by `fetch_rule_from_siem()`).
- **Unverified Without FNDN OpenAPI Export:** Exact `POST /phoenix/rest/query/cmdb` request XML/JSON schema, supported CMDB query targets (`com.ph.phoenix.model.query.Rule` vs `Device`), and installed FortiSIEM build confirmation on `172.26.26.31` (since HTTPS discovery is blocked on TLS & credential access).
