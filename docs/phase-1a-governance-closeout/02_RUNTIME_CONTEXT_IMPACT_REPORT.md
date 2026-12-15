# Phase 1a Report 2 — Runtime Context Impact & Diagnostic Execution Plan

- **Verification Status:** Direct execution of `OBS-01`, `OBS-02`, and live `OBS-03` on Server 1 (`172.26.41.240`) was **NOT EXECUTED** because the UPLA Gate 2 Enforcement pre-tool hook blocks direct agent SSH commands in `FULL_WORKFLOW` mode, and local PostgreSQL/Redis/Docker services are unavailable (`127.0.0.1:5432` and `6379` closed).
- **Non-Destructive Guarantee:** Zero live Server 1 PostgreSQL rows, user tenant assignments, Redis keys, or historical verdicts were modified.

---

## 1. Status of Phase 0a / Phase 1 Runtime Observations (`OBS-01` – `OBS-04`)

| Observation | Runtime Status | Root Reason / Availability | Required Execution Path |
|---|---|---|---|
| **OBS-01** (`ais32_organizational_contexts` & `manual_action_items` inventory) | **NOT EXECUTED — RUNTIME ACCESS REQUIRED** | Direct SSH blocked by UPLA Gate 2 Enforcement (`172.26.41.240`); no local PostgreSQL instance. Prior UI observations (`~100` approved, `11` gaps, `7` Demo-SOC gaps, `0` overlaps) remain **unconfirmed** by live SQL. | Operator runs [phase1a_server1_readonly_diagnostics.sh](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/phase-1a-governance-closeout/phase1a_server1_readonly_diagnostics.sh) on Server 1. |
| **OBS-02** (`users` active non-admin `NULL`/`""`/`DEFAULT` tenant audit) | **NOT EXECUTED — RUNTIME ACCESS REQUIRED** | Same UPLA SSH block; fail-closed impact on live analyst logins cannot be quantified until Server 1 SQL runs. | Operator runs script Section `[OBS-02]` (`SELECT id, username, role, customer, is_active FROM users...` redacted). |
| **OBS-03** (PostgreSQL + Redis + Celery worker runtime & isolated integration) | **NOT EXECUTED** *(live + isolated PG/Redis)* | Local workstation lacks `psql`, `redis-cli`, `docker`, `pg_isready` (`5432`/`6379` closed); isolated SQLite `:memory:` batch rollback & Barrier 13 passed, **never equated to PostgreSQL/Redis equivalence**. | Run `.sh` Section `[OBS-03]` (bounded `redis.scan` match `ais32*`, zero `KEYS`, zero flush) + staging PG/Redis verification post-deploy. |
| **OBS-04** (Quantitative DEV20/H100 verdict delta) | **DEFERRED WITH JUSTIFICATION** | Intentionally deferred to revised AIS 4.2i; `0` paid GPU LLM calls executed in Phase 1a. `6/6` `SHA256SUMS.txt` verified intact; `AIS_4_2_INDEPENDENT_HOLDOUT` (`150`) & `AIS_3_3_PILOT_COHORT` (`40`) untouched. | Schedule controlled `MODE_C` replay on `DEV20` + `H100` in AIS 4.2i after Phase 1a deploy + `OBS-01..03`. |

---

## 2. Legacy Unverified Authorization Protection & Consolidated Revalidation (`Section 5`)

Upon deploying Phase 1a code to Server 1, existing `ais32_organizational_contexts` rows remain intact without silent deletion or auto-revocation:

1. **Runtime Quarantine (`has_verified_structured_provenance`):**
   - Any `APPROVED` `EXPLICIT_AUTHORIZATION` row lacking backend-stamped `evidence_provenance` (including historical rows carrying only `"CHG-..."` free-text or empty metadata) sets `grants_authorization=False` and `authorization_classification="UNVERIFIED_LEGACY_REVALIDATION_REQUIRED"` during `resolve_relevant_context` and `ManualActionCenterService.reconcile_actions`.
   - It **cannot** force FP verdicts, suppress malicious TP indicators, resolve `MA-ORG` gaps, or satisfy auto-closure checks.
   - `VERIFIED_INVENTORY`, `OBSERVED_ACTIVITY`, and `CONFIGURED_TECHNICAL_PERMISSION` remain usable strictly within their non-authorizing tiers.
