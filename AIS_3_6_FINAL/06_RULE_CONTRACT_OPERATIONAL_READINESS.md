# 06 — Operational Rule Contract Readiness

- **Status:** `BLOCKED` (`0/4` pilot contracts approved; Phase E UI/API bug fixed locally)
- **Contract State (`GET /api/ais32/overview`):** `3,862` rules total (`2,071` mapped to non-generic archetypes, `0` approved contracts, `3,862` `PROVISIONAL`). All 4 `AIS_3_3_PILOT_COHORT` contracts remain `PROVISIONAL`.
- **Phase E Root Cause (`Blocked / Incomplete — Gates: 8/8 (0 missing)`):**
  - `frontend/src/app/detection-intelligence/page.tsx` treated `production_readiness_status === "ACTIVE"` as `"Blocked / Incomplete"`.
  - `backend/app/api/rules.py` `list_rules()` ignored `Rule.parse_status` (`DEPENDENCY_REQUIRED`, `PARTIALLY_SUPPORTED`, `UNSUPPORTED`) and `get_rule_detail()` omitted readiness computation.
  - **Fix Applied:** Unified `_compute_rule_production_readiness()` across list/detail endpoints with explicit `readiness_reason` and corrected UI labels (`Active`, `Ready for Approval`, `Blocked`, `Incomplete`).
