# 03 — Live Sequential 100-Incident GPU Benchmark Results (`AIS_4_1_CYCLE5`)

- **Execution Status:** **`NOT_EXECUTED_BLOCKED_PENDING_MANUAL_ACTION`**
- **Reason:** Mandatory Phase A Gate #3 failed (`AIS_3_0_INDEPENDENT_HOLDOUT_100` has `53/100` `GT3_CERTIFIED` and `47/100` `GT2_SINGLE_REVIEW` pending 2nd blind human review). Per Cycle 5 rules and `AIS32BenchmarkService.execute_mode_run()`, live GPU benchmark execution was stopped prior to Phase C.
- **Live Server 2 Health Confirmed (Idle, Unmodified):** `Qwen/Qwen3-14B-AWQ` online on `verdictum-cortex-01` (`vLLM 0.33.0`, `Tesla T4`, `12.98/15.0 GiB` VRAM, `33.0°C`, `active_requests=0`, `waiting_requests=0`).
- **Pre-Flight Token Audit (`verify_remote_tokenize=true`):** `100/100` incidents verified against live Server 2 `/tokenize` (`max_wire_prompt_tokens=7413 <= 7424`, `overflow_count=0`).
- **Executed Incidents:** `0 / 100` (no synthetic or partial results generated).
