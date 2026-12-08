# 02 — GT-3 Certification & Metric Integrity (AIS 4.1 Cycle 4e)

## Diagnosed Defects & Fixes Implemented (`564ea115`)
1. **Single-Review Coverage `10/20` despite `20/20` reviews:** `_build_progress_counters` and UI panel excluded `CONFLICT_PENDING_ADJUDICATION` (`10`) from single-review coverage. Fixed to count `gt2_single_review + gt3_certified + conflict_pending_adjudication` (`20/20`).
2. **Benchmark Eligible `20` vs GT-3 Certified `10`:** Separated `inference_eligible_count` (`20`, all non-quarantined cohort items) from `certified_accuracy_eligible_count` (`10`, strictly `GT3_CERTIFIED`). Added explicit `(10 GT-3)` sub-label in `GroundTruthCertificationPanel.tsx`.
3. **Benchmark Executed/Completed `0`:** `_load_latest_benchmark_statuses` previously only read `AIS31BenchmarkRun` rows and ignored AIS 3.2/4.1 `IntelligenceExecutionRecord` runs. Added `IntelligenceExecutionRecord` fallback querying the latest run (`20/20` observed right after `AIS41-C4E-OPTIMIZED-*`; `6/20` after the 6-incident Repeatability Round 3 subset `AIS41-C4E-REPEAT-R3-*`).
4. **Conflict Accuracy Exclusion Gate:** Fixed `ais32_benchmark_service.evaluate_run()` where `CONFLICT_PENDING_ADJUDICATION` items previously fell through to `locked_reviews[0]`. Conflicts now map to `UNREVIEWED` (`gt_provenance_tier='CONFLICT_PENDING_ADJUDICATION'`) and are excluded from `certified_gt3_metrics` (`conflict_excluded_count=10`). Blocked `ready_for_full_benchmark` and `provisional_gt2_benchmark_ready` while `conflict_pending_adjudication > 0`.
5. **Lifecycle Invariants Verified:** Blind review masking (`blind_review_enforced=true`), learning exclusion (`excluded_from_learning=true`), reviewer independence (`distinct=2`), and tenant isolation preserved (`backend/tests/test_ais_4_1_cycle4e.py` + `test_ais_2_6f_certification_and_blind_review.py`).

## Live Post-Deploy Server 1 Cohort Progress Snapshot
```json
{
  "cohort_key": "AIS_4_1_DEV20",
  "total": 20,
  "priority_total": 0,
  "priority_certified": 0,
  "priority_single_reviewed": 0,
  "remaining_total": 20,
  "remaining_certified": 10,
  "gt0_unreviewed": 0,
  "gt1_historical_only": 0,
  "in_progress": 0,
  "gt2_single_review": 0,
  "conflict_pending_adjudication": 10,
  "gt3_certified": 10,
  "certified_inconclusive": 0,
  "exposure_risk_count": 0,
  "verified_no_exposure_count": 1,
  "historical_masked_count": 19,
  "confirmed_exposure_count": 0,
  "exposure_uncertain_count": 0,
  "benchmark_eligible_count": 20,
  "inference_eligible_count": 20,
  "certified_accuracy_eligible_count": 10,
  "first_reviews_completed_count": 20,
  "second_reviews_completed_count": 20,
  "single_review_coverage_count": 20,
  "gt3_certified_total_count": 10,
  "benchmark_executed_count": 6,
  "benchmark_completed_count": 6,
  "quarantined_count": 0,
  "my_locked_reviews": 20,
  "my_draft_reviews": 0,
  "blind_review_enforced": true,
  "excluded_from_learning": true,
  "ready_for_priority_benchmark": false,
  "ready_for_full_benchmark": false,
  "provisional_gt2_benchmark_ready": false
}
```