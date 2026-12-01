# 02 — Independent Verdict Governance Hardening (Phase 1)

- **Target Modules:**
  - `backend/app/services/verdict_governance_engine.py`
  - `backend/app/services/verdict_pipeline.py`
  - `backend/app/services/ais32_benchmark_service.py`
- **Primary Incident Regression Closed:** Incident `106` (`TRUNCATED_OUTPUT` + `REQUIRES_ATTENTION` previously yielded `governance_action="ACCEPT"`, `governed_verdict="TRUE_POSITIVE"`, `publication_status="PUBLISHED"`).

---

## 1. Enforced Governance Precedence

`VerdictGovernanceEngine.govern()` now enforces fail-closed precedence before any Principle 15 or deterministic classification can yield `ACCEPT` or a definitive `TRUE_POSITIVE` / `FALSE_POSITIVE`:

1. **Context Overflow & Upstream Execution Failure (`overflow_error`, `inference_failed`, `execution_provenance_verified is False`)** -> Immediate `HOLD` (`NOT_ISSUED`, `publication_status="NOT_ISSUED"`).
2. **Package Integrity (`authoritative_facts_sha256` & `immutable=True`), Critical Evidence Dropped (`evidence_audit.critical_evidence_dropped`), Input Conflicts, Unsupported Semantics, Contract Approval (`enforce_approved_contract`)** -> Immediate `HOLD` (`NOT_ISSUED`).
3. **Completion & Schema Integrity (`is_truncated`, `is_schema_invalid`)** -> Evaluated unconditionally across `resp["_truncated_output"]`, `finish_reason == "length"`, `structured_check["truncated_output" | "schema_valid"]`, `claim_check["schema_errors"]`, and `validator_result.validation_status`. Any real truncated or malformed-schema assessment (including parsed `TRUE_POSITIVE` / `FALSE_POSITIVE`) returns `HOLD` (`NOT_ISSUED`, `publication_status="NOT_ISSUED"`, reason codes `OUTPUT_TRUNCATED` / `INVALID_OR_TRUNCATED_LLM_OUTPUT`), never `ACCEPT` and never a published definitive verdict.
4. **Explicit Validator Rejection (`validator_rejected`)** -> When `ModularVerdictValidator` rejects a proposed decisive verdict (`REJECTED`, `INSUFFICIENT_EVIDENCE`, `ABSTAINED`, or `final_verdict == "REQUIRES_ATTENTION"`), `policy_verdict` is constrained to `ANALYST_REVIEW` (`VALIDATOR_REJECTED_DEFINITIVE_VERDICT`), blocking `ACCEPT` on definitive `TRUE_POSITIVE` / `FALSE_POSITIVE`.
5. **Production & Benchmark Parity** -> Both `ais32_benchmark_service.execute_mode_run()` and `verdict_pipeline.run_shared_verdict_pipeline()` pass full `finish_reason`, `structured_check`, `validator_result`, `evidence_audit`, and `overflow_error` telemetry into `VerdictGovernanceEngine.govern()`, and `verdict_pipeline.py` synchronizes final dispositions uniformly across both `ACCEPT`, `REPLACE`, and `HOLD`.
