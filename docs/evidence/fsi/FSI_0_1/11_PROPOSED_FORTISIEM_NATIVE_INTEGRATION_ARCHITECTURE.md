# 11 — Proposed FortiSIEM Native Integration Architecture

- **Phase:** `FSI 0.1` (Architecture Proposal Only — **NO** production implementation in this phase)
- **Date:** 2026-11-30
- **Topology Constraint:** Preserves existing **Two-Server Native Linux Topology** (Server 1 `verdictum-core-01` + Server 2 `verdictum-cortex-01`). Introduces **zero** Kubernetes clusters, **zero** new databases (uses existing PostgreSQL + Redis), **zero** new message brokers (uses existing Celery + Redis), and **zero** microservices.

---

## 1. End-to-End Integration Architecture (`PROPOSED`)

```mermaid
flowchart TD
    SUP["FortiSIEM 7.6.0 Supervisor (HTTPS Read-Only API)"] --> AUTH["Auth Provider (OAuth2 Client Credentials / TLS CA Verify)"]
    AUTH --> DISC["API Capability Discovery & Health Probe"]
    DISC --> CONN["Modular FortiSIEM Connector (Server 1)"]

    subgraph CONN_MODS[FortiSIEM Connector Modules]
        INC_C["Incident Retrieval Client"]
        EVT_C["Event Retrieval Client (triggeringEvents + v2 structured)"]
        RULE_C["Rule Sync Client (Public API or Controlled XML Import)"]
        CMDB_C["CMDB & Watchlist/Lookup Context Client"]
    end

    CONN --> CONN_MODS
    CONN_MODS --> NORM["Evidence Normalization & XXE/Prompt-Injection Sanitization"]

    NORM --> INC_REPO["incidents (PostgreSQL)"]
    NORM --> EVT_REPO["incident_events (PostgreSQL)"]
    NORM --> REG_REPO["Versioned Rule Registry (PostgreSQL)"]
    NORM --> CTX_REPO["Asset & Org Context (PostgreSQL + Redis Cache)"]

    INC_REPO --> ASM["Incident Evidence Assembly & Package Builder"]
    EVT_REPO --> ASM
    REG_REPO --> ASM
    CTX_REPO --> ASM

    ASM --> DET["Deterministic Evidence & 3VL Rule Engine"]
    DET --> LLM["Local LLM Intelligence (Server 2 Qwen3-14B-AWQ)"]
    DET --> GOV["Independent Verdict Governance (ACCEPT / REPAIR / REPLACE / HOLD)"]
    LLM --> GOV
    GOV --> PUB["Verdict Publication Safety (Shadow / Advisory / Autonomous)"]
    PUB --> UI["SOC Analyst Workspace (Next.js)"]
```

---

## 2. Modular Component Responsibilities

1. **Connector Boundary (`backend/app/services/connectors/fortisiem/` — future refactor of `fortisiem_service.py`):**
   - **Authentication Provider:** Manages OAuth 2.0 Client Credentials token acquisition (`/phoenix/rest/pub/security/oauth/token`), in-memory/Redis encrypted token caching with pre-expiry refresh (`expires_in - 60s`), and strict TLS CA verification (`verify=True` with admin-uploaded CA bundle).
   - **API Capability Discovery:** Probes `/phoenix/rest/query/cmdb/schema` (and FNDN-verified endpoints) at onboarding/health-check to record supported capabilities (`CMDB_RULE_METADATA`, `CMDB_RULE_XML`, `EVENTS_V2_STRUCTURED`, `OAUTH2`) without guessing paths at triage time.
   - **Incident & Event Retrieval:** Incremental watermarked polling (`/phoenix/rest/pub/incident`), bounded `/triggeringEvents`, and `/pub/v2/query/events/structured` (or XML `eventQuery` fallback) with explicit pagination/truncation markers passed to `EvidenceCompletenessEngine`.
   - **Rule Synchronization:** Retrieves rules via the highest-ranked verified strategy from Task 9 (Option A/B if verified in FSI 0.2/1.0, or Option D Controlled XML Import), runs `_validate_safe_xml_payload()` + `defusedxml` parsing, computes SHA-256 `content_hash`, and writes immutable `rule_versions`.
   - **CMDB & Dependency Enrichment:** Fetches device context (`/phoenix/rest/pub/device` / `/cmdbDeviceInfo`), watchlists, and lookup tables into tenant-scoped context tables.
2. **Strict Separation of Responsibilities (LLM Boundary):**
   - `Qwen/Qwen3-14B-AWQ` on Server 2 **NEVER** executes API synchronization, **NEVER** handles authentication/tokens, **NEVER** performs rule identity matching, and **NEVER** sees un-sanitized closure/ground-truth fields.
   - Externally retrieved rule names, descriptions, lookup values, and raw logs pass through `<UNTRUSTED_INCIDENT_DATA>` delimiter isolation and `detect_prompt_injection_signals()` before entering `UniversalPromptEngine`.
3. **Multi-Instance, Multi-Tenant & AAA/RBAC Compliance:**
   - Every connector record binds `(siem_instance_id, siem_organization_id, customer)`.
   - All configuration, token rotation, test-connection, and manual sync endpoints require `Administrator` RBAC (`require_role(["Administrator"])`), write tamper-evident `AuditLog` entries, and honor Redis/DB distributed locks (`distributed_locks`) for idempotent sync across 4 Uvicorn workers and Celery (`live_triage`, `maintenance`).
4. **Rate Limiting, Retry, Caching & Retention:**
   - Token-bucket rate limiter per `siem_instance_id`, bounded HTTP timeouts (`connect=5s, read=30s`), exponential backoff on `429`/`503`, Redis lock/cache invalidation on rule version change, and configurable raw payload retention policies aligned with `PROMPT_CAPTURE_RETENTION_DAYS`.
