# 17 — Consolidated Findings Register (Classified by Priority)

**Summary Counts:** `16 Confirmed Findings` (`4 P0`, `6 P1`, `4 P2`, `2 P3`) + `4 Suspected / Runtime-Unverified Items`.

---

## P0 — Critical Findings

### FND-01: Premature Cohort Gap Auto-Resolution Across Multi-Entity Proposals
- **Priority:** `P0 — Critical` | **Verification:** `CONFIRMED (Static Code)`
- **Location:** [`backend/app/services/manual_action_center_service.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py#L244-L255) (`_is_scope_authorized`, L244–255; `reconcile_actions`, L315–369, L619–634); [`organizational_context_service.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L1051-L1060)
- **Code Evidence:** `_is_scope_authorized(cust, ctype, rules_set)` returns `True` if ANY single `APPROVED` record matches `(customer, context_type)` and `not rec_rules or rules_set.issubset(rec_rules)`, without checking `observed_entities` (`match_pattern`). Line 315 skips gap generation whenever `org_pending_groups` has ANY pending record for `(cust, ctype)`.
- **Existing vs Expected Behaviour:** Approving 1 IP (`172.26.27.49`) auto-resolves the entire 7-IP `ManualActionItem` gap (`status="AUTO_RESOLVED"`), erasing the other 6 unauthorized scanner IPs from Review Queue and Manual Action Center. Expected: entity-level reconciliation tracking each proposed entity independently until every entity/scope is explicitly authorized or dispositioned.
- **Impact:** Security: 6 unauthorized IPs remain active attack/scan vectors without review. Operational: Admins believe the gap is closed. AI Verdict: Incidents from the other 6 IPs keep getting `UNKNOWN` context and abstaining.
- **Affected Scope:** All multi-entity gaps across all tenants (`Demo-SOC`, `GDC_NOC`, etc.).
- **Remediation & Tests:** Pass remaining entity set to `_is_scope_authorized`, compute unmatched subset (`remaining_entities`), preserve `OPEN` `ManualActionItem` with remaining entities/incidents until `len(remaining_entities) == 0`; add unit/integration test `test_multi_entity_7_ip_gap_partial_approval_retains_remaining_6`.

