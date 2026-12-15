# Phase 1a Report 2 — Runtime Context Impact & Diagnostic Execution Plan

- **Verification Status:** Partial Server 1 runtime counts (`20261215T091740Z` operator summary) confirm PostgreSQL connectivity (`PASS`), Redis connectivity (`PASS`), `100` context records (`63` security policies, `26` asset inventory, `11` internal IP ranges, `0` explicit authorizations, `100` missing structured provenance), `11` open organizational authorization gaps, `29` `AUTO_RESOLVED` authorization gaps, **`1,437` total open manual actions** (**Phase 2 operational workload baseline**), `4` invalid non-admin tenant assignments, `3,867` automation policies (`0` enabled, `advisory` mode), deployed SHA `cf452f8d7be031277fad532d06190d159ba7343f`, `7` dirty deployed files, and Alembic head `026`. Detailed row-level exports (`/tmp/phase1a_server1_diagnostics_20261215T091740Z.txt` was not attached locally and direct SSH is blocked by UPLA Gate 2) plus isolated PG/Redis integration tests remain **NOT EXECUTED / PENDING RECONCILIATION**.
- **Non-Destructive Guarantee:** Zero live Server 1 PostgreSQL rows, user tenant assignments, `AUTO_RESOLVED` gaps, Redis keys, or historical verdicts were modified.

---

## 1. Status of Phase 0a / Phase 1 Runtime Observations (`OBS-01` – `OBS-04`)

| Observation | Runtime Status | Reported Server 1 Summary (`20261215T091740Z`) & Open Gap | Required Follow-Up Path |
|---|---|---|---|
| **OBS-01** (`ais32_organizational_contexts` & `manual_action_items`) | **PARTIAL RUNTIME SUMMARY / DETAIL PENDING** | **Confirmed Counts:** `100` contexts (`63` `SECURITY_POLICY`, `26` `ASSET_INVENTORY`, `11` `INTERNAL_IP_RANGE`, `0` `EXPLICIT_AUTHORIZATION`, `100` missing structured provenance); `11` open org auth gaps; `29` `AUTO_RESOLVED` org gaps; **`1,437` total open manual actions** *(recorded as Phase 2 workload baseline)*. **Open Detail:** Root-cause attribution per row for the `29` `AUTO_RESOLVED` gaps (and `7` dirty files) requires re-running updated `.sh` Section `[1b]` & `[OBS-01c]`. | Operator runs updated [phase1a_server1_readonly_diagnostics.sh](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/phase-1a-governance-closeout/phase1a_server1_readonly_diagnostics.sh) on Server 1 & shares output. |
| **OBS-02** (`users` tenant audit) | **PARTIAL RUNTIME SUMMARY / ACCOUNT TRIAGE PENDING** | **Confirmed Count:** `4` invalid non-admin tenant assignments flagged. **Open Detail:** Masked identities/roles/customers for those `4` accounts plus explicit `Administrator`/`SuperAdmin` global-privilege audit require raw report inspection via `.sh` Section `[OBS-02]` + `[OBS-02b]` before approving tenant updates. | Operator runs `.sh` Section `[OBS-02]`/`[OBS-02b]` & admins approve exact tenant/deactivation decisions. |
| **OBS-03** (PostgreSQL + Redis + workers + isolated integration) | **LIVE CONNECTIVITY PASS / ISOLATED PG+REDIS TESTS NOT EXECUTED** | Live Server 1 PostgreSQL connectivity (`PASS`), Redis connectivity (`PASS`), `3,867` automation policies (`0` enabled, `advisory`), Alembic `026`, SHA `cf452f8`. Local workstation lacks PG/Redis (`5432`/`6379` closed), so `test_phase1a_pg_redis_integration.py` skipped (`2/2` `NOT EXECUTED`). | Run `test_phase1a_pg_redis_integration.py` (`6` scenarios) against isolated staging PG + Redis (`TEST_PG_DATABASE_URL`, `TEST_REDIS_URL`). |
| **OBS-04** (Quantitative DEV20/H100 verdict delta) | **DEFERRED WITH JUSTIFICATION** | Intentionally deferred to revised AIS 4.2i; `0` paid GPU LLM calls executed. `6/6` `SHA256SUMS.txt` verified intact; `AIS_4_2_INDEPENDENT_HOLDOUT` (`150`) & `AIS_3_3_PILOT_COHORT` (`40`) untouched. | Schedule controlled `MODE_C` replay on `DEV20` + `H100` in AIS 4.2i after Phase 1a acceptance. |

---

## 2. Live Context Trust Mix, `29` `AUTO_RESOLVED` Gap Analysis & `1,437` Open Workload Baseline

1. **Zero Explicit Authorizations Across `100` Live Context Rows (`Item 5`):**
   - Server 1 contains `63` `SECURITY_POLICY` (`DESCRIPTIVE_INTELLIGENCE` / `CONFIGURED_TECHNICAL_PERMISSION`), `26` `ASSET_INVENTORY` (`VERIFIED_INVENTORY`), `11` `INTERNAL_IP_RANGE` (`VERIFIED_INVENTORY`), and `0` `EXPLICIT_AUTHORIZATION` rows.
   - `has_verified_structured_provenance` and `_NON_AUTHORIZING_INFRA_TYPES` guarantee none of those `100` rows can grant explicit activity authorization or auto-resolve `MA-ORG` gaps simply by having `APPROVED`/`VERIFIED` status, while preserving all `100` rows as usable inventory, IP-range, and technical-policy context.
2. **Root Cause & Non-Destructive Plan for the `29` `AUTO_RESOLVED` Authorization Gaps (`Item 4`):**
   - Source inspection of `ManualActionCenterService.reconcile_actions` ([manual_action_center_service.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py#L434-L745)) shows prior `OPEN` `ORGANIZATIONAL_AUTHORIZATION` rows transition to `AUTO_RESOLVED` (`"Automatically resolved: authoritative database state verified complete."`) whenever their `dedup_key` disappears from active `seen_keys` — including pre-4.2e/4.2g `dedup_key` format changes, shifting benchmark cohorts, `PENDING`-entity suppression (`L434`), or pre-Phase-1a unverified approvals.
   - **Reconciliation Plan (No Auto-Reopen / No Auto-Approve):** Capture `[OBS-01c]` (`action_id`, tenant, masked `resolved_by`, `resolved_at`, `observed_entities` count, `reconciliation_status`, `audit_logs` summary) -> classify each of the `29` rows as *(a) superseded `dedup_key` duplicate*, *(b) genuine gap closed without explicit authorization*, or *(c) obsolete benchmark artifact* -> present only class *(b)* gaps to SOC Admins for explicit reopen (`OPEN`) + attested onboarding.
3. **Phase 2 Operational Workload Baseline:** **`1,437` total open `manual_action_items`** (plus `11` open organizational authorization gaps) recorded as the Phase 2 automation/prioritization baseline.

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
