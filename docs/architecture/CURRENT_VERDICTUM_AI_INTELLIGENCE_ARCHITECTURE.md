# Current Verdictum AI Intelligence Architecture

- **Category:** Architecture & Design
- **Document Type:** Living Architecture Document
- **Project:** Verdictum AI (`SOC-AI-Agent`)
- **Organization:** Wysetek Systems Technologists Pvt. Ltd.
- **Revision:** Phase 4 — Four-Agent Intelligence Optimization, Authoritative Evidence Recovery, Dynamic Investigation Context & Safety Hardening
- **Priority:** High
- **Owner Role:** Architecture / Engineering
- **Status:** Maintained (`NO ARCHITECTURAL TOPOLOGY OR DB SCHEMA CHANGE — IMPLEMENTED_AND_TESTED_LOCALLY` building on Phase 3 SHA `40b2c2b0` and initial `b9f524f5`; preserves AIS 4.2c Four-Agent topology, Alembic `026_ais42d_contract_intelligence_and_manual_actions`, Server 2 `Qwen/Qwen3-14B-AWQ`, disabled automatic incident closure, and untouched protected holdouts; `30/30` Phase 4 & regression tests pass; Task 6 live DEV20 verification pending UPLA Gate 1/2)
- **Authoritative Source Path:** `docs/architecture/CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md`
- **Last Verified:** 2026-12-16T03:15:00Z

> **Status Classification Legend:** `IMPLEMENTED_AND_VERIFIED` | `IMPLEMENTED_NOT_VERIFIED` | `PARTIALLY_IMPLEMENTED` | `PROPOSED` | `FUTURE` | `BLOCKED`

---

## 1. Executive Architecture Overview

Verdictum AI is an evidence-grounded, independently governed Security Operations Center (SOC) alert triage and detection-engineering platform designed for FortiSIEM incident workflows. Its primary architectural goal is separating deterministic evidence measurement, three-valued SIEM correlation execution, local LLM security reasoning, and independent application-level verdict publication governance so that no model hallucination, stale cache, or missing telemetry can silently issue an unsafe True Positive (TP) or False Positive (FP) verdict.

The platform operates across a two-server native Linux topology:
1. **Verdictum Core (`verdictum-core-01`, `172.26.41.240`)**: Hosts the Next.js 16.4.5 frontend, FastAPI backend, PostgreSQL database (62 SQLAlchemy models at Alembic head `026_ais42d_contract_intelligence_and_manual_actions`), Redis broker/cache, Celery workers, FortiSIEM incident/event connector & XML rule acquisition services, Deterministic Evidence & Rule Engines (`EVALUATOR_VERSION=3.6.1`, `MAX_EXPANDED_GROUP_MEMBERS=100000`), `DependencyResolutionService`, `RuleContractIntelligenceService`, `ManualActionCenterService`, `VerifiedIntelligencePackage` builder, `UniversalPromptEngine`, `DynamicPromptEngine` (`v4.2f-four-agent`), and `VerdictGovernanceEngine` (`GOVERNANCE_POLICY_VERSION=3.5.0`).
2. **Verdictum Cortex (`verdictum-cortex-01`, `13.204.214.64:8000/v1`)**: Hosts the local `Qwen/Qwen3-14B-AWQ` model served via an OpenAI-compatible vLLM endpoint with an effective `max_model_len=8192`, firewalled strictly to accept ingress from Server 1.

---

## 2. Current Intelligence Architecture

The **AIS 4.2c** investigation-centric intelligence architecture consolidates Verdictum AI's deterministic, tool-driven, and LLM-assisted components into a modular **Four-Agent Intelligence Orchestrator** (`Understand → Investigate → Verify → Analyze → Govern → Publish`), while preserving the AIS 4.2b (`AIS42B-CANDIDATE`) single-pass hybrid path for baseline comparison and rollback:

```mermaid
flowchart TD
    A[FortiSIEM Incident Ingestion] --> B[Immediate Evidence Preservation]
    B --> C[Intelligence Orchestrator - Bounded & Tenant-Isolated]
    C --> D[Agent 1: UNDERSTAND - Deterministic Rule & Contract]
    D --> E[Agent 2: INVESTIGATE - Tool-Driven Acquisition & Context]
    E --> F[Agent 3: VERIFY - 11-Dimension Deterministic Verification]
    F -->|Missing or Conflicting Evidence| E
    F --> G[Agent 4: ANALYZE - Dynamic Prompt Engine + Qwen3 14B AWQ]
    G --> H[Independent Verdict Governance + Modular Validator]
    H --> I[Trustworthy Verdict - Operational Publication Disabled]
```

### Verified Implementation Alignment & AIS 4.2c Four-Agent Consolidation
- **Modular Four-Agent Services (`backend/app/services/agents/`)**:
  - `AgentUnderstand` (`agent_understand.py`, deterministic): Reuses `RuleIntelligenceEngine`, `RuleExpressionParser`, `RuleMappingService`, and `VerdictSemanticsEngine` to emit `InvestigationRequirementsContract` (explicitly forbidding any preliminary verdict).
  - `AgentInvestigate` (`agent_investigate.py`, tool-driven): Reuses `FortiSIEMService`, `DependencyResolutionService`, `OrganizationalContextService`, and `VerifiedSemanticRetrievalService`; executes `EvidencePreservationService.preserve_incident_evidence()` immediately after ingestion (`IngestionService`) and classifies historical availability using the 6-state taxonomy (`CONFIRMED_RETENTION_EXPIRY`, `INCORRECT_QUERY_SCOPE`, `CONNECTOR_OR_PERMISSION_FAILURE`, `EVIDENCE_NOT_RETRIEVED`, `GENUINE_ZERO_OBSERVED_EVENTS`, `CONFIRMED_NON_OCCURRENCE`).
  - `AgentVerify` (`agent_verify.py`, deterministic): Verifies all 11 dimensions with 6-state outputs (`VERIFIED`, `PARTIALLY_VERIFIED`, `MISSING`, `CONFLICTING`, `UNAVAILABLE`, `NOT_APPLICABLE`), constructs `VerifiedIntelligencePackage`, and emits bounded `EvidenceAcquisitionRequest`s back to Agent 2.
  - `DynamicPromptEngine` (`dynamic_prompt_engine.py`) & `AgentAnalyze` (`agent_analyze.py`, LLM-assisted): Caches rule-level instructions strictly by `(rule_id, rule_version, contract_hash, prompt_version)` without cross-tenant or cross-incident leakage, enforces `<UNTRUSTED_INCIDENT_DATA>` delimiters and `8,192`-token ceiling, and emits structured `AgentAnalyzeOutput`.
  - `FourAgentOrchestrator` (`orchestrator.py`): Coordinates bounded concurrency (`Semaphore(4)`), bounded feedback loops (`max_retries=2`, `time_budget_seconds=120.0`, `query_budget=12`), durable `FourAgentInvestigationTrace` persistence, and independent governance (`VerdictGovernanceEngine`, `ModularVerdictValidator`, `ValidatorTransitionTracker`) with operational verdict publication disabled.
- **Shared Production & Benchmark Parity (`verdict_pipeline.py`, `ais32_benchmark_service.py`)**: `AIS42C-*` / `AIS42D-*` / `MODE_C` routes through the Four-Agent pipeline with trace persistence, while `AIS42B-CANDIDATE` / `MODE_A` / `MODE_B` remain intact for reproducible baseline comparison and rollback.
- **Automated Rule Contract Intelligence & Risk-Based Batch Certification (`rule_contract_intelligence_service.py`)**: Runs deterministic 16-point contract verification across all imported FortiSIEM rules with zero per-rule LLM calls, maps 17 semantic archetypes, assigns P0–P3 incident-weighted priority tiers, preserves valid `CERTIFIED` contracts (marking hash/dependency drift `STALE`), groups semantically equivalent contracts by AST signature, and enforces revalidated risk-based batch human certification (`ContractBatchCertification` + individual `AuditLog` entries).
- **Centralized Manual Action Center (`manual_action_center_service.py`)**: Consolidates unresolved human actions across 7 domains (`RULE_CONTRACT_CERTIFICATION`, `ORGANIZATIONAL_AUTHORIZATION`, `FORTISIEM_DEPENDENCY_GAP`, `UNSUPPORTED_RULE_SEMANTICS`, `GROUND_TRUTH_CONFLICT`, `MISSING_AUTHORITATIVE_EVIDENCE`, `DEPLOYMENT_APPROVAL`) with strict tenant isolation, deduplication, and `AUTO_RESOLVED` reconciliation.

---

## 3. Incident Processing Lifecycle

1. **Ingestion (`ingestion_service.py` / `fortisiem_service.py`)**: Ingests FortiSIEM incidents (API poll or ZIP/JSON upload with ZipGuard limits: 50 MB upload, 250 MB uncompressed, 2000 files, 50x ratio) into `incidents` and `incident_events`, separating closure metadata into `historical_ground_truth`.
2. **Allowlist & Sanitization (`model_payload_allowlist.py`, `historical_ground_truth_validator.py`)**: Recursively strips ground truth, closure comments, resolution, and historical ML confidence keys.
3. **Policy & Contract Resolution (`policy_eligibility_service.py`, `rule_intelligence_engine.py`)**: Live triage enforces an `APPROVED` `PromptVersion` (rejecting `DRAFT_NOT_APPROVED`, `POLICY_REVOKED`, `RULE_SUSPENDED`, `SEMANTIC_MISMATCH`) and builds/loads the typed `DynamicRuleContract`. If the underlying rule definition hash changes, any prior `APPROVED` contract state is invalidated back to `PROVISIONAL` until re-certified.
4. **Deterministic Package Construction (`intelligence_package_builder.py`)**: Computes normalization, exact math, population completeness, 3VL correlation, and SHA-256 package integrity seals.
5. **Token Budgeting & Remote `/tokenize` Parity (`token_budget_service.py`, `universal_prompt_engine.py`, `tokenizer_service.py`)**: Compacts non-critical evidence deterministically within the 8,192-token ceiling while preserving mandatory contract fields.
6. **Inference (`model_provider/openai_compatible.py`, `gpu_manager.py`)**: Enforces concurrency semaphore (`max=4`) and circuit breaker (`threshold=5`, `cooldown=30s`), sends `enable_thinking=False`, and captures wire prompts in `actual_llm_prompt_captures`.
7. **Validation & Independent Governance (`independent_verdict_validator.py`, `modular_verdict_validator.py`, `verdict_governance_engine.py`)**: Validates JSON schema, grounding references (`EV-*`), high-risk claim support, and applies `ACCEPT` / `REPAIR` / `REPLACE` / `HOLD`.
8. **Persistence & UI (`ai_verdict_service.py`)**: Persists governed verdicts to `incidents.ai_verdict` (unless `HOLD` / `NOT_ISSUED` or `SHADOW` pilot), immutable `ais32a_governance_decisions`, `token_usage_records`, `telemetry_timeline_records`, and `audit_logs`.

