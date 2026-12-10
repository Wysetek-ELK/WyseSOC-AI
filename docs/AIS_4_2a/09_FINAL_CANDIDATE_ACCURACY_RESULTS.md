# AIS 4.2a — Final Candidate (`AIS42A-CANDIDATE`) Accuracy Results (Phase I)

> Explicitly identified as **Development/Regression Results** (`AIS_4_1_DEV20` + `AIS_3_0_INDEPENDENT_HOLDOUT_100`), NOT independent certification.

| Metric | Cycle 5a Val (H100) | AIS 4.2a Raw (H100) | AIS 4.2a Val (H100) | AIS 4.2a Val Dedup97 | AIS 4.2a Val (DEV20) | Target |
|---|---:|---:|---:|---:|---:|---:|
| Selective Accuracy | 54.17% | 70.97% | **72.0%** ([52.42, 85.72]) | 72.0% | **100.0%** | >=90% |
| Binary Coverage | 51.06% | 32.98% | **26.6%** ([18.71, 36.32]) | 27.47% | **60.0%** | >=70% |
| Correct Verdict Yield | 27.66% | 23.4% | **19.15%** ([12.47, 28.25]) | 19.78% | **60.0%** | >=63% |
| TP Recall | 41.38% | 17.24% | **13.79%** ([5.5, 30.56]) | 15.38% | **50.0%** | >=80% |
| FP Recall | 21.54% | 26.15% | **21.54%** ([13.29, 32.97]) | 21.54% | **61.11%** | >=80% |
| TP Precision / FP Precision | 40.0% / 77.78% | 55.56% / 77.27% | **57.14% / 77.78%** | 57.14% / 77.78% | 100.0% / 100.0% | — |
| Balanced Accuracy / Macro F1 | — / 37.21% | 21.7% / 32.7% | **17.66% / 27.98%** | 18.46% / 28.99% | 55.55% / 71.27% | — |
| Inconclusive Definitive Rate | 16.67% | 16.67% | **16.67%** | 0.0% | 0.0% | 0% |
| Confusion (`TP/TN/FP/FN/Abst`) | `12/14/18/4/46` | `5/17/4/5/63` | **`4/14/3/4/69`** | `4/14/3/4/66` | `1/11/0/0/8` | — |
