# 07 — Rule Definition Completeness Validation (Ground-Truth XML Comparison)

- **Phase:** `FSI 0.1`
- **Date:** 2026-11-30
- **Validation Status:** **NOT_TESTED / BLOCKED** (No live FortiSIEM 7.6.0 API access and no representative 10-rule FortiSIEM 7.6.0 GUI XML reference exports supplied in session)

---

## 1. Benchmark & Ground-Truth Integrity Guard

In accordance with FSI 0.1 scope restrictions:
- Existing AIS benchmark datasets (`AIS_2_6E_FROZEN_20`, `AIS_3_0_INDEPENDENT_HOLDOUT_100`, `AIS_3_3_PILOT_COHORT`, `LOCKED_TEST`) and certified human ground truth were **NOT** modified or accessed for rule comparison.

---

## 2. Representative Rule Archetype Target Set (10-Rule Validation Protocol)

To establish rule retrieval completeness once FortiSIEM 7.6.0 connectivity and GUI XML reference exports are provided, up to 10 rules spanning these archetypes must be compared (`RULE_COMPARISON_MATRIX.json`):

| Slot | Target Rule Characteristic | Built-in vs Custom | Current Status |
|---|---|---|---|
| R01 | Simple single-event filter rule | Built-in | `NOT_TESTED` |
| R02 | Aggregation-based rule (`COUNT` / `SUM` / `COUNT_DISTINCT`) | Built-in | `NOT_TESTED` |
| R03 | Threshold-based rule (`>= N` over sliding window) | Built-in | `NOT_TESTED` |
| R04 | Multi-event correlation rule (`AND` across event types) | Built-in | `NOT_TESTED` |
| R05 | Rule with multiple `<SubPattern>` blocks / temporal sequence | Built-in | `NOT_TESTED` |
| R06 | Rule with explicit `<Exception>` / exclusion clauses | Built-in or Custom | `NOT_TESTED` |
| R07 | Rule referencing Watchlists or Lookup tables | Built-in or Custom | `NOT_TESTED` |
| R08 | Rule with multi-tenant organization restrictions (`CustScope`) | Custom | `NOT_TESTED` |
| R09 | Custom SOC detection rule (`creation_type = 1`) | Custom | `NOT_TESTED` |
| R10 | Disabled / inactive rule (`active = false`) | Built-in or Custom | `NOT_TESTED` |

---

## 3. Existing Repository XML Parser Gaps Observed (Offline Code Evidence)

Inspection of `FortiSIEMService._parse_xml_rule()` (`backend/app/services/fortisiem_service.py:438-570`) against FortiSIEM's `<Rule>` XML schema shows that even when authoritative XML is imported via GUI export (`POST /api/fortisiem/import-rules-bundle`), current parsing covers:
- `Name`, `Description`, `IncidentDef[@eventType, @severity]`, `Active`
- `PatternClause[@window]`, `SubPattern/SingleEvtConstr`, `SubPattern/GroupEvtConstr`, `SubPattern/GroupByAttr`, `GlobalConstr`

Current parser **does not yet extract** (must be addressed in future FSI 1.0 parser hardening):
- `<Exception>` / exclusion clauses
- `<WatchList>` / `LookupTableGet` / `LookupTableHas` dependency extraction
- Multi-`SubPattern` operator relationships (`FOLLOWED BY`, `OR`, `AND`, `NOT FOLLOWED BY`)
- Organization inclusion/exclusion filters (`<CustomerScope>`, `<OrgInclude>`, `<OrgExclude>`)
- `IncidentDef` attribute-mapping tags
