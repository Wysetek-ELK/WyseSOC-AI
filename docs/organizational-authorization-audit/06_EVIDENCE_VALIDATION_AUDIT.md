# 06 — Supporting Evidence Validation Audit

This report examines frontend and backend enforcement of mandatory authoritative supporting evidence for organizational authorization.

---

## 1. Evidence Enforcement Inspection Results

### Frontend Enforcement ([`Ais32IntelligencePanel.tsx`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx))
1. **Confirmation Modal (`handleConfirmAuthDecision`, lines 411–421):**
   ```tsx
    const needsExplicitEvidence =
      authConfirmDialog.action === "APPROVE" &&
      authConfirmDialog.itemsPreview.some(
        (it) =>
          it.authorization_classification === "EXPLICIT_AUTHORIZATION" &&
          !String(it.supporting_evidence || "").trim()
      );
    if (needsExplicitEvidence && evText.length < 3) {
      setErrorMsg("Authoritative supporting evidence / ticket reference is required to approve EXPLICIT_AUTHORIZATION records.");
      return;
    }
   ```
   - **Limitation 1:** Enforces only `evText.length >= 3` (any `"123"`, `"n/a"`, `"tbd"` passes).
   - **Limitation 2:** Skipped completely if the item already had any non-empty placeholder in `it.supporting_evidence`.
2. **Inline `records` Tab Actions (`handleDecideOrg`, lines 390–406 & 2027–2064):**
   - Clicking **Approve**, **Reject**, **Unknown**, or **Revoke** inside the `Verified Context Records` table calls `handleDecideOrg(item.id, "APPROVE")` **directly without opening `authConfirmDialog` and without checking `evText.length >= 3`** (`FND-06`).
3. **Add Context Form (`handleCreateOrgContext`, lines 345–388 & 1799–1892):**
   - Supporting evidence (`newEvidence`) is **optional** (`placeholder="Supporting evidence / change ticket (recommended)"`, line 1861), yet line 371 sends `auto_approve: isAdmin` (`True` for Administrators).

### Backend Enforcement ([`OrganizationalContextService`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py))
1. **Creation (`create_context_record`, lines 314–357) — `FND-03`:**
   - **ZERO supporting evidence check** even when `auto_approve=True`!
   - Result: Any Administrator (or bulk import with `auto_approve=True`) can persist an active `APPROVED` + `VERIFIED` `EXPLICIT_AUTHORIZATION` record with `metadata_json = {}` and `description = ""`.
2. **Single-Record Approval (`approve_or_revoke_record`, lines 388–396) — `FND-03` / `FND-06`:**
   ```python
            auth_cls = cls.classify_authorization_classification(rec.context_type, meta_cur)
            has_ev = bool(
                str(reason or "").strip()
                or str(meta_cur.get("supporting_evidence") or "").strip()
                or str(meta_cur.get("evidence_reference") or "").strip()
                or str(meta_cur.get("authoritative_evidence_source") or "").strip()
            )
            if auth_cls == "EXPLICIT_AUTHORIZATION" and str(rec.source_system or "").upper().startswith("AUTO_DISCOVERY") and not has_ev:
                raise ValueError("Approving auto-discovered EXPLICIT_AUTHORIZATION requires authoritative supporting evidence or justification.")
   ```
   - **Bypass 1:** If `source_system` is `"MANUAL_ADMIN"`, `"IMPORT_TEMPLATE"`, `"COHORT_GAP_DISCOVERY"`, or anything not starting with `"AUTO_DISCOVERY"`, `approve_or_revoke_record` approves an `EXPLICIT_AUTHORIZATION` record with **zero** evidence (`reason=""`, empty `metadata_json`).
   - **Bypass 2:** Even when triggered, `has_ev` checks only `bool(str(...).strip())` — 1 character (`"x"`, `"."`, `"tbd"`) passes!
3. **Batch Approval (`batch_decide_records`, lines 1755–1769) — `FND-06`:**
   - Enforces `has_ev` for all `EXPLICIT_AUTHORIZATION` records regardless of `source_system`, which is stronger than `approve_or_revoke_record`.
   - **Flaw:** Still accepts any 1-character string (`"a"`), and writes the same `ev_text` across all records in the batch without verifying entity/tenant correspondence.

---

## 2. Rejected / Unverified Evidence Matrix

| Rejected / Bad Evidence Condition | Rejected by Backend? | Source Verification |
|---|---|---|
| Empty / whitespace-only evidence | **No** (except batch `EXPLICIT_AUTHORIZATION` & `AUTO_DISCOVERY*` single-record) | `create_context_record` (`auto_approve=True`) & non-`AUTO_DISCOVERY` single `APPROVE` accept empty string |
| Placeholder strings (`"N/A"`, `"TBD"`, `"test"`, `"ok"`) | **No** | No placeholder denylist or minimum structured format check |
| Missing external ticket/CMDB/doc verification | **No** | Backend accepts arbitrary unverified free-text strings; no ITSM/CMDB API lookup or checksum verification exists |
| Evidence belonging to another tenant | **No** | No check that referenced ticket/CMDB artifact belongs to `rec.customer` |
| Expired evidence / expired `valid_until` at approval time | **No** | `approve_or_revoke_record` never checks `valid_until > utc_now()` |
| Post-approval modification of evidence/scope without reauthorization? | **Protected for `PATCH`** | `update_record` (lines 511–515) reverts `APPROVED` -> `PENDING`/`PROPOSED` and clears `approved_by`/`approved_at`, logging `ORG_CONTEXT_UPDATED`. *However*, `approve_or_revoke_record` overwrites `meta["verification_reason"]` while keeping `APPROVED` (lines 427–430). |
| Manual Action `resolve_action` with fake note? | **Unchecked (`FND-06`)** | [`ManualActionCenterService.resolve_action`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py#L796-L817) verifies underlying DB state for `RULE_CONTRACT_CERTIFICATION` ONLY—not for `ORGANIZATIONAL_AUTHORIZATION`, letting an admin manually mark an `MA-ORG-*` task `RESOLVED` with `"done"` without any approved record. |
