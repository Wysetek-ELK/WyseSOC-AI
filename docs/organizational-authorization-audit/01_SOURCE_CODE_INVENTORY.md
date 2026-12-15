# 01 — Source Code Inventory & Component Dependency Map

All files, symbols, line ranges, responsibilities, inputs/outputs, and security roles below were directly observed in the repository at commit `ec729fa9c10ebea7a0facb2c619db87fa70fbac9`.

---

## 1. Frontend Files & Components

| File | Symbol / Component | Line Range | Responsibility | Inputs / Outputs | Dependencies | Security / Governance Role |
|---|---|---:|---|---|---|---|
| [Ais32IntelligencePanel.tsx](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx) | `Ais32IntelligencePanel` | 1–2737 | Hosts `org_registry` workspace (`records`, `review_queue`, `audit` subviews) | Props: `variant`, `isAdmin`, `isViewer`, `selectedRuleCustomer` | `ais32Api`, `api.getAuditLogs` | Renders epistemic legend, filter/sort controls, confirmation modal (`authConfirmDialog`) |
| [Ais32IntelligencePanel.tsx](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx) | `handleCreateOrgContext` | 345–388 | Submits Add Context form to backend | Reads form state; sends `auto_approve: isAdmin` | `ais32Api.createOrgContext` | **Weakness (`FND-03`)**: sets `auto_approve: isAdmin` without evidence gate |
| [Ais32IntelligencePanel.tsx](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx) | `handleDecideOrg` | 390–406 | Inline single-row Approve/Reject/Revoke/Unknown in `records` tab | `recordId`, `action`, optional `decisionReasonById` | `ais32Api.decideOrgContext` | **Weakness (`FND-06`)**: bypasses `authConfirmDialog` |
| [Ais32IntelligencePanel.tsx](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx) | `handleConfirmAuthDecision` | 408–458 | Executes single or batch queue decision with `authConfirmEvidence` | Checks `needsExplicitEvidence` (`evText.length >= 3`) | `updateOrgContext`, `decideOrgContext`, `batchDecideOrgContext`, `reconcileManualActions` | Enforces 3-char UI check when evidence missing |
| [Ais32IntelligencePanel.tsx](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx) | `handlePrefillGapOnboarding` | 486–495 | Prefills Add Context form from Review Queue `AUTHORIZATION_GAP` item | Reads `qItem.tenant`, `authorization_type`, `observed_entities[0]`, `affected_rules` | React state setters | **Defect (`FND-05`)**: slices only `ents[0]`, drops `ents[1..6]`, leaves `newValue` empty |
| [Ais32IntelligencePanel.tsx](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx) | `Review Queue JSX & Modal` | 2188–2732 | Filters, groups, batch selects, previews evidence, edits scope, opens modal | `reviewQueueItems`, `selectedQueueRecordIds`, `authConfirmDialog` | `handleSaveQueueScopeEdit`, `handlePrefillGapOnboarding` | Gates batch selection with `recId && q.batch_approvable && isAdmin && !isViewer` |
| [ManualActionCenterPanel.tsx](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/ManualActionCenterPanel.tsx) | `ManualActionCenterPanel` | 1–357 | Centralized Manual Action Center showing `MA-ORG-*` tasks | `isAdmin`, `userCustomer`, `onNavigateTarget` | `ais32Api.listManualActions`, `reconcileManualActions`, `resolveManualAction` | Displays workflow buckets and direct navigation |
| [agent-intelligence-studio/page.tsx](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/app/agent-intelligence-studio/page.tsx) | `AgentIntelligenceStudioPage` | 51–5535 | Landing tabs (`manual_actions`, `organizational_intelligence`), role derivation | `currentUser?.role` (`isViewer`, `isAdmin`) | `AdminRouteGuard`, `Ais32IntelligencePanel`, `ManualActionCenterPanel` | Route-level RBAC guard & tab navigation |
| [api.ts](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/lib/api.ts) | `ais32Api` | 5110–5200, 5460–5475 | HTTP client wrappers for `/ais32/org-context*` and `/ais32/manual-actions*` | JSON payloads via `fetchWithAuth` | Backend `/api/v1/ais32/*` | Attaches cookie/Bearer auth headers |

