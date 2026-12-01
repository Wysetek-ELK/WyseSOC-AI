# 10 — Live GPU Runtime and Provenance

- **Status:** `PASS` (`Qwen/Qwen3-14B-AWQ` `ONLINE`, Server 2 untouched)
- **Endpoint (`GET /api/llm/config` & `/api/system/servers/live`):** `http://13.204.214.64:8000/v1` (`verdictum-cortex-01`, `OPENAI_COMPATIBLE`, `LIVE_PROVIDER`).
- **Model & Budget:** `Qwen/Qwen3-14B-AWQ`, `verified_max_model_len=8192`, `target_input_budget=7424`, `max_tokens=768`, `health_check_latency_ms=7.7`, `circuit_breaker_state=CLOSED`.
