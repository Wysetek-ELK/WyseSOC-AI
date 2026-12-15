# 04 — Role-Based UI/UX Simplification & Action Center Blueprint (Phase 0)

- **Document Role:** Task-oriented UI/UX and Manual Action workflow design (NO frontend edits during Phase 0).
- **Existing Foundation Reused:** Next.js 16.4.5 App Router, [Sidebar.tsx](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/layout/Sidebar.tsx), [CompactDesignSystem.tsx](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/CompactDesignSystem.tsx), [branding.ts](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/config/branding.ts), [Ais32IntelligencePanel.tsx](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx), [ManualActionCenterPanel.tsx](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/ManualActionCenterPanel.tsx).
- **Guiding Principle:** *Simple Frontend. Intelligent Backend.* Hide Raw JSON, internal enum values, API metadata, technical identifiers, rule contract details, and internal governance metadata under expandable **Advanced Details** while retaining **Agent Intelligence Studio** for AI Engineering / Governance.

---

## 1. Role-Based Navigation & Access Separation

Fixes `Sidebar.tsx:132` (`role === "Administrator"` -> unified `isPlatformAdmin` including `SuperAdmin`, `FND-02`) and adds tenant-scoped audit visibility for `SOC_Manager` (`FND-16`):

| Persona / Role | Primary Navigation & Capabilities | Hidden / Engineering-Only |
|---|---|---|
| **SOC Analyst** (`SOC Analyst`, `Read-Only Viewer`) | **Dashboard** (`/agent-mission-control`), **Incidents** (`/ai-triage-workbench`, `/human-review-queue`), AI verdict & plain-language explanation, **Correct/Incorrect verdict feedback**, **Missing information reporting**, Assigned investigation actions & evidence submission | Rule contract internals, prompt/model settings, benchmark labs |
| **SOC Administrator** (`Administrator`, `SuperAdmin`, `SOC_Manager` tenant-scoped) | **Customer Environment Profiles** (`/customer-environment`), **Customer onboarding**, **Unified Action Center** (`/action-center`), **Approved Activities** (`/approved-activities`), **Integrations** (`/detection-intelligence`), **Governance configuration** (`/governance-access`), **Tenant-scoped audit history** | Low-level LLM prompt/validator tuning (elevated engineering only) |
| **AI Engineering / Governance** (`Administrator`, `SuperAdmin`) | **Agent Intelligence Studio** (`/agent-intelligence-studio`), Detection rule contracts & risk-based rule certification, Prompt & model configuration (`/inference-control`, `/agent-configuration`), Benchmarks & simulations (`/agent-simulation-lab`, `/verdict-intelligence`), Evidence diagnostics, Validator analysis, Advanced governance controls | N/A (Full engineering & governance visibility) |

---

## 2. Three Simplified Organizational Intelligence Screens

### Screen 1 — Customer Environment (`/customer-environment`)
Configures customer network ranges, infrastructure, assets, and known security tools over `OrganizationalContextRecord` (`03_TENANT_INTELLIGENCE_AND_AUTOMATION.md`):
```text
+-----------------------------------------------------------------------------------+
| CUSTOMER ENVIRONMENT   Tenant: [ Demo-SOC v ]   Profile: 78% Complete   [+ Guided Setup] |
+-----------------------------------------------------------------------------------+
| Mandatory Mapping: FortiSIEM Org = "Demo-SOC" (Verified) | Timezone: UTC+05:30   |
| [ Import CSV / Excel ]   [ Sync FortiSIEM CMDB ]   [ Edit Business Hours ]        |
+-----------------------------------------------------------------------------------+
| TABS: [Network] [Infrastructure] [Security Tools] [Critical Assets] [Identity]    |
|-----------------------------------------------------------------------------------|
| Network & IP Ownership                                          [+ Add Network]   |
| - Corporate LAN          10.20.0.0/16     Source: FortiSIEM CMDB   Verified       |
| - Branch VPN Pool        172.26.27.0/24   Source: CSV Import       Verified       |
|   (!) Note: Overlaps with 1 unverified scanner IP in Action Center                |
|                                                                                   |
| > Advanced Details (Collapsed: Raw JSON, context_type enum, dedup_hash, API meta) |
+-----------------------------------------------------------------------------------+
```

### Screen 2 — Unified Action Center (`/action-center`)
Replaces technical gap tables with **six plain-language business questions** (`FND-01`, `FND-05`, `FND-06`):
- *"Are these approved vulnerability scanners?"*
- *"Are these your organization's DNS servers?"*
- *"Was this activity part of approved maintenance?"*
- *"Has the customer authorized this data transfer?"*
- *"Is this external destination approved?"*
- *"Was this configuration change authorized?"*

Each item displays: **Customer**, **Simple explanation of why confirmation is required**, **Proposed entities**, **Affected incidents**, **Available supporting evidence**, and **Recommended next action**, supporting **3 decisions**: `(1) Yes, authorized`, `(2) No, not authorized`, `(3) Not sure / Request evidence`.

