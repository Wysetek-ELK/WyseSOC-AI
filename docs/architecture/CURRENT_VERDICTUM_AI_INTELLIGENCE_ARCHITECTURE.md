# Current Verdictum AI Intelligence Architecture

- **Category:** Architecture & Design
- **Document Type:** Living Architecture Document
- **Project:** Verdictum AI (`SOC-AI-Agent`)
- **Organization:** Wysetek Systems Technologists Pvt. Ltd.
- **Revision:** AIS 3.3
- **Priority:** High
- **Owner Role:** Architecture / Engineering
- **Status:** Maintained (AIS 3.3 Core Intelligence Closeout Code Verified Locally; Human Validation, Rule Approvals, Org Context & UPLA Gate 1/2 Pending)
- **Authoritative Source Path:** `docs/architecture/CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md`
- **Last Verified:** 2026-11-29T13:50:00+05:30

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
3. **Policy & Contract Resolution (`policy_eligibility_service.py`, `rule_intelligence_engine.py`)**: Live triage enforces an `APPROVED` `PromptVersion` (rejecting `DRAFT_NOT_APPROVED`, `POLICY_REVOKED`, `RULE_SUSPENDED`, `SEMANTIC_MISMATCH`) and builds/loads the typed `DynamicRuleContract`.
4. **Deterministic Package Construction (`intelligence_package_builder.py`)**: Computes normalization, exact math, population completeness, 3VL correlation, and SHA-256 package integrity seals.
5. **Token Budgeting & Remote `/tokenize` Parity (`token_budget_service.py`, `universal_prompt_engine.py`, `tokenizer_service.py`)**: Compacts non-critical evidence deterministically within the 8,192-token ceiling while preserving mandatory contract fields.
6. **Inference (`model_provider/openai_compatible.py`, `gpu_manager.py`)**: Enforces concurrency semaphore (`max=4`) and circuit breaker (`threshold=5`, `cooldown=30s`), sends `enable_thinking=False`, and captures wire prompts in `actual_llm_prompt_captures`.
7. **Validation & Independent Governance (`independent_verdict_validator.py`, `modular_verdict_validator.py`, `verdict_governance_engine.py`)**: Validates JSON schema, grounding references (`EV-*`), high-risk claim support, and applies `ACCEPT` / `REPAIR` / `REPLACE` / `HOLD`.
8. **Persistence & UI (`ai_verdict_service.py`)**: Persists governed verdicts to `incidents.ai_verdict` (unless `HOLD` / `NOT_ISSUED` or `SHADOW` pilot), immutable `ais32a_governance_decisions`, `token_usage_records`, `telemetry_timeline_records`, and `audit_logs`.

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
- **Single-Source Rule Support Classification (`has_executable_rule_syntax()` / `classify_rule_support()`)**: Unified 8-state readiness classification across `DeterministicRuleEngine`, `IntelligencePackageBuilder`, `DynamicRuleContract`, and `/api/ais32/overview`, resolving the previous 3-vs-4 executable rule discrepancy and preventing metadata-only stubs from false-matching bare `IF` prose.
- **Native FortiSIEM XML & Bulk Rule Ingestion (`fortisiem_service.py`)**: `sync_all_rules_from_siem(fetch_definitions=True)` preserves authoritative `pattern_logic` and attempts read-only SIEM rule definition enrichment (`fetch_rule_from_siem`); `_parse_xml_rule()` parses native `<Rule><PatternClause><SubPattern>` exports with SHA-256 versioning; `POST /api/fortisiem/import-rules-bundle` supports bulk authoritative XML imports.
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
- **Inference Parameters**: `temperature = 0.0`, `top_p = 1.0`, `enable_thinking = False` (disables Qwen3 hidden `<think>` reasoning drift), `max_completion_tokens = 768..1024`.

---

## 7. Independent Governance Architecture

