# AIS 4.1 Cycle 1 — Executive Benchmark Final Report

- **Cycle 1 Run ID**: `AIS41-C1-DEV20-20261202T115445Z` (`AIS41-C1-CANDIDATE`, non-production candidate profile)
- **Cycle 0 Baseline Run ID**: `AIS41-C0-DEV20-20261202T070513Z`
- **Frozen Cohort**: `AIS_4_1_DEV20` (`20` incidents; `membership_sha256=7a5c94407e9c647d2583e8ad5201186baf7f8f1ac16afd4bc07eec9ade8c2aa5`)
- **Application Commit**: `e8f52d34b9627868df9f9492c93487f7d84431d8` on `http://172.26.41.240`
- **LLM Server 2**: `verdictum-cortex-01` — `Qwen/Qwen3-14B-AWQ` (`max_model_len=8192`, unchanged)

## 1. Execution Integrity & Health

- **Live Requests**: `20` Mode A + `20` Mode B = **40** live `Qwen/Qwen3-14B-AWQ` requests (`0` failures, `0` overflows, `0` truncations).
- **Structured Output Validity**: Mode A **20/20**, Mode B **20/20**.
- **Ground Truth**: `20/20` locked single-owner reviews (`0/20` independent GT-3; unmodified). Protected cohorts (`160` items) verified intact with `0` overlap.
- **Cycle 0 Evidence Preserved**: All Cycle 0 SHA-256 checksums verified intact (`True`).

## 2. Population 1 (`N_BINARY = 18`: All Owner Binary Labels — 3 TP, 15 FP; + 2 INCONCLUSIVE)

| Metric | C0 Mode A Raw | C1 Mode A Raw | C0 Mode B Raw | C1 Mode B Raw | C1 Mode B Validated | C1 Mode C Op | C1 Shadow |
|---|---|---|---|---|---|---|---|
| Correct binary decisions | 6 | 6 | 1 | 4 | 2 | 0 | 2 |
| Incorrect binary decisions | 1 | 2 | 5 | 1 | 0 | 0 | 0 |
| Selective binary accuracy | 6/7 (85.71%) | 6/8 (75.00%) | 1/6 (16.67%) | 4/5 (80.00%) | 2/2 (100.00%) | 0/0 (UNDEFINED) | 2/2 (100.00%) |
| Binary coverage | 7/18 (38.89%) | 8/18 (44.44%) | 6/18 (33.33%) | 5/18 (27.78%) | 2/18 (11.11%) | 0/18 (0.00%) | 2/18 (11.11%) |
| Correct decision yield | 6/18 (33.33%) | 6/18 (33.33%) | 1/18 (5.56%) | 4/18 (22.22%) | 2/18 (11.11%) | 0/18 (0.00%) | 2/18 (11.11%) |
| TP precision | 0/0 (UNDEFINED) | 0/0 (UNDEFINED) | 1/6 (16.67%) | 0/1 (0.00%) | 0/0 (UNDEFINED) | 0/0 (UNDEFINED) | 0/0 (UNDEFINED) |
| TP recall | 0/3 (0.00%) | 0/3 (0.00%) | 1/3 (33.33%) | 0/3 (0.00%) | 0/3 (0.00%) | 0/3 (0.00%) | 0/3 (0.00%) |
| FP recall | 6/15 (40.00%) | 6/15 (40.00%) | 0/15 (0.00%) | 4/15 (26.67%) | 2/15 (13.33%) | 0/15 (0.00%) | 2/15 (13.33%) |
| F1 score | 0.00% | 0.00% | 22.22% | 0.00% | 0.00% | 0.00% | 0.00% |
| TP-to-FP errors | 1 | 2 | 0 | 0 | 0 | 0 | 0 |
| FP-to-TP errors | 0 | 0 | 5 | 1 | 0 | 0 | 0 |
| Correct abstentions (INCONCLUSIVE) | 2 | 2 | 2 | 2 | 2 | 2 | 2 |

## 3. Population 2 (`N_BINARY = 16`: Evidence-Certified Sensitivity Subset, excl. `8531` & `12331`)

- **Mode A Raw (C0 -> C1)**: Selective Acc **6/7 (85.71%)** -> **6/8 (75.00%)**; Yield **6/16 (37.50%)** -> **6/16 (37.50%)**.
- **Mode B Raw (C0 -> C1)**: Selective Acc **1/5 (20.00%)** -> **4/5 (80.00%)**; Yield **1/16 (6.25%)** -> **4/16 (25.00%)**; FP-to-TP **4** -> **1**.
- **Mode B Validated (C1)**: Selective Acc **2/2 (100.00%)**, Coverage **2/16 (12.50%)**, Yield **2/16 (12.50%)**.
- **Mode C Operational (C1)**: Selective Acc **0/0 (UNDEFINED)**, Coverage **0/16 (0.00%)** (operational publication gates kept fail-closed).
- **Behavioral Shadow Assessment (C1, Non-Production)**: Selective Acc **2/2 (100.00%)**, Coverage **2/16 (12.50%)**, Yield **2/16 (12.50%)**.

## 4. Evidence Preservation & Validator Health

- **Mode B Deterministic Multi-Event Aggregates**: Preserved across **20/20** incidents, representing **734** observed events (vs `417` fragmented canonical records in Cycle 0).
- **Mode B Validator Acceptance**: `{'VALIDATED': 17, 'VERDICT_EVIDENCE_CONFLICT': 1, 'INSUFFICIENT_EVIDENCE': 1, 'REJECTED': 1}` | Average grounding ratio: **0.9750** | Avg prompt tokens: **6655.25** (max `7409` <= `7424`).
- **Mode A Token Audit**: Avg prompt tokens **5448.7** (max `6652` <= `7424`), canonical retained **512/6906** (`7.41%`).

## 5. Decision & Checkpoint

- **Cycle 1 Candidate Activation**: `NOT_ACTIVATED` (isolated development profile `AIS41-C1-CANDIDATE`; production baseline unchanged).
- **Next Cycle Readiness**: Requires owner GT reconciliation (`8531, 12331, 10548, 12058`) and organizational context / FortiSIEM dependency enrollment before Cycle 2 or GT-3 certification.

---
`AIS_4_1_CYCLE1_COMPLETE`
`AWAITING_OWNER_REVIEW`
