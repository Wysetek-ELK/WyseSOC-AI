# AIS 4.1 Cycle 4c — Implementation Summary & Cycle 4b Root-Cause Reconciliation

- **Task / Phase:** `VAI-58` (`AIS 4.1 Cycle 4c` — Phase 1 Pre-Checkpoint Engineering Closeout)
- **Model Constraint Preserved:** `Qwen/Qwen3-14B-AWQ` on Server 2 (`max_model_len=8192`, sequential `concurrency=1`; Server 2 untouched)
- **Stage Status:** `PRE_CHECKPOINT_COMPLETE` — Awaiting Server 1 UPLA deployment and human verification actions in [02_HUMAN_ACTION_REQUIRED.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/AIS_4_1/CYCLE4C/02_HUMAN_ACTION_REQUIRED.md) before executing full live DEV20 benchmark.

---

## 1. Cycle 4b Baseline Reconciliation (Verified Against Raw Evidence)

All 13 Cycle 4b baseline metrics were verified directly against `docs/AIS_4_1_CYCLE4B/raw_evidence/stage_c_dev20_eval.json`, `stage_d_final_dev20_eval.json` (run `AIS41-C4B-D-FINAL-20261204`), `org_context_pending_inventory.json`, and `reconciliation_package_blind_status.json`:

| Metric | Reported Cycle 4b | Verified Raw Evidence (`Stage D Final`) | Notes |
|---|---:|---:|---|
| FortiSIEM dependencies resolved | `20/20` | `20/20` (`MATCH`) | All DEV20 required `Group@` dependencies resolved & verified |
| Deterministic rule satisfaction | `13/20` | `13/20` (`MATCH`) | 3 `INSUFFICIENT_EVIDENCE` (`18988`, `8562`, `12942`), 4 `UNSUPPORTED_RULE` (`12440`, `13445`, `18092`, `21614`) |
| Validated selective accuracy | `85.71%` | `85.71%` (`6/7`) (`MATCH`) | `1 TP, 5 TN, 1 FP (155), 0 FN` across 18 decisive-GT items |
| Raw LLM selective accuracy | `77.78%` | `77.78%` (`7/9`) (`MATCH`) | `1 TP, 6 TN, 2 FP (155, 12331), 0 FN` across `9/18` (`50.0%`) |
| Binary decision coverage (Validated) | `38.89%` | `38.89%` (`7/18`) (`MATCH`) | Declined `-1` TN (`21614`) and gained `+1` FP (`155`) vs Stage C |
| TP recall (Validated) | `33.33%` | `33.33%` (`1/3`) (`MATCH`) | `1/3` (`5594` TP; `109` & `12331` abstained/wrong) |
| FP recall (Validated) | `33.33%` | `33.33%` (`5/15`) (`MATCH`) | `5/15` (`6901`, `4317`, `22284`, `5530`, `6562`) |
| Evidence grounding | `85%` | `0.85` (`MATCH`) | 17/20 incidents had zero unsupported claims after Stage D `FACT-DIST-*` fix |
| Final JSON validity | `100%` | `100%` (`20/20`) (`MATCH`) | First-attempt valid `100%` (`0` retries needed) |
| Context overflow | `0` | `0` (`MATCH`) | Peak single prompt `7,394 / 8,192` tokens |
| Organizational context approval | `0/27` | `0/27` (`MATCH`) | `27` `PENDING` (`7 INTERNAL_IP_RANGE`, `20 ASSET_INVENTORY`) |
| GT-3 certification | `0/20` | `0/20` (`MATCH`) | All `20/20` at `GT2_SINGLE_REVIEW`; `4` open owner discrepancies |
| Automated binary publication coverage | `0%` | `0/18` (`0%`) (`MATCH`) | `16 ANALYST_REVIEW` (`PUBLISHED` non-binary) + `4 NOT_ISSUED` (`HOLD`) |

---

## 2. Exact Root Cause of Stage C (`100%`) -> Stage D (`85.71%`) Regression (`42ec4c6a`)

Comparing `stage_c_dev20_eval.json` (`7/7` validated selective accuracy = `100.0%`, `38.89%` coverage) against `stage_d_final_dev20_eval.json` (`6/7` = `85.71%`, `38.89%` coverage) and inspecting `git show 42ec4c6a` identified two interacting causes:

1. **Incident `155` (`DNS_SECURITY`) Grounding Promotion of an Unverified `TRUE_POSITIVE` (`+1 FP`):**
   - In Stage C, `155`'s raw LLM verdict was already `TRUE_POSITIVE`, but `ModelClaimExtractor` rejected `FACT-DIST-DEST-COUNTRIES` due to `resolve_canonical_fields` field mismatch, causing `ModularVerdictValidator` to reject `155` -> `REQUIRES_ATTENTION`.
   - In Stage D (`42ec4c6a`), prefix-stripping (`network_destination_country` -> `destination_country_distribution`) grounded `155`'s claims (`0.0 -> 1.0`), and because `ModularVerdictValidator` had no `DNS_SECURITY` authorization/threat-intel guard (unlike `CONFIGURATION_MONITORING`, `DATA_TRANSFER`, and `NETWORK_RECONNAISSANCE`), the unverified DNS query was validated as `TRUE_POSITIVE`.