2. **Consolidated Revalidation Grouping (Zero Per-Incident Noise):**
   - `OrganizationalContextService.build_legacy_revalidation_groups` and `GET /api/ais32/org-context/legacy-revalidation-groups` (`require_adjudicator`, tenant-isolated) aggregate all unverified `APPROVED` rows by `(tenant, authorization_type, entity_pattern, applicable_scope)` so SOC Administrators review consolidated groups rather than per-incident tasks.

---

## 3. Historical Verdict, Learning Rule & Cache Impact

- **Historical Verdicts & Learning Rules:** Existing stored DB `ai_verdict` JSON blobs and `rule_learning_profiles` counters remain untouched. Phase 1a code ensures future evaluations never apply unverified legacy context or retroactive post-incident authorizations (`historical_applicability=False` default), and `AutomationGovernor` Barrier 13 blocks auto-closure only on tenant-, incident-, entity-, and rule-matched `OPEN` gaps (auto-closure stays globally disabled).
- **Redis Cache Impact (`OBS-03`):** `invalidate_tenant_cache` safely skips/catches missing local Redis without blocking DB transactions; live Server 1 `ais32*` namespace keys & TTLs must be captured via the bounded `SCAN` step in Section `[OBS-03]` before cutover.

---

## 4. Operator Read-Only Server 1 Diagnostic Script (`Section 12`)

- **Deliverable Script:** [phase1a_server1_readonly_diagnostics.sh](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/phase-1a-governance-closeout/phase1a_server1_readonly_diagnostics.sh)
- **Safety Guarantees & Preflight Hardening (`bash -n` exit `0`):**
  - **PostgreSQL-Only Enforcement:** Rejects missing or non-`postgresql://` `DATABASE_URL` (`[FAILED] POSTGRES_TARGET`) so SQLite fallback is prohibited on Server 1.
  - **Strict Read-Only & Timeouts:** Uses `connect_timeout=5`, `BEGIN TRANSACTION READ ONLY`, `SET LOCAL statement_timeout = '10000'`, and `SET LOCAL lock_timeout = '3000'` before discovering tables via SQLAlchemy Inspector.
  - **Restrictive File Permissions & Redaction:** Enforces `umask 077` and `chmod 600` on `/tmp/phase1a_server1_diagnostics_<UTC>.txt`; sanitizes exceptions (`sanitize_exc`) stripping URLs and secret assignments; masks flagged usernames (`u[:2]***(hash10)`) and dynamic Redis key tenant/entity tokens (`mask_redis_key`).
  - **Bounded Redis SCAN & Runtime Config Verification:** Reads `app.config.settings` (`APP_ENV`, `resolved_operating_mode`, `USE_ASYNC_CELERY`, `FORTISIEM_AUTO_POLL_ENABLED`), cross-validates `users.customer` against discovered `known_tenants`, runs bounded `redis.scan(match="ais32*", count=200)` capped at `200` iterations (`socket_connect_timeout=3.0`, `socket_timeout=3.0`; never `KEYS *`), inspects queue lengths (`LLEN`), and prints explicit `[PASS]`/`[WARN]`/`[FAILED]`/`[INCOMPLETE]`/`[UNAVAILABLE]` check summary.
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

1. Execute `phase1a_server1_readonly_diagnostics.sh` on Server 1 and share the redacted report to close `OBS-01`, `OBS-02`, and live `OBS-03`.
2. Explicitly approve tenant reassignment for any flagged active non-admin `NULL`/`""`/`DEFAULT` user accounts discovered in `OBS-02` **before** restarting Server 1 on fail-closed Phase 1a code.
3. Review consolidated `GET /api/ais32/org-context/legacy-revalidation-groups` groups post-deploy and submit Method A/Method B revalidation or revocation for legacy unverified `APPROVED` rows.
4. Onboard/resolve the open organizational gaps individually via the attested multi-entity workflow.
