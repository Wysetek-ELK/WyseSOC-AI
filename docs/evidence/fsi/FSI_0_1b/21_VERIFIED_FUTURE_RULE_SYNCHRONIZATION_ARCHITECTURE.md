# 21 — Verified Future Rule Synchronization Architecture (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part E — Task E2)
- **Date:** 2026-11-30
- **Classification:** **`PROPOSED`** (Implementation deferred until live FSI 0.1b blockers are cleared and `FSI 1.0` is approved)

---

## 1. Architecture Diagram (`PROPOSED` — Reusing Existing Server 1 Topology)

```mermaid
flowchart TD
    SUP["FortiSIEM 7.6.0 Supervisor (https://172.26.26.31 / Verified FQDN + CA TLS)"] --> CONN["Existing FortiSIEMService (Modularized on Server 1)"]
    XMLIMP["Existing Official XML Bundle Import (/api/fortisiem/import-rules-bundle)"] --> VAL

    subgraph CONN_MOD["Reused + Extended Connector"]
        AUTH["OAuth2 Client Credentials + Trusted CA TLS + SSRF Allowlist"]
        INC_C["Existing Incident Retrieval (/pub/incident)"]
        EVT_C["Existing Event Retrieval (triggeringEvents + eventQuery / v2)"]
        RULE_C["Verified Rule Acquisition (CMDB / Supported API when verified)"]
        CMDB_C["CMDB & Watchlist/Lookup Enrichment"]
    end

    CONN --> CONN_MOD
    RULE_C --> VAL["Rule Acquisition Validator (defusedxml + Completeness + Org + SHA-256)"]
    VAL --> REG["Immutable Versioned Rule Registry (rule_versions + rules active view)"]
    REG --> MAP["incident_rule_mappings (6 Explicit Historical States)"]
    INC_C --> MAP
    EVT_C --> ASM["Incident Evidence Assembly"]
    CMDB_C --> ASM
    MAP --> ASM

    ASM --> DET["Existing DeterministicRuleEngine (3VL AST)"]
    ASM --> LLM["Server 2: Qwen/Qwen3-14B-AWQ (Isolated from SIEM Auth/Sync)"]
    DET --> GOV["Existing VerdictGovernanceEngine"]
    LLM --> GOV
    GOV --> OUT["Evidence-Grounded Verdict"]
```

Both automated API sync (once verified) and official GUI XML import feed the **exact same** `Rule Acquisition Validator` and **single** `Immutable Versioned Rule Registry` (`rule_versions` + existing `rules` active projection) on existing Server 1 PostgreSQL + Redis, keeping Server 2 completely isolated from SIEM credentials, synchronization, and rule matching.
