# Phase 1 Report 2 — Context Impact Assessment, Runtime Observations & Non-Destructive Migration Strategy

- **Assessment Mode:** Non-Destructive Code-Level Impact & Guardrail Analysis + Read-Only Server 1 Verification Runbook.
- **Strict Compliance:** Zero production database rows, user tenant assignments, historical verdicts, or the `11` open authorization gaps were modified or approved during Phase 1.

---

## 1. Status of Four Runtime-Unverified Phase 0a Observations (`OBS-01` – `OBS-04`)

| Observation | Phase 1 Verification Status | Local Isolated Evidence | Live Server 1 Action Required (Runbook in Section 5) |
|---|---|---|---|
| **OBS-01** (`ais32_organizational_contexts` & `manual_action_items` inventory) | **NOT EXECUTED — RUNTIME ACCESS REQUIRED** *(Direct SSH to `172.26.41.240` blocked by UPLA Gate 2 Enforcement)* | Conservative runtime eligibility guard (`legacy_evidence_ok`, `has_bounded_scope`, `ownership_ambiguous`, `requires_change_ticket`) verified in `OrganizationalContextService.resolve_relevant_context` via `test_fnd07_fnd08_directional_scope_lifecycle_and_legacy_eligibility_guard`. | Authorized DB operator runs read-only SQL grouping prior UI observations (`~100` approved, `11` org gaps, `7` Demo-SOC gaps, `0` overlaps — treated strictly as unconfirmed prior UI figures until SQL executes). |
| **OBS-02** (`users` invalid tenant assignments: `NULL`, `""`, `"DEFAULT"`) | **NOT EXECUTED — RUNTIME ACCESS REQUIRED** *(UPLA Gate 2 SSH block)* | Fail-closed denial for non-admin `NULL`/`""`/`"DEFAULT"` users verified in isolated FastAPI/SQLite tests (`test_fnd02_rbac_fail_closed_null_and_default_customer_and_superadmin_parity`). | Run read-only SQL on active non-admin `users` **before** enabling Phase 1 fail-closed cutover in production so legitimate analysts are not locked out without explicit admin reassignment approval. |
| **OBS-03** (Live Redis `ais32*` namespace/TTL & worker concurrency) | **PARTIALLY VERIFIED:** Live Server 1 Redis = **NOT EXECUTED — RUNTIME ACCESS REQUIRED**; Isolated concurrency & version lock = **PASSED** | `test_obs03_isolated_concurrent_batch_and_nonblocking_cache_invalidation` & `test_fnd06_atomic_batch_rollback_and_ma_org_resolve_guard` verified optimistic `record_version`, SAVEPOINT batch atomicity, and `invalidate_tenant_cache` in isolated SQLite. | Authorized Server 1 operator executes non-blocking `redis-cli --scan --pattern 'ais32*'` (NEVER `KEYS`) and `TTL` sampling (no flush/mutation) + isolated staging concurrency benchmark. |
| **OBS-04** (Quantitative DEV20/H100 verdict delta post-`FND-01`/`07`/`09`) | **DEFERRED WITH JUSTIFICATION** *(Section 16: deferred to AIS 4.2i)* | Safety logic (`Scenario A/B/F`, TI conflict escalation, partial coverage escalation, `Barrier 13`) unit-verified without executing paid/live GPU LLM calls. | Execute controlled `MODE_C` replay on `AIS_4_1_DEV20` & `AIS_3_0_INDEPENDENT_HOLDOUT_100` during AIS 4.2i, keeping 150-incident `AIS_4_2_INDEPENDENT_HOLDOUT` strictly unexposed. |

---

## 2. Classification & Conservative Protection of Existing Runtime Records

Phase 1 **does not** assume all previously `APPROVED` UI records represent valid `EXPLICIT_AUTHORIZATION`, and **never** deletes, auto-revokes, or rewrites existing DB records or historical verdicts. Instead, Phase 1 activates a **non-destructive runtime eligibility guard** inside `OrganizationalContextService.resolve_relevant_context` (`backend/app/services/organizational_context_service.py`):

