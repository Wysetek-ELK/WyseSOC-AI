# AIS 4.2a — Empirical Confidence Calibration (Phase G)

Evaluated via `EvidenceConfidenceCalibrator` + `CalibrationEvaluationService` using **group-aware 5-fold out-of-fold** (`cluster = raw_evidence_sha256`, keeping duplicate pairs together) and **DEV20 -> Holdout100 cross-cohort split**.

| Calibration Mode | Partitioning | Def Count | ECE (%) | Brier Score | 90-100 Acc (%) |
|---|---|---:|---:|---:|---:|
| Cycle 5a Raw LLM | Baseline H100 | 53 | 36.98% | 0.3845 | 53.66% |
| Cycle 5a Validated App | Baseline H100 | 48 | 39.27% | 0.4056 | — |
| AIS 4.2a Raw LLM | Tier B1 (114 bin) | 43 | 13.14% | 0.1872 | 77.42 |
| AIS 4.2a Default-Prior Val | Server 1 OOD Locked | 37 | 19.97% | 0.2288 | N/A (n=0) |
| AIS 4.2a OOF Penalized Calibrator | **5-Fold Group OOF** | 37 | **15.03%** | **0.1832** | 83.33 |
| AIS 4.2a OOF Empirical Band | **5-Fold Group OOF** | 37 | **15.04%** | **0.1777** | N/A (n=0) |
| DEV20 -> H100 Split | **Out-of-Cohort** | 25 | 25.12% | 0.2518 | — |
