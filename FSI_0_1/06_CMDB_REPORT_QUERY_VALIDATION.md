# 06 — CMDB Report Query Validation

- **Phase:** `FSI 0.1`
- **Date:** 2026-11-30
- **Overall Execution Status:** **BLOCKED** (Missing Request Schema in `CMDB+Query.json`, Missing Live FortiSIEM 7.6.0 Supervisor, Missing Read-Only Credentials)

---

## 1. Test Execution Summary (Tests A–E)

| Test ID | Test Name | Status | Empirical Result / Blocker |
|---|---|---|---|
| **Test A** | Basic CMDB Connectivity | `BLOCKED` | `FORTISIEM_HOST` in local dev is RFC 2606 placeholder (`siem-supervisor.example.org` -> `gaierror 11001`); no live Supervisor IP/credentials available. |
| **Test B** | Rule Metadata Retrieval | `BLOCKED` | Cannot query rule metadata until `/phoenix/rest/query/cmdb/schema` and CMDB Query request schema (`POST /phoenix/rest/query/cmdb`) are confirmed. |
| **Test C** | Complete Rule Definition Retrieval | `BLOCKED` | Unverified whether CMDB Report Query exposes `rule_xml` / `PatternClause` / `SubPattern` / `Exception` / `Watchlist` definitions. |
| **Test D** | Rule Identity & Organization Mapping | `BLOCKED` | Unverified live whether rule IDs (`ph_drq_rule.id` vs `eventType`) are globally unique or org-scoped (`runForOrganization`), or whether disabled rules return. |
| **Test E** | Rule Retrieval Completeness | `BLOCKED` | Cannot classify completeness from live API responses yet; requires Tests A–D against FortiSIEM 7.6.0. |

---

## 2. Field-Level Completeness Matrix (Pending Live Validation)

Every required field below is classified `NOT_TESTED` / `BLOCKED` pending live CMDB schema & query execution. None are assumed present in `cmdbReportQueryRes`.

| Correlation Logic Dimension | Required for Deterministic Execution | CMDB Query Status (`FSI 0.1`) | Notes / Verification Target |
|---|---|---|---|
| Rule Identifier (`rule_id` / `event_type`) | Yes | `NOT_TESTED` | Must map reliably to `Incident.event_type` |
| Rule Name & Description | Metadata only | `NOT_TESTED` | Insufficient alone for deterministic execution |
| Rule Category & Severity | Metadata only | `NOT_TESTED` | Candidate: `ph_drq_rule.ph_incident_category` |
| Enabled / Disabled Status | Yes (scope) | `NOT_TESTED` | Candidate: `ph_drq_rule.active` |
| Organization Inclusion / Exclusion | Yes (MSP isolation) | `NOT_TESTED` | Candidate: `runForOrganization`, `ph_sys_domain.name` |
| Last Modified Timestamp & Version | Yes (historical correctness) | `NOT_TESTED` | Required to detect drift without silent overwrite |
| Original Rule XML (`<Rule>...</Rule>`) | Preferred | `NOT_TESTED` | Unconfirmed if CMDB API exposes serialized XML |
| Sub-Patterns (`<SubPattern>`) | Yes | `NOT_TESTED` | Multi-event / multi-clause correlation |
| Mandatory `WHERE` / `SingleEvtConstr` Filters | Yes | `NOT_TESTED` | Core event selection predicates |
| Event Types (`eventType`) | Yes | `NOT_TESTED` | Needed for `NormalizedEventEvidence` matching |
| `GROUP BY` Attributes (`GroupByAttr`) | Yes | `NOT_TESTED` | Needed for `DeterministicRuleEngine` grouping |
| Aggregation Functions (`COUNT`, `SUM`, etc.) | Yes | `NOT_TESTED` | Needed for `GroupEvtConstr` evaluation |
| Thresholds & Comparison Operators | Yes | `NOT_TESTED` | Must never be inferred from incident samples |
| Correlation Time Windows (`@window`) | Yes | `NOT_TESTED` | Sliding window bounds in seconds |
| Pattern Relationships (`FOLLOWED BY`, `AND`, `OR`) | Where applicable | `NOT_TESTED` | Determines `SUPPORTED` vs `UNSUPPORTED` 3VL status |
| Exceptions / Exclusion Conditions | Where applicable | `NOT_TESTED` | Prevents false positive classification on suppressed paths |
| Watchlist & Lookup Dependencies | Where applicable | `NOT_TESTED` | E.g., `LookupTableGet`, `Watchlist` membership |
| Incident Attribute Mappings (`IncidentDef`) | Where applicable | `NOT_TESTED` | Maps triggered event attrs to incident display/title |

---

## 3. Protocol Requirements Established from `cmdbReportQueryRes`

1. Always validate `http_status == 200` **and** `response_json.get("errorCode") == 0` **and** `errorMessage is None`.
2. Explicitly log `runForOrganization` and compare `len(data)` against `totalCount` to detect silent server-side truncation or pagination limits.
3. Never treat a rule name, category, or description returned by CMDB metadata as a complete rule definition.
