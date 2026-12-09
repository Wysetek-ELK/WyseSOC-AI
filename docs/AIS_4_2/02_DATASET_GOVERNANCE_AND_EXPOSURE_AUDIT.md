# 02. Dataset Governance and Exposure Audit

**Status:** Controls implemented & unit-tested locally; Server 1 Fresh Holdout freeze pending deployment & blind GT-3 certification.

---

## 1. Three-Tier Isolated Dataset Architecture

Per Phase B requirements, Verdictum AI now enforces logical separation across three non-overlapping cohorts in `backend/app/services/ais32_benchmark_service.py`:

1. **B1 — Development & Regression Dataset (`AIS_4_1_DEV20` + `AIS_3_0_INDEPENDENT_HOLDOUT_100`):**
   - Total exposed error-analysis pool: `20 + 100 = 120` previously evaluated incidents (`AIS_3_0_INDEPENDENT_HOLDOUT_100` breakdown: `Demo-SOC=59`, `GDC_NOC=39`, `Super=2`; `GT={'FALSE_POSITIVE': 65, 'TRUE_POSITIVE': 29, 'INCONCLUSIVE': 6}`; `9` unique archetypes led by `FIREWALL_SECURITY=39`, `DNS_SECURITY=14`, `NETWORK_RECONNAISSANCE=14`).
   - All Cycle 5a manifests and inference outputs under `docs/AIS_4_1_CYCLE5A/` are preserved read-only.
   - `AIS_3_0_INDEPENDENT_HOLDOUT_100` is permanently reclassified as **contaminated/development** and must NEVER serve as a pristine unseen certification benchmark.

2. **B2 — Fresh Independent Holdout (`AIS_4_2_FRESH_HOLDOUT`):**
   - Implemented deterministic builder `build_ais42_fresh_holdout_cohort()` (`POST /api/ais32/ais42/fresh-holdout/build`).
   - Enforces automatic exclusion of:
     - All incident IDs, FortiSIEM IDs, and `raw_logs_sha256` / normalized incident signatures from `AIS_4_1_DEV20`, `AIS_3_0_INDEPENDENT_HOLDOUT_100`, `AIS_3_3_PILOT_COHORT`, and any prior `AIS_3_2_BENCHMARK` / `AIS_4_*` benchmark run.
     - Near-duplicate rule+entity+hour clusters within the fresh candidate pool so multi-alert clusters cannot inflate benchmark counts.
   - Balances stratification across tenants, FortiSIEM rule names, event categories (`archetype`), and target size (`>=100` genuinely unseen incidents) without reading ground truth labels.

3. **B3 — Protected Operational Pilot (`AIS_3_3_PILOT_COHORT`):**
   - Added `AIS_3_3_PILOT_COHORT_ID` (`"AIS_3_3_PILOT_COHORT"`, 40 incidents) to `PROTECTED_COHORTS` in `ais32_benchmark_service.py`.
   - Protected from benchmarking, prompt optimization, calibration fitting, or manifest exposure.
   - Exposed dataset governance audit endpoint: `GET /api/ais32/ais42/dataset-governance` (`audit_ais42_dataset_governance()`).

---

## 2. Exposure & Blindness Audit Summary

- **Unit Test Verification (`test_phase_b_dataset_governance_and_fresh_holdout_isolation`):** Verified excluded DEV20 / Holdout100 / Pilot incident IDs and identical/near-duplicate `raw_logs_sha256` signatures are rejected from `AIS_4_2_FRESH_HOLDOUT`, and `audit_ais42_dataset_governance()` flags zero leakage.
- **Inference Blindness Guarantee:** Ground truth tables (`analyst_verdict_reviews` / `analyst_review_adjudications`) are never joined during inference or deterministic packaging; blind GT-3 human certification on Server 1 is gated before scoring (`MA-42-06`).
