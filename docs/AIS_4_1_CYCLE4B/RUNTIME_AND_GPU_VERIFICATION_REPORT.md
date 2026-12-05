# Runtime and GPU Inference Verification Report

- **Verified At (UTC):** 2026-12-04T16:06:34.146344 / Final Health: 2026-12-04T18:47:18Z

## 1. Server 1 — Verdictum AI Application Node

- **URL:** `http://172.26.41.240` (`verdictum-core-01`)
- **Deployed Git Branch / Verified SHA:** `feat/vim-1.0-infrastructure-monitoring` / **`42ec4c6a8d76caed52d50c88275b0971fe658752`** (deployed cleanly after Stage D via UPLA `upla-20261204-172033-bf8b2e`)
- **Backend Health:** `healthy` (PostgreSQL `latency_ms=0.94ms`, Redis reachable `live_triage_queue_depth=0`, CPU `8.0%`, RAM `23.7%`)
- **Authoritative Dependencies Active:** `20/20` DEV20 dependencies resolved (`0` unresolved, `26` DB dependency rows), FSD 1.0/1.1 artifacts intact.
- **FortiSIEM Supervisor (`172.26.26.31`):** Reachable (`fortisiem_supervisor_available: True`).

## 2. Server 2 — GPU Inference Node (Strictly Unmodified)

- **Endpoint:** `http://13.204.214.64:8000/v1` (`verdictum-cortex-01`)
- **Model Identifier:** **`Qwen/Qwen3-14B-AWQ`** (confirmed via `/v1/models`: `Qwen/Qwen3-14B-AWQ`)
- **Inference Engine / Context Limit:** `vLLM 0.33.0`, `max_model_len = 8192`, `configured_max_tokens = 768`
- **Probe / Health:** `/health` HTTP `200`, `/models` HTTP `200`, `probe_latency_ms = 18.54ms`, `circuit_breaker_state = CLOSED`, `active_concurrent_slots = 0 / 4`.
- **Sequential Concurrency Lock:** Enforced (`sequential_gpu_lock_enforced: true`, `0` concurrent benchmark overlaps).
- **Live Smoke Test (`POST /api/ground-truth/ais27/smoke-test`):** `ok=True`, HTTP `200`, latency `8954.84ms`, `prompt_tokens=47`, `completion_tokens=14`, `finish_reason=stop`.
- **Server 2 Infrastructure Mutation:** **NONE** — Server 2 was never stopped, restarted, resized, or modified.

## 3. Tokenizer Alignment (`/tokenize` vs Local Heuristic Estimate)

| Test Case | Remote vLLM Tokens | Local Estimate | Drift (Tokens) | Mode |
|---|---:|---:|---:|---|
| `small` | 37 | 91 | -54 | `messages_chat_template` |
| `medium` | 1630 | 1850 | -220 | `messages_chat_template` |
| `mode_a_neutral` | 1690 | 2050 | -360 | `messages_chat_template` |
| `mode_b_policy` | 1914 | 1784 | 130 | `messages_chat_template` |
| `escaped_windows_paths` | 302 | 418 | -116 | `messages_chat_template` |
| `near_limit` | 6410 | 6370 | 40 | `messages_chat_template` |
