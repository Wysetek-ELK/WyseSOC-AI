# 20 — Phase-Wise Remediation Plan (Planning Only)

> **Mandatory Stop Notice:** These phases are proposals for subsequent human-approved development sprints. **Do NOT execute without explicit authorization.**

---

## Phase 1 — Critical Governance and Security (P0 Remediation)

**Target Findings:** `FND-01`, `FND-02`, `FND-03`, `FND-04`
1. **Fix Multi-Entity Gap Auto-Resolution (`FND-01`):**
   - Update [`ManualActionCenterService.reconcile_actions`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py#L244-L369) so `_is_scope_authorized` verifies coverage of every observed entity (`ipaddress` exact/CIDR/host matching) rather than only `(customer, context_type, allowed_rules)`. Keep remaining unapproved/unrejected entities inside `OPEN` `ManualActionItem` and remove line 315 broad pending-record suppression.
2. **Enforce Fail-Closed RBAC & Tenant Scoping (`FND-02`):**
   - Replace `role != "Administrator" and user_cust and user_cust != "DEFAULT"` across `ais32_intelligence.py` and `OrganizationalContextService` with centralized `enforce_customer_access` / `is_platform_admin` checks that deny (`403`) any non-admin lacking an explicit single-tenant `customer`. Fix `SuperAdmin` parity.
3. **Close `auto_approve` & Evidence Bypasses (`FND-03`):**
   - Enforce mandatory supporting evidence validation inside both `create_context_record` (when `auto_approve=True`) and `approve_or_revoke_record` (removing `AUTO_DISCOVERY`-only restriction), plus `ambiguous_ownership` checks on creation. Set frontend default `auto_approve: false` or disable direct self-approval without evidence.
4. **Eliminate LLM System-Prompt Injection Vector (`FND-04`):**
   - Move organizational context strings out of `sys_prompt` in `UniversalPromptEngine.compose_prompt` into delimited `<UNTRUSTED_ORG_CONTEXT_DATA>` JSON in `user_content`; strip newlines/control tokens; include `organizational_context` in `detect_prompt_injection_signals` with fail-closed `HOLD` on detection.

---

## Phase 2 — Authorization Workflow Correctness (P1 Backend)

**Target Findings:** `FND-06`, `FND-07`, `FND-08`, `FND-10`, `FND-11`
1. **Atomic Batch Transactions & Evidence Quality (`FND-06`):**
   - Refactor `batch_decide_records` to flush inside one DB transaction and `commit()` once at exit (rolling back all on failure); enforce minimum length, placeholder denylist, and `ManualActionCenterService.resolve_action` verification of underlying approved `OrganizationalContextRecord` for `ORGANIZATIONAL_AUTHORIZATION`.
2. **Type-Specific Scope Schemas & Directional Matching (`FND-07`):**
   - Enforce Pydantic per-type scope validators (`AUTHORIZED_SCANNER` targets/ports, `MAINTENANCE_WINDOW` / `CUSTOMER_EXCEPTION` expiry dates, `AUTHORIZED_DATA_TRANSFER` src/dst/protocol); split `ips` matching into directional `src_ips` vs `dst_ips` per type; forbid empty-metadata blanket approvals on explicit authorization types.
3. **Lifecycle FSM, Validity Boundaries & Overlap Detection (`FND-08`, `FND-10`):**
   - Enforce valid state transition matrix; prevent approving records where `valid_until <= utc_now()`; add `expected_record_version` optimistic locking; align `REVOKE` verification status and `SUPERSEDED` transitions; enforce `historical_applicability` in `grants_auth`; add `ip_network.overlaps()` checks across pending, gap, and active records; remove 2-cohort hardcode in `reconcile_actions:301`.
4. **HMAC-Signed Audit Logs & Verdict Linking (`FND-11`):**
   - Route all CRUD/decision/manual-action events through `AuditService.log(...)` capturing user ID, IP, before/after diffs; persist exact matched `(record_id, record_version)` references in `FourAgentInvestigationTrace`.

---

## Phase 3 — Operational Workflow and UI Improvements (P1/P2/P3 Frontend & UX)

**Target Findings:** `FND-05`, `FND-06` (UI), `FND-15`, `FND-16`
1. **Multi-Entity Assisted Onboarding Modal (`FND-05`):**
   - Replace `handlePrefillGapOnboarding`'s single-IP `ents[0]` copy with a multi-entity onboarding dialog displaying all proposed entities (`ents[0..N]`) with individual checkboxes, editable `context_value`, directional scope fields, shared-vs-individual validity pickers, per-entity evidence inputs, and linked gap/incident references.
2. **Modal Routing Consistency & Type-Aware Forms (`FND-06`, `FND-07`):**
   - Route inline `records` table `Approve`/`Reject`/`Revoke` actions through `authConfirmDialog` and enforce end-of-day UTC normalization on `<input type="date">` `valid_until` pickers.
3. **Maker-Checker & Tenant Audit Access (`FND-15`, `FND-16`):**
   - Prevent self-approval (`created_by == approved_by`) or highlight dual-signoff status; expose tenant-scoped audit history cleanly to `SOC_Manager` / authorized tenant reviewers.

---

## Phase 4 — AI Integration & Production Validation (P1/P2 AI Safety & Verification)

**Target Findings:** `FND-09`, `FND-12`, `FND-13`, `FND-14`
1. **Evidence-Weighed Verdict Governance (`FND-09`):**
   - Fix `VerdictGovernanceEngine.govern:503` so `authorizes_activity=True` never forces `FALSE_POSITIVE` (`VERIFIED_LEGITIMATE_EXCEPTION`) when `ti_malicious`, EDR compromise, or uncovered flows exist; refine `ModularVerdictValidator:605` to escalate conflicting TI + org auth rather than defaulting to `BENIGN_CONTEXT_CONTRADICTION`; require `AutomationGovernor` to verify zero unresolved authorization scope gaps on FP-automated rules.
2. **Agent 2 Investigation Parity & Trust Model Cleanup (`FND-12`, `FND-13`):**
   - Reuse `UniversalPromptEngine.extract_observed_entities(norm_result, rule)` inside `AgentInvestigate` so `domains`, `processes`, `activities`, and `dst_ips` match identically; unify epistemic classification methods and remove dead Redis code.
3. **Full Regression & Adversarial Acceptance Gate (`FND-14`):**
   - Implement the automated pytest + Playwright test suite in [16_TEST_COVERAGE_AND_TEST_PLAN.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/organizational-authorization-audit/16_TEST_COVERAGE_AND_TEST_PLAN.md), run controlled DEV20/Holdout validation, and require UPLA sign-off prior to any production deployment.
