# 07 — Live Sequential GPU Benchmark Results (Phases H–I)

> All runs executed sequentially on Server 2 (`Qwen/Qwen3-14B-AWQ`) under the GPU execution lock (`0` cached/replayed inferences, `100/100` live H100 completion, `20/20` live DEV20 R2 completion). Datasets remain exposed development/regression suites.

| Metric | Cycle 5a Val (H100) | AIS 4.2a Val (H100) | AIS 4.2b Raw (H100) | AIS 4.2b Val (H100) | AIS 4.2b Dedup97 (H100) | AIS 4.2b Val (DEV20 R2) | Target |
|---|---:|---:|---:|---:|---:|---:|---:|
| Selective Accuracy | 54.17% | 72.00% | 79.17% | **82.93%** | 82.93% | **100.0%** | >=90% |
| Binary Coverage | 51.06% | 26.60% | 51.06% | **43.62%** | 45.05% | **65.0%** | >=70% |
| Correct Verdict Yield | 27.66% | 19.15% | 40.43% | **36.17%** | 37.36% | **65.0%** | >=63% |
| TP Recall | 41.38% | 13.79% | 34.48% | **31.03%** | 34.62% | **100.0%** | >=80% |
| FP Recall | 21.54% | 21.54% | 43.08% | **38.46%** | 38.46% | **61.11%** | >=80% |
| Inconclusive Def Rate | 16.67% | 16.67% | 0.0% | **0.0%** | 0.0% | **0.0%** | 0% |
| Confusion (`TP/TN/FP/FN/Abst`) | `12/14/18/4/46` | `4/14/3/4/69` | `10/28/6/4/46` | **`9/25/3/4/53`** | `9/25/3/4/50` | **`2/11/0/0/7`** | — |

## Paired Transition Analysis (AIS 4.2a Val -> AIS 4.2b Val, H100 N=100)
- `ABSTAINED -> CORRECT`: **+17** (`14, 141, 2043, 4470, 5119, 7515, 9620, 12609, 13021, 13218, 14175, 14205, 14217, 14471, 15166, 15482, 15570`)
- `WRONG -> ABSTAINED`: **+4** (`7301, 10402, 10723, 16164`)
- `INCONCLUSIVE_DEF -> ABSTAINED`: **+1** (`6552`)
- `CORRECT -> CORRECT`: **17**, `ABSTAINED -> ABSTAINED`: **53**, `WRONG -> WRONG`: **3** (`11002, 12450, 16135`)
- `ABSTAINED -> WRONG`: **4** (`5558, 5595, 6700, 11068`), `CORRECT -> ABSTAINED`: **1** (`13002`)
- **Net correct binary verdict gain**: **+16** (`18 -> 34`, **+88.9% relative increase** in correct verdicts).
