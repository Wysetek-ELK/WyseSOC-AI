# Verdictum AI — Enterprise Production Architecture (AIS 4.0)

> **Organization:** Wysetek Systems Technologists Pvt. Ltd.  
> **Companion Document To:** [CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md](CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md) (`doc-9`)  
> **Classification:** `IMPLEMENTED_AND_VERIFIED` (Enterprise Engineering) | `BLOCKED_EXTERNAL_ACCESS` (FortiSIEM Supervisor `VAI-45` / Empirical Pilot Certification)

---

## 1. Executive Summary & Architectural Mission

AIS 4.0 transforms Verdictum AI (`SOC-AI-Agent`) from an intelligence-validated prototype into a hardened, scalable, maintainable, and intuitive multi-tenant enterprise SOC platform while **preserving every AIS 3.x / 3.6a deterministic and verdict governance invariant bit-for-bit**.

### Verified Separation of Readiness States

| Track | Status | Evidence & Scope |
|---|---|---|
| **Enterprise Production Engineering (AIS 4.0)** | **PASS / VERIFIED (Local Staging)** | AAA/JWT revocation & refresh rotation (`VAI-7`), brute-force lockout, centralized RBAC & tenant isolation (`tenant_scope.py`), security headers + `X-Request-ID`, Mig `024` composite indexes, N+1 bulk elimination (`7,724 -> 2` SQL queries), Redis read-through caching, Celery Beat maintenance schedule (`VAI-21`), `backup_db.sh` `pg_dump -Fc` + SHA-256, `VAI-17` dead-code removal, and SOC Analyst UI simplification. |
| **Empirical Intelligence Acceptance (`K03`–`K08`, `K13`, `K20`)** | **BLOCKED (Honest NO-GO)** | FortiSIEM Supervisor (`172.26.26.31`) access remains unavailable (`VAI-45`, `0/8` priority `PH_SYS_*` dependencies resolved). Protected Pilot (`AIS_3_3_PILOT_COHORT`, 40 incidents) remains frozen & unexecuted (`0/40` `GT-3` certifications). |
| **Server 2 GPU Constraints** | **PRESERVED / UNCHANGED** | `verdictum-cortex-01` (`Qwen/Qwen3-14B-AWQ`, `max_model_len=8192`) remained untouched throughout AIS 4.0 (`VAI-4`/`VAI-5` mTLS proxy & DCGM telemetry deferred pending Server 2 maintenance authorization). |

---

## 2. Target Enterprise Architecture Diagram

```mermaid
flowchart LR
    subgraph Client[Browser Client - Next.js 16.4.5 App Router]
        SOC[SOC Analyst / Viewer - Role-Gated Nav + Sentinel]
        ADM[Platform Admin - Studio, Simulation & Infra]
        COOK[HttpOnly Cookies Only - Zero localStorage JWT]
    end

    subgraph Edge[Ingress & Security Middleware]
        NGINX[Nginx Reverse Proxy - TLS Termination]
        SEC[RequestContextAndSecurityMiddleware - X-Request-ID & Security Headers]
        ENV[Standardized Error Envelope]
    end

    subgraph AAA[Enterprise AAA & Multi-Tenant Layer]
        AUTH[Auth Router - Login Lockout, Sliding Refresh Rotation, Logout Revoke]
        TREV[TokenRevocationService - jti, iat_ts, iss, aud, token_invalid_before]
        TSCOPE[TenantScope - customer & organization_scope Isolation + RBAC]
    end

    subgraph Core[Preserved AIS 3.6a Intelligence Core]
        DET[DeterministicRuleEngine v3.6.0 - 3VL, CIDR/Range, Nested Group@]
        PKG[VerifiedIntelligencePackage Builder - SHA-256 + Tenant/Snapshot Hash]
        GOV[VerdictGovernanceEngine v3.5.0 - ACCEPT / REPAIR / REPLACE / HOLD]
        S2[(Server 2 - Qwen/Qwen3-14B-AWQ Unchanged)]
    end

    subgraph Data[PostgreSQL 16 + Redis + Celery]
        PG[(PostgreSQL - Mig 024 Composite Indexes + revoked_tokens)]
        RED[(Redis - ais40:auth:* & ais40:cache:* Prefixes)]
        BEAT[Celery Beat - 15m maintenance cleanup]
    end

    SOC --> COOK --> NGINX --> SEC
    ADM --> COOK
    SEC --> AUTH --> TREV
    SEC --> TSCOPE --> Core
    TSCOPE --> Data
    DET --> PKG --> S2 --> GOV --> PG
    TREV --> RED
    TREV --> PG
    BEAT --> RED
    BEAT --> PG
```

---

## 3. Authentication, Authorization & Accounting (AAA) Sequence

