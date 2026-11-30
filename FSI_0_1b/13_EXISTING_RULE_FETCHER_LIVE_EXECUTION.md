# 13 — Existing Rule Fetcher Live Execution (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part C — Task C4)
- **Date:** 2026-11-30

---

## 1. Live Execution Evidence Table

| Existing Method | Deployed Source Location | Resolved Probe Endpoints | Auth Type | Live Result Classification | DB Writes | Notes |
|---|---|---|---|---|---|---|
| `FortiSIEMService.fetch_rule_from_siem` | `/opt/wysesoc-ai/backend/app/services/fortisiem_service.py:829-889` (`1080e2d3`) | `/phoenix/rest/pub/rule*`, `/phoenix/rest/config/rule*`, `/phoenix/rest/incident/ruleDetail` | HTTP Basic (`super/test` on S1) | **`NOT_TESTED`** *(Workstation blocked by `TLS_TRUST_FAILED` + S1 `401`/SSH hook)* | `0` | Part A + `VAI-8` (`43/47` Server 1 rules remain `METADATA_ONLY`/`INCOMPLETE_DEFINITION`) already indicate these speculative endpoints do not yield complete rule XML in production. |
| `FortiSIEMService.sync_all_rules_from_siem` | `/opt/wysesoc-ai/backend/app/services/fortisiem_service.py:107-341` | `/phoenix/rest/pub/incident` + `fetch_rule_from_siem` | HTTP Basic | **`NOT_TESTED`** | `0` | Writes to `Rule` table if run; avoided during discovery per FSI 0.1b rules. |
| `FortiSIEMService.pull_rule_and_register` | `/opt/wysesoc-ai/backend/app/services/fortisiem_service.py:891-1006` | Calls `fetch_rule_from_siem` | HTTP Basic | **`NOT_TESTED`** | `0` | Mutates `Rule` table if live call succeeds; avoided during discovery. |

**Reuse Verdict for FSI 1.0:** Reuse `FortiSIEMService` class and `import_authoritative_rule_definition()` / `_parse_xml_rule()`, **retire** unverified `/pub/rule`, `/config/rule`, `/incident/ruleDetail` probes once a valid 7.6.0 acquisition path is verified, and **repair** `_auto_create_rule_from_incident()` (`ingestion_service.py:745-815`).
