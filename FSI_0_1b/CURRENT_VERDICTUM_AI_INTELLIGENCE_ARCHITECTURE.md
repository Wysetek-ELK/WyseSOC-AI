# Current Verdictum AI Intelligence Architecture

- **Category:** Architecture & Design
- **Document Type:** Living Architecture Document
- **Project:** Verdictum AI (`SOC-AI-Agent`)
- **Organization:** Wysetek Systems Technologists Pvt. Ltd.
- **Revision:** AIS 3.4 Cycle 2 + FSI 0.1b Closeout
- **Priority:** High
- **Owner Role:** Architecture / Engineering
- **Status:** Maintained (AIS 3.4 Cycle 2 App Deployed at `1080e2d3` in `/opt/wysesoc-ai` via `upla-20261130-075724-439a51`; FSI 0.1b Existing Connector Audit & Live Feasibility Audited — `LIVE_DISCOVERY_BLOCKED` on `172.26.26.31` Self-Signed `CN=localhost` TLS, S1 Remote Access/Auth, and FNDN; AIS 3.3a Human Gates Open)
- **Authoritative Source Path:** `docs/architecture/CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md`
- **Last Verified:** 2026-11-30T19:35:00+05:30

> **Status Classification Legend:** `IMPLEMENTED_AND_VERIFIED` | `IMPLEMENTED_NOT_VERIFIED` | `PARTIALLY_IMPLEMENTED` | `PROPOSED` | `FUTURE` | `BLOCKED`

---

## 1. Executive Architecture Overview

Verdictum AI is an evidence-grounded, independently governed Security Operations Center (SOC) alert triage and detection-engineering platform designed for FortiSIEM incident workflows. Its primary architectural goal is separating deterministic evidence measurement, three-valued SIEM correlation execution, local LLM security reasoning, and independent application-level verdict publication governance so that no model hallucination, stale cache, or missing telemetry can silently issue an unsafe True Positive (TP) or False Positive (FP) verdict.

The platform operates across a two-server native Linux topology:
1. **Verdictum Core (`verdictum-core-01`, `172.26.41.240`)**: Hosts the Next.js 16.4.5 frontend, FastAPI backend, PostgreSQL database (54 SQLAlchemy models at Alembic head `020_ais32a_hybrid_governance`), Redis broker/cache, Celery workers, FortiSIEM scheduler, Deterministic Evidence & Rule Engines, `VerifiedIntelligencePackage` builder, `UniversalPromptEngine`, and `VerdictGovernanceEngine`.
2. **Verdictum Cortex (`verdictum-cortex-01`, `13.204.214.64:8000/v1`)**: Hosts the local `Qwen/Qwen3-14B-AWQ` model served via an OpenAI-compatible vLLM endpoint with an effective `max_model_len=8192`, firewalled strictly to accept ingress from Server 1.

---

## 2. Current Intelligence Architecture

The AIS 3.2a/3.2b hybrid intelligence architecture executes deterministic evidence processing and correlation *before* LLM inference, and applies independent verdict governance *after* LLM inference:

```mermaid
flowchart TD
    A[FortiSIEM Incident] --> B[Incident Evidence Collection]
    B --> C[Original Raw Events]
    B --> D[Original Correlation Rule]
    B --> E[Verified Organizational Context]

    C --> F[Deterministic Evidence Engine]
    D --> G[Correlation Execution Engine]
    F --> G

    F --> H[Verified Intelligence Package]
    G --> H
    E --> H

    H --> I[Universal Prompt Engine]
    I --> J[Verdictum Cortex - Qwen3 14B AWQ]

    J --> K[Proposed LLM Assessment]
    K --> L[Independent Verdict Governance]
    H --> L

    L --> M[ACCEPT]
    L --> N[REPAIR]
    L --> O[REPLACE]
    L --> P[HOLD]

    M --> Q[Governed Outcome]
    N --> Q
    O --> Q
    P --> Q

    Q --> R[True Positive]
    Q --> S[False Positive]
    Q --> T[Analyst Review]
    Q --> U[Not Issued]

    Q --> V[Verdict Persistence and Audit Trail]
    V --> W[Verdictum AI Incident Interface]
    V --> X[Independent Evaluation]

    Y[Human Certified Ground Truth] --> X
```

