# AIS 4.2a — Runtime & Production Capacity Observations (Phase K)

| Metric | Cycle 5a Baseline | AIS 4.2a (`H100` `AIS42A-CANDIDATE`) | Production Target |
|---|---:|---:|---:|
| Mean Inference Latency | 50.17 s | **52.89 s** | — |
| P50 / P95 / P99 Latency | — | **54.19s / 67.39s / 70.89s** | — |
| Prompt / Completion Tokens (mean) | — | **5204.9 / 493.5** | — |
| Server 2 GPU Util / VRAM | 99.3% GPU | **98.21% (peak 100.0%) / 13.31 GiB** | Keep T4 untouched in 4.2a |
| Server 1 CPU / RAM Util | Peak 98.3% RAM | **CPU mean 11.85% / RAM mean 78.63% (peak 98.2%, 15.09 GiB)** | Monitor / separate DB/worker |
| Sequential Throughput | ~1,722/day | **1634/day** | **30,000/day** (18.36x gap) |
| Exact Raw-Evidence Duplicates | 3 pairs in H100 | **3.0% exact duplicates (97/100 clusters in H100)** | Cache/dedup offload candidate |

- **Server 1 Memory Diagnosis**: Server 1 shares `15.36 GiB` RAM across multi-worker FastAPI/Uvicorn (`ModelTokenizerService` + SQLAlchemy ORM event graphs), Celery, PostgreSQL, Redis, and Next.js SSR. Even under sequential single-GPU locking, RSS baseline remains ~70–83% and peaks near 90–98% during concurrent UI/eval queries.
- **Deterministic Offload Observation**: Operational noise & deterministic rule-contract patterns (`bogon` zero-recv, `PHL_INFO` log-delay, internal zero-byte denies) plus 3% raw-hash duplicates could offload deterministically before LLM queueing once contracts are approved.
