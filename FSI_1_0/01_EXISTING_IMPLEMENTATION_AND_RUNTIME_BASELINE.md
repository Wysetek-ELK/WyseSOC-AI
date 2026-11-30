# 01 — Existing Implementation and Runtime Baseline (`FSI 1.0`)

- **Phase:** `FSI 1.0` (Phase A)
- **Date:** `2026-11-30`
- **Repository Commit:** `95cf29b69db1199ef2fb19dce59183aff5815218` (`feature/phase3-compact-ui`)
- **ADR Applied:** FortiSIEM GUI-exported XML (`Rule (1).xml`) is the primary authoritative rule acquisition method; `FSI 0.1c` live native rule API discovery is deferred/superseded.

---

## 1. Existing Implementation Inspection

All Phase A symbols were located and audited in `backend/app` and `frontend/src`:

| Component | Location | Pre-FSI 1.0 Finding |
|---|---|---|
| `FortiSIEMService` | `backend/app/services/fortisiem_service.py` | Existing FortiSIEM API client (`pull_and_ingest`, `pull_all_incidents`, `fetch_incident_events`, `sync_all_resolutions`) + rule methods. |
| `fetch_rule_from_siem()` | `backend/app/services/fortisiem_service.py:829-889` | Probes 8 unverified GET URLs (`/phoenix/rest/pub/rule*`, `/config/rule*`, `/incident/ruleDetail`), swallows all exceptions including 401/403, enabled whenever `FORTISIEM_HOST` is set. |
| `sync_all_rules_from_siem()` | `backend/app/services/fortisiem_service.py:107-341` | Pulls recent incidents, creates stubs, loops calling `fetch_rule_from_siem()`; **bug:** falls back to `fixtures/Incident json.zip` at line 162 without checking `APP_ENV` or `FORTISIEM_MOCK_FALLBACK`. |
| `pull_rule_and_register()` | `backend/app/services/fortisiem_service.py:891-1006` | Calls `fetch_rule_from_siem()` and overwrites `Rule` in place. |
| `import_authoritative_rule_bundle()` | `backend/app/services/fortisiem_service.py:572-617` | Exposed at `POST /api/fortisiem/import-rules-bundle`. **Critical bug:** line 588 only searches `.//Rule` or `.//rule`, failing completely on native FortiSIEM `<rules><DataRequest>` XML exports (returns 0 rules). Uses `xml.etree.ElementTree`, not `defusedxml`; has no preview/staging step, no batch table, and no immutable rule versioning. |
| `import_authoritative_rule_definition()` | `backend/app/services/fortisiem_service.py:619-756` | Overwrites existing `Rule` row in place (`Rule.rule_id` globally unique, not org-scoped); falls back to storing raw text as `pattern_logic` if `_parse_xml_rule()` returns `None`. |
| `_parse_xml_rule()` | `backend/app/services/fortisiem_service.py:438-570` | Parses `<PatternClause><SubPattern>`, **bug:** collapses multiple `<SubPattern>` blocks into `AND`, ignores `<Operator>` (`FOLLOWED_BY`/`OR`), `<GlobalConstr>`, `<ClearCondition>`, `<DynWatchLists>`, `<ArgList>`, and `<DataRequest tactic/technique/mode/functionCategory>` attributes; catches all exceptions and returns `None` silently. |
| `_parse_json_rule()` | `backend/app/services/fortisiem_service.py:343-422` | Parses JSON rule payloads while rejecting `incidentDetail` runtime counters. |
| `_auto_create_rule_from_incident()` | `backend/app/services/ingestion_service.py:712-831` | **Critical bug:** lines 784-792 store runtime `raw_data.get("incidentDetail")` / `incidentDetailJson` directly into `Rule.pattern_logic` on cache miss, and call `fetch_rule_from_siem()`. |
| `DetectionContextEngine` (`RuleParser`) | `backend/app/services/rule_parser.py` | Plain-text rule parser for legacy text rule exports. |
| `DeterministicRuleEngine` | `backend/app/services/deterministic_rule_engine.py` | 3VL AST engine (`RuleExpressionParser`). **Gaps vs native XML:** lacks `CONTAIN` / `NOT CONTAIN` (only `CONTAINS`), unwraps `REGEXP ("...")` poorly, treats `Group@...` as literal strings, `COUNT_DISTINCT` uses `getattr` instead of `_resolve_event_attr`, and lacks explicit `DeviceToCMDBAttr(...)` dependency handling. |
| `PolicyLifecycleMonitor` | `backend/app/services/policy_lifecycle_monitor.py` | Tracks `PolicyDriftEvent` and marks active `PromptVersion` `REVIEW_REQUIRED` on rule changes. |
| Rule Models & Schemas | `backend/app/models/rule.py`, `rule_intelligence.py`, `ais32_intelligence.py` | `Rule` is mutable with global `rule_id`; no `rule_versions`, `rule_import_batches`, `rule_dependencies`, or `incident_rule_mappings` tables exist at Alembic head `020_ais32a_hybrid_governance`. |
| Duplicate Rule Sync Routes | `POST /api/fortisiem/sync-rules`, `POST /api/rules/sync/fortisiem` | Two duplicate handlers calling `sync_all_rules_from_siem()`. |
| Rules Frontend Page | `frontend/src/app/rules/page.tsx` -> `detection-intelligence/page.tsx` | Exposes `Sync Detection Rules` button tied to unverified API sync; lacks XML upload/preview/confirm workflow, import history, version history drawer, and dependency status. |
| AIS Intelligence & Governance | `intelligence_package_builder.py`, `universal_prompt_engine.py`, `verdict_pipeline.py`, `verdict_governance_engine.py` | Intact AIS 3.4 Cycle 2 pipeline (`Qwen/Qwen3-14B-AWQ`, `8192` token budget, `VerdictGovernanceEngine`). Needs authoritative rule provenance, version, and dependency context passed cleanly without altering governance boundaries. |