### Verified Implementation Alignment & AIS 3.3 Production-Benchmark Unification
- **Shared Production Path (`verdict_pipeline.py`)**: Live triage (`AIVerdictService`), Celery workers (`tasks.py`), FortiSIEM scheduler (`fortisiem_scheduler.py`), Dry-Run (`DryRunService`), and Policy Simulation (`PolicySimulationService`) all invoke `run_shared_verdict_pipeline()`, which builds `VerifiedIntelligencePackage`, checks `DeterministicCacheService`, invokes `Qwen/Qwen3-14B-AWQ`, and applies `VerdictGovernanceEngine.govern()`.
- **Unified Prompt Construction & Validation Parity (AIS 3.3)**:
  - **Production Live Triage (`verdict_pipeline.py`) & Benchmark Mode B (`ais32_benchmark_service.py`)** both construct hybrid prompts via `UniversalPromptEngine.compose_prompt(mode="MODE_B", ...)` (`AIS32A_HYBRID_v3.2a.1`), using identical `prioritize_evidence_records` ordering before `IntelligencePackageBuilder.build_package`, identical `ModularVerdictValidator.validate()` enforcement whenever `DynamicRuleContract` is active, and passthrough `OpenAICompatibleProvider.build_system_instruction()` (returning the pre-built canonical prompt verbatim without double-wrapping when Section 10 is present).
  - **Fallback Compatibility**: Non-contract fallback paths continue using `PolicyCompilerService.compile_policy()` + `TokenBudgetService.budget_prompt()`.
- **Strict Ground Truth Isolation**: `Human Certified Ground Truth` (`historical_ground_truth`, `analyst_verdict_reviews`, `benchmark_cohort_items.certified_verdict`) is structurally excluded from `build_model_facing_payload()`, `UniversalPromptEngine`, `IntelligencePackageBuilder`, and `VerdictGovernanceEngine`, and is joined exclusively inside `AIS32BenchmarkService.evaluate_run()` / `AIS31BenchmarkService.evaluate_run()`.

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

Implemented in `backend/app/services/deterministic_rule_engine.py` (`EVALUATOR_VERSION = "3.2a.1"`) and `backend/app/services/fortisiem_service.py`:
- **Single-Source Rule Support Classification (`has_executable_rule_syntax()` / `classify_rule_support()`) [`IMPLEMENTED_AND_VERIFIED`]**: Unified 8-state readiness classification across `DeterministicRuleEngine`, `IntelligencePackageBuilder`, `DynamicRuleContract`, and `/api/ais32/overview`, resolving the previous 3-vs-4 executable rule discrepancy and preventing metadata-only stubs from false-matching bare `IF` prose.
- **Actual Existing Rule Retrieval Call Flow (`PARTIALLY_IMPLEMENTED` / `BROKEN_IMPLEMENTATION`)**: `sync_all_rules_from_siem()` (exposed via duplicate routes `POST /api/fortisiem/sync-rules` and `POST /api/rules/sync/fortisiem`), `pull_rule_and_register()`, and `IngestionService._auto_create_rule_from_incident()` all call `FortiSIEMService.fetch_rule_from_siem()`, which probes 8 unverified GET URLs (`/phoenix/rest/pub/rule*`, `/phoenix/rest/config/rule*`, `/phoenix/rest/incident/ruleDetail`), swallows `401/403` errors, and on cache-miss fallback in `_auto_create_rule_from_incident()` still writes runtime `incidentDetail` JSON into `Rule.pattern_logic`. Meanwhile, `POST /api/fortisiem/import-rules-bundle` + `_parse_xml_rule()` [`IMPLEMENTED_AND_VERIFIED`] handles authoritative XML exports with `_validate_safe_xml_payload()` XXE guards (though `<Exception>`, `<WatchList>`, `<CustomerScope>`, and cross-subpattern temporal operators are not yet parsed).

