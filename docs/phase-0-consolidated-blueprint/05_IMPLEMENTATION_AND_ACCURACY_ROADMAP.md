# 05 — Dependency-Driven Implementation & Verdict Accuracy Roadmap (Phase 0)

- **Document Role:** Consolidated phased implementation plan, revised AIS 4.2i scope, benchmark acceptance criteria, and readiness gates (STOPPING at Phase 0; implementation & deployment NOT authorized).
- **Authoritative Benchmark Baseline:** [LIVE_BENCHMARK_COMPARISON.json](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/ais_4_2h/LIVE_BENCHMARK_COMPARISON.json) (`AIS42H-H100-CERT` & `AIS42H-DEV20-FINAL`), [FINAL_ACCEPTANCE_REPORT.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/ais_4_2h/FINAL_ACCEPTANCE_REPORT.md).

---

## 1. Dependency-Driven Implementation Sequence

```mermaid
flowchart LR
    P1["PHASE 1\nCritical Governance\n(FND-01..04, FND-09, Impact Audit)"] --> P2["PHASE 2\nAuth Correctness & Env Profile\n(FND-06..08, 10..13, Migration)"]
    P2 --> P3["PHASE 3\nOperational Workflow & Simplified UI\n(FND-05, 06-UI, 15, 16, 3 Screens)"]
    P2 -->|"Governance & Evidence Gates Passed\n(May start before cosmetic UI)"| AIS42I["AIS 4.2i\nVerdict Accuracy Optimization\n(Validator Tuning & Recon Intelligence)"]
    P3 --> FINAL["FINAL PHASE\nLive Holdout, Regression, Scale & UPLA Gate 1/2"]
    AIS42I --> FINAL
```

### Phase Breakdown (Scope, Dependencies, Reuse, Acceptance, Rollback, Approvals)

| Phase | Scope & Findings Addressed | Dependencies | Reusable Components | Acceptance Criteria | Rollback Strategy | Required Human Approvals |
|---|---|---|---|---|---|---|
| **Phase 1 — Critical Governance Remediation** | `FND-01`, `FND-02`, `FND-03`, `FND-04`, `FND-09` (govern override); read-only DB impact & `OBS-01..03` checks; tenant & evidence safeguards | Phase 0 signoff; `OBS-02` null/DEFAULT user check | `ManualActionCenterService`, `tenant_scope.py`, `OrganizationalContextService`, `UniversalPromptEngine`, `VerdictGovernanceEngine` | 5 P0/Crit regression tests pass; zero cross-tenant bypass; zero un-evidenced `auto_approve`; delimited `<UNTRUSTED_ORG_CONTEXT_DATA>`; conflicting TI+auth escalates to `ANALYST_REVIEW`; auto-closure stays `False` | Feature-flag / git revert to `22777f3`; zero destructive DB migrations | Phase 1 Dev Start Approval; Admin review of `OBS-02` accounts & impact report |
| **Phase 2 — Authorization Correctness & Tenant Env Intelligence** | `FND-06` (backend), `FND-07`, `FND-08`, `FND-10`, `FND-11`, `FND-12`, `FND-13`; Tenant Environment Profile API/facade; generalized discovery; non-destructive record quarantine & shadow-mode validation | Phase 1 complete | `OrganizationalContextRecord`, `AuditService.log()`, `UniversalPromptEngine.extract_observed_entities`, `cache_service.py` | Atomic batch rollback test green; Pydantic scope & directional IP tests green; FSM + `expected_record_version` + EOD UTC tests green; CIDR `overlaps()` active; HMAC audit + trace version IDs verified; shadow-mode diff clean | Additive Alembic migration downgrade + shadow-mode toggle (`operational_verdict_publication_enabled=False`) | Schema/Migration Approval; Admin review of `QUARANTINE_CANDIDATE` records |
| **Phase 3 — Operational Workflow & UI Simplification** | `FND-05`, `FND-06` (UI modal routing), `FND-15` (maker-checker), `FND-16` (tenant audit); Guided Onboarding; 3 Simplified Screens (Customer Env, Action Center, Approved Activities); Role Nav (`SuperAdmin` fix); Rule Cert -> Action Center consolidation | Phase 2 APIs complete | `Sidebar.tsx`, `CompactDesignSystem.tsx`, `Ais32IntelligencePanel`, `ManualActionCenterPanel`, `RuleContractManagementPanel` | Playwright tests pass for 7-IP multi-entity onboarding, partial approval keeping 6 IPs open, unified modal, `SOC_Manager` tenant audit, and collapsed `Advanced Details` | Route/nav feature toggle reverting to Studio tabs without backend impact | UX/Product signoff & UAT acceptance |
| **AIS 4.2i — Revised Verdict Accuracy Optimization** | Address the 5 core accuracy pillars (see Sec. 2 below) across `MODE_C` DEV20 & H100 | Phase 1 + core Phase 2 (`FND-07`, `FND-08`, `FND-12`, `FND-13`) verified *(may run parallel to Phase 3 cosmetic UI)* | `ModularVerdictValidator`, `DynamicPromptEngine`, `AIS32BenchmarkService`, `EvidencePreservationSnapshot` | On H100 (`N=94` binary): Selective Acc `>= 90%`, Coverage `>= 70%`, Correct Yield `>= 63%`, TP Recall `>= 80%`, FP Recall `>= 80%`, `0` unsupported governed claims, `0` truncations, zero false-negative TI regressions | Revert prompt/validator profile (`AIS42I-CANDIDATE` -> `AIS42H-CANDIDATE`) | AIS 4.2i Launch Approval + Benchmark Gate Review |
| **Final Phase — Live Benchmark, UAT & Production Readiness** | Single-shot evaluation on frozen unseen `AIS_4_2_INDEPENDENT_HOLDOUT` (`150`); full `FND-14` regression suite; `10k -> 30k`/day load & latency test; UAT; UPLA Governance & Gate 1/2 | Phase 3 + AIS 4.2i gates passed; 6 `Group@` dependencies & P0 rule certifications resolved | `AIS32BenchmarkService`, `AutomationGovernor` (12 barriers), UPLA scripts | Unseen Holdout passes all accuracy/safety gates; `10k->30k` p95 latency & Celery backpressure pass; zero P0/P1 open security defects | UPLA Gate 2 verified backup + instant `operational_verdict_publication_enabled=False` kill switch | UPLA Gate 1 (GitHub Sync) + UPLA Gate 2 (Remote Deploy) + Explicit Prod Enablement Approval |

