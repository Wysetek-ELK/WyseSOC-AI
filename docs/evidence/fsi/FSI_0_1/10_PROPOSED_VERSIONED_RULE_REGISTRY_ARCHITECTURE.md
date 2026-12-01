# 10 — Proposed Versioned Rule Registry Architecture

- **Phase:** `FSI 0.1` (Architecture Proposal Only — **NO** database migrations or schema modifications executed in FSI 0.1)
- **Date:** 2026-11-30
- **Classification:** `PROPOSED` (Target for future `FSI 1.0`)

---

## 1. Existing Schema Audit & Reusable Entities

Inspection of `backend/app/models/` and `docs/architecture/DATABASE_AND_CACHE_ARCHITECTURE.md` (Alembic head `020_ais32a_hybrid_governance`, 54 tables) establishes:

| Existing Table | Reusable Capabilities | Structural Gaps for Multi-Org Immutable Rule Versioning |
|---|---|---|
| `rules` (`backend/app/models/rule.py`) | Stores canonical active projection (`rule_id`, `event_type`, `name`, `severity`, `status`, `pattern_logic`, `raw_rule_text`, `parsed_metadata`). Referenced by `incidents.rule_id`, `rule_prompts.rule_id`, `ais32_rule_contracts.rule_db_id`, `rule_intelligence_snapshots.rule_id`. | `rule_id` has a single global `UNIQUE` constraint; lacks `siem_instance_id` and `organization_id`/`customer`; updates overwrite `pattern_logic` and `raw_rule_text` in place. |
| `rule_prompts` & `prompt_versions` (`prompt.py`) | Immutable versioned prompt lifecycle (`DRAFT`, `APPROVED`, `ARCHIVED`) with `was_ever_approved`, `approved_by_user_id`, `quality_status`. | Bound to mutable `rules.id` rather than an immutable `rule_version_id`. |
| `ais32_rule_contracts` (`ais32_intelligence.py`) | Versioned `RuleContractRecord` (`contract_version`, `rule_definition_hash`, `contract_hash`, `approval_state`: `PROVISIONAL` / `APPROVED` / `REVOKED`). Already invalidates stale contracts on `rule_definition_hash` drift. | Tracks hash string, not a foreign key to an immutable raw rule snapshot row. |
| `rule_intelligence_snapshots` (`rule_intelligence.py`) | Stores `primary_archetype`, `definition_status`, `source_provenance`, `threshold`, `aggregation_window`, `rule_digest`. | Single mutable row (`rule_id` unique) rather than per-version parsed AST/semantics. |
| `policy_drift_events` (`policy_drift.py`) | Records `SIEM_RULE_DEFINITION_CHANGED`, `changed_fields`, `revalidation_required`. | Audit log of drift, not a full snapshot repository. |

**Design Principle:** Preserve `rules` as the canonical active view for backward compatibility with existing AIS services, while introducing immutable upstream registry tables that bind `incidents`, `ais32_rule_contracts`, and `DeterministicCacheService` to exact historical rule versions.

---

## 2. Logical Entity & Data Flow Architecture (`PROPOSED`)

```mermaid
flowchart TD
    INST["FortiSIEM Instance Registry (siem_instances)"] --> ORG["Organization Registry (siem_organizations)"]
    ORG --> RID["Rule Identity Registry (rule_identities)"]
    RID --> VER["Immutable Rule Versions (rule_versions - Append Only)"]
    VER --> PAR["Parsed Rule Definitions (parsed_rule_definitions)"]
    VER --> MAP["Incident-to-Rule Mapping (incident_rule_mappings)"]
    INC["incidents"] --> MAP
    PAR --> ENG["DeterministicRuleEngine & RuleIntelligenceAnalyzer"]
    VER --> CON["ais32_rule_contracts (rule_definition_hash)"]
```

### Proposed Tables & Key Attributes

1. **`siem_instances` (FortiSIEM Instance Registry):**
   - `id`, `name`, `vendor` (`fortisiem`), `supervisor_url`, `siem_version` (`7.6.0`), `auth_mode` (`OAUTH2_CLIENT_CREDENTIALS` | `BASIC_LEGACY`), `encrypted_secret_ref`, `tls_ca_bundle_id`, `verify_ssl` (default `true`), `status`, `last_health_check_at`.
2. **`siem_organizations` (Organization Registry):**
   - `id`, `siem_instance_id`, `native_org_id` (`custId` / `ph_sys_domain`), `org_name`, `tenant_customer_key` (maps to `User.customer` / `Incident.customer`), `is_global_super`, `is_active`.
3. **`rule_identities` (Rule Identity Registry):**
   - `id`, `siem_instance_id`, `siem_organization_id` (nullable for global built-in), `native_rule_id`, `event_type`, `rule_origin` (`BUILT_IN` | `CUSTOM`), `current_rule_db_id` (FK -> `rules.id`), `active_version_id`, `is_enabled`. Unique `(siem_instance_id, siem_organization_id, native_rule_id)`.
