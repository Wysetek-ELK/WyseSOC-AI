# 01 — Consolidated Verdictum AI Architecture (Phase 0 Blueprint)

- **Document Role:** Source-code-grounded architecture consolidation & target design blueprint (READ-ONLY PLANNING PHASE).
- **Repository Baseline:** `SOC-AI-Agent` @ `22777f3` (`c71186b` deployed on Server 1), Alembic head `026_ais42d_contract_intelligence_and_manual_actions`, `Qwen/Qwen3-14B-AWQ` (`max_model_len=8192`) on Server 2.
- **Authoritative References:** [CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/architecture/CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md), [AIS 4.2h CURRENT_VERDICTUM_AI_ARCHITECTURE.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/ais_4_2h/CURRENT_VERDICTUM_AI_ARCHITECTURE.md), [19_RECOMMENDED_TARGET_ARCHITECTURE.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/organizational-authorization-audit/19_RECOMMENDED_TARGET_ARCHITECTURE.md).
- **Design Principle:** *Simple Frontend. Intelligent Backend. Strict Governance. Accurate and Trustworthy Verdicts.*

---

## 1. Current vs. Target Architecture Summary

Verdictum AI retains its native two-server Linux topology (`verdictum-core-01` running Next.js 16.4.5, FastAPI, PostgreSQL 16+, Redis, Celery; `verdictum-cortex-01` running vLLM `Qwen/Qwen3-14B-AWQ`), the **Four-Agent Intelligence Pipeline**, and PostgreSQL (`OrganizationalContextRecord` / `ais32_organizational_contexts`) as the single authoritative context store. Phase 0 **does not** introduce new microservices, duplicate databases, or extra LLM calls.

| Architectural Dimension | Confirmed Current State (`AIS 4.2h`) | Target Blueprint State (Phases 1–3 + AIS 4.2i) |
|---|---|---|
| **Pipeline Topology** | Four-Agent Pipeline (`Understand -> Investigate -> Verify -> Analyze -> Governance`) + Mode A/B parity | Retained intact; deterministic pre-LLM scoping & injection defense strengthened |
| **Tenant Isolation & RBAC** | `tenant_scope.py` + `ais32_intelligence.py` fail open when `user.customer` is `None`/`"DEFAULT"`; `SuperAdmin` parity broken (`FND-02`) | Fail-closed `403` for non-admins without valid single-tenant `customer`; unified `is_platform_admin()` across backend & `Sidebar.tsx` |
| **Org Context & Env Profile** | Flat `OrganizationalContextRecord` with empty-metadata wildcard defaults & undirected IP matching (`FND-07`) | **Tenant Environment Profile** as simplified UI/service facade over `OrganizationalContextRecord` with per-type Pydantic scopes & directional matching |
| **LLM Prompt Data Plane** | Org context strings interpolated directly into `sys_prompt` (`universal_prompt_engine.py:1065-1079`, `FND-04`) | Sanitized, injection-scanned JSON inside `<UNTRUSTED_ORG_CONTEXT_DATA>` within `user_content`; zero DB strings in `sys_prompt` |
| **Verdict Governance** | `VerdictGovernanceEngine:503` forces `FALSE_POSITIVE` on `authorizes_activity=True`; `ModularVerdictValidator:605` blanket-rejects TP (`FND-09`) | Org auth treated as supporting evidence only; conflicts with `ti_malicious`, EDR compromise, or partial coverage escalate to `ANALYST_REVIEW` |
| **Action Reconciliation** | `ManualActionCenterService._is_scope_authorized` closes entire 7-IP gap when 1 IP is approved (`FND-01`); 2-cohort hardcode (`FND-10`) | Entity-level set-difference reconciliation; gap stays `OPEN` for remaining 6 IPs; operational cohort/incident discovery + CIDR overlap checks |
| **Audit & Traceability** | Direct unsigned `AuditLog` inserts bypass `AuditService.log`; `FourAgentInvestigationTrace` omits matched org-context IDs/versions (`FND-11`) | All mutations via HMAC-signed `AuditService.log()` with diffs; exact `(id, record_version)` pairs persisted in investigation traces |
| **Incident Closure** | Disabled (`DISABLED_AIS32_ADVISORY_ONLY`, `operational_verdict_publication_enabled=False`, 12 `AutomationGovernor` barriers) | Remains disabled until governance gates pass; closure eligibility strictly decoupled from verdict classification |