```mermaid
sequenceDiagram
    participant U as Browser Client
    participant API as FastAPI Auth/Deps
    participant RED as Redis (ais40:auth:*)
    participant PG as PostgreSQL (users, revoked_tokens, audit_logs)

    U->>API: POST /api/auth/login (username, password)
    API->>RED: Check login_fail lockout counter
    alt Lockout active (>=5 fails / 300s)
        API->>PG: HMAC AuditLog (LOGIN_LOCKED)
        API-->>U: 429 Too Many Requests + Retry-After
    else Credentials valid & is_active=true
        API-->>U: 200 OK + Set-Cookie(ai_verdict_session, ai_verdict_refresh, HttpOnly)
        API->>PG: HMAC AuditLog (LOGIN_SUCCESS)
    end

    U->>API: GET /api/dashboard/metrics (HttpOnly Cookie)
    API->>API: Verify JWT exp, iss, aud, token_type='access'
    API->>RED: Check revoked:{jti} + iat_ts < token_invalid_before
    API-->>U: 200 OK (or 401 -> Frontend single-flight POST /api/auth/refresh)

    U->>API: POST /api/auth/refresh (ai_verdict_refresh Cookie)
    API->>PG: Revoke old refresh jti (ROTATED)
    API-->>U: New access + refresh HttpOnly Cookies + AuditLog(TOKEN_REFRESHED)

    U->>API: POST /api/auth/logout
    API->>RED: Set revoked:{access_jti} & revoked:{refresh_jti}
    API->>PG: Insert RevokedToken + Clear Cookies + AuditLog(LOGOUT)
```

---

## 4. Multi-Tenant Isolation & RBAC Enforcement Matrix

Centralized in [`backend/app/services/tenant_scope.py`](../../backend/app/services/tenant_scope.py):

| Surface / Endpoint Group | Unauthenticated | Read-Only Viewer (Scoped) | SOC Analyst (Scoped) | Platform Administrator |
|---|---|---|---|---|
| `/api/auth/login`, `/api/auth/refresh` | Rate-limited / Lockout | Allowed | Allowed | Allowed |
| `/api/audit` | `401` | `403 Forbidden` | `403 Forbidden` | Global HMAC-verified audit read |
| `/api/dashboard/metrics` | `401` | Scoped to `user.customer` (`Incident`, `Rule`, `ImportJob`, `GT`) | Scoped to `user.customer` | Global visibility |
| `/api/investigations/*` & `/by-incident/{id}` | `401` | Read own tenant only (`403` cross-tenant IDOR) | Read/Submit own tenant only (`403` cross-tenant) | Global oversight |
| `/api/incidents/*`, `/api/verdict-intelligence/*` | `401` | Own tenant read (`403` mutations) | Own tenant read/triage (`403` cross-tenant) | Global access |
| `/api/rules/*`, `/api/ais32/contracts*`, `/overview` | `401` | `GLOBAL` + own `organization_scope` | `GLOBAL` + own `organization_scope` | All tenants + XML import/reparse |
| `/api/learning/*`, `/api/tokens/analytics`, `/api/telemetry/timeline`, `/api/imports/*`, `/api/dry-run/*`, `/api/evaluations/*`, `/api/pilot/*` | `401` | Filtered strictly via `Incident.customer` / uploader customer | Filtered strictly via `Incident.customer` / uploader customer | Global visibility + controls |

---

## 5. Database Indexing, Query Optimization & Redis Cache Topology

```mermaid
flowchart TB
    REQ[Scoped API Request] --> KEY[CacheService.build_key namespace, tenant_scope]
    KEY -->|Cache Hit| RET[JSON Response <5ms]
    KEY -->|Cache Miss| SQL[Indexed SQL Query - Mig 024]
    SQL --> SET[Redis setex TTL=30s..60s]
    SET --> RET

    MUT[Write / Import / Dep Resolve / Verdict] --> INV[CacheService.invalidate_prefix ais40:cache:*]
```

### Migration `024_ais40_perf_and_aaa_indexes` Highlights
1. **Non-destructive Security Tables/Columns:** `revoked_tokens` (`jti` unique, `user_id`, `expires_at`) and nullable `users.token_invalid_before`.
2. **Targeted Composite Indexes:**
   - `ix_incidents_customer_created_at (customer, created_at)`
   - `ix_incidents_rule_severity (rule_id, severity)`
   - `ix_investigations_status_updated_at (status, updated_at)`
   - `ix_rules_scope_parse_status (organization_scope, parse_status)`
   - `ix_audit_logs_created_action (created_at, action)`
   - `ix_rule_deps_siem_scope_status (siem_instance_id, organization_scope, status)`
   - `ix_ais32_exec_mode_prov_status_created (mode, gpu_provenance, execution_status, created_at)`
