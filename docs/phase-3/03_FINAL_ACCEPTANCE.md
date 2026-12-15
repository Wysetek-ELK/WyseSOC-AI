# Phase 3 — Final Acceptance & UPLA Rollout Readiness

- **Local Implementation & Targeted Validation:** **`PASS`**
- **Live Runtime & Production Activation (`PHASE_3_ACCEPTANCE`):** **`BLOCKED`** *(Pending UPLA Gate 1 GitHub Sync, UPLA Gate 2 Server 1 Deployment, Isolated PostgreSQL/Redis Runtime Execution on Latest Code, and Live Administrator Triage)*
- **`PHASE_4_READY`:** **`NO`** *(Unblocks once UPLA Gate 1/2 completes, isolated PG/Redis regression passes `0` skipped on latest code, and live duplicate/recovery checks are captured)*

---

## 1. Acceptance Checklist

| Criterion | Status | Evidence / Exact Blocker |
|---|---|---|
| **Unified Action Center (`Task 1`, `Task 6`)** | **PASS (Local)** | 7 operational workflows consolidated in `ManualActionCenterService` + `ManualActionCenterPanel.tsx` (`23/23` frontend suites, `0` ESLint errors on panel, `0` TS errors, `21/21` Next.js build routes). `DEPLOYMENT_APPROVAL` separately permission-gated. |
| **Prioritization, Duplicate Consolidation, Assisted Org, Recovery, Verdict Impact (`Tasks 2–5, 7`)** | **PASS (Local)** | `34/34` executed backend tests pass (`4/4` Phase 3, `6/6` Enterprise Security, `12/12` Phase 1 Governance, `5/5` AIS 4.2d, `6/6` Phase 2, `1` PG/Redis guard). |
| **Architecture Consistency (`AGENTS.md` §4)** | **PASS** | `NO ARCHITECTURAL CHANGE — VERIFIED` (`scripts/validate_architecture_docs.py` verified SHA-256 `579a9e9d451d7b4a...`). |
| **Isolated PostgreSQL / Redis Runtime Regression (`Task 8`)** | **PENDING (2 skipped locally)** | Local Windows host lacks isolated PostgreSQL/Redis (`test_pg_transaction_rollback_concurrency_and_tenant_isolation`, `test_redis_tenant_isolated_scan_and_invalidation` must be run on Server 1 / Linux host via `phase1a_isolated_integration_tests.sh`). |
| **UPLA Gate 1 (GitHub) & Gate 2 (Server 1 Deploy)** | **PENDING USER APPROVAL** | Awaiting post-task UPLA governance and explicit human `YES` to Gate 1 & Gate 2. |
| **Live Operational Triage (`18` duplicates / `40` org gaps / `0` explicit auths)** | **PENDING ADMIN ACTION** | Requires Administrator review in Unified Action Center after deployment (never auto-resolved or auto-authorized). |

---

## 2. Exact Next Manual / UPLA Steps

1. Approve **UPLA Gate 1 (GitHub Sync)** and **UPLA Gate 2 (Server 1 Deployment)** when prompted.
2. On Server 1 after deployment, execute isolated PG/Redis regression (`docs/phase-1a-governance-closeout/phase1a_isolated_integration_tests.sh /opt/wysesoc-ai`) to verify `0` skipped PG/Redis checks on the latest Phase 3 code.
3. In **Agent Intelligence Studio -> Unified Action Center**:
   - Run **Duplicate Consolidation** (read-only scan first) to consolidate only verified complete-coverage duplicates among the `18` candidates while keeping uncertain records `OPEN`.
   - Run **Safe Recovery** (read-only) to resolve any verified `RuleDependency` / telemetry gaps and enrich org items with non-authorizing inventory context.
   - Use **Guided Authorization Workflow** (with ITSM/CMDB evidence + attestation + dual-signoff where historical) to verify genuine explicit authorizations, then click **Re-evaluate Affected Incidents** to measure live verdict coverage impact.
