# AIS 4.2c — Comparative Live Intelligence Benchmark Results

## Current Benchmark Execution Status
- **Mode A (`AIS42B-CANDIDATE` baseline, Server 1 prior SHA `f7620078dc9902c13f973044ffd953ddd4c00790`, `Qwen/Qwen3-14B-AWQ`):** Preserved in `docs/AIS_4_2b/`.
  - **H100 Validated:** Selective accuracy `82.93%` (`34/41`), Binary coverage `43.62%` (`41/94`), Correct verdict yield `36.17%`, TP recall `31.03%` (`9/29`), FP recall `38.46%` (`25/65`), Incorrect definitive `7` (`3 FP`, `4 FN`), Inconclusive definitive `0%`, OOF ECE `5.5%`.
  - **DEV20 Validated (R2):** Selective accuracy `100.0%` (`13/13`), Binary coverage `65.0%` (`13/20`), TP recall `100.0%`, FP recall `61.11%`, Incorrect definitive `0`.
- **Mode B (`AIS42C-EQUIV`) & Mode C (`AIS42C-CANDIDATE`) Live GPU Benchmarks:**
  - **Status:** `NOT_YET_EXECUTED_PENDING_ADMIN_BENCHMARK_TRIGGER_AND_HUMAN_AUTHORIZATIONS`.
  - Server 1 (`172.26.41.240`) was deployed to SHA `c140d5d3b04426eb108f4023c54cfa83c502af34` with Alembic `025` migrated (`postgresql` healthy, `Qwen/Qwen3-14B-AWQ` `ONLINE`, Server 1 RAM `30.9%`), and a local `MODE_C` `/api/ais32/runs/execute` router fix is staged. Live sequential GPU Mode B & Mode C comparative runs require pushing/deploying the `MODE_C` router update and triggering authenticated `require_admin` runs against DEV20 & H100 alongside human organizational/dependency approvals.
  - Note: Local SQLite only holds `23` `AIS 2.6e` incidents; full H100/DEV20 cohorts and live Server 2 GPU reside on Server 1/2. No cached or simulated LLM outputs are reported as live benchmarks.
