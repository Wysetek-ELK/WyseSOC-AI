# 17 — Empirical Accuracy & Three-Way Comparison (Mode A vs B vs C)

`AIS32BenchmarkService.evaluate_three_way_runs` and `GET /api/ais32/runs/{run_key}/three-way-evaluate` are implemented and verified against an isolated 2-incident synthetic cohort in automated tests (`0.0%` Mode A -> `100.0%` Mode C, `hold_count=1`, explicit `UNDEFINED` zero-denominator handling). Live GPU cohort execution on `AIS_2_6E_FROZEN_20` is `NOT_VERIFIED` from the workstation due to Server 2 IP restriction & pending Server 1 deployment.
