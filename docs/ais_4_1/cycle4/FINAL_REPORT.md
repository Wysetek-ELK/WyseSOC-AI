# AIS 4.1 — Cycle 4 Final Report

**Generated:** `2026-12-03T14:07:48.585241+00:00`  
**Deployed Commits (`server-1` @ `172.26.41.240`):** `5692b4cce886d90034577632753eb03295fdacd1`, `09c95b9d5480c792db4a1eb5aa4c7239b913e4c9`  
**Server 2 (`Qwen/Qwen3-14B-AWQ`, `max_model_len=8192`):** Online & untouched  
**Overall Phase State:** **Paused cleanly at Human & External Dependency Gates** after completing all independently executable architecture, connectivity, UI, metric, and targeted pilot work.

---

## 1. Key Root Causes Diagnosed & Fixed

1. **FortiSIEM `fortisiem_supervisor_available=false` in Cycle 3:** Fixed connector parity (`FortiSIEMService.sync_runtime_settings()`, `check_supervisor_connectivity()`), added read-only `POST /api/fortisiem/sync-dependencies` (`acquire_dependencies_from_siem()`), fixed nested `<deviceType>` XML parsing and tenant scope normalization, and wired live supervisor telemetry into `/api/ais32/cohorts/{cohort_key}/context-dependency-gaps`.
2. **FortiSIEM Dependency Acquisition (Live Server 1 -> `https://172.26.26.31`, `19-28ms`):** Resolved **`3/20`** missing DEV20 `Group@` dependencies from live CMDB (`Group@PH_SYS_DEVICE_FIREWALL`, `Group@PH_SYS_DEVICE_FSM`, `Group@PH_SYS_APP_ACCELOPS`, `3` IPs each). Remaining **`17/20`** cannot be pulled over current FortiSIEM REST permissions (`406`/`403`/`404`) and have exact manual export/import guidance documented.
3. **Blind GT-3 Reconciliation Fix (`8531, 12331, 10548, 12058, 11990`):** Fixed `RuleDefinitionView` & `missing_evidence_summary` attribute lookup in `GroundTruthCertificationService.get_reconciliation_package()` and `GroundTruthCertificationPanel.tsx`, restoring rule logic, unresolved dependencies, org-context counts, and raw log previews while enforcing strict blind isolation (`0` AI exposure).
4. **Verified Organizational Context & `AIS41-C4-CANDIDATE`:** Added `AUTHORIZED_DNS_SERVER`, port-scoped matching, `HOST-<ip>` entity extraction, `FACT-DIST-DEST-PORT-COUNT`, and opt-in `AIS41-C4-CANDIDATE` evidence enrichment (`v4.1-c4-evidence`), strictly requiring `approval_status == "APPROVED"` before trusting org context.
5. **Metric & Token Accounting Integrity:** Reconciled Cycle 3's misreported external `tp_f1_pct=100.0%` to coverage-aware **`50.0%`** (`tp_precision=100.0%`, `tp_recall_all_tps=33.33%`), added GPU request/retry/cumulative-token/`8192`-limit metrics, and aligned backend + `Ais32IntelligencePanel.tsx` UI.

---

## 2. Verification Summary

- **Automated Backend Tests:** `66 passed` across `test_ais_4_1_cycle4_candidate.py`, `test_ais_4_1_cycle3_candidate.py`, `test_ais_2_4a_tp_grounding.py`, `test_ais_2_4_regression.py`, `test_ais_2_3b_1_regression.py`, `test_ais_2_3a_integrity.py`, `test_fortisiem_pull.py`.
- **Frontend Production Build:** `npm.cmd --prefix frontend run build` (`21/21` routes compiled cleanly).
- **Live Browser GUI Verification (`http://172.26.41.240`):** `/agent-intelligence-studio` (Overview + Accuracy & Learning) and `/human-review-queue` (`AIS_4_1_DEV20` blind drawer for `8531`, `11990`) verified with `0` console errors and `0` HTTP 4xx/5xx responses.
- **Targeted Live Pilots (`AIS41-C4-PILOT`, `AIS41-C4-TGT`):** `0` context overflows (`max 7389 <= 7424`), `0` binary errors, `0` unsupported verdicts, `100%` repeatability on completed pairs (`13445`, `12942`), and honest conservative abstentions (`REQUIRES_ATTENTION`) directly citing missing `Group@` dependencies and unapproved org context.

---

## 3. Deliverables Generated (`docs/ais_4_1/cycle4/`)

All 11 deliverables (`FINAL_REPORT.md`, `BENCHMARK_RESULTS.json`, `DEPENDENCY_RESOLUTION.json`, `ORGANIZATIONAL_CONTEXT_MANIFEST.json`, `GROUND_TRUTH_RECONCILIATION.json`, `VERDICT_ERROR_ANALYSIS.md`, `VERDICT_REPEATABILITY.json`, `TOKEN_AND_EVIDENCE_AUDIT.json`, `HUMAN_INPUT_REQUIRED.md`, `ACCEPTANCE_GATE_MATRIX.json`, `SHA256SUMS.txt`) and `AIS_4_1_CYCLE4_FINAL.zip` are packaged. See [`HUMAN_INPUT_REQUIRED.md`](HUMAN_INPUT_REQUIRED.md) to resume full Mode A + 3x Mode B benchmarking once human blockers are cleared.
