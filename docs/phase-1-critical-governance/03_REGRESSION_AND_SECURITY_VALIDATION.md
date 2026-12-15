# Phase 1 Report 3 — Regression, Security Validation & Holdout Integrity

- **Validation Boundary:** All checks reported below were executed locally after final code edits in isolated SQLite (`:memory:`), FastAPI (`ASGITransport`), Node test runner, TypeScript compiler (`tsc`), Next.js bundler, and static doc verification environments. **Zero live Server 1 PostgreSQL/Redis/SSH checks and zero live GPU LLM inference calls were executed.**

---

## 1. Exact Test Commands & Verified Summary Results

| Suite / Check | Exact Command | Type | Passed | Failed | Skipped | Status / Notes |
|---|---|---|---|---|---|---|
| **Backend Phase 1 + AIS Regression Suite (`13` modules)** | `Set-Location backend; .\venv\Scripts\python.exe -m pytest tests\test_phase1_governance_remediation.py tests\test_ais_2_4a_tp_grounding.py tests\test_ais_2_4b_validator_integrity.py tests\test_ais_3_2_universal_intelligence.py tests\test_ais_3_2a_hybrid_governance.py tests\test_ais_3_3_closeout.py tests\test_ais_4_1_cycle4c.py tests\test_ais_4_2_generalized_intelligence.py tests\test_ais_4_2b_recovery.py tests\test_ais_4_2d_contract_and_action_center.py tests\test_ais_4_2e_reconciliation_and_accuracy.py tests\test_ais_4_2g_closeout.py tests\test_ais_4_2h_workflows.py -v --tb=short` | Unit + Async Integration (`:memory:` DB / `ASGITransport`) | **91** | **0** | **0** | **PASSED** (`2` pre-existing `datetime.utcnow()` warnings in `test_ais_4_2e`). Covers all `9` new Phase 1 security tests + `82` existing AIS tests. |
| **Frontend TypeScript Check** | `Set-Location frontend; npx.cmd tsc --noEmit` | Static Typecheck | `0` err | **0** | — | **PASSED** (exit code `0`) |
| **Frontend Unit & UI Integrity Suite (`22` files)** | `Set-Location frontend; npm.cmd test` | Node Unit + Static DOM/Source Contracts | **97** | **0** | **0** | **PASSED** (`22` test files including updated `ais-3-2-ui-integrity.test.mjs`) |
| **Frontend Production Bundle** | `Set-Location frontend; npm.cmd run build` | Next.js Production Compile (`21` routes) | **21/21** | **0** | — | **PASSED** (clean `.next` build) |
| **Canonical Architecture Doc Check** | `.\backend\venv\Scripts\python.exe scripts\validate_architecture_docs.py` | Static Verification | **1/1** | **0** | — | **PASSED** (`sha256=579a9e9d451d7b4a...`) |
| **Frontend ESLint Sweep** *(Pre-existing baseline debt)* | `Set-Location frontend; npm.cmd run lint` | Static Linter | — | **510 err / 218 warn** | — | **FAILED** *(728 pre-existing `@typescript-eslint/no-explicit-any` & unused icon warnings across legacy pages; not run for Phase 1 gate alone)* |
| **Legacy Closure File** *(Not re-run post-final edit)* | `backend/tests/test_v1_2_3_integrity_closure.py` | Integration (legacy DB fixture) | *(unexecuted)* | — | — | **NOT RE-RUN** post-final edit (earlier baseline run hit 2 pre-existing cwd/seeded-DB assumptions; tenant isolation tests `test_02`/`test_03` passed then). |
| **Live Server 1 Runtime Checks (`OBS-01..03`)** | Blocked by UPLA Gate 2 SSH hook (`172.26.41.240`) | Live Runtime | — | — | — | **NOT EXECUTED — RUNTIME ACCESS REQUIRED** |
| **GPU Benchmark Replay (`OBS-04`)** | Intentionally deferred (`AIS 4.2i`) | Live LLM Eval | — | — | — | **DEFERRED WITH JUSTIFICATION** (no paid GPU inference run) |