### FND-02: Cross-Tenant Access Bypass via `user.customer = None / "DEFAULT"` & `SuperAdmin` Parity Defect
- **Priority:** `P0 — Critical` | **Verification:** `CONFIRMED (Static Code)`
- **Location:** [`backend/app/api/ais32_intelligence.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/ais32_intelligence.py#L755-L1038) (L757, L767, L860, L862, L901, L923, L949, L987, L1020, L1035), [`tenant_scope.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/tenant_scope.py#L26-L35), [`organizational_context_service.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L380), [`deps.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/deps.py#L98)
- **Code Evidence:** `if current_user.role != "Administrator" and user_cust and user_cust != "DEFAULT"` and `effective_tenant_scope` (`return cust if cust else None`).
- **Existing vs Expected Behaviour:** Non-admin `SOC Analyst` / `Read-Only Viewer` with `customer=None` or `"DEFAULT"` bypasses tenant isolation to read all customers' org records, review queues, checklists, manual actions, and create `PENDING` records inside arbitrary tenants. Meanwhile `SuperAdmin` (permitted by `require_admin`) fails `role == "Administrator"`. Expected: Fail closed (`403`) for any non-platform-admin lacking an explicit single-tenant `customer`, and unify checks on `is_platform_admin(current_user)`.
- **Impact:** Critical cross-tenant confidential inventory/exception disclosure and cross-tenant record injection (`FND-04` multiplier).
- **Remediation & Tests:** Fail closed when non-admin `customer` is empty/null/`DEFAULT`; replace `role == "Administrator"` with `is_platform_admin(current_user)`.

### FND-03: `auto_approve=True` & Non-`AUTO_DISCOVERY` Evidence / Ambiguity Bypasses
- **Priority:** `P0 — Critical` | **Verification:** `CONFIRMED (Static Code)`
- **Location:** [`backend/app/services/organizational_context_service.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L268-L357) (L315–337, L385–396), [`Ais32IntelligencePanel.tsx`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx#L371)
- **Code Evidence:** `create_context_record` unconditionally sets `approval_status="APPROVED"` when `auto_approve=True` without checking supporting evidence or `ownership_ambiguous`; `approve_or_revoke_record:395` checks `has_ev` **only** when `source_system.upper().startswith("AUTO_DISCOVERY")`. Frontend line 371 automatically sends `auto_approve: isAdmin`.
- **Existing vs Expected Behaviour:** Explicit authorizations can be activated with zero evidence, ambiguous tenant ownership, or `MANUAL_ADMIN` empty reasons. Expected: Backend must enforce valid supporting evidence & non-ambiguous tenant on EVERY `EXPLICIT_AUTHORIZATION` approval (and disallow un-evidenced `auto_approve`).
- **Impact:** Unverified or unsupported authorizations can enter active registry and force AI `FALSE_POSITIVE` verdicts (`FND-09`).
- **Remediation & Tests:** Enforce evidence and tenant validation in both `create_context_record` (when `auto_approve=True`) and `approve_or_revoke_record` regardless of `source_system`.

### FND-04: Unescaped & Unscanned Org Context Interpolated Directly Into LLM `sys_prompt`
- **Priority:** `P0 — Critical` | **Verification:** `CONFIRMED (Static Code)`
- **Location:** [`universal_prompt_engine.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/universal_prompt_engine.py#L1065-L1079) (L1065–1079, L1443–1459), [`intelligence_package_builder.py`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/intelligence_package_builder.py#L49-L64)
- **Code Evidence:** `org_lines.append(f"- [{mrec.get('context_type')}] {mrec.get('context_value')} ...")` inserted into `sys_prompt`; `detect_prompt_injection_signals` scans only raw events/rule text.
- **Existing vs Expected Behaviour:** Arbitrary multiline text in `context_value` or `match_pattern` enters `sys_prompt` unescaped without delimiter sandboxing or injection filtering. Expected: Structured JSON serialization inside `<UNTRUSTED_ORG_CONTEXT_DATA>` user-message blocks with injection scanning, length limits, and control-character stripping at ingress and prompt assembly.
- **Impact:** High risk of LLM prompt hijacking and policy instruction override inside `Qwen3-14B-AWQ`.
- **Remediation & Tests:** Strip newlines/control sequences, scan org context in `detect_prompt_injection_signals` (holding on match), and move context values out of `sys_prompt` into delimited structured JSON in `user_content`.

---

## P1 — High Findings

### FND-05: `Onboard Authorization` Discards Remaining 6 Entities (`ents[0]` Only Bug)
- **Priority:** `P1 — High` | **Verification:** `CONFIRMED (Static Code)`
- **Location:** [`Ais32IntelligencePanel.tsx`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx#L486-L495) (`handlePrefillGapOnboarding`, L486–495; Form, L1829–1861; Button, L2494)
- **Code Evidence:** `if (ents.length > 0) setNewPattern(String(ents[0]));` discards `ents[1..6]`, leaves `newValue` empty, drops gap ID and incident references.
- **Remediation:** Replace form prefill with a dedicated multi-entity Review Queue Onboarding modal rendering all `observed_entities` with per-entity checkboxes, scope, evidence, and validity inputs submitting atomically via multi-record endpoint.

### FND-06: Weak Evidence Validation, Non-Atomic Batch Loop, Modal Bypass & Unguarded `MA-ORG` Resolution
- **Priority:** `P1 — High` | **Verification:** `CONFIRMED (Static Code)`
- **Location:** [`organizational_context_service.py:389-396, 450, 1751-1785`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L1751-L1785), [`manual_action_center_service.py:796-817`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py#L796-L817), [`Ais32IntelligencePanel.tsx:411-421, 2027-2064`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx#L2027-L2064)
- **Code Evidence:** Backend `has_ev` passes on 1 char; `batch_decide_records` commits inside `approve_or_revoke_record` (`L450`) per item (partial commits on error) and applies one string across N records; inline `records` table buttons bypass `authConfirmDialog`; `resolve_action` fails to check underlying `OrganizationalContextRecord` approval on `ORGANIZATIONAL_AUTHORIZATION` tasks.
- **Remediation:** Minimum length + placeholder denylist + structured evidence schema (`evidence_type`, `evidence_ref`, `authorizing_authority`); single atomic DB transaction per batch; route `records` table actions through `authConfirmDialog`; enforce underlying org-context guard in `resolve_action`.

### FND-07: Generic Single-Entity Schema, Permissive Tenant-Wide Defaults & Non-Directional IP Matching
- **Priority:** `P1 — High` | **Verification:** `CONFIRMED (Static Code)`
- **Location:** [`ais32_intelligence.py:75-110`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/models/ais32_intelligence.py#L75-L110), [`organizational_context_service.py:136-218, 768-832`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L136-L218)
- **Code Evidence:** `_scope_allows_incident` returns `(True, None)` when `meta` is empty; `match_pattern` checks `any(_ip_matches_pattern(ip, pat) for ip in ips)` across undirected `src + dst + reporting` IPs.
- **Remediation:** Enforce type-specific required scope schemas per `context_type` (fail closed if `AUTHORIZED_SCANNER` lacks targets/ports or `MAINTENANCE_WINDOW` lacks timestamps) and enforce directional (`src_ips` vs `dst_ips`) entity matching.

### FND-08: Unconstrained Lifecycle Transitions, Stale `REVOKE` Status, Midnight Date Truncation & Ignored `historical_applicability`
- **Priority:** `P1 — High` | **Verification:** `CONFIRMED (Static Code)`
- **Location:** [`organizational_context_service.py:383-425, 404, 695, 742-750, 817-856`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L383-L425), [`Ais32IntelligencePanel.tsx:368`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx#L368)
- **Code Evidence:** Direct transition from `REVOKED`/`REJECTED`/expired to `APPROVED`; no `SUPERSEDED` state; `REVOKE` leaves `verification_status="VERIFIED"`; `historical_applicability` returned at line 855 is absent from `grants_auth` (L817–823); optimistic version locking absent.
- **Remediation:** Explicit FSM transition table, expire-at-approval guard, `expected_record_version` optimistic check, enforce `historical_applicability`, and end-of-day UTC normalization.

### FND-09: `VerdictGovernanceEngine` Unconditional `FALSE_POSITIVE` Override & Validator Blanket `TRUE_POSITIVE` Block
- **Priority:** `P1 — High` | **Verification:** `CONFIRMED (Static Code)`
- **Location:** [`verdict_governance_engine.py:456-464, 503-505`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/verdict_governance_engine.py#L503-L505), [`modular_verdict_validator.py:605-612`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/modular_verdict_validator.py#L605-L612), [`intelligence_package_builder.py:412-416`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/intelligence_package_builder.py#L412-L416)
- **Code Evidence:** `if has_verified_exception and covers_represented: policy_verdict = GovernedClassification.FALSE_POSITIVE` runs before checking `ti_malicious`, EDR compromise, or out-of-scope secondary entities; `ModularVerdictValidator:605` rejects TP with `BENIGN_CONTEXT_CONTRADICTION` purely on `has_org_auth`.
- **Remediation:** Escalate to `ANALYST_REVIEW` whenever `has_verified_exception` coexists with `ti_malicious`, EDR compromise, or incomplete entity/flow coverage (`covers_all_represented_activity` explicitly computed, never defaulted to `True`).

### FND-10: Hardcoded 2-Cohort Discovery, Pending-Record Suppression & CIDR Overlap Blindspot
- **Priority:** `P1 — High` | **Verification:** `CONFIRMED (Static Code)`
- **Location:** [`manual_action_center_service.py:301, 315`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py#L300-L318), [`organizational_context_service.py:1650-1677`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L1650-L1677)
- **Code Evidence:** Line 301 ignores cohorts beyond `AIS_4_1_DEV20` & `AIS_3_0_INDEPENDENT_HOLDOUT_100`; line 315 suppresses gap if any pending record exists; lines 1650–1677 compare exact pattern strings only.
- **Remediation:** Dynamically include eligible operational cohorts/unmapped incidents; compare `ipaddress.ip_network.overlaps()` across pending, gap, and existing approved records.

---

## P2 — Medium Findings

- **FND-11:** Unsigned `AuditLog` ORM inserts bypass `AuditService.log(...)`, omitting HMAC `signature`, `user_id`, `ip_address`, and before/after diffs (`organizational_context_service.py:340, 433, 519`; `manual_action_center_service.py:833`; `audit_service.py:42-93`), and `FourAgentInvestigationTrace` drops matched org-context `id`/`record_version` pairs (`agent_investigate.py:740-744`).
- **FND-12:** `AgentInvestigate` (`agent_investigate.py:604-630`) manually extracts only `ips`, `hosts`, `users`, `ports`, dropping `domains`, `processes`, `activities`, and `dst_ips` compared to `UniversalPromptEngine.extract_observed_entities`.
- **FND-13:** Dual overlapping epistemic classifiers (`classify_epistemic_category` vs `classify_authorization_classification`) and dead Redis invalidation code (`_REDIS_PREFIX` write-only, `organizational_context_service.py:246-265`).
- **FND-14:** Significant automated test blindspots across multi-entity gap retention, `customer=None`/`DEFAULT` RBAC, non-atomic batch rollback, org-context prompt injection, and conflicting TI + scanner coexistence.

## P3 — Low Findings

- **FND-15:** Self-approval permitted (same admin/analyst creates, edits, approves); inline `records` table UX diverges from `review_queue` confirmation modal workflow.
- **FND-16:** `get_record_audit_history` service method (`organizational_context_service.py:1399`) lacks tenant check and `/audit-history` route (`require_admin`) blocks tenant `SOC_Manager` owners.

---

## Suspected / Unverified Runtime Observations (Outside Static Source Scope)

1. Exact PostgreSQL row breakdown behind the UI observation (`100` approved, `11` gaps, `7` Demo-SOC gaps, `0` overlaps) cannot be verified without executing DB read queries against the live instance.
2. Whether any non-admin users in the deployed database have `customer IS NULL` or `customer = 'DEFAULT'` (triggering `FND-02`) is unverified at runtime.
3. Live `Redis` key state and Celery/background task timing during concurrent batch edits are unverified statically.
4. Quantitative DEV20 / Holdout verdict precision delta from fixing `FND-01`, `FND-07`, and `FND-09` requires post-remediation controlled evaluation.
