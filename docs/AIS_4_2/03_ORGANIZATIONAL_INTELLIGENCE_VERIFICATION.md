# 03. Verified Organizational Intelligence Enhancement

**Implementation File:** `backend/app/services/organizational_context_service.py`  
**Router Endpoints:** `GET /api/ais32/org-context/verification-checklist`, `GET /api/ais32/org-context/{record_id}/audit-history`

---

## 1. Expanded Tenant-Isolated Context Taxonomy & Governance Rules

- Added explicit support in `SUPPORTED_CONTEXT_TYPES` for:
  - `ISP_TELECOM_INFRASTRUCTURE`
  - `BACKUP_MONITORING_SYSTEM`
  - `AUTHORIZED_TESTING_WINDOW`
  - `AUTOMATED_PROCESS`
  - `APPROVED_SAAS_SERVICE`
  alongside existing types (`AUTHORIZED_SCANNER`, `APPROVED_MAINTENANCE_WINDOW`, `APPROVED_EXTERNAL_SERVICE`, `APPROVED_DNS_RESOLVER`, `KNOWN_INTERNAL_INFRA`, `SERVICE_ACCOUNT`, `SECURITY_EXCEPTION`, `CRITICAL_ASSET`, `BUSINESS_POLICY`).
- **Distinction Between Ownership & Authorization:**
  - Defined `_NON_AUTHORIZING_INFRA_TYPES = {"KNOWN_INTERNAL_INFRA", "CRITICAL_ASSET", "ISP_TELECOM_INFRASTRUCTURE"}`. Knowing an asset is internal, critical, or an ISP relay enriches factual entity identification without misclassifying security alerts as authorized benign activity.
- **Strict Scanner, Schedule, & Scope Qualification (`_scope_allows_incident`):**
  - Eliminated silent wildcard (`*`) auto-approval where `target_scope` is blank or unscoped.
  - Enforces target/subnet/port checks against **all observed incident entities** (`source_ips`, `destination_ips`, `ports`, `domains`, `rules`), not just primary entities.
  - Supports UTC recurring daily/weekly `schedule_window` (`days_of_week`, `start_hour_utc`, `end_hour_utc`) alongside `effective_from` / `effective_until`.
  - Requires `SERVICE_ACCOUNT` and `AUTOMATED_PROCESS` context applicability to match observed principals, hosts, or rule scopes.
  - Supports single canonical entries applicable tenant-wide (`applicable_rules: []`) or constrained to specific FortiSIEM rules (`applicable_rules: [...]`) without duplicating rows.
  - Enforces rejection of `expired`, `revoked`, `unverified`, or wrong-tenant records at deterministic resolution time.

---

## 2. Authoritative Evidence, Audit History & Manual Verification Checklist

- Added `authoritative_evidence_source`, `revocation_status`, and `revocation_reason` extraction and serialization.
- Added `get_record_audit_history()` querying tenant-scoped `AuditLog` entries ordered by `AuditLog.created_at`.
- Added `generate_manual_verification_checklist()` generating a tenant-grouped actionable verification checklist for missing authoritative evidence (VAPT/vulnerability scanner IP ranges + testing windows for `Demo-SOC`/`GDC_NOC`, approved SaaS/DNS/ISP egress infrastructure, backup/monitoring agents, and web policy rules).
- **Verified by Test:** `test_phase_c_org_context_scope_schedule_revocation_and_non_auth` passed in pytest (`41 passed`).
- **Operational Dependency (`MA-42-04`):** Actual scanner IP lists, approved SaaS/DNS/ISP owners, and maintenance windows on Server 1 require authentic tenant-owner verification and approval; zero context records were fabricated.