---

## 2. Backend Routers, Models, RBAC & Tenancy

| File | Symbol / Class | Line Range | Responsibility | Inputs / Outputs | Dependencies | Security / Governance Role |
|---|---|---:|---|---|---|---|
| [deps.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/deps.py) | `get_current_user`, `require_role` | 16–108 | JWT/cookie authentication, revocation check, role enforcement | HTTP request -> `User` | `TokenRevocationService`, `User` | Defines `require_admin` (`["Administrator", "SuperAdmin"]`), `require_analyst` |
| [tenant_scope.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/tenant_scope.py) | `effective_tenant_scope`, `enforce_customer_access` | 20–109 | Resolves tenant boundary per user | `User` -> `Optional[str]` | `User.role`, `User.customer` | **Weakness (`FND-02`)**: returns `None` (unrestricted) if non-admin `user.customer` is empty/null |
| [ais32_intelligence.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/models/ais32_intelligence.py) | `OrganizationalContextRecord` | 75–110 | SQLAlchemy ORM table `ais32_organizational_contexts` | `customer`, `context_type`, `dedup_hash`, `approval_status`, `verification_status`, `valid_from/until`, `metadata_json` | PostgreSQL / SQLite | Unique key `(customer, context_type, dedup_hash)` |
| [ais32_intelligence.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/models/ais32_intelligence.py) | `ManualActionItem` | 233–273 | SQLAlchemy ORM table `manual_action_items` | `(customer, dedup_key)` unique; `category`, `status`, `metadata_json` | `utc_now` | Tracks `MA-ORG-*` open / auto-resolved items |
| [audit.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/models/audit.py) | `AuditLog` | 10–24 | Audit trail table `audit_logs` | `user_id`, `username`, `action`, `resource_type`, `resource_id`, `details`, `signature`, `key_id` | PostgreSQL / SQLite | Supports HMAC integrity verification |
| [user.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/models/user.py) | `User` | 10–24 | User account model | `role`, `customer`, `is_active` | Auth & RBAC | Tenant assignment stored in nullable `customer` |
| [ais32_intelligence.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/ais32_intelligence.py) | `/org-context*` & `/manual-actions*` routers | 83–123, 740–1057, 1754–1814 | HTTP API surface for org context CRUD, queue, batch, discovery, checklist, audit, manual actions | Pydantic models -> JSON responses | `OrganizationalContextService`, `ManualActionCenterService`, `CacheService` | Applies `require_admin` / `require_analyst` / `get_current_active_user` and inline `customer` checks |

---

## 3. Core Services, AI Pipeline & Governance

