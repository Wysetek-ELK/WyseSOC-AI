# 09 — Incident-to-Rule Mapping & Historical Reconciliation

- **Service (`backend/app/services/rule_mapping_service.py`):** Reconciles all `Incident` rows against authoritative `Rule` / `RuleVersion` definitions without mutating historical analyst ground truth, raw logs, or prior verdicts.
- **Explicit Historical Version States:**
  - `EXACT_HISTORICAL_RULE_VERSION`
  - `VERIFIED_UNCHANGED_CURRENT_RULE_VERSION`
  - `CURRENT_RULE_VERSION_UNVERIFIED_HISTORY`
  - `MULTIPLE_CANDIDATE_RULES`
  - `INCOMPLETE_RULE_DEFINITION`
  - `RULE_NOT_FOUND`
- **API Endpoints (`backend/app/api/rules.py`):**
  - `GET /api/rules/mapping/coverage`: returns separate numerator/denominator telemetry (`total_incident_mapping`, `authoritative_rule_identity`, `verified_rule_version`, `executable_rule_coverage`, `dependency_complete`, `historical_version_verified`).
  - `POST /api/rules/mapping/reconcile`: admin-gated manual reconciliation trigger.
- **Stage-1 Cloned `ai_verdict.db` Reconciliation Result:** Out of `23` local dev incidents: `20/23` (`86.96%`) mapped by `event_type` (`CURRENT_VERSION_ONLY` against pre-existing CrowdStrike/Prisma stubs), `3/23` `RULE_NOT_FOUND`, and `0/23` (`0.0%`) matched the 200-rule FortiSIEM export (`EXPORT_COVERAGE_UNVERIFIED`), confirming strict non-fabrication.
