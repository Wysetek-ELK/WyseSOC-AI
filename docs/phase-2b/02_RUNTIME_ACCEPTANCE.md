# Phase 2b — Validation Status & Server 1 Runtime Acceptance Plan

- **Phase 2b Implementation Status:** **IMPLEMENTED LOCALLY — PENDING UPLA GATE 1 / GATE 2 & SERVER 1 ISOLATED VERIFICATION**
- **Real PostgreSQL 16.15 / Redis Runtime Acceptance:** **PENDING EXECUTION ON SERVER 1 AFTER DEPLOYMENT** (Local Windows workstation has no local PostgreSQL 16.15 / Redis instances; SQLite results do **not** substitute for PostgreSQL runtime acceptance.)
- **Phase 3 Readiness:** **BLOCKED** pending 5/5 consecutive clean Server 1 isolated PostgreSQL/Redis runs and remaining Phase 1a administrative prerequisites.

---

## 1. Local Post-Final-Edit Test Evidence

All targeted local test suites executed after the final code/test edits reported **0 failures**:

1. **Targeted AIS 4.2 Regression Suite (post-final `app/` edit):**
   - Command: `.\backend\venv\Scripts\python.exe -m pytest backend\tests\test_ais_4_2d_contract_and_action_center.py backend\tests\test_ais_4_2c_four_agent.py backend\tests\test_ais_4_2g_closeout.py backend\tests\test_ais_4_2h_workflows.py backend\tests\test_ais_4_0_enterprise_security.py -q --tb=short`
   - Result: **30 passed, 0 failed, 0 skipped in 126.48s**.

2. **Phase 2, Phase 1/1a Governance, PG Safeguard, and Integrity Closure Suites (post-final edit):**
   - Command: `.\backend\venv\Scripts\python.exe -m pytest backend\tests\test_phase2_tenant_intelligence.py backend\tests\test_phase1_governance_remediation.py backend\tests\test_phase1a_pg_redis_integration.py backend\tests\test_v1_2_3_integrity_closure.py -v --tb=short`
   - Result: **23 passed, 0 failed, 2 skipped in 274.23s**:
     - `test_phase2_tenant_intelligence.py`: **6 passed**
     - `test_phase1_governance_remediation.py`: **12 passed**
     - `test_phase1a_pg_redis_integration.py`: **1 passed** (`test_refuses_live_ai_verdict_database_and_live_redis`), **2 skipped** (real PG/Redis integration tests gated by `PHASE1A_PG_TEST_DSN` / `PHASE1A_REDIS_TEST_URL`, absent locally on Windows)
     - `test_v1_2_3_integrity_closure.py`: **4 passed**

3. **Shell Script Syntax Verification:**
   - Command: `bash -n docs/phase-1a-governance-closeout/phase1a_isolated_integration_tests.sh`
   - Result: Exit code **0**.

**Combined Local Targeted Pass Count:** **53 passed, 0 failed, 2 skipped** (2 PG/Redis runtime tests skipped locally and must execute on Server 1).

---

## 2. Separated Acceptance Matrix

| Track | Status | Evidence / Basis |
| :--- | :--- | :--- |
| **Phase 2b Root Cause & Code Remediation** | **COMPLETED LOCALLY** | `organizational_context_service.py` + `test_phase1a_pg_redis_integration.py` |
| **Local Regression Suites (SQLite + Unit Guards)** | **PASS (53 passed, 2 PG/Redis skipped)** | Post-final-edit pytest runs (`126.48s` + `274.23s`) |
| **Real PostgreSQL 16.15 / Redis Integration (5 Consecutive Runs)** | **PENDING SERVER 1 EXECUTION** | Must run on Server 1 against deployed SHA after Gate 1 & Gate 2 |
| **Phase 1a Administrative Checks** | **INCOMPLETE / EXTERNAL** | Live token revocation audit, `analyst_c`/`tenant_b_user`, 29 `AUTO_RESOLVED` historical gap decisions, `backend/.env.bak*` OS permissions |
| **Phase 3 Activation** | **BLOCKED** | Blocked until 5/5 clean Server 1 integration runs + Phase 1a checks complete |

---

## 3. Mandatory Server 1 Verification Protocol (Post-Gate-2 Deployment)

After UPLA Gate 1 (GitHub sync) and Gate 2 (Server 1 deployment) complete against the final SHA, execute `phase1a_isolated_integration_tests.sh` across **5 consecutive isolated runs** on Server 1 (`server-1`, `/opt/wysesoc-ai`) without altering production data or live services:

```bash
cd /opt/wysesoc-ai && git rev-parse HEAD && \
for run in 1 2 3 4 5; do
  echo "=== Phase 2b Isolated PG/Redis Verification Run ${run}/5 ==="
  bash docs/phase-1a-governance-closeout/phase1a_isolated_integration_tests.sh || {
    echo "RUN ${run} FAILED"; exit 1;
  }
done && echo "ALL 5/5 ISOLATED RUNS PASSED (0 failures, 0 skips)"
```

Acceptance requires all 5 runs to exit `0` with `3 passed, 0 failed, 0 skipped`, `1` winning concurrent transaction + `1` controlled `ValueError` conflict (zero `SQLSTATE 55P03` lock timeouts), clean rollback/tenant isolation, and cache invalidation strictly after successful commit.
