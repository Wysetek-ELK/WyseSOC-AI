# 18 — Requirements Traceability Matrix

Maps every governance, security, and functional requirement in the Organizational Authorization specification to verified source evidence and findings.

| Requirement Domain | Audit Criterion | Observed Implementation Location | Status | Finding(s) |
|---|---|---|---|---|
| **Multi-Entity Onboarding (Sec. 4, 7)** | Preserve all 7 observed scanner IPs on `Onboard Authorization` | `Ais32IntelligencePanel.tsx:492` (`ents[0]` only) | **FAIL** | `FND-05` |
| **Gap Reconciliation (Sec. 7)** | Partial approval of 1 IP must retain remaining 6 IPs in queue | `manual_action_center_service.py:244-255, 317, 619` (`_is_scope_authorized`) | **FAIL** | `FND-01` |
| **Multi-Entity Semantics (Sec. 7)** | Independent approval, rejection, validity, per-entity evidence | `batch_decide_records:1767` shares 1 evidence string; `import` decoupled from gaps | **PARTIAL / FAIL** | `FND-06` |
| **4-Level Epistemic Model (Sec. 8)** | Strict separation: Inventory, Observed Activity, Tech Permission, Explicit Auth | `organizational_context_service.py:600-661, 812-823`; `_NON_AUTHORIZING_INFRA_TYPES` | **CONDITIONAL PASS** | `FND-03`, `FND-13` |
| **No Auto-Promotion (Sec. 8)** | Internal IP / firewall allow / AI verdict cannot auto-become org auth | `discovery:1349`, `line 293` blocklist, `validator:1316-1337` | **PASS (Creation `auto_approve` gap)** | `FND-03` |
| **Evidence Enforcement (Sec. 9)** | Mandatory, non-empty, verified evidence required on Explicit Auth | `create_context_record:315`, `approve_or_revoke_record:389-396` (`AUTO_DISCOVERY` only) | **FAIL** | `FND-03`, `FND-06` |
| **Post-Approval Modification (Sec. 9)** | Editing approved record forces re-verification & audit | `update_record:511-535` reverts to `PENDING`/`PROPOSED` | **PASS (Partial diff)** | `FND-11` |
| **RBAC Approval Restriction (Sec. 10)** | Only Admins approve/reject/revoke/batch; analysts cannot self-approve | `ais32_intelligence.py:914, 940, 979` (`require_admin`); `SuperAdmin` broken in service | **PARTIAL / FAIL** | `FND-02`, `FND-15` |
| **Type-Specific Scope Validation (Sec. 11)** | Mandatory scope attributes (`targets`, `ports`, `times`, `tickets`) per type | `_scope_allows_incident:154` passes `{}` as blanket True; generic UI form | **FAIL** | `FND-07` |
| **Lifecycle & Expiry (Sec. 12)** | Valid transitions; expired/revoked/future records excluded from AI | `resolve_relevant_context:707-750` excludes properly; FSM allows arbitrary re-approval | **PARTIAL / FAIL** | `FND-08`, `FND-12` |
| **Tenant Isolation (Sec. 13)** | Strict tenant boundaries across DB, API, Queue, Batch, Cache, AI | `resolve_relevant_context:710` strict; HTTP/UI allow cross-tenant if `customer=None/DEFAULT` | **FAIL** | `FND-02` |
| **Queue & Batch Integrity (Sec. 14)** | Atomic batch, same-tenant, evidence-backed, overlap detection | Same-tenant enforced; loop commits per record; string-only overlaps | **FAIL** | `FND-06`, `FND-10` |
| **AI Verdict Safety (Sec. 15)** | Org context is advisory context, never unconditional FP over TI | `VerdictGovernanceEngine:503-505` & `ModularVerdictValidator:605` override blindly | **FAIL** | `FND-09` |
| **Auto-Closure Governance (Sec. 16)** | Auth cannot directly/indirectly trigger unsafe auto-closure | `DISABLED_AIS32_ADVISORY_ONLY` + `AutomationGovernor` 12 barriers | **CONDITIONAL PASS** | `FND-09` |
| **Prompt Injection Defense (Sec. 17)** | Sanitize & delimit untrusted org context away from system prompts | Interpolated unescaped in `sys_prompt` (`universal_prompt_engine.py:1065-1079`) | **FAIL** | `FND-04` |
| **Auditability (Sec. 18)** | Tamper-evident logs linking gap -> scope -> approver -> AI verdict | Raw unsigned `AuditLog` inserts bypass `AuditService.log`; missing diffs/verdict record IDs | **FAIL** | `FND-11` |
| **Test Coverage (Sec. 19)** | Unit & UI tests covering security, lifecycle, multi-entity, AI safety | Core happy-path covered; multi-entity, RBAC null-cust, batch atomicity & injection uncovered | **PARTIAL** | `FND-14` |