```mermaid
flowchart LR
    INC[FortiSIEM Incident + Events] --> SAN[Allowlist & GT Stripping]
    SAN --> NORM[Deterministic Normalization & Nanosecond Math]
    NORM --> CORR[3VL AST Correlation Engine]
    CORR --> PKG[VerifiedIntelligencePackage + SHA-256]
    PKG --> UPE[UniversalPromptEngine v3.2a.1]
    UPE --> LLM[Qwen/Qwen3-14B-AWQ on Server 2]
    LLM --> VAL[Modular & Claim Validators]
    VAL --> GOV[VerdictGovernanceEngine]
    GOV --> OUT[TP / FP / ANALYST_REVIEW / NOT_ISSUED]
```

---

## 4. Deterministic Evidence Architecture

Implemented in `backend/app/services/deterministic_evidence_engine.py` (`ENGINE_VERSION = "3.2a.1"`):
- **8-State Field Provenance (`FieldValueState`)**: Explicitly distinguishes `MISSING`, `EXPLICIT_NULL`, `EMPTY`, `ZERO`, `INVALID`, `UNVERIFIED`, `CONFLICTING`, and `VERIFIED`. Missing or invalid numeric counters are never coerced to `0`.
- **Normalized Event Type Integrity**: Never invents a normalized FortiSIEM `Event Type` from unparsed raw vendor IDs (e.g., `FTNT-FGT-100001001` remains `UNVERIFIED`), while preserving FortiSIEM parser-verified `Event Type` values when `Event Parse Status == 1` or `Event Parser Name` is recorded.
- **Exact Integer Nanosecond Math (`DeterministicMathEngine`)**: Computes `eventtime_difference_nanoseconds` and `eventtime_duration_seconds` using exact Python integer arithmetic (`// 1_000_000_000`, `% 1_000_000_000`) to eliminate floating-point rounding drift, plus exact `sum`, `min`, `max`, `avg` over non-null bytes and distinct non-null source IPs.
- **4-State Population Completeness (`EvidenceCompletenessEngine`)**: Separates `COMPLETE`, `INCOMPLETE`, `UNKNOWN`, and `CONFLICTING` based on `incidentCount`, pagination flags, truncation markers, and retrieved counts.

---

## 5. Correlation Execution Architecture

Implemented in `backend/app/services/deterministic_rule_engine.py`, `backend/app/services/fortisiem_xml_importer.py`, `backend/app/services/rule_mapping_service.py`, and `backend/app/services/fortisiem_service.py`:
- **ADR — FortiSIEM XML Export as Primary Authoritative Rule Acquisition Method (`IMPLEMENTED_AND_VERIFIED` Stage-1)**:
  - **Existing Connector Reused (`FortiSIEMService`)**: Continues using FortiSIEM APIs strictly for incident polling and associated raw event retrieval without duplicating the connector. Speculative `fetch_rule_from_siem()` probes are disabled by default behind `FORTISIEM_REMOTE_RULE_FETCH_ENABLED=False` (with FSI 0.1c native API rule retrieval explicitly `DEFERRED / SUPERSEDED_BY_XML_ADR`), unconditional `fixtures/Incident json.zip` fallback is removed from `sync_all_rules_from_siem()`, `_auto_create_rule_from_incident()` creates `METADATA_ONLY` stubs without ever writing runtime `incidentDetail` JSON into `Rule.pattern_logic`, and authoritative XML rules are protected against overwrite.
  - **Hardened XML Ingestion (`FortiSIEMXmlImportService`)**: Parses both native `<rules><DataRequest>` exports (e.g. `Rule (1).xml`: `200` rules) and `<Rule>`/`<rule>` bundles using `defusedxml` (`XML_IMPORT_MAX_BYTES=10MB`, `100,000` elements, depth `32`, rejecting XXE/DTD/ENTITY/null bytes/unsafe encodings), extracting only direct trigger `<PatternClause>` (preserving `<ClearCondition>`, `<DynWatchLists>`, `<GlobalConstr>`, correlation operators such as `FOLLOWED_BY`, and `<ArgList>` without conflating clear logic with trigger logic).
  - **2-Step Staged Workflow & Concurrency Safety**: `/api/rules/xml/preview` stages an immutable `RuleImportStaging` payload with SHA-256 verification and classification diff (`new`, `unchanged`, `updated`, `metadata_upgrades`, `conflicts`, `dependency_warnings`, `unsupported`, `invalid`), while `/api/rules/xml/confirm` acquires a `DistributedLockManager` lock, commits immutable append-only `RuleVersion` rows (`v1`, `v2`, ... enforced by SQLAlchemy `before_update` guard), tracks external dependencies in `RuleDependency`, reconciles `IncidentRuleMapping`, and writes tamper-evident HMAC `AuditLog` entries.
  - **Stage-1 `Rule (1).xml` (`200` Rules) Verified Classification**: `182` `EXECUTABLE` (`ELIGIBLE`), `15` `DEPENDENCY_REQUIRED` (`BLOCKED_MISSING_DEPENDENCY` due to unresolved `Group@...` or `DeviceToCMDBAttr:...` external dependencies, never guessed), `2` `PARTIALLY_SUPPORTED`, `1` `UNSUPPORTED` (`FOLLOWED_BY` / cross-subpattern operators), `0` `INVALID`; idempotency verified (`200 unchanged`, `0 versions_created` on repeat upload).
- **Single-Source Rule Support Classification (`has_executable_rule_syntax()` / `classify_rule_support()`) [`IMPLEMENTED_AND_VERIFIED`]**: Unified 8-state readiness classification across `DeterministicRuleEngine`, `IntelligencePackageBuilder`, `DynamicRuleContract`, and `/api/ais32/overview`, aligned with `parse_status` (`EXECUTABLE`, `DEPENDENCY_REQUIRED`, `PARTIALLY_SUPPORTED`, `UNSUPPORTED`, `INVALID`, `METADATA_ONLY`).

```mermaid
flowchart TD
    EXP["FortiSIEM GUI XML Export (<rules><DataRequest>)"] --> PREV["POST /api/rules/xml/preview (defusedxml + SHA-256 Staging)"]
    PREV --> CONF["POST /api/rules/xml/confirm (Admin RBAC + DistributedLock)"]
    CONF --> PARSE["parse_rule_element() Direct PatternClause (Not ClearCondition)"]
    PARSE --> VER["Immutable rule_versions (raw SHA-256 + canonical AST SHA-256)"]
    PARSE --> DEP["rule_dependencies (Group@, DynWatchLists, DeviceToCMDBAttr)"]
    INC["incidents + incident_events (Existing FortiSIEM Connector)"] --> MAP["RuleMappingService (incident_rule_mappings + 6 Historical States)"]
    VER --> MAP
    MAP --> PKG["IntelligencePackageBuilder.load_fsi_rule_context() + build_package()"]
    DEP --> PKG
    PKG --> DET["DeterministicRuleEngine (3VL AST + Fail-Closed UNRESOLVED_DEPENDENCY)"]
    DET --> UPE["UniversalPromptEngine (Parity Mode B + Injection Guard)"]
    UPE --> LLM["Server 2: Qwen/Qwen3-14B-AWQ"]
    LLM --> GOV["VerdictGovernanceEngine (ACCEPT / REPAIR / REPLACE / HOLD)"]
    GOV --> UI["Incident Triage & Rule Management UI (/detection-intelligence)"]
```
- **Recursive-Descent Boolean AST Parser (`RuleExpressionParser`, `EVALUATOR_VERSION = 3.6.0`)**: Parses `IF` / `Expression:` / bare predicate expressions respecting `NOT > AND > OR` precedence, nested parentheses, optional-whitespace symbolic predicates, `CONTAIN` / `NOT CONTAIN`, quoted `REGEXP ("...")` wrappers, and attribute operators (`=`, `!=`, `IN`, `NOT IN`, `IS NULL`, `IS NOT NULL`, `>`, `>=`, `<`, `<=`, `RANGE`, `BETWEEN`, `NOT BETWEEN`, `CONTAINS`, `NOT CONTAINS`, `REGEXP`, `NOT REGEXP`, `MATCHES`).
- **Typed IP, CIDR, IP-Range & Bounded Nested-Group Evaluation (`AIS 3.6a`)**:
  - `is_ip_attribute()` + `parse_ip_member_matcher()` + `_eval_ip_membership_3vl()` enforce typed IPv4/IPv6 exact address, strict CIDR (`strict=True`), inclusive IP range (`lo-hi`, `lo TO hi`), and mixed address-family evaluation strictly on IP-typed attributes (`source_ip`, `destination_ip`, `reporting_ip`), preserving exact lowercase string matching on `eventType`, application, and device identifiers. Reversed ranges, malformed CIDRs, mixed-family ranges, and invalid observed IPs fail closed to `UNKNOWN` (and `NOT UNKNOWN == UNKNOWN`).
  - `expand_group_dependencies()` performs bounded recursive `Group@` expansion (`MAX_GROUP_EXPANSION_DEPTH=10`, `MAX_EXPANDED_GROUP_MEMBERS=10000`) with deterministic deduplication, cycle detection, missing child detection, and unsupported group expression guards across both `RuleExpressionParser.parse()` and `_eval_predicate_3vl()`.
- **Tenant-Aware Dependency Resolution & Offline Validation (`dependency_resolution_service.py`)**: `load_fsi_rule_context()` derives tenant identity from `incident.customer` (falling back to `rule.organization_scope`) and invokes `resolve_tenant_dependencies_from_rows()` deterministically (independent of DB query order), enforcing `GLOBAL` / tenant isolation, explicit `scope_resolution_policy` (`TENANT_OVERRIDE`, `TENANT_UNION_GLOBAL`, `TENANT_ONLY`, `GLOBAL_ONLY`, `GLOBAL_FALLBACK`), fail-closed ambiguity when `GLOBAL` and tenant rows coexist under `UNSPECIFIED` policy, effective date windows, and strict rejection of `SYNTHETIC_TEST_ONLY` fixtures. `OfflineDependencyValidator` + `POST /api/rules/dependencies/validate-offline` validate payloads without marking unresolved dependencies resolved. `classify_rule_support()` accepts tenant-resolved dependencies so `/api/ais32/overview`, `/api/rules/stats`, and runtime evaluation share identical readiness semantics.
- **Three-Valued Logic (`ThreeValuedStatus`: `SATISFIED`, `NOT_SATISFIED`, `UNKNOWN`)**:
  - `UNKNOWN AND NOT_SATISFIED = NOT_SATISFIED`; `UNKNOWN OR SATISFIED = SATISFIED`; `NOT UNKNOWN = UNKNOWN`.
  - Unsupported temporal operators (`FOLLOWED_BY`, `BEFORE/AFTER`, `ABSENCE`, cross-`SubPattern` joins) or metadata-only definitions are classified explicitly rather than silently succeeding.
- **Trigger vs Sample Distinction**: Outputs separate fields for `confirmed_normalized_event_filter`, `supplied_event_rule_reproduction`, and `original_fortisiem_trigger_validity`, `deterministic_status`, `unresolved_dependencies`, `historical_version_status`, plus `QualifyingCountBounds`.

---

## 6. LLM Intelligence Architecture