```mermaid
flowchart TD
    INC["FortiSIEM Incident / Manual Sync"] --> CALL["sync_all_rules_from_siem / pull_rule_and_register / _auto_create_rule_from_incident"]
    CALL --> FETCH["fetch_rule_from_siem() — 8 Unverified GET Probes"]
    FETCH -->|200 XML/JSON| PARSE["_parse_xml_rule / _parse_json_rule"]
    FETCH -->|401/404/Fail Swallowed| FALL["_auto_create_rule_from_incident: incidentDetail -> pattern_logic (BUG) | sync_all_rules: '' stub"]
    IMP["Manual GUI XML Export -> POST /api/fortisiem/import-rules-bundle"] --> GUARD["XML XXE & 10MB Guard"]
    GUARD --> PARSE
    PARSE --> RULE["Mutable Rule Table (No rule_versions, global rule_id)"]
    FALL --> RULE
    RULE --> DRIFT["PolicyLifecycleMonitor & RuleContractRecord"]
    DRIFT --> CLASS["classify_rule_support 8-State Classifier"]
```
- **Recursive-Descent Boolean AST Parser (`RuleExpressionParser`)**: Parses `IF` / `Expression:` / bare predicate expressions respecting `NOT > AND > OR` precedence, nested parentheses, and attribute operators (`=`, `!=`, `IN`, `NOT IN`, `IS NULL`, `IS NOT NULL`, `>`, `>=`, `<`, `<=`, `RANGE`, `CONTAINS`, `NOT CONTAINS`, `REGEXP`, `NOT REGEXP`, `MATCHES`).
- **Aggregations, Grouping & Windows**: Parses `WHERE` aggregations (`COUNT`, `COUNT_DISTINCT`, `SUM`, `MIN`, `MAX`, `AVG`), `GROUP BY` keys (with attribute alias canonicalization via `_resolve_event_attr`), and time windows (`Time window:`, `Within`, and FortiSIEM `in any N second time window` patterns) using sliding-window membership checks.
- **Three-Valued Logic (`ThreeValuedStatus`: `SATISFIED`, `NOT_SATISFIED`, `UNKNOWN`)**:
  - `UNKNOWN AND NOT_SATISFIED = NOT_SATISFIED`; `UNKNOWN OR SATISFIED = SATISFIED`; `NOT UNKNOWN = UNKNOWN`.
  - Unsupported temporal operators (`FOLLOWED BY`, `BEFORE/AFTER`, `ABSENCE`, cross-`SubPattern` joins) or metadata-only definitions lacking executable syntax are classified `UNSUPPORTED` or `PARTIAL` rather than silently succeeding.
- **Trigger vs Sample Distinction**: Outputs separate fields for `confirmed_normalized_event_filter`, `supplied_event_rule_reproduction`, and `original_fortisiem_trigger_validity`, plus `QualifyingCountBounds` (`minimum_possible_qualifying_sources`, `maximum_possible_qualifying_sources`, `minimum_threshold_deficit`).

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

Implemented in `backend/app/services/verdict_governance_engine.py` (`GOVERNANCE_POLICY_VERSION = "3.2a.1"`):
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
- **Schema Management**: Alembic (`backend/alembic/versions/001` through `020_ais32a_hybrid_governance`). Runtime DDL is strictly forbidden when `APP_ENV=production` (`AV-012`).
- **Backup & Recovery**: Manual/scripted `deployment/scripts/backup_db.sh` and pre-deploy SHA markers in `/var/backups/ai-verdict`. Automated scheduled off-host `pg_dump -Fc` / WAL archiving remains open in `VAI-6`.

```mermaid
erDiagram
    users ||--o{ audit_logs : generates
    users ||--o{ sentinel_conversations : owns
    sentinel_conversations ||--o{ sentinel_messages : contains
    rules ||--o{ incidents : classifies
    rules ||--o{ rule_prompts : configures
    rules ||--o{ ais32_rule_contracts : contracts
    rules ||--o{ rule_learning_profiles : tracks
    rule_prompts ||--o{ prompt_versions : versions
    incidents ||--o{ incident_events : has_events
    incidents ||--|| historical_ground_truth : isolates_gt
    incidents ||--o{ investigations : reviewed_in
    incidents ||--o{ analyst_verdict_reviews : blind_reviews
    analyst_verdict_reviews ||--o{ analyst_review_adjudications : adjudicated_by
    benchmark_cohorts ||--o{ benchmark_cohort_items : contains
    incidents ||--o{ benchmark_cohort_items : member_of
    ais31_benchmark_runs ||--o{ ais31_benchmark_results : records
```

