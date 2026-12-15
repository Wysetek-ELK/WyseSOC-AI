# 03 — End-to-End Workflow Audit

This document compares every stage of the intended 15-stage Organizational Authorization lifecycle against the actual source code execution path.

---

## 1. Stage-by-Stage Comparison Matrix

| # | Intended Stage | Actual Source Code Stage & Location | Status | Deviation / Gap |
|---:|---|---|---|---|
| 1 | SIEM Incident / Event Telemetry | `Incident` + `Event` rows loaded in `discover_proposed_context_for_cohort` ([`organizational_context_service.py:1031-1177`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L1031-L1177)) | **Implemented** | Cohort discovery scans incident events, LAN roles, `policyid`, and CMDB devices |
| 2 | Organizational Context Discovery | `discover_proposed_context_for_cohort` persists `ASSET_INVENTORY`, `INTERNAL_IP_RANGE`, `SECURITY_POLICY` as `PENDING`/`PROPOSED`; accumulates `manual_candidates` in memory only | **Implemented (with limit)** | Authorizing categories (`AUTHORIZED_SCANNER`, etc.) are NOT persisted as per-entity `PROPOSED` records; bucketed into a single `(customer, context_type)` summary (`manual_candidates`, lines 1051–1060) |
| 3 | Authorization Gap Detection | `ManualActionCenterService.reconcile_actions` ([`manual_action_center_service.py:296-369`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py#L296-L369)) merges `missing_manual_context_required` into `ManualActionItem` (`ORG:{ctype}:{cust}`) | **Defective (`FND-01`, `FND-10`)** | Hardcoded strictly to cohorts `AIS_4_1_DEV20` and `AIS_3_0_INDEPENDENT_HOLDOUT_100` (line 301); suppressed by any pending record of same type (line 315) |
| 4 | Organizational Review Queue | `OrganizationalContextService.build_authorization_review_queue` ([`organizational_context_service.py:1484-1709`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L1484-L1709)) joins `PROPOSED`/`NEEDS_EVIDENCE` records with open `ORGANIZATIONAL_AUTHORIZATION` `ManualActionItem` rows | **Implemented (with gaps)** | `ManualActionItem` gap items have `record_id: None`, `batch_approvable: False`, and list up to 20 `observed_entities` inside `proposed_scope` (`manual_action_center_service.py:364`) |
| 5 | Evidence Preview | Frontend accordion (`expandedEvidenceQueueId`, [`Ais32IntelligencePanel.tsx:2525-2532`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx#L2525-L2532)) renders `evidence_preview` from queue payload | **Partial** | Gap items show `supporting_evidence: ""` and `observed_ports: []`; no link/preview to actual raw incident log payloads |
| 6 | Onboard Authorization | Clicking `Onboard Authorization` calls `handlePrefillGapOnboarding(q)` ([`Ais32IntelligencePanel.tsx:486-495`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx#L486-L495)) | **Defective (`FND-05`)** | Copies ONLY `observed_entities[0]` into `newPattern`, switches tab to `"records"`, leaves `newValue` empty, drops `ents[1..N]`, drops gap ID & incident refs |
| 7 | Authorization Form | Add Context Record `<form>` ([`Ais32IntelligencePanel.tsx:1799-1892`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx#L1799-L1892)) calls `handleCreateOrgContext` -> `POST /api/v1/ais32/org-context` | **Defective (`FND-03`, `FND-07`)** | Generic single-entity form; submits `auto_approve: isAdmin` directly with optional `supporting_evidence` |
| 8 | Backend Validation | `create_context_record`, `approve_or_revoke_record`, `batch_decide_records` | **Defective (`FND-03`, `FND-06`, `FND-07`)** | `auto_approve=True` skips evidence/ambiguity validation; non-`AUTO_DISCOVERY` skips evidence on `/decision`; no type-specific scope requirements |
| 9 | Administrator Approval | `POST /org-context/{id}/decision`, `POST /org-context/batch-decision`, or `POST /org-context` (`auto_approve=True`) | **Defective (`FND-02`, `FND-06`)** | Inline `records` buttons bypass confirmation modal; batch loop commits per-record (non-atomic) |
| 10 | Verified Context Registry | PostgreSQL `ais32_organizational_contexts` + Redis cache invalidation (`CacheService` + unused `_REDIS_PREFIX`) | **Implemented** | `records` subview displays active, pending, expired, rejected, and revoked rows |
| 11 | Authorization Gap Reconciliation | `ManualActionCenterService.reconcile_actions` ([`manual_action_center_service.py:244-255, 618-634`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py#L244-L255)) | **CRITICAL DEFECT (`FND-01`)** | `_is_scope_authorized` resolves the entire multi-entity gap once ANY 1 record matches `(customer, context_type, allowed_rules)`—disappearing the remaining entities |
| 12 | AI Context Retrieval | `OrganizationalContextService.resolve_relevant_context` invoked by `AgentInvestigate`, `verdict_pipeline`, `ais32_benchmark_service` | **Partial (`FND-07`, `FND-12`)** | Strict tenant/expiry/approval check in `resolve_relevant_context`, but non-directional IP matching & `AgentInvestigate` missing entity keys |
| 13 | AI Verdict Generation | `DynamicPromptEngine` -> `UniversalPromptEngine` -> LLM (`Qwen/Qwen3-14B-AWQ`) -> `AgentAnalyze` | **Defective (`FND-04`)** | Org context fields interpolated unescaped into `sys_prompt` |
| 14 | Governance Decision | `ModularVerdictValidator` + `VerdictGovernanceEngine` + `VerdictTrustworthinessEngine` | **Defective (`FND-09`)** | `VerdictGovernanceEngine` forces `FALSE_POSITIVE` (`VERIFIED_LEGITIMATE_EXCEPTION`) before checking coexisting TI/compromise |
| 15 | Incident Closure Eligibility | `VerdictTrustworthinessEngine.reconcile_verdict_layers` (`auto_incident_closure_allowed=False`) + `AutomationGovernor` 12 barriers ([`automation_governor.py:29-208`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/automation_governor.py#L29-L208)) | **Implemented / Gated** | Strictly disabled for AIS 3.2/4.2; live closure requires explicit `dry_run=False` & all 12 barriers |

---

## 2. Actual Execution Sequence Diagram

```mermaid
sequenceDiagram
  autonumber
  actor Admin
  participant UI as Ais32IntelligencePanel.tsx
  participant API as ais32_intelligence.py
  participant OCS as OrganizationalContextService
  participant MAC as ManualActionCenterService
  participant DB as PostgreSQL

  Admin->>UI: Open Review Queue -> Click "Onboard Authorization" on 7-IP Scanner Gap
  UI->>UI: handlePrefillGapOnboarding(q) copies ONLY observed_entities[0] (172.26.27.49)
  Admin->>UI: Fill context_value & Submit Form
  UI->>API: POST /api/v1/ais32/org-context (auto_approve=isAdmin=True)
  API->>OCS: create_context_record(..., auto_approve=True)
  Note over OCS: Bypass! Sets APPROVED/VERIFIED without evidence check (FND-03)
  OCS->>DB: INSERT OrganizationalContextRecord + unsigned AuditLog
  API->>MAC: reconcile_actions(persist=True)
  MAC->>OCS: discover_proposed_context_for_cohort(persist=False) -> 7 IPs in bucket
  MAC->>MAC: _is_scope_authorized(cust, "AUTHORIZED_SCANNER", rules)
  Note over MAC: Checks ONLY rule subset, NOT 7 IPs! Returns True (FND-01)
  MAC->>DB: UPDATE manual_action_items SET status='AUTO_RESOLVED'
  Note over Admin,DB: Remaining 6 Scanner IPs vanish from Review Queue & Manual Action Center!
```