---

## 2. Target Four-Agent & Shared Capabilities Architecture

```mermaid
flowchart TD
    ING["FortiSIEM Incident Ingestion & Evidence Preservation\n(IngestionService + EvidencePreservationService)"] --> ORCH["Intelligence Orchestrator\n(FourAgentOrchestrator — Bounded & Tenant-Isolated)"]

    subgraph DET["Deterministic Processing Boundary (Zero LLM Trust)"]
        ORCH --> A1["Agent 1 — UNDERSTAND\n(AgentUnderstand + RuleContractIntelligenceService)"]
        A1 --> A2["Agent 2 — INVESTIGATE\n(AgentInvestigate + FortiSIEMService + Unified Entity Extractor)"]
        TEP["Tenant Environment Profile\n(Facade over OrganizationalContextRecord)"] -.-> REG["Organizational Context Registry\n(4-Tier Trust + Typed Scopes + FSM + Versioned Cache)"]
        DISC["Automated Context Discovery\n(Incremental CMDB / XML / Incident / Event Discovery)"] --> REG
        REG --> A2
        A2 --> A3["Agent 3 — VERIFY\n(AgentVerify 11-Dim Check + Injection Scanner + Sealed Package)"]
        A3 -->|Missing / Conflicting Evidence| A2
    end

    subgraph LLM_ZONE["Bounded LLM Reasoning Boundary (Untrusted Proposal)"]
        A3 --> DPE["Dynamic Prompt Engine + UniversalPromptEngine\n(Rule Cache + Delimited JSON Data Plane in user_content)"]
        DPE --> A4["Agent 4 — ANALYZE\n(AgentAnalyze -> Qwen/Qwen3-14B-AWQ, 8192 ceiling)"]
    end

    subgraph GOV_ZONE["Independent Verdict Governance Boundary"]
        A4 --> VAL["Verdict Validation\n(ModularVerdictValidator + IndependentClaimVerifier)"]
        VAL --> GOV["VerdictGovernanceEngine\n(Evidence-Weighed TP / FP / ANALYST_REVIEW / HOLD)"]
        GOV --> AUTOGOV["Automation Governor\n(12 Barriers — Auto-Closure Disabled)"]
        GOV --> MAC["Centralized Action Center\n(Entity-Level Gap Reconciliation + Plain-Language Queue)"]
        MAC -.->|Admin Decision + Evidence| REG
    end

    DET -.-> AUD["Audit & Traceability\n(HMAC AuditService.log + FourAgentInvestigationTrace)"]
    GOV_ZONE -.-> AUD
```

---

## 3. Shared Capability Integration & Component Classification Matrix

Every shared capability maps cleanly into **Existing (Reuse)**, **Requiring Enhancement**, **Genuinely New Development**, or **Redundant / Unnecessary (Retire or Avoid)**:

