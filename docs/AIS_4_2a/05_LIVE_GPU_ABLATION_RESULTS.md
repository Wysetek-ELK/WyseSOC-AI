# AIS 4.2a — Sequential Live GPU Ablation Benchmark Results (Phase E / MA-42-05)

Executed sequentially against `Qwen/Qwen3-14B-AWQ` (`100%` completion, `0` failed requests, `0` context overflows across all `480` E2 ablation + `120` final candidate live GPU inferences).

## Holdout100 (`AIS_3_0_INDEPENDENT_HOLDOUT_100`, N=100, 94 binary + 6 inconclusive)

| Profile | Stage | Selective Acc | Binary Cov | Correct Yield | TP Recall | FP Recall | Inc Def % | Val Net Contrib |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Cycle 5a (`C5A`) | Validated | 54.17% | 51.06% | 27.66% | 41.38% | 21.54% | 16.67% | — |
| `A_RAW` (`MODE_A`) | Raw LLM | 52.94% | 18.09% | 9.57% | 0.0% | 13.85% | 0.0% | — |
| `A_RAW` (`MODE_A`) | Validated | 62.5% | 8.51% | 5.32% | 0.0% | 7.69% | 0.0% | 1 |
| `B_DET` (Det Only) | Validated | 70.83% | 25.53% | 18.09% | 24.14% | 15.38% | 0.0% | -5 |
| `C_ORG` (Org Only) | Validated | 71.43% | 7.45% | 5.32% | 0.0% | 7.69% | 0.0% | 1 |
| `D_HYBRID` (Pre-Val) | Raw LLM | 75.0% | 29.79% | 22.34% | 17.24% | 24.62% | 0.0% | — |
| `E_CANDIDATE` (AIS 4.2) | Validated | 72.73% | 23.4% | 17.02% | 13.79% | 18.46% | 0.0% | -4 |
| `AIS42A-CANDIDATE` (Raw) | Raw LLM | 70.97% | 32.98% | 23.4% | 17.24% | 26.15% | 16.67% | — |
| **`AIS42A-CANDIDATE` (Val)** | **Validated** | **72.0%** | **26.6%** | **19.15%** | **13.79%** | **21.54%** | **16.67%** | **-2** |

## Paired Contribution Analysis (Holdout100)
- `A_RAW -> B_DET` (Deterministic rule + evidence processing): net **+13** (`16` improved, `3` harmed)
- `A_RAW -> C_ORG` (Non-authorizing CMDB org inventory only): net **+3** (`7` improved, `4` harmed)
- `E2 (AIS 4.2) -> AIS42A-CANDIDATE` (Phase F recovery): net **+2** on Holdout100 (`4` improved, `2` harmed) and **+4** on DEV20 (`100.0%` validated selective accuracy, `0` harmed).
