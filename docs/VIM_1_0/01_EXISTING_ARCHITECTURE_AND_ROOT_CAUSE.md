# VIM 1.0 — Phase A: Existing Agent Mission Control Audit & Root Cause Analysis

- **Audit Date:** 2026-12-03
- **Baseline Git Branch / Commit:** `feature/phase3-compact-ui` @ `b33bc88482cdbf99a24f58cdf7dc2777508ca6e7` (working branch: `feat/vim-1.0-infrastructure-monitoring`)
- **Live Server 1 Verified Health (`GET http://172.26.41.240/api/health`):** `status="healthy"`, `environment="production"`, `database.connected=true` (`postgresql`, `2.58 ms`), `redis_celery.reachable=true`, `local_llm.reachable=true` (`Qwen/Qwen3-14B-AWQ`, `endpoint_provenance="LIVE_PROVIDER"`, `gpu_telemetry_verified=false`, `circuit_breaker_state="CLOSED"`, `active_concurrent_slots=1`), `system.cpu_percent=5.2`, `system.memory_percent=80.4` (`12.36 / 15.36 GB`), `system.disk_percent=9.6`.

---

## 1. Root Cause of Missing GPU & Server 2 Host Telemetry

1. **No local NVML bug on Server 1**: `InferenceHealthMonitor._sample_server_2()` (`backend/app/services/system_monitor_service.py`) does **not** attempt local NVML calls on Server 1.
2. **Missing Hardware Exporter + Unconfigured Telemetry Source**:
   - `_sample_server_2()` queries vLLM's `GET /metrics` (`http://13.204.214.64:8000/metrics`) and searches for `DCGM_FI_DEV_*` or `nvidia_smi_*` Prometheus gauge names. vLLM only emits inference-engine metrics (`vllm:gpu_cache_usage_perc` / `vllm:kv_cache_usage_perc`, `vllm:num_requests_running`, `vllm:num_requests_waiting`, throughput/latency metrics) and does **not** expose physical NVIDIA GPU utilization, physical VRAM used/total/free, GPU temperature, or power draw.
   - `settings.LOCAL_LLM_GPU_TELEMETRY_URL` (`backend/app/config.py`) is empty (`""`) by default, and no NVIDIA GPU collector or Prometheus server is deployed yet.
   - As a result, `gpu_percent`, `gpu_memory_percent`, `gpu_memory_used_gb`, `gpu_memory_total_gb`, and `gpu_temp_c` remain `None`, causing the UI (`ServerInfrastructureMonitor.tsx`) to render:
     - **GPU Compute Load:** `Unavailable`
     - **Physical GPU VRAM:** `Unavailable (No NVML/DCGM)`
     - **Temp:** `Unavailable`
     - **vLLM KV Cache Occupancy / Queue / Ping:** Available (from vLLM `/metrics` and `/v1/models`)
     - **Badge Defect:** Renders `● GPU LIVE` whenever `s2.status === "ONLINE"`, even though `hardware_telemetry_available === false`.
3. **Missing Server 2 OS Metrics & Central Time-Series Store**:
   - Server 2 Node Exporter (`:9100`) is running on `13.204.214.64`, but Server 1 does not yet have a central Prometheus server scraping Server 1 and Server 2 over an encrypted transport, so Server 2 `cpu_percent`, `memory_percent`, and `disk_percent` are `None`.
   - Historical charts (`GET /api/system/servers/history`) read `SystemServerSample` SQLite/PostgreSQL rows throttled at 45s only during UI polling and fall back to `_generate_fallback_history_points()` / `_seed_historical_baseline()` which synthesize random Server 1 CPU/RAM values (`random.uniform(...)`) when the table is sparse. Furthermore, `ServerInfrastructureMonitor.tsx` lines 184–186 fall back to `pt.gpu_percent ?? pt.cpu_percent` and `pt.latency_ms || 20.0`, which masks unavailable GPU/latency history.

---

## 2. Existing System Inventory

- **Frontend Routes & Pages:**
  - `/` (`frontend/src/app/page.tsx`) and `/agent-mission-control` (`frontend/src/app/agent-mission-control/page.tsx`) render `AgentMissionControlPage`, mounting `<ServerInfrastructureMonitor />` when `user?.role === "Administrator"`.
  - `/inference-control` (`frontend/src/app/inference-control/page.tsx`) is wrapped in `<AdminRouteGuard>` and also mounts `<ServerInfrastructureMonitor />`.
