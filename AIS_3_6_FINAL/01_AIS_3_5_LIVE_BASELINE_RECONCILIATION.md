# 01 — AIS 3.5 Live Baseline Reconciliation

- **Status:** `PASS` (Reconciled with 4 remediated engineering defects + 1 operational dependency group)
- **Server 1 Live URL:** `http://172.26.41.240` (`/opt/wysesoc-ai`, Alembic `022_fsi10_pg_widen_datasource`)
- **AIS 3.5 Baseline Commit:** `e06ef07a125c81b7b0dabab48927e36c06043ca7` (closeout `b48135f8ba894007f1a8d0a6ce7cc928b16ecbdb`)
- **Server 2 Status:** `Qwen/Qwen3-14B-AWQ` `ONLINE` (`max_model_len=8192`, `circuit_breaker_state=CLOSED`, untouched)

## Key Reconciliation Findings
1. **Deployment/Import Timing Drift:** Owner uploaded 20 FortiSIEM XML files (`XML-20261201T031919Z-60C53C`, `2026-12-01T03:19:19Z`) under FSI 1.1 (`d510ab4`) before AIS 3.5 (`e06ef07`) deployed (`04:50Z`). Persisted `Rule.parse_status` still reflects `d510ab4`, whereas `/api/ais32/overview` (`classify_rule_support()`) runs live `3.5.0`. Remediated via `POST /api/rules/reparse`.
2. **Detection Intelligence Readiness UI/API Mismatch:** `ACTIVE` rules and `DEPENDENCY_REQUIRED` rules displayed `Blocked / Incomplete — Gates: 8/8 (0 missing)`. Remediated in `rules.py`, `schemas/rule.py`, and `detection-intelligence/page.tsx`.
3. **Studio Readiness Gate K04 & XML Count:** Fixed `xml_imported_rules_count` (`0` -> `AUTHORITATIVE_XML` count) and Gate K04 dependency check in `ais32_benchmark_service.py`.
4. **`GENERIC_UNKNOWN` Blocked-Traffic Policy:** Set `blocked_traffic_can_still_be_tp=True` in `verdict_semantics_engine.py`.
