# VIM 1.0 — Final Dual-Server Monitoring Architecture

## 1. Intelligence Architecture Boundary

VIM 1.0 is strictly an observational infrastructure monitoring phase. It makes **zero** modifications to LLM prompts, verdict semantics, incident classification, ground truth tables, evaluation cohorts, FortiSIEM rule evaluation, `vllm-server.service`, or `Qwen/Qwen3-14B-AWQ` runtime parameters.

## 2. Dual-Server Monitoring Topology

```text
SERVER 2 — VERDICTUM CORTEX (verdictum-cortex-01, 13.204.214.64)
|-- NVIDIA Tesla T4 (GPU-20a1f202-18bc-090c-db6a-1c13a9bbc7e7)
|     +-- /usr/bin/nvidia-smi (read-only CSV query, 3s timeout)
|           +-- verdictum-gpu-collector.timer (5s) -> verdictum_gpu_collector.py
|                 +-- Atomic os.replace -> /var/lib/prometheus/node-exporter/verdictum_gpu.prom
|                       +-- prometheus-node-exporter :9100 (mTLS RequireAndVerifyClientCert)
|-- Host CPU / MemAvailable / Disk / Network
|     +-- prometheus-node-exporter :9100 (mTLS, UFW restricted to 45.64.199.13)
+-- vllm-server.service :8000 (UNTOUCHED, never restarted)
      +-- nginx read-only mTLS proxy :9101 (/metrics, /health only, UFW restricted to 45.64.199.13)

            TLS 1.2/1.3 + Mutual TLS (CA + Client Cert Verification)
                                      |
                                      v

SERVER 1 — VERDICTUM AI (verdictum-app-01, 172.26.41.240)
|-- Local Node Exporter (127.0.0.1:9100, localhost-only)
|-- Backend /metrics & /api/health (127.0.0.1:8000)
|-- PostgreSQL & Redis Health (read-only SELECT 1 / PING)
|-- Central Prometheus (127.0.0.1:9090, 30d / 10GB TSDB retention)
|     +-- Jobs: verdictum_app_node (15s), verdictum_app_backend (15s),
|               verdictum_cortex_node (5s mTLS), verdictum_cortex_vllm (5s mTLS)
+-- FastAPI Monitoring Service (PrometheusClient + InferenceHealthMonitor)
      +-- Authenticated API (/api/system/servers/live, /history, /sources)
            +-- Agent Mission Control & Inference Control UI (5s polling)
```

## 3. Component & Metric Specifications

- **Server Identities:** `verdictum-app-01` (`server-1`, `172.26.41.240`) and `verdictum-cortex-01` (`server-2`, `13.204.214.64`).
- **Native GPU Metrics (`verdictum_gpu_*`):** `verdictum_gpu_info`, `verdictum_gpu_utilization_ratio` (`0..1`), `verdictum_gpu_memory_used_bytes`, `verdictum_gpu_memory_total_bytes`, `verdictum_gpu_memory_free_bytes`, `verdictum_gpu_temperature_celsius`, `verdictum_gpu_power_watts`, `verdictum_gpu_power_limit_watts`, `verdictum_gpu_collection_success`, `verdictum_gpu_last_success_timestamp_seconds`, `verdictum_gpu_collection_duration_seconds`, plus optional supported clocks, memory-controller utilization, volatile ECC counters, pstate, and throttle indicators.
- **Physical VRAM vs. vLLM KV Cache Separation:** Physical VRAM (`verdictum_gpu_memory_used_bytes / verdictum_gpu_memory_total_bytes`) is strictly separated from vLLM KV cache (`vllm:kv_cache_usage_perc` / `vllm:gpu_cache_usage_perc`) in collector, backend, API, and UI.
- **Backend Flow (`prometheus_client.py`, `system_monitor_service.py`):**
  1. `PrometheusClient` validates `PROMETHEUS_BASE_URL` against `PROMETHEUS_ALLOWED_HOSTS` (default `127.0.0.1,localhost,::1`) and blocks link-local/metadata/credentialed URLs (SSRF guard).
  2. `InferenceHealthMonitor.get_live_metrics()` coalesces concurrent callers via single-flight futures + bounded TTL cache (`4s` live, `15s` history) and queries Prometheus + vLLM (`/v1/models`, `/metrics`) concurrently.
  3. Freshness gate (`assess_freshness`): GPU telemetry is `LIVE` only when `up == 1`, `verdictum_gpu_collection_success == 1`, and `(now - last_success_timestamp) <= 15s`; otherwise classified as `STALE`, `ERROR`, `UNAVAILABLE`, or `OFFLINE`.
  4. Historical flow (`get_historical_metrics()`): Queries Prometheus `query_range` in UTC (`1h`->15s, `6h`->30s, `24h`->120s, `7d`->600s, capped at 1024 points) preserving gaps as `null` without zero-fill or synthetic baseline seeding.
- **Frontend Flow (`ServerInfrastructureMonitor.tsx`):** Polls `/api/system/servers/live` every `5s` (`AbortController`, in-flight guard, exponential backoff up to `30s`, pauses on `document.hidden`), displays `GPU LIVE` badge strictly when `gpu_freshness_status === "LIVE" && gpu_telemetry_verified === true`, and renders timestamps in the user's configured local timezone.