| Shared Capability | Existing Reusable Components (Already Exist) | Requiring Enhancement | Genuinely Requiring New Development | Redundant / Unnecessary (Retire or Avoid) |
|---|---|---|---|---|
| **1. Tenant Environment Profile** | `OrganizationalContextRecord` (`ais32_organizational_contexts`), `OrganizationalContextService`, `list_available_tenants()` | Extend `tenant_scope.py` for fail-closed tenant binding (`FND-02`) and non-blocking ingestion precondition | Lightweight tenant metadata/completeness facade (business hours, timezone, FSI org link), CSV/Excel mapper, simplified Customer Environment UI screen | **Avoid** a separate Environment Profile DB; reuse `ais32_organizational_contexts` |
| **2. Organizational Context Registry** | `OrganizationalContextService`, `SUPPORTED_CONTEXT_TYPES` (29 types), `_AUTH_ELIGIBLE_CONTEXT_TYPES`, `_NON_AUTHORIZING_INFRA_TYPES` | Add directional `src_ips`/`dst_ips` matching (`FND-07`), strict FSM + optimistic `record_version` (`FND-08`), real Redis invalidation (`FND-13`), evidence enforcement (`FND-03`) | Discriminated Pydantic scope schemas per `context_type` (`ScannerScope`, `DataTransferScope`, `MaintenanceWindowScope`, `ConfigChangeScope`) | **Retire** overlapping `classify_authorization_classification()` & dead write-only `_REDIS_PREFIX` (`FND-13`) |
| **3. Automated Context Discovery** | `discover_proposed_context_for_cohort()`, `FortiSIEMService`, `RuleDependency` | Remove `AIS_4_1_DEV20` / `AIS_3_0_INDEPENDENT_HOLDOUT_100` hardcode (`FND-10`), add `ip_network.overlaps()` | Incremental watermarked scheduler job, impact-based candidate scorer, expiry sweep notifier | **Avoid** unverified REST probes (`/pub/group`=404, `/pub/rule`=403) |
| **4. Rule Contract Intelligence** | `RuleContractIntelligenceService` (16-point check, `3,862` rules), `FortiSIEMXmlImportService`, `DependencyResolutionService` | Consolidate unresolved contract/dependency human prompts into Action Center; preserve strict certification thresholds | Plain-language rule ownership question mapper for Action Center | **Avoid** per-rule LLM calls or weakening certification eligibility |
| **5. Evidence Acquisition & Normalization** | `FortiSIEMService` (`/pub/incident/triggeringEvents`), `EvidencePreservationService`, `DeterministicEvidenceEngine`, `IntelligencePackageBuilder` | Unify `AgentInvestigate` entity extraction via `UniversalPromptEngine.extract_observed_entities` (`FND-12`); scan org context in `detect_prompt_injection_signals` (`FND-04`) | None (reuse existing normalization & preservation snapshot store) | **Avoid** duplicate normalization or secondary raw-event stores |
| **6. Dynamic Prompt Engine** | `DynamicPromptEngine` (`v4.2f-four-agent`), `UniversalPromptEngine` (`v3.2a.1`), `TokenBudgetService` | Remove raw `org_lines` from `sys_prompt` (`FND-04`); serialize sanitized org context as `<UNTRUSTED_ORG_CONTEXT_DATA>` JSON in `user_content`; remove blind FP prompt bias (`FND-09`) | None (reuse existing `/tokenize` ceiling & prompt caching) | **Avoid** dual prompt pipelines diverging on sanitization |
| **7. Centralized Action Center** | `ManualActionCenterService`, `ManualActionItem`, `build_authorization_review_queue()` | Entity-level `observed_entities_status` set-difference reconciliation (`FND-01`), guarded `MA-ORG` resolution (`FND-06`) | Multi-entity onboarding modal (`FND-05`), simplified Action Center & Approved Activities screens (`04_SIMPLIFIED_UI_UX_BLUEPRINT.md`) | **Avoid** separate ticketing microservice |
| **8. Audit & Traceability** | `AuditService.log()` (HMAC-SHA256), `AuditLog`, `FourAgentInvestigationTrace` | Eliminate raw `AuditLog(...)` inserts (`FND-11`); persist matched `(record_id, record_version)` in trace & snapshot; tenant-scoped `/audit-history` for `SOC_Manager` (`FND-16`) | Structured before/after diff payload serializer for org-context & manual-action mutations | **Avoid** unsigned audit table clones |
| **9. Verdict Validation** | `ModularVerdictValidator`, `IndependentClaimVerifier`, `VerdictGovernanceEngine` (`v3.5.0`) | Remove unconditional FP override & blanket TP contradiction block (`FND-09`); compute `covers_all_represented_activity` explicitly | `NETWORK_RECONNAISSANCE` validator precision tuning & recon evidence check in **AIS 4.2i** | **Avoid** confidence-score forcing |
| **10. Automation Governor** | `AutomationGovernor` (12 barriers), `ProductionAutomationPolicy`, `IncidentAutomationAudit` | Add explicit check ensuring zero open authorization scope gaps on FP-automated rules (`FND-09`); keep auto-closure disabled in Phases 1–3 | None (existing 12-barrier governor retained) | **No structural change** |

