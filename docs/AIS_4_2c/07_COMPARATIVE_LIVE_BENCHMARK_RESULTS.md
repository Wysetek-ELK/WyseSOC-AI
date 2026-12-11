# AIS 4.2c — Comparative Live Intelligence Benchmark Results

## Current Benchmark Execution Status
- **Mode A (`AIS42B-CANDIDATE` baseline, Server 1 SHA `f7620078dc9902c13f973044ffd953ddd4c00790`, `Qwen/Qwen3-14B-AWQ`):** Preserved in `docs/AIS_4_2b/`.
  - **H100 Validated:** Selective accuracy `82.93%` (`34/41`), Binary coverage `43.62%` (`41/94`), Correct verdict yield `36.17%`, TP recall `31.03%` (`9/29`), FP recall `38.46%` (`25/65`), Incorrect definitive `7` (`3 FP`, `4 FN`), Inconclusive definitive `0%`, OOF ECE `5.5%`.
  - **DEV20 Validated (R2):** Selective accuracy `100.0%` (`13/13`), Binary coverage `65.0%` (`13/20`), TP recall `100.0%`, FP recall `61.11%`, Incorrect definitive `0`.
- **Mode B (`AIS42C-EQUIV`) & Mode C (`AIS42C-CANDIDATE`) Live GPU Benchmarks:**
  - **Status:** `NOT_YET_EXECUTED_AWAITING_GATE1_GATE2_DEPLOYMENT`.
  - Live execution on Server 1 (`172.26.41.240`) + Server 2 (`Qwen/Qwen3-14B-AWQ`) is blocked under UPLA `FULL_WORKFLOW` pending Gate 1 (`GitHub Sync`) and Gate 2 (`Server 1 Remote Deployment`) explicit human approvals.
  - Note: Local SQLite only holds `23` `AIS 2.6e` incidents; full H100/DEV20 cohorts and live Server 2 GPU reside on Server 1/2. No cached or simulated LLM outputs are reported as live benchmarks.
