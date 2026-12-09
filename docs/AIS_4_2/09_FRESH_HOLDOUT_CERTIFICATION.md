# 09. Fresh Independent Holdout Selection & Blind Human Certification

**Cohort Identifier:** `AIS_4_2_FRESH_HOLDOUT`  
**Current Status:** **`AWAITING_FRESH_HOLDOUT_FREEZE_AND_BLIND_GT3_CERTIFICATION`**

---

## 1. Implemented Selection Controls (`build_ais42_fresh_holdout_cohort`)

- Minimum target size: **`>= 100` genuinely unseen incidents** stratified across active tenants, FortiSIEM correlation rules, security archetypes (Firewall, Endpoint, Authentication, Network/Recon, DNS, Operational/Data Transfer), and incident classes.
- Mandatory exclusion filters enforced deterministically against PostgreSQL:
  - Exclude all `AIS_4_1_DEV20` (`20`) and `AIS_3_0_INDEPENDENT_HOLDOUT_100` (`100`) incident IDs & `raw_logs_sha256` hashes.
  - Exclude all `AIS_3_3_PILOT_COHORT` (`40`) incident IDs & hashes (protected pilot invariant).
  - Exclude all previously evaluated benchmark run incidents & normalized rule+entity cluster signatures.
- **No Optimization Leakage:** Inference engine never inspects analyst labels or review rationales.

---

## 2. Mandatory Pre-Execution Freeze & Human Certification Protocol

Before running Phase I on `AIS_4_2_FRESH_HOLDOUT`:
1. Trigger `POST /api/ais32/ais42/fresh-holdout/build` on Server 1 and record immutable `BENCHMARK_MANIFEST.json` SHA-256.
2. Restore/verify least-privilege RBAC for reviewers (confirm `analyst_b` scope policy in `MA-42-03`).
3. Conduct **blind GT-3 human adjudication** (`2` independent reviewers + `1` adjudicator for disagreements) across all selected fresh holdout incidents (`MA-42-06`), validating sufficient TP, FP, and INCONCLUSIVE coverage.
4. Freeze model identifier, `PROMPT_ENGINE_VERSION_AIS42`, deterministic engine config, verified org context snapshot hash, validator config, and B1-fitted calibration artifact before triggering sequential GPU inference.
