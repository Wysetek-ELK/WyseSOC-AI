# AIS 4.2c — Independent Evaluation Readiness (`AIS_4_2_INDEPENDENT_HOLDOUT`)

## Protected Cohort Integrity (100% Preserved)
The following frozen cohorts remain untouched:
- `AIS_2_6E_FROZEN_20`
- `AIS_3_0_INDEPENDENT_HOLDOUT_100`
- `AIS_3_3_PILOT_COHORT` (40 pilot incidents untouched)
- `AIS_4_1_DEV20`

## Prospective Protocol (`AIS_4_2_INDEPENDENT_HOLDOUT`)
- Fresh prospective sampling after UPLA Gate 2 deployment, excluding near-duplicates across rule/entity/timestamp windows.
- Multi-tenant (`Demo-SOC`, `GDC_NOC`) and severity/TP/FP/Inconclusive stratified balance.
- Immediate ingestion snapshot preservation active (`evidence_preservation_snapshots`) before triage begins.
- Blind GT-3 human certification separated from runtime candidate (`AIS42C-CANDIDATE` frozen before evaluation; `ground_truth` zero-leakage isolation maintained).
- AIS 4.3 evaluation has NOT been initiated.
