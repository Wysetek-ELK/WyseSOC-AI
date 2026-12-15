# 07 — RBAC & Approval Security Audit

This report audits authentication, role-based access control (RBAC), privilege escalation risks, and approval governance across the Organizational Authorization API and UI.

---

## 1. Endpoint-by-Endpoint RBAC Matrix

| Operation | HTTP Route | Router Dependency ([`ais32_intelligence.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/ais32_intelligence.py)) | Service Guard | Permitted Roles ([`deps.py:98-107`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/deps.py#L98-L107)) |
|---|---|---|---|---|
| View supported types | `GET /org-context/types` | `get_current_active_user` | None | All active roles |
| List context records | `GET /org-context` | `get_current_active_user` | `role != "Administrator" and user_cust and user_cust != "DEFAULT"` | All active roles *(cross-tenant leak if `user_cust` is `None`/`DEFAULT`)* |
| View Review Queue | `GET /org-context/review-queue` | `get_current_active_user` | `role != "Administrator" and user_cust and user_cust != "DEFAULT"` | All active roles *(cross-tenant leak if `user_cust` is `None`/`DEFAULT`)* |
| View verification checklist | `GET /org-context/verification-checklist` | `get_current_active_user` | `role != "Administrator" and user_cust and user_cust != "DEFAULT"` | All active roles *(same leak)* |
| Discover proposals | `POST /org-context/discover` | `require_admin` | None (tenant list hardcoded `Demo-SOC`, `GDC_NOC`, `Super`) | `Administrator`, `SuperAdmin` |
| Create context record | `POST /org-context` | `require_analyst` | `role != "Administrator" and user_cust != "DEFAULT"`; `auto_approve` requires `role == "Administrator"` | `Administrator`, `SuperAdmin`, `SOC_Manager`, `SOC Analyst` |
| Bulk import records | `POST /org-context/import` | `require_analyst` | `is_admin=(role == "Administrator")` | `Administrator`, `SuperAdmin`, `SOC_Manager`, `SOC Analyst` |
| Single decision (Approve/Reject/Revoke/Unknown/ReqEv) | `POST /org-context/{id}/decision` | `require_admin` | `is_admin=(role == "Administrator")`, `actor_customer` check | `Administrator` *(blocked for `SuperAdmin` in service!)* |
| Batch decision | `POST /org-context/batch-decision` | `require_admin` | `is_admin=(role == "Administrator")`, single-tenant check | `Administrator` *(blocked for `SuperAdmin` in service!)* |
| Update record / edit scope | `PATCH /org-context/{id}` | `require_admin` | `is_admin=(role == "Administrator")`, `actor_customer` check | `Administrator` *(blocked for `SuperAdmin` in service!)* |
| Record audit history | `GET /org-context/{id}/audit-history` | `require_admin` | None | `Administrator`, `SuperAdmin` |
| Manual actions list / reconcile / resolve | `/manual-actions*` | `get_current_active_user` / `require_admin` | `effective_tenant_scope` (`FND-02` if `customer=None`) | View: All active; Reconcile/Resolve: `Administrator`, `SuperAdmin` |

---

## 2. Security & Governance Findings (`FND-02`, `FND-03`, `FND-15`, `FND-16`)

1. **Tenant Isolation Bypass via `user.customer` = `None` or `"DEFAULT"` (`FND-02` — P0 Critical):**
   - In [`User`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/models/user.py#L19), `customer` defaults to `None` (`nullable=True`).
   - Across `ais32_intelligence.py` (lines 757, 860, 901, 1035), `OrganizationalContextService` (lines 380, 485, 570, 966, 1744), and `tenant_scope.py` (line 34), non-admin restrictions only engage when `user_cust` is truthy AND `!= "DEFAULT"`. Thus any `SOC Analyst` or `Read-Only Viewer` with `customer=None` or `"DEFAULT"` can list all customers' org context, view all customers' review queues, create records for arbitrary customer names (potentially injecting prompt-injection payloads into another tenant, `FND-04`), and view all tenants' `manual_action_items` (`effective_tenant_scope` returns `None`).
2. **`SuperAdmin` Role Parity Defect (`FND-02` — P1/P0 subset):**
   - [`deps.py:98`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/deps.py#L98) grants `require_admin` to `["Administrator", "SuperAdmin"]`. However, `ais32_intelligence.py` hardcodes `current_user.role == "Administrator"` (lines 757, 767, 860, 862, 923, 949, 987, 1020) instead of calling `is_platform_admin(current_user)`. A `SuperAdmin` receives HTTP 403 `"Only Administrators may approve..."` inside service calls!
3. **Self-Approval / Missing Maker-Checker Separation (`FND-15` — P3 Low/Governance):**
   - `approve_or_revoke_record` never checks `rec.created_by != actor_username`. Furthermore, `POST /org-context` with `auto_approve=True` creates and self-approves a record in a single call, with `approved_by == created_by`.
4. **Read-Only Viewer / Non-Admin Frontend vs Backend Enforcement:**
   - **Verified Safe against Unauthorized Approval:** Non-admin `SOC Analyst`, `SOC_Manager`, and `Read-Only Viewer` cannot approve, reject, revoke, or batch-decide records because `/decision` and `/batch-decision` are protected by `require_admin`, and `POST /org-context` checks `if req.auto_approve and current_user.role != "Administrator": raise HTTPException(403)`.
   - **Verified Safe against `approval_status` Payload Injection:** `OrgContextCreateRequest` and `OrgContextUpdateRequest` (`ais32_intelligence.py:83-118`) do NOT accept `approval_status`, `verification_status`, or `approved_by`.
   - **Frontend UI Risk (`FND-06`):** Within `Administrator` sessions, the `records` subview inline buttons call `handleDecideOrg` directly without the confirmation modal (`Ais32IntelligencePanel.tsx:2029-2063`).
   - **Service Account / AI Agent Prevention:** Service accounts without a DB `User` row with `Administrator` role cannot invoke `/decision`; AI agents have zero write access to `OrganizationalContextService`. *(Note: an `Administrator` account with an active JWT or compromised admin session can self-approve without a second approver.)*
