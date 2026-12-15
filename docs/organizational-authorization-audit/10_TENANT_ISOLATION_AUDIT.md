# 10 — Multi-Tenant Isolation Audit

This report evaluates cross-tenant data leakage risks across database queries, API routes, services, caches, background reconciliation, and AI prompts.

---

## 1. Critical Finding: Non-Admin Users With `customer=None` or `"DEFAULT"` Bypass Tenant Isolation (`FND-02` — P0)

In [`User`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/models/user.py#L19), `customer` is nullable (`default=None`).
Across **both** [`ais32_intelligence.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/ais32_intelligence.py#L755-L1038) and [`tenant_scope.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/tenant_scope.py#L26-L35):

- `ais32_intelligence.py:757` (`GET /org-context`): `if current_user.role != "Administrator" and user_cust and user_cust != "DEFAULT":`
- `ais32_intelligence.py:860` (`POST /org-context`): `if current_user.role != "Administrator" and user_cust and user_cust != "DEFAULT" and req.customer != user_cust:`
- `ais32_intelligence.py:901` (`GET /org-context/review-queue`): same condition.
- `ais32_intelligence.py:1035` (`GET /org-context/verification-checklist`): same condition.
- `tenant_scope.py:34` (`effective_tenant_scope`): `return cust if cust else None` -> **`None` means unrestricted across ALL tenants!** (Called by `ManualActionCenterService.list_actions`, line 655.)
- `OrganizationalContextService.list_available_tenants` (line 570): `if not is_admin and user_customer and user_customer != "DEFAULT": return [user_customer]` -> leaks ALL distinct tenant names in the database to any analyst/viewer with `customer=None` or `"DEFAULT"`.

**Exploit Scenario (Static Analysis):** A `Read-Only Viewer` or `SOC Analyst` created with `customer=None` or `customer="DEFAULT"` can query `/api/v1/ais32/org-context`, `/review-queue`, `/manual-actions`, and `POST /api/v1/ais32/org-context` specifying `?customer=Demo-SOC` or `{"customer": "GDC_NOC", ...}` and succeed with HTTP 200/201! Meanwhile, any `"SuperAdmin"` user fails `role != "Administrator"` checks.

---

## 2. Layer-by-Layer Tenant Isolation Evaluation

| Component | Isolation Enforced? | Exact Mechanism & Code Reference |
|---|---|---|
| **Runtime AI Lookup (`resolve_relevant_context`)** | **Yes (Strict)** | Filters `OrganizationalContextRecord.customer == tenant` (`line 710`, NO `"DEFAULT"` fallback when querying a named tenant!) and quarantines `AMBIGUOUS_OWNERSHIP` / `UNASSIGNED` / invalid tokens via `is_valid_tenant_scope` (`lines 681-693, 810`). |
| **Multi-Tenant Identical Private IPs / Rule Names** | **Yes (in DB & Runtime)** | Unique constraint `(customer, context_type, dedup_hash)` isolates by `customer`. CMDB discovery quarantines `"GLOBAL"`/`"DEFAULT"`/`"UNKNOWN"` IPs (`ownership_ambiguous=True`, lines 1197–1264) and flags `MULTI_TENANT_COLLISION` across customers (line 1234). |
| **Batch Decisions (`batch_decide_records`)** | **Yes (Good)** | Enforces `len(tenants) == 1` across `record_ids` (`line 1740-1742`), rejecting mixed-tenant batches (`ValueError`). |
| **API Read / Review Queue / Create / Import** | **NO (`FND-02`)** | Fails open to unrestricted visibility/creation when non-admin `user.customer` is `None` or `"DEFAULT"`. |
| **Cohort Discovery (`POST /org-context/discover`)** | **Partial / Hardcoded** | Hardcodes FortiSIEM CMDB query `customers=["Demo-SOC", "GDC_NOC", "Super"]` (`ais32_intelligence.py:832`). |
| **Deterministic AI Cache (`DeterministicCacheService`)** | **Yes (Good)** | Cache key binds `tenant_scope` AND `context_version=ctx_ver` (`verdict_pipeline.py:821-849`). |
| **Redis Org Cache (`_REDIS_PREFIX`)** | **Keyed by Tenant (Unused)** | `_REDIS_PREFIX:{cust}:approved` (`line 263`) is tenant-prefixed; currently only deleted, never read. |
| **Audit History Endpoint (`/{id}/audit-history`)** | **Admin-Only** | Protected by `require_admin` in FastAPI (`line 1051`), but service method (`line 1399`) has no `actor_customer` filter and no direct check against `OrganizationalContextRecord.customer`. |
| **Manual Actions `resolve_action`** | **Partial** | Checks `enforce_customer_access` except skips if `row.customer in ("GLOBAL", "DEFAULT", "")` (`manual_action_center_service.py:789`), and `list_actions` includes `"GLOBAL"` alongside scoped tenant (`line 660`). |

---

## 3. Direct Answer: Can Organizational Authorization Cross Tenant Boundaries?

- **At AI inference time (`resolve_relevant_context`):** **No**, unless an incident's `customer` itself is missing/`"DEFAULT"` (which maps both incident and `"DEFAULT"` records together) or a cross-tenant admin explicitly creates a record under the wrong `customer` (permitted via **HTTP API `FND-02`** when a non-admin account has `customer=None`/`"DEFAULT"`).
- **At Administration / API level:** **Yes — Confirmed P0 (`FND-02`)** because non-admin `SOC Analyst` / `Read-Only Viewer` accounts with `customer=None` or `"DEFAULT"` are NOT restricted by `user_cust != "DEFAULT"` guards and can inspect or create `PENDING` records inside other tenants.
