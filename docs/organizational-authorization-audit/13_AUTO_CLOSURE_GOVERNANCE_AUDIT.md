# 13 — Automatic Incident Closure Governance Audit

This audit determines whether an Organizational Authorization record can directly or indirectly trigger autonomous incident closure in Verdictum AI / FortiSIEM.

---

## 1. Existing Governance Controls Inspected

1. **AIS 3.2 / 4.2 Verdict Pipeline Lock ([`verdict_trustworthiness_engine.py:379-387`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/verdict_trustworthiness_engine.py#L379-L387)):**
   ```python
   "automation_eligibility": "DISABLED_AIS32_ADVISORY_ONLY",
   "auto_incident_closure_allowed": False,
   "autonomous_remediation_allowed": False,
   ```
   Every verdict emitted by `run_verdict_pipeline` and `FourAgentOrchestrator` is strictly **advisory**; no AI verdict path invokes `close_incident_in_fortisiem`.

2. **Isolated Automation Execution Path ([`rule_learning.py:768-799`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/rule_learning.py#L768-L799)):**
   - The only API endpoint invoking `AutomationGovernor.execute_governed_incident_decision` defaults `dry_run=True` and restricts `dry_run=False` to `Administrator` or `SOC_Manager` (line 780).

3. **12 Mandatory Fail-Closed Barriers ([`automation_governor.py:29-208`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/automation_governor.py#L29-L208)):**
   Live closure in [`FortiSIEMService.close_incident_in_fortisiem`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/fortisiem_service.py#L3256) requires **all 12 barriers** to pass:
   - B1: `global_kill_switch == False`
   - B2: `RuleLearningProfile.lifecycle_stage in ("CONTROLLED_PRODUCTION", "MONITORING")`
   - B3: Active `ProductionAutomationPolicy` (`is_enabled=True`, `emergency_disable=False`)
   - B4: `validated_verdict == "FALSE_POSITIVE"`
   - B5: `has_contradictions == False`
   - B6: `trust_score >= policy.min_trust_score` (default `8`)
   - B7: Empirical metrics `fp_precision >= 0.99`, `empirical_accuracy >= 0.95`, `wilson_lower_bound >= 0.96`, `critical_missed_tp == 0`
   - B8: No active human `Investigation` (`ASSIGNED`, `IN_PROGRESS`, `REVIEWED`, `DISPUTED`)
   - B9: Daily closure budget (`current_day_closure_count < daily_closure_limit`)
   - B10: Strict tenant match (`incident.customer == customer`)
   - B11: Rule AI execution not suspended (`ai_execution_suspended == False`) & matches `active_version_id`
   - B12: Idempotency check (`IncidentAutomationAudit` not already closed)

---

## 2. Indirect Bypass & Confidence/Learning Analysis

| Question | Assessment | Supporting Code Evidence |
|---|---|---|
| Can an org authorization record **directly** close an incident? | **No** | `OrganizationalContextService` has zero calls to `AutomationGovernor` or `FortiSIEMService.close_incident_in_fortisiem`; `verdict_pipeline` outputs `auto_incident_closure_allowed=False`. |
| Can org authorization **alone** mark a verdict `FALSE_POSITIVE`? | **YES — in Governance (`FND-09`)** | `VerdictGovernanceEngine.govern:503-505` sets `policy_verdict = GovernedClassification.FALSE_POSITIVE` (`VERIFIED_LEGITIMATE_EXCEPTION`) whenever `authorizes_activity=True` (though in `ModularVerdictValidator` line 1211/1425+ a `FALSE_POSITIVE` still requires at least `min_grounded_claims_for_decisive` in validator if validator runs independently). |
| Can org authorization bypass an `INSUFFICIENT_EVIDENCE` condition? | **YES — Partially** | On `DATA_TRANSFER`, `DNS_SECURITY`, `NETWORK_RECONNAISSANCE`, `CONFIGURATION_MONITORING`, `EvidenceSufficiencyEngine` marks `authorization_state="VERIFIED_AUTHORIZED"`, clearing `AUTHORIZATION_GAP` blockers (`lines 686-724`). Core telemetry (`MISSING_CORE_FIELD`) still blocks. |
| Can org authorization push confidence/trust above governance gates? | **Contributes Indirectly** | In `VerdictTrustworthinessEngine:342-377`, `authorization_state="VERIFIED_AUTHORIZED"` removes the authorization penalty in `calibrate_verdict_confidence`. However, `trust_score` for uncalibrated rules (`<30` samples) is hard-capped at `min(6, ordinal)` (`line 237`), keeping it **below Barrier 6 (`>= 8`)** until 30+ verified historical samples exist! |
| Can it contaminate `RuleLearningProfile` / institutional memory? | **Indirect Risk Only** | `RuleLearningService` updates empirical accuracy strictly from **human review outcomes** (`record_human_review_outcome`, `rule_learning_service.py:479`), not directly from raw org-context records or unreviewed AI verdicts. However, if human analysts rubber-stamp AI `FALSE_POSITIVE` verdicts produced via `FND-09` (`VERIFIED_LEGITIMATE_EXCEPTION`), `fp_precision` / sample count rises without recording whether the FP depended on an unscoped org exception! |

**Conclusion:** Autonomous closure cannot happen directly today while operational publication / `CONTROLLED_PRODUCTION` policies remain disabled. However, fixing `FND-07` and `FND-09` and requiring Barrier verification of authorization scope (when an FP depends on org context) before `AutomationGovernor` ever permits live closure is required before enabling production auto-closure.