- **Frontend UI & Chart Component:** `frontend/src/components/system/ServerInfrastructureMonitor.tsx` (custom SVG area chart, `1H`/`6H`/`24H`/`7D` window buttons, `CPU / GPU Load`, `RAM / VRAM`, `Inference Latency` tabs, 15s `setInterval` polling).
- **Frontend API Client:** `frontend/src/lib/api.ts` (`api.getServersLive()`, `api.getServersHistory(window)`, `api.getLlmStatus()`, `ServersLiveResponse`, `ServersHistoryResponse`).
- **Backend API & Services:**
  - `backend/app/api/system_monitor.py`: `GET /api/system/servers/live`, `GET /api/system/servers/history` (`Depends(get_current_user)`), `GET /api/system/servers/architecture-docs` (`Depends(require_admin)`).
  - `backend/app/services/system_monitor_service.py` (`InferenceHealthMonitor`, alias `SystemMonitorService`) & `backend/app/services/inference_health_monitor.py`.
  - `backend/app/api/health.py`: `GET /health`, `GET /api/health` (DB pool/latency, Redis/Celery, `local_llm` + circuit breaker, `psutil` host metrics), `GET /metrics` (app Prometheus text & JSON).
  - `backend/app/api/dashboard.py`: `GET /api/dashboard/llm-status` (used by `Sidebar.tsx` every 15s).
  - `backend/app/services/provenance.py`: `classify_endpoint_status()`, `is_mock_http_endpoint()` (protects test/HTTP_MOCK provenance integrity).
  - `backend/app/services/cache_service.py`: `CacheService` (Redis JSON cache with `ais40:cache:*` namespaces, graceful fail-open when Redis is off).
  - `backend/app/models/system_metric.py`: `SystemServerSample` (DB snapshot table).
- **Deployment & Reverse Proxy:**
  - Server 1 (`/opt/wysesoc-ai`): `nginx` (`deployment/nginx/ai-verdict.conf`), `ai-verdict-frontend.service` (`:3000`), `ai-verdict-backend.service` (`:8000`, 4 workers), `ai-verdict-worker.service`, `ai-verdict-scheduler.service`, `postgresql`, `redis-server`.
  - Server 2 (`verdict-llm`, `13.204.214.64`): `vllm-server.service` (`:8000`), `prometheus-node-exporter.service` (`1.10.2-1`, `:9100`, user `prometheus`).
  - Existing Prometheus server on Server 1: **None** (no Prometheus unit or config in `deployment/`).
  - Existing Node Exporter on Server 1: **Not yet installed/configured** in `deployment/`.

---

## 3. Existing-Component Reconciliation Matrix

