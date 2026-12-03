# AIS 4.1 Cycle 2 — Final Intelligence Benchmark Report

- **Outcome Classification**: `AIS_4_1_CYCLE2_COMPLETE — PARTIAL_INTELLIGENCE_IMPROVEMENT`
- **Run Key**: `AIS41-C2-DEV20-20261202T162618Z` (`AIS41-C2-CANDIDATE`)
- **Cohort**: `AIS_4_1_DEV20` (`membership_sha256=7a5c94407e9c647d2583e8ad5201186baf7f8f1ac16afd4bc07eec9ade8c2aa5`)
- **Live Runtime**: `http://172.26.41.240` @ commit `1e02578bfe885ea032c09815c67369e5e1ac8f35` + `verdictum-cortex-01` (`Qwen/Qwen3-14B-AWQ`, `max_model_len=8192`, unchanged)
- **Unit Regression Suite**: `56 passed in 47.62s` (`test_ais_4_1_cycle2_candidate.py` + AIS 3.2/3.4/3.6 suites)
- **Prior Cycle Checksums Verified**: Cycle 0 intact=`True`, Cycle 1 intact=`True`

## 1. Cycle 0 -> Cycle 1 -> Cycle 2 Benchmark Progression (`P1: N_BINARY=18`)

| Mode | Cycle 0 (`AIS41-C0`) | Cycle 1 (`AIS41-C1`) | Cycle 2 (`AIS41-C2`) |
|---|---|---|---|
| Mode A Raw | 6/7 (85.71%) / 6/18 (33.33%) (TP=0/3) | 6/8 (75.00%) / 6/18 (33.33%) (TP=0/3) | 6/7 (85.71%) / 6/18 (33.33%) (TP=0/3, cov=7/18) |
| Mode A Validated | 1/1 (100.00%) / 1/18 (5.56%) (TP=0/3) | 2/2 (100.00%) / 2/18 (11.11%) (TP=0/3) | 4/4 (100.00%) / 4/18 (22.22%) (TP=0/3, cov=4/18) |
| Mode B Raw | 1/6 (16.67%) / 1/18 (5.56%) (TP=1/3) | 4/5 (80.00%) / 4/18 (22.22%) (TP=0/3) | 8/8 (100.00%) / 8/18 (44.44%) (TP=1/3, cov=8/18) |
| Mode B Validated | 0/2 (0.00%) / 0/18 (0.00%) (TP=0/3) | 2/2 (100.00%) / 2/18 (11.11%) (TP=0/3) | 5/5 (100.00%) / 5/18 (27.78%) (TP=1/3, cov=5/18) |
| Mode C Operational | 0/0 (UNDEFINED) / 0/18 (0.00%) (TP=0/3) | 0/0 (UNDEFINED) / 0/18 (0.00%) (TP=0/3) | 0/0 (UNDEFINED) / 0/18 (0.00%) (TP=0/3, cov=0/18) |
| Behavioral Shadow | N/A | 2/2 (100.00%) / 2/18 (11.11%) | 5/5 (100.00%) / 5/18 (27.78%) (TP=1/3) |

## 2. Sensitivity Cohort `P2` (`N_BINARY=16`, Excluding `8531` & `12331`)

| Mode | Cycle 0 (`P2`) | Cycle 1 (`P2`) | Cycle 2 (`P2`) |
|---|---|---|---|
| Mode B Raw | 1/5 (20.00%) / 1/16 (6.25%) (TP=1/3) | 4/5 (80.00%) / 4/16 (25.00%) (TP=0/3) | 8/8 (100.00%) / 8/16 (50.00%) (TP=1/3, cov=8/16) |
| Mode B Validated | 0/1 (0.00%) / 0/16 (0.00%) (TP=0/3) | 2/2 (100.00%) / 2/16 (12.50%) (TP=0/3) | 5/5 (100.00%) / 5/16 (31.25%) (TP=1/3, cov=5/16) |
| Mode A Raw | 6/7 (85.71%) / 6/16 (37.50%) (TP=0/3) | 6/8 (75.00%) / 6/16 (37.50%) (TP=0/3) | 6/7 (85.71%) / 6/16 (37.50%) (TP=0/3, cov=7/16) |
| Mode A Validated | 1/1 (100.00%) / 1/16 (6.25%) (TP=0/3) | 2/2 (100.00%) / 2/16 (12.50%) (TP=0/3) | 4/4 (100.00%) / 4/16 (25.00%) (TP=0/3, cov=4/16) |

## 3. Infrastructure, Token Budget & Execution Integrity

- **Live LLM Requests Executed**: `40` (`20` Mode A + `20` Mode B), `0` failed inference requests, `0` context overflows (`max_ptok_mode_b=7424` <= `7424`).
- **Mode B Evidence & Token Stats**: `6978` original canonical records -> deterministic multi-event aggregation covering `734` raw events (`avg_prompt_tokens=6930.85`, `avg_grounding_ratio=0.9`, `schema_valid=20/20`).
- **Context & Dependency Readiness**: `0/20` DEV20 `Group@` dependencies resolved (`20` `UNRESOLVED` pending Supervisor access or offline XML/CSV upload via `POST /api/rules/dependencies/import-batch`); `0` `organizational_context_records` in DB.
- **Production Policy Status**: **NOT ACTIVATED** (`AIS41-C2-CANDIDATE` isolated to development benchmarking; Mode C stays fail-closed until dependencies, organizational context, and independent GT-3 certification are supplied).
