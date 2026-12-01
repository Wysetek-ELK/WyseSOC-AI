# 16 — Final Feasibility Decision & Next Phase Recommendation

- **Phase:** `FSI 0.1`
- **Date:** 2026-11-30
- **Primary Feasibility Decision:** **`Decision E — DISCOVERY_BLOCKED`**

---

## 1. Empirical Justification for `Decision E — DISCOVERY_BLOCKED`

While **all offline codebase, Swagger/OpenAPI, official public documentation, architectural design, security assessment, Kanban Board, and system integrity tasks succeeded**, live automated rule-retrieval feasibility on **FortiSIEM 7.6.0** cannot be reliably confirmed or rejected (`Decision A`/`B`/`C`/`D`) until four external environmental blockers are resolved:

1. **Incomplete Swagger/OpenAPI Evidence:** Supplied `FortiSIEM 7.6 FortiSIEM 7.6.0 CMDB+Query.json` (`19` bytes) contains only `{"paths": []}` with no request schemas or endpoint definitions.
2. **FNDN Authentication Gate:** Fortinet's complete FortiSIEM 7.6.0 REST API specifications (`https://fndn.fortinet.net/index.php?/fortiapi/2627-fortisiem/`) require an authenticated FNDN account, preventing automated inspection of the `CMDB Query` request schema and confirming whether any public rule export endpoint exists.
3. **No Reachable Live FortiSIEM 7.6.0 Supervisor or Read-Only Credentials:** Local `backend/.env` configures placeholder `https://siem-supervisor.example.org` (`gaierror 11001`); no live Supervisor URL, read-only OAuth2 `client_id`/`client_secret` (or read-only service credentials), or TLS CA bundle are available in the workstation environment; and Server 1's protected APIs require interactive admin login (`401` unauthenticated).
4. **No Reference 10-Rule GUI XML Export Bundle:** Representative built-in/custom FortiSIEM 7.6.0 GUI rule XML exports were not supplied in this session for side-by-side ground-truth comparison.

---

## 2. Consolidated Answers to the 18 Executive Summary Questions