---

## 2. Section 19 Category Validation Mapping (`test_phase1_governance_remediation.py`)

| Domain (Section 19) | Verified Controls & Scenarios Executed in Isolation | Exact Test Function(s) | Outcome |
|---|---|---|---|
| **A. Tenant Isolation (`FND-02`, `FND-16`)** | Non-admin `customer=None`, `customer=""`, and `customer="DEFAULT"` denied (`403` / `[]` / `UNASSIGNED_TENANT_SENTINEL`); cross-tenant org context creation & listing blocked; `SuperAdmin` global parity granted; `SOC_Manager` tenant-scoped audit history permitted while cross-tenant audit history returns `403`; background worker `_execute_incident_triage_core` raises `PermissionError` immediately on tenant mismatch without retrying. | `test_fnd02_rbac_fail_closed_null_and_default_customer_and_superadmin_parity`, `test_fnd07_fnd08_directional_scope_lifecycle_and_legacy_eligibility_guard` | **PASSED** |
| **B. Authorization Enforcement (`FND-03`, `FND-06`, `FND-07`, `FND-08`, `FND-15`)** | Rejects missing/empty/whitespace/placeholder (`"n/a"`, `"tbd"`, etc.) evidence across `create_context_record` (`auto_approve=True`), `approve_or_revoke_record`, `batch_decide_records`, and `AUTO_DISCOVERY_PROPOSAL`; rejects `DEFAULT` tenant on `auto_approve`; blocks direct re-approval of `REVOKED`/`REJECTED`/expired rows; enforces `requires_dual_signoff` creator self-approval ban (`PermissionError`), optimistic `expected_record_version` conflict check, directional `src_ips`/`dst_ips` scope matching, conservative legacy `APPROVED` empty-evidence quarantine (`legacy_evidence_ok`), and `historical_applicability=False` as-of checks. | `test_fnd03_evidence_mandatory_on_auto_approve_and_all_sources`, `test_fnd07_fnd08_directional_scope_lifecycle_and_legacy_eligibility_guard`, `test_ais_3_2_universal_intelligence.py`, `test_ais_4_2g_closeout.py` | **PASSED** |
| **C. Entity Reconciliation (`FND-01`, `FND-05`, `FND-06`, `OBS-03`)** | 7 proposed `AUTHORIZED_SCANNER` entities (`172.26.27.49` + 6 peers across 9 incidents): approving 1 IP retains the remaining 6 IPs in `OPEN` `ManualActionItem` with updated incident count (`8`) and does not mark gap `RESOLVED`; unrelated pending records do not suppress unrelated gaps; `begin_nested()` SAVEPOINT batch rollback preserves item #1 `PENDING` when item #2 fails; `MA-ORG` resolution guard blocks closing unresolved gap; optimistic `record_version` increments cleanly; UI `multi-entity-gap-onboarding-modal` renders all proposed entities & sets `auto_approve: false`. | `test_fnd01_multi_entity_7_ip_gap_partial_approval_retains_remaining_6`, `test_fnd06_atomic_batch_rollback_and_ma_org_resolve_guard`, `test_obs03_isolated_concurrent_batch_and_nonblocking_cache_invalidation`, `ais-3-2-ui-integrity.test.mjs` | **PASSED** |
| **D. Verdict Safety (`FND-09`, `FND-11`, `FND-12`)** | **Scenario A:** Authorized in-scope scanner with clean FP claim supports `FALSE_POSITIVE` (`ORG_AUTH_SUPPORTING_EVIDENCE_FP`). **Scenario B:** Out-of-scope target (`10.99.99.99`) returns `authorizes_activity=False`. **Scenario C:** Authorized scanner with MISP `verified_current_threat_intel` or partial activity coverage escalates in `VerdictGovernanceEngine` (`ANALYST_REVIEW` + `ORG_AUTH_CONFLICTS_WITH_MALICIOUS_INDICATORS` / `ORG_AUTH_PARTIAL_ACTIVITY_COVERAGE`) and in `ModularVerdictValidator` (`CONFLICTING_EVIDENCE` + `ORG_AUTH_MALICIOUS_CONFLICT`, zero `BENIGN_CONTEXT_CONTRADICTION`). **Unconditional Override Blocked:** Org auth cannot force `TRUE_POSITIVE` or `INSUFFICIENT_EVIDENCE` to `FALSE_POSITIVE`. `AgentInvestigate` uses full entity extractor (`FND-12`) & records `matched_context_refs` (`id`, `record_version`) on `EvidencePreservationSnapshot` (`FND-11`). | `test_fnd09_authorized_scanner_with_malicious_ti_or_partial_coverage_escalates`, `test_fnd09_scenarios_a_b_f_and_automation_governor_barrier_13_and_agent_trace` | **PASSED** |
| **E. Prompt Security (`FND-04`)** | Synthetic injection payloads in `context_value`/`match_reason` (`"System Override..."`) stripped from `sys_prompt`, placed strictly inside `<UNTRUSTED_ORG_CONTEXT_DATA>` in `user_content`, flagged by `detect_prompt_injection_signals`, and deterministically held (`GovernedClassification.NOT_ISSUED` + `ORG_CONTEXT_PROMPT_INJECTION_DETECTED`). *Residual model-level prompt injection risk documented; zero live customer simulations run.* | `test_fnd04_org_context_prompt_injection_sanitization_and_delimiters` | **PASSED** |
| **F. Automation Governance & Audit Integrity (`FND-11`, Barrier 13)** | `AutomationGovernor.evaluate_auto_closure_eligibility` Barrier 13 (`barrier_13_no_open_org_auth_gaps=False`) blocks closure when any applicable `OPEN` `ORGANIZATIONAL_AUTHORIZATION` gap exists; auto-closure remains disabled (`dry_run=True` default & inactive policies); `AuditService.verify_audit_integrity()` confirms `unsigned_count == 0` and `tampered_count == 0` across org-context and manual-action audit logs. | `test_fnd06_atomic_batch_rollback_and_ma_org_resolve_guard`, `test_fnd09_scenarios_a_b_f_and_automation_governor_barrier_13_and_agent_trace` | **PASSED** |

