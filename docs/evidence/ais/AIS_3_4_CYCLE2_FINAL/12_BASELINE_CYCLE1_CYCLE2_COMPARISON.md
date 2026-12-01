# 12 — Baseline vs. Cycle 1 vs. Cycle 2 Final Comparison (`AIS_3_2_DEVELOPMENT`, N = 6)

- **Generated:** `2026-11-30` (AIS 3.4 FAST-TRACK Cycle 2)
- **Runs Compared (All Immutable & Preserved):**
  - **Baseline:** `AIS34-DEV-BASE-20261130` (`max_tokens = 1024`, prior verbose schema, Mode B overflow on `106`)
  - **Cycle 1 (Reconciled):** `AIS34-DEV-CYCLE1-20261130` (`max_tokens = 768`, prior verbose schema, Mode B `4/6` truncated, `106` invalidly published)
  - **Cycle 2 Final:** `AIS34-DEV-CYCLE2-FINAL-20261130T1150Z` (`7424/768`, Cycle 2 concise Mode B schema + adaptive retry + independent governance hardening)

---

## 1. Mode B / Derived Mode C Progression Across Optimization Cycles

| Metric | Baseline (`AIS34-DEV-BASE-20261130`) | Cycle 1 Reconciled (`AIS34-DEV-CYCLE1-20261130`) | Cycle 2 Final (`AIS34-DEV-CYCLE2-FINAL-20261130T1150Z`) |
|---|---:|---:|---:|
| Eligible / Completed Mode B Requests | `5/6 (83.33%)` (`106` failed) | `6/6 (100.0%)` | **`6/6 (100.0%)`** |
| Context Budget Overflow Count | `1` (`106` @ `9,466` wire tok) | `0` (`106` @ `5,874` wire tok) | **`0`** (`106` @ `5,892` wire tok) |
| First-Attempt Valid Structured Outputs | `5/5` of executed | `2/6 (33.33%)` | **`6/6 (100.0%)`** |
| Final Valid Structured Outputs | `5/6` (`83.33%` total, `100%` of exec) | `2/6 (33.33%)` | **`6/6 (100.0%)`** |
| Truncated Outputs (1st / Final) | `0` / `0` | `4` / `4` (`1,536` ctok each) | **`0` / `0`** (`425–552` ctok) |
| Unsupported Claims Total / Validator Rejects | `0` / `0` | `2` / `4` (`66.67%`) | **`0` / `0` (`0.0%`)`** |
| Total Completion Tokens (Mode B) | — (`728–831`/run) | `7,548` (`avg 1,258.0`) | **`3,025` (`avg 504.2`, -59.9%)** |
| Mean Latency (ms, Mode B) | — | `97,661.91` (`p95: 146,615.75`) | **`51,000.61` (`p95: 76,990.82`, -47.8%)** |
| Mode C Governed Verdicts (`TP / FP / AR / NOT_ISSUED`) | `0 / 0 / 5 / 1` | `1 (invalid 106) / 0 / 5 / 0` | **`5 / 0 / 1 / 0`** |
| Full-Cohort Decision Coverage (Mode C) | `0/6 (0.0%)` | `1/6 (16.67%)` *(invalid `106`)* | **`5/6 (83.33%)`** *(valid & grounded)* |
| `invalid_assessments_published` / `invalid_definitive_verdicts_published` | `0 / 0` | `1 / 1` *(reconciled on `106`)* | **`0 / 0`** |
| Certified Binary Accuracy | `0/0 (UNDEFINED)` | `0/0 (UNDEFINED)` | `0/0 (UNDEFINED)` |

---

## 2. Historical Record Immutability Confirmation

- Read-only check against `AIS34-DEV-BASE-20261130` (`evaluate?mode=MODE_B`) confirmed `total_eligible_incidents = 6`, `failed_inference_requests = 1`, `context_budget_rejection_count = 1`, `critical_evidence_loss_count = 1`, `incident_106_status = CONTEXT_OVERFLOW` preserved intact.
- Read-only check against `AIS34-DEV-CYCLE1-20261130` (`three-way-evaluate`) confirmed `6` preserved Cycle 1 execution records while Cycle 2's corrected `compute_governance_effectiveness` now accurately surfaces `invalid_assessments_published = 1` and `invalid_definitive_verdicts_published = 1` on `106`.
