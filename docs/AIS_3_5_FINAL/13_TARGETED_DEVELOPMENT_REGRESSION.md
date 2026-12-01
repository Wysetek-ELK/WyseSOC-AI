# Phase 12 — Targeted Development Regression (`AIS_3_2_DEVELOPMENT`)

- **Historical Reference Baseline:** `AIS34-DEV-CYCLE2-FINAL-20261130T1150Z` (N=6 on Server 2 `Qwen/Qwen3-14B-AWQ`: 6/6 Mode A & Mode B/C completed, 0 overflows, 0 truncations).
- **Post-AIS 3.5 Live Re-Execution Status:** `NOT_EXECUTED_REQUIRES_ADMIN_UI_SESSION`
  - Server 1 (`172.26.41.240`) now runs AIS 3.5 commit `e06ef07a125c81b7b0dabab48927e36c06043ca7` with `/api/health` confirming Server 2 `Qwen/Qwen3-14B-AWQ` `ONLINE` and `circuit_breaker_state=CLOSED`.
  - Workstation holds no stored Server 1 Admin JWT (`POST /api/ais32/runs/execute`), and direct SSH outside UPLA Gate 2 is disallowed; the owner/admin can trigger a fresh `AIS_3_2_DEVELOPMENT` run directly after uploading the 21 XML files in `/detection-intelligence`.
- **Deterministic Regression Suites (Post-Fix):** `40 passed, 0 failed` in backend AIS/FSI verification (mocked LLM transport explicitly labeled as unit/regression testing only).
- **Manifest:** [AIS35_DEVELOPMENT_BENCHMARK.json](AIS35_DEVELOPMENT_BENCHMARK.json)