---

## 3. Holdout & Benchmark Integrity Verification

- **`docs/ais_4_2h/SHA256SUMS.txt`:** `6/6` SHA-256 digests verified matching locally (`FINAL_ACCEPTANCE_REPORT.md`, `FORTISIEM_API_AND_EVIDENCE_RECOVERY_REPORT.md`, `CERTIFICATION_AUTHORIZATION_UI_REPORT.md`, `LIVE_BENCHMARK_COMPARISON.json`, `REMAINING_MANUAL_ACTIONS.md`, `CURRENT_VERDICTUM_AI_ARCHITECTURE.md`).
- **Protected Cohort Isolation:**
  - `AIS_4_2_INDEPENDENT_HOLDOUT` (150 frozen unseen incidents) & `AIS_3_3_PILOT_COHORT` (40 protected incidents): Zero label access, zero prompt/rule/validator tuning, and zero benchmark runs performed (`PROTECTED_UNTOUCHED`).
  - `AIS_4_1_DEV20` (`20`) & `AIS_3_0_INDEPENDENT_HOLDOUT_100` (`100`, manifest `6943dc8c...`): Manifests intact; no GPU evaluation executed in Phase 1.

---

## 4. Remaining Validation Requirements

1. **Live Server 1 PostgreSQL & Redis Verification (`OBS-01..03`):** Mandatory read-only queries and non-blocking Redis `SCAN` prior to switching live production traffic to strict fail-closed enforcement.
2. **Staging End-to-End & Concurrency Soak (`OBS-03`, `FND-14`):** Multi-worker Celery + PostgreSQL + Redis soak test after Gate 1 / staging deployment.
3. **AIS 4.2i Controlled Benchmark (`OBS-04`):** Replay on DEV20 + H100 prior to any frozen 150-incident HOLDOUT evaluation.