- **Model**: `Qwen/Qwen3-14B-AWQ` hosted on Verdictum Cortex (`vLLM` OpenAI-compatible API).
- **Verified Runtime Context Ceiling**: `max_model_len = 8192` tokens (verified via `/api/llm/config` and live vLLM validation).
- **Unified Prompt Engine (`UniversalPromptEngine` `v3.2a.1` + AIS 3.3 Parity)**: Shared across Mode A (`NEUTRAL_SOC_BASELINE_V2`), Mode B (`AIS32A_HYBRID_v3.2a.1`), and production `verdict_pipeline.py` (when `DynamicRuleContract` + `VerifiedIntelligencePackage` are active), providing `<UNTRUSTED_INCIDENT_DATA>` delimiter isolation, remote `/tokenize` verification, deterministic multi-step compaction preserving critical mandatory fields, and `validate_structured_output()` with at most 1 bounded repair retry. `PolicyCompilerService` + `TokenBudgetService` remain intact as fallback compatibility.
- **Organizational Context Hardening (`OrganizationalContextService`)**: Enforces scope restrictions (`allowed_hosts`, `allowed_users`, `allowed_rules`, `allowed_ips`, `requires_change_ticket`), `incident_timestamp` temporal validity checks (passed by both `verdict_pipeline.py` and `ais32_benchmark_service.py`), 4 extended policy/threat context categories (`PROHIBITED_SOFTWARE`, `SECURITY_POLICY`, `TRUSTED_INTEGRATION`, `THREAT_CONTEXT`), bulk import (`POST /api/ais32/org-context/import`), and `context_version_hash` cache invalidation.

```mermaid
flowchart LR
    SRC[Verified Org Source / Admin Input] --> IMP[POST /api/ais32/org-context or /import]
    IMP --> PEND[PENDING Approval + Tenant Scope]
    PEND --> DEC[Admin Approve / Reject / Revoke]
    DEC --> CACHE[Redis Hash Invalidation context_version_hash]
    CACHE --> EVAL[Temporal Scope Match at incident_timestamp]
```
- **Inference Parameters**: `temperature = 0.0`, `top_p = 1.0`, `enable_thinking = False` (verified via `attempt_audit`), frozen Cycle 2 runtime allocation via `LLMConfigService.resolve_runtime_token_budget()` (`max_context_tokens = 8192`, `target_input_budget = 7424`, `max_completion_tokens = 768`) paired with concise `_MODE_B_STRUCTURED_OUTPUT_CONTRACT` (`<=65`-word reason, `<=2` claims) and single headroom-bounded corrective retry.

---

## 7. Independent Governance Architecture

Implemented in `backend/app/services/verdict_governance_engine.py` (`GOVERNANCE_POLICY_VERSION = "3.5.0"`):
- **LLM Proposal vs Published Verdict**: LLM outputs are treated strictly as untrusted *proposals* (`raw_llm_verdict`). Only `VerdictGovernanceEngine.govern()` determines `governed_verdict` and `publication_status` (`PUBLISHED` vs `NOT_ISSUED`).
- **Four Governance Actions**:
  - `ACCEPT`: Proposed verdict is policy-eligible and all structured + narrative claims pass `IndependentClaimVerifier`.
  - `REPAIR`: Proposed verdict is policy-eligible, but unsupported high-risk claims (e.g., uncorroborated `malware_infection`, `endpoint_compromise`, `data_exfiltration`, `c2`, `organizational_authorization`, sent-bytes exfiltration fallacy) or numeric contradictions are replaced with a deterministic verified-fact summary.
  - `REPLACE`: Proposed verdict violates deterministic policy/completeness/schema rules (e.g., definitive TP/FP when correlation failed under `UNKNOWN` population -> `ANALYST_REVIEW`; definitive TP when complete population fails mandatory rule -> `FALSE_POSITIVE`; `validator_result.validation_status == REJECTED` or ungrounded claim -> `ANALYST_REVIEW`).
  - `HOLD` (`NOT_ISSUED`): Overflow/upstream failure, unverified provenance, `critical_evidence_dropped`, real truncated/schema-invalid LLM output (`finish_reason="length"` or `_truncated_output=True`), package integrity failure, conflicting population, `UNSUPPORTED` semantics, or unapproved contract when `enforce_approved_contract=True`.
- **Principle 15 & 16 Enforcement**: Satisfying a correlation rule proves `detection_validity`, NOT maliciousness; when `detection_objective_established` is not deterministically settled (`None`), Governance preserves valid grounded LLM `TRUE_POSITIVE`, `FALSE_POSITIVE`, or `ANALYST_REVIEW` classifications instead of blindly forcing `TRUE_POSITIVE`. Similarly, unsatisfied reproduction under `UNKNOWN`/`INCOMPLETE` population never becomes `FALSE_POSITIVE`.

---

## 8. Database Architecture

- **Production Database**: PostgreSQL 16+ on Verdictum Core (`verdictum-core-01`, `pool_size=20`, `max_overflow=10`, `pool_recycle=1800s`).
- **Local Development / Test Database**: SQLite (`aiosqlite` / `sqlite3` at `backend/ai_verdict.db`; tests use isolated temporary SQLite databases migrated via Alembic).
- **Schema Management**: Alembic (`backend/alembic/versions/001` through `026_ais42d_contract_intelligence_and_manual_actions`). Runtime DDL is strictly forbidden (`main.py` legacy inline `ALTER TABLE users ADD COLUMN customer` removed cleanly in AIS 4.0). Migration `025_ais42c_four_agent_and_evidence_preservation` non-destructively adds `evidence_preservation_snapshots` and `four_agent_investigation_traces`; Migration `026_ais42d_contract_intelligence_and_manual_actions` non-destructively extends `ais32_rule_contracts` with indexed lifecycle/risk/priority/incident/dependency/batch/equivalence/verification/stale columns and adds `contract_batch_certifications` and `manual_action_items` while preserving all operational rows, `rule_versions`, `AIS_3_3_PILOT_COHORT`, and `historical_ground_truth`.
- **Backup & Recovery**: `deployment/scripts/backup_db.sh` updated cleanly in AIS 4.0 to produce both compressed PostgreSQL custom-format archives (`pg_dump -Fc -Z 6`) and gzipped SQL portability dumps with `.sha256` verification manifests and optional replication to `EXTERNAL_BACKUP_DIR`; offline `create_backup` / `restore_backup` SHA-256 dry-run verification passes (`test_backup_restore.py`). Automated off-host cron scheduling / WAL archiving onto dedicated storage remains tracked under `VAI-6`.

```mermaid
erDiagram
    users ||--o{ audit_logs : generates
    users ||--o{ sentinel_conversations : owns
    sentinel_conversations ||--o{ sentinel_messages : contains
    rules ||--o{ incidents : classifies
    rules ||--o{ rule_versions : versions
    rule_import_batches ||--o{ rule_versions : imports
    rule_import_batches ||--o| rule_import_staging : staged_from
    rules ||--o{ incident_rule_mappings : mapped_rule
    rule_versions ||--o{ incident_rule_mappings : version_ref
    rules ||--o{ rule_prompts : configures
    rules ||--o{ ais32_rule_contracts : contracts
    rules ||--o{ rule_learning_profiles : tracks
    rule_prompts ||--o{ prompt_versions : versions
    incidents ||--|| incident_rule_mappings : resolved_mapping
    incidents ||--o{ incident_events : has_events
    incidents ||--|| historical_ground_truth : isolates_gt
    incidents ||--o{ investigations : reviewed_in
    incidents ||--o{ analyst_verdict_reviews : blind_reviews
    analyst_verdict_reviews ||--o{ analyst_review_adjudications : adjudicated_by
    benchmark_cohorts ||--o{ benchmark_cohort_items : contains
    incidents ||--o{ benchmark_cohort_items : member_of
    ais31_benchmark_runs ||--o{ ais31_benchmark_results : records
```

*(Complete 59-table inventory and migration matrix are documented in [DATABASE_AND_CACHE_ARCHITECTURE.md](DATABASE_AND_CACHE_ARCHITECTURE.md) and `FSI_1_0/DATABASE_SCHEMA_CHANGE_MATRIX.json`.)*

---

## 9. Caching and Asynchronous Processing Architecture

- **Redis (`redis://127.0.0.1:6379/0`)**:
  - **Deterministic Intelligence Package Cache (`ais32a:intel_pkg:<incident_id>:<sha256>`)**: `TTL = 900s`, key binds 14 inputs (`incident_id`, `evidence_hash`, `rule_definition_hash`, `normalization_version`, `evaluator_version`, `context_version`, `governance_policy_version`, `contract_hash`, `completeness_hash`, `package_schema_version`, `prompt_policy_hash`, `model_config_hash`, `tenant_scope`, and `dependency_snapshot_hash`). `verdict_pipeline.py` binds full resolved dependency memberships, `EVALUATOR_VERSION=3.6.0`, and tenant scope so cross-tenant cache reuse or stale dependency snapshots cannot occur.
  - **Organizational Context Cache (`ais32:org_ctx:<customer>:approved`)**: Invalidated on every create/approve/revoke/reject mutation.
  - **AIS 4.0 Operational Read-Through Caches (`cache_service.py`)**: Tenant-isolated JSON caches for Dashboard Metrics (`ais40:cache:dashboard:<scope>`, `TTL=30s`), Rule Stats (`ais40:cache:rules_stats:<scope>`, `TTL=60s`), and AIS 3.2 Overview (`ais40:cache:ais32_overview:<scope>`, `TTL=60s`) with prefix invalidation on ingestion, XML import/reparse, dependency resolution, and contract updates (`test_ais_4_0_performance_and_cache.py`), plus `RuleIntelligenceEngine.get_or_build_contracts_bulk()` eliminating 3,862-rule N+1 loops (`2` SQL queries instead of `7,724`).
  - **Auth Revocation & Lockout Store (`token_revocation_service.py`)**: Redis (`ais40:auth:revoked:<jti>`, `ais40:auth:user_invalid_before:<user_id>`, `ais40:auth:login_fail:<user|ip>`) backed persistently by PostgreSQL `revoked_tokens` and `users.token_invalid_before`.
  - **Distributed Locks (`distributed_locks` DB + Redis)**: Cross-worker lease protection (`TTL=120s`) before committing incident verdicts.
- **Celery Queues (`celery_app.py`)**:
  - `live_triage` (`incident.live`) -> `triage_incident_task` (`max_retries=3`, exponential backoff + `QueuedTask` `DEAD_LETTER` state).
  - `simulation_replay` (`simulation.replay`) -> `run_policy_simulation_task`, `run_dry_run_job_task`.
  - `maintenance` (`system.maintenance`) -> `cleanup_expired_auth_and_locks_task` (`beat_schedule` every 15 minutes purging expired `revoked_tokens` and `distributed_locks`, resolving `VAI-21`).
  - Worker concurrency: `worker_concurrency=4`, `worker_prefetch_multiplier=1`, `task_acks_late=True`, `task_reject_on_worker_lost=True`.
- **Circuit Breaker & Backpressure (`gpu_manager.py`)**: `LLM_MAX_CONCURRENT_REQUESTS=4` semaphore; `GPUServerCircuitBreaker` trips `CLOSED -> OPEN` after `5` consecutive failures with `30s` recovery cooldown into `HALF_OPEN`.

---

## 10. Security Architecture

