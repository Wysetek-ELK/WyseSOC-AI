# AIS 4.2d — Runtime and Deployment Reconciliation Report

**Phase:** AIS 4.2d  
**Execution Date:** 2026-12-11  
**Baseline Server 1 Commit Reconciled:** `41724ccd094b0ff5aba4b1a5a6fb631043db1698` (AIS 4.2c)  
**Deployed AIS 4.2d Commit:** `6a6ff4f4ca507ea31edcc7fb799b72caf5a78823` (superseding `802f66314bbd051387cce3e246dc7377749361a3`)  
**UPLA Execution IDs:** `upla-20261211-095848-a4712e` (Mig `026` deploy) and `upla-20261211-122437-b64af0` (AIS42D profile inheritance + evaluation-status chunking fix + Studio benchmark controls)

---

## 1. Repository, Deployment & Database Reconciliation

| Dimension | Pre-AIS 4.2d Baseline Observed | Post-AIS 4.2d Deployed State Verified |
|---|---|---|
| GitHub Branch | `feat/vim-1.0-infrastructure-monitoring` | `feat/vim-1.0-infrastructure-monitoring` |
| Server 1 HEAD SHA | `41724ccd094b0ff5aba4b1a5a6fb631043db1698` (AIS 4.2c) | `6a6ff4f4ca507ea31edcc7fb799b72caf5a78823` (`DEPLOYED_AND_VERIFIED` via UPLA Gate 1/2) |
| Alembic Head | `025_ais42c_four_agent_and_evidence_preservation` | `026_ais42d_contract_intelligence_and_manual_actions` (`alembic upgrade head` verified on Server 1) |
| Server 1 Application Health | `http://172.26.41.240/api/health` -> HTTP `200 healthy` (`postgresql` 1.52ms) | `http://172.26.41.240/api/health` -> HTTP `200 healthy` (`postgresql` 2.06ms, `redis_celery` queue 0) |
| Server 2 LLM Runtime | `verdictum-cortex-01`, `Qwen/Qwen3-14B-AWQ`, `ONLINE`, circuit breaker `CLOSED` | Unchanged (`Qwen/Qwen3-14B-AWQ`, `Tesla T4`, VRAM `13.31 / 15 GiB`, `88.8%`, `1.25 GiB` free, `33°C`, `24.9W / 70W`, Prometheus NVIDIA + vLLM live) |
| Operational Verdict Publication | Disabled (`operational_publication_enabled=False`) | Remained strictly disabled |

## 2. Backend & Runtime Discrepancies Discovered and Fixed

1. **`GET /api/ais/rules/{rule_uuid}/evaluation-status` HTTP 500 on High-Volume Rules**:
   - Observed live on Server 1 for `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST` (`23,103` incidents): `asyncpg.InterfaceError: the number of query arguments cannot exceed 32767` because `ActualLLMPromptCapture.incident_id.in_(all_ids)` combined UUIDs and FortiSIEM IDs above Postgres's 32,767 parameter limit.
   - **Resolution (`backend/app/services/ais_evaluation_service.py`):** Chunked all `.in_(id_chunk)` batches at `chunk_size = 5000`; verified HTTP `200` cleanly on Server 1.
2. **Pre-AIS 4.2d Four-Agent Traces on Server 1 = `0`**:
   - Reconciled `GET /api/ais32/investigations/traces` -> `total: 0` before AIS 4.2d because AIS 4.2c `ais32_benchmark_service.py` did not persist `FourAgentInvestigationTrace` rows during `MODE_C` benchmark runs.
   - **Resolution (`backend/app/services/ais32_benchmark_service.py`):** Enabled `persist_trace=True` and `_derive_supporting_claims_if_missing` during `MODE_C` benchmark runs and fixed `/runs/{run_key}/status` to query `FourAgentInvestigationTrace`.
3. **`AIS42D-` Profile Inheritance Gaps**:
   - Identified that `UniversalPromptEngine.compose_prompt`, `VerdictSemanticsEngine`, and `verdict_pipeline.py` did not match the `"AIS42D-"` prefix, and `DynamicPromptEngine.assemble_prompt` dropped archetype instructions when compact-header fallback ran under the `3584`-token default input budget.
   - **Resolution:** Added full `AIS42D-` prefix inheritance, deduplicated archetype headers, and verified `v4.2d-four-agent` prompt preservation + trace persistence.
4. **Manual Action Center Conflict Query Column Mismatch**:
   - `ManualActionCenterService` originally queried non-existent attributes on `AnalystReviewAdjudication`; corrected to query `BenchmarkCohortItem.certification_status == "CONFLICT_PENDING_ADJUDICATION"` and un-adjudicated `AnalystVerdictReview.ground_truth_status == "DISPUTED"`.

## 3. Reconciled Cohort Inventory (Live Server 1 PostgreSQL)

| Cohort Key | Frozen | Total | Cert / Review State | Benchmark Eligibility |
|---|---|---:|---|---|
| `AIS_2_6E_FROZEN_20` | `true` | `20` | `gt2_single_review: 20`, `gt3_certified: 0` (quarantined) | `benchmark_eligible: 0` |
| `AIS_3_0_INDEPENDENT_HOLDOUT_100` | `true` | `100` | `gt3_certified: 94`, `certified_inconclusive: 6` (`245` locked reviews; thresholds `APPROVED` by `admin` `2026-12-09`) | `ready_for_full_benchmark: true` |
| `AIS_3_2_DEVELOPMENT` | `false` | `100` | `first_reviews: 12`, `gt3_certified: 0` | `benchmark_eligible: 100` |
| `AIS_3_3_PILOT_COHORT` | `true` | `40` | `gt0_unreviewed: 40`, `gt3_certified: 0` | Blocked pending GT-3 |
| `AIS_4_1_DEV20` | `true` | `20` | `gt3_certified: 20` (`20/20` complete) | `ready_for_full_benchmark: true` |