Implemented in `backend/app/services/verdict_governance_engine.py` (`GOVERNANCE_POLICY_VERSION = "3.2a.1"`):
- **LLM Proposal vs Published Verdict**: LLM outputs are treated strictly as untrusted *proposals* (`raw_llm_verdict`). Only `VerdictGovernanceEngine.govern()` determines `governed_verdict` and `publication_status` (`PUBLISHED` vs `NOT_ISSUED`).
- **Four Governance Actions**:
  - `ACCEPT`: Proposed verdict is policy-eligible and all structured + narrative claims pass `IndependentClaimVerifier`.
  - `REPAIR`: Proposed verdict is policy-eligible, but unsupported high-risk claims (e.g., uncorroborated `malware_infection`, `endpoint_compromise`, `data_exfiltration`, `c2`, `organizational_authorization`, sent-bytes exfiltration fallacy) or numeric contradictions are replaced with a deterministic verified-fact summary.
  - `REPLACE`: Proposed verdict violates deterministic policy/completeness/schema rules (e.g., definitive TP/FP when correlation failed under `UNKNOWN` population -> `ANALYST_REVIEW`; definitive TP when complete population fails mandatory rule -> `FALSE_POSITIVE`; invalid/truncated LLM output -> `ANALYST_REVIEW`).
  - `HOLD` (`NOT_ISSUED`): Package integrity check fails, authoritative inputs conflict (`PopulationStatus.CONFLICTING`), rule semantics are `UNSUPPORTED`, or an unapproved contract is used where `enforce_approved_contract=True`.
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

| Security Control | Actual Implemented State | Notes / Proposed Future Hardening |
|---|---|---|
| **Authentication** | **IMPLEMENTED**: `bcrypt` (12 rounds) password hashing; `HS256` JWT (8h TTL) in `Bearer` header and `HttpOnly`, `SameSite=lax` cookie (`ai_verdict_session`). | Future (`VAI-7`): Short-lived access tokens + automatic background refresh token rotation. |
| **Authorization / RBAC** | **IMPLEMENTED**: Role dependencies (`get_current_active_user`, `require_analyst`, `require_admin`) enforce Admin-only access on rule contract approval, org context decisions, benchmark runs, and evaluations. | Granular per-permission claims planned in future AAA roadmap. |
| **Tenant Isolation** | **IMPLEMENTED**: `user.customer` enforced on incident queries, org context queries/creation/approval, and rule learning profiles (`Admin` can query across tenants). | Row-level PostgreSQL RLS not implemented (application-layer enforced). |
| **Ground Truth Isolation** | **IMPLEMENTED**: `HistoricalGroundTruth` isolated in separate table; `sanitize_blind_review_payload()` and `HistoricalGroundTruthValidator.sanitize_incident_for_inference()` recursively strip leakage keys; blind review masks AI/historical labels even for Admins. | Enforced by regression tests (`test_phase1_security_controls.py`). |
| **Prompt Injection Protections** | **IMPLEMENTED**: `<UNTRUSTED_INCIDENT_DATA>` structural delimiters + `detect_prompt_injection_signals()` pattern scanner logged in `VerifiedIntelligencePackage.evidence_manifest`. | Output claims strictly verified against package by `IndependentClaimVerifier`. |
| **Transport Encryption (TLS)** | **PARTIAL**: Nginx reverse proxy terminates TLS on Server 1 public ingress if configured (`ai-verdict.conf`), while Server 1 <-> Server 2 vLLM HTTP transport currently uses plaintext HTTP over firewall-restricted IP (`VAI-4`). | Future (`VAI-4`): Enable TLS/mTLS proxy or WireGuard/VPC tunnel between Server 1 and Server 2. |
| **Secrets Management** | **IMPLEMENTED (Basic)**: `.env` loaded via `pydantic-settings`; `settings.validate_security()` rejects known weak/short `SECRET_KEY` in production (`AV-014`); FortiSIEM password never persisted to `.env`. | Future: KMS/Vault external secret manager. |
| **Audit Logging** | **IMPLEMENTED**: `audit_logs` records logins, logouts, verdict evaluations, rule contract approvals, org context decisions, and governance overrides; optional `AUDIT_SIGNING_KEY` HMAC field. | Append-only WORM/SIEM log forwarding planned. |

