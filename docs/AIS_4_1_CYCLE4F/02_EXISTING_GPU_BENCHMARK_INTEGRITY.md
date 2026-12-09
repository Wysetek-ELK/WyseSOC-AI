# 02 — Existing & Final Live GPU Benchmark Integrity Verification

## Immutable Execution Runs Audited
| Run Role | Run Key | Incidents | Model | Prompt Version | Execution Window (UTC) | Provenance | Retries / Overflows |
|---|---|---|---|---|---|---|---|
| Cycle 4e Baseline (`C4D`) | `AIS41-C4E-BASELINE-20261208T123710Z` | `20/20` | `Qwen/Qwen3-14B-AWQ` | `AIS41_C4D_SUFFICIENCY_v4.1-c4d-sufficiency` | `2026-12-08T12:38:15.836321` .. `2026-12-08T12:55:37.888839` | `LIVE_SERVER2_VLLM` | `0` / `0` |
| Cycle 4e Optimized (`C4E`) | `AIS41-C4E-OPTIMIZED-20261208T130551Z` | `20/20` | `Qwen/Qwen3-14B-AWQ` | `AIS41_C4E_TRUSTWORTHY_v4.1-c4e-trustworthy` | `2026-12-08T13:06:56.089790` .. `2026-12-08T13:24:43.057742` | `LIVE_SERVER2_VLLM` | `0` / `0` |
| Cycle 4f Final (`C4F`) | `AIS41-C4F-FINAL-20261208T154527Z` | `20/20` | `Qwen/Qwen3-14B-AWQ` | `AIS41_C4F_TRUSTWORTHY_v4.1-c4f-trustworthy` | `2026-12-08T15:46:01.090998` .. `2026-12-08T16:03:05.880259` | `LIVE_SERVER2_VLLM` | `0` / `0` |

## Integrity & Non-Leakage Checks
- **20/20 Cohort Coverage:** Every run contains exactly 20 canonical `MODE_B` records covering all 20 frozen `AIS_4_1_DEV20` incidents.
- **Temporal Pre-Adjudication Independence (Baseline & C4E):** `AIS41-C4E-BASELINE-*` (`12:38Z–12:55Z`) and `AIS41-C4E-OPTIMIZED-*` (`13:06Z–13:24Z`) executed strictly BEFORE `analyst_c` issued all 10 third-reviewer adjudications (`14:44Z–15:13Z`).
- **Zero Ground Truth Leakage:** `AIS32BenchmarkService.execute_mode_run()` and `UniversalPromptEngine.compose_prompt()` read only sanitized telemetry, authoritative XML rule definitions, resolved `Group@` dependencies (`20/20` resolved, `0` unresolved), and `27/27` approved `ASSET_INVENTORY` / `INTERNAL_IP_RANGE` org-context records (`0` pending).
- **Comparability:** Baseline (`C4D`), Optimized (`C4E`), and Final Candidate (`C4F`) ran against identical Server 2 `Qwen/Qwen3-14B-AWQ` weights, `8192/768` token budgets, frozen raw evidence hashes, identical resolved dependencies, and `concurrency=1`. Re-evaluating saved Baseline/C4E runs against newly certified 20/20 GT-3 required zero duplicate baseline GPU runs; only 1 bounded `C4F` verification pass (`20` sequential inferences) was executed after fixing Cycle 4f defects.
- **Cycle 4e 3x Repeatability Preserved:** `AIS41-C4E-REPEAT-R1..R3-20261208T132708Z` (`6` representative incidents x `3` passes = `18/18` identical verdicts and confidences).
