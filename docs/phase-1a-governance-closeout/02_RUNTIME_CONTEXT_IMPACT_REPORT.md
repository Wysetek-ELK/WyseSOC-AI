# Phase 1a Report 2 — Runtime Context Impact & Diagnostic Execution Plan

- **Verification Status:** Server 1 diagnostics on `b79be3e9b1e358d0ab74ad6fa1bdfe310b2f5050` reported **`9 PASS, 1 WARN, 0 FAILED`** (PostgreSQL & Redis `PASS`, `100` contexts with `0` explicit auth, `11` open org gaps, `29` `AUTO_RESOLVED` org gaps, **`1,437` total open manual actions** Phase 2 baseline, `4` invalid non-admin tenant assignments, `3,867` automation policies with `0` enabled / `advisory` mode, `7` dirty deployed files, Alembic `026`). Verbatim Server 1 diagnostic output was not attached locally and direct SSH is blocked by UPLA Gate 2 Enforcement; isolated PostgreSQL/Redis runtime integration (`2` tests in `test_phase1a_pg_redis_integration.py`) could not execute locally because `docker`, `podman`, `wsl`, `psql`, `initdb`, and `redis-server`/`memurai` are not installed on the Windows host.
- **Non-Destructive Guarantee:** Zero live Server 1 PostgreSQL rows, user tenant assignments, `AUTO_RESOLVED` gaps, `7` dirty files, Redis keys, or historical verdicts were modified.

---

## 1. Status of Phase 0a / Phase 1 Runtime Observations (`OBS-01` – `OBS-04`)

| Observation | Runtime Status | Reported Server 1 Summary (`20261215T091740Z`) & Open Gap | Required Follow-Up Path |
|---|---|---|---|
| **OBS-01** (`ais32_organizational_contexts` & `manual_action_items`) | **PARTIAL RUNTIME SUMMARY / DETAIL PENDING** | **Confirmed Counts:** `100` contexts (`63` `SECURITY_POLICY`, `26` `ASSET_INVENTORY`, `11` `INTERNAL_IP_RANGE`, `0` `EXPLICIT_AUTHORIZATION`, `100` missing structured provenance); `11` open org auth gaps; `29` `AUTO_RESOLVED` org gaps; **`1,437` total open manual actions** *(recorded as Phase 2 workload baseline)*. **Open Detail:** Root-cause attribution per row for the `29` `AUTO_RESOLVED` gaps (and `7` dirty files) requires re-running updated `.sh` Section `[1b]` & `[OBS-01c]`. | Operator runs updated [phase1a_server1_readonly_diagnostics.sh](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/phase-1a-governance-closeout/phase1a_server1_readonly_diagnostics.sh) on Server 1 & shares output. |
| **OBS-02** (`users` tenant audit) | **PARTIAL RUNTIME SUMMARY / ACCOUNT TRIAGE PENDING** | **Confirmed Count:** `4` invalid non-admin tenant assignments flagged. **Open Detail:** Masked identities/roles/customers for those `4` accounts plus explicit `Administrator`/`SuperAdmin` global-privilege audit require raw report inspection via `.sh` Section `[OBS-02]` + `[OBS-02b]` before approving tenant updates. | Operator runs `.sh` Section `[OBS-02]`/`[OBS-02b]` & admins approve exact tenant/deactivation decisions. |
| **OBS-03** (PostgreSQL + Redis + workers + isolated integration) | **LIVE CONNECTIVITY PASS / ISOLATED PG+REDIS TESTS NOT EXECUTED** | Live Server 1 PostgreSQL connectivity (`PASS`), Redis connectivity (`PASS`), `3,867` automation policies (`0` enabled, `advisory`), Alembic `026`, SHA `cf452f8`. Local workstation lacks PG/Redis (`5432`/`6379` closed), so `test_phase1a_pg_redis_integration.py` skipped (`2/2` `NOT EXECUTED`). | Run `test_phase1a_pg_redis_integration.py` (`6` scenarios) against isolated staging PG + Redis (`TEST_PG_DATABASE_URL`, `TEST_REDIS_URL`). |
| **OBS-04** (Quantitative DEV20/H100 verdict delta) | **DEFERRED WITH JUSTIFICATION** | Intentionally deferred to revised AIS 4.2i; `0` paid GPU LLM calls executed. `6/6` `SHA256SUMS.txt` verified intact; `AIS_4_2_INDEPENDENT_HOLDOUT` (`150`) & `AIS_3_3_PILOT_COHORT` (`40`) untouched. | Schedule controlled `MODE_C` replay on `DEV20` + `H100` in AIS 4.2i after Phase 1a acceptance. |

---

## 2. Live Context Trust Mix, User Reconciliation (`5` Accounts), `29` `AUTO_RESOLVED` Gaps & `1,437` Open Baseline

