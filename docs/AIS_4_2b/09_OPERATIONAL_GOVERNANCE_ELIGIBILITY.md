# 09 — Operational Governance Eligibility Recovery (Phase K)

- **Raw Definitive Verdicts (H100)**: **48** (`10 TP, 28 TN, 6 FP, 4 FN`)
- **Validated Definitive Verdicts (H100)**: **41** (`9 TP, 25 TN, 3 FP, 4 FN`)
- **Live Operationally Published Definitive Verdicts (H100)**: **0** (`effective_operational_verdict = ANALYST_REVIEW` / `NOT_ISSUED` — live governance safety gates preserved; automatic publication NOT enabled).
- **Shadow Publication-Eligible Verdicts (OOF >=75%, `VALIDATED`, `suff>=70`, `gr>=0.99`, non-HOLD)**: **7** (**5/7** correct = **71.43%**, **2** wrong).

## Complete Blocker Breakdown Across All 100 H100 Governance Audits
- `HISTORICAL_RULE_VERSION_UNVERIFIED`: **25** (global rule XML version replay not yet bound/certified by human owner)
- `AUTHORITATIVE_INPUT_CONFLICT` / Population `UNKNOWN`: **54** / **20**
- `CORRELATION_CONDITIONS_UNRESOLVED`: **16**
- `MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED` / `UNRESOLVED_RULE_DEPENDENCIES`: **3** / **3**
- **Path to Live Publication**: Certifying the **21** `HUMAN_APPROVAL_PENDING` rule contracts in UI clears the `UNAPPROVED_RULE_CONTRACT_FOR_AUTOMATION` blocker for those rules without weakening safety gates.
