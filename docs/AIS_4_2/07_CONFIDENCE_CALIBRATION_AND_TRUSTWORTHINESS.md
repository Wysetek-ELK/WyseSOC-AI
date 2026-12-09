# 07. Evidence-Based Trustworthiness and Confidence Calibration

**Modified Modules:**  
- `backend/app/services/verdict_trustworthiness_engine.py` (`EvidenceConfidenceCalibrator`, `fit_piecewise_calibrator`, `calibrate_verdict_confidence`)  
- `backend/app/services/calibration_evaluation_service.py` (`evaluate_calibration_suite`)  
- `backend/app/services/ais32_benchmark_service.py` (Integrated into `reconcile_verdict_layers()` & `evaluate_run()`)

---

## 1. Cycle 5a LLM Overcalibration Measurement (Development Fit Pool)

Evaluated directly against Cycle 5a `INCIDENT_LEVEL_RESULTS.json` (`94` binary-GT incidents; `53` raw definitive; `48` validated definitive):

| Metric | Cycle 5a Raw LLM | Cycle 5a Validated App |
|---|---:|---:|
| Expected Calibration Error (`ece_pct`) | **`36.98%`** | **`39.27%`** |
| Brier Score (`brier_score`) | `0.3845` | `0.4056` |
| `[90-100]` Band Accuracy | `56.52%` (`26/46`) | **`53.66%`** (`22/41`) |
| `[75-89]` Band Accuracy | `57.14%` (`4/7`) | `57.14%` (`4/7`) |
| Calibration Gap in `[90-100]` Bin | `+38.37` pts | `+41.22` pts |

Self-reported LLM confidence (`95` on 46/53 decisive outputs) was severely overconfident relative to empirical ~54% accuracy and must NOT govern publication eligibility alone.

---

## 2. Separated AIS 4.2 Confidence & Trustworthiness Measurements

`reconcile_verdict_layers()` now persists separate, non-conflated fields per incident:
1. `llm_reported_confidence`: Raw model JSON `confidence`.
2. `evidence_sufficiency_score`: Deterministic evidence & telemetry completeness ratio.
3. `calibrated_verdict_confidence`: Empirically shrunk probability (`fit_piecewise_calibrator` fitted on development data ONLY — prior `0.5412` for `[90-100]`, `0.5706` for `[75-89]`) blended with deterministic evidence, validator outcome, org context verification, and out-of-distribution/contradiction penalties.
4. `operational_trustworthiness`: Bounded operational readiness trust score gated below autonomous thresholds when sufficiency or validator guarantees fail.
5. `publication_eligible`: Strict boolean requiring definitive verdict, `TRUSTED` validator status, zero material unsupported claims, sufficient evidence, and calibrated trust above threshold.

**Leakage Control:** Calibrator priors may only be fitted on `AIS_4_1_DEV20` / `AIS_3_0_INDEPENDENT_HOLDOUT_100` (Development Tier B1) and frozen prior to Tier B2 Fresh Holdout evaluation (`Phase I`).
