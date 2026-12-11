# 02 — Tenant Context Isolation & Organizational Registry Integrity (Phase B)

## Root Cause Found & Fixed
- **Duplicate Checklist Defect**: `OrganizationalContextService.discover_proposed_context_for_cohort()` previously keyed `manual_candidates` solely by `context_type`, pooling `Demo-SOC` and `GDC_NOC` incidents and IPs together. Fixed to key strictly by `(customer, context_type)`.
- **Untagged CMDB Quarantine**: Untagged / `GLOBAL` CMDB devices are now isolated in `ambiguous_ownership_quarantined` rather than replicated across customer tenants, and `approve_or_revoke_record()` raises `ValueError` if an `ownership_ambiguous` or `AMBIGUOUS_OWNERSHIP` record is submitted for approval.
- **Fail-Closed Query Scope**: `resolve_relevant_context()` enforces `is_valid_tenant_scope()`, returning `AMBIGUOUS_TENANT_QUARANTINED` on invalid/wildcard tenant identifiers (`ALL`, `UNKNOWN`, empty) and guarantees `Demo-SOC` authorizations never authorize `GDC_NOC`.

## Post-Fix Verification
- **H100 Tenant Split**: `Demo-SOC` (`59`), `GDC_NOC` (`39`), `Super` (`2`). **DEV20 Split**: `Demo-SOC` (`10`), `GDC_NOC` (`10`).
- **H100 Tenant-Isolated Checklist Buckets**: `13` non-overlapping `(tenant, context_type)` entries verified (`0` cross-tenant IP/incident leaks).
- **Regression Coverage**: `test_phase_bc_tenant_isolation_quarantine_and_classification` passed (`0` tenant isolation violations).