1. **Epistemic Tier Separation (Trust Model Levels 1–4):**
   - `LEVEL 1 — Verified Inventory` (`ASSET_INVENTORY`, `CRITICAL_ASSET`, `SERVER_CLASSIFICATION`, `DEVICE_OWNERSHIP`, etc.) & `LEVEL 2 — Observed Activity` (`NETWORK_ZONE`, unscoped `SERVICE_ACCOUNT`/`AUTOMATED_PROCESS`) & `LEVEL 3 — Configured Technical Permission` (`SECURITY_POLICY`): Never populate `grants_authorization=True` (`_NON_AUTHORIZING_INFRA_TYPES`). Only inject contextual enrichment unless a scoped explicit rule applies (`SERVICE_ACCOUNT`/`AUTOMATED_PROCESS` with explicit `allowed_rules`/`allowed_activities`).
   - `LEVEL 4 — Explicit Organizational Authorization` (`AUTHORIZED_SCANNER`, `AUTHORIZED_DNS_SERVER`, `APPROVED_EXTERNAL_DESTINATION`, `AUTHORIZED_DATA_TRANSFER`, `MAINTENANCE_WINDOW`, `APPROVED_CONFIG_CHANGE`, `CUSTOMER_EXCEPTION`, etc.): Eligible to set `grants_authorization=True` **only** when every runtime safety invariant holds.
2. **Legacy Record Quarantine Filter (Zero DB Mutation at Evaluation Time):**
   - `legacy_evidence_ok`: For any authorization candidate (`is_auth_candidate=True`), `cls._has_valid_evidence(rec_meta)` **must pass** (`>= 4` chars, not matching `_PLACEHOLDER_EVIDENCE_VALUES` such as `n/a`, `tbd`, `none`, `test`, `placeholder`, `approved`, `ok`, `manual`). Existing `APPROVED` rows created historically without valid supporting evidence remain visible in the registry for admin review (`requires revalidation`) and **are silently blocked from granting `authorizes_activity=True` or forcing FP verdicts**.
   - `has_bounded_scope`: Blocks unscoped `"*"` or empty-scope rows from granting broad authorization (`FND-07`).
   - `ownership_ambiguous`: Any row marked `ownership_ambiguous=True` or assigned to `DEFAULT`/`NULL`/invalid tenant is quarantined (`grants_authorization=False`, `scope_limitation="Ambiguous ownership quarantined"`).
   - `requires_change_ticket`: Quarantined from granting authorization until ticket evidence is linked.
   - `historical_applicability`: When `metadata_json["historical_applicability"] is False` and `incident_timestamp < rec.created_at`, retroactive authorization is blocked (`hist_ok=False`), preventing newly approved context from rewriting the legitimacy of older incidents.

---

## 3. Impact Assessment Scope (Tenants, Gaps, Historical Verdicts & Cache/Workers)

- **Existing Tenants & Unassigned Accounts (`FND-02`):** Non-admin accounts in Server 1 PostgreSQL having `customer IS NULL`, `""`, or `"DEFAULT"` will immediately transition from fail-open access to **HTTP 403 / empty tenant list** upon deploying Phase 1. Administrators must audit `OBS-02` output first and obtain approval to assign explicit customer names (e.g., `Demo-SOC`, `GDC_NOC`) before restart.
- **Open Authorization Gaps (`~11` UI-observed, incl. `7` Demo-SOC):** Preserved untouched in `OPEN` state. Once Phase 1 is deployed and `reconcile_actions` runs, existing open `AUTHORIZED_SCANNER` gaps will evaluate each observed entity individually instead of clearing on single-IP onboarding. `AutomationGovernor` **Barrier 13** (`barrier_13_no_open_org_auth_gaps`) ensures automated incident closure stays blocked whenever an applicable `OPEN` `ORGANIZATIONAL_AUTHORIZATION` gap exists.
- **Historical Verdicts, FP Overrides & Learning Rules:** Historical DB verdicts and `AuditLog` rows are left unmodified for evidentiary integrity. Phase 2 / shadow-mode replay (prior to AIS 4.2i baseline lock) will flag any historical `FALSE_POSITIVE` overrides driven solely by `VERIFIED_LEGITIMATE_EXCEPTION` or unverified context records for non-destructive shadow re-evaluation. Automated closure (`operational_verdict_publication_enabled` / `dry_run=True` default & inactive policies) remains **disabled**.
- **Workers & Redis Caches (`OBS-03`):**
  - Celery triage (`triage_incident_task` / `_execute_incident_triage_core`) now accepts & validates `expected_customer`, raising `PermissionError` (never retried) if the incident's persisted tenant diverges or is `DEFAULT`/empty.
  - `OrganizationalContextService` batch operations execute inside DB savepoints (`db.begin_nested()`), increment `record_version`, and trigger `invalidate_tenant_cache(tenant)` only after transaction commit.

