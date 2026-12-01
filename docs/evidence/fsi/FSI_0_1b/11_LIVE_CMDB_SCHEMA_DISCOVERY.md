# 11 — Live CMDB Schema Discovery (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part C — Task C2)
- **Date:** 2026-11-30
- **Live Execution Status:** **`BLOCKED`**

---

## 1. Execution & Blocker Record

| Attribute | Value |
|---|---|
| **Candidate Endpoint** | `GET https://172.26.26.31/phoenix/rest/query/cmdb/schema` |
| **HTTP Request Executed?** | **NO** (`BLOCKED` prior to sending credentials) |
| **Blocker 1 (TLS Trust)** | `172.26.26.31:443` presents self-signed `CN=localhost` certificate with **no SAN** (`SSLCertVerificationError`). FSI 0.1b prohibits `verify=False` / `-k`. |
| **Blocker 2 (Credential Reuse)** | Stored `super/test` password on Server 1 (`172.26.41.240`) cannot be reused from workstation (SSH blocked by UPLA Gate 2 hook; protected APIs return `401 Unauthorized`). |
| **Blocker 3 (Contract)** | Complete FNDN `2627-fortisiem` OpenAPI schema unavailable (`CMDB+Query.json` has `paths: []`). |

---

## 2. Candidate Entities & Attributes Status (`RULE_RELATED_SCHEMA_INVENTORY.json`)

- `com.ph.phoenix.model.query.Rule`: Internal Java Hibernate model mapped to backend PostgreSQL `phoenixdb` table `ph_drq_rule` — public CMDB Schema exposure **`NOT_VERIFIED` (`BLOCKED`)**.
- `ph_drq_rule.name`, `ph_drq_rule.active`, `ph_drq_rule.ph_incident_category`, `ph_drq_rule.rule_xml`, `ph_sys_domain.name`: Internal DB columns — public CMDB Schema exposure **`NOT_VERIFIED` (`BLOCKED`)**.
- `CMDB_SCHEMA_SANITIZED.json` explicitly records `"schema_status": "UNAVAILABLE_BLOCKED"` with zero fabricated entries.
