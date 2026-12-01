# 16 — Complete Rule XML Validation (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part D — Task D2)
- **Date:** 2026-11-30
- **Live Validation Status:** **`NOT_TESTED / BLOCKED`**

---

## 1. Quality State Framework & Discovery Findings

All 5 required XML quality states (`XML_PRESENT`, `XML_WELL_FORMED`, `RULE_STRUCTURALLY_COMPLETE`, `RULE_SEMANTICALLY_COMPLETE`, `REFERENCE_EQUIVALENCE_VERIFIED`) remain **`NOT_TESTED`** for live API payloads because zero live rules were retrieved from `172.26.26.31`.

### Offline Audit of Existing XML Storage (`backend/ai_verdict.db`)
- Local SQLite (`backend/ai_verdict.db`): `51` rules -> `0` contain original `<Rule>`/`<PatternClause>` XML (`with_xml=0`); `40/51` contain parsed `pattern_logic` text, `11/51` are empty/metadata-only.
- Deployed Server 1 PostgreSQL: Direct query blocked by UPLA SSH hook + `401` auth; last reconciled baseline (`VAI-8`) recorded `47` rules (`4` `COMPLETE_AND_EXECUTABLE`, `43` `METADATA_ONLY`/`INCOMPLETE_DEFINITION`).

---

## 2. Structural Completeness Checklist (Ready for Unblocked Validation)

When live XML or GUI XML exports are supplied, every rule must be validated for: native rule identity, name, description, mandatory `WHERE`/event filters, `eventType` constraints, `<SubPattern>` blocks, boolean relationships, grouping, aggregations, thresholds, time windows, pattern relationships, `<Exception>`/`<Exclusion>` blocks, `<WatchList>`/`LookupTable` references, `<CustomerScope>`, and `<IncidentDef>` mappings, computing both original XML SHA-256 and parsed DSL hash.