| Security Control | State & Notes |
|---|---|
| **Authentication & Session AAA** | **IMPLEMENTED (AIS 4.0)**: `bcrypt` (12 rounds), `HS256` JWT bound to `jti`/`iat`/`iat_ts`/`iss`/`aud`/`token_type`, sliding `HttpOnly`/`SameSite=lax` cookie refresh rotation (`POST /api/auth/refresh`, `VAI-7`) removing frontend `localStorage` JWT persistence (`ai_verdict_token`), DB+Redis `jti` revocation on `/logout`/`/change-password`/admin updates, brute-force login lockout (`429` + `Retry-After` + HMAC `LOGIN_LOCKED`), and `LOGIN_BLOCKED_INACTIVE` audit logging. |
| **RBAC & Multi-Tenant Isolation** | **IMPLEMENTED (AIS 4.0)**: Centralized `tenant_scope.py` enforcing `user.customer` isolation and role separation across `dashboard`, `audit` (`Administrator`-only), `investigations`, `imports`, `learning`, `tokens`, `telemetry`, `rules`, `dry-run`, `evaluations`, `pilot`, `ais32`, and `verdict-intelligence`; `HistoricalGroundTruth` & `sanitize_blind_review_payload()` strip leakage keys. |
| **Injection, XML & API Headers** | **IMPLEMENTED (AIS 4.0)**: `RequestContextAndSecurityMiddleware` injects `X-Request-ID`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store` on `/api/auth`, standardized `{"detail","error":{"code","message","request_id"}}` envelopes, duplicate `/api/api/health`+`/api/api/metrics` mounts removed (`VAI-20`), `<UNTRUSTED_INCIDENT_DATA>` delimiters, and `defusedxml` XML ingestion guards. |
| **Transport & Secrets** | **PARTIAL**: Nginx TLS on Server 1 ingress; Server 1↔2 HTTP firewall-restricted (`VAI-4` TLS deferred — Server 2 untouched); `.env` via `pydantic-settings` (`SECRET_KEY` validated, SIEM password not persisted). |
| **Audit Logging** | **IMPLEMENTED**: `AuditService.log()` records HMAC-SHA256 signed entries for auth (`LOGIN_SUCCESS`, `LOGIN_FAILED`, `LOGIN_LOCKED`, `LOGIN_BLOCKED_INACTIVE`, `TOKEN_REFRESHED`, `LOGOUT`, `PASSWORD_CHANGED`), evaluations, contract approvals/rejections, org-context decisions, and governance overrides. |

*(Details in [SECURITY_ARCHITECTURE.md](SECURITY_ARCHITECTURE.md) and companion [VERDICTUM_AI_ENTERPRISE_PRODUCTION_ARCHITECTURE.md](VERDICTUM_AI_ENTERPRISE_PRODUCTION_ARCHITECTURE.md).)*

---

## 11. Server Architecture

- **Server 1 — Verdictum Core (`verdictum-core-01` / `verdictum-app-01`, `172.26.41.240`)**: Authoritative production directory `/opt/wysesoc-ai` (deployed via UPLA Gate 2; legacy docs/systemd units reference `/opt/ai-verdict`). Runs Nginx, `ai-verdict-frontend.service` (port `3000`), `ai-verdict-backend.service` (Uvicorn port `8000`, 4 workers), `ai-verdict-worker.service` (Celery), `ai-verdict-scheduler.service`, PostgreSQL, and Redis. VIM 1.0 adds localhost-bound Node Exporter (`127.0.0.1:9100`), Central Prometheus (`127.0.0.1:9090`, 30d/10GB retention), SSRF-allowlisted `PrometheusClient` (`prometheus_client.py`), and freshness-gated coalescing in `InferenceHealthMonitor` (`system_monitor_service.py`).
- **Server 2 — Verdictum Cortex (`verdictum-cortex-01`, `13.204.214.64:8000`)**: Runs vLLM serving `Qwen/Qwen3-14B-AWQ` (`max_model_len=8192`) untouched. Firewall restricts ingress strictly to Server 1 outbound IP (`45.64.199.13`). VIM 1.0 introduces read-only `verdictum_gpu_collector.py` (5s `nvidia-smi` atomic Prometheus textfile writer), Node Exporter (`:9100`) textfile + mTLS, and Nginx read-only mTLS proxy (`:9101` -> `127.0.0.1:8000/metrics`). AI verdict intelligence, prompts, and `vllm-server.service` remain completely unchanged.

```mermaid
flowchart LR
    U[Authorized SOC Users] --> A[Nginx Reverse Proxy]

    subgraph S1[Server 1 - Verdictum Core]
        A --> F[Next.js Frontend :3000]
        F --> B[FastAPI Backend :8000]
        B --> I[Incident Intelligence Services]
        I --> G[Verdict Governance Engine]
        B --> P[(PostgreSQL)]
        B --> R[(Redis)]
        R --> C[Celery Workers]
        C --> I
        B --> L[LLM Orchestration]
        L --> G
    end

    FS[FortiSIEM] --> B

    subgraph S2[Server 2 - Verdictum Cortex]
        V[vLLM Inference API :8000]
        V --> M[Qwen3 14B AWQ]
        M --> GPU[GPU Runtime]
    end

    L --> V
    V --> L

    B --> AU[Audit Evidence & Captures]
    B --> KB[Kanban Board Documentation]
```

---

## 12. Frontend Architecture

Next.js 16.4.5 App Router (`frontend/src/app/`, 21 compiled App Router entries after AIS 4.0 `VAI-17` removal of 13 shadowed legacy wrapper pages while preserving all 15 Next.js `redirects()` in `next.config.ts`) with Tailwind CSS Obsidian/Classic theme and cookie-first sliding-refresh session client (`AppContext.tsx`, `lib/api.ts`):
- **Role-Aware Navigation & Workspace Clarity (`Sidebar.tsx`, `Header.tsx`, `page.tsx`)**: SOC Analysts & Read-Only Viewers see streamlined operational navigation (`Agent Mission Control` with 4 SOC Quick Actions, `AI Triage Workbench`, `Telemetry Hub`, `Human Review Queue`, `Verdictum Sentinel`, `Detection Intelligence`, `Agent Memory`, `Verdict Intelligence`, and `Governance & Access`), while Administrators additionally access engineering/control consoles (`Agent Intelligence Studio`, `Agent Simulation Lab`, `Inference Control`, `Agent Configuration`, `Verdictum AI Admin Guide`, and `ServerInfrastructureMonitor`). Header surfaces authorized `Tenant Scope` badge (`user.customer || "GLOBAL"`).
- **Copilot (`/soc-chatbot`)**: Verdictum Sentinel streaming copilot with context-aware token budgeting and AIS 4.0 smart scroll (`chatViewportRef`, `isNearBottomRef`, `Jump to latest` button respecting manual scroll-up during streaming).
- **Agent Intelligence Studio (`/agent-intelligence-studio`), Blind Review (`/human-review-queue`), and Rule Management (`/detection-intelligence`)**: Preserved with full AIS 3.2/3.5/3.6a intelligence contracts, double-blind safeguards, and FSI 1.0 XML import/reparse workflows. Under AIS 4.1 Cycle 4c UI architecture correction, the main `/agent-intelligence-studio` landing page hosts top-level tabs (**Detection Rules Directory**, **Contracts & Batch Cert** at `?tab=contracts`, **Manual Action Center** at `?tab=manual_actions`, and **Organizational Intelligence** at `?tab=organizational_intelligence`) so contract batch certification, manual action governance, and tenant-level organizational context management are accessible without selecting any rule. Under **AIS 4.2c/4.2d**, `FourAgentTimelinePanel.tsx`, `RuleContractManagementPanel.tsx` (server-side pagination/filtering/search defaulting to actionable pending items, incident-weighted coverage, batch certification UI, export), and `ManualActionCenterPanel.tsx` integrate cleanly into Studio with operational publication disabled.

---

## 13. Evaluation Architecture

- **Three-Way Paired Protocol (`AIS32BenchmarkService`)**:
  - **Mode A**: Standalone LLM (`NEUTRAL_SOC_BASELINE_V2`) with sanitized raw incident + rule text (no hybrid deterministic facts).
  - **Mode B**: Hybrid LLM (`AIS32A_HYBRID_v3.2a.1`) receiving `VerifiedIntelligencePackage` + `DynamicRuleContract` + `OrganizationalContext` (raw ungoverned LLM proposal scored separately).
  - **Mode C**: Governed Hybrid applying `VerdictGovernanceEngine.govern()` deterministically over the *exact captured Mode B response* (`0` extra LLM calls for deterministic governance).
- **Cohorts & Scoring**:
  - `AIS_2_6E_FROZEN_20`: Frozen 20-incident regression cohort (10 CrowdStrike + 10 Prisma SASE; `GT2_SINGLE_REVIEW` on Server 1, `GT1_HISTORICAL_ONLY` in local baseline). Must NOT be treated as an independent unseen holdout.
  - `AIS_3_3_PILOT_COHORT`: Previously unseen 20–40 incident pilot cohort selected via `POST /api/ais32/cohorts/ais33-pilot/ensure` with strict exclusion against `AIS_2_6E_FROZEN_20`, `AIS_3_0_INDEPENDENT_HOLDOUT_100`, `AIS_3_2_DEVELOPMENT`, `LearningRecord`, `ActualLLMPromptCapture`, and duplicate raw SHA-256 clusters.
  - **Corrected Metric Denominators (`AIS32BenchmarkService.compute_full_metrics()`)**: Explicitly separates Selective Accuracy (`C / DB`), Full-Cohort Decision Coverage (`D / N`), Binary-GT Decision Coverage (`DB / B`), Full-Cohort Correct Decision Yield (`C / N`), Binary-GT Correct Decision Yield (`C / B`), `tp_abstention_rate_pct`, and `fp_abstention_rate_pct`, with Wilson 95% CIs, `UNDEFINED` zero-denominator handling, and preregistered thresholds (`GET /api/ais32/acceptance-thresholds`). Live AIS 3.3 pilot/holdout execution in `execute_mode_run()` is gated by `get_ais33_benchmark_readiness()` until frozen, GT-3 certified, and thresholds approved.

```mermaid
flowchart TD
    COH[Frozen AIS_3_3_PILOT_COHORT] --> R1[Reviewer 1 Blind Review]
    COH --> R2[Reviewer 2 Blind Review]
    R1 --> CMP{Agree?}
    R2 --> CMP
    CMP -- Yes --> GT3[GT3_CERTIFIED / CERTIFIED_INCONCLUSIVE]
    CMP -- No --> ADJ[Conflict Adjudication Queue]
    ADJ --> GT3
```

```mermaid
flowchart LR
    PROD[Production Live Triage verdict_pipeline.py] --> UPE[UniversalPromptEngine MODE_B]
    BENCH[Benchmark Mode B ais32_benchmark_service.py] --> UPE
    UPE --> PROV[OpenAICompatibleProvider Qwen3-14B-AWQ]
    PROV --> GOV[ModularVerdictValidator + VerdictGovernanceEngine]
