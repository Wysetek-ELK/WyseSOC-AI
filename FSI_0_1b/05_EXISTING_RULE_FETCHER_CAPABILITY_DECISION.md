# 05 — Existing Rule Fetcher Capability Decision (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part A — Task A5)
- **Date:** 2026-11-30
- **Initial Classification:** **`EXISTING_RULE_FETCHER_NOT_WORKING`** *(Pending live Part C verification against Server 1 -> FortiSIEM `172.26.26.31`; code audit already establishes speculative unverified endpoints, swallowed auth errors, metadata-only false positives, and `_auto_create_rule_from_incident()` fallback bug)*

---

## 1. Ten Mandatory Audit Questions

1. **Does existing automatic rule-fetching code exist?** **YES** (`FortiSIEMService.fetch_rule_from_siem()` in `backend/app/services/fortisiem_service.py:829-889`).
2. **Where is it implemented?** In `backend/app/services/fortisiem_service.py` (`fetch_rule_from_siem`, `sync_all_rules_from_siem`, `pull_rule_and_register`, `_parse_xml_rule`, `_parse_json_rule`) and called by `IngestionService._auto_create_rule_from_incident()` (`backend/app/services/ingestion_service.py:745`), `backend/app/api/fortisiem.py`, and `backend/app/api/rules.py`.
3. **Is it currently called by production workflows?** **YES** — automatically on every unseen `eventType` during incident ingestion (`_auto_create_rule_from_incident`) and manually via `POST /api/fortisiem/sync-rules`, `POST /api/rules/sync/fortisiem`, and `POST /api/fortisiem/pull-rule`.
4. **Does it retrieve complete rule XML or only metadata?** By inspection, `sync_all_rules_from_siem` only creates metadata stubs from `/pub/incident` unless `fetch_rule_from_siem()` succeeds; live behavior against `172.26.26.31` is tested in Part C.
5. **Is it deployed on Server 1?** Verified in Part B (Tasks B1–B2).
6. **Has it ever successfully retrieved live FortiSIEM rules?** No verified live evidence in the repository; `VAI-8` shows `43/47` Server 1 rules still lack executable rule definitions, and all passing unit tests (`test_fortisiem_pull.py`) use `respx` HTTP mocks.
7. **Does it depend on undocumented endpoints?** **YES** — probes `/phoenix/rest/pub/rule*`, `/phoenix/rest/config/rule*`, and `/phoenix/rest/incident/ruleDetail`, none of which are confirmed in FortiSIEM 7.6.0 public documentation.
8. **Can it be reused without architectural changes?** The service boundary, XML import pipeline, and drift monitor can be **reused**, but `fetch_rule_from_siem()` itself must be **repaired/extended** (once a valid 7.6.0 endpoint is verified), `Rule` storage needs immutable versioning + org scoping in FSI 1.0, and `_auto_create_rule_from_incident()` must stop writing `incidentDetail` into `pattern_logic`.
9. **Is existing XML parsing sufficient for complete correlation logic?** **PARTIALLY** — `_parse_xml_rule()` parses basic `<PatternClause><SubPattern>` filters/aggregations/windows, but omits `<Exception>`, `<WatchList>`, `<CustomerScope>`, `IncidentDef` attribute mappings, and multi-subpattern temporal operators.
10. **Are duplicate rule retrieval implementations present?** **YES** — `POST /api/fortisiem/sync-rules` and `POST /api/rules/sync/fortisiem` duplicate the same `sync_all_rules_from_siem()` trigger; `POST /api/fortisiem/import-rules-bundle` and `POST /api/rules/{identifier}/import-definition` both wrap XML import.

---

## 2. Recommendation

**Repair & Extend Existing Functionality (in future `FSI 1.0`) — DO NOT create a duplicate connector.**  
Proceed now to **Part B** to verify Server 1 deployment parity, effective runtime configuration, credential reuse, and TLS trust for `https://172.26.26.31`.