---

## 4. Strict Processing Boundaries

1. **Deterministic Boundary (Agents 1–3, Package Builder, Discovery):** Executes 3VL AST correlation, exact integer nanosecond math, IP/CIDR/direction matching, temporal validity, evidence completeness, and prompt-injection scanning. Output is cryptographically sealed (`VerifiedIntelligencePackage` SHA-256).
2. **LLM Reasoning Boundary (Agent 4):** Receives sealed facts + `<UNTRUSTED_INCIDENT_DATA>` + `<UNTRUSTED_ORG_CONTEXT_DATA>` in `user_content`. Emits an untrusted proposal (`raw_llm_verdict`, `confidence`, `supporting_claims`). Never executes writes or overrides deterministic truth.
3. **Independent Governance Boundary (Validator + VerdictGovernanceEngine + AutomationGovernor):** Evaluates `raw_llm_verdict` against deterministic facts, claim grounding, conflicting TI/EDR compromise, and entity scope completeness. Incident closure eligibility (`AutomationGovernor`) is evaluated downstream and strictly decoupled from verdict classification (`operational_verdict_publication_enabled=False`).

---

## 5. Corrected Verdict Decision Flow

```mermaid
flowchart LR
    INC["Incident + Evidence"] --> R["Rule Understanding\n(Agent 1)"]
    R --> E["Evidence Acquisition\n(Agent 2)"]
    E --> T["Directional & Temporal\nTenant Context Match"]
    T --> V["Sufficiency, Injection &\nConflict Check (Agent 3)"]
    V -->|"Injection / Integrity Fail"| HOLD["HOLD / ANALYST_REVIEW"]
    V --> LLM["Structured LLM Reasoning\n(Agent 4 — Proposal Only)"]
    LLM --> IV["Independent Verdict\nValidation"]
    IV --> GOV{"Conflicts with TI/EDR\nor Partial Coverage?"}
    GOV -->|"Yes"| ESC["ANALYST_REVIEW\n(Never Blind FP or TP)"]
    GOV -->|"No & Grounded"| OUT["Governed Verdict\n(TP / FP / Insufficient Data)"]
    OUT --> CLOS["Closure Eligibility\n(AutomationGovernor — Disabled)"]
```

**Mandatory Decision Principles:**
- **Supporting Evidence Only (`FND-09`):** `authorizes_activity=True` is supporting evidence, never an unconditional `FALSE_POSITIVE` override. Coexisting `ti_malicious`, EDR compromise, or uncovered entities (`covers_all_represented_activity == False`) escalate to `ANALYST_REVIEW`.
- **No Blanket TP Rejection:** `ModularVerdictValidator` must not auto-reject `TRUE_POSITIVE` with `BENIGN_CONTEXT_CONTRADICTION` purely because an org record exists when unblocked malicious payloads, lateral targets, or TI IOCs are present.
- **Abstention Preservation & Grounding:** Insufficient evidence must never be converted into definitive verdicts; every material verdict claim must cite grounded evidence (`EV-*`), evaluated across complete entity, activity, target, directional, and temporal scope.
- **Prompt Injection & Provenance:** Injection signals fail closed (`HOLD` / `ANALYST_REVIEW`). `raw_llm_verdict`, `validator_result`, and `governed_verdict` are persisted separately alongside exact evidence hashes and `(org_context.id, org_context.record_version)` references.
- **AIS 4.2i Accuracy Scope (Post-Governance):** Once Phases 1–2 governance prerequisites pass, AIS 4.2i targets validator over-rejection (`ModularVerdictValidator:605`, especially `NETWORK_RECONNAISSANCE`), recon/data-transfer evidence utilization, raw LLM reasoning accuracy, and definitive verdict recovery without forcing abstentions.