1. **User Reconciliation (`Item 1`):**
   | Account ID | Provenance / Purpose Found in Repo | Recommended Admin Action *(Do Not Auto-Apply)* |
   |---|---|---|
   | `u-analyst-eval-test` | **Test Fixture (`test_ais_evaluation_tracking.py#L39,L149`)**: seeded via `AsyncSessionLocal` (`username=eval_analyst`, `role="SOC Analyst"`, `customer="DEFAULT"`, `is_active=True`, hardcoded password) with zero teardown cleanup. | **Deactivate (`is_active=False`) or Delete** from live Server 1 DB; isolate test fixture in future maintenance. |
   | `u-other-tenant-eval-test` | **Test Fixture (`test_ais_evaluation_tracking.py#L40,L150`)**: seeded (`username=eval_other`, `role="SOC Analyst"`, `customer="OTHER_TENANT"`, `is_active=True`). Flagged because `OTHER_TENANT` is not an active production tenant. | **Deactivate (`is_active=False`) or Delete** from live Server 1 DB. |
   | `u-admin-eval-test` | **Test Fixture (`test_ais_evaluation_tracking.py#L38,L148`)**: seeded with **`role="Administrator"`**, `customer="DEFAULT"`, hardcoded `Password123!`, `is_active=True`. **Critical RBAC risk on live server.** | **CRITICAL: Immediately Deactivate (`is_active=False`) or Delete** from live Server 1 DB. |
   | `ea270284-a10c-493e-91cd-fd7377066dd0` | **Legitimate Operational Review Account (`analyst_c`)**: documented in [01_ROOT_CAUSE_ANALYSIS.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/AIS_4_1_CYCLE4E_1/01_ROOT_CAUSE_ANALYSIS.md#L7) and [04_DEPLOYED_UI_VERIFICATION.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/AIS_4_1_CYCLE4E_1/04_DEPLOYED_UI_VERIFICATION.md#L4) as independent 3rd reviewer (`SOC_Manager`). Blocked by `FND-02` if `customer` is `DEFAULT`/`NULL`. | **Assign explicit single tenant** (or temporarily deactivate between benchmark cycles if cross-tenant scope is unintended). |
   | `295523f1-2dd2-4e2c-8f5e-c70595bdb193` | **Runtime UUID (Not in Static Repo)**: Flagged non-admin account likely from Cycle 4 dual-review seeding (`analyst_a`/`analyst_b`) or manual DB onboarding. Must inspect Server 1 `users` + `audit_logs` before deciding. | **Confirm username & last login** from Server 1; assign explicit tenant if active operational reviewer, otherwise deactivate. |
   - **Global Privileges (`Administrator`/`SuperAdmin`):** Verified in `tenant_scope.py#L34` (`is_platform_admin` grants cross-tenant scope only to `Administrator`/`SuperAdmin`). Confirm via `[OBS-02b]` output that only intended operators (and zero `*-eval-test` accounts) remain active admins.

2. **Zero Explicit Authorizations Across `100` Live Context Rows (`Item 5`):**
   - Server 1 contains `63` `SECURITY_POLICY` (`DESCRIPTIVE_INTELLIGENCE`), `26` `ASSET_INVENTORY` (`VERIFIED_INVENTORY`), `11` `INTERNAL_IP_RANGE` (`VERIFIED_INVENTORY`), and `0` `EXPLICIT_AUTHORIZATION` rows.
   - Verified in source and `test_phase1a_100_existing_inventory_policy_ranges_usable_without_granting_authorization`: all `100` stay usable as technical enrichment (`VERIFIED_MATCH`) while `authorizes_activity=False`, `grants_authorization=False`, and `MA-ORG` resolution rejects closing gaps from them.

3. **Deterministic Reconciliation Plan for the `29` `AUTO_RESOLVED` Gaps (`Item 2` of Closeout):**
   - Reported mix: **`27` P0, `2` P1, `29` with `0` context references, `29` with `reconciliation_status=UNSET`, `10` with `0` recorded entities** (caused historically in `reconcile_actions` L434–L745 when prior `dedup_key`s disappeared from `seen_keys`).
   - **Deterministic 4-Bucket Triage (Preserve `audit_history_json`; Require Admin Approval to Reopen):**
     - *Valid resolution:* Authoritative DB has active `APPROVED` + `VERIFIED` + `has_verified_structured_provenance`-valid explicit authorization covering all entities/rules (`0` currently qualify because Server 1 has `0` explicit authorizations).
     - *Duplicate / obsolete:* Superseding active `MA-ORG` open gap already covers `(tenant, context_type, scope)` OR belongs to the `10` `0`-entity cohort/dedup artifacts (retain closed, tag `OBSOLETE_SUPERSEDED` upon approval).
     - *Still unresolved:* Non-empty `observed_entities` without superseding open gap & zero explicit authorization -> **selective reopen** (`status="OPEN"`, append `REOPENED_NO_EXPLICIT_AUTHORIZATION` to `audit_history_json`).
     - *Insufficient historical evidence:* Remainder of `0`-entity rows with stale/incomplete references -> keep quarantined from authorization grants and triage within Phase 2.

4. **Deployment File Verification & `backend/.env.bak.` Protection (`Item 3`):**
   - `.gitignore` updated (`backend/.env.bak*`, `*.env.bak*`) so Server 1 `backend/.env.bak.` can never be staged/pushed via Git.
   - Verifying all `7` dirty paths verbatim, confirming `chmod` permission-only diff on `.sh` (`git diff -p`), verifying provenance of untracked runtime artifacts, and running `chmod 600` / secure relocation off `/opt/wysesoc-ai` on `backend/.env.bak.` require verbatim Server 1 diagnostic output or operator approval (zero auto-delete/reset).
   - **Phase 2 Operational Workload Baseline:** **`1,437` total open `manual_action_items`** (plus `11` open org gaps) recorded as the Phase 2 baseline.

---

## 3. Historical Verdict, Learning Rule & Cache Impact

- **Historical Verdicts & Learning Rules:** Existing stored DB `ai_verdict` JSON blobs and `rule_learning_profiles` counters remain untouched. Phase 1a code ensures future evaluations never apply unverified legacy context or retroactive post-incident authorizations (`historical_applicability=False` default), and `AutomationGovernor` Barrier 13 blocks auto-closure only on tenant-, incident-, entity-, and rule-matched `OPEN` gaps (auto-closure stays globally disabled).
- **Redis Cache Impact (`OBS-03`):** `invalidate_tenant_cache` safely skips/catches missing local Redis without blocking DB transactions; live Server 1 `ais32*` namespace keys & TTLs must be captured via the bounded `SCAN` step in Section `[OBS-03]` before cutover.

---

## 4. Operator Read-Only Server 1 Diagnostic Script (`Section 12`)

- **Deliverable Script:** [phase1a_server1_readonly_diagnostics.sh](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/phase-1a-governance-closeout/phase1a_server1_readonly_diagnostics.sh)
- **Safety Guarantees & Reconciliation Upgrades (`bash -n` exit `0`, `PYCODE_AST_OK`):**
  - **Safe Sync PG Driver Selection (`Item 1`):** Prefers project venv interpreter (`venv/bin/python3` / `venv/bin/python` / `.venv/bin/python*`) and auto-detects installed sync drivers (`psycopg2` -> `postgresql+psycopg2://`, `psycopg` -> `postgresql+psycopg://`, `pg8000` -> `postgresql+pg8000://`) with zero dependency installs and zero SQLite fallback.
  - **Deep Read-Only Reconciliation Sections (`Items 2, 3, 4, 7`):** Captures `git status --porcelain` & `git diff --stat` (`7` dirty files classification), `[OBS-01c]` (`29` `AUTO_RESOLVED` org gaps + `audit_logs` summary), `[OBS-02b]` (masked `Administrator`/`SuperAdmin` + `4` flagged non-admin accounts), and `[LIVE-SMOKE]` (`/api/health` + unauthenticated `/api/ais32/org-context` fail-closed `401`/`403` + `/login`), all under `umask 077`, `chmod 600`, `BEGIN TRANSACTION READ ONLY`, timeouts, and secret redaction.
- **Exact Operator Run Instructions on Server 1 (`172.26.41.240`):**
  ```bash
  # 1. Copy or sync hardened phase1a_server1_readonly_diagnostics.sh to /opt/wysesoc-ai/docs/phase-1a-governance-closeout/
  chmod 700 /opt/wysesoc-ai/docs/phase-1a-governance-closeout/phase1a_server1_readonly_diagnostics.sh
  /opt/wysesoc-ai/docs/phase-1a-governance-closeout/phase1a_server1_readonly_diagnostics.sh /opt/wysesoc-ai
  # 2. Verify restrictive report permissions (0600) and inspect sanitized diagnostic output before sharing
  ls -l /tmp/phase1a_server1_diagnostics_*.txt
  ```
- **Isolated Staging PostgreSQL & Redis Integration Execution (When Isolated Targets Are Available):**
  ```bash
  export TEST_PG_DATABASE_URL="postgresql+asyncpg://<isolated_user>:<pass>@<pg_host>:5432/<isolated_db>"
  export TEST_REDIS_URL="redis://<redis_host>:6379/0"
  ./backend/venv/bin/python -m pytest backend/tests/test_phase1a_pg_redis_integration.py -v
  ```
  *(Creates & drops an ephemeral `p1a_iso_*` PostgreSQL schema and ephemeral `ais32:org_ctx:p1a_iso_*` Redis keys without mutating production schemas.)*

---

## 5. Required Genuine Administrator Actions (Pending `OBS-01..03` Report)

1. Run updated `phase1a_server1_readonly_diagnostics.sh` on Server 1 and share the sanitized output report to inspect the `7` dirty files (`[1b]`), `4` flagged non-admin accounts + Admin review (`[OBS-02]`/`[OBS-02b]`), and `29` `AUTO_RESOLVED` org gap details (`[OBS-01c]`).
2. Explicitly approve tenant assignment, test-fixture quarantine, or deactivation for each of the `4` flagged non-admin accounts **without modifying live users automatically**.
3. Review the `[OBS-01c]` reconciliation table to decide which of the `29` `AUTO_RESOLVED` org gaps require explicit reopening alongside the `11` currently open org gaps.
4. Execute `test_phase1a_pg_redis_integration.py` (`6` scenarios) against an isolated PostgreSQL + Redis instance (never production DB).
5. Track the **`1,437` open manual actions** as the Phase 2 automation/prioritization workload baseline.
