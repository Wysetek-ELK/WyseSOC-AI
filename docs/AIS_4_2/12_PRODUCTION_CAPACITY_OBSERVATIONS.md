# 12. Production Capacity & Scalability Observations (30,000 Incidents/Day Target)

**Measurement Basis:** Observed Cycle 5a Sequential GPU Benchmark (`N=100` real incidents on Server 1 + Server 2 `Qwen/Qwen3-14B-AWQ`)  
**Target Production Workload:** **`30,000` incidents / day** (~`0.347` incidents/sec average; burst ~`1–3` incidents/sec)

---

## 1. Empirical Cycle 5a Runtime & Resource Measurements

- **Mean Sequential Latency:** `50170.00` ms (**`50.17` s/incident**; median `51707.83` ms; max `70052.72` ms)
- **Token Budget Consumption:** `mean = 5141.1` prompt tokens (max `6887`), `mean = 474.6` completion tokens (max `641`)
- **Single-GPU Sequential Throughput:** **`1,722` incidents/day** (`86,400 / 50.17s`)
- **Gap to 30,000/day (No Offload, Sequential):** Requires **`1,505,100` GPU-seconds/day = `17.42` concurrent GPUs at 100% duty** (`5.8%` of 30k served by 1 sequential GPU).
- **Duplicate Signature Observations:** `unique_raw_logs_sha256 = 97/100` (`3.0%` exact hash reuse in balanced 100-incident sample; real high-volume FortiSIEM bursts exhibit much higher repetition).
- **Deterministic Pre-Filter Opportunity (`AIS 4.2` Phase D Analysis):** `20/100` (`20.0%`) of Cycle 5a rules/archetypes (`PHL_INFO` informational lag, deterministic rule/org-context gates, log-stoppage triggers) are structurally eligible for deterministic-first triage/caching when context is verified.
- **Server 1 & Server 2 Telemetry (Cycle 5a):** Server 1 RAM `65.0%` -> **`98.3%`**; Server 2 GPU util avg **`99.3%`**, VRAM `13.31 GiB`.

---

## 2. Scaling Architecture Recommendations (Future Production Phase — Not Implemented in Accuracy Phase AIS 4.2)

1. **Deterministic-First Pre-Screening & Safe Deduplication Cache:** Cache deterministic `VerifiedIntelligencePackage` + validated org-context lookups keyed by `(tenant_id, rule_id, raw_logs_sha256, org_context_snapshot_sha256)` so burst duplicates do not trigger redundant `50s` LLM inference.
2. **Selective / Tiered LLM Invocation:** Invoke `Qwen/Qwen3-14B-AWQ` only after deterministic sufficiency checks confirm required telemetry exists and verified org context did not already deterministically settle benign/insufficient status (preserving full evidence auditability).
3. **vLLM Continuous Batching & Bounded Concurrency (`Server 2`):** Measure safe `max_num_seqs` / KV-cache concurrency (`4–8` concurrent requests on T4/L40S/A10G) combined with asynchronous Redis/Celery worker queues (`Queue + Backpressure`).
4. **Server 1 Memory Mitigation:** Separate synchronous FastAPI UI/RBAC plane (`2–4 GiB`) from heavy benchmark/worker memory footprints (`32+ GiB` host or dedicated worker node) before enabling continuous 30k/day ingestion.
5. **Accuracy-First Invariant:** Latency optimizations must NEVER truncate raw logs, drop claim validation, or auto-close incidents.
