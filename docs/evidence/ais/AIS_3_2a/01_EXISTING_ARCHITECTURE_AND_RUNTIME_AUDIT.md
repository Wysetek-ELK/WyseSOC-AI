# 01 — Existing Architecture & Runtime Audit

- **Git Baseline:** `feature/phase3-compact-ui` @ `82c06ab` (`82c06ab8b45f0fa91aed951dff1539e5f3f1f31a`)
- **SQLite Operational Baseline:** 51 rules (40 with `pattern_logic`), 23 incidents, 21 ground-truth records, 46 prompt versions, cohort `AIS_2_6E_FROZEN_20`.
- **Gap Found:** Prior to AIS 3.2a, `verdict_pipeline.py` and `ais32_benchmark_service.py` lacked deterministic AST rule execution, exact integer nanosecond timestamp math, 4-state population completeness tracking, SHA-256 sealed `VerifiedIntelligencePackage`, and application-level `ACCEPT`/`REPAIR`/`REPLACE`/`HOLD` publication governance.
