# 18 — Live GPU Provenance & Telemetry Report

- **Provider:** `verdictum-cortex-01` (`http://13.204.214.64:8000/v1`), model `Qwen/Qwen3-14B-AWQ`, `40/40` unique `chatcmpl-*` request IDs, `gpu_provenance=LIVE_SERVER2_VLLM`.
- **Latency:** Mode A mean `67566.01 ms`; Mode B mean `88604.85 ms`.
- vLLM Prometheus metrics active; physical NVML/DCGM telemetry remains `gpu_telemetry_verified=false` (`VAI-5`). Server 2 remained untouched throughout.
