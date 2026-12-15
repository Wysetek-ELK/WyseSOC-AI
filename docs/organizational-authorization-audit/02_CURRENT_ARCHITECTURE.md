# 02 — Current Architecture & Trust Boundaries

---

## 1. Architectural Layers & Data Stores

1. **Authoritative Persistence Layer ([`backend/app/models/ais32_intelligence.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/models/ais32_intelligence.py#L75-L110)):**
   - `OrganizationalContextRecord` (`ais32_organizational_contexts`) is the single authoritative database table. Records carry `(customer, context_type, dedup_hash)` uniqueness, explicit `verification_status` and `approval_status`, `valid_from`/`valid_until` temporal bounds, `record_version`, and flexible `metadata_json`.
   - `ManualActionItem` (`manual_action_items`, lines 233–273) consolidates unresolved onboarding gaps and pending proposals per `(customer, dedup_key)`.
   - `AuditLog` (`audit_logs`, [`audit.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/models/audit.py#L10-L24)) captures administrative mutations.
2. **Cache Layer:**
   - `OrganizationalContextService._REDIS_PREFIX` (`"ais32:org_ctx"`, line 246) defines `invalidate_tenant_cache(customer)` (lines 257–265), deleting `{prefix}:{cust}:approved`, **but no method in `OrganizationalContextService` reads from Redis**—runtime lookups query PostgreSQL directly.
   - `CacheService` ([`cache_service.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/cache_service.py#L89-L91)) invalidates `ais40:cache:rules_stats` and `ais40:cache:ais32_overview` after mutations.
   - `DeterministicCacheService` in [`verdict_pipeline.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/verdict_pipeline.py#L821-L850) hashes the live `org_context` dictionary into `ctx_ver` inside the cache key, preventing stale cached intelligence packages after org-context changes.
3. **API & RBAC Control Plane ([`ais32_intelligence.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/ais32_intelligence.py#L740-L1057)):**
   - Read routes (`/org-context`, `/org-context/types`, `/org-context/review-queue`, `/org-context/verification-checklist`) use `get_current_active_user`.
   - Creation/import routes (`POST /org-context`, `POST /org-context/import`) use `require_analyst` (`Administrator`, `SuperAdmin`, `SOC_Manager`, `SOC Analyst`).
   - Mutating approval/discovery/edit routes (`/discover`, `/batch-decision`, `/{id}/decision`, `PATCH /{id}`, `/{id}/audit-history`) require `require_admin` (`Administrator`, `SuperAdmin`).
4. **AI Reasoning & Independent Governance Plane:**
   - `AgentInvestigate` ([`agent_investigate.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/agents/agent_investigate.py#L643-L650)), `verdict_pipeline.py` (line 746), and `ais32_benchmark_service.py` (line 746) query `OrganizationalContextService.resolve_relevant_context` strictly for verified, approved, non-expired records scoped to the incident's tenant.
   - Outputs flow into `UniversalPromptEngine` -> LLM -> `ModularVerdictValidator` -> `VerdictGovernanceEngine` -> `VerdictTrustworthinessEngine`.

---

## 2. Trust Boundary Map

```mermaid
flowchart LR
  subgraph TB1[Trust Boundary 1: Untrusted Telemetry & External Feeds]
    SIEM[FortiSIEM Logs / CMDB / Raw Events]
  end

  subgraph TB2[Trust Boundary 2: Discovery & Gap Consolidation - PROPOSED Only]
    DISC[discover_proposed_context_for_cohort]
    MAC_R[ManualActionCenterService.reconcile_actions]
  end

  subgraph TB3[Trust Boundary 3: Human Administration UI & HTTP API]
    UI[Ais32IntelligencePanel / Studio]
    API[FastAPI /api/v1/ais32/org-context*]
  end

  subgraph TB4[Trust Boundary 4: Authoritative Org Context Store]
    DB[(ais32_organizational_contexts)]
  end

  subgraph TB5[Trust Boundary 5: Untrusted LLM Prompt Context vs Deterministic Governance]
    PROMPT[DynamicPromptEngine / UniversalPromptEngine]
    LLM[Qwen3-14B-AWQ]
    GOV[ModularVerdictValidator & VerdictGovernanceEngine]
  end

  subgraph TB6[Trust Boundary 6: Operational SIEM Write-Back]
    AUT[AutomationGovernor - 12 Barriers]
  end

  SIEM -->|Unverified Telemetry| DISC
  DISC -->|PENDING / PROPOSED Only| DB
  MAC_R -->|Unonboarded Gap Item| DB
  UI -->|FND-03 auto_approve / FND-02 NULL customer / FND-05 ents 0 only| API
  API -->|FND-06 Weak Evidence Check| DB
  DB -->|VERIFIED + APPROVED Tenant-Isolated| PROMPT
  PROMPT -->|FND-04 Unescaped strings in sys_prompt| LLM
  LLM -->|Proposed Verdict| GOV
  DB -->|authorizes_activity=True -> FND-09 Force FP| GOV
  GOV -->|Advisory Output Only| AUT
```

---

## 3. Confirmed Trust Boundary Breakdowns

| Boundary | Intended Rule | Actual Source Behaviour | Finding |
|---|---|---|---|
| TB1 -> TB2 | Telemetry & CMDB never become active authorization | Enforced in discovery (`auto_approve=False`, `PROPOSED`), **except** `ManualActionCenterService` prematurely marks multi-entity gaps `AUTO_RESOLVED` on single-record approval | `FND-01` |
| TB3 -> TB4 | Strict tenant scoping for non-admin users | Non-admins with `customer=None` or `"DEFAULT"` pass `user_cust != "DEFAULT"` guards and read/create across all tenants | `FND-02` |
| TB3 -> TB4 | Explicit authorization requires verified supporting evidence before approval | `auto_approve=True` bypasses all evidence checks; manual approval skips evidence unless `source_system` starts with `AUTO_DISCOVERY` | `FND-03`, `FND-06` |
| TB4 -> TB5 | Org context must not alter system instructions | Strings stored in DB (`context_value`, `match_pattern`, `scope_limitation`) are interpolated verbatim into `sys_prompt` without sanitization or XML/tag fencing | `FND-04` |
| TB4 -> TB5 | Authorization informs evaluation without blindly overriding threat evidence | `VerdictGovernanceEngine` overrides directly to `FALSE_POSITIVE` when `has_verified_exception and covers_represented` (`covers_all_represented_activity` defaults to `has_verified_exception`) without weighing coexisting threat intel | `FND-09` |