```

---

## 14. Deployment Architecture

- **Git Workflow & UPLA Gates**: Project `SOC-AI-Agent` runs in UPLA `FULL_WORKFLOW` mode on branch `feature/phase3-compact-ui` (`origin`: `https://github.com/Wysetek-ELK/WyseSOC-AI.git`). All remote updates require Gate 1 (GitHub sync + remote SHA verification) followed by Gate 2 (Server 1 deploy via SSH to `/opt/wysesoc-ai`).
- **Migrations & Rollback**: `alembic upgrade head` executes prior to service restart (`ai-verdict-backend.service`, `ai-verdict-frontend.service`). `deployment/scripts/rollback_server1.sh` and `verify_server1.sh` auto-detect `/opt/wysesoc-ai` vs `/opt/ai-verdict`. *(Protected files `.upla/config.json` and `deployment/systemd/*.service` still reference `/opt/ai-verdict` until explicitly updated under UPLA protected-file governance.)*

---

## 15. Architecture Limitations

1. **FortiSIEM Native Rule API Discovery (`FSI 0.1c` — `DEFERRED / SUPERSEDED_BY_XML_ADR`)**: Automated remote rule fetching via FortiSIEM Supervisor APIs is explicitly deferred/superseded under the FSI 1.0 ADR; `FORTISIEM_REMOTE_RULE_FETCH_ENABLED` remains `False`, and existing TLS (`CN=localhost` no SAN on `172.26.26.31`) / FNDN gaps remain tracked without being marked feasible.
2. **Live Server 1 XML Import & Post-Reparse Inventory (`OPERATIONALLY_VALIDATED`)**: Owner imported 20 XML files (`XML-20261201T031919Z-60C53C`, `2026-12-01T03:19:19Z`) totaling `3,862` rules (`3,859` `AUTHORITATIVE_XML` + `3` missing custom rules: `No_logs_from_a_device_testing`, `Permitted_Traffic_from_MISP_Malware_IP_List_3_27_2026`, `Prisma_SASE_Suspicious_File_Threat_Detection_` affecting `10` non-pilot incidents) with `5` distinct-rule `eventType` collisions skipped (`11` elements in `Rule (11/15/20).xml`). Admin `POST /api/rules/reparse` (`EVALUATOR_VERSION=3.5.0`) updated `64` rules (`3,263` `EXECUTABLE`, `510` `DEPENDENCY_REQUIRED`, `57` `PARTIALLY_SUPPORTED`, `29` `UNSUPPORTED`, `3` `METADATA_ONLY`; `PH_RULE_ANOMALY_DECREASING_EPS` corrected to `UNSUPPORTED`). `/api/ais32/overview` (`classify_rule_support()`) reports `3,261` `COMPLETE_AND_EXECUTABLE` (`3,263 - 3 ScheduledSQL_Spike_* + 1 Prisma_SASE`). Across `13,347` incidents: `100%` identity mapped, `99.93%` (`13,337`) authoritative XML, `0.10%` (`14`) executable & dep-complete, `99.15%` (`13,233`) dependency-blocked, and **`0/13,347` (`0%`) historically effective-version verified (`verified_effective_timestamp=null`)**.
3. **Historical Rule Integrity & Human/Dependency Gates Open (`PILOT_NO_GO`, Gate `K03` = `FAIL`)**: `215/215` input dependencies remain `UNRESOLVED` (just `8` pilot dependencies unlock `13,059/13,347` [`97.84%`] incidents and `40/40` pilot items), `0/4` pilot contracts approved (`K05`), `0` approved org context records (`K06`), `0/40` blind `GT-3` certified (`K07`/`K08`), thresholds unapproved (`K13`), and frozen `AIS_3_3_PILOT_COHORT` rule checksums match `0/40` (`K03` = `FAIL` because cohort froze `2026-11-30T04:46Z` on pre-XML stubs prior to `2026-12-01T03:19Z` XML import).
4. **Workstation Boundaries & Ground Truth Scale**: Direct remote shell is blocked by UPLA Gate 2 in `FULL_WORKFLOW`; `LOCKED_TEST` (`29/29`), `AIS_2_6E_FROZEN_20` (`20`), `AIS_3_0_INDEPENDENT_HOLDOUT_100` (`100 GT-2`), and `AIS_3_3_PILOT_COHORT` (`40`, `membership_sha256=301a7623...`, `0` prior exposure) remain frozen; `AIS_3_3_PILOT_COHORT` awaits `GT-3` before pilot execution or scale `N>=240`.
5. **Infra & Catalog Gaps**: GPU telemetry (`VAI-5`), Server 1↔2 TLS (`VAI-4`), off-host `pg_dump` (`VAI-6`), `/opt/ai-verdict` paths in UPLA `protectedFiles`, and repo-wide ESLint/toolchain debt (`VAI-3`, `VAI-19`) remain deferred to `AIS 4.0`.

---

## 16. Future Architecture Roadmap

*(Classification: `PROPOSED` / `FUTURE` — NOT implemented)*
1. **FSI 0.1c Native Remote Rule API Discovery (`DEFERRED / SUPERSEDED_BY_XML_ADR` — NOT verified)**: If an authorized CA-signed Supervisor cert + read-only OAuth2 credential + FNDN `2627-fortisiem` schema are supplied in a future phase, `FORTISIEM_REMOTE_RULE_FETCH_ENABLED` could optionally supplement XML acquisition; XML GUI export remains the authoritative source.
2. **AIS 3.6 Owner Operational Gate Completion (`VAI-39`..`VAI-43`)**: Complete 8 pilot dependencies (`K04`), approve 4 pilot rule contracts (`K05`), onboard verified org context (`K06`), onboard 2 independent human reviewers (`GDC_NOC`, `Demo-SOC`) and finish 40/40 blind `GT-3` (`K07`–`K08`), reconcile/approve thresholds (`K13`), supply `K03` historical proof or approve Current-Authoritative-Rule Candidate Evaluation Protocol, and authorize the 40-incident protected pilot (`K20`).
3. **AIS 4.0 Production Architecture, Security Hardening, AAA, Performance & UI Simplification (`VAI-4`..`VAI-7`, `VAI-19`..`VAI-21`, `VAI-25` — `FUTURE` / Parallel Engineering Ready)**:
   - **Engineering Readiness Boundaries Defined in AIS 3.6a**: Authentication & JWT refresh rotation (`VAI-7`), RBAC & tenant isolation boundaries, AAA audit completeness, API security & duplicate health/metrics route cleanup (`VAI-20`), PostgreSQL pooling & off-host `pg_dump -Fc`/WAL backups (`VAI-6`), Redis TLS/HA, encryption in transit (Server 1↔2 mTLS/VPC `VAI-4` & FortiSIEM strict CA SAN TLS), encryption at rest, secret management, Celery Beat / `ai-verdict-scheduler.service` alignment (`VAI-21`), physical GPU NVML/DCGM telemetry (`VAI-5`), dead-code cleanup (`VAI-17`), and frontend ESLint/UI simplification (`VAI-19`, `VAI-26`).
   - **Strict Acceptance Separation**: AIS 4.0 engineering development may proceed in parallel after AIS 3.6a engineering acceptance (`E01`–`E20`), while **final intelligence acceptance and production release remain blocked** until authoritative FortiSIEM dependencies (`K04`), historical validity (`K03`), pilot contracts (`K05`), org context (`K06`), blind `GT-3` (`K07`/`K08`), thresholds (`K13`), and owner pilot authorization (`K20`) are completed.

```mermaid
flowchart LR
    subgraph VERIFIED[Implemented & Operationally Verified]
        ING[FortiSIEM Incident & Event Poll] --> XML[21-XML Import & Reparse 3.5.0]
        XML --> DET[Deterministic AST & 3VL Engine]
        DET --> PKG[VerifiedIntelligencePackage + Prompts]
        PKG --> LLM[Server 2 Qwen3-14B-AWQ ONLINE]
        LLM --> GOV[Mode C Governance + Pub Guard]
    end
    subgraph BLOCKED[Owner-Dependent / Blocked Gates]
        HIS[K03 Historical Rule Version Proof 0/40] -.-> DET
        DEP[K04 8 Pilot Group@ Deps 0/8] -.-> DET
        CON[K05 4 Pilot Contracts 0/4] -.-> PKG
        ORG[K06 Org Context GDC_NOC & Demo-SOC 0] -.-> PKG
        GT3[K07/K08 40x2 Blind GT-3 + K13 Thresholds] -.-> GOV
    end
    subgraph FUTURE[Deferred AIS 4.0]
        SEC4[VAI-4 TLS / VAI-5 GPU Telemetry / VAI-6/7]
    end
```

---

## 17. Architecture Revision History

