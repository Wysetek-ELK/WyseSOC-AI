# AIS 4.2d GPU and Token Efficiency Report

**Server 1 (Backend/Orchestrator):** `http://172.26.41.240` (`5394ca6aff98a3fc179f7aa1071423e9d1af7070`)  
**Server 2 (Inference Node):** `verdictum-cortex-01` — `Qwen/Qwen3-14B-AWQ` (vLLM, `max_model_len = 8192`)  

## 1. Live Server 2 GPU Health Snapshot

Observed directly via authenticated live UI (`/agent-mission-control` telemetry widget and `GET /api/health` on Server 1):

- **Status:** `ONLINE` (`circuit_breaker_state: CLOSED`)
- **GPU Device:** `Tesla T4`
- **VRAM Consumption:** `88.8%` (`13.31 GiB / 15 GiB`, `1.25 GiB` free)
- **Temperature:** `33°C`
- **Power Draw:** `24.9W / 70W`
- **Health Ping Latency:** `18.7 ms`
- **Telemetry Source:** `prometheus_nvidia_textfile+vllm`

## 2. Token Consumption, Latency & Throughput Comparison

| Run Key | Mode | Cases | Requests (Retries) | Prompt Tokens (Avg/Case) | Completion Tokens (Avg/Case) | Total Tokens | Mean Latency (ms) | Median Latency (ms) | P95 Latency (ms) | Est. Daily Throughput (inc/day) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `AIS42A-E2-H100-A_RAW` | Mode A (AIS 4.2a) | 100 | N/R | 446,031 (`4,460.3`) | 56,073 (`560.7`) | 502,104 | 50,315.12 | 43,752.79 | 82,381.21 | N/R |
| `AIS42B-H100-CANDIDATE` | Mode B (AIS 4.2b) | 100 | 104 (`4`) | 579,671 (`5,796.7`) | 50,531 (`505.3`) | 630,202 | 57,972.41 | 57,222.53 | 91,915.35 | N/R |
| `AIS42B-DEV20-CANDIDATE-R2` | Mode B (AIS 4.2b) | 20 | 20 (`0`) | 119,240 (`5,962.0`) | 9,898 (`494.9`) | 129,138 | 54,956.45 | 56,533.10 | 76,202.75 | 1,572.2 |
| `AIS42D-AIS_4_1_DEV20-MODE_C-20261211124104` | Mode C (`6a6ff4f4`) | 20 | 23 (`3`) | 144,805 (`7,240.2`) | 11,915 (`595.8`) | 156,720 | 70,310.24 | 66,518.92 | 104,977.77 | 1,228.8 |

## 3. Token Ceiling Pressure & Prompt Compaction Applied (`5394ca6a`)

1. **Observed Context-Window Headroom on `6a6ff4f4`:**
   - Peak single-request prompt reached **`7,557 / 8,192` tokens** (`max_single_request_prompt_tokens`) during `AIS42D-AIS_4_1_DEV20-MODE_C-20261211124104`, averaging **`7,240.2` prompt tokens/incident** (`+1,278.2` tokens over `AIS42B-DEV20-CANDIDATE-R2`).
   - `18 / 20` cases succeeded on first attempt (`2` retried across `3` retries -> `0` final truncations and `0` context overflows).
   - Retry overhead increased mean latency from `54,956.45 ms` (`Mode B`) to `70,310.24 ms` (`Mode C`), cutting sequential throughput from `1,572.2` to `1,228.8` incidents/day.

2. **Root Cause & Deployed Optimization (`5394ca6aff98a3fc179f7aa1071423e9d1af7070`):**
   - Root cause inspection identified duplicate archetype blocks in `base_sys` (`universal_prompt_engine.py`) and verbose multi-line Agent 3 Verification Ledger serialization (`services/agents/dynamic_prompt_engine.py`).
   - Deployed fix (`5394ca6a`) deduplicated the legacy `ARCHETYPE (...)` system block when an `AIS42D` archetype block is active and compacted the ledger into single-line structured summaries (`Agent 3 Ledger: verified=..., gaps=...`).
   - All 9 backend regression suites (`46 passed`) verified prompt rendering and budget behavior locally prior to deployment. Live token/latency reduction on `AIS_4_1_DEV20` R2 and `AIS_3_0_INDEPENDENT_HOLDOUT_100` (`MODE_C`) remains to be measured on Server 1/2 (expected ~90–115 minutes sequential run for H100).

3. **LLM Call Discipline:**
   - **Rule contract inventory (`3,862` rules):** `0` LLM calls (100% deterministic XML + DB verification).
   - **Per-incident investigation:** Strictly single-pass Agent 4 (`Qwen/Qwen3-14B-AWQ`) invocation unless bounded schema/recovery retry triggers (`23` calls for `20` incidents = `1.15` calls/incident).
