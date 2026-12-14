# Current Verdictum AI Architecture — AIS 4.2h Snapshot

- **Architecture Verification Status:** `NO ARCHITECTURAL TOPOLOGY OR DB SCHEMA CHANGE — VERIFIED` (`python scripts/validate_architecture_docs.py` passed on canonical `docs/architecture/CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md`)
- **Deployed Server 1 SHA:** `c71186b683c116092703bced48a185a96d3747e7`
- **Database Schema:** PostgreSQL, Alembic head `026_ais42d_contract_intelligence_and_manual_actions` (unchanged)
- **Inference Model:** `Qwen/Qwen3-14B-AWQ` on Server 2 (`verdictum-cortex-01`, `max_model_len=8192`, unchanged)

---

## 1. Preserved Core Architecture

Verdictum AI retains the two-server native Linux topology (`verdictum-core-01` application/DB/Redis + `verdictum-cortex-01` vLLM GPU) and the **Four-Agent Intelligence Pipeline** (`Understand -> Investigate -> Verify -> Analyze -> Independent Verdict Governance`), with `operational_verdict_publication_enabled=False` and protected cohorts (`AIS_4_2_INDEPENDENT_HOLDOUT`, `AIS_3_3_PILOT_COHORT`) isolated from LLM evaluation.

## 2. Additive AIS 4.2h Behavioral & Workflow Refinements (No Structural Change)

1. **Preserved Evidence Snapshot Reuse (`AgentInvestigate`, `AgentVerify`, `DynamicPromptEngine`, `UniversalPromptEngine`, `FourAgentOrchestrator`):** When `incident_events` has 0 rows locally, `AgentInvestigate` now loads verified `raw_events_json` from the latest non-empty immutable `EvidencePreservationSnapshot` and propagates `raw_events_override` cleanly through canonicalization, verification, prompt composition, and validation — preventing re-overwriting recovered SIEM evidence with empty snapshots.
2. **Default `MODE_C` Candidate Profile Consistency (`AIS32BenchmarkService`, `FourAgentOrchestrator`, `VerdictGovernanceEngine`):** Eliminated accidental `None` -> legacy fallback mismatches by defaulting `MODE_C` runs cleanly to `AIS42H-CANDIDATE`.
3. **FortiSIEM Capability Diagnostics & Pub Endpoints (`FortiSIEMService`, `GET/POST /api/fortisiem/diagnostics`):** Added bounded read-only capability probing distinguishing `404` / `400` / `406` / `403` root causes, async `/pub/incident/triggeringEvents/start -> /progress -> /result`, and JSON `Accept` negotiation.
4. **Priority Certification, Assisted Authorization & Manual Action Center APIs/UI:** Added `/contracts/priority-queue`, `/contracts/eligible-selection`, mandatory `review_notes` enforcement, epistemic distinction & overlap detection in `build_authorization_review_queue`, and 5-bucket workflow classification in `ManualActionCenterService`.
