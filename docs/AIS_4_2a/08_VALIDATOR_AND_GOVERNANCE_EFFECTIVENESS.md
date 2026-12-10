# AIS 4.2a — Validator & Governance Effectiveness (Phase H)

## 1. Independent Validator Effectiveness (Holdout100)
- **E2 Baseline (`E_CANDIDATE`)**: `1` beneficial binary rejections, `5` harmful rejections (net `-4`).
- **Final (`AIS42A-CANDIDATE`)**: `2` beneficial wrong-binary rejections + `0` inconclusive rejections vs `4` harmful rejections (net `-2`), `0` material unsupported definitive claims, `16.67%` inconclusive definitive rate (`6552`, vs `0.0%` in E2).

## 2. Why Cycle 5a & AIS 4.2a Produce Zero Operational Published Definitive Verdicts
- Live governance (`VerdictGovernanceEngine`) replaced all validated definitive verdicts (`effective_operational_verdict = ANALYST_REVIEW`, `published_definitive_verdict_count = 0`) due to **global certification prerequisites** (`approved_contracts = 0/3862` — triggering `HISTORICAL_RULE_VERSION_UNVERIFIED` / `OUT_OF_DISTRIBUTION_OR_UNVERIFIED_RULE`), unresolved correlation population completeness (`INCOMPLETE_OR_UNKNOWN_POPULATION_TRIGGER_UNRESOLVED`), and unresolved tenant authorizations — NOT advisory mode alone.
- Observed `governance_decisions` breakdown on recent H100 page (`N=50`):
- `GOVERNANCE_ACCEPTED`: `37`
- `INCOMPLETE_OR_UNKNOWN_POPULATION_TRIGGER_UNRESOLVED`: `26`
- `HISTORICAL_RULE_VERSION_UNVERIFIED`: `24`
- `CORRELATION_CONDITIONS_UNRESOLVED`: `12`
- `REPLACED_FALSE_POSITIVE_WITH_ANALYST_REVIEW`: `10`
- `REPLACED_TRUE_POSITIVE_WITH_ANALYST_REVIEW`: `2`
- `MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED`: `1`
- `UNRESOLVED_RULE_DEPENDENCIES`: `1`
- `REPAIRED_UNSUPPORTED_OR_CONTRADICTED_CLAIMS`: `1`
- **Shadow-Mode Publication Eligibility (without weakening live safety gates)**:
  - Using default priors in shadow mode (`is_ood_rule=False`): **6** eligible (`5/6` accurate).
  - Using 5-fold OOF empirically calibrated confidence (`>=75%`, `suff>=70`, `gr>=0.99`, `VALIDATED`): **34** eligible (**27/34** accurate).
