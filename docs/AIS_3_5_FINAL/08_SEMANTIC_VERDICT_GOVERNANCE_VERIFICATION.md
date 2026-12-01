# Phase 7 — Semantic Verdict Governance Verification (`3.5.0`)

- Removed the non-executable partial-rule bypass in `ais32_benchmark_service.py` and `verdict_pipeline.py` that previously forwarded `val_res.final_verdict` into `detection_objective_established` and `requires_authorization_check=False`.
- Updated `VerdictGovernanceEngine.govern()` (`GOVERNANCE_POLICY_VERSION = "3.5.0"`) to enforce mandatory authorization when `org.context_status == "UNKNOWN"` on authorization-dependent archetypes or blocked-traffic `FALSE_POSITIVE` claims, and to prevent definitive TP/FP publication when `unresolved_rule_dependencies` or `historical_rule_version_unverified` are present.
- Preserved legitimate grounded TP/FP controls (`NONE_MATCHED` or explicit verified context).
- **Decision Matrix:** [SEMANTIC_GOVERNANCE_DECISION_MATRIX.json](SEMANTIC_GOVERNANCE_DECISION_MATRIX.json)
