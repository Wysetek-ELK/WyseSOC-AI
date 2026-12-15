# 04 — Multi-Entity Authorization Audit (7-IP Onboarding Defect)

This report provides forensic root-cause verification of the observed 7-IP `AUTHORIZED_SCANNER` (`9` affected incidents) onboarding defect and evaluates multi-entity handling across backend and frontend layers.

---

## 1. Root Cause of the 7-IP UI Onboarding Bug (`FND-05` + `FND-01`)

### Step A: How the 7 IPs Are Grouped Upstream
In [`OrganizationalContextService.discover_proposed_context_for_cohort`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L1051-L1163):
- For every incident whose rule contains `"SCAN"`, line 1162 calls `_add_manual_candidate(cust, "AUTHORIZED_SCANNER", fid, rule_raw, src_ip)`.
- Line 1052 keys `manual_candidates` solely by `(cust_val, ctype_val)`—merging all 7 distinct `src_ip` values and all 9 incidents into **one** bucket.
- [`ManualActionCenterService.reconcile_actions`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py#L319-L368) stores those IPs as `metadata_json["observed_entities"]` (up to 20 entries) on a **single** `ManualActionItem` row with `dedup_key = _bound_dedup_key("ORG:AUTHORIZED_SCANNER:Demo-SOC")`.
- [`build_authorization_review_queue`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L1608-L1648) emits that gap with `record_id: None` and `proposed_scope.observed_entities = [7 IPs]`.

### Step B: Why Clicking "Onboard Authorization" Populates Only `172.26.27.49`
In [`frontend/src/components/compact/Ais32IntelligencePanel.tsx`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx#L486-L495):
```tsx
  const handlePrefillGapOnboarding = (qItem: Record<string, any>) => {
    setShowAddForm(true);
    setOrgSubView("records");
    if (qItem.tenant) setNewCustomer(String(qItem.tenant));
    if (qItem.authorization_type) setNewType(String(qItem.authorization_type));
    const ents = Array.isArray(qItem.proposed_scope?.observed_entities) ? qItem.proposed_scope.observed_entities : [];
    if (ents.length > 0) setNewPattern(String(ents[0]));
    const rules = Array.isArray(qItem.affected_rules) ? qItem.affected_rules : [];
    setNewAllowedRules(rules.join(", "));
  };
```
**Direct Code Proof:**
1. **`ents[0]` only:** `setNewPattern(String(ents[0]))` deliberately or naively extracts only the 0th sorted IP (`172.26.27.49`), **silently discarding `ents[1..6]`**.
2. **`context_value` omitted:** `newValue` (the required `<input required ... />` at line 1839) is never populated.
3. **Provenance & Gap ID discarded:** Neither `qItem.queue_item_id`, `qItem.action_id`, nor `qItem.affected_incidents` is carried into the form state or `metadata_json`.
4. **No Multi-Entity Form / Picker:** The Add Record `<form>` (lines 1799–1892) accepts only one `context_value` and one `match_pattern` string.

### Step C: What Happens to the Remaining Six Proposed IP Addresses (`FND-01` — P0 Critical)
When the Administrator submits `172.26.27.49`:
1. `handleCreateOrgContext` ([`Ais32IntelligencePanel.tsx:371`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx#L371)) sends `auto_approve: true`.
2. [`create_org_context`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/ais32_intelligence.py#L879-L886) persists **only one** `OrganizationalContextRecord` (`match_pattern="172.26.27.49"`, `approval_status="APPROVED"`), then invokes `ManualActionCenterService.reconcile_actions`.
3. Inside `reconcile_actions` ([`manual_action_center_service.py:244-255, 317`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py#L244-L255)):
```python
        def _is_scope_authorized(cust: str, ctype: str, rules_set: Set[str]) -> bool:
            ep_needed = OrganizationalContextService.classify_epistemic_category(ctype)
            for rec in approved_explicit_auth:
                if rec.customer != cust or str(rec.context_type or "").upper() != str(ctype or "").upper():
                    continue
                rec_ep = OrganizationalContextService.classify_epistemic_category(rec.context_type, rec.metadata_json, rec.source_system)
                if ep_needed == "EXPLICIT_AUTHORIZATION" and rec_ep != "EXPLICIT_AUTHORIZATION":
                    continue
                rec_rules = {str(x).strip() for x in ((rec.metadata_json or {}).get("allowed_rules") or []) if str(x).strip()}
                if not rec_rules or not rules_set or rules_set.issubset(rec_rules):
                    return True
            return False
```
4. `_is_scope_authorized` **never inspects `rec.match_pattern`, `rec.context_value`, or `observed_entities`!** Because the new single-IP record either has empty `allowed_rules` (`not rec_rules`) or matches the rule list (`rules_set.issubset(rec_rules)`), `_is_scope_authorized` returns `True`.
5. Consequently, `ORG:AUTHORIZED_SCANNER:Demo-SOC` is omitted from `candidates`, and lines 619–634 **auto-resolve the entire `ManualActionItem`** (`status = "AUTO_RESOLVED"`).
6. Result: **Approving ONE entity (`172.26.27.49`) destroys the visibility of the other six IP addresses (`172.26.29.58`, `172.26.29.67`, `172.26.41.163`, `172.27.29.50`, `172.27.29.53`, `172.27.29.64`)**, which remain unapproved in `OrganizationalContextRecord` (`UNKNOWN` at AI inference time) yet disappear from both Review Queue and Manual Action Center!

*(Note: Even BEFORE approval, creating a single `PENDING` record for `172.26.27.49` triggers line 315: `if any(k[0] == cust and k[1].startswith(f"{ctype}:") for k in org_pending_groups): continue`, prematurely suppressing the gap row listing the other 6 entities!)*

---

## 2. Multi-Entity Capability Matrix

| Capability | Supported? | Exact Code Basis & Limitation |
|---|---|---|
| Individual entity authorization | **Yes** | Each `OrganizationalContextRecord` holds one `match_pattern` (IP, CIDR, hostname, domain, process, username) |
| Multi-entity creation via UI onboarding | **No** | Single `newPattern` string; `handlePrefillGapOnboarding` drops `ents[1..N]` (`Ais32IntelligencePanel.tsx:492`) |
| Multi-entity authorization via Bulk API | **Partial** | `POST /org-context/import` (`ais32_intelligence.py:1010`) accepts N rows, but creates separate unlinked rows and is not exposed in UI onboarding |
| Partial / Selective approval & rejection | **Partial (Broken Reconciliation)** | Pending `PROPOSED_RECORD` items can be selectively approved/rejected individually (`/{id}/decision`) or in batch (`/batch-decision`), **but** `GAP` items cannot, and approving 1 entity resolves the whole cohort gap |
| Per-entity supporting evidence & validity | **Yes (Individual) / No (Batch)** | Supported per `OrganizationalContextRecord`, but `batch_decide_records` applies one shared `supporting_evidence` string to all selected records (`organizational_context_service.py:1768`) |
| Independent revocation | **Yes** | `/{id}/decision` (`action="REVOKE"`) revokes one record by `id` |
| Duplicate detection | **Partial** | `dedup_hash = sha256(customer|type|value|pattern)` catches exact tuple duplicates only (`_compute_dedup_hash`, line 221); slightly different `context_value` labels bypass DB constraint |
| Overlapping scope detection | **Partial (`FND-10`)** | Review queue flags exact-string `match_pattern` collisions only (lines 1650–1676); does **not** detect CIDR overlaps (e.g., `/24` vs `/32`) or wildcard overlap |
| Multi-entity runtime matching | **Partial (`FND-07`)** | `_scope_allows_incident` supports lists (`allowed_hosts`, `allowed_ips`, `allowed_targets`, `allowed_ports`, `allowed_users`, `allowed_rules`), but `match_pattern` itself is a single string without native `src->dst` tuple support |