*(Full details in [SECURITY_ARCHITECTURE.md](SECURITY_ARCHITECTURE.md).)*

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
  - **Corrected Metric Denominators (`AIS32BenchmarkService.compute_full_metrics()`)**: Explicitly separates Selective Accuracy (`C / DB`), Full-Cohort Decision Coverage (`D / N`), Binary-GT Decision Coverage (`DB / B`), Full-Cohort Correct Decision Yield (`C / N`), Binary-GT Correct Decision Yield (`C / B`), `tp_abstention_rate_pct`, and `fp_abstention_rate_pct`, with Wilson 95% CIs, `UNDEFINED` zero-denominator handling, and preregistered thresholds (`GET /api/ais32/acceptance-thresholds`).

---

## 14. Deployment Architecture

- **Git Workflow & UPLA Gates**: Project `SOC-AI-Agent` runs in UPLA `FULL_WORKFLOW` mode on branch `feature/phase3-compact-ui` (`origin`: `https://github.com/Wysetek-ELK/WyseSOC-AI.git`). All remote updates require Gate 1 (GitHub sync + remote SHA verification) followed by Gate 2 (Server 1 deploy via SSH to `/opt/wysesoc-ai`).
- **Migrations & Rollback**: `alembic upgrade head` executes prior to service restart (`ai-verdict-backend.service`, `ai-verdict-frontend.service`). `deployment/scripts/rollback_server1.sh` and `verify_server1.sh` auto-detect `/opt/wysesoc-ai` vs `/opt/ai-verdict`. *(Protected files `.upla/config.json` and `deployment/systemd/*.service` still reference `/opt/ai-verdict` until explicitly updated under UPLA protected-file governance.)*

---

## 15. Architecture Limitations

1. **Human Validation Gate Pending (AIS 3.3)**: On Server 1 PostgreSQL, `44/47` FortiSIEM rules still require authoritative FortiSIEM XML/API definition exports (code pipeline is now implemented and tested locally, pending live FortiSIEM access/admin export), `0/47` rule contracts are human-approved, `0` organizational context records are approved in production DB, `AIS_3_3_PILOT_COHORT` requires live creation & blind human certification (`GT-2`/`GT-3`), and live AIS 3.3 `Qwen/Qwen3-14B-AWQ` benchmark execution awaits UPLA Gate 1/2 deployment authorization.
2. **Ground Truth Scale & Cohort Clustering**: `AIS_2_6E_FROZEN_20` remains a `GT2_SINGLE_REVIEW` regression dataset (`20/20` single blind reviews, `0/20` dual-reviewer `GT3_CERTIFIED`, `UltraViewer_Service.exe` in `9/10` CrowdStrike incidents). Full statistical scale certification requires `AIS_3_3_INDEPENDENT_HOLDOUT` (`N >= 240`, `>= 60` TPs, `GT-3`).
3. **Production Rule Catalog Baseline (Server 1 baseline `47` vs Local `51`)**: Server 1 baseline had `3` `SUPPORTED` AST rules and `44` metadata stubs; local `ai_verdict.db` has `51` rules (`39` `SUPPORTED`: `36` synthetic `RULE-*` + `3` FortiSIEM, `10` `UNSUPPORTED`, `2` empty). Re-classification with `classify_rule_support()` removes the previous `3`-vs-`4` UI/runtime inconsistency once deployed.
4. **Infrastructure Telemetry & Transport**: `gpu_telemetry_verified=false` on Server 2 (`VAI-5`), Server 1 <-> Server 2 inference uses HTTP (`VAI-4`), and automated off-host `pg_dump` backups are pending (`VAI-6`).
5. **Protected Operational Config Paths**: `.upla/config.json` and `deployment/systemd/*.service` (which reference legacy `/opt/ai-verdict`) are under UPLA `protectedFiles` while live Server 1 deploys to `/opt/wysesoc-ai`.