```text
+-----------------------------------------------------------------------------------+
| ACTION CENTER   Tenant: [ Demo-SOC v ]   Open Decisions: 7   Sort: [Most Incidents] |
+-----------------------------------------------------------------------------------+
| QUESTION 1 of 7  |  Affects 9 incidents  |  Customer: Demo-SOC                    |
| "Are these approved vulnerability scanners for Demo-SOC?"                         |
| Why confirmation is needed: Network scan alerts cannot be closed safely until     |
| we confirm whether these IPs belong to an authorized scanner.                     |
| Recommended next action: Confirm scanner ownership & target scope with change ref.|
|                                                                                   |
| Proposed Entities (Multi-entity selection + partial approval — FND-01 / FND-05): |
|  [x] 172.26.27.49   (3 incidents)   Targets: [10.20.0.0/16 ] Ports: [80,443,22  ] |
|  [ ] 172.26.27.50   (2 incidents)   (Remains OPEN/unresolved if unselected)       |
|  [ ] 172.26.27.51   (1 incident)    ... (4 more unselected)                       |
|                                                                                   |
| Supporting Evidence (Mandatory for BOTH Yes, authorized AND No, not authorized):  |
|  Evidence Type: [ Change Ticket / Scanner Register v ]                            |
|  Reference ID:  [ CHG-2026-4418                    ]  Valid Until: [ 2027-03-31 ] |
|  [ ] Apply shared evidence where genuinely applicable to selected items           |
|                                                                                   |
| [ Yes, authorized ]    [ No, not authorized ]    [ Not sure / Request evidence ]  |
| > Advanced Details (Collapsed: rule_ids, MA-ORG-07EAFF6D, enums, JSON, gov meta)  |
+-----------------------------------------------------------------------------------+
```
*Invariants:* Approving `172.26.27.49` leaves the remaining 6 IPs in `OPEN` Action Center state (`FND-01`). Backend automatically handles technical rule mappings, incident associations, authorization matching, HMAC audit logging, and gap reconciliation.

### Screen 3 — Approved Activities (`/approved-activities`)
Manages active Level 4 explicit authorizations, customer exceptions, evidence links, individual validity periods, and revocation (`FND-06`, `FND-08`, `FND-15`):
```text
+-----------------------------------------------------------------------------------+
| APPROVED ACTIVITIES   Tenant: [ Demo-SOC v ]   Status: [Active v] [Expiring Soon] |
+-----------------------------------------------------------------------------------+
| Activity                | Scope / Targets     | Evidence     | Expires    | Action|
|-------------------------|---------------------|--------------|------------|-------|
| Tenable Scanner (.49)   | -> 10.20.0.0/16:443 | CHG-2026-4418| 2027-03-31 |Revoke |
| Scheduled Patch Window  | Sun 01:00-04:00 UTC | CAB-9912     | 2027-06-30 |Revoke |
| Partner SFTP Transfer   | 10.20.5.4 -> 198.x  | SEC-EXC-104  | 2027-01-15 |Renew  |
|   (!) Maker-Checker: Created by analyst_a, Approved by admin_b (Dual Signoff)     |
| > Advanced Details (Collapsed: record_version, match_pattern, raw JSON, gov meta) |
+-----------------------------------------------------------------------------------+
```
*Invariant:* Inline `Approve` / `Revoke` buttons always route through `authConfirmDialog` requiring structured justification (`FND-06`).

---

## 3. End-to-End Journeys & Visual Design Standards

1. **SOC Analyst Journey:**
   - Open `/agent-mission-control` -> select incident in `/ai-triage-workbench` -> read plain-language AI verdict, evidence chips, and `Unknown` context notice (with `raw_llm_verdict`, validator status, and rule contracts tucked under collapsed **Advanced Details**).
   - Submit **Correct / Incorrect** verdict feedback, or click **Report Missing Information** (routes a deduplicated candidate to Action Center without auto-approving), or submit assigned investigation evidence in `/human-review-queue`.
2. **SOC Administrator Journey:**
   - Run **Guided Setup** in `/customer-environment` (mandatory Tenant ID + FortiSIEM org -> optional CSV/Excel or CMDB sync) without interrupting live ingestion.
   - Triage prioritized business questions in `/action-center` -> select specific valid entities (leaving unconfirmed IPs open), set per-entity targets/ports/expiry, attach mandatory supporting evidence, and submit **Yes / No / Request evidence**.
   - Review expiring/active exceptions, maker-checker provenance, and tenant-scoped audit history in `/approved-activities` & `/governance-access`.
3. **Visual Standards:** Reuse Obsidian/Classic enterprise design tokens in `CompactDesignSystem.tsx` and `branding.ts`, readable typography, minimal semantic status colours (`Verified`, `Needs Confirmation`, `Expiring Soon`, `Revoked`), consistent form validation, and strict progressive disclosure.
