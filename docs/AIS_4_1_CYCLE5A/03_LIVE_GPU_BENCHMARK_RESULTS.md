# 03 — Independent Live GPU Benchmark Results (`AIS41-C5A-HOLDOUT100-20261209T130526Z`)

## Execution Provenance & Sealing
- **Run Key:** `AIS41-C5A-HOLDOUT100-20261209T130526Z` (`MODE_B`, `candidate_profile=AIS41-C4F-CANDIDATE`, `LIVE_SERVER2_VLLM`)
- **Execution Window (UTC):** `2026-12-09T13:05:26.487350+00:00` .. `2026-12-09T14:30:42.494870+00:00` (1h 26m sequential single-concurrency run)
- **Inference Seal SHA-256 (Sealed Prior to GT Scoring):** `9bf48757dc0d84e3a06f42088c724ac975f8ba96ac98a94be345aab34974f9f4`
- **Completion & Reliability:** **`100/100` (`100.0%`) `COMPLETED`**, `0` `CONTEXT_OVERFLOW`, `0` failed requests, `0` retries (`100` total GPU requests), `100/100` first-attempt valid structured JSON outputs (`0` truncations).

## Token & Latency Telemetry
- **Total Prompt Tokens:** `514,108` (mean `5141.1`, max single request `6887 <= 7424`)
- **Total Completion Tokens:** `47,460` (mean `474.6`)
- **Latency (ms):** Mean **`50170.0`**, Median **`51280.69`**, P95 **`65199.67`**, Min/Max `33889.02` / `70052.72`

## Server 1 & Server 2 Live Telemetry (`333` Samples)
- **Server 2 (`verdictum-cortex-01`, Tesla T4):** GPU utilization `0.0%–100.0%` (mean `99.3%`), VRAM `13.31–13.31 GiB / 15.0 GiB`, temperature `39.0°C–53.0°C` (mean `50.8°C`); pre/post vLLM probe latency `18.98 ms` / `20.11 ms`.
- **Server 1 (`verdictum-app-01`):** RAM utilization `65.0%–98.3%` (transient peak `15.09 / 15.36 GiB` mid-run, settling to `81.8%` post-run).

## Three-Layer Outcome Summary (`N=100`: `29 TP`, `65 FP`, `6 INCONCLUSIVE`)
| Layer | Selective Accuracy | Binary Coverage (`N=94`) | Correct Yield (`N=94`) | TP / TN / FP / FN / ABST (Binary) | `INCONCLUSIVE` (`Esc / Def`) |
|---|---:|---:|---:|---|---|
| **Raw LLM (`Qwen3-14B-AWQ`)** | **`56.6%`** (`30/53`) | `56.38%` (`53/94`) | `31.91%` (`30/94`) | `13 / 17 / 18 / 5 / 41` | `5 / 1` (`6552`) |
| **Validated App (`Validator 3.2.0`)** | **`54.17%`** (`26/48`) | `51.06%` (`48/94`) | `27.66%` (`26/94`) | `12 / 14 / 18 / 4 / 46` | `5 / 1` (`6552`) |
| **Governed Operational (`Gov 3.5.0`)** | `N/A` (`0/0`) | `0.0%` (`0/94`) | `0.0%` (`0/94`) | `0 / 0 / 0 / 0 / 94` | `6 / 0` |
