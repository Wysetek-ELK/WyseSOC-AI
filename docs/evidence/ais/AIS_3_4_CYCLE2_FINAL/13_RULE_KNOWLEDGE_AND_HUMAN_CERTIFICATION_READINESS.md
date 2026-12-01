# 13 — Rule Knowledge, Organizational Context & Human Certification Readiness Audit

- **Audit Date:** `2026-11-30` (Post-Cycle 2 Live Server 1 Inspection)
- **Sources:** `GET /api/ais32/overview`, `GET /api/ais32/org-context`, `GET /api/ais32/acceptance-thresholds`, `GET /api/verdict-intelligence/locked-test-audit`, `GET /api/ais32/cohorts/ais33-pilot/freeze-audit`

---

## 1. Authoritative Detection Rule Readiness (`47` Total Synchronized Rules)

| Metric / Classification | Count | Status & Impact |
|---|---:|---|
| Total Synchronized FortiSIEM Rules | `47` | Active rule corpus in Server 1 DB |
| Mapped Rules (`11` Archetypes) | `40` | `7` rules remain in `INCOMPLETE_DEFINITION` |
| `COMPLETE_AND_EXECUTABLE` (Full AST) | `4` | Only `4/47` (`8.5%`) support deterministic rule reproduction |
| `METADATA_ONLY` | `36` | Rich metadata without full XML filter/threshold AST |
| `INCOMPLETE_DEFINITION` | `7` | Missing required pattern logic (includes `2/4` pilot rules) |
| Governance Contract Approval (`APPROVED` / `PROVISIONAL`) | `0` / `47` | **`0/47` contracts explicitly human-approved** |
| Missing Authoritative Pilot Rule XML (`4` Pilot Rules) | `2/4` | Missing `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST`, `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` |

---

## 2. Organizational Context Registry

- `GET /api/ais32/org-context`: **`0` total records (`0` approved, `0` pending, `0` expired)**.
- Operational impact: Any rule requiring verified organizational authorization context cannot independently establish `VERIFIED_AUTHORIZED` / `FALSE_POSITIVE` authorization from production tenant records until approved organizational context entries are populated (`VAI-15.3`).

---

## 3. Blind Human Ground-Truth (GT-3) & Threshold Approval Readiness

- **`AIS_3_3_PILOT_COHORT` (`40` frozen incidents):**
  - Membership SHA-256: `301a762333b4a2e9d1a34258a1683b91f5f0e565c4aa7b042d5a0fc7e36cb57a`
  - Raw Event Hashes Matched: `40/40`, Rule Definition Hashes Matched: `40/40`, Prior Exposure: `0`
  - Certification Breakdown: **`GT0_UNREVIEWED: 40` (`0/40` blind GT-3 certified, `0` disagreements)**
- **Preregistered Acceptance Thresholds:**
  - `persisted_in_db: false`, `approved_by: null`, `approved_at: null`, `threshold_hash: 72ffe6365a7cbf079a6e2813588b5157533e896c37b85084048ee9f5d8c8562b` -> status remains **`PROPOSED_PENDING_OWNER_APPROVAL`**.
- **System Readiness Gate (`AIS 3.4 Benchmark Readiness`):** **`BLOCKED_PENDING_GATES`** (`overall_acceptance_status = EMPIRICALLY_MEASURED_PENDING_SIGN_OFF`).
