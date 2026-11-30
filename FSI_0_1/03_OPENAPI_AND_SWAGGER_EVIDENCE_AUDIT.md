# 03 — OpenAPI and Swagger Evidence Audit

- **Phase:** `FSI 0.1`
- **Date:** 2026-11-30
- **Artifact Audited:** `FortiSIEM 7.6 FortiSIEM 7.6.0 CMDB+Query.json`
- **Observed Local Locations:**
  - `C:\Users\amits\Downloads\FortiSIEM 7.6 FortiSIEM 7.6.0 CMDB+Query.json` (19 bytes)
  - `C:\Users\amits\Downloads\FortiSIEM 7.6 FortiSIEM 7.6.0 CMDB+Query (1).json` (19 bytes)

---

## 1. Inspection of Supplied Swagger/OpenAPI File

Exact contents observed in both files:

```json
{
    "paths": []
}
```

### Audit Findings
1. **Not a Valid Complete OpenAPI/Swagger Specification:**
   - Missing `openapi` (3.x) or `swagger` (2.0) version header.
   - Missing `info`, `servers`/`host`, `basePath`, `securityDefinitions`/`components.securitySchemes`.
   - `paths` is an empty JSON array (`[]`, whereas OpenAPI requires a map/object `{}`) containing **zero endpoints**, zero HTTP methods, zero parameters, and zero request schemas.
   - Missing `components.schemas` / `definitions` (including `cmdbReportQueryReq` and `cmdbReportQueryRes`).
2. **Likely Origin:** Exported from an FNDN API viewer category page (`CMDB+Query`) where endpoint definitions were either unauthenticated/unrendered or exported as an empty wrapper object.
3. **Rule:** This file **cannot** be used to verify endpoint paths, HTTP methods, authentication headers, or queryable rule fields.

---

## 2. Audit of Supplied `cmdbReportQueryRes` Schema Fragment

The administrator supplied a documented response schema named `cmdbReportQueryRes`:

```json
{
  "columnNames": [],
  "columnTypes": [],
  "runForOrganization": [],
  "data": [],
  "errorCode": 0,
  "errorMessage": null,
  "totalCount": 0
}
```

And documented HTTP status codes:
- `HTTP 200` — OK
- `HTTP 401` — Not authorized
- `HTTP 405` — Method not allowed
- `HTTP 503` — Service unavailable

### Empirical & Architectural Evaluation of `cmdbReportQueryRes`

| Observation | Implication for Verdictum AI Connector Design |
|---|---|
| **`HTTP 200` is NOT sufficient for success** | Application-level `errorCode` (`!= 0`) and `errorMessage` (`!= null`) can report query syntax, invalid target entity, permission denial, or backend timeout errors even inside an `HTTP 200` envelope. Connector MUST check `errorCode == 0` explicitly. |
| **Generic tabular report projection** | `columnNames` + `columnTypes` + `data` (row arrays/objects) + `totalCount` confirm this is a **tabular report-query engine**, analogous to FortiSIEM CMDB Reports. It is NOT a dedicated typed Rule XML object API. |
| **Organization context field** | `runForOrganization` indicates multi-tenant scoping in the response, confirming the API is org-aware, though whether it supports per-org filtering or returns active org names requires live + request-schema verification. |
| **Missing Request Schema** | `cmdbReportQueryRes` provides zero visibility into: (a) the exact endpoint URL (`/phoenix/rest/query/cmdb` vs `/phoenix/rest/pub/cmdb/...`), (b) the HTTP method (`POST` vs `GET`, noting `405` is explicitly documented), (c) whether the request body is XML or JSON (`SelectClause`, `Target`, `Filter`, `PageSize`), and (d) which query targets (`Rule`, `Device`, etc.) and attributes are permitted. |
| **`HTTP 405` & `503` signals** | Presence of `405 Method Not Allowed` confirms strict HTTP verb enforcement; `503 Service Unavailable` requires bounded exponential backoff and circuit-breaking in the future connector. |

---

## 3. Conclusion

Swagger/OpenAPI evidence in `FSI 0.1` is **INCOMPLETE**. An authorized FNDN download of the complete FortiSIEM 7.6.0 OpenAPI specification (including `paths` and `components.schemas` for CMDB Query and any Rule endpoints) is a mandatory prerequisite before implementing a production CMDB query client.