| File | Symbol / Class | Line Range | Responsibility | Inputs / Outputs | Dependencies | Security / Governance Role |
|---|---|---:|---|---|---|---|
| [organizational_context_service.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py) | `OrganizationalContextService` & helpers | 1–1802 | Discovery, CRUD, classification, approval/batch, review queue, overlap check, runtime matching (`resolve_relevant_context`), checklist | DB session + entities -> matched records / auth state | `AuditLog`, `ManualActionCenterService`, `dependency_resolution_service`, `redis` | Central policy store & runtime lookup engine |
| [manual_action_center_service.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py) | `ManualActionCenterService` | 82–844 | Generates & auto-resolves 7 manual task categories including `ORGANIZATIONAL_AUTHORIZATION` | DB + `OrganizationalContextRecord` + cohort discovery -> `ManualActionItem` | `OrganizationalContextService`, `effective_tenant_scope` | **Defect (`FND-01`)**: `_is_scope_authorized` resolves multi-entity gaps prematurely |
| [cache_service.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/cache_service.py) | `CacheService` | 19–97 | Read-through Redis JSON cache for dashboards & overview | Key namespace -> cached dict / prefix invalidation | `settings.REDIS_URL` | Invoked by API router after mutations |
| [dependency_resolution_service.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/dependency_resolution_service.py) | `normalize_tenant_scope`, `is_valid_tenant_scope` | 100–120 | Validates tenant scope tokens | Raw tenant -> `(normalized, valid_bool)` | `_AMBIGUOUS_TENANT_TOKENS` | Used by `resolve_relevant_context` to quarantine invalid tenants |
| [agent_understand.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/agents/agent_understand.py) | `AgentUnderstand`, `ARCHETYPE_ORG_CONTEXT_MAP` | 255–330 | Maps rule archetype to required org context types | Incident + Rule + Contract -> `UnderstandRequirementsContract` | `VerdictSemanticsEngine` | Declares `organizational_context_requirements` |
| [agent_investigate.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/agents/agent_investigate.py) | `AgentInvestigate` | 540–821 | Collects events, deps, and tenant-scoped org context for Four-Agent run | Requirements -> `InvestigationEvidenceBundle` | `OrganizationalContextService.resolve_relevant_context` | **Weakness (`FND-12`)**: omits `domains`/`processes`/`activities`/`dst_ips` |
| [agent_verify.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/agents/agent_verify.py) | `AgentVerify` | 210–330 | Evaluates 10 verification dimensions including `ORGANIZATIONAL_AUTHORIZATION` | `InvestigationEvidenceBundle` -> verified context | `EvidenceSufficiencyEngine` | Computes `VerificationState` |
| [agent_analyze.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/agents/agent_analyze.py) | `AgentAnalyze` | 160–319 | Invokes LLM via `DynamicPromptEngine` & validates response schema | Prompt -> `AgentAnalyzeOutput` | `DynamicPromptEngine`, `UniversalPromptEngine` | Attaches `authorization_assessment` |
| [orchestrator.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/agents/orchestrator.py) | `FourAgentOrchestrator` | 290–591 | Coordinates Agents 1–4 + Stage 5 Governance + trace persistence | Incident + Rule -> `FourAgentWorkflowResult` | `ModularVerdictValidator`, `VerdictGovernanceEngine`, `Trustworthiness` | Keeps `operational_publication_enabled` flag & saves `FourAgentInvestigationTrace` |
| [universal_prompt_engine.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/universal_prompt_engine.py) | `UniversalPromptEngine` | 706–1530 | Entity extraction & prompt composition (`sys_prompt` + `user_content`) | `org_context` -> prompt text & token audit | `EvidenceSufficiencyEngine`, `IntelligencePackageBuilder` | **Defect (`FND-04`)**: unescaped interpolation into `sys_prompt` & `user_content` |
| [dynamic_prompt_engine.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/agents/dynamic_prompt_engine.py) | `DynamicPromptEngine` | 370–470 | Wraps `UniversalPromptEngine.compose_prompt` with versioned rule headers | `evidence_bundle.organizational_context` -> final prompts | `UniversalPromptEngine`, `ModelTokenizerService` | Preserves 8192 token ceiling |
| [intelligence_package_builder.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/intelligence_package_builder.py) | `IntelligencePackageBuilder`, `detect_prompt_injection_signals` | 41–420 | Builds SHA-256 sealed `VerifiedIntelligencePackage`; scans logs/rules for injection | Raw events + rule + `org_context` -> sealed package | `canonical_sha256` | **Gap (`FND-04`)**: skips `organizational_context` strings during injection scan |
| [evidence_sufficiency_engine.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/evidence_sufficiency_engine.py) | `EvidenceSufficiencyEngine.assess_pre_llm_sufficiency` | 640–780 | Determines whether authorization is material (`auth_material`) and blocks/permits | `org_context`, `norm_result` -> sufficiency state | `classify_authorization_state` | Prevents missing auth on non-auth rules from causing abstention |
| [modular_verdict_validator.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/modular_verdict_validator.py) | `ModularVerdictValidator.validate` | 480–1430 | Deterministic guardrail validation on TP/FP proposals | `proposed_verdict`, `org_context`, grounded claims -> `ValidationResult` | `VerdictSemanticsEngine`, `_HIGH_RISK_CLAIM_PATTERNS` | Rejects TP if `has_org_auth` in certain archetypes (`FND-09`) |
| [verdict_governance_engine.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/verdict_governance_engine.py) | `IndependentClaimVerifier`, `VerdictGovernanceEngine.govern` | 35–740 | Independent verdict decision (`ACCEPT`/`REPAIR`/`REPLACE`/`HOLD`) | `VerifiedIntelligencePackage`, `llm_response`, `validator_result` | `GovernedClassification` | **Defect (`FND-09`)**: unconditional `FALSE_POSITIVE` at lines 503–505 |
| [verdict_trustworthiness_engine.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/verdict_trustworthiness_engine.py) | `VerdictTrustworthinessEngine.reconcile_verdict_layers` | 241–390 | Reconciles raw/validated/effective advisory verdicts & calibrator | `validation_result`, `trust_result`, `org_context` -> advisory response | `EvidenceConfidenceCalibrator` | Sets `automation_eligibility = "DISABLED_AIS32_ADVISORY_ONLY"`, `auto_incident_closure_allowed = False` |
| [verdict_pipeline.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/verdict_pipeline.py) | `run_verdict_pipeline` | 720–1850 | Single-incident live/eval verdict pipeline; builds deterministic cache key `ctx_ver` | `Incident`, `Rule` -> `VerdictPipelineResult` | `OrganizationalContextService`, `DeterministicCacheService` | Binds `org_context` into cache hash |
| [automation_governor.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/automation_governor.py) | `AutomationGovernor` | 21–458 | 12-barrier safety gate before `FortiSIEMService.close_incident_in_fortisiem` | `incident_id`, `rule_identifier`, `customer` -> closure decision | `RuleLearningProfile`, `ProductionAutomationPolicy`, `IncidentAutomationAudit` | Blocks live closure unless all 12 barriers & `dry_run=False` pass |
| [audit_service.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/audit_service.py) + [audit.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/audit.py) | `AuditService`, `list_audit_logs` | 1–124 / 1–65 | Cryptographic HMAC signing & admin-only query of `AuditLog` | Event metadata -> signed `AuditLog` | `settings.AUDIT_SIGNING_KEY` | **Gap (`FND-11`)**: bypassed by direct ORM inserts in `OrganizationalContextService` |

