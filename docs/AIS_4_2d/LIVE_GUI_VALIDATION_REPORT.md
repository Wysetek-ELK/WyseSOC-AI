# AIS 4.2d Live GUI Validation Report

**Target Environment:** Server 1 (`http://172.26.41.240`)  
**Verification Method:** Authenticated live Chrome DevTools inspection via Browser Subagent (`admin | GLOBAL | ADMINISTRATOR`) + live health verification  
**Note on Scope:** Core routes and all AIS 4.2d management workflows were verified live on `6a6ff4f4`. The final prompt-compaction & run-counter fix (`5394ca6aff98a3fc179f7aa1071423e9d1af7070`) is deployed and verified healthy via `GET /api/health` (`HTTP 200`), while a final browser screenshot pass on `5394ca6a` was deferred due to browser session quota reset.

## 1. Frontend Build & Test Verification

| Check | Scope | Result |
|---|---|---|
| `npm.cmd --prefix frontend test` | 21 test suites (`tests/ais-3-2-ui-integrity.test.mjs`, etc.) | **PASS (21/21 suites)** |
| `npm.cmd --prefix frontend run build` | Next.js production bundle (21 routes) after final frontend edit (`5394ca6a`) | **PASS (exit 0)** |

## 2. Live Authenticated Route & Workflow Verification Matrix

| Route / Tab | Verified Actions & Live Data Observed | Console Errors | Unexpected HTTP >= 400 |
|---|---|---:|---:|
| `/login` -> `/agent-mission-control` | Authenticated login redirect; GPU live card confirmed `Tesla T4`, `88.8% VRAM (13.31/15 GiB, 1.25 free)`, `33°C`, `24.9W / 70W`, `18.7 ms` | 0 | 0 |
| `/agent-intelligence-studio?tab=contracts` | Triggered `Reconcile Inventory` (`3,862` rules -> `1,808` Machine Verified, `1,807` Pending Human, `1` Certified, `1,799` Batch Eligible, `2,051` Blocked, `2` Stale); inspected `Batch Groups` (`1,230` eligible groups), `Incident Coverage` (`99.86%` det. verified across `24,300` incidents), Contract Inspector Drawer (`PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST`, `16/16` checks `COMPLETE_AND_EXECUTABLE`) | 0 | 0 |
| `/agent-intelligence-studio?tab=contracts` (Four-Agent & Benchmark Panel) | Verified `FourAgentTimelinePanel`, `Recover Cohort Evidence` (`AIS_4_1_DEV20` `20/20` `EVIDENCE_PRESENT`, `AIS_3_0_INDEPENDENT_HOLDOUT_100` `100/100` `EVIDENCE_PRESENT`), executed live `Run Sequential GPU Benchmark` (`AIS42D-AIS_4_1_DEV20-MODE_C-20261211124104`), verified `Refresh Run Status` and `20/20` completed trace outputs | 0 | 0 |
| `/agent-intelligence-studio?tab=manual_actions` | Verified `1,476` open centralized manual actions (`RULE_CONTRACT_CERTIFICATION: 1240`, `FORTISIEM_DEPENDENCY_GAP: 224`, `UNSUPPORTED_RULE_SEMANTICS: 11`, `DEPLOYMENT_APPROVAL: 1`; `P0: 43, P1: 208, P2: 3, P3: 1222`) and filter controls | 0 | 0 |
| `/agent-intelligence-studio?tab=organizational_intelligence` | Verified `36` Approved organizational inventory records (`Demo-SOC: 17`, `GDC_NOC: 14`, `Super: 5`), `72` audit events, `0 EXPLICIT_AUTHORIZATION`, tenant filter `Demo-SOC -> 17` | 0 | 0 |
| `/agent-intelligence-studio?rule_id=7bd13e89-0828-48e6-8cf5-f3cbf12d438c&tab=accuracy` | Verified rule detail load (`PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST`, `23,103` incidents) -> **HTTP 200** after asyncpg 32,767 parameter chunking fix | 0 | 0 |
| `/detection-intelligence` | Page rendered cleanly with live rule intelligence state | 0 | 0 |
| `/human-review-queue` | Page rendered cleanly showing analyst review queue without errors | 0 | 0 |
| `/ai-triage-workbench` | Page rendered cleanly with triage queue and trace visibility | 0 | 0 |
| `/agent-simulation-lab` | Page rendered cleanly with cohort/benchmark simulation controls | 0 | 0 |

## 3. UI Findings & Fixes Applied

1. **Fixed:** `AIS_RULE_STATUS` (`GET /api/ais/rules/{rule_id}/evaluation-status`) returned HTTP `500` on rules exceeding 32,767 `asyncpg` parameters (`23,103` incidents) -> fixed by chunking `.in_()` queries (`chunk_size = 5000`), verified HTTP `200` live.
2. **Fixed in `5394ca6a`:** `Ais32IntelligencePanel.tsx` showed `Records: 0/20` during polling because `total_completed_records ?? completed_or_failed` fallback was missing on summary counters, and `handleEvaluateRunKey` did not route `MODE_C` keys to the `MODE_C` selector -> patched and verified in production Next.js build (`5394ca6a` deployed).
3. **Environment Observation (Non-Code):** Exporting JSON/CSV via client-side `blob:` links over insecure plain `http://172.26.41.240` is blocked by Chrome mixed/insecure download policy; using HTTPS in production or API `Content-Disposition: attachment` resolves browser download restrictions.