---

## 2. Revised AIS 4.2i Accuracy Scope & Benchmark Baseline

### Baseline Reference (`AIS 4.2h` Validated `MODE_C` — `LIVE_BENCHMARK_COMPARISON.json`)
- **DEV20 (`AIS42H-DEV20-FINAL`):** Selective Acc `100.0%` (`8/8`), Coverage `40.0%` (`8/20`), Yield `40.0%`, TP Recall `50.0%` (`1/2`), FP Recall `38.89%` (`7/18`), Mean Latency `65,951 ms`, Tokens `149,282`.
- **H100 (`AIS42H-H100-CERT`):** Raw Selective Acc `76.36%` (`42/55`) -> Validated Selective Acc `86.11%` (`31/36`), Coverage `38.30%` (`36/94`), Yield `32.98%` (`31/94`), TP Recall `31.03%` (`9/29`), FP Recall `33.85%` (`22/65`), Validator Rejection Rate `20.0%` (`19/95`, including `11` harmful rejections: `9` `NETWORK_RECONNAISSANCE` FPs `11055, 13960, 13218, 2990, 14175, 4470, 4660, 14205, 14217` + `14073` + `12450`), Mean Latency `66,869 ms`, Cumulative Tokens `717,695`.
- **Protected Unseen Cohorts:** `AIS_4_2_INDEPENDENT_HOLDOUT` (`150` incidents, `0` LLM exposures) and `AIS_3_3_PILOT_COHORT` (`40/40 GT0`, `0` exposures) remain **strictly unexposed** until Final Phase.

### Five AIS 4.2i Optimization Pillars (Deferred Until Phase 1 + Core Phase 2 Pass)
1. **Validator Over-Rejection Correction:** Fix `ModularVerdictValidator:605` so valid `NETWORK_RECONNAISSANCE` FPs (`9` incidents in H100) and substantiated `TRUE_POSITIVE`s are not falsely downgraded to `REQUIRES_ATTENTION`.
2. **Network Reconnaissance Intelligence:** Incorporate directional scanner scope, blocked vs. permitted flow patterns, and external/internal target differentiation cleanly without auto-approving unknown scanners.
3. **Evidence Utilization:** Leverage full `EvidencePreservationSnapshot` recovery (`98/100` H100 present) and unified `AgentInvestigate` entity extraction (`FND-12`: domains, processes, activities, `dst_ips`).
4. **Raw LLM Reasoning Accuracy:** Lift H100 raw selective accuracy (`76.36%`) via cleaner delimited context (`FND-04`), removal of blind FP prompt bias (`FND-09`), and sharper rule-contract guidance.
5. **Definitive Verdict Recovery:** Lift H100 validated coverage (`38.30% -> >= 70.0%`) strictly through evidence & validator accuracy — **never** by forcing abstentions or uncalibrated confidence thresholds.

