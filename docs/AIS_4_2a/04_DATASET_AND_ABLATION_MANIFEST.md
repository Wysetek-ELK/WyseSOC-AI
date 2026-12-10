# AIS 4.2a — Dataset & Ablation Manifest (Phase D)

| Cohort | Role in AIS 4.2a | Count | Unique Clusters | GT Breakdown | Status |
|---|---|---:|---:|---|---|
| `AIS_4_1_DEV20` | Development Regression | 20 | 20 | `2 TP, 18 FP, 0 INC` | Executed |
| `AIS_3_0_INDEPENDENT_HOLDOUT_100` | Exposed Dev / Direct Cycle 5a Baseline | 100 | 97 | `29 TP, 65 FP, 6 INC` | Executed (`0` cross-cohort FID/hash overlap with DEV20; duplicate pairs `4871/4872`, `12116/12117`, `12542/12543`) |
| **Combined Tier B1** | Pooled Dev & Calibration Cohort | 120 | 117 | `31 TP, 83 FP, 6 INC` | Frozen (`0` leakage) |
| `AIS_3_3_PILOT_COHORT` | Protected Pilot | 40 | 40 | `0` locked GT3 | **UNTOUCHED / SEALED** |
| `AIS_4_2_INDEPENDENT_HOLDOUT` | Future Independent Certification | 0 | 0 | N/A | Not built in AIS 4.2a (`MA-42-06`/`07` deferred) |
