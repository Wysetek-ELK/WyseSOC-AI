# 08 — Empirical Confidence Calibration (Phase J)

Evaluated via `EvidenceConfidenceCalibrator` across **Combined Tier B1 (`114` binary GT items, `117` unique clusters)** using **group-aware 5-fold OOF** keeping duplicate pairs (`4871/4872`, `12116/12117`, `12542/12543`) in identical folds.

| Calibration Mode | Def Count | Correct | ECE (%) | Brier Score |
|---|---:|---:|---:|---:|
| Raw LLM Self-Confidence (Tier B1) | 62 | 51 | 11.21% | 0.1613 |
| Validated Raw Confidence (Tier B1) | 54 | 47 | 5.19% | 0.1136 |
| Validated OOF Penalized Calibrator | 54 | 47 | 10.7% | 0.1146 |
| **Validated OOF Empirical Band** | **54** | **47** | **5.5%** | **0.1262** |
| TP-Only (OOF Empirical Band) | 14 | 11 | 10.86% | 0.187 |
| FP-Only (OOF Empirical Band) | 40 | 36 | 7.33% | 0.1049 |

- **Target <=10% OOF ECE ACHIEVED** (`5.5%` <= `10.0%`, down from `15.04%` in AIS 4.2a). High-confidence incorrect verdicts (`raw >= 80%`) remain tracked in `CALIBRATION_RESULTS.json` (`7` cases across Tier B1). Remains development-stage calibration until validated on a fresh protected cohort.
