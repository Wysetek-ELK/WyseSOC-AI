# 19 — Recommended Target Architecture (Design Proposal Only)

> **Notice:** Architectural design proposal for future implementation phases. **No application code, schemas, or configurations were modified.**

---

## 1. Key Architectural Changes Proposed

1. **Gap-to-Entity Relational Tracking (`gap_id` + Per-Entity Sub-State):**
   - Decouple high-level `ManualActionItem` (`ORG:{ctype}:{cust}`) into explicit entity-level tracking (`observed_entities_status: { "<entity>": "UNONBOARDED | PENDING_RECORD | APPROVED | REJECTED | COVERED_BY_CIDR" }`).
   - Replacing `_is_scope_authorized` rule-only matching with **set-difference coverage checks** guarantees an `AUTHORIZATION_GAP` remains `OPEN` until **100% of proposed entities** are individually authorized, rejected, or matched by an approved CIDR/exception.
2. **Type-Specific Scope Validation & Evidence Registry:**
   - Validate `metadata_json` via discriminated Pydantic models per `context_type` (e.g., `ScannerScope`, `DataTransferScope`, `MaintenanceWindowScope`, `ConfigChangeScope`), rejecting unscoped `EXPLICIT_AUTHORIZATION` approvals that omit mandatory targets/ports/rules/validity windows.
   - Replace free-text `has_ev` checks with structured, non-placeholder evidence descriptors (`evidence_type`, `external_ref_id`, `tenant_owner_attestation`, `utc_expiry`), removing `auto_approve` bypasses.
3. **Fail-Closed RBAC & Tenancy (`is_platform_admin` + Obligatory Tenant Binding):**
   - Enforce `is_platform_admin(user)` consistently across routers and services (`Administrator` and `SuperAdmin`), failing closed (`HTTP 403`) whenever a non-admin lacks a valid single-tenant `customer` (`None`, `""`, `"DEFAULT"` denied cross-tenant visibility).
4. **Delimited & Sanitized LLM Prompt Data Plane:**
   - Remove all DB-sourced `OrganizationalContextRecord` strings from `sys_prompt`.
   - Pass sanitized, control-char-stripped JSON inside `<UNTRUSTED_ORG_CONTEXT_DATA>` within `user_content`, and scan all org-context fields in `detect_prompt_injection_signals`.
5. **Non-Overriding Verdict Governance & Tamper-Evident Audit:**
   - Replace `VerdictGovernanceEngine:503` blind `FALSE_POSITIVE` override with evidence-weighed evaluation (holding/escalating when `authorizes_activity` conflicts with `ti_malicious`, EDR compromise, or partial entity coverage).
   - Route every org-context & manual-action mutation through `AuditService.log(...)` with HMAC signatures and structured before/after diffs.

---

## 2. Target Workflow Architecture

```mermaid
flowchart TB
  GAP[Multi-Entity Authorization Gap\n7 Proposed IPs] --> MODAL[Multi-Entity Onboarding Modal\nPer-IP Checkboxes + Scopes + Evidence]
  MODAL -->|Atomic Multi-Record Submit| VALIDATOR_IN[Backend Schema & RBAC Gate\nType Scopes + Strict Tenancy + Evidence Schema]
  VALIDATOR_IN -->|PENDING / NEEDS_EVIDENCE\nSigned AuditLog| DB[(PostgreSQL Org Registry)]
  ADMIN_DEC[Maker-Checker Approval\nAtomic Batch Transaction + FSM Check] --> DB
  DB -->|Entity-Level Reconcile| MAC[ManualActionCenterService\nRetains Remaining Unapproved Entities]
  DB -->|Scoped + Directional + Temporal Match| PKG[VerifiedIntelligencePackage\nInjection Scanned + Sealed]
  PKG -->|Delimited JSON in user_content| LLM[Qwen3-14B-AWQ]
  PKG & LLM -->|Conflicts & TI Weighed Jointly| GOV[VerdictGovernanceEngine\nNo Blind FP Override]
```
