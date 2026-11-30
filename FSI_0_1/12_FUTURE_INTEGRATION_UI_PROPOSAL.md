# 12 — Future Integration UI Proposal

- **Phase:** `FSI 0.1` (Design Proposal Only — **NO** frontend code modified in this phase)
- **Date:** 2026-11-30
- **Target Navigation Placement:** `Settings -> Integrations -> FortiSIEM` (consolidated with existing `/settings` -> `AgentConfigurationPage` at `frontend/src/app/agent-configuration/page.tsx`)

---

## 1. Alignment with Existing Verdictum AI Design System

Inspection of `frontend/src/components/layout/Sidebar.tsx`, `frontend/src/app/settings/page.tsx`, and `frontend/src/app/agent-configuration/page.tsx` shows:
- `/settings` currently re-exports `AgentConfigurationPage` (`/agent-configuration`), which already hosts `#fortisiem` (`FortiSIEM Supervisor Integration & Credentials`) in a dark-slate/cyan-accented compact card (`rounded-xl border border-cyan-900/60 bg-gradient-to-br from-slate-950 via-slate-900/90 to-cyan-950/20`, `text-xs`/`text-[11px]` compact typography).
- Rather than introducing new top-level sidebar pages, the future UI should live cleanly under `Settings -> Integrations -> FortiSIEM` (tabbed inside `/settings` or `/agent-configuration`), preserving compact density and read-only RBAC gating (`!isAdmin` lock banner).

---

## 2. Proposed Screen Layout (`Settings -> Integrations -> FortiSIEM`)

```text
+-----------------------------------------------------------------------------------+
| Settings  >  Integrations  >  FortiSIEM                         [Status: CONNECTED] |
+-----------------------------------------------------------------------------------+
| [1. Connection]                                                                   |
|  Supervisor URL:   [ https://fortisiem.corp.internal          ]  TLS: [Verify CA] |
|  Organization:     [ All / Default Org (custId: 1)         v ]  CA Bundle: [Set] |
|  Auth Method:      (o) OAuth 2.0 Client Credentials   ( ) Legacy Basic Auth       |
|  Client ID:        [ verdictum_ro_client                      ]                   |
|  Client Secret:    [ ••••••••••••••••••••••••                 ] (Encrypted/Saved) |
|  [ Test Connection ]   [ Save Configuration ]                                     |
|  Status: Connected (HTTPS 200 | TLS Verified | OAuth Token Valid | Latency: 42ms) |
+-----------------------------------------------------------------------------------+
| [2. Synchronization]                              [3. Rule Summary]               |
|  [x] Automatic Sync                                Total Synced Rules:       47   |
|  Interval: [ 15 minutes  v ]  Full Recon: [ 24h ]  Active / Disabled:    44 / 3   |
|  Last Sync: 2026-11-30 13:00 UTC (SUCCESS)         Complete Definitions:     45   |
|  Next Sync: 2026-11-30 13:15 UTC                   Incomplete Definitions:    2   |
|  [ Sync Now ]   [ Import XML Bundle... ]           Historical Versions:     128   |
|                                                    Sync Errors (24h):         0   |
+-----------------------------------------------------------------------------------+
| [v] Advanced Details (Collapsed by Default)                                       |
|  +-- API Capabilities Discovered (CMDB Schema, OAuth2, Pub Incident, Events v2)   |
|  +-- Rule Completeness Breakdown (Complete vs Partial vs Metadata-Only vs Missing) |
|  +-- Synchronization Audit Log (Timestamp, Actor, Added/Updated/Drift, SHA-256)   |
+-----------------------------------------------------------------------------------+
```

---

## 3. Essential Controls & Guardrails

1. **Connection Panel:**
   - Supervisor URL (validated against private/allowlisted corporate hosts; `https://` required in production).
   - Organization selector (supports `super` / single-tenant / specific MSP customer org mapping).
   - Authentication method toggle: **OAuth 2.0 Client Credentials** (recommended) or Legacy Basic Auth.
   - Masked secret input (`Client Secret` / `Password`) — never echoed back by `GET /api/fortisiem/config` (only `is_secret_set: true`).
   - TLS Certificate Verification checkbox (checked and locked by default in production, with optional custom CA PEM upload).
   - `Test Connection` button calling read-only auth + capability probe and displaying non-secret status, latency, TLS status, and discovered API capabilities.
2. **Synchronization Panel:**
   - Automatic synchronization toggle, configurable incremental interval (`5m`, `15m`, `30m`, `60m`) and 24h reconciliation schedule, `Sync Now` trigger (Admin only), plus fallback `Import XML Bundle` shortcut (reusing `POST /api/fortisiem/import-rules-bundle`).
   - Clear display of `Last Successful Synchronization` and `Next Scheduled Synchronization`.
3. **Rule Summary Panel:**
   - Compact counters: Total Synced Rules, Active Rules, Disabled Rules, Complete Rule Definitions, Incomplete Rule Definitions, Rules with Historical Versions, and Synchronization Errors.
4. **Collapsible Advanced Details (Collapsed by Default):**
   - API Capability Matrix (live probe status), Rule Completeness Diagnostics (links to Detection Intelligence / AIS 3.2 Rule Contract Inspector), and Synchronization Audit Log (pulling from `audit_logs` + sync history).
