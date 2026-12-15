# Phase 2c — Validation Status, Administrative Checklist & Server 1 Acceptance Protocol

- **Baseline Deployed SHA Prior to Phase 2c Fix:** `671d486fcdc57a18e23ac3d562e960b91fe7d82b` (`1.41s`, `2 passed, 1 failed` at `test_phase1a_pg_redis_integration.py:363`)
- **Phase 2c Local Implementation & Regression:** **PASS locally** (`53 passed, 0 failed, 2 PG/Redis tests skipped on Windows`)
- **Real PostgreSQL 16.15 / Redis Runtime Acceptance:** **PENDING GATE 1/2 DEPLOYMENT & 5-RUN OPERATOR EXECUTION ON SERVER 1**
- **Phase 3 Activation:** **BLOCKED** pending `5/5` consecutive Server 1 integration passes (`3 passed, 0 failed, 0 skipped` per run) and remaining Phase 1a administrative checks.

---

## 1. Local Post-Final-Edit Test Evidence

1. **Targeted AIS 4.2 Regression Suite (5 modules):**
   - Command: `.\backend\venv\Scripts\python.exe -m pytest backend\tests\test_ais_4_2d_contract_and_action_center.py backend\tests\test_ais_4_2c_four_agent.py backend\tests\test_ais_4_2g_closeout.py backend\tests\test_ais_4_2h_workflows.py backend\tests\test_ais_4_0_enterprise_security.py -q --tb=short`
   - Result: **30 passed, 0 failed, 0 skipped in 128.13s**.

2. **Phase 2, Phase 1/1a Governance, PG Safeguard & Integrity Closure Suites (4 modules):**
   - Command: `.\backend\venv\Scripts\python.exe -m pytest backend\tests\test_phase2_tenant_intelligence.py backend\tests\test_phase1_governance_remediation.py backend\tests\test_phase1a_pg_redis_integration.py backend\tests\test_v1_2_3_integrity_closure.py -v --tb=short`
   - Result: **23 passed, 0 failed, 2 skipped in 269.10s**:
     - `test_phase2_tenant_intelligence.py`: **6 passed**
     - `test_phase1_governance_remediation.py`: **12 passed**
     - `test_phase1a_pg_redis_integration.py`: **1 passed** (`test_refuses_live_ai_verdict_database_and_live_redis`), **2 skipped** (real PG 16.15 / Redis tests gated by `TEST_PG_DATABASE_URL` / `TEST_REDIS_URL`, unavailable locally on Windows)
     - `test_v1_2_3_integrity_closure.py`: **4 passed**

**Combined Local Targeted Totals:** **53 passed, 0 failed, 2 skipped**.

---

## 2. Separated Acceptance Status Matrix

| Track | Status | Verified Basis |
| :--- | :--- | :--- |
| **Phase 2c Implementation (`manual_action_center_service.py`, integration test)** | **COMPLETED LOCALLY** | Fixes `org_pending_groups` `observed_entities` contract & `dedup_key` test lookup |
| **Local Targeted Regression Suites** | **PASS (53 passed, 2 PG/Redis skipped)** | Executed after final edit (`128.13s` + `269.10s`) |
| **Previous Deployment on Server 1 (`671d486fcdc57a18e23ac3d562e960b91fe7d82b`)** | **SUPERSEDED BY PHASE 2c** | Runtime improved `6.27s -> 1.41s`; concurrency passed; failed at line 363 |
| **Phase 2c GitHub Sync & Deployment** | **PENDING UPLA GATE 1 / GATE 2** | Executed strictly via UPLA workflow |
| **Real PostgreSQL 16.15 / Redis 5-Run Runtime Acceptance** | **PENDING SERVER 1 EXECUTION** | Direct remote SSH from agent blocked by UPLA `FULL_WORKFLOW` hook; requires operator run |
| **Phase 3 Readiness** | **BLOCKED** | Blocked until 5/5 clean Server 1 runs + Phase 1a administrative checks complete |

---

## 3. Phase 1a Administrative Verification Status

- **Completed:**
  - `eval_admin`, `eval_analyst`, `eval_other` deactivated.
  - Sensitive backup permissions verified on Server 1: `600 | aiverdict:aiverdict | /opt/wysesoc-ai/backend/.env.bak.`.
- **Remaining Administrative Checks (Open):**
  1. Evaluation-user (`eval_admin`, `eval_analyst`, `eval_other`) runtime token invalidation and audit history verification.
  2. `analyst_c` and `tenant_b_user` tenant scope reconciliation.
  3. Administrator review and disposition of the 29 historically `AUTO_RESOLVED` organizational authorization gaps (reopen selectively only with explicit authorization).

---

## 4. Mandatory Server 1 Verification Command (5 Consecutive Runs)

After UPLA Gate 1 (GitHub sync) and Gate 2 (deployment to `server-1`) complete against the final Phase 2c SHA, execute this single command in an authorized `server-1` shell (`/opt/wysesoc-ai`) without modifying live data or deployed files:

```bash
cd /opt/wysesoc-ai && git rev-parse HEAD && for run in 1 2 3 4 5; do echo "=== Phase 2c Isolated PG/Redis Run ${run}/5 ==="; bash docs/phase-1a-governance-closeout/phase1a_isolated_integration_tests.sh || { echo "RUN ${run} FAILED"; exit 1; }; done && echo "PHASE 2C RUNTIME ACCEPTANCE PASS: 5/5 CONSECUTIVE RUNS (3 passed, 0 failed, 0 skipped each)"
```