*(Complete 54-table inventory and column counts are documented in [DATABASE_AND_CACHE_ARCHITECTURE.md](DATABASE_AND_CACHE_ARCHITECTURE.md).)*

---

## 9. Caching and Asynchronous Processing Architecture

- **Redis (`redis://127.0.0.1:6379/0`)**:
  - **Deterministic Intelligence Package Cache (`ais32a:intel_pkg:<incident_id>:<sha256>`)**: `TTL = 900s`, key binds 12 inputs (`incident_id`, `evidence_hash`, `rule_definition_hash`, `normalization_version`, `evaluator_version`, `context_version`, `governance_policy_version`, `contract_hash`, `completeness_hash`, `package_schema_version`, `prompt_policy_hash`, `model_config_hash`).
  - **Organizational Context Cache (`ais32:org_ctx:<customer>:approved`)**: Invalidated on every create/approve/revoke/reject mutation.
  - **Distributed Locks (`distributed_locks` DB + Redis)**: Cross-worker lease protection (`TTL=120s`) before committing incident verdicts.
- **Celery Queues (`celery_app.py`)**:
  - `live_triage` (`incident.live`) -> `triage_incident_task` (`max_retries=3`, exponential backoff + `QueuedTask` `DEAD_LETTER` state).
  - `simulation_replay` (`simulation.replay`) -> `run_policy_simulation_task`, `run_dry_run_job_task`.
  - `maintenance` (`system.maintenance`).
  - Worker concurrency: `worker_concurrency=4`, `worker_prefetch_multiplier=1`, `task_acks_late=True`, `task_reject_on_worker_lost=True`.
- **Circuit Breaker & Backpressure (`gpu_manager.py`)**: `LLM_MAX_CONCURRENT_REQUESTS=4` semaphore; `GPUServerCircuitBreaker` trips `CLOSED -> OPEN` after `5` consecutive failures with `30s` recovery cooldown into `HALF_OPEN`.

---

## 10. Security Architecture

| Security Control | State & Notes |
|---|---|
| **Authentication & RBAC** | **IMPLEMENTED**: `bcrypt` (12 rounds), `HS256` JWT (8h TTL, `HttpOnly`/`SameSite=lax`), `get_current_active_user`/`require_analyst`/`require_admin` (`VAI-7` refresh rotation planned). |
| **Tenant & GT Isolation** | **IMPLEMENTED**: `user.customer` enforced on incidents/org-context/learning; `HistoricalGroundTruth` & `sanitize_blind_review_payload()` strip leakage keys (`test_phase1_security_controls.py`). |
| **Injection & XML Guards** | **IMPLEMENTED**: `<UNTRUSTED_INCIDENT_DATA>` delimiters, `detect_prompt_injection_signals()`, `IndependentClaimVerifier`, `ZipGuard` (50MB/2000 files), and `_validate_safe_xml_payload()` (blocks DTD/XXE/`<!ENTITY` & >10MB). |
| **Transport & Secrets** | **PARTIAL**: Nginx TLS on Server 1 ingress; Server 1↔2 HTTP firewall-restricted (`VAI-4` TLS planned); `.env` via `pydantic-settings` (`SECRET_KEY` validated, SIEM password not persisted). |
| **Audit Logging** | **IMPLEMENTED**: `audit_logs` records auth, evaluations, contract approvals/rejections, org-context decisions, and governance overrides (`AUDIT_SIGNING_KEY` HMAC optional). |

*(Details in [SECURITY_ARCHITECTURE.md](SECURITY_ARCHITECTURE.md).)*

---

## 11. Server Architecture

- **Server 1 — Verdictum Core (`verdictum-core-01`, `172.26.41.240`)**: Authoritative production directory `/opt/wysesoc-ai` (deployed via UPLA Gate 2; legacy docs/systemd units reference `/opt/ai-verdict`). Runs Nginx, `ai-verdict-frontend.service` (port `3000`), `ai-verdict-backend.service` (Uvicorn port `8000`, 4 workers), `ai-verdict-worker.service` (Celery), `ai-verdict-scheduler.service`, PostgreSQL, and Redis.
- **Server 2 — Verdictum Cortex (`verdictum-cortex-01`, `13.204.214.64:8000`)**: Runs vLLM serving `Qwen/Qwen3-14B-AWQ` (`max_model_len=8192`). Firewall restricts ingress strictly to Server 1 outbound IP. Workstation cannot reach Server 2 directly; physical GPU utilization telemetry (`nvidia-smi` / DCGM) is not yet exposed to Server 1 (`VAI-5`), so Server 1 reports `gpu_telemetry_verified=false`.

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

