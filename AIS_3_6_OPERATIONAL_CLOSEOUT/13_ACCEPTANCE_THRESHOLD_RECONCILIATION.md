# 13 — Acceptance Threshold Reconciliation

- **Current DB Status (`GET /api/ais32/acceptance-thresholds`):** `PROPOSED_PENDING_OWNER_APPROVAL` (`persisted_in_db = false`)
- **Code Definition (`backend/app/services/ais32_benchmark_service.py:56-74`):** `threshold_hash = 72ffe6365a7cbf079a6e2813588b5157533e896c37b85084048ee9f5d8c8562b`

## Divergence Analyzed (`AIS 3.4 Docs` vs `AIS 3.3 Code`)

| Metric | Live Code Floor (`AIS33_PREREGISTERED_THRESHOLDS`) | Earlier AIS 3.4 Documentation | Reconciliation & Statistical Feasibility (`N=40`) |
|---|---|---|---|
| Live Inference Completion | `>= 100.0%` | `100%` | Aligned |
| Selective Binary Accuracy | `>= 90.0%` | `>= 90.0%` | Aligned |
| Binary Label Decision Coverage | `>= 70.0%` | `>= 70.0%` | Aligned |
| Correct Decision Yield (E2E) | `>= 63.0%` | `>= 63.0%` | Aligned |
| **End-to-End TP Recall (all certified TPs)** | **`>= 80.0%`** | **`>= 95.0%`** | At `N=40`, if certified `TP_support < 20`, a single missed or abstained TP yields `<= 18/19 = 94.74% < 95%` (zero tolerance). Recommend enforcing **`0 TP->FP false negatives`**, keeping **`>= 80%` code floor** on E2E TP recall (including abstentions), or requiring **`>= 95%` conditional TP recall**. |
| End-to-End FP Recall | `>= 80.0%` | `>= 80.0%` | Aligned |
| Material Unsupported Claims | `0` | `0` | Aligned |
| Ground-Truth Leakage / Gov Errors | `0` | `0` | Aligned |

Final approval requires explicit Owner sign-off via `POST /api/ais32/acceptance-thresholds/decide` (`/agent-intelligence-studio`).
