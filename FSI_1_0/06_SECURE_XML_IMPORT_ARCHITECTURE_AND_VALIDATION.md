# 06 — Secure XML Import Architecture & Validation

- **Hardened Parser (`defusedxml==0.7.1`):** `decode_and_validate_xml()` (`backend/app/services/fortisiem_xml_importer.py`) enforces `XML_IMPORT_MAX_BYTES = 10 MB`, `XML_IMPORT_MAX_ELEMENTS = 100,000`, `XML_IMPORT_MAX_DEPTH = 32`, rejects null bytes, DTDs (`<!DOCTYPE`), `<!ENTITY`, XXE/billion-laughs, unsupported encodings, and invalid document roots.
- **Native Schema Fidelity (`parse_rule_element()`):**
  - Supports `<rules><DataRequest>` bundles (e.g. `Rule (1).xml`, 200 rules) and `<Rule>`/`<rule>` single-rule exports.
  - Selects direct child `<PatternClause>` ONLY, strictly excluding nested `<ClearCondition type="patternbased"><PatternClause>` so clear-event predicates never overwrite trigger logic.
  - Preserves `<DynWatchLists>`, `<GlobalConstr>`, `<Operator>` (`FOLLOWED_BY`, etc.), `<ArgList>`, MITRE `@attributes`, `<Description>`, and `<Remediation>`.
- **2-Step Staged Workflow & Concurrency:**
  - `POST /api/rules/xml/preview` parses and classifies rules without mutating production tables and stores raw XML + SHA-256 in `rule_import_staging`.
  - `POST /api/rules/xml/confirm` acquires `DistributedLockManager`, re-verifies SHA-256 + organization scope, commits `RuleVersion` rows atomically, updates `RuleDependency` and `IncidentRuleMapping`, and writes an HMAC `AuditLog`.
- **Stage-1 Verification (`Rule (1).xml`, 200 Rules):** `200/200` imported, `0 invalid`, `200` `RuleVersion` rows created; second identical import -> `0 new`, `0 updated`, `200 unchanged`, `0 versions_created`.