Next.js 16.4.5 App Router (`frontend/src/app/`, 32 compiled routes) with Tailwind CSS dark/light theme:
- **Agent Intelligence Studio (`/agent-intelligence-studio`)**: Primary detection engineering & AIS 3.2 evaluation workbench (`Ais32IntelligencePanel.tsx`, `AgentIntelligenceStudioOverview.tsx`, `AccuracyLearningSummary.tsx`, `ActualPromptInspectorModal.tsx`).
- **Triage & Investigation (`/incidents`, `/incidents/[id]`, `/ai-triage-workbench`, `/analyst-attention`)**: Displays governed verdicts, deterministic facts, correlation reproduction status, and evidence traces.
- **Blind Review & Certification (`/human-review-queue`)**: Double-blind GT-2/GT-3 cohort certification UI.
- **Copilot (`/soc-chatbot`)**: Verdictum Sentinel streaming copilot with context-aware token budgeting.
- **Operations & Governance (`/infrastructure`, `/telemetry-hub`, `/governance-access`, `/evaluation-reports`, `/rules`, `/admin-guide`)**.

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

1. **Existing FortiSIEM Rule Fetcher & Live CMDB Validation (`PARTIALLY_IMPLEMENTED` / `BLOCKED` in FSI 0.1b)**:
   - **Code Parity & Effective Config:** Server 1 (`/opt/wysesoc-ai`) runs `1080e2d3` with 100% byte parity to local connector/parser files, configured for FortiSIEM `https://172.26.26.31` (`super/test`, `25s` timeout, `mock_fallback=false`, `verify_ssl=false`, UI test `28ms` via `/incident/incidentDetail?incidentId=0`).
   - **Existing Fetcher Defects:** `fetch_rule_from_siem()` probes 8 unverified GET URLs (`/pub/rule*`, `/config/rule*`, `/incident/ruleDetail`), swallows `401/403` errors, lacks CMDB Query (`/query/cmdb/schema`, `/query/cmdb`) or `/dataRequest/rule` support, and `_auto_create_rule_from_incident()` still falls back to writing runtime `incidentDetail` JSON into `Rule.pattern_logic`. `POST /api/rules/sync/fortisiem` duplicates `POST /api/fortisiem/sync-rules`, `sync_all_rules_from_siem()` unconditionally falls back to `fixtures/Incident json.zip` on empty incident results, `update_config()` leaves UI-entered passwords out of multi-worker/Celery `.env` sync, `ET.fromstring` lacks `_validate_safe_xml_payload()` on incident/event HTTP responses, and `Rule.rule_id` (`unique=True`) lacks org scoping and immutable `rule_versions`.
   - **Live Discovery Blockers (`172.26.26.31`):** While `172.26.26.31:443` is TCP-reachable, live HTTPS discovery is `BLOCKED` because: (a) Supervisor presents a factory self-signed certificate (`CN=localhost, O=Fortinet`, zero SANs for `172.26.26.31`), failing strict TLS (`verify=False` prohibited); (b) Server 1 remote shell is blocked by the workstation UPLA Gate 2 hook and protected APIs return `401 Unauthorized` without an Admin JWT; and (c) FNDN `2627-fortisiem` requires authentication while supplied `CMDB+Query.json` has `{"paths": []}`.