3. **Eliminated N+1 Bottlenecks:**
   - `RuleIntelligenceEngine.get_or_build_contracts_bulk()` reduces `/api/ais32/overview` & `/contracts` contract/snapshot loading across 3,862 rules from **7,724 sequential queries down to 2 bulk queries** (verified by `test_bulk_contracts_prefetch_eliminates_n_plus_1_queries`).
   - `DashboardService` & `/api/rules/stats` project aggregate SQL columns rather than hydrating full XML blobs, backed by tenant-isolated Redis caches.
   - `ReviewOrchestrator.ensure_all_incidents_have_investigations()` uses indexed `LEFT OUTER JOIN ... WHERE Investigation.id IS NULL`.

---

## 6. Frontend Role-Gated Navigation & Copilot UX Flow

```mermaid
flowchart TD
    LOGIN[Login - Cookie Only HttpOnly Auth] --> ROLE{User Role?}
    ROLE -->|SOC Analyst / Viewer| SOCNAV[Streamlined SOC Nav - 9 Items]
    SOCNAV --> OV[Mission Control + 4 Quick Actions]
    SOCNAV --> TRIAGE[AI Triage Workbench]
    SOCNAV --> REV[Human Review Queue - Double-Blind]
    SOCNAV --> CHAT[Verdictum Sentinel - Smart Scroll + Jump to Latest]
    ROLE -->|Administrator| ADMNAV[Full Navigation - 14 Items + ServerMonitor]
```

- **Removed Dead / Shadowed Code (`VAI-17`):** Deleted 13 shadowed legacy route files (redirects preserved cleanly in `next.config.ts`) and 7 unused SVGs/components (`PhasePlaceholder.tsx`, `CompactGovernancePanels.tsx`, template SVGs), shrinking Next.js compiled routes cleanly from 32 to 21 verified production routes.
- **Sentinel Copilot Smart Scroll:** Replaced unconditional auto-scroll on SSE chunk updates with `chatViewportRef` / `isNearBottomRef` threshold tracking (`<= 80px`), keeping users' manual scroll position steady while reading history and offering a one-click `Jump to latest` control.

---

## 7. Preserved Intelligence Boundaries & Remaining External Dependencies

All AIS 3.6a safeguards (`EVALUATOR_VERSION=3.6.0`, `GOVERNANCE_POLICY_VERSION=3.5.0`, immutable `rule_versions`, `AIS_3_3_PILOT_COHORT`, `HistoricalGroundTruth` separation, `MODULAR_VERDICT_VALIDATOR`) remain intact. External actions requiring owner or maintenance windows remain explicitly separated:
- `VAI-45` (`BLOCKED_EXTERNAL_ACCESS`): Extract 8 priority FortiSIEM Supervisor `PH_SYS_*` group/CMDB definitions (`0/8` resolved).
- `VAI-4` / `VAI-5`: Server 2 mTLS ingress proxy & NVML/DCGM telemetry export (Server 2 modification prohibited in AIS 4.0).
- `VAI-6`: Schedule cron/off-host storage mount for `deployment/scripts/backup_db.sh`.
- `VAI-19`: Remaining pre-existing legacy TypeScript `no-explicit-any` & `set-state-in-effect` cleanups across untouched frontend screens (all AIS 4.0 / 4.0a modified UI files achieve 0 new errors).

---

## 8. AIS 4.0a Production Closeout Incremental Additions (2026-12-01)

- **AAA & Cross-Tenant Hardening:** Atomic `TokenRevocationService.revoke_token()` (Redis `SET NX` + SQLAlchemy savepoint) prevents concurrent refresh race conditions; `incidents.py` (`/model-payload`, `/ai-verdict`), `chat.py` (`incident_id` prompt attachment), `rule_learning.py`, and `prompts.py` enforce strict tenant boundaries.
- **SAST & Secret Closeout:** Replaced hardcoded non-prod `SECRET_KEY` literal with process-ephemeral `secrets.token_urlsafe(36)`, removed `curl | sh` / `curl | bash` installer pipes, replaced `shell=True` in E2E spawns, and switched `distributed_lock.py` to `register_script()` (`EVALSHA`).
- **UI Security & Hydration:** Added `<AdminRouteGuard>` across all 5 `adminOnly` routes, fixed React hydration mismatch `#418` in `AppContext.tsx`, gated `governance-access` admin fetches, and added read-only `GET /api/system/servers/architecture-docs` (`doc-9`/`doc-10`) in `/admin-guide?mode=architecture`.
- **Documentation & DR Governance:** Consolidated repository documentation under `docs/` (`docs/INDEX.md`, `docs/DOCUMENTATION_MANIFEST.json`), added `deployment/scripts/verify_restore_db.sh`, and executed isolated restore + `24/24` authenticated Chrome CDP E2E acceptance. Server 1 HTTPS (`443`), live Server 1 `pg_restore`, external backup destination, and FortiSIEM Supervisor (`172.26.26.31`) remain open owner/infra items.