| Revision | Date | Affected Components | Summary of Architectural Decisions & Status |
|---|---|---|---|
| **Phases 0–4** | 2026-11-18 | FastAPI/Next.js, PG, Redis, Celery, Auth | Two-server native architecture (`VAI-1`) [`IMPLEMENTED_AND_VERIFIED`]. |
| **AIS 3.0–3.1** | 2026-11-24–26 | `ais31_*`, `blind_review_guard.py`, `token_budget_*` | Holdout isolation, raw leakage guard, `/tokenize` parity [`IMPLEMENTED_AND_VERIFIED`]. |
| **AIS 3.2** | 2026-11-28 | `rule_intelligence_*`, `organizational_context_*`, `modular_verdict_*` | 11 archetypes, dynamic contracts, org context [`IMPLEMENTED_AND_VERIFIED`]. |
| **Sentinel T2b** | 2026-11-28 | `sentinel_token_budget.py`, `chat.py`, Mig `019` | Context budgeting, stream integrity, chat persistence (`VAI-16`) [`IMPLEMENTED_AND_VERIFIED`]. |
| **AIS 3.2a** | 2026-11-29 | `deterministic_*`, `intelligence_package_*`, `verdict_governance_*`, Mig `020` | Exact ns math, 3VL AST, SHA-256 package, `ACCEPT`/`REPAIR`/`REPLACE`/`HOLD` [`IMPLEMENTED_AND_VERIFIED`]. |
| **AIS 3.2b** | 2026-11-29 | `ais32_benchmark_service.py`, `verdict_pipeline.py` | Deployed `0c81b12`; live `AIS32B-LIVE-CLEAN-20261129` (`VAI-28`, `VAI-29`) [`IMPLEMENTED_AND_VERIFIED`]. |
| **AIS 3.3** | 2026-11-29 | `verdict_pipeline.py`, `universal_prompt_*`, `fortisiem_service.py` | Deployed `a0a0984`: UPE parity, XML parser, `AIS_3_3_PILOT_COHORT` [`IMPLEMENTED_AND_VERIFIED`]. |
| **AIS 3.3a** | 2026-11-29 | `fortisiem_service.py`, `rule_intelligence_*`, `Ais32IntelligencePanel.tsx` | XXE guard, drift invalidation, `/overview` gate (`VAI-31`) [`IMPLEMENTED_AND_VERIFIED`]. |
| **AIS 3.4 C1** | 2026-11-30 | `deterministic_evidence_*`, `universal_prompt_*`, `ais32_*`, `historical_eligibility_*` | Deployed `9a2856b3`: fixed `106` bloat (`5,874`), failure acctg, GT provenance (`VAI-33`) [`IMPLEMENTED_AND_VERIFIED`]. |
| **AIS 3.4 C2** | 2026-11-30 | `verdict_governance_engine.py`, `verdict_pipeline.py`, `ais32_*`, `universal_prompt_*`, `llm_config_service.py`, `openai_compatible.py`, `Ais32IntelligencePanel.tsx` | Deployed `1080e2d3` (`upla-20261130-075724-439a51`): `HOLD` on truncated/overflow/dropped, shared `7424/768` allocator, concise Mode B contract (`0/6` truncations live in `AIS34-DEV-CYCLE2-FINAL-20261130T1150Z`) [`IMPLEMENTED_AND_VERIFIED`]. |
| **FSI 0.1** | 2026-11-30 | `fortisiem_service.py` (audited), Docs & Backlog `VAI-34` (`FSI_0_1/`) | Feasibility & discovery phase (`NO ARCHITECTURAL CODE CHANGE`, `278643d1`): audited connector, empty Swagger stub, OAuth2/CMDB/7.6.0 APIs, designed `PROPOSED` Registry & Connector (`DISCOVERY_BLOCKED`). |
| **FSI 0.1b** | 2026-11-30 | `fortisiem_service.py`, `ingestion_service.py`, `rules.py`, `fortisiem.py` (audited), `VAI-35` (`FSI_0_1b/`) | Existing fetcher audit + live `172.26.26.31` TLS/parity check (`NO ARCHITECTURAL CODE CHANGE`): confirmed `1080e2d3` == `HEAD` in `/opt/wysesoc-ai`, identified `fetch_rule_from_siem()` 8 unverified probes & `_auto_create_rule_from_incident()` `incidentDetail` bug (`LIVE_DISCOVERY_BLOCKED`). |
| **FSI 1.0** | 2026-11-30 | `fortisiem_xml_importer.py`, `rule_mapping_service.py`, `rule_versioning.py`, `deterministic_rule_engine.py`, `fortisiem_service.py`, `ingestion_service.py`, `intelligence_package_builder.py`, `universal_prompt_engine.py`, `verdict_pipeline.py`, `ais32_benchmark_service.py`, `rules.py`, `detection-intelligence/page.tsx`, Mig `021`/`022` | **ADR Adopted (Authoritative FortiSIEM XML Acquisition; FSI 0.1c Deferred/Superseded)**: Deployed `ee7c185` + `d510ab4` (`FSI 1.1` multi-file upload) [`IMPLEMENTED_AND_VERIFIED`]. |
| **AIS 3.5** | 2026-12-01 | `deterministic_rule_engine.py`, `verdict_governance_engine.py`, `verdict_pipeline.py`, `ais32_benchmark_service.py`, `Ais32IntelligencePanel.tsx`, `VAI-37` | Deployed `e06ef07a` (`upla-20261201-045045-fabc27`): `EVALUATOR_VERSION=3.5.0`, `GOVERNANCE_POLICY_VERSION=3.5.0`, 21-XML parser hardening, semantic governance hardening, snapshot separation, 4-step Studio readiness UI [`IMPLEMENTED_AND_VERIFIED`]. |
| **AIS 3.6** | 2026-12-01 | `rules.py`, `schemas/rule.py`, `ais32_benchmark_service.py`, `verdict_semantics_engine.py`, `detection-intelligence/page.tsx`, `lib/api.ts`, `VAI-38`..`VAI-43` | Deployed `8a82eef4` / `1d09734e` / `32bdd14c` / `7bd5c582` (`upla-20261201-060857-77aa4b`..`091234-65fb82`): `POST /api/rules/reparse` (`3,263` exec / `599` attention / `14` exec incidents), live `AIS36-DEV-20261201073348Z` 6/6 GPU regression (`4 HOLD + 2 ANALYST_REVIEW`), Gate `K03` reassessed `FAIL`, Supervisor Read-Only Dependency Extraction audited `BLOCKED` (`0/8` retrieved; 3 Verdictum CIDR/nested/tenant evaluation code gaps documented in `AIS_3_6_SUPERVISOR_DEPENDENCY_EXTRACTION/`) [`IMPLEMENTED_AND_VERIFIED`; `PILOT_NO_GO` pending owner gates]. |
| **AIS 3.6a** | 2026-12-01 | `deterministic_rule_engine.py`, `dependency_resolution_service.py`, `intelligence_package_builder.py`, `deterministic_cache.py`, `verdict_pipeline.py`, `fortisiem_xml_importer.py`, `rules.py`, `ais32_intelligence.py`, `ais32_benchmark_service.py`, `rule_versioning.py`, Mig `023`, `VAI-44`, `VAI-45` | Supervisor-independent deterministic closeout (`EVALUATOR_VERSION=3.6.0`): fixed typed IPv4/IPv6/CIDR/IP-range `IN`/`NOT_IN`, bounded nested `Group@` expansion (cycles/depth/member limits), tenant-aware `incident.customer` dependency resolution + policy precedence, `tenant_scope`+`dependency_snapshot_hash` cache isolation, offline validation (`POST /api/rules/dependencies/validate-offline`), `rule_dependencies` governance/provenance Mig `023`, synthetic fixture isolation, 8 dependency contracts/templates, and AIS 4.0 engineering baseline freeze [`IMPLEMENTED_AND_VERIFIED`; deployed `56b31225` via `upla-20261201-125350-dd26d2`; `0/8` authoritative deps & `PILOT_NO_GO` preserved]. |
| **AIS 4.0** | 2026-12-01 | `security.py`, `token_revocation_service.py`, `tenant_scope.py`, `cache_service.py`, `auth.py`, `deps.py`, `users.py`, `audit.py`, `dashboard_service.py`, `investigations.py`, `investigation_service.py`, `ais32_intelligence.py`, `rule_intelligence_engine.py`, `rules.py`, `learning.py`, `tokens.py`, `telemetry.py`, `evaluations.py`, `dry_run.py`, `pilot.py`, `verdict_intelligence.py`, `imports.py`, `health.py`, `main.py`, `celery_app.py`, `tasks.py`, `backup_db.sh`, Mig `024`, `Sidebar.tsx`, `Header.tsx`, `page.tsx`, `soc-chatbot/page.tsx`, `AppContext.tsx`, `api.ts`, `VAI-7`, `VAI-17`, `VAI-20`, `VAI-21`, `VAI-46`..`VAI-49` | Consolidated enterprise production architecture preserving all AIS 3.x intelligence safeguards: JWT `jti`/`iss`/`aud` + Redis/DB revocation + sliding refresh rotation (`VAI-7`) + brute-force lockout; centralized RBAC & cross-tenant isolation across all tenant-bearing APIs; security response headers + `X-Request-ID` + structured error envelopes; duplicate `/api/api/*` removal (`VAI-20`) & Celery Beat `maintenance` schedule (`VAI-21`); Mig `024` composite indexes & `revoked_tokens`; bulk contract prefetch (eliminating 7,724 N+1 queries -> 2) & tenant-isolated Redis caches; `pg_dump -Fc` + SHA-256 backup script update; removal of 13 shadowed wrapper pages & 7 unused UI assets (`VAI-17`), cookie-only browser session client (`localStorage` JWT removed), role-gated SOC UI clarity, and Sentinel smart scroll [`IMPLEMENTED_AND_VERIFIED` locally; companion `VERDICTUM_AI_ENTERPRISE_PRODUCTION_ARCHITECTURE.md`; `EMPIRICAL INTELLIGENCE: BLOCKED` pending `VAI-45`/`K03`–`K08`]. |
| **AIS 4.0a** | 2026-12-01 | `config.py`, `token_revocation_service.py`, `distributed_lock.py`, `auth.py`, `incidents.py`, `chat.py`, `rule_learning.py`, `prompts.py`, `ground_truth.py`, `investigations.py`, `system_monitor.py`, `ais_evaluation_service.py`, `empirical_benchmark_harness.py`, `AdminRouteGuard.tsx`, `AppContext.tsx`, `Sidebar.tsx`, `page.tsx`, `governance-access/page.tsx`, `admin-guide/page.tsx`, `verify_restore_db.sh`, `docs/` consolidation | Targeted security, regression, DR, UI/UX, and `/docs` consolidation closeout (`NO INTELLIGENCE ENGINE CHANGE`): atomic concurrent refresh rotation lock + savepoint, cross-tenant hardening on `incidents.py`/`chat.py`/`rule_learning.py`/`prompts.py`, SAST & secret remediations, duplicate `ground_truth.py` route cleanup & missing `settings` imports, hydration mismatch `#418` fix (`AppContext.tsx`), direct-URL `<AdminRouteGuard>` across 5 admin pages, UI `architecture-docs` viewer (`doc-9`/`doc-10`), `verify_restore_db.sh` + isolated restore drill, 33-suite (`189/189`) backend & `24/24` authenticated browser E2E pass, and full `/docs/` consolidation [`IMPLEMENTED_AND_VERIFIED` locally]. |
| **FSD 1.1** | 2026-12-04 | `dependency_resolution_service.py`, `deterministic_rule_engine.py`, `rules.py`, `fortisiem_service.py`, `ais32_intelligence.py` | Deployed `56dce50f` + `dc3d4203`: `VERIFIED_EMPTY`, `COUNTRY_GROUP`, typed `app_packages`/`host_ips`, `100_000` group expansion cap, `20/20` DEV20 deps resolved [`IMPLEMENTED_AND_VERIFIED`]. |
| **AIS 4.1 C4a–C4b** | 2026-12-04 | `organizational_context_service.py`, `ground_truth_certification_service.py`, `universal_prompt_engine.py`, `model_claim_extractor.py`, `modular_verdict_validator.py` | Deployed `42ec4c6a`: `0/27` pending org proposals, blind GT-3 cohort package, Stage C (`100%`) -> Stage D (`85.71%`) eval recorded [`IMPLEMENTED_AND_VERIFIED`]. |
| **VIM 1.0** | 2026-12-03 | `deployment/monitoring/*`, `config.py`, `prometheus_client.py`, `system_monitor_service.py`, `api/system_monitor.py`, `ServerInfrastructureMonitor.tsx`, `lib/api.ts`, `docs/VIM_1_0/` | Independent dual-server infrastructure monitoring phase (`NO INTELLIGENCE ENGINE CHANGE`; `vllm-server.service` untouched): Server 2 native `nvidia-smi` Prometheus textfile collector (`verdictum_gpu_*`), Node Exporter mTLS (`:9100`) & vLLM `/metrics` mTLS proxy (`:9101`), Server 1 localhost Node Exporter + Central Prometheus (`127.0.0.1:9090`, 30d retention), SSRF-allowlisted `PrometheusClient`, freshness-gated coalescing (`LIVE`/`STALE`/`UNAVAILABLE`/`OFFLINE`/`ERROR`), RBAC `/api/system/servers/sources`, and Agent Mission Control 5s UI + gap-aware historical charts [`IMPLEMENTED_AND_TESTED_LOCALLY`; live remote deployment pending Gate 1/2 & Server 2 provisioning]. |
| **AIS 4.1 C4c** | 2026-12-07 | `deterministic_rule_engine.py`, `fortisiem_service.py`, `fortisiem_xml_importer.py`, `api/rules.py`, `api/audit.py`, `api/ais32_intelligence.py`, `verdict_governance_engine.py`, `model_claim_extractor.py`, `universal_prompt_engine.py`, `modular_verdict_validator.py`, `ground_truth_certification_service.py`, `organizational_context_service.py`, `GroundTruthCertificationPanel.tsx`, `Ais32IntelligencePanel.tsx`, `agent-intelligence-studio/page.tsx` (`VAI-58`) | Deployed `2a1706a4` + `fe04af06` (`upla-20261207-063011-bbb724`): statistical & cross-subpattern execution, `eventQuery` backfill fix, `"dropped"` rate fix, centralized **Organizational Intelligence** tab, reusable `AIS41-C4C-CANDIDATE` prompt/validator calibration, and post-checkpoint live Server 2 DEV20/Retest-9/Repeatability-5x3 execution (`100.0%` Validated Selective Accuracy [`4/4` provisional vs GT-2], `22.22%` binary coverage, `100%` JSON & repeatability, `0` overflows; Mode C fail-closed `0%` & GT-3 deferred for final acceptance) (`NO ARCHITECTURAL CHANGE — VERIFIED`). |
| **AIS 4.1 C4d–C4f** | 2026-12-08 | `evidence_sufficiency_engine.py`, `universal_prompt_engine.py`, `modular_verdict_validator.py`, `verdict_semantics_engine.py`, `verdict_governance_engine.py`, `model_claim_extractor.py`, `intelligence_package_builder.py`, `verdict_pipeline.py`, `ground_truth_certification_service.py`, `ais32_benchmark_service.py`, `ais32_intelligence.py` (`VAI-59`) | Completed Cycle 4d–4e.1 blind GT-3 adjudication (`20/20` `GT3_CERTIFIED`, `0` conflicts: `18` FP, `2` TP) and Cycle 4f generalized fixes (`AIS41-C4F-CANDIDATE`): removed uncertified `external-resource` auto-tampering override (`11990`), fixed `NARR-BLOCKED-FALLACY` false positive on `"No threat intel matches"` and hyphenated event ID checks, added numeric+unit claim comparison (`"0 bytes"` == `"0"`), and wired live operational rule-version/dependency parity into `verdict_pipeline.py` (`NO ARCHITECTURAL CHANGE — VERIFIED`). |
| **AIS 4.1 C4f.1** | 2026-12-09 | `ais32_benchmark_service.py`, `ais31_benchmark_service.py`, `ais32_intelligence.py`, `ground_truth.py`, `AcceptanceThresholdsModal.tsx`, `Ais32IntelligencePanel.tsx`, `agent-intelligence-studio/page.tsx`, `lib/api.ts` (`VAI-60`) | Enabled `Agent Intelligence Studio -> More Actions -> Acceptance Thresholds` modal exposing the 12 exact preregistered Cycle 5 thresholds, frozen `AIS41-C4F-CANDIDATE`/`Qwen3-14B-AWQ` `configuration_hash`, tenant-isolated DB GT-3 reconciliation for `AIS_3_0_INDEPENDENT_HOLDOUT_100`, Administrator/global `SOC_Manager` approval/revocation with persistent `AuditLog` binding, tamper rejection (`extra="forbid"` / RBAC), and Cycle 5 live execution gating across `AIS32`/`AIS31` runners (`NO ARCHITECTURAL CHANGE — VERIFIED`). |
| **AIS 4.2** | 2026-12-09 | `organizational_context_service.py`, `deterministic_evidence_engine.py`, `intelligence_package.py`, `intelligence_package_builder.py`, `evidence_sufficiency_engine.py`, `universal_prompt_engine.py`, `model_claim_extractor.py`, `modular_verdict_validator.py`, `verdict_trustworthiness_engine.py`, `calibration_evaluation_service.py`, `verdict_semantics_engine.py`, `ais32_benchmark_service.py`, `ais32_intelligence.py`, `Ais32IntelligencePanel.tsx` (`VAI-62`) | Generalized Verdict Intelligence recovery (`AIS42-CANDIDATE`, `AIS42_GENERALIZED_v4.2-generalized`): B1/B2/B3 dataset governance & fresh holdout builder, 13-type org context with strict scope/schedule/revocation/checklist, 7-stage deterministic analytical separation & bogon/firewall/log-stoppage semantics, ablation modes A–E, validator precision fixes (negated TI, same-event TI, bogon FP, narrative guard), evidence-based `EvidenceConfidenceCalibrator` + `evaluate_calibration_suite()`, and Studio calibration/validator metrics [`IMPLEMENTED_AND_TESTED_LOCALLY`; live Server 1/2 benchmarks & blind GT-3 pending]. |
| **AIS 4.2b** | 2026-12-11 | `organizational_context_service.py`, `rule_intelligence_engine.py`, `deterministic_evidence_engine.py`, `fortisiem_service.py`, `universal_prompt_engine.py`, `modular_verdict_validator.py`, `calibration_evaluation_service.py`, `ais32_benchmark_service.py` (`VAI-64`) | Deployed `f7620078dc9902c13f973044ffd953ddd4c00790`: tenant isolation quarantine, 16-point contract verification (`21` `HUMAN_APPROVAL_PENDING`), 5-state completeness taxonomy, browsing/bogon/EPS validator precision, OOF empirical calibration (`5.5%` ECE), H100 `82.93%` selective acc / `36.17%` yield (`NO ARCHITECTURAL CHANGE — VERIFIED`). |
| **AIS 4.2c** | 2026-12-11 | `schemas/four_agent.py`, `models/four_agent.py`, Mig `025`, `services/agents/*` (`agent_understand.py`, `agent_investigate.py`, `agent_verify.py`, `dynamic_prompt_engine.py`, `agent_analyze.py`, `orchestrator.py`), `ingestion_service.py`, `fortisiem_service.py`, `verdict_pipeline.py`, `modular_verdict_validator.py`, `verdict_governance_engine.py`, `ais32_benchmark_service.py`, `api/ais32_intelligence.py`, `FourAgentTimelinePanel.tsx` (`VAI-65`) | **Intentional Architecture Consolidation (`Understand → Investigate → Verify → Analyze → Govern → Publish`)**: Consolidated existing services into modular Four-Agent Orchestrator with explicit I/O contracts, immediate post-ingestion evidence preservation (`EvidencePreservationSnapshot`), 6-state historical availability taxonomy, 11-dimension deterministic Agent 3 verification + bounded reinvestigation loop, `DynamicPromptEngine` (`v4.2c-four-agent`) with rule-level instruction caching, `ValidatorTransitionTracker`, generalized Phase J fixes, and Agent Intelligence Studio timeline [`IMPLEMENTED_AND_VERIFIED`; deployed `41724ccd`]. |
| **AIS 4.2d** | 2026-12-11 | `models/ais32_intelligence.py`, Mig `026`, `rule_contract_intelligence_service.py`, `manual_action_center_service.py`, `rule_intelligence_engine.py`, `organizational_context_service.py`, `agents/dynamic_prompt_engine.py`, `agents/agent_investigate.py`, `modular_verdict_validator.py`, `verdict_governance_engine.py`, `ais32_benchmark_service.py`, `api/ais32_intelligence.py`, `RuleContractManagementPanel.tsx`, `ManualActionCenterPanel.tsx`, `Ais32IntelligencePanel.tsx`, `agent-intelligence-studio/page.tsx` (`VAI-66`) | **Automated Contract Intelligence, Batch Certification & Centralized Manual Action Center (`NO TOPOLOGY CHANGE`)**: Reused existing Four-Agent architecture & PostgreSQL/vLLM topology (`Qwen/Qwen3-14B-AWQ` untouched); added Mig `026` (`ais32_rule_contracts` extensions + `contract_batch_certifications` + `manual_action_items`), 16-point deterministic verification across all imported rules (statistical AST parsing, P0–P3 incident weighting, semantic equivalence grouping, hash-revalidated batch certification), 7-domain tenant-isolated Manual Action Center with `AUTO_RESOLVED`, `EvidencePreservationService.recover_cohort_evidence`, `v4.2d-four-agent` prompt/validator/governance parity & `MODE_C` trace persistence, and paginated Studio contract & action UIs [`IMPLEMENTED_AND_TESTED_LOCALLY`; UPLA Gate 1/2 deploy & live benchmarks pending]. |
| **AIS 4.2e** | 2026-12-12 | `manual_action_center_service.py`, `agents/dynamic_prompt_engine.py`, `universal_prompt_engine.py`, `verdict_semantics_engine.py`, `modular_verdict_validator.py`, `model_claim_extractor.py`, `ais32_benchmark_service.py`, `api/ais32_intelligence.py`, `Ais32IntelligencePanel.tsx` (`VAI-67`) | **Deployed & Live-Benchmarked (`13c2e0c8`, `NO ARCHITECTURAL TOPOLOGY CHANGE`)**: Reconciled cohort authorization buckets separately from `VERIFIED_INVENTORY`, blocked uncertified `MA-CERT` blind resolve, added `v4.2e-four-agent` budget compaction, structured `SCAN_SUMMARY` claim comparison, and `ipsec-tunnel`/`BENIGN_AUTHORIZED` guards; executed DEV20 Mode B/C & H100 Mode C (`85.00%` acc / `42.55%` cov / `36.17%` yield, `FAIL` vs target). |
| **AIS 4.2f** | 2026-12-14 | `reasoning_integrity_engine.py`, `verdict_semantics_engine.py`, `rule_intelligence_engine.py`, `rule_contract_intelligence_service.py`, `modular_verdict_validator.py`, `evidence_sufficiency_engine.py`, `manual_action_center_service.py`, `organizational_context_service.py`, `agents/dynamic_prompt_engine.py`, `universal_prompt_engine.py`, `verdict_governance_engine.py`, `verdict_pipeline.py`, `api/ais32_intelligence.py` (`VAI-68`) | **Deployed & Live-Benchmarked (`b616bceb`, `NO ARCHITECTURAL TOPOLOGY OR DB SCHEMA CHANGE`)**: Fixed Check 1/2 negated phrase inversions, decoupled 5 semantic dimensions (`v4.2f-four-agent` / `AIS42F-CANDIDATE`), fixed POP3/IMAP vs FTP cleartext validation, zero-byte dropped IPS guard, `OPERATIONAL_MONITORING` active-EPS/`NOT_DETECTED`/log-delay guards, WAN-to-WAN `DOMESTIC_INFRA_DENIED_NOISE` restriction, `ipsec-tunnel` byte-variance exemption, `contract_hash` drift invalidation (`6/6` `V2` invalidated cleanly), `ManualActionItem.dedup_key` 128-char bounding, and `DENIED`/`CLEARTEXT` discovery; executed DEV20 Mode C (`100.0%` acc / `65.0%` yield vs Mode B `100.0%` / `45.0%`) and H100 Mode C (`90.62%` selective acc `PASS`, `34.04%` coverage / `30.85%` yield `FAIL`; AIS 4.3 `BLOCKED`). |
| **AIS 4.2g** | 2026-12-14 | `organizational_context_service.py`, `manual_action_center_service.py`, `rule_contract_intelligence_service.py`, `fortisiem_service.py`, `agents/agent_investigate.py`, `evidence_normalization_service.py`, `evidence_sufficiency_engine.py`, `modular_verdict_validator.py`, `universal_prompt_engine.py`, `ais32_benchmark_service.py`, `api/ais32_intelligence.py`, `Ais32IntelligencePanel.tsx`, `frontend/src/lib/api.ts` (`VAI-70`) | **Deployed & Live-Benchmarked (`f1fc8ba0`, `NO ARCHITECTURAL TOPOLOGY OR DB SCHEMA CHANGE`)**: Added 4-tier epistemic classification & Review Queue + single-tenant evidence-backed Batch Approval UI/API (`87` queue items: `63` `SECURITY_POLICY` + `24` gaps); reconciled `1,517` manual actions (`59` newly auto-resolved -> `1,453 OPEN`, `24 -> 13` genuine open `MA-ORG`, `6` stale certified P0 `MA-CERT` + `29` `PH_DYNLIST_*` resolved, exact coverage counts); added bounded SIEM recovery subclassification (`62` H100 recovered / `38` HTTP `403` `PERMISSION_DENIED`); fixed `_event_level_event_types` IPsec filter (`#14270`/`#6826`/`#6834` -> `FALSE_POSITIVE`) and external timeout scan guard (`#5590`); froze `AIS_4_2_INDEPENDENT_HOLDOUT` (`150` unseen incidents) and reclassified H100 (`REGRESSION_COHORT`: `94.12%` selective acc `PASS`, `36.17%` cov / `34.04%` yield `FAIL`; AIS 4.3 `BLOCKED`). |
| **Phase 4** | 2026-12-16 | `schemas/four_agent.py`, `verdict_semantics_engine.py`, `agents/agent_understand.py`, `agents/agent_investigate.py`, `evidence_sufficiency_engine.py`, `agents/agent_verify.py`, `modular_verdict_validator.py`, `verdict_pipeline.py`, `universal_prompt_engine.py`, `agents/dynamic_prompt_engine.py`, `ais32_benchmark_service.py`, `verdict_governance_engine.py`, `model_claim_extractor.py`, `manual_action_center_service.py`, `organizational_context_service.py`, `api/ais32_intelligence.py`, `test_phase4_intelligence_optimization.py` (`VAI-76`) | **Four-Agent Intelligence Optimization & Safety Hardening (`NO ARCHITECTURAL TOPOLOGY OR DB SCHEMA CHANGE`)**: Unified `resolve_candidate_profile_flags()` across `AIS42G-`/`AIS42H-`/`PHASE4-`/`AIS43-` (including benchmark & governance), fixed `_collect_clauses_from_ast()` `BoolNode` extraction & cleartext mandatory fields in Agent 1, added 7-state diagnostics + SIEM cooldown + retention short-circuit + non-GT baselines in Agent 2, fixed high-fanout CDN web/DNS (`>25` dst IPs) false rejection & `webCategory` & cleartext/bogon/tunnel/web-filter sufficiency + `security.action` deny<->blocked claim grounding, tuned `UniversalPromptEngine`/`DynamicPromptEngine` (neutral objective header, 1 representative event preserved, Section 2 telemetry summaries, compact Section 10 & `-43.7%` controlled token footprint), and added Task 7 safety hardening (`preserve_reopen_audit_history()`, idempotent `UNKNOWN_REQUEST_EVIDENCE`, HMAC-signed Safe Recovery `AuditLog`) [`30/30` tests pass; Task 6 live DEV20 re-run pending UPLA Gate 1/2]. |