2. **Human Readiness Gates Open**: Cycle 2 resolved Mode B truncation (`0/6` in `AIS34-DEV-CYCLE2-FINAL-20261130T1150Z`) and truncated `ACCEPT` defects (`106`), leaving human/owner operational blockers: rule XML imports (`43/47` lacking full AST on S1; `0/51` raw XML in local SQLite `ai_verdict.db`), contract approvals (`0/47`), org context (`0`), `AIS_3_3_PILOT_COHORT` blind `GT-3` reviews (`0/40`), and threshold sign-off.
3. **Workstation Boundaries**: Direct remote shell is blocked by UPLA Gate 2 in `FULL_WORKFLOW`, and protected APIs require interactive admin auth.
4. **Ground Truth Scale**: `LOCKED_TEST` (`29/29`: `0 TP, 29 FP`, `0` unexposed, `0` AST) & `AIS_3_0_INDEPENDENT_HOLDOUT_100` (`100 GT-2`) remain frozen; unseen `AIS_3_3_PILOT_COHORT` (`40 GT0`) awaits `GT-3` before scale `N>=240`.
5. **Infra & Catalog Gaps**: `47` Server 1 rules vs `51` local; GPU telemetry (`VAI-5`), Server 1↔2 TLS (`VAI-4`), off-host `pg_dump` (`VAI-6`), and `/opt/ai-verdict` paths in UPLA `protectedFiles` remain open.

---

## 16. Future Architecture Roadmap

*(Classification: `PROPOSED` / `FUTURE` — NOT implemented)*
1. **FSI 0.1 Unblock & Live CMDB Validation (`BLOCKED` -> `PROPOSED`)**: Obtain full FNDN `2627-fortisiem` 7.6.0 OpenAPI export and read-only FortiSIEM 7.6.0 Supervisor OAuth credentials + CA bundle to validate `/phoenix/rest/query/cmdb/schema`, `/phoenix/rest/query/cmdb` (`cmdbReportQueryRes`), and `/phoenix/rest/pub/security/oauth/token` against 10 representative GUI-exported XML rules.
2. **AIS 3.3a Operational Onboarding (`VAI-31`, `VAI-8`, `VAI-15.2`, `VAI-15.3`, `VAI-22`)**: Export FortiSIEM XMLs via Option D (`POST /api/fortisiem/import-rules-bundle`), approve rule contracts, populate verified org context, complete blind `GT-3` pilot certification (`40/40`), and ratify thresholds.
3. **Proposed FortiSIEM Native Connector & Versioned Rule Registry (`FSI 1.0` — `PROPOSED` / `FUTURE`)**:
   - **Modular Connector (`PROPOSED`)**: Split `FortiSIEMService` on Server 1 (preserving two-server topology, zero K8s/microservices) into Auth Provider (OAuth2 + TLS CA verify + SSRF allowlist), Capability Discovery, Incident/Event Clients (`/pub/incident`, `/triggeringEvents`, `/pub/v2/query/events/structured`), Rule Sync Client, and CMDB/Watchlist/Lookup Context Client. LLM never handles SIEM API auth, sync, or rule matching.
   - **Versioned Rule Registry (`PROPOSED`)**: Introduce `siem_instances`, `siem_organizations`, `rule_identities`, immutable append-only `rule_versions` (`content_hash`, `source_endpoint`, `retrieved_at`, `source_modified_at`), `parsed_rule_definitions`, and `incident_rule_mappings` enforcing 6 explicit historical states (`EXACT_HISTORICAL_VERSION`, `VERIFIED_UNCHANGED_VERSION`, `CURRENT_VERSION_ONLY`, `AMBIGUOUS_RULE_VERSION`, `MISSING_RULE_DEFINITION`, `INCOMPLETE_RULE_DEFINITION`).

```mermaid
flowchart TD
    SUP["FortiSIEM 7.6.0 Supervisor (Read-Only OAuth2 + TLS)"] --> CONN["Proposed Modular FortiSIEM Connector"]
    CONN --> REG["Proposed Versioned Rule Registry (Immutable rule_versions)"]
    CONN --> INC["incidents & incident_events"]
    REG --> MAP["incident_rule_mappings (6 Historical States)"]
    INC --> MAP
    MAP --> DET["DeterministicRuleEngine & RuleIntelligenceAnalyzer"]
    DET --> LLM["Verdictum Cortex (Qwen3-14B-AWQ)"]
    LLM --> GOV["VerdictGovernanceEngine"]
```

