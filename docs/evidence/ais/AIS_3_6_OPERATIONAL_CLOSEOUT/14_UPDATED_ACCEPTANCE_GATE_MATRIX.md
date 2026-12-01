# 14 — Updated 20-Gate Protected Pilot Acceptance Matrix

- **Summary:** **`11 PASS`**, **`1 PARTIAL_WARNING` (`K02`)**, **`8 FAIL` (`K03, K04, K05, K06, K07, K08, K13, K20`)** -> **`NO-GO`**
- **Changes Since `AIS_3_6_FINAL`:**
  - **`K03`:** Reassessed from `PASS` -> **`FAIL`** (historical incident-time rule validity unverified; `0/13,347` historical versions, `0/40` frozen rule SHA matches)
  - **`K14`:** Updated from `NOT_EXECUTED` -> **`PASS`** (`AIS36-DEV-20261201073348Z` executed live on `Qwen/Qwen3-14B-AWQ`)

| Gate | Requirement | Status | Verified Evidence |
|---|---|---|---|
| K01 | AIS 3.5 deployed baseline verified | **PASS** | Server 1 deployed & verified on code 8a82eef45c + evidence 1d09734eba (upla-20261201-060857-77aa4b / upla-20261201-062042-d05fee). |
| K02 | Live XML import integrity verified | **PARTIAL_WARNING** | POST /api/rules/reparse executed live (3,859 reparsed, 64 updated; stats 3,263 executable / 599 needs attention); 5 non-pilot eventType conflicts & 3 missing custom rules (10 Prisma SASE inc) still open. |
| K03 | Historical rule identity & version integrity established | **FAIL** | REASSESSED FAIL: 4/4 pilot rules have current XML v1 imported at 2026-12-01T03:19:19Z, but frozen_rule_sha_matches_live=0/40 vs 2026-11-30 freeze stubs and verified_rule_version=0/13,347 (verified_effective_timestamp=null). |
| K04 | Dependency readiness meets preregistered requirements | **FAIL** | 0/4 pilot rules executable; all 8 pilot dependencies UNRESOLVED (215/215 unresolved input deps across 244 total; resolving 8 pilot deps unlocks 13,059/13,347 = 97.84% incidents). |
| K05 | Required rule contracts approved | **FAIL** | 0/4 pilot rule contracts approved (all PROVISIONAL in live DB). |
| K06 | Required organizational context verified or handled | **FAIL** | 0/0 approved records in ais32_organizational_contexts; Excel template generated cleanly without fabrication. |
| K07 | Independent human certification complete | **FAIL** | 0/40 AIS_3_3_PILOT_COHORT items GT-3 certified (40 GT0_UNREVIEWED across 29 GDC_NOC + 11 Demo-SOC). |
| K08 | Certified ground truth frozen | **FAIL** | Blocked on K07 (requires 40/40 GT-3 certification + evaluation snapshot freeze). |
| K09 | Protected cohort membership and checksum verified | **PASS** | 40/40 membership & raw_event_hashes matched (40/40); membership_sha256=301a762333b4a2e9d1a34258a1683b91f5f0e565c4aa7b042d5a0fc7e36cb57a. |
| K10 | Protected exposure history acceptable | **PASS** | 0 benchmark executions, 0 LearningRecord, 0 PromptCapture on AIS_3_3_PILOT_COHORT. |
| K11 | Blind review integrity verified | **PASS** | test_ais_2_6f_certification_and_blind_review.py + /human-review-queue blind masking verified. |
| K12 | Ground-truth isolation verified | **PASS** | test_ground_truth_isolation.py & test_phase1_security_controls.py pass (included in 87/87 pytest run). |
| K13 | Acceptance thresholds approved | **FAIL** | Status PROPOSED_PENDING_OWNER_APPROVAL (persisted_in_db=false); threshold reconciliation prepared. |
| K14 | Six-incident live GPU regression completed post-AIS 3.5 | **PASS** | COMPLETED LIVE: run_key=AIS36-DEV-20261201073348Z on Server 2 Qwen/Qwen3-14B-AWQ (6/6 Mode A + 6/6 Mode B + Mode C derived; 0 truncations; 0 unsafe definitive publications). GT accuracy UNDEFINED pending GT-3. |
| K15 | Structured output reliability verified | **PASS** | Live AIS36-DEV-20261201073348Z achieved 6/6 (100%) first-attempt structured output validity in both Mode A and Mode B (0 truncations, 0 repairs). |
| K16 | Independent governance regression passed | **PASS** | 87/87 backend tests pass + live Mode C held 4 UNSUPPORTED_RULE_SEMANTICS incidents, accepted 1 ANALYST_REVIEW, and replaced 1 ungrounded raw TRUE_POSITIVE (inc 106) with ANALYST_REVIEW. |
| K17 | Live GPU model identity verified | **PASS** | Qwen/Qwen3-14B-AWQ ONLINE on verdictum-cortex-01 (http://13.204.214.64:8000/v1, max_model_len=8192, allow_mock_fallback=false). |
| K18 | Operational publication isolation verified | **PASS** | Pilot operating mode remains isolated (ANALYST_ASSISTED / manual-review-only; zero auto-closure or external SOC writeback). |
| K19 | Benchmark configuration frozen | **PASS** | max_context=8192, target_input_budget=7424, reserved_completion_budget=768, enable_thinking=false, has_think_tags=false verified live. |
| K20 | Required owner authorization recorded | **FAIL** | Explicit owner authorization for protected AIS_3_3_PILOT_COHORT execution pending K03–K08 & K13. |
