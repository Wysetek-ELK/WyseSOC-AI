# 04 — Existing Rule Parser and Database Audit (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part A — Task A4)
- **Date:** 2026-11-30

---

## 1. `_parse_xml_rule()` Capability Audit (`backend/app/services/fortisiem_service.py:438-570`)

| Construct / Feature | Supported? | Implementation Details & Gaps |
|---|---|---|
| Rule identifier | **Yes** | `IncidentDef[@eventType]`, `<ruleId>`, `<eventType>`, `<id>`, `@id`, or fallback |
| Rule name & description | **Yes** | `<Name>`/`<name>`/`<ruleName>`/`@name`; `<Description>`/`<description>` |
| Incident category & severity | **Yes** | `<category>`/`<phIncidentCategory>`; `IncidentDef[@severity]` or `<Severity>` mapped to CRITICAL/HIGH/MEDIUM/LOW |
| Single-event rules | **Yes** | Extracts `<PatternClause><SubPattern><SingleEvtConstr>` |
| Multiple `<SubPattern>` blocks | **Partial** | Concatenates multiple `<SubPattern>` `SingleEvtConstr` values with `AND` (`lines 509-521`); ignores sub-pattern aliases, join keys, and temporal relationship operators! |
| `WHERE` / `GroupEvtConstr` conditions | **Yes** | Extracts `<GroupEvtConstr>` into `WHERE ...` line |
| Event filters & `eventType` constraints | **Yes** | Preserved inside `SingleEvtConstr` string |
| `AND`, `OR`, `NOT`, nested conditions | **Partial** | Preserved as raw string inside `SingleEvtConstr` for downstream `RuleExpressionParser`; cross-subpattern boolean/temporal logic is collapsed to `AND` |
| `GroupByAttr`, Aggregation, `COUNT` / `COUNT_DISTINCT`, Thresholds | **Yes (string pass-through)** | Extracted from `<GroupByAttr>` and `<GroupEvtConstr>` |
| Correlation time window | **Yes** | Reads `PatternClause[@window]` or `<Window>` -> `Time window: Ns` |
| Pattern relationships & temporal constraints | **No** | Does **not** parse `<Operator>` / `FOLLOWED BY` / `BEFORE` / `AFTER` / `NOT FOLLOWED BY` / `Pattern` relationship expressions between subpatterns |
| Exceptions & exclusions | **No** | Does **not** parse `<Exception>` or `<Exclusion>` blocks |
| Watchlists & lookup tables | **No** | Does **not** extract `<WatchList>` dependencies (`LookupTableGet` stays raw inside constraint text if present) |
| Organization scope & incident attribute mappings | **Partial / No** | Reads `<customer>` if present, ignores `<CustomerScope>`/`<OrgInclude>`/`<OrgExclude>` and `IncidentDef` attribute mappings |
| Scheduled SQL rules & unsupported rule types | **No** | No special handling; falls back to empty pattern or `GlobalConstr` |

### Storage & Versioning Behavior (`Rule` Model & `fortisiem_service.py`)
- **Original XML preserved?** Yes, in `Rule.raw_rule_text` (`import_authoritative_rule_definition`), **only** for the latest overwrite.
- **Parsed definition stored?** Stored as flattened DSL text in `Rule.pattern_logic`, plus extracted semantics in `RuleIntelligenceSnapshot.semantics_payload` (`rule_intelligence_snapshots`).
- **Content hashes exist?** Computed as `rule_definition_hash` inside `Rule.parsed_metadata` JSON and `RuleContractRecord.rule_definition_hash` (`ais32_rule_contracts`), **not** as an indexed column on `Rule`.
- **Rule versioning mechanism?** **No** immutable `rule_versions` table (`Rule` is overwritten in place; `PromptVersion` and `RuleContractRecord` are versioned, and `PolicyDriftEvent` logs drift).
- **Identity scoping?** Globally unique `Rule.rule_id` (`unique=True`) — **not** organization-scoped.
- **Historical incident mapping?** `Incident.rule_id` points to mutable `rules.id`; overwriting a rule changes the definition seen by past incidents.
- **XML Security:** `_validate_safe_xml_payload()` blocks DTD/XXE (`<!DOCTYPE`, `<!ENTITY`, `<!ELEMENT`, `<!ATTLIST`, `<!NOTATION`), null bytes, and payloads >10 MB in `_parse_xml_rule()` and `import_authoritative_rule_bundle()`, using `xml.etree.ElementTree` (not `defusedxml`). Parser exceptions return `None` silently in `_parse_xml_rule()`.

---

## 2. Current Rule Population Inventory

### A. Local Development SQLite (`backend/ai_verdict.db`, `5,246,976` bytes — Audited Read-Only)
- **Total rules:** `51`
- **Rules with original `<Rule>`/`<PatternClause>` XML:** `0`
- **Rules with non-empty `pattern_logic` / executable AST:** `40` (`40/51`)
- **Metadata-only / empty `pattern_logic` rules:** `11` (`11/51`)
- **By metadata `source`:** `UNKNOWN`: `41`, `CANONICAL_FORTISIEM_DEFINITION`: `5`, `DYNAMIC_TELEMETRY_DISCOVERY`: `4`, `AUTHORITATIVE_XML_IMPORT`: `1`
- **By `definition_status`:** `VERIFIED`: `1`, `UNKNOWN`: `50`
- **Duplicate native `rule_id`s:** `0`
- **Incidents:** `23` total (`3` unmapped `rule_id IS NULL`; `2` distinct rules linked to incidents)

### B. Deployed Server 1 PostgreSQL (`172.26.41.240` — Verified in Part B)
*(Historical baseline from `VAI-8` / `CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md`: `47` total rules, `4` `COMPLETE_AND_EXECUTABLE`, `43` `METADATA_ONLY`/`INCOMPLETE_DEFINITION`; reconciled directly against Server 1 in Part B / `CURRENT_RULE_INVENTORY.json`.)*
