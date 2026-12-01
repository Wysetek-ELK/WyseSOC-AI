# 03 — Existing Rule Retrieval Call-Flow Analysis (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part A — Task A3)
- **Date:** 2026-11-30

---

## 1. Actual Implemented Call-Flow Diagram

```mermaid
flowchart TD
    INC["FortiSIEM Incident Pulled / Ingested"] --> ING["IngestionService._ingest_single_incident_dict()"]
    ING --> LOOKUP["Lookup Rule by event_type, rule_id, or name"]

    LOOKUP -->|Found| LINK["Link Incident.rule_id = rule.id"]
    LOOKUP -->|Cache Miss| AUTO["IngestionService._auto_create_rule_from_incident()"]

    MAN["Manual Trigger: POST /api/fortisiem/sync-rules or /api/rules/sync/fortisiem"] --> SYNC["FortiSIEMService.sync_all_rules_from_siem()"]
    SYNC --> PUBINC["GET /phoenix/rest/pub/incident (180d/all-time) -> create/refresh Rule stubs"]
    PUBINC --> LOOP["Loop rules lacking has_executable_rule_syntax()"]

    AUTO --> FETCH["FortiSIEMService.fetch_rule_from_siem()"]
    LOOP --> FETCH
    PULL["Manual: POST /api/fortisiem/pull-rule"] --> FETCH

    FETCH --> PROBE["8 GET Probes: /pub/rule*, /config/rule*, /incident/ruleDetail"]
    PROBE -->|HTTP 200 XML| XMLP["_parse_xml_rule() (returns dict even if pattern_logic empty)"]
    PROBE -->|HTTP 200 JSON| JSONP["_parse_json_rule() (returns dict even if pattern empty)"]
    PROBE -->|401/403/404/Timeout/Error| NONE["Returns None"]

    NONE -->|In sync_all_rules_from_siem| STUB["Leaves Rule as METADATA_ONLY (pattern_logic='')"]
    NONE -->|In _auto_create_rule_from_incident| BUG["BUG: Writes incidentDetail JSON into Rule.pattern_logic"]

    XMLP --> PERSIST["Overwrites or Inserts mutable Rule row (no rule_versions)"]
    JSONP --> PERSIST
    STUB --> LINK
    BUG --> LINK
    PERSIST --> LINK

    LINK --> DET["DeterministicRuleEngine.classify_rule_support() + IntelligencePackageBuilder"]
    DET -->|4/47 AST Complete| EXEC["3VL Correlation + Hybrid Mode B"]
    DET -->|Metadata-Only / No AST| INCOMP["Classified METADATA_ONLY / INCOMPLETE_DEFINITION; Governance blocks auto-verdict if contract enforced"]
```

---

## 2. Scenario-by-Scenario Execution Behavior

| # | Scenario | Actual Behavior in Code (`fortisiem_service.py` / `ingestion_service.py`) |
|---|---|---|
| 1 | Incident pulled from FortiSIEM | `FortiSIEMService.pull_and_ingest` / `pull_all_incidents` calls `IngestionService.ingest_single_json()`. |
| 2 | Incident contains native `eventType` (`PH_RULE_*`) | Matches `Rule.event_type` or `Rule.rule_id`. Note FortiSIEM numeric `ruleId` is not stored separately from `eventType`. |
| 3 | Incident contains only `eventName` / `title` | `IngestionService._ingest_single_incident_dict` fails early (`Missing 'eventType'`) if `eventType` is empty (`ingestion_service.py:488`). |
| 4 | Rule already present locally (complete) | Links `Incident.rule_id = rule.id`; `sync_all_rules_from_siem()` skips `fetch_rule_from_siem` when `has_executable_rule_syntax(rule.pattern_logic)` is `True`. |
| 5 | Existing rule contains only metadata | On incident ingestion (`_ingest_single_incident_dict`), **does NOT attempt remote upgrade** — links directly to the metadata-only rule! Only `sync_all_rules_from_siem()` or `pull_rule_and_register(force_refresh=True)` retries `fetch_rule_from_siem()`. |
| 6 | Rule completely missing locally | `_auto_create_rule_from_incident()` calls `fetch_rule_from_siem()`, falls back to `incidentDetail` in `pattern_logic` if `None`, creates `Rule` + `DRAFT` `PromptVersion`. |
| 7 | Existing rule definition is stale on SIEM | **Undetected during normal incident polling.** Drift is only detected if `pull_rule_and_register(force_refresh=True)` or `import_authoritative_rule_definition()` is explicitly invoked. |
| 8 | Remote rule fetch fails (`401`/`404`/timeout) | Silently swallowed; `sync_all_rules_from_siem` continues with `definitions_retrieved=0`; `_auto_create_rule_from_incident` falls back to incident telemetry. |
| 9 | Remote endpoint returns incomplete XML / HTML | `_parse_xml_rule` returns dict with empty `pattern_logic` if XML parses (or `None` if malformed HTML). |
| 10 | Rule belongs to a different organization | `Rule.rule_id` is globally unique (`unique=True`). First org wins; subsequent org rules collide or overwrite the same `Rule` row. |

---

## 3. Can Incomplete Rules Enter Deterministic Execution or LLM Intelligence?

- **Deterministic Engine (`deterministic_rule_engine.py`):** Protected by `has_executable_rule_syntax()` and `classify_rule_support()` (8-state readiness). Metadata-only stubs are classified `METADATA_ONLY` / `INCOMPLETE_DEFINITION` (`ThreeValuedStatus.UNKNOWN`) rather than falsely evaluating as satisfied/not-satisfied.
- **Residual Risk (`_auto_create_rule_from_incident`):** Because `_auto_create_rule_from_incident()` still writes `incidentDetail` into `Rule.pattern_logic`, if `incidentDetail` contains `Condition`/`IF` substrings it could misclassify support unless blocked by `has_executable_rule_syntax` JSON/metric guards. Additionally, `VerdictGovernanceEngine` enforces `HOLD` when `enforce_approved_contract=True` and no approved `DynamicRuleContract` exists.