### Mandatory Measurement Suite (17 Tracked Dimensions)
Every evaluation run from Phase 1 onward reports separately:
1. **Raw LLM Accuracy** (`raw_llm_verdict` vs GT)
2. **Validator Precision & Recall** (beneficial corrections vs harmful rejections)
3. **Validator Over-Rejection Rate** (valid raw verdicts wrongly downgraded)
4. **Final Governed Verdict Accuracy** (selective accuracy `C / DB`)
5. **TP Recall** (`TP / all_GT_TP`, gate `>= 80%`)
6. **FP Precision** (`TN / (TN + FN)`, gate `>= 95%`, zero uncalibrated confidence forcing)
7. **False-Negative Risk** (`FN / all_GT_TP` & critical missed TPs)
8. **Definitive Verdict Coverage** (`DB / B`, gate `>= 70%`)
9. **Abstention Correctness** (inconclusive escalation = `100%`; insufficient evidence never forced definitive)
10. **Evidence Sufficiency** (`0` unsupported claims in governed output)
11. **Authorization Matching Accuracy** (directional, temporal, scope-verified precision)
12. **Verdict Repeatability** (deterministic `temperature=0.0` consistency across repeated runs)
13. **Token Usage** (prompt/completion per incident, `0` truncations, `< 5,800` avg input target)
14. **Inference Latency** (`p50`/`p95` ms, `< 45s` p50 target)
15. **Manual Workload** (open `ManualActionItem` count & admin clicks per tenant onboarding)
16. **Tenant Isolation** (`0` cross-tenant leaks across API/cache/prompt/DB)
17. **Governance Compliance** (`100%` HMAC audit coverage, `operational_verdict_publication_enabled=False` until Final Gate)

---

## 3. Mandatory Regression Gate Checklist (`FND-14`)

All 10 core security & governance regression scenarios must pass in automated CI before AIS 4.2i or production promotion:
1. **Seven-entity partial approval (`FND-01`, `FND-05`):** Approving 1 IP retains the other 6 IPs in `OPEN` Action Center state.
2. **Missing & `DEFAULT` tenant assignments (`FND-02`):** Non-admin with `customer=None`/`"DEFAULT"` receives `403`; `SuperAdmin` matches `Administrator`.
3. **Evidence bypass (`FND-03`, `FND-06`):** `auto_approve=True`, 1-char placeholders, and non-`AUTO_DISCOVERY` empty-evidence approvals are rejected.
4. **Prompt injection (`FND-04`):** Malicious `context_value` triggers `detect_prompt_injection_signals` `HOLD`; safe values live strictly in `<UNTRUSTED_ORG_CONTEXT_DATA>` in `user_content`.
5. **Atomic batch rollback (`FND-06`):** Failure on item `k` in `batch_decide_records` rolls back items `1..k-1` completely.
6. **Directional authorization matching (`FND-07`):** Inbound attack targeting an authorized scanner IP does not match a `src_ips`-scoped scanner rule.
7. **Expired & revoked authorization (`FND-08`):** Direct re-approval of `REVOKED`/`REJECTED`/expired records fails; midnight EOD UTC preserves full-day validity.
8. **Historical applicability (`FND-08`):** Newly created post-incident authorization does not retroactively authorize earlier incidents when `historical_applicability=False` or `valid_from > incident_ts`.
9. **Authorized scanner + contradictory malicious evidence (`FND-09`):** Coexisting `ti_malicious` or EDR compromise escalates to `ANALYST_REVIEW`, never `FALSE_POSITIVE`.
10. **Unauthorized incident closure attempts (`FND-09`, `AutomationGovernor`):** Closure fails closed across all 12 barriers when disabled, unapproved, or when open authorization gaps remain.

---

## 4. Mandatory Stop Condition

**Phase 0 is strictly complete upon delivery of these five reports and `PHASE_0_CONSOLIDATED_BLUEPRINT_FINAL.zip`.**
- Implementation, database migrations, authorization approvals (`Task 4`), AIS 4.2i execution, auto-closure activation, and UPLA deployment are **NOT** started automatically and await explicit human authorization.
