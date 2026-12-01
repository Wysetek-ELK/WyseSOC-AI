# 05 — Existing Connector & Authentication Reuse

- **Decision:** Reused existing `FortiSIEMService` (`backend/app/services/fortisiem_service.py`), authentication dependencies (`backend/app/api/deps.py`), and `FortiSIEMScheduler` — **zero duplicate connector created**.
- **FSI 0.1c Deferred/Superseded:** `config.py` adds `FORTISIEM_REMOTE_RULE_FETCH_ENABLED = False`. `fetch_rule_from_siem()` returns `None` immediately by default (and logs explicit `401`/`403` when enabled), removing unverified runtime rule guessing.
- **Unconditional Fixture Fallback Removed:** `sync_all_rules_from_siem()` no longer falls back to `fixtures/Incident json.zip` when live incident queries return empty, and preserves authoritative `source_type == "FORTISIEM_XML"` rule definitions.
- **Runtime `incidentDetail` Bug Fixed:** `IngestionService._auto_create_rule_from_incident()` (`backend/app/services/ingestion_service.py`) now creates `METADATA_ONLY` stubs (`pattern_logic = ""`, `parse_status = "METADATA_ONLY"`, never writing runtime `incidentDetail` JSON into `pattern_logic`) and auto-registers `IncidentRuleMapping` via `RuleMappingService`.
- **Route Consolidation:** Legacy `/api/fortisiem/import-rules-bundle` delegates XML validation and rule commits directly to `FortiSIEMXmlImportService` (`backend/app/services/fortisiem_xml_importer.py`).