---

## 18. Architecture Acceptance Status

| Component | Classification | Evidence & Notes |
|---|---|---|
| Deterministic Engine Corrections (CIDR/Range, Nested `Group@`, Tenant Precedence) | `IMPLEMENTED_AND_VERIFIED` | `EVALUATOR_VERSION=3.6.0` + `dependency_resolution_service.py` + Mig `023`; 132 backend tests across 21 suites (`test_ais_3_6a_defect_reproduction.py`, `test_ais_3_6a_regression_matrix.py`, etc.), 19 frontend suites, and 32 Next.js build routes pass. |
| Independent Gov Hardening & Mode C Fail-Closed Safety | `IMPLEMENTED_AND_VERIFIED` | `GOVERNANCE_POLICY_VERSION=3.5.0`; live `AIS36-DEV-20261201073348Z` verified `0/6` unsafe binary verdicts (`4 HOLD/NOT_ISSUED`, `2 ANALYST_REVIEW`); `0/8` deps still fail closed cleanly. |
| Mode B Schema & Live GPU Budget Parity (`Qwen3-14B-AWQ`) | `IMPLEMENTED_AND_VERIFIED` | `AIS36-DEV-20261201073348Z` `6/6` Mode A & `6/6` Mode B completed (`100%` 1st-try valid, `0` trunc/overflow; Server 2 untouched). |
| FSI 1.0 XML Importer, Reparse (`3.5.0`/`3.6.0`) & Detection UI | `OPERATIONALLY_VALIDATED` | Live Server 1 (`3,263` executable, `599` needs attention); `/api/ais32/overview` `readiness_dimensions` & `classify_rule_support()` unified with tenant-resolved dependencies. |
| Historical Rule Version Provenance (`Gate K03`) | `BLOCKED` (`FAIL`) | `0/40` frozen pilot rule SHA matches (`verified_effective_timestamp=null`); requires historical proof or owner-approved Current-Authoritative-Rule Candidate Evaluation Protocol. |
| Rule Dependencies (`VAI-40`/`VAI-45`), Contracts, Org Context, GT-3 & Thresholds | `BLOCKED` (External Access / Owner Action Req.) | `0/8` pilot deps (`K04`, `BLOCKED_EXTERNAL_ACCESS`), `0/4` contracts (`K05`), `0` org context (`K06`), `0/40` `GT-3` (`K07`/`K08`), thresholds unapproved (`K13`), owner auth (`K20`); Protected Pilot `NO-GO`. |
| Blind Audits, Security, AAA & Multi-Tenant Isolation (AIS 4.0 / 4.0a) | `IMPLEMENTED_AND_VERIFIED` | Enterprise JWT `jti`/lockout/revocation/atomic `/api/auth/refresh`, `tenant_scope.py` cross-tenant guards (including `chat.py`, `incidents.py`, `rule_learning.py`, `prompts.py`), `<AdminRouteGuard>` direct-URL UI protection, hydration fix, `189/189` backend (33 suites), `20/20` frontend suites, `21/21` Next.js build routes, `24/24` authenticated Chrome CDP checks, `pip-audit` (0 vulns), `npm audit` (0 vulns), and isolated restore drill pass. Remaining external infra items (`443` TLS cert on S1, `VAI-4` S2 mTLS, `VAI-5` NVML telemetry, `VAI-6` off-host backup/S1 `pg_restore`, legacy ESLint `VAI-19`) remain cleanly tracked. |

