# 05 — Organizational Intelligence 4-Level Trust Model Audit

This report audits strict separation across the four epistemic intelligence tiers in source code.

---

## 1. Epistemic Classification Logic Inspected

In [`OrganizationalContextService`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L600-L661):
- **Level 1 (`VERIFIED_INVENTORY`):** `INTERNAL_IP_RANGE`, `ASSET_INVENTORY`, `CRITICAL_ASSET`, `SERVER_CLASSIFICATION`, `NETWORK_ZONE`, `DEVICE_OWNERSHIP`, `ISP_TELECOM_INFRASTRUCTURE`, plus records with `metadata_json.grants_authorization == False` outside `_AUTH_ELIGIBLE_CONTEXT_TYPES`. Excluded from granting authorization by `_NON_AUTHORIZING_INFRA_TYPES` (lines 93–103) and line 819 (`ctype_u not in _NON_AUTHORIZING_INFRA_TYPES`).
- **Level 2 (`OBSERVED_ACTIVITY`):** Telemetry-only or `source_system == "OBSERVED_ACTIVITY_ONLY"`, fallback for `SERVICE_ACCOUNT` / `AUTOMATED_PROCESS` without `allowed_rules` / `allowed_activities`, and cohort discovery `missing_manual_context_required` items (`COHORT_GAP_DISCOVERY`). Cannot authorize activity (line 818).
- **Level 3 (`CONFIGURED_TECHNICAL_PERMISSION`):** Specifically `SECURITY_POLICY` (line 615). Excluded from `_AUTH_ELIGIBLE_CONTEXT_TYPES`, classified as `DESCRIPTIVE_INTELLIGENCE` (line 651), and UI modal explicitly warns approving it records policy visibility only (`Ais32IntelligencePanel.tsx:2691`).
- **Level 4 (`EXPLICIT_AUTHORIZATION`):** The 16 types in `_AUTH_ELIGIBLE_CONTEXT_TYPES` (lines 73–90), plus conditional promotion of `SERVICE_ACCOUNT` and `AUTOMATED_PROCESS` when `metadata_json` contains `allowed_rules` or `allowed_activities` (lines 626–630, 812–823).

---

## 2. Verification of Trust-Promotion Prohibitions

| Threat / Forbidden Promotion | Source Code Status | Exact Evidence & Caveats |
|---|---|---|
| Internal RFC1918 IP automatically treated as trusted/authorized? | **Blocked (Enforced)** | `INTERNAL_IP_RANGE` is in `_NON_AUTHORIZING_INFRA_TYPES` (line 94); `ModularVerdictValidator` lines 1316–1337 actively reject `"internal ip so it is benign"` and `"rfc1918 so it is benign"` with `UNSAFE_FP_ASSUMPTION`. |
| Repeated SIEM activity automatically treated as legitimate? | **Blocked (Enforced)** | Discovery sets `approval_status="PENDING"`, `verification_status="PROPOSED"`, `auto_approve=False` (lines 1349–1350). |
| Firewall allow permission treated as business authorization? | **Blocked in `resolve_relevant_context` / Partially Vulnerable in LLM Prompt** | `SECURITY_POLICY` returns `grants_authorization=False` (`resolve_relevant_context:818`), and UI/queue mark it `TECHNICAL_PERMISSION_ONLY`. *Caveat (`FND-04`):* Approved `SECURITY_POLICY` records are still passed into `matched_records` and prompts if `SECURITY_POLICY` is in `allowed_context_types`. |
| AI-generated recommendations can become verified authorization? | **Blocked (Enforced)** | `create_context_record` / `discover_proposed_context_for_cohort` reject verdict sources (`ANALYST_VERDICT`, `GROUND_TRUTH`, `HOLDOUT`, `BENCHMARK_LABEL`, line 293); LLM outputs never write to `OrganizationalContextRecord`. |
| Historical FP verdicts become organizational authorization? | **Blocked (with Regex Caveat)** | Line 293 rejects `source_system` tokens `ANALYST_VERDICT`, `GROUND_TRUTH`, `HOLDOUT`, `BENCHMARK_LABEL`. *Minor gap:* arbitrary custom `source_system` strings like `"PAST_CLOSED_INCIDENTS"` are not blocked. |
| Lower-trust intelligence auto-promoted to Level 4? | **Blocked — EXCEPT Conditional Key & Evidence Bypass (`FND-03`)** | (1) Adding `"allowed_rules": ["*"]` inside `metadata_json` of a `SERVICE_ACCOUNT` or `AUTOMATED_PROCESS` record promotes it from `OBSERVED_ACTIVITY`/`DESCRIPTIVE_INTELLIGENCE` into `EXPLICIT_AUTHORIZATION` (`grants_authorization=True` at line 814)! (2) `PATCH /org-context/{id}` correctly reverts an `APPROVED` record to `PENDING`/`PROPOSED` (`update_record:511-515`), **but** an Admin submitting `POST /org-context` (`auto_approve=True`) directly creates an `APPROVED` Level-4 record without supporting evidence (`FND-03`). |

---

## 3. Finding: Epistemic Gate Defect in Creation & Dual Classification Methods

1. **`classify_epistemic_category` vs `classify_authorization_classification` (`FND-13`):** Two separate static classifiers exist (lines 600–661). For example, `SECURITY_POLICY` returns `"CONFIGURED_TECHNICAL_PERMISSION"` in the first and `"DESCRIPTIVE_INTELLIGENCE"` in the second, while `SERVICE_ACCOUNT` without `allowed_rules` returns `"OBSERVED_ACTIVITY"` in the first vs `"DESCRIPTIVE_INTELLIGENCE"` in the second. Because `approve_or_revoke_record` (line 388) and `batch_decide_records` (line 1756) check `classify_authorization_classification`, while `build_authorization_review_queue` and `ManualActionCenterService._is_scope_authorized` check both, subtle divergence is possible.
2. **Evidence-Free Approval of `EXPLICIT_AUTHORIZATION` (`FND-03`):** Even a newly created Level-4 `AUTHORIZED_SCANNER` record with `source_system="MANUAL_ADMIN"` and zero evidence can be `APPROVED` immediately (`create_context_record(..., auto_approve=True)` or `approve_or_revoke_record(..., action="APPROVE")`)—undermining the Level-4 guarantee that explicit authorization requires authoritative external proof.
