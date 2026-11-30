# 01 — Cycle 1 Evidence & Root-Cause Reconciliation

- **Generated:** `2026-11-30` (AIS 3.4 FAST-TRACK Cycle 2 Phase 0)
- **Immutable Baseline Run:** `AIS34-DEV-BASE-20261130` (preserved verbatim)
- **Immutable Cycle 1 Run:** `AIS34-DEV-CYCLE1-20261130` (preserved verbatim)
- **Baseline / Cycle 1 Runtime Model:** `Qwen/Qwen3-14B-AWQ` on Server 2 (`max_model_len=8192`)
- **Development Population (`N=6`):** `21614`, `15991`, `15580`, `10`, `15657`, `106` (`ML_OR_HEURISTIC_CLOSURE: 4`, `DEV_DIAGNOSTIC: 2`; `human_certified_sample_count: 0`)

---

## 1. Cycle 1 Metric Reconciliation vs. Stored Evidence

Verified directly from `evidence/cycle1_AIS34-DEV-CYCLE1-20261130.json` inside `docs/AIS_3_4_FASTTRACK.zip`:

| Metric | Stored Cycle 1 Value | Reconciled Classification & Notes |
|---|---:|---|
| Mode A completed | `6/6` | `5` abstentions (`REQUIRES_ATTENTION`), `1` `FALSE_POSITIVE` (`106`), `0` overflows |
| Mode B completed | `6/6` | `0` `CONTEXT_OVERFLOW` (`106` reduced from `9,466` to `5,874` wire tokens) |
| Mode B valid structured outputs | `2/6` | Only `15580` (`716` ctok) and `15657` (`688` ctok) passed `VALIDATED` |
| Mode B truncated outputs | `4/6` | `21614`, `15991`, `10`, `106` all hit `TRUNCATED_OUTPUT` (`1536` total ctok = `2 × 768`) |
| Mode B raw TP | `4` | `21614`, `15991`, `10`, `106` (all `4` were parsed from `TRUNCATED_OUTPUT` payloads) |
| Mode B model abstentions | `2` | `15580`, `15657` (`VALIDATED`) |
| Mode C governed TP | `1` | **Invalid acceptance on `106` (`ACCEPT`, `PUBLISHED`, `TRUE_POSITIVE`)** |
| Mode C analyst review | `5` | `21614`, `15991`, `10` (`REPLACE -> ANALYST_REVIEW`); `15580`, `15657` (`ACCEPT -> ANALYST_REVIEW`) |
| `invalid_assessments_published` (reported) | `0` | **Accounting defect:** check only tested string enum membership, not `TRUNCATED_OUTPUT` / validator rejection |
| Human-certified development incidents | `0` | `ML_OR_HEURISTIC_CLOSURE: 4`, `DEV_DIAGNOSTIC: 2` (`human_gt_verdict: UNREVIEWED`) |
| Certified selective binary accuracy | `null` | `0/0 (UNDEFINED)` |

---

## 2. Root Causes Identified Before Code Edits

### RC-1 (P0 Governance Defect): Truncated `TRUE_POSITIVE` Accepted on Incident `106`
1. **Where:** `backend/app/services/verdict_governance_engine.py` (`VerdictGovernanceEngine.govern`, lines 412–571), `ais32_benchmark_service.py` (line 738), and `verdict_pipeline.py` (line 1529).
2. **Exact Mechanism:**
   - On `21614`, `15991`, and `10`, `rule_semantic_support != SUPPORTED`, so Step 2 of `govern()` routed via `MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED` -> `policy_verdict = ANALYST_REVIEW`. Because `proposed_norm ("TRUE_POSITIVE") != "ANALYST_REVIEW"`, Step 3 entered `REPLACE`.
   - On Incident `106`, `rule_semantic_support == SUPPORTED` (`supplied_event_rule_reproduction == SATISFIED`, `auth_needed == False`, `detection_objective_established is None`). Step 2 entered the Principle 15 branch (`line 451`) and assigned `policy_verdict = GovernedClassification("TRUE_POSITIVE")` **before** checking `is_invalid_llm`!
   - Step 3 (`line 471`) detected `is_invalid_llm == True` (`_truncated_output == True`), appended `"INVALID_OR_TRUNCATED_LLM_OUTPUT"`, and checked `if proposed_norm != policy_verdict.value:` (`"TRUE_POSITIVE" != "TRUE_POSITIVE"` -> `False`). Having no hard gate forcing `HOLD` / `REPLACE` on `is_invalid_llm`, execution fell through to `# ACCEPT` (`line 548`), returning `governance_action="ACCEPT"`, `governed_verdict="TRUE_POSITIVE"`, `publication_status="PUBLISHED"`.
   - Additionally, neither `ais32_benchmark_service.py` nor `verdict_pipeline.py` passed `validator_result`, `finish_reason`, `structured_check`, or `evidence_audit` into `VerdictGovernanceEngine.govern()`.

### RC-2 (P0 Metric Accounting Defect): `invalid_assessments_published == 0` Despite Invalid Publication
1. **Where:** `backend/app/services/ais32_benchmark_service.py` (`compute_governance_effectiveness`, line 1383).
2. **Exact Mechanism:** The check `if pub_stat == "PUBLISHED" and gov_v not in ("TRUE_POSITIVE", "FALSE_POSITIVE", "ANALYST_REVIEW"): invalid_published += 1` only caught invalid enum names. Publishing a `TRUE_POSITIVE` or `ANALYST_REVIEW` backed by `TRUNCATED_OUTPUT`, `INVALID_SCHEMA`, `INVALID_MODEL_OUTPUT`, `_truncated_output=True`, validator rejection, or dropped critical evidence counted `0` invalid publications. On Cycle 1, `106` was an **invalid definitive verdict published (`1`)**, bringing reconciled `invalid_definitive_verdicts_published = 1`.

### RC-3 (P0/P1 Completion Truncation): `4/6` Mode B Completions Exhausted `768`-Token Limit
1. **Where:** `verdict_pipeline.py` (line 990 down-capping `reserved_comp_tokens` to `768`), `universal_prompt_engine.py` (`_MODE_B_STRUCTURED_OUTPUT_CONTRACT` requiring 16 keys + nested 7-key `supporting_claims` arrays + duplicate `cited_evidence_ids`/`evidence_ids`), and `ais32_benchmark_service.py` (line 583 blind identical-`max_tokens` retry).
2. **Proven Baseline vs. Cycle 1 Evidence:**
   - In `AIS34-DEV-BASE-20261130` (`max_tokens=1024`, `enable_thinking=False`), all `5` completed Mode B runs (`21614`: `828`, `15991`: `815`, `15580`: `829`, `10`: `831`, `15657`: `728`) completed on attempt 1 with **`0` retries and `0` truncations**.
   - In `AIS34-DEV-CYCLE1-20261130` (`max_tokens=768`), `4/6` runs (`21614`, `15991`, `10`, `106`) exceeded `768` tokens, hit `finish_reason="length"`, and retried with the exact same `768`-token budget (`1536` total completion tokens per incident), reproducing identical truncation.
   - Mode B input wire tokens in Cycle 1 were `4,023–7,135` (`21614` was `7,135`, while Baseline compacted `21614` cleanly to `6,911 <= 7,168`).