4. **AIS 3.5 Human-Certified Evaluation (`VAI-23`, `VAI-24` — `FUTURE`)**: Run live `Qwen/Qwen3-14B-AWQ` Mode A/B/C pilot & fresh holdout (`N >= 240`, `>= 60` TPs) only after AIS 3.3a gates pass.
5. **Infra & Auth Hardening (`VAI-4`, `VAI-5`, `VAI-6`, `VAI-7` — `FUTURE`)**: Server 1↔2 mTLS/VPC, NVML/DCGM GPU telemetry, automated `pg_dump`, JWT refresh rotation.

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
| **FSI 0.1b** | 2026-11-30 | `fortisiem_service.py`, `ingestion_service.py`, `rules.py`, `fortisiem.py` (audited), `VAI-35` (`FSI_0_1b/`) | Existing fetcher audit + live `172.26.26.31` TLS/parity check (`NO ARCHITECTURAL CODE CHANGE`): confirmed `1080e2d3` == `HEAD` in `/opt/wysesoc-ai`, identified `fetch_rule_from_siem()` 8 unverified probes & `_auto_create_rule_from_incident()` `incidentDetail` bug, verified `172.26.26.31:443` TCP connected but self-signed `CN=localhost` no-SAN TLS (`LIVE_DISCOVERY_BLOCKED`). |

---

## 18. Architecture Acceptance Status

| Component | Classification | Evidence & Notes |
|---|---|---|
| Independent Gov Hardening (3.4 C2) | `IMPLEMENTED_AND_VERIFIED` | `1080e2d3`: Reconciled Cycle 1 `106` (`invalid_assessments_published=1`), Cycle 2 `0` invalid pub (`106` `VALIDATED`). |
| Mode B Schema & Budget Parity | `IMPLEMENTED_AND_VERIFIED` | `AIS34-DEV-CYCLE2-FINAL-20261130T1150Z` `6/6` Mode A & B/C, `100%` 1st-try valid, `0` trunc/overflow (`425–552` ctok). |
| Failure Acct & GT Provenance | `IMPLEMENTED_AND_VERIFIED` | `AIS34-DEV-BASE-20261130` & `CYCLE1` preserved; accuracy `0/0 (UNDEFINED)` on `N/A — insufficient certified ground truth`. |
| FortiSIEM Incident/XML Connector | `IMPLEMENTED_AND_VERIFIED` | `fortisiem_service.py`: `20/20` pull/multiworker tests pass; `POST /import-rules-bundle` XXE-guarded; incident/event XML parsers need `defusedxml`. |
| Existing Automated Rule Fetcher (`fetch_rule_from_siem`) | `PARTIALLY_IMPLEMENTED` / `BLOCKED` | Probes 8 unverified URLs, swallows `401/403`, `_auto_create_rule_from_incident` writes `incidentDetail` to `pattern_logic`; live test blocked on TLS/auth. |
| FortiSIEM `172.26.26.31` Live CMDB/TLS | `BLOCKED` | `172.26.26.31:443` TCP connected; self-signed `CN=localhost` cert (no SAN) fails TLS verify; S1 remote shell blocked by UPLA hook & APIs `401`; FNDN gated. |
| Proposed Versioned Rule Registry & Native Connector | `PROPOSED` | Minimal reuse plan in `FSI_0_1b/20_*` & `21_*` (not implemented; awaits live CMDB unblock & FSI 1.0 approval). |
| Correlation, Rules & XML | `BLOCKED` (Human Approval Req.) | `4/47` AST on Server 1; `51` rules in local SQLite (`0` XML, `40` AST); `AIS_3_3_PILOT_COHORT` `2/4` missing `pattern_logic` (`VAI-8`, `VAI-15.2`). |
| Org Context & Thresholds | `BLOCKED` (Human Approval Req.) | `AuditLog` threshold API (`PROPOSED_PENDING_OWNER_APPROVAL`); `0` org records (`VAI-15.3`). |
| Local LLM (`Qwen3-14B-AWQ`) | `IMPLEMENTED_NOT_VERIFIED` (Telemetry) | `/api/health` `ONLINE` (verified via Server 1 `http://172.26.41.240/api/health` `200 OK`); Server 2 untouched; `gpu_telemetry_verified=false` (`VAI-5`). |
| Blind Audits, Security & UI | `IMPLEMENTED_AND_VERIFIED` | `15/15` security/readiness + `20/20` FortiSIEM pull/multiworker suites verified; Server 1 UI `:3000/login` `200 OK`. |
