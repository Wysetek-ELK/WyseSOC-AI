# 05 — CMDB Schema API Discovery

- **Phase:** `FSI 0.1` (Highest-Priority Investigation)
- **Date:** 2026-11-30
- **Live Schema Status:** **BLOCKED / UNAVAILABLE** (See `CMDB_SCHEMA_SANITIZED.json`)

---

## 1. Investigation of Candidate Endpoint (`/phoenix/rest/query/cmdb/schema`)

| Attribute | Findings from Official Documentation | Live Verification |
|---|---|---|
| **Endpoint Path** | `/phoenix/rest/query/cmdb/schema` (and companion query endpoint `/phoenix/rest/query/cmdb`) | **BLOCKED** (No live Supervisor reachable) |
| **Introduced Version** | FortiSIEM **7.1.0** ("CMDB Query API" in Integration API Guide) | Applicable to 7.6.0 (unverified live) |
| **HTTP Method** | `GET` documented in Fortinet cURL examples (`curl -H "Authorization: Basic ..." https://<IP>/phoenix/rest/query/cmdb/schema`) | **BLOCKED** |
| **Authentication** | HTTP Basic Auth (`super/<user>:<pass>` or `<org>/<user>:<pass>`) or OAuth Bearer (`7.5+`) | **BLOCKED** |
| **Documented Purpose** | Returns the CMDB schema definition (available queryable entities/classes, attributes, data types, filters) used to construct valid CMDB Report Query payloads. | **BLOCKED** |

---

## 2. Investigation of Candidate Target & Database Identifiers

The prompt identified candidate query target and report attributes for verification:
- Candidate Query Target: `com.ph.phoenix.model.query.Rule`
- Candidate Report Attributes:
  - `ph_drq_rule.ph_incident_category`
  - `ph_drq_rule.name`
  - `ph_sys_domain.name`
  - `ph_drq_rule.active`

### Empirical Documentation Findings (Strict Separation: Internal DB vs Public API)

1. **`ph_drq_rule` is an internal PostgreSQL (`phoenixdb`) table:**
   - Official Fortinet KB articles explicitly document `ph_drq_rule` as the backend PostgreSQL table in `phoenixdb` storing correlation rules (e.g., `psql -U phoenix phoenixdb -tc "select rule_xml from ph_drq_rule where creation_type=1"`).
   - `ph_sys_domain` is the corresponding backend `phoenixdb` domain/organization table.
2. **`com.ph.phoenix.model.query.Rule` is an internal Java Hibernate / domain model class:**
   - Represents the Java persistence class mapped to `ph_drq_rule` inside the FortiSIEM application server (`phoenix`).
3. **Critical Unverified Question:**
   - In FortiSIEM Analytics / CMDB Report UI, users can sometimes select `RULE` or Java-backed report models, and `cmdbReportQueryRes` mirrors FortiSIEM's CMDB/Report query engine.
   - **However**, until a live `GET /phoenix/rest/query/cmdb/schema` response OR the complete FNDN `2627-fortisiem` CMDB Query OpenAPI spec is retrieved, **we MUST NOT assume**:
     - Whether `/phoenix/rest/query/cmdb/schema` exposes `com.ph.phoenix.model.query.Rule` or only CMDB CI entities (`Device`, `Software`, `Service`, `User`, `Group`).
     - Whether internal SQL/Hibernate identifiers (`ph_drq_rule.*`, `ph_sys_domain.name`) are accepted by the public CMDB Report Query API.
     - Even if `ph_drq_rule` metadata columns (`name`, `active`, `ph_incident_category`) are queryable, whether serialized correlation XML (`rule_xml` / `PatternClause`) is exposed or blocked/redacted by the public CMDB query layer.

---

## 3. Discovery Search Terms Matrix (Planned for Live Schema Inspection)

When live `GET /phoenix/rest/query/cmdb/schema` access is granted, the sanitized schema output will be searched for all 18 discovery concepts (recorded in `RULE_RELATED_SCHEMA_INVENTORY.json`):

- **Rule Entities:** `Rule`, `CorrelationRule`, `DetectionRule`, `DataRequest`
- **Definition & XML Payloads:** `RuleDefinition`, `RuleXML`, `Pattern`, `SubPattern`, `Condition`, `EventFilter`
- **Correlation Logic:** `Aggregation`, `GroupBy`, `TimeWindow`, `Exception`
- **Identity & Scope:** `RuleId`, `RuleName`, `IncidentCategory`, `Watchlist`, `Organization`

---

## 4. Artifact Delivery Status

- `CMDB_SCHEMA_SANITIZED.json`: Created with explicit `"status": "UNAVAILABLE_BLOCKED"` (no synthetic schema generated).
- `RULE_RELATED_SCHEMA_INVENTORY.json`: Created recording verified internal vs unverified public CMDB schema mappings.