---

## 2. Runtime & Database Baseline Reconciliation

### Server 1 (`http://172.26.41.240`)
- **HTTP Health (`GET /api/health`):** `200 OK` (`status="healthy"`, `environment="production"`, PostgreSQL connected at `2.55ms` latency, Redis reachable, `local_llm` = `Qwen/Qwen3-14B-AWQ`, `current_s2_health="ONLINE"`, `circuit_breaker_state="CLOSED"`).
- **PostgreSQL Live Inventory:** `LIVE_QUERY_BLOCKED` prior to UPLA Gate 1 + Gate 2 approvals (workstation PreToolUse hook blocks direct SSH outside Gate 2, and `/api/rules/stats` & `/api/ais32/overview` require Admin JWT).
- **Historical FSI 0.1b / VAI-8 Observation:** `47` rules (`4` `COMPLETE_AND_EXECUTABLE`, `43` `METADATA_ONLY`/`INCOMPLETE_DEFINITION`). Marked strictly as historical observation pending post-deployment Server 1 reconciliation.

### Local Development SQLite (`backend/ai_verdict.db`, read-only audit)
- **Alembic Version Recorded:** `016_ground_truth_certification_and_cohort_isolation`
- **Total Incidents:** `23` (`20` with `rule_id`, `3` missing `rule_id`)
- **Total Rules:** `51` (`1` `AUTHORITATIVE_XML_IMPORT`, `5` `CANONICAL_FORTISIEM_DEFINITION` with empty `pattern_logic`, `4` `DYNAMIC_TELEMETRY_DISCOVERY`, `41` `UNKNOWN`/legacy; `11` total with empty `pattern_logic`)
- **Versioning / Dependency / Mapping Tables:** Not yet present (`0` tables).

### Server 2 (`Verdictum Cortex`)
- **Model:** `Qwen/Qwen3-14B-AWQ` — `ONLINE`, untouched, all runtime parameters preserved.
