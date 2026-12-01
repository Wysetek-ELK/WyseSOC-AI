# 11 — Live Development Regression (Phase K)

- **Development Cohort:** `AIS_3_2_DEVELOPMENT` (6 incidents)
- **Prior Live Reference Run:** `AIS36-DEV-20261201073348Z` on Server 2 (`Qwen/Qwen3-14B-AWQ`)
  - Mode A: 6/6 completed, 6/6 1st-attempt valid JSON, 0 truncations, 26,155 prompt / 3,106 completion tokens, mean latency 82,335 ms.
  - Mode B: 6/6 completed, 6/6 1st-attempt valid JSON, 0 truncations, 30,520 prompt / 2,695 completion tokens, mean latency 92,325 ms, 1 validator schema rejection (`inc 106` raw `TRUE_POSITIVE`).
  - Mode C: 0 extra GPU calls; 0 governed binary verdicts issued (`4 HOLD -> NOT_ISSUED` for `UNSUPPORTED_RULE_SEMANTICS`; `2 ANALYST_REVIEW` via `1 ACCEPT` + `1 REPLACE` for dependency-blocked web rules); 0 unsupported material claims; human-certified accuracy `UNDEFINED` (`0` GT-3 labels).
- **AIS 3.6a Live GPU Rerun Decision:** **NOT_REPEATED (`NOT_EXECUTED` intentionally)** because real authoritative FortiSIEM dependencies remain `0/8` unresolved on Server 1. Repeating the live GPU run would consume Server 2 GPU resources only to reproduce the identical dependency-blocked abstention outcome.
- **Offline Deterministic & Governance Regression:** Executed and passed (`132/132` backend tests), confirming corrected engine behavior while preserving fail-closed abstention on unresolved real dependencies.
