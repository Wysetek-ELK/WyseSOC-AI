# 11 — Review Queue, Batch Actions & Gap Reconciliation Audit

This report audits [`build_authorization_review_queue`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L1484-L1709), [`batch_decide_records`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L1712-L1802), [`reconcile_actions`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py#L223-L370), and [`Ais32IntelligencePanel.tsx`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx#L2188-L2590).

---

## 1. Review Queue Operations Audit

| Feature | Implementation Status | Confirmed Defects / Weaknesses |
|---|---|---|
| Tenant grouping & filter | **Implemented** (`Ais32IntelligencePanel.tsx:2214, 2225-2269`) | Cross-tenant read allowed for `customer=None`/`DEFAULT` non-admins (`FND-02`) |
| Authorization-type filter | **Implemented** (`line 2240-2250`) | Filters only pending/gap items present in queue response |
| Incident-impact sorting | **Implemented** (`lines 1679-1686`, `2220`) | Sorts correctly by `incident_impact_count` desc, gaps first |
| Duplicate & overlap detection | **Partial (`FND-10`)** | Checks exact `overlap_group_key` and exact same-tenant `match_pattern.lower()` (`lines 1650-1676`). **Blindspots:** misses CIDR overlaps (`172.26.27.0/24` vs `172.26.27.49`), misses `AUTHORIZATION_GAP` vs `PROPOSED_RECORD` overlaps (`line 1654` skips gaps!), and misses overlap against **already APPROVED** active records! |
| Evidence Preview | **Implemented (`lines 2525-2532`)** | Shows epistemic banner, `source_system`, `source_reliability`, `observed_ports`, and `supporting_evidence` string. **Gap:** Does not link to raw SIEM event snippets or incident detail drawers for gap items (`incident_impact` counts only, capped at 15 IDs in preview). |
| Editable Proposed Scope (`Edit Scope`) | **Implemented (`lines 2425-2441, 2534-2578`)** | Only available for `PROPOSED_RECORD` (`recId != null`), NOT for `AUTHORIZATION_GAP` rows. Missing `allowed_targets`, `allowed_ports`, `allowed_hosts`, `allowed_users`, and schedule controls (`FND-07`). |
| `Onboard Authorization` | **Defective (`FND-05`)** | Populates only `observed_entities[0]` and leaves `context_value` empty (`lines 486-495`). |

---

## 2. Batch Action & Transaction Atomicity Audit (`FND-06`)

1. **Multi-Tenant Mixing Prevention:**
   - Frontend: disables Batch buttons when `selectedTenants.length > 1` (`Ais32IntelligencePanel.tsx:2290`).
   - Backend: enforces `len(tenants) == 1` (`organizational_context_service.py:1740-1742`). **Passed.**
2. **Non-Admin / Gap Selection Exclusion:**
   - Checkbox renders only when `recId && q.batch_approvable && isAdmin && !isViewer` (`line 2385`); `Select Compatible` selects only `compatIds` within that tenant group (`line 2350`).
3. **CRITICAL Transaction Atomicity & Partial-Failure Defect (`FND-06`):**
   - Inspect [`batch_decide_records`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L1753-L1785):
     ```python
     for rec in rows:
         ...
         updated_rec = await cls.approve_or_revoke_record(
             db, record_id=rec.id, ...
         )
     ```
   - `approve_or_revoke_record` calls **`await db.commit()` on line 450 inside every iteration of the loop**!
   - Consequence: If record 1 succeeds (`COMMIT`) and record 2 raises `ValueError` (e.g., `ownership_ambiguous=True` at line 386, which is **NOT pre-checked** in lines 1755–1769!), `batch_decide_records` raises `ValueError` -> HTTP 400 — leaving record 1 **silently committed in PostgreSQL** while reporting failure for the entire request!
4. **Shared Evidence Overwrite Without Per-Entity Relevance (`FND-06`):**
   - `batch_decide_records:1767-1769` stamps the exact same single `ev_text` onto every `EXPLICIT_AUTHORIZATION` record in `rows` that lacks `supporting_evidence`, enabling an admin to approve heterogeneous entities or customers under one generic ticket string.

---

## 3. Gap Discovery & Reconciliation Defects (`FND-01`, `FND-10`)

- **Cohort Hardcoding (`manual_action_center_service.py:301`):** `if ck not in ("AIS_4_1_DEV20", "AIS_3_0_INDEPENDENT_HOLDOUT_100"): continue`. Gaps from `AIS_4_2_INDEPENDENT_HOLDOUT` or arbitrary operational incidents are never reconciled into `ManualActionItem`!
- **Pending-Record Suppression (`manual_action_center_service.py:315`):** `if any(k[0] == cust and k[1].startswith(f"{ctype}:") for k in org_pending_groups): continue`. Having one pending record suppresses all remaining unonboarded entities of that `(customer, context_type)`.
- **Single-Approval Cohort Auto-Resolution (`manual_action_center_service.py:244-255, 317, 619-634`):** Approving `172.26.27.49` satisfies `_is_scope_authorized` and marks the entire 7-IP `ManualActionItem` `AUTO_RESOLVED`.
- **Direct Manual Action Bypass (`manual_action_center_service.py:796-817`):** `resolve_action` guards `RULE_CONTRACT_CERTIFICATION` against uncertified contracts, **but has zero check for `ORGANIZATIONAL_AUTHORIZATION`**, letting an admin close `MA-ORG-*` with any 3-character string.
