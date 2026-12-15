# 09 — Authorization Lifecycle, Expiry & Revocation Audit

This report compares the implemented lifecycle in `OrganizationalContextRecord` and `OrganizationalContextService` against the required reference state machine.

---

## 1. Reference vs Actual State Machine

```mermaid
stateDiagram-v2
  [*] --> PENDING_PROPOSED: discovery / create_context_record(auto_approve=False)
  [*] --> APPROVED_VERIFIED: create_context_record(auto_approve=True) [BYPASS FND-03]
  PENDING_PROPOSED --> PENDING_NEEDS_EVIDENCE: REQUEST_EVIDENCE
  PENDING_NEEDS_EVIDENCE --> APPROVED_VERIFIED: APPROVE
  PENDING_PROPOSED --> APPROVED_VERIFIED: APPROVE
  PENDING_PROPOSED --> REJECTED_REJECTED: REJECT
  PENDING_PROPOSED --> UNKNOWN_UNKNOWN: UNKNOWN
  APPROVED_VERIFIED --> REVOKED_VERIFIED: REVOKE [FND-08: keeps VERIFIED]
  APPROVED_VERIFIED --> PENDING_PROPOSED: PATCH /update_record (re-verification)
  REVOKED_VERIFIED --> APPROVED_VERIFIED: APPROVE [FND-08: Arbitrary Re-Approval]
  REJECTED_REJECTED --> APPROVED_VERIFIED: APPROVE [FND-08: Arbitrary Re-Approval]
```

*(Notation: `approval_status` + `verification_status` pair in [`ais32_intelligence.py:95-98`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/models/ais32_intelligence.py#L95-L98).)*

---

## 2. Lifecycle Verification Matrix

| Control / Requirement | Status | Exact Source Code Evidence & Findings |
|---|---|---|
| `DISCOVERED` / `PROPOSED` isolation | **Implemented** | `discover_proposed_context_for_cohort` persists `approval_status="PENDING"`, `verification_status="PROPOSED"`; `resolve_relevant_context` filters strictly `approval_status == "APPROVED"` and `verification_status == "VERIFIED"` (`line 711-712`). |
| `REQUEST_EVIDENCE` transition | **Implemented** | Sets `approval_status="PENDING"`, `verification_status="NEEDS_EVIDENCE"`, requires non-empty `reason` (`line 414-423`). |
| `REJECTED` vs `REVOKED` handling | **Inconsistent (`FND-08`)** | `REJECT` sets `approval_status="REJECTED"` and `verification_status="REJECTED"`; `REVOKE` sets `approval_status="REVOKED"` while leaving `verification_status` unchanged (`line 404`), and neither sets a `SUPERSEDED` state. |
| Invalid state transition guard | **Missing (`FND-08`)** | `approve_or_revoke_record` (`lines 383-425`) allows `APPROVE` from `REJECTED`, `REVOKED`, `UNKNOWN`, or already-expired (`valid_until < now`) records without restriction or dedicated renewal/re-submission tracking. |
| `APPROVED` record modification triggers reapproval? | **Implemented (with metadata caveat)** | `update_record` (`lines 511-515`) resets `approval_status="PENDING"`, `verification_status="PROPOSED"`, `approved_by=None`, `approved_at=None`, increments `record_version`. *Caveat:* `approve_or_revoke_record` mutates `metadata_json["verification_reason"]` while keeping `APPROVED`. |
| Expiration (`valid_until`) enforcement | **Enforced at Runtime** | `resolve_relevant_context` (`lines 745-750`) normalizes `tzinfo` to naive UTC (`_naive_utc`) and skips records where `now_cmp < vf_cmp` or `now_cmp > vu_cmp`. SQL queries also filter `APPROVED` + `VERIFIED` before Python checks. |
| Future-dated authorization (`valid_from`) | **Enforced at Runtime** | Lines 747–748 exclude `now_cmp < vf_cmp`. |
| Timezone consistency caveat | **Minor Risk (`FND-08`)** | Frontend `Ais32IntelligencePanel.tsx:368` passes HTML `<input type="date">` directly through `new Date(val).toISOString()`, producing `00:00:00.000Z` on `valid_until`—expiring at the **beginning** of the selected end date. `approve_or_revoke_record` also never rejects approving an already-expired `valid_until`. |
| Historical incident vs retroactive approval | **Gap (`FND-12`)** | `resolve_relevant_context:695` defaults `now = incident_timestamp or utc_now()`, and `grants_auth` (`lines 817-823`) **never checks `metadata_json["historical_applicability"]`** (`False` is returned informational-only on line 855!). If `valid_from` is left `None`, a newly approved record can retroactively match old incidents! |
| Revocation & Cache Invalidation | **Verified Safe** | `resolve_relevant_context` queries PostgreSQL directly (unused `_REDIS_PREFIX` is never read). `DeterministicCacheService` binds SHA-256 of live `org_context` (`ctx_ver`, `verdict_pipeline.py:821`), preventing revoked/expired cache hits in Verdict Pipeline. |
| Concurrent approval / optimistic locking | **Missing (`FND-08`)** | `approve_or_revoke_record` and `update_record` do not pass or verify `expected_record_version` (`rec.record_version` is incremented unconditionally at lines 401/516 without compare-and-set). |

---

## 3. Direct Answer: Can Expired, Revoked, Rejected, Pending, or Future-Dated Records Influence AI Verdicts?

**At runtime `resolve_relevant_context` (PostgreSQL query lines 707–750): No**—provided `incident_timestamp` is supplied accurately and `valid_from` is properly set, SQL filters `approval_status == "APPROVED"` AND `verification_status == "VERIFIED"` (excluding `PENDING`, `REJECTED`, `REVOKED`, `UNKNOWN`, `PROPOSED`, `NEEDS_EVIDENCE`), and Python excludes `now_cmp < valid_from` and `now_cmp > valid_until`. **However**, if an administrator leaves `valid_from=None`, omits `valid_until`, forgets timezone boundaries (`00:00Z`), or re-approves an already-expired record (`approve_or_revoke_record` allows approving past `valid_until`), that record **can** inappropriately grant authorization.
