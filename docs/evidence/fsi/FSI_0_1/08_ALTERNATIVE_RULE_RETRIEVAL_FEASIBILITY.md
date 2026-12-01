# 08 — Alternative Rule Retrieval Endpoint Feasibility (`GET /phoenix/rest/dataRequest/rule`)

- **Phase:** `FSI 0.1`
- **Date:** 2026-11-30
- **Investigated Endpoint:** `GET /phoenix/rest/dataRequest/rule`
- **Condition Triggered:** Public CMDB APIs are currently `NOT_VERIFIED / BLOCKED` without FNDN OpenAPI schema and live Supervisor access; therefore alternative endpoint feasibility was investigated offline.

---

## 1. Empirical Investigation Findings

| Investigation Criterion | Offline Finding (Verified from Fortinet Docs & KB) | Live Verification Status |
|---|---|---|
| **Existence in FortiSIEM 7.6.0** | `/phoenix/rest/dataRequest/rule` is documented in Fortinet Knowledge Base articles as an application-server REST endpoint used by the FortiSIEM web UI / admin troubleshooting workflows to inspect correlation rules and `CustomerScope` / sub-pattern state. Note FortiSIEM 7.6.0 rewrote its GUI in Angular 21.2.18 — endpoint behavior in 7.6.0 must be verified live. | `NOT_VERIFIED` (no live 7.6.0 Supervisor) |
| **Official Documentation Status** | **NOT** listed under `/phoenix/rest/pub/` in public Integration API Guide overviews; appears in Fortinet KB troubleshooting tips (not the public Integration API contract). | Confirmed via `docs.fortinet.com` search |
| **Intended for External Integration?** | **No evidence of public external-integration support.** Endpoints under `/phoenix/rest/dataRequest/*` serve internal UI/App-server data requests, whereas official external integration APIs use `/phoenix/rest/pub/*` or `/phoenix/rest/query/*` / `/phoenix/rest/cmdbDeviceInfo/*`. | `UNVERIFIED` (TAC confirmation needed) |
| **Supported API Auth (OAuth Bearer / Basic)** | Unknown whether `/phoenix/rest/dataRequest/rule` accepts OAuth 2.0 Bearer tokens from `/phoenix/rest/pub/security/oauth/token` or requires an authenticated UI session cookie (`JSESSIONID`). | `BLOCKED` |
| **Browser Session Restriction Risk** | Fortinet KB instructions for `/phoenix/rest/dataRequest/rule` explicitly instruct admins to log into the FortiSIEM Supervisor Web UI first and then navigate to the URL in the browser. | High risk of UI-session dependency |
| **Complete XML Definitions** | Historically returns internal rule definitions/metadata, though exact 7.6.0 payload (XML vs JSON, inclusion of `<PatternClause>`, `<Exception>`, built-in vs custom) is unverified. | `BLOCKED` |
| **Organization Isolation & Pagination** | Fortinet 7.6 documentation notes `dataRequest/rule` context behavior across organizations (e.g., org-level rule visibility), but pagination/filtering contracts are undocumented for external callers. | `BLOCKED` |
| **Maintenance & Upgrade Risk** | **High.** Because FortiSIEM 7.6.0 refactored the GUI to Angular 21.2.18 and Fortinet states Basic Auth is slated for deprecation in favor of `/pub/` OAuth tokens, relying on an undocumented internal UI endpoint risks silent schema breaks or removal in 7.6.x/7.7+ patches. | **HIGH UPGRADE RISK** |

---

## 2. Existing Speculative Endpoints in Verdictum AI

`backend/app/services/fortisiem_service.py` (lines 852–861) currently probes:
- `/phoenix/rest/pub/rule/{id}`, `/phoenix/rest/pub/rule`
- `/phoenix/rest/config/rule/{id}`, `/phoenix/rest/config/rule`
- `/phoenix/rest/incident/ruleDetail`

None of these 5 paths appeared in public FortiSIEM 7.6.0 Integration API documentation during FSI 0.1 research, explaining why live rule sync left `43/47` rules as `METADATA_ONLY` stubs.

---

## 3. Mandatory Questions for Fortinet TAC / Product Engineering

If FNDN `2627-fortisiem` OpenAPI specs confirm that CMDB Query (`/phoenix/rest/query/cmdb`) does not return full rule XML:

1. **Public Rule Export API:** Does FortiSIEM 7.6.0 provide any officially supported, read-only public REST API (`/phoenix/rest/pub/*`) to list and export complete correlation rule definitions (including `<PatternClause>`, `<SubPattern>`, `<Exception>`, `<WatchList>`, and `<CustScope>`) in XML or JSON?
2. **CMDB Query Scope for Rules:** In FortiSIEM 7.6.0, does `GET /phoenix/rest/query/cmdb/schema` expose `com.ph.phoenix.model.query.Rule` or `ph_drq_rule`? If so, can `POST /phoenix/rest/query/cmdb` legally return `rule_xml` / pattern definitions, or is it restricted to rule metadata (`name`, `active`, `category`)?
3. **Support Status of `/phoenix/rest/dataRequest/rule`:** Is `GET /phoenix/rest/dataRequest/rule` officially supported for automated external SIEM/SOAR integration on FortiSIEM 7.6.0, or is it strictly an internal Angular GUI endpoint subject to breaking changes?
4. **Authentication & RBAC for Rule Reads:** Does `/phoenix/rest/dataRequest/rule` (or any supported rule export endpoint) support OAuth 2.0 Bearer tokens issued by `/phoenix/rest/pub/security/oauth/token` with a read-only least-privilege role, without interactive browser cookies?
5. **Multi-Tenant Organization Isolation:** In an MSP / multi-org FortiSIEM 7.6.0 deployment, how does the supported API distinguish global built-in rules, custom rules, and per-organization rule overrides/scopes?
6. **Rule Versioning & Audit History:** Does any supported FortiSIEM 7.6.0 API expose rule revision history or `lastModified` timestamps so external consumers can correlate historical incidents to the exact rule version active at incident trigger time?