4. **`rule_versions` (Immutable Rule Versions — Append-Only):**
   - `id` (internal UUID), `rule_identity_id`, `siem_instance_id`, `siem_organization_id`, `native_rule_id`, `version_seq` (monotonic int), `rule_name`, `rule_type`, `rule_category`, `original_rule_definition` (raw XML/JSON), `parsed_rule_definition_id`, `content_hash` (canonical SHA-256), `source_endpoint`, `source_auth_context` (non-secret: auth mode, client/service username, org scope — **zero secrets**), `retrieved_at`, `source_modified_at` (if exposed by SIEM), `effective_from`, `effective_to`, `parser_version`, `validation_status` (`VALID` | `PARSE_ERROR` | `UNSUPPORTED`), `definition_completeness_status` (`COMPLETE` | `PARTIAL` | `METADATA_ONLY` | `MISSING`), `provenance_metadata` (JSON).
5. **`parsed_rule_definitions` (Normalized AST & Semantics):**
   - `id`, `rule_version_id`, `parser_version`, `normalized_pattern_logic`, `subpatterns_json`, `exceptions_json`, `watchlists_json`, `lookups_json`, `incident_attr_mappings_json`, `org_scope_json`, `ast_support_status`.
6. **`incident_rule_mappings` (Explicit Historical Binding):**
   - `id`, `incident_id` (FK -> `incidents.id`), `rule_identity_id`, `rule_version_id` (nullable), `historical_version_state` (enum below), `mapping_confidence`, `mapping_method`, `mapped_at`.

---

## 3. Historical Correctness Guarantees

A current rule definition retrieved today **must NEVER** be silently assumed to be the definition that fired a historical incident in the past. Every `incident_rule_mappings` record MUST assign one of 6 explicit states:

| State | Meaning & Trigger Condition | Allowed Downstream Action |
|---|---|---|
| `EXACT_HISTORICAL_VERSION` | Rule version retrieved/imported prior to or matching `incident.first_seen_epoch`, or SIEM explicitly returned `source_modified_at <= incident.first_seen_epoch`. | Eligible for deterministic 3VL evaluation & contract execution. |
| `VERIFIED_UNCHANGED_VERSION` | Multiple snapshots prove `content_hash` remained unchanged across a window bracketing `incident.first_seen_epoch`. | Eligible for deterministic 3VL evaluation. |
| `CURRENT_VERSION_ONLY` | Rule was fetched after `incident.first_seen_epoch` and SIEM did not provide historical `source_modified_at` proof prior to incident time. | Deterministic reproduction labeled **PROVISIONAL_CURRENT_RULE**; governance prevents silent ground-truth mutation. |
| `AMBIGUOUS_RULE_VERSION` | Multiple org-scoped overrides or conflicting `content_hash` versions exist for `event_type` around `incident.first_seen_epoch`. | Force `ANALYST_REVIEW` / `HOLD` until disambiguated. |
| `MISSING_RULE_DEFINITION` | No rule definition exists in registry (`AUTO_SYNCED_FROM_INCIDENT` stub only). | `DeterministicRuleEngine` marks `UNVERIFIED`; Governance blocks `ACCEPT` when contract required. |
| `INCOMPLETE_RULE_DEFINITION` | Rule exists but lacks `<PatternClause>`, `<Exception>`, or referenced `<WatchList>`/`Lookup` semantics. | Classified `PARTIAL` / `INCOMPLETE`; Governance never issues false definitive FP from missing filters. |

- **Frozen AIS Evidence Preservation:** Historical cohorts (`AIS_2_6E_FROZEN_20`, `AIS_3_0_INDEPENDENT_HOLDOUT_100`, `LOCKED_TEST`) and already-captured `ais32_execution_records` / `ais32a_governance_decisions` remain immutable and never retroactively rewritten by rule synchronization.

---

## 4. Proposed Synchronization Strategy (Configurable Defaults)

| Sync Mode | Proposed Default | Operational Behavior |
|---|---|---|
| **Initial Full Sync** | On connector onboarding | Fetches all permitted rules (enabled & disabled), creates initial `rule_versions` (`v1`), computes `content_hash`. |
| **Incremental Sync** | Every `15 minutes` (if API supports `lastModified` / delta filtering) | Polls only changed rules; appends new `rule_version` only when `content_hash` changes. |
| **Full Reconciliation** | Every `24 hours` | Re-scans full catalog to detect deletions, disablements, org-scope edits, or missed deltas. |
| **On-Demand Missing Rule Retrieval** | Triggered on `Incident` ingestion cache-miss | Bounded single-rule lookup; never blocks incident persistence if SIEM rule endpoint fails. |
| **Admin-Triggered Sync** | Manual button (`Sync Now`) | RBAC `Administrator` only; writes `AuditLog` (`FORTISIEM_RULE_SYNC_TRIGGERED`). |
| **Immutability & Drift Hook** | Always on hash change | Appends `v(N+1)` (closes `vN.effective_to`), emits `PolicyDriftEvent`, invalidates `RuleContractRecord` to `PROVISIONAL`, invalidates `DeterministicCacheService`. |
| **Retry & Backoff** | Bounded exponential backoff (e.g., 3 retries: 2s, 8s, 30s; respects `503`) | Prevents hammering Supervisor; records sync failure without deleting cached versions. |