| Component | Exact Path | Current Behavior | Root Cause | Decision | Reason |
|---|---|---|---|---|---|
| Mission Control Page | `frontend/src/app/page.tsx`, `frontend/src/app/agent-mission-control/page.tsx` | Renders SOC KPIs and `<ServerInfrastructureMonitor />` for admins | Existing operational entry point | **Reuse** | Preserve route, navigation, RBAC, and existing SOC cards |
| Inference Control Page | `frontend/src/app/inference-control/page.tsx` | Wraps `<ServerInfrastructureMonitor />` in `AdminRouteGuard` | Shares same monitoring component | **Reuse** | Automatically gains enhanced telemetry with zero duplication |
| Infra Monitor UI | `frontend/src/components/system/ServerInfrastructureMonitor.tsx` | 15s polling; shows S1 CPU/RAM/Disk; S2 GPU/VRAM/Temp `Unavailable`; `GPU LIVE` badge ignores HW telemetry; chart falls back to `cpu_percent`/`20ms` | No Prometheus/HW source; misleading badge; naive chart fallback | **Extend** | Upgrade to 5s smart polling, real GPU/host/health metrics, honest freshness badges, and gap-aware multi-metric historical charts |
| Frontend API Client | `frontend/src/lib/api.ts` | Calls `/api/system/servers/live` and `/api/system/servers/history` | Typed interfaces lack GPU power/UUID/network/Prometheus metadata | **Extend** | Add optional typed fields & `AbortSignal` support while keeping backward compatibility |
| Monitoring Router | `backend/app/api/system_monitor.py` | Exposes `/api/system/servers/live` and `/api/system/servers/history` | No Prometheus health/source diagnostics or metric catalog params | **Extend** | Keep existing endpoints, add optional `metric`/`resolution` support and safe error handling |
| Monitoring Service | `backend/app/services/system_monitor_service.py` | Samples S1 via `psutil`, probes S2 `/v1/models`+`/metrics`; seeds random baseline in DB | No Prometheus client; no Node Exporter / GPU textfile consumption; random baseline seeding | **Extend** | Integrate Prometheus live & range queries, enforce freshness rules, remove synthetic baseline fabrication, keep `InferenceHealthMonitor` & `SystemMonitorService` APIs intact |
| Provenance Classifier | `backend/app/services/provenance.py` | Classifies `LIVE_PROVIDER` vs `HTTP_MOCK` and `gpu_telemetry_verified` | Works as designed (`test_phase9_1_hardening.py`) | **Reuse** | Preserve strict `HTTP_MOCK` isolation and `gpu_telemetry_verified` contract |
| Health & App Metrics | `backend/app/api/health.py` | Provides `/api/health` and `/metrics` (incidents, DB latency, queue, CB trips) | Does not get scraped by central Prometheus yet | **Reuse / Extend** | Keep existing endpoints intact; configure Prometheus scrape target (`127.0.0.1:8000/metrics`) and surface health summary cleanly |
| Redis Cache Service | `backend/app/services/cache_service.py` | Namespaced Redis JSON cache with fail-open | Not yet wired into monitoring queries | **Reuse** | Use for optional cross-worker caching alongside bounded in-process coalescing cache |
| DB Snapshot Table | `backend/app/models/system_metric.py` | Stores 45s `SystemServerSample` snapshots | Should not duplicate high-freq Prometheus series | **Preserve** | Keep existing historical records intact without deleting them; use Prometheus as authoritative infra history |
| Server 2 Provisioning | `deployment/scripts/install_llm_server.sh` | Sets up `vllm-server.service` | No GPU textfile collector or Node Exporter TLS | **Reuse (Untouched) + Add New Monitoring Scripts** | Must not restart or alter `vllm-server.service`; add separate `deployment/monitoring/` scripts |

---

## 4. Live Deployed Page Audit (`http://172.26.41.240`, Captured Before Implementation)

- **Screenshot:** `docs/VIM_1_0/evidence/before_agent_mission_control.png`
- **Browser Console:** `0` errors, `0` warnings.
- **Deployed `/api/system/servers/live` (`200 OK`, `49.74 ms`):**
  - `server_1` (`verdictum-core-01`): `ONLINE`, CPU `5.1%`–`13.7%`, RAM `78.6%` (`12.07 / 15.36 GB`), Disk `9.6%` (`6.69 / 69.94 GB`), Uptime `27d 21h 55m`, Load Avg `[0.43, 0.47, 0.61]`.
  - `server_2` (`verdictum-cortex-01`): `ONLINE` (UI displays `GPU LIVE`), model `Qwen/Qwen3-14B-AWQ`, KV Cache `31.3%`–`33.6%`, Health Ping `9.3`–`9.8 ms` (`1` running, `0` waiting), `gpu_percent: null`, `gpu_memory_percent: null`, `gpu_temp_c: null`, `cpu_percent: null`, `memory_percent: null`, `disk_percent: null`, `hardware_telemetry_available: false`, `gpu_telemetry_verified: false`, `telemetry_source: "vllm_prometheus"`.
- **Deployed `/api/system/servers/history?window=24h` (`200 OK`, `72.57 ms`):**
  - `server_1_series`: `436` persisted `SystemServerSample` rows (`2026-12-02T04:36:44Z` .. `2026-12-03T04:03:53Z`).
  - `server_2_series`: `436` persisted rows where `cpu_percent: 0`, `memory_percent: 0`, `memory_used_gb: 0`, `memory_total_gb: 0` (zero-coerced because `SystemServerSample` columns had `nullable=False, default=0.0`), `gpu_percent: null`, `gpu_memory_percent: null`, `gpu_temp_c: null`, and `stats.server_2.gpu` / `stats.server_2.gpu_vram` returned `{avg: 0, max: 0, min: 0}` instead of unavailable/`null`.