2. **Incident `21614` (`OPERATIONAL_MONITORING`) False `"dropped"` Security-Action Rejection (`-1 TN`):**
   - In Stage C, `21614` was `FALSE_POSITIVE` (`VALIDATED`).
   - In Stage D, after prompt/dependency adjustments, the LLM described the EPS metric decrease (`37.98 -> 6.96`) using `"EPS dropped to 6.96"` on `EV-21614-...-telemetry_events_per_sec`.
   - `ModelClaimExtractor` (`sec_action_keywords` line 551) treated the bare substring `"dropped"` as an EDR/firewall enforcement action (`UNSUPPORTED_PREDICATE`), turning `21614` from `FALSE_POSITIVE` -> `REQUIRES_ATTENTION`.

Both historical comparison profiles are explicitly preserved (`AIS41-C4B-STAGEC` and `AIS41-C4B-CANDIDATE`), while all calibrated Cycle 4c behavior runs under `AIS41-C4C-CANDIDATE`.

---

## 3. Cycle 4c Phase 1 Engineering Deliverables

1. **Blind GT-3 Review Workflow Inside Agent Intelligence Studio (no new screens):**
   - Embedded compact `GroundTruthCertificationPanel` inside `Review Incidents` tab toggle (`Blind GT-3 Cohort Certification`), supporting all 5 review statuses (`Pending Review`, `In Review`, `Certified`, `Disputed`, `Insufficient Evidence`), deterministic rule evaluation, dependency memberships, unresolved questions, tenant-scoped verified organizational context, and immutable SHA-256 reviewer audit history (`detail.revisions`) with strict blind isolation.
2. **Organizational Intelligence Verification Workflow & UI Architecture Correction:**
   - Exposed all 22 supported context categories (`ALL_SUPPORTED_CONTEXT_TYPES`) in UI & `/api/ais32/org-context/types`, added `Approve` / `Reject` / `Mark Unknown` (`UNKNOWN`) decisions, `PATCH /api/ais32/org-context/{id}` editing (automatically reverting `APPROVED` records to `PENDING/PROPOSED`), and full provenance/validity/scope inspection.
   - **UI Architecture Correction (Cycle 4c Continuation):** Moved the Verified Organizational Context Registry out of individual rule workspaces onto the main **Agent Intelligence Studio** landing page as a dedicated **Organizational Intelligence** tab (`/agent-intelligence-studio?tab=organizational_intelligence`), accessible without selecting any FortiSIEM rule, with tenant selection (`available_tenants` + strict non-admin isolation), inline record create/edit, verification status, approval controls, and `AuditLog` (`resource_type=ORGANIZATIONAL_CONTEXT`) audit history. Individual rule workspaces now show only rule-relevant organizational context and a direct link to the centralized registry.
3. **FortiSIEM Telemetry Completeness Fix (`fortisiem_service.py`):**
   - Fixed `acquire_complete_incident_events_snapshot()` so `eventQuery` window backfill executes whenever `triggeringEvents` returns `0` events (aged-out `8562`/`12942`), `>= 100` events (SIEM cap `18988`), or `< source_reported_count`, raising `<PageSize>` limit up to `500` and total pagination up to `2000` with explicit retention diagnostics (`frozen_db_mutated=False`).
4. **Deterministic Rule Engine Expansion (`deterministic_rule_engine.py`):**
   - Added statistical baseline parsing & evaluation (`12440`, `13445`, `21614`: `STAT_AVG`/`STAT_STDDEV`/`Z_SCORE`/`RATIO`/min observations) and cross-subpattern evaluation (`18092`: `SubPattern`, `OPERATOR AND/OR/FOLLOWED_BY`, `GlobalConstr` joins) inside `execute_rule(...)` while preserving `classify_rule_support()` compatibility and classifying missing baselines strictly as `INSUFFICIENT_EVIDENCE` (never fabricated).
   - Fixed `_resolve_event_attr()` so `None` optional Pydantic fields fall through to `raw_attributes`.
5. **Verdict Intelligence Calibration & Publication Blockers:**
   - Fixed `"dropped"` metric-rate false rejection and added `bytes_out_total`/`bytes_in_total` aggregate mapping in `ModelClaimExtractor`.
   - Added `UNIVERSAL_NEUTRAL_POLICY_AIS41_C4C` and `ModularVerdictValidator` `DNS_SECURITY` authorization/threat-intel guard (`155`) plus refined `DATA_TRANSFER` (`10548`/`12058`), `NETWORK_RECONNAISSANCE`, and `OPERATIONAL_MONITORING` reasoning.
   - Passed `candidate_profile` + `rule_id` into `VerdictGovernanceEngine.govern()` (unblocking `WEB_FILTER_POLICY` `6562/5530/22284`), extracted explicit XML `creationTime`/`lastModified`/`effectiveFrom` where present, and added Admin-only immutable rule-version verification endpoints (`POST /api/rules/{id}/versions/{vid}/verify-effective` & `POST /api/rules/versions/verify-effective`).
