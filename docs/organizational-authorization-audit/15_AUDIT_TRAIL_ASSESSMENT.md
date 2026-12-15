# 15 — Audit Trail & Traceability Assessment

This report evaluates immutability, completeness, cryptographic signing, and end-to-end accountability across Organizational Authorization lifecycle events.

---

## 1. Audit Trail Architecture Inspected

Verdictum AI includes a tamper-evident audit service [`AuditService`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/audit_service.py#L36-L120) backed by [`AuditLog`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/models/audit.py#L10-L24), which computes an HMAC-SHA256 `signature` (`hmac-sha256-v1`) over `(user_id, action, resource_type, resource_id, created_at, details)` and exposes `verify_audit_integrity()`.

**CRITICAL GAP (`FND-11`):** Neither `OrganizationalContextService` nor `ManualActionCenterService` calls `AuditService.log(...)`! Both insert un-signed ORM objects directly into PostgreSQL (`db.add(AuditLog(...))`), leaving `signature=None`, `key_id=None`, `user_id=None`, and `ip_address=None`.

---

## 2. Lifecycle Event Traceability Matrix

| Required Audit Element | Captured? | Exact Source Code Evidence & Gaps |
|---|---|---|
| Creation / Discovery / Import (`ORG_CONTEXT_CREATED`) | **Yes (Unsigned)** | `organizational_context_service.py:340-353`. Records `username`, `customer`, `context_type`, `context_value`, `approval_status`. Missing `source_system`, `match_pattern`, `valid_from/until`, and `signature`. |
| Approve / Reject / Revoke / Unknown / Request Evidence (`ORG_CONTEXT_{ACT}`) | **Yes (Unsigned)** | `lines 433-449`. Captures `record_version`, `reason`, `approval_status`, `verification_status`. |
| Scope/Evidence Edit (`ORG_CONTEXT_UPDATED`) | **Partial (`FND-11`)** | `lines 519-534`. Logs new `record_version`, `approval_status`, `verification_status`, **but records ZERO before/after diff** (neither old `match_pattern` nor old `supporting_evidence` nor old `valid_until`). |
| Original Gap -> Approved Entities -> Incidents -> AI Usage Linkage | **Partial** | `FourAgentInvestigationTrace` (`orchestrator.py:548-589`) saves `evidence_bundle.provenance_records` (`PROV-ORG-*`) and `context_version_hash`, **but does NOT store exact matched `OrganizationalContextRecord.id` + `record_version` pairs** (`agent_investigate.py:740-744` drops `matched_records` IDs in `org_context_snapshot`, keeping only `matched_count`!). |
| Related Incident Closure Traceability | **Yes (Separated)** | `IncidentAutomationAudit` (`automation_governor.py:381-394`) links `incident_id`, `rule_id`, `customer`, `siem_transaction_id`, `barriers`, `closure_summary`, **but** does not link back to any `OrganizationalContextRecord.id` or `AuditLog.id` used during evaluation. |
| Append-only / Tamper Protection | **No DB Triggers / Unsigned (`FND-11`)** | No PostgreSQL `REVOKE UPDATE, DELETE` or trigger observed in code, and bypassing `AuditService.log` defeats `AuditService.verify_audit_integrity()` by flagging every org-context log in `unsigned_ids`. |
| UI & API Audit Visibility (`/{record_id}/audit-history`) | **Admin-Only** | Protected by `require_admin` (`ais32_intelligence.py:1051`); service method `get_record_audit_history` (`line 1399`) has no `actor_customer` check and blocks `SOC_Manager` / Tenant Owners from inspecting tenant audit trails (`FND-16`). |
| `ManualActionItem` History | **Yes** | `audit_history_json` (capped to last `30` entries at `manual_action_center_service.py:614, 632, 831`) plus unsigned `AuditLog` `MANUAL_ACTION_{RESOLVED/DISMISSED}`. Truncation at 30 events can drop earlier state history. |
