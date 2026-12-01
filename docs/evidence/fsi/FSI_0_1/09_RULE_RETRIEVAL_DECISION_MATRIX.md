# 09 — Rule Retrieval Decision Matrix

- **Phase:** `FSI 0.1`
- **Date:** 2026-11-30
- **Allowed Statuses:** `RECOMMENDED`, `CONDITIONALLY_RECOMMENDED`, `FALLBACK_ONLY`, `NOT_RECOMMENDED`, `NOT_VERIFIED`

---

## 1. Option Evaluation Matrix

| Criterion | Option A: Supported Public CMDB API (`/query/cmdb`) | Option B: Other Supported Public Rule API (`/pub/rule` etc.) | Option C: Alternative Endpoint (`/dataRequest/rule`) | Option D: Official XML Export & Controlled Import | Option E: Direct PostgreSQL (`phoenixdb`) Extraction |
|---|---|---|---|---|---|
| **Vendor Support** | **High** (Public API since 7.1.0; FNDN `2627-fortisiem`) | **High if present** (no public `/pub/rule` confirmed in 7.6.0 docs) | **Low / Unverified** (internal UI/KB path) | **High** (Official FortiSIEM GUI `Resources > Rules > Export` + existing Verdictum `/import-rules-bundle`) | **None / Unsupported** (violates vendor boundary & FSI 0.1 policy) |
| **Security** | High (supports OAuth2/TLS) | High if `/pub/` | Low/Medium (may require broader UI/session privs) | High (XXE/size-guarded offline XML upload by Admin) | **Unacceptable** (direct prod DB creds & lateral risk) |
| **Authentication** | OAuth 2.0 Bearer (`7.5.1+`) / Basic | OAuth 2.0 Bearer / Basic | Unverified for OAuth Bearer; often cookie/UI-bound | Verdictum Admin RBAC (`require_role(["Administrator"])`) | Superuser / `phoenix` DB credentials |
| **Rule Completeness** | `UNVERIFIED` (may return tabular metadata only, not `rule_xml`) | `UNVERIFIED` (existence unconfirmed) | `UNVERIFIED` (historically returns rule XML/JSON in KB) | **100% Complete** (native `<Rule><PatternClause><SubPattern>`) | Complete (`ph_drq_rule.rule_xml`), but prohibited |
| **Correlation Accuracy** | `UNVERIFIED` | `UNVERIFIED` | `UNVERIFIED` | **Exact** (authoritative XML conditions, windows, aggregations) | Exact, but prohibited |
| **Organization Isolation** | `runForOrganization` present in `cmdbReportQueryRes` | `UNVERIFIED` | `UNVERIFIED` | Explicit (tenant-mapped on controlled import) | Risk of cross-tenant DB leakage |
| **Automation Capability** | **Full** (scheduled polling) | **Full** | Conditional (breaks if UI session required) | **Manual / Semi-automated** (Admin export -> API/UI import) | N/A (prohibited) |
| **Upgrade Compatibility** | **High** | **High** (if `/pub/`) | **Low** (Angular 7.6 GUI refactor risk) | **High** (official export schema stable across versions) | **Very Low** (internal schema coupling) |
| **Operational Complexity** | Low–Medium | Low | High (TAC/session fragility) | Low (already implemented in `fortisiem_service.py`) | High & Unsafe |
| **Scalability** | Good (paginated query) | Good | Unknown | Moderate (batch XML bundle up to 10 MB) | N/A |
| **Historical Versioning** | Requires Verdictum Versioned Registry (`lastModified` check) | Requires Verdictum Versioned Registry | Requires Verdictum Versioned Registry | **Supported** via SHA-256 hash + Verdictum Versioned Registry | Requires external snapshotting |
| **Maintainability** | High | High | Low | High | Unacceptable |
| **Production Suitability** | **High** (if complete XML verified) | **High** (if endpoint exists) | **Low** without written Fortinet TAC support | **High as Interim / Fallback** (safe, auditable, zero undocumented APIs) | **PROHIBITED** |
| **Assigned Status** | **`NOT_VERIFIED`** | **`NOT_VERIFIED`** | **`NOT_VERIFIED`** *(and `NOT_RECOMMENDED` unless TAC confirms public OAuth support)* | **`FALLBACK_ONLY`** *(Recommended immediate interim path for `VAI-8` while Option A/B FNDN check completes)* | **`NOT_RECOMMENDED`** |

---

## 2. Strategic Recommendation

1. **Immediate Unblocking Path (`FSI 0.1` Follow-up):** Obtain the complete FNDN `2627-fortisiem` 7.6.0 OpenAPI export and execute live read-only validation against Option A (`/phoenix/rest/query/cmdb/schema` & `/phoenix/rest/query/cmdb`) and verify whether any Option B (`/pub/` rule endpoint) exists.
2. **Immediate Operational Continuity (`VAI-8` / `AIS 3.3a`):** While API discovery is blocked, **Option D (`Official XML Export and Controlled Import`)** is the **only verified, vendor-supported, production-safe mechanism** to populate complete correlation logic into Verdictum AI without violating security or support boundaries.
3. **Hard Boundary:** Do **NOT** implement Option C (`/dataRequest/rule`) or Option E (`phoenixdb`) in production without explicit Fortinet TAC written confirmation (for C), and **never** implement Option E.
