# 10 — Production Capacity & Runtime Observations (Phase L)

| Metric | AIS 4.2a (H100) | AIS 4.2b (H100 N=100) | Production Target |
|---|---:|---:|---:|
| Mean / P50 Latency | 52.89s / 54.19s | **57.97s / 57.59s** | — |
| P95 / P99 Latency | 67.39s / 70.89s | **89.11s / 103.33s** | — |
| Prompt / Completion Tokens (mean) | 5,204.9 / 493.5 | **5796.7 / 505.3** | — |
| Overflows / Final Truncations | 0 / 0 | **0 / 0** | 0 |
| Sequential Throughput | 1,634 / day | **1490.4 / day** | **10,000 -> 30,000 / day** (6.71x / 20.13x) |
| Server 1 RAM Snapshot | peak 98.2% (15.09 GiB) | **observed 87.0–99.1% (15.22/15.36 GiB)** | Dedicated DB / Worker |

- **Observed Bottleneck**: Server 1 hosts FastAPI, PostgreSQL, Redis, Celery, and Next.js SSR within **15.36 GiB RAM**; long sequential benchmark loops required batch chunking (`batch_size=3`) due to transient worker restarts/HTTP 502s at 99.1% memory pressure.
- **Optimization Recommendations (No Infrastructure Changes Executed in 4.2b)**: (1) Separate PostgreSQL/Redis from API/worker node or increase Server 1 RAM >= 32 GiB; (2) Deterministic pre-filtering once rules are certified; (3) Deduplicate identical raw-evidence clusters (`3%` exact savings on H100); (4) Horizontal multi-replica vLLM workers (`6x–19x`) for 10k–30k/day targets.