---

## 16. Future Architecture Roadmap

*(Planned / Proposed — NOT currently implemented unless noted)*
1. **AIS 3.3 Human Operational Closeout & Live Pilot (`VAI-30`)**: Execute live FortiSIEM rule export (`44` stubs), rule contract approvals, verified org context onboarding, unseen 20–40 incident pilot blind review, and live Qwen3-14B-AWQ validation after UPLA Gate 1/2 deployment.
2. **AIS 3.3 Full Statistical Holdout & GT-3 Certification (`VAI-22`–`VAI-24`)**: Construct N >= 240 untouched incidents (>= 60 TPs across all 11 archetypes) with dual-blind human certification.
3. **Transport & Auth Hardening (`VAI-4`, `VAI-7`)**: mTLS/WireGuard proxy between Server 1 and Server 2; short-lived JWT + refresh token rotation; external KMS secrets.
4. **NVML/DCGM GPU Telemetry & Automated PostgreSQL Backups (`VAI-5`, `VAI-6`)**.
5. **Production Prompt Engine Unification**: **COMPLETED in AIS 3.3** (`verdict_pipeline.py` unified onto `UniversalPromptEngine.compose_prompt` & `ModularVerdictValidator`, verified by `test_production_and_benchmark_canonical_request_parity`).

---

## 17. Architecture Revision History

| Revision | Date (UTC/IST) | Affected Components | Summary of Architectural Decisions & Status |
|---|---|---|---|
| **Phases 0–4** | 2026-11-18 | Core FastAPI/Next.js, PostgreSQL, Redis, Celery, Auth/RBAC, Ground Truth Isolation | Baseline two-server native architecture established (`VAI-1`). |
| **AIS 3.0–3.1** | 2026-11-24 – 2026-11-26 | `ais31_benchmark_service.py`, `blind_review_guard.py`, `token_budget_service.py` | Frozen holdout isolation, raw payload leakage sanitization, `/tokenize` parity. |
| **AIS 3.2** | 2026-11-28 | `rule_intelligence_engine.py`, `organizational_context_service.py`, `modular_verdict_validator.py` | 11 universal detection archetypes, `DynamicRuleContract`, tenant-isolated org context. |
| **Sentinel T2b** | 2026-11-28 | `sentinel_token_budget.py`, `chat.py`, Migration `019` | Context-aware token budgeting, streaming integrity, continuation, chat persistence (`VAI-16`). |
| **AIS 3.2a** | 2026-11-29 | `deterministic_evidence_engine.py`, `deterministic_rule_engine.py`, `intelligence_package_builder.py`, `verdict_governance_engine.py`, `universal_prompt_engine.py`, Migration `020` | Exact ns math, 3VL AST correlation, SHA-256 `VerifiedIntelligencePackage`, `ACCEPT`/`REPAIR`/`REPLACE`/`HOLD` governance, Mode A/B/C harness. |
| **AIS 3.2b** | 2026-11-29 | `deterministic_*`, `universal_prompt_engine.py`, `verdict_governance_engine.py`, `ais32_benchmark_service.py`, `verdict_pipeline.py`, `Ais32IntelligencePanel.tsx` | Deployed `0c81b12` & ran live `Qwen/Qwen3-14B-AWQ` benchmark (`AIS32B-LIVE-CLEAN-20261129`, `20/20` Mode A/B/C): Mode B/C `100.0%` conclusive (`5/5`), `50.0%` binary yield (`5/10`), `75.0%` 3-class (`15/20`), `0%` FNR, `0.9833` grounding vs Mode A raw `50.0%` conclusive (`1/2`), `10.0%` yield (`1/10`), `55.0%` 3-class; fixed PANW `Subtype=file` & incident-scoped `EV-*` governance; reconciled `47` Server 1 + `51` local rules; synced `doc-9` + `VAI-28`/`VAI-29`. |
| **AIS 3.3** | 2026-11-29 | `verdict_pipeline.py`, `universal_prompt_engine.py`, `openai_compatible.py`, `deterministic_rule_engine.py`, `intelligence_package_builder.py`, `fortisiem_service.py`, `organizational_context_service.py`, `ais32_benchmark_service.py`, `ais32_intelligence.py`, `Ais32IntelligencePanel.tsx` | Unified production `verdict_pipeline.py` onto `UniversalPromptEngine.compose_prompt(MODE_B)` & uniform `ModularVerdictValidator`; unified `has_executable_rule_syntax()` / 8-state `classify_rule_support()`; added native FortiSIEM `<PatternClause>` XML parser & `POST /api/fortisiem/import-rules-bundle`; hardened `OrganizationalContextService` (scope, `incident_timestamp`, D2 types, bulk import, `context_version_hash`); added `D/N`/`DB/B`/`C/N`/`C/B` denominators, `POST /api/ais32/cohorts/ais33-pilot/ensure` (`20–40` unseen), & `/acceptance-thresholds`; verified locally (`98` backend tests across 16 suites, `19/19` frontend suites, `32/32` Next.js build); awaiting UPLA Gate 1/2 & human review (`VAI-30`). |

