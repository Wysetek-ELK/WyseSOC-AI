# Server 1 & Server 2 Runtime Readiness

- **Generated (UTC):** 2026-11-29T09:08:19Z
- **Phase:** AIS 3.3a (Interim Checkpoint)

Live probe of `http://172.26.41.240/api/health` returned `200 OK`: `status=healthy`, PostgreSQL connected (`latency_ms=1.48`), Redis reachable, `Qwen/Qwen3-14B-AWQ` `ONLINE`, circuit breaker `CLOSED`, `gpu_telemetry_verified=false`. UI routes (`/`, `/login`, `/agent-intelligence-studio`, `/human-review-queue`, `/rules`) returned `200 OK`; protected APIs returned `401`. Server 2 was not modified or restarted.