---

## 4. Non-Destructive Migration & Revalidation Strategy (Phase 2 Execution Preview)

1. **Step 1 — Read-Only Inventory (`OBS-01`, `OBS-02`, `OBS-03`):** Run diagnostics queries below; classify every `APPROVED` row into: `Valid Explicit Auth`, `Inventory/Tech Only` (reclassify non-authorizing types if mislabeled), `Missing/Placeholder Evidence` (soft-quarantine via existing guard -> route to Admin Action Center), `Incomplete Scope/Wildcard`, `Expired/Revoked`, or `Cross-Tenant / DEFAULT Risk`.
2. **Step 2 — Administrator Revalidation Queue (Zero Silent Deletion):** Present legacy incomplete/unverified records in a dedicated revalidation batch for SOC Administrators to supply change tickets/valid scope or mark `UNKNOWN`/`REVOKED`.
3. **Step 3 — Shadow-Mode Historical Replay:** Re-run verdict comparison in shadow mode respecting `incident_timestamp` (as-of validity) before proposing any operator review of historical overrides.

---

## 5. Authorized Read-Only Server 1 Execution Commands (`OBS-01` – `OBS-03`)

*(To be executed by an authorized operator on `verdictum-core-01` after Gate 1 / pre-Gate 2 review; zero writes)*

```sql
-- OBS-01a: Inventory of ais32_organizational_contexts by tenant, status, and context_type
SELECT customer, context_type, approval_status, verification_status, COUNT(*) AS row_count,
       SUM(CASE WHEN valid_until IS NOT NULL AND valid_until < NOW() THEN 1 ELSE 0 END) AS expired_count
FROM ais32_organizational_contexts
GROUP BY customer, context_type, approval_status, verification_status
ORDER BY customer, row_count DESC;

-- OBS-01b: Open/unresolved organizational manual action gaps
SELECT customer, category, status, COUNT(*) AS gap_count
FROM manual_action_items
WHERE category = 'ORGANIZATIONAL_AUTHORIZATION'
GROUP BY customer, category, status
ORDER BY customer, gap_count DESC;

-- OBS-02: Active non-admin accounts with NULL, empty, or DEFAULT tenant assignments
SELECT id, username, role, customer, is_active
FROM users
WHERE is_active = TRUE
  AND role NOT IN ('Administrator', 'SuperAdmin')
  AND (customer IS NULL OR BTRIM(customer) = '' OR UPPER(BTRIM(customer)) = 'DEFAULT');
```

```bash
# OBS-03: Non-blocking Redis key & TTL inspection (NEVER use blocking KEYS in production)
redis-cli --scan --pattern 'ais32*' | head -n 100
```

---

## 6. Prioritized Genuine Administrator Actions (Pending Operator Sign-Off)

1. **[P0 Pre-Deployment]** Execute `OBS-02` SQL on Server 1 and approve explicit tenant binding for any active non-admin user currently assigned `NULL`/`""`/`DEFAULT`.
2. **[P0 Post-OBS-01]** Review any legacy `APPROVED` `ais32_organizational_contexts` rows flagged as lacking supporting evidence or bounded scope (`legacy_evidence_ok=False`), and either attach verified tickets/scope or explicitly revoke.
3. **[P1 Ongoing]** Resolve the open organizational authorization gaps using the multi-entity onboarding workflow (supplying supporting evidence & scoped entities per customer) once Phase 1 is deployed through Gate 1 + Gate 2.
