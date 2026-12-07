# AIS 4.1 Cycle 4d — Server 1 Runtime & Memory Stability Report

> **Constraints Observed:** Server 2 (`Qwen/Qwen3-14B-AWQ`, `max_model_len=8192`, sequential `concurrency=1`) was never stopped, restarted, reconfigured, or modified. All runtime remediations targeted **Server 1** (`verdictum-app-01`, `15.36 GB` RAM + `7.87 GB` swap).

---

## 1. Cycle 4c Baseline Memory Issue (`98.5%` / `15.13 GB`)

During Cycle 4c's long sequential DEV20 run, Server 1 OS memory climbed to `98.5%` (`15.13 / 15.36 GB`), resulting in transient HTTP `500` / connection-reset failures before worker memory freed back to `64.7%`.

Root causes identified in Server 1 Python services:
1. **Unbounded Ephemeral `httpx.AsyncClient` Allocation:** [ais27_benchmark_runner.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/ais27_benchmark_runner.py) and [tokenizer_service.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/tokenizer_service.py) created and tore down new `httpx.AsyncClient` SSL/connection pools per inference / `/tokenize` request.
2. **Single-Session ORM Retention Across Loops:** [ais32_benchmark_service.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/ais32_benchmark_service.py) kept heavy `Incident` + `IncidentEvent` ORM graphs resident in SQLAlchemy's `identity_map` across multi-incident loops.
3. **Unpruned Completed Background Task References:** [ais32_intelligence.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/ais32_intelligence.py) retained completed `asyncio.Task` objects indefinitely in `_ACTIVE_RUN_TASKS`.

---

## 2. Remediations Implemented & Verified

1. **Loop-Scoped Bounded Connection Pools (`ais27_benchmark_runner.py`, `tokenizer_service.py`):**
   - Implemented `WeakKeyDictionary[AbstractEventLoop, httpx.AsyncClient]` pools capped at `max_connections=4, max_keepalive_connections=2`.
   - Verified via `test_runtime_stability_pooled_clients_and_task_pruning` in [test_ais_4_1_cycle4d.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/tests/test_ais_4_1_cycle4d.py).
2. **Per-Incident ORM Lifecycle & Garbage Collection (`ais32_benchmark_service.py`):**
   - Refactored `_execute_mode_run_locked` to query lightweight `(fortisiem_incident_id, incident_db_id, rule_id, customer)` tuples upfront, load one `Incident` (`selectinload(events, rule)`) per iteration, commit immediately, and invoke `db.expunge_all()` + `del` + `gc.collect()` per incident.
   - Verified `len(db.identity_map) == 0` after execution in `test_ais32_per_incident_session_expunge_lifecycle`.
   - Local `tracemalloc` measurement of `UniversalPromptEngine.compose_prompt` on a 100-event incident confirmed `5.62 MB` current / `7.83 MB` peak traced Python heap.
3. **Background Task Registry Pruning (`ais32_intelligence.py`):**
   - Added `_prune_completed_run_tasks(max_completed=16)` to evict finished task frames cleanly.

---

## 3. Observed Server 1 Telemetry Across Live Cycle 4d Benchmarks

| Execution Phase | Incidents Completed | Initial S1 RAM | Peak S1 RAM | Post/Final S1 RAM | HTTP / Worker Failures | Notes |
|---|---:|---:|---:|---:|---:|---|
| **Stage A Pilot (`AIS41-C4D-PILOT`)** | `10/10` | — | **`80.4%` (`12.34 GB`)** | — | **`0`** | Clean single pass |
| **Stage B Iter2 (`AIS41-C4D-DEV20`)** | `20/20` | — | **`98.2%` (`15.08 GB`)** *(prior run peak)* | — | **`0` in seq resume** | Completed `13/13` seq tail reliably |
| **Stage B Final (`5ce6845bc`, all 20)** | **`20/20`** | `44.9%` (`6.90 GB`) | **`98.7%` (`15.16 GB`)** (`12058`) | **`70.9%` (`10.90 GB`)** | **`0` failures, `0` restarts** | Transient spike on multi-worker RSS (`uvicorn --workers 4`) released back `-4.26 GB` (`98.7% -> 70.9%`) on final incident |

### Honest Operational Finding
- Application-level session leakage and `httpx` client churn are resolved (`0` failed requests, `0` worker crashes in the `20/20` final Stage B pass, RSS drops cleanly e.g. `94.2% -> 71.9%`, `98.7% -> 70.9%`).
- However, Server 1 hosts 4 concurrent `uvicorn` workers alongside PostgreSQL, Redis, Next.js SSR, and Prometheus within `15.36 GB` RAM (`+ 7.87 GB` swap); when multiple workers handle heavy incidents before reclaiming OS arenas (e.g., an intermediate unretried run on `899895fe` hit one transient `502 Bad Gateway` at `98.3%`), OS memory utilization still peaks near `98–99%`. Tuning `--workers` / `MALLOC_TRIM_THRESHOLD_` or systemd `MemoryHigh` remains an infrastructure ops recommendation without altering intelligence behavior.
