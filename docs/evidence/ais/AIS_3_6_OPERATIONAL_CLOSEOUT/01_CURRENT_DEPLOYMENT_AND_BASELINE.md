# 01 — Current Deployment and Baseline Verification

- **Generated At:** 2026-12-01T13:32:00+05:30
- **Server 1 Application URL:** `http://172.26.41.240` (`verdictum-core-01`)
- **Server 2 Inference URL:** `http://13.204.214.64:8000/v1` (`verdictum-cortex-01`, model `Qwen/Qwen3-14B-AWQ`, `max_model_len=8192`, `allow_mock_fallback=false`)
- **Deployed Application Code SHA:** `8a82eef45c2e37a37e58d7840a00555269190473`
- **Deployed Evidence Sync SHA:** `1d09734eba588155173a331b469cf57b2ea4aa9a`
- **Prior UPLA Executions:** `upla-20261201-060857-77aa4b` (code/build deploy), `upla-20261201-062042-d05fee` (AIS_3_6_FINAL evidence sync)

## Baseline Reconciliation Against Historical AIS 3.6 Summary

| Metric | Historical (`AIS_3_6_FINAL` Pre-Reparse) | Live Server 1 Pre-Reparse Check | Live Server 1 Post-Reparse (`2026-12-01T13:32:00+05:30`) | Status |
|---|---:|---:|---:|---|
| Total rules | 3,862 | 3,862 | 3,862 | MATCH |
| Authoritative XML rules | 3,859 | 3,859 | 3,859 | MATCH |
| Persisted `EXECUTABLE` (`GET /api/rules/stats`) | 3,249 | 3,249 | **3,263** | UPDATED (`+14`) |
| `needs_attention_rules` | 613 | 613 | **599** | UPDATED (`-14`) |
| `dependency_blocked_rules` | 523 | 523 | **510** | UPDATED (`-13`) |
| `unsupported_rules` | 87 | 87 | **86** | UPDATED (`-1`) |
| `metadata_only_rules` | 3 | 3 | 3 | MATCH |
| Evaluator AST executable (`/api/ais32/overview`) | 3,261 | 3,261 | 3,261 | EXPLAINED (`3263 - 3 + 1`) |
| Total / Mapped incidents | 13,347 / 13,347 | 13,347 / 13,347 | 13,347 / 13,347 | MATCH (100% identity) |
| Executable incident rule logic coverage | 14 (expected under 3.5.0) / 20 (stale stats) | 20 / 13,347 (0.15%) | **14 / 13,347 (0.10%)** | RECONCILED (`PH_RULE_ANOMALY_DECREASING_EPS` corrected) |
| Fresh AIS 3.6 Dev GPU Regression | NOT EXECUTED | NOT EXECUTED | **`AIS36-DEV-20261201073348Z` (6/6 A, 6/6 B, C)** | COMPLETED LIVE |
