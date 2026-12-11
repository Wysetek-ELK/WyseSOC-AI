# AIS 4.2d — Security and Regression Test Report

---

## 1. Backend Security & Regression Verification (`46/46` Passed)

Executed via `pytest` against isolated in-memory / temporary SQLite databases (`APP_ENV=test`):

| Suite | Coverage Scope | Result |
|---|---|---|
| `tests/test_ais_4_2d_contract_and_action_center.py` | Alembic `026` non-destructive upgrade/downgrade, 16-point deterministic verification, statistical baseline separation, `CERTIFIED` preservation & `STALE` drift invalidation, P0–P3 prioritization, risk-based batch certification/rejection/hash revalidation, server-side pagination & CSV/JSON export, 7-domain Manual Action Center tenant isolation & `AUTO_RESOLVED`, auto-discovery `EXPLICIT_AUTHORIZATION` evidence gate, evidence recovery snapshots, and `AIS42D-CANDIDATE` + `MODE_C` trace persistence | **5 / 5 PASS** |
| `tests/test_database_migrations.py` | Alembic head revision match (`026_ais42d_contract_intelligence_and_manual_actions`) | **PASS** |
| `tests/test_ais_4_2c_four_agent.py` | Four-Agent Orchestrator, `AgentUnderstand` no-preliminary-verdict contract, evidence preservation, dynamic prompt cache isolation, Phase J validator fixes, Alembic `025` non-destructive check | **PASS** |
| `tests/test_ais_4_2b_recovery.py` | Tenant quarantine, 16-point contract checks, completeness recovery | **PASS** |
| `tests/test_ais_4_2_generalized_intelligence.py` | Generalized prompts, validator precision, calibration suite | **PASS** |
| `tests/test_ais_3_5_readiness.py` | `classify_rule_support()` non-executable statistical invariant & pilot gates | **PASS** |
| `tests/test_ais_3_6a_regression_matrix.py` | CIDR/IP-range 3VL, nested `Group@`, tenant precedence | **PASS** |
| `tests/test_ais_4_0_enterprise_security.py` | JWT `jti`/revocation, RBAC, cross-tenant API enforcement | **PASS** |
| `tests/test_ais_4_0_performance_and_cache.py` | Tenant-isolated Redis cache invalidation & N+1 query guard | **PASS** |
| **Combined Pytest Run Total** | `backend\venv\Scripts\pytest.exe` (9 suites) | **`46 passed, 0 failed`** |

---

## 2. Frontend Test & Production Build Verification

| Check | Outcome | Details |
|---|---|---|
| `npm.cmd --prefix frontend test` | **PASS** | All `21` test suites passed |
| `npm.cmd --prefix frontend run build` | **PASS** | Next.js `16.4.5` (Turbopack) compiled & TypeScript-verified all `21` routes |

---

## 3. UPLA Release Governance & Security Scans

Executed via UPLA (`upla-20261211-095848-a4712e` & `upla-20261211-122437-b64af0`, `release` profile):
- `secret-scanner`: **PASS** (`0` findings across `4,062` files)
- `static-security-scanner`: **PASS** (`0` findings across `4,062` files)
- `pip-audit (dependency)`: **PASS** (`0` vulnerabilities)
- `npm-audit (dependency)`: **PASS** (`0` vulnerabilities)
- `validate_architecture_docs.py`: **PASS** (`sha256=54938244677d3b6f...`)
- *Pre-existing Lint Notice:* Repo-wide `ruff check .` and `npm --prefix frontend run lint` continue to report pre-existing lint warnings/errors (and `26` lint items in new TSX panels, non-blocking to TypeScript/production build under the verified DPAPI+HMAC UPLA baseline).

---

## 4. Production Smoke Tests (Remote Server 1)

Executed automatically by UPLA Gate 2 deployment (`6a6ff4f4ca507ea31edcc7fb799b72caf5a78823`):
- `alembic upgrade head`: **PASS**
- `pytest tests/test_ais_heavy_tcp_e2e.py tests/test_rule_learning_platform.py tests/test_api_422_remediation.py -q`: **PASS**
- `npm run build` & `systemctl restart ai-verdict-backend.service ai-verdict-frontend.service` & HTTP `/api/health`: **PASS**