| # | Question | Evidence-Grounded Answer |
|---|---|---|
| 1 | **Can FortiSIEM 7.6.0 rules be retrieved automatically?** | **`UNVERIFIED / BLOCKED`**. Public documentation confirms CMDB Query APIs (`/phoenix/rest/query/cmdb/schema`, `/phoenix/rest/query/cmdb`) and internal KB endpoint `/phoenix/rest/dataRequest/rule`, while existing `fortisiem_service.py` probes unconfirmed paths (`/pub/rule`, `/config/rule`). Live verification is blocked on FNDN/Supervisor access. |
| 2 | **Is the CMDB Schema API accessible?** | **`BLOCKED`** (`FSI01-LOCAL-DNS-PROBE-20261130T1323Z`: `siem-supervisor.example.org` -> `gaierror 11001`). Endpoint `/phoenix/rest/query/cmdb/schema` is documented since 7.1.0, but not reachable here. |
| 3 | **Can the CMDB Report Query API retrieve rule metadata?** | **`UNVERIFIED / BLOCKED`**. `cmdbReportQueryRes` confirms a tabular query response (`columnNames`, `columnTypes`, `runForOrganization`, `data`, `errorCode`, `totalCount`), but whether `com.ph.phoenix.model.query.Rule` or `ph_drq_rule.*` are exposed via `/phoenix/rest/query/cmdb` requires live schema inspection. |
| 4 | **Can it retrieve complete rule definitions?** | **`UNVERIFIED / BLOCKED`**. Unknown without live `/cmdb/schema` + FNDN `2627-fortisiem` OpenAPI request/response verification; tabular CMDB reports may expose metadata without full XML `<PatternClause>`/`<Exception>` logic. |
| 5 | **Can all mandatory correlation conditions be retrieved?** | **`UNVERIFIED / BLOCKED`** via API; **YES** via official FortiSIEM GUI XML Export (`Option D` -> `POST /api/fortisiem/import-rules-bundle`), though `_parse_xml_rule()` needs expansion for `<Exception>`, `<WatchList>`, and `<CustomerScope>`. |
| 6 | **Is original rule XML available?** | **`UNVERIFIED`** via public CMDB API; **YES** via FortiSIEM GUI XML Export (`Resources > Rules > Export`). |
| 7 | **Are built-in and custom rules supported?** | **`NOT_TESTED / BLOCKED`** via API (requires live Tests B–D and 10-rule comparison). |
| 8 | **Can organization-specific rules be distinguished?** | **`PARTIALLY INDICATED, NOT_VERIFIED`**. `cmdbReportQueryRes` includes `runForOrganization`, and OAuth tokens are org-scoped, but Verdictum's current `Rule.rule_id` (`unique=True`) lacks multi-org separation (`FSI 1.0` registry required). |
| 9 | **Can rules be mapped reliably to incidents?** | **Currently string-matched (`eventType` / `name`) without version or org scoping.** Reliable historical mapping requires the proposed `Versioned Rule Registry` (`incident_rule_mappings` with 6 explicit historical states). |
| 10 | **Is a supported public API sufficient?** | **`NOT_VERIFIED`**. Must be settled by inspecting the FNDN `2627-fortisiem` 7.6.0 OpenAPI export and testing `/phoenix/rest/query/cmdb/schema` live. |
| 11 | **Is an internal endpoint necessary?** | **`UNKNOWN / NOT RECOMMENDED WITHOUT TAC APPROVAL`**. `/phoenix/rest/dataRequest/rule` is an internal/KB endpoint with high Angular 7.6 GUI refactor/upgrade risk and unverified OAuth compatibility. |
| 12 | **Are historical rule versions available from FortiSIEM?** | **No public historical rule-versioning API was found** in FortiSIEM 7.6.0 public documentation; Verdictum AI must maintain its own append-only `rule_versions` registry with content-hash drift detection. |
| 13 | **What security limitations exist?** | Existing code defaults `FORTISIEM_VERIFY_SSL=false`, uses Basic Auth (no OAuth2), omits SSRF host allowlisting, omits `AuditLog` on `/api/fortisiem/*`, leaves runtime-updated passwords out of multi-worker sync, and calls `ET.fromstring` without `_validate_safe_xml_payload()` on incident/event HTTP XML responses. |
| 14 | **What administrator actions are required?** | (1) Download complete FNDN `2627-fortisiem` 7.6.0 OpenAPI JSON/YAML; (2) Provision reachable FortiSIEM 7.6.0 Supervisor URL + CA cert; (3) Create dedicated read-only OAuth2 `client_id`/`client_secret` via `Admin > Settings > System > API Token`; (4) Export 10 representative GUI rule XMLs (`R01`–`R10`); (5) If public API lacks rule XML, raise the 6 TAC questions in `08_ALTERNATIVE_RULE_RETRIEVAL_FEASIBILITY.md`. |
| 15 | **What is the recommended production architecture?** | Modular FortiSIEM Connector + Append-Only Versioned Rule Registry on existing Server 1 (PostgreSQL + Redis + Celery), keeping `Qwen/Qwen3-14B-AWQ` on Server 2 completely isolated from SIEM auth/sync, and using **Option D (Official XML Export)** as the immediate interim bridge (`VAI-8`) until Option A/B is verified. |
| 16 | **Has the existing AIS architecture been preserved?** | **YES (`VERIFIED`)**. Zero modifications to AIS intelligence, prompts, deterministic engine, governance, benchmarks, or ground truth; `35/35` verification tests + `validate_architecture_docs.py` pass. |
| 17 | **Has Server 2 remained operational?** | **YES (`VERIFIED`)**. Observed via Server 1 `http://172.26.41.240/api/health` (`200 OK`, `local_llm.current_s2_health="ONLINE"`, `Qwen/Qwen3-14B-AWQ`, `circuit_breaker_state="CLOSED"`). Server 2 was not touched or restarted. |
| 18 | **What is the single recommended next development phase?** | **FSI 0.1b / Unblock Live CMDB Validation** (execute live read-only schema/query + 10-rule XML comparison once admin provides FNDN OpenAPI spec & Supervisor OAuth credentials), while continuing **`VAI-8` (Authoritative XML Import)** to unblock AIS 3.3a, before initiating **`FSI 1.0`** implementation. |