---

## 4. End-to-End Component Dependency Map

```mermaid
flowchart TB
  UI[Ais32IntelligencePanel.tsx\nRegistry & Review Queue & Modal] --> API[api.ts: ais32Api]
  MAC_UI[ManualActionCenterPanel.tsx] --> API
  API --> ROUTER[/api/v1/ais32 Router\nais32_intelligence.py/]
  ROUTER --> RBAC[deps.py + tenant_scope.py]
  ROUTER --> OCS[OrganizationalContextService]
  ROUTER --> MAC[ManualActionCenterService]
  OCS --> DB_ORG[(PostgreSQL: ais32_organizational_contexts)]
  OCS --> DB_AUD[(PostgreSQL: audit_logs)]
  MAC --> DB_MAC[(PostgreSQL: manual_action_items)]
  MAC --> OCS
  PIPELINE[verdict_pipeline.py / ais32_benchmark_service.py] --> OCS
  AGENTS[AgentUnderstand -> AgentInvestigate -> AgentVerify -> AgentAnalyze] --> OCS
  AGENTS --> DPE[DynamicPromptEngine -> UniversalPromptEngine]
  DPE --> IPB[IntelligencePackageBuilder]
  AGENTS --> ORCH[FourAgentOrchestrator]
  ORCH --> VAL[ModularVerdictValidator]
  ORCH --> GOV[VerdictGovernanceEngine]
  GOV --> TRUST[VerdictTrustworthinessEngine]
  TRUST -->|Advisory Only: auto_incident_closure_allowed=False| PIPE_OUT[Advisory Output]
  GOV_AUT[rule_learning.py / execute_governed_automation_decision] --> AUT_GOV[AutomationGovernor 12 Barriers]
  AUT_GOV -->|dry_run=False + All 12 Pass| FSI_CLOSE[FortiSIEMService.close_incident_in_fortisiem]
```
