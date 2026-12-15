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
   | `u-analyst-eval-test` | **Test Fixture (`test_ais_evaluation_tracking.py#L39,L149`)**: **`eval_analyst` DEACTIVATED by Admin via GUI**. Verified in [users.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/users.py#L137-L160) & [deps.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/deps.py#L58-L75) that `PATCH /api/users/{id}` sets `is_active=False`, calls `TokenRevocationService.invalidate_user_sessions` (`token_invalid_before`), and logs `USER_UPDATE` in `AuditLog` preserving history. *(3 UPLA smoke tests verified `:memory:` SQLite only; `test_ais_evaluation_tracking.py` hardened.)* | **COMPLETED BY ADMIN.** Confirm session revocation & `AuditLog` entry in Server 1 read-only check. |
   | `u-other-tenant-eval-test` | **Test Fixture (`test_ais_evaluation_tracking.py#L40,L150`)**: **`eval_other` DEACTIVATED by Admin via GUI** via `PATCH /api/users/{id}` (`TokenRevocationService.invalidate_user_sessions` + `AuditLog` preserved). | **COMPLETED BY ADMIN.** Confirm `USER_UPDATE` audit entry on Server 1. |
   | `u-admin-eval-test` | **Test Fixture (`test_ais_evaluation_tracking.py#L38,L148`)**: **`eval_admin` DEACTIVATED by Admin via GUI** (`is_active=False`, sessions/JWTs revoked via `token_invalid_before`, `AuditLog` preserved). | **COMPLETED BY ADMIN.** Confirm `is_active=False` & `token_invalid_before` non-null on Server 1. |
   | `ea270284-a10c-493e-91cd-fd7377066dd0` | **Legitimate Operational Review Account (`analyst_c`, `SOC_Manager`)**: adjudicated `10/20` `AIS_4_1_DEV20` blind conflicts ([01_FINAL_GT3_CERTIFICATION_RECONCILIATION.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/AIS_4_1_CYCLE4F/01_FINAL_GT3_CERTIFICATION_RECONCILIATION.md)). Retained active pending authorized tenant decision *(never assign solely by historical incident frequency)*. | **Retain account & GT-3 history; obtain explicit authorized tenant scope** (via `PATCH /api/users/{id}` + `AuditLog`, never unsigned SQL). |
   | `295523f1-2dd2-4e2c-8f5e-c70595bdb193` | **Runtime Non-Admin Account (`tenant_b_user`)**: retained pending authorized tenant reconciliation on Server 1 (`PATCH /api/users/{id}` + `AuditLog`). | **Verify authorized customer assignment or deactivate via User Management API** with explicit admin approval. |
   - **Global Privileges (`Administrator`/`SuperAdmin`):** Verified in `tenant_scope.py#L34` (`is_platform_admin` grants cross-tenant scope only to `Administrator`/`SuperAdmin`). User updates & deactivations MUST execute through User Management APIs (`PATCH /api/users/{id}`) + `AuditLog`/`AuditService`, never unsigned raw SQL.

2. **Zero Explicit Authorizations Across `100` Live Context Rows (`Item 5`):**
   - Server 1 contains `63` `SECURITY_POLICY` (`DESCRIPTIVE_INTELLIGENCE`), `26` `ASSET_INVENTORY` (`VERIFIED_INVENTORY`), `11` `INTERNAL_IP_RANGE` (`VERIFIED_INVENTORY`), and `0` `EXPLICIT_AUTHORIZATION` rows.
   - Verified in source and `test_phase1a_100_existing_inventory_policy_ranges_usable_without_granting_authorization`: all `100` stay usable as technical enrichment (`VERIFIED_MATCH`) while `authorizes_activity=False`, `grants_authorization=False`, and `MA-ORG` resolution rejects closing gaps from them.

3. **Deterministic Reconciliation Plan for the `29` `AUTO_RESOLVED` Gaps (`Item 2` of Closeout):**
   - Reported mix: **`27` P0, `2` P1, `29` with `0` context references, `29` with `reconciliation_status=UNSET`, `10` with `0` recorded entities** (caused historically in `reconcile_actions` L434–L745 when prior `dedup_key`s disappeared from `seen_keys`).
   - **Deterministic 4-Bucket Triage (Preserve `audit_history_json`; Never Classify Missing Entities Alone as Obsolete; Require Admin Approval to Reopen):**
     - *Valid resolution:* Authoritative DB has active `APPROVED` + `VERIFIED` + `has_verified_structured_provenance`-valid explicit authorization covering all entities/rules (`0` currently qualify because Server 1 has `0` explicit authorizations).
     - *Duplicate / obsolete:* Verified via `[OBS-01c]` `audit_history_json`, rules, and scope that a superseding active `MA-ORG` open gap already tracks the same `(tenant, context_type, scope, rules)` or deprecated rule cohort (note: missing `observed_entities` alone on the `10` `0`-entity rows does **not** prove obsolescence without checking `affected_rules_json`, `affected_incidents_json`, and `audit_history_json`).
     - *Still unresolved:* Non-duplicate gaps belonging to active cohorts/rules without superseding open gaps and zero explicit authorization -> **selective reopen** (`status="OPEN"`, preserve & append `REOPENED_NO_EXPLICIT_AUTHORIZATION` to `audit_history_json`) with admin approval.
     - *Insufficient historical evidence:* Rows with incomplete rule/entity/evidence metadata requiring scoped re-discovery rather than blind closure -> quarantine from authorization grants (`authorizes_activity=False`) and include in Phase 2 (`1,437` open manual actions baseline).

4. **Deployment File Verification & `backend/.env.bak.` Ownership/Permissions (`Item 5`):**
   - `.gitignore` excludes `backend/.env.bak*` & `*.env.bak*`, which alone is insufficient on disk. Operator must verify ownership & octal mode on Server 1 **without printing file contents**:
     ```bash
     ls -la /opt/wysesoc-ai/backend/.env.bak* 2>/dev/null
     stat -c '%U:%G %a %n' /opt/wysesoc-ai/backend/.env.bak* 2>/dev/null
     ```
     Restrict permissions (`chmod 600 /opt/wysesoc-ai/backend/.env.bak.`) or securely relocate off `/opt/wysesoc-ai` with admin confirmation.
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
- **Operator-Executable Isolated Linux Test Script (`phase1a_isolated_integration_tests.sh`):**
  - [phase1a_isolated_integration_tests.sh](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/phase-1a-governance-closeout/phase1a_isolated_integration_tests.sh) (`bash -n` exit `0`, `PYVERIFY_AST_OK`, `PYSETTINGS_AST_OK`) supports Rocky Linux (`/usr/pgsql-*/bin/`) and Debian (`/usr/lib/postgresql/*/bin/`) PG paths + Docker/Podman, allocates unique `mktemp -d /tmp/p1a_iso.XXXXXXXXXX` directories, enforces resource limits (`max_connections=20`, `shared_buffers=64MB`, `statement_timeout=15000`, `lock_timeout=5000`, `--maxmemory 128mb`, `--maxclients 64`, `--memory`/`--cpus`, `timeout 120s`), distinguishes native (`55432`/`16379`) vs container-mapped (`5432`->`55432` / `6379`->`16379`) port checks, forces `app.config.settings.REDIS_URL` & `DATABASE_URL` isolation, fails (`exit 3` / `pytest.fail`) if either required test skips, verifies ownership before cleanup, and removes ONLY script-created resources. Does not require application redeployment to transfer:
  ```bash
  # Standalone transfer (without redeploying app): scp docs/phase-1a-governance-closeout/phase1a_isolated_integration_tests.sh root@172.26.41.240:/tmp/
  chmod 700 /tmp/phase1a_isolated_integration_tests.sh
  /tmp/phase1a_isolated_integration_tests.sh /opt/wysesoc-ai
  cat /tmp/phase1a_isolated_integration_*.txt
  ```

---

## 5. Required Genuine Administrator Actions (Pending `OBS-01..03` Report)

1. Copy standalone `phase1a_isolated_integration_tests.sh` to Server 1 (without redeploying app) and run it against `/opt/wysesoc-ai` to confirm both PG & Redis integration tests execute (`0 skipped`).
2. Confirm `eval_admin`, `eval_analyst`, and `eval_other` session revocation (`token_invalid_before`) and `AuditLog` entries; apply authorized tenant scope via User Management API (`PATCH /api/users/{id}`) for `analyst_c` (`ea270284-...`) and `tenant_b_user` (`295523f1-...`).
3. Verify `backend/.env.bak.` ownership/permissions without printing contents (`stat -c '%U:%G %a %n'`) and restrict to `chmod 600` or relocate securely.
4. Provide `[OBS-01c]` rows for the `29` `AUTO_RESOLVED` org gaps to approve selective reopenings (`status="OPEN"`, `audit_history_json` preserved).
5. Track the **`1,437` open manual actions** as the Phase 2 automation/prioritization workload baseline.
