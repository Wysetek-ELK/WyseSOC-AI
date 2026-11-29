# FortiSIEM Rule Retrieval & Inventory

- **Generated (UTC):** 2026-11-29T08:27:15Z
- **Phase:** AIS 3.3 (Interim Evidence Package)

Implemented native `<Rule><PatternClause><SubPattern>` XML parsing, non-destructive `sync_all_rules_from_siem(fetch_definitions=True)` enrichment via `fetch_rule_from_siem`, and `POST /api/fortisiem/import-rules-bundle`. Live Server 1 retrieval for the 44 production metadata stubs remains **BLOCKED** pending FortiSIEM credentials/XML bundle & Server 1 deployment.