---

## 19. AIS 3.6a Corrected Deterministic Dependency & Intelligence Architecture

### End-to-End Intelligence & Dependency Evaluation Flow

```mermaid
flowchart TD
    ACQ["FortiSIEM Incident and Event Acquisition"] --> XML["Authoritative XML Rule Registry"]
    XML --> HIST["Rule Identity and Historical Version Validation"]
    SUP["FortiSIEM Supervisor 172.26.26.31 (PENDING: BLOCKED_EXTERNAL_ACCESS)"] -.->|Authorized Read-Only Export + Approval Future| DEP_REG
    HIST --> DEP_REG["Tenant-Scoped Dependency Registry (rule_dependencies Mig 023)"]
    DEP_REG --> VAL_SNAP["Dependency Provenance and Snapshot Validation (OfflineDependencyValidator)"]
    VAL_SNAP --> RES["Tenant-Aware Dependency Resolver (GLOBAL / GDC_NOC / Demo-SOC)"]
    RES --> NEST["Bounded Nested Group Resolution (Depth<=10, Members<=10000, Cycle Guard)"]
    NEST --> TYPED["Typed IP, CIDR, IP-Range and String Membership Evaluation"]
    TYPED --> DET["Deterministic Rule Engine (EVALUATOR_VERSION 3.6.0, 3VL)"]
    ORG["Organizational Knowledge (Verified & Approved)"] --> PKG
    DET --> PKG["Verified Intelligence Package (SHA-256 + Tenant/Snapshot Cache Key)"]
    PKG --> LLM["Server 2 - Qwen/Qwen3-14B-AWQ (ONLINE, Unchanged)"]
    LLM --> SOV["Structured Output Validation"]
    SOV --> GOV["Independent Verdict Governance (GOVERNANCE_POLICY_VERSION 3.5.0)"]
    GOV --> OUT["TP / FP / Analyst Review / Not Issued"]
    OUT --> HCERT["Independent Human Certification (Blind GT-3 Pending 0/40)"]
    HCERT --> ACC["Protected Intelligence Acceptance (Blocked NO-GO Until K03-K08, K13, K20)"]
```

### Summary of AIS 3.6a Resolved Engineering Gaps & Remaining Operational Blockers

1. **Resolved in AIS 3.6a (`deterministic_rule_engine.py`, `dependency_resolution_service.py`, `intelligence_package_builder.py`, `deterministic_cache.py`, `verdict_pipeline.py`, `rules.py`, `ais32_intelligence.py`, `ais32_benchmark_service.py`, Mig `023`):**
   - Typed IPv4/IPv6, strict CIDR, inclusive IP-range, and 3VL evaluation (`IN`/`NOT_IN` + `EQUALS`/`RANGE` IP hardening) without altering exact string matching for `eventType`/app/device identifiers.
   - Bounded recursive nested `Group@` expansion with cycle detection, depth/member limits, diamond DAG handling, and unsupported expression guards.
   - Deterministic `incident.customer` tenant dependency selection (`GLOBAL`, `GDC_NOC`, `Demo-SOC`), explicit `scope_resolution_policy` precedence, fail-closed ambiguity when inheritance is unspecified, tenant-scoped `get_rule_detail` filtering, `tenant_scope` + `dependency_snapshot_hash` cache isolation, and strict `SYNTHETIC_TEST_ONLY` rejection.
   - Offline dependency validation (`POST /api/rules/dependencies/validate-offline`), `stage_only=true` validation without resolution, and readiness parity (`classify_rule_support` + `readiness_dimensions`).
2. **Remaining External / Operational Blockers (Supervisor-Dependent & Owner-Dependent):**
   - Authoritative extraction of the 8 `PH_SYS_*` dependencies remains `BLOCKED_EXTERNAL_ACCESS` (`0/8` retrieved, `VAI-40`/`VAI-45`).
   - Source-specific FortiSIEM multi-tenant inheritance semantics (`GLOBAL` vs tenant override/union) and exact group member formats remain subject to authoritative Supervisor validation upon extraction (`FORTISIEM_FUTURE_IMPORT_RUNBOOK.md`).
   - AIS 4.0 engineering development may proceed in parallel against the frozen AIS 3.6a intelligence baseline (`AIS_3_6a_FINAL/15_INTELLIGENCE_BASELINE_FREEZE.md`), while protected intelligence acceptance and production release remain gated on `K03`–`K08`, `K13`, and `K20`.