---

## 18. Architecture Acceptance Status

| Component | Classification | Evidence & Notes |
|---|---|---|
| Deterministic Evidence Engine (`3.2a.1`) | **IMPLEMENTED_AND_VERIFIED** | Unit + FortiGate regression + 20-incident live cohort (`0` conflicts). |
| Deterministic 3VL Correlation Engine (`3.2a.1` + AIS 3.3) | **IMPLEMENTED_AND_VERIFIED** | Unified `classify_rule_support()`; FortiGate `d96148...` verified; native XML parser + bulk import API added. |
| Production & Benchmark Execution Parity (AIS 3.3) | **IMPLEMENTED_AND_VERIFIED** | Shared `UniversalPromptEngine.compose_prompt(MODE_B)` & `ModularVerdictValidator`; bit-for-bit wire parity tested. |
| Organizational Context Hardening (AIS 3.3) | **IMPLEMENTED_AND_VERIFIED** | Scope checks, `incident_timestamp` validity, D2 policy/threat types, bulk import API, cache hash invalidation tested. |
| Verified Intelligence Package & 12-Factor Cache | **IMPLEMENTED_AND_VERIFIED** | SHA-256 sealing & 12-component cache key verified (`98/98` backend suite pass across 16 AIS/security/core files). |
| Independent Verdict Governance (`ACCEPT/REPAIR/REPLACE/HOLD`) | **IMPLEMENTED_AND_VERIFIED** | `16/16` T5 scenarios + Principle 15 + incident-scoped `EV-*` + uniform `ModularVerdictValidator`. |
| Universal Prompt Engine & Token Compaction | **IMPLEMENTED_AND_VERIFIED** | `0/20` overflows across live Mode A & B within `8,192` vLLM context; `4K`/`8K`/`16K` compaction verified. |
| Live AIS 3.3 Pilot & Unseen GT-3 Validation | **AWAITING_HUMAN_APPROVAL** | Cohort/threshold APIs tested locally; Server 1 rule exports (`44` stubs), contract approvals, org context, blind review & live Qwen run await UPLA Gate 1/2. |
| Agent Intelligence Studio UI (`Ais32IntelligencePanel`) | **IMPLEMENTED_AND_VERIFIED** | Displays `C/DB`, `D/N`, and AIS 3.3 pilot target; `32/32` Next.js build & `19/19` frontend test suites passed. |
| Canonical Architecture Documentation & Kanban Sync | **IMPLEMENTED_AND_VERIFIED** | Synced with Backlog.md (`doc-9`, `VAI-28`, `VAI-29`, `VAI-30`). |
