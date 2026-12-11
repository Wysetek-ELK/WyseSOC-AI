# AIS 4.2c — Four-Agent Intelligence Architecture

Canonical principle: **Understand → Investigate → Verify → Analyze → Govern → Publish**.

## Target Execution Flow
1. **Incident Ingestion & Immediate Preservation** (`IngestionService` + `EvidencePreservationService`): Persists `evidence_preservation_snapshots` immediately on ingest, keyed by `(customer, fortisiem_incident_id, snapshot_sha256)`.
2. **Intelligence Orchestrator** (`FourAgentOrchestrator`, `backend/app/services/agents/orchestrator.py`): Enforces `asyncio.Semaphore(4)` bounded concurrency, strict tenant isolation, stage telemetry, bounded retry/query budgets, and durable `FourAgentInvestigationTrace` persistence (`Alembic 025`).
3. **Agent 1 — UNDERSTAND** (`AgentUnderstand`, deterministic): Extracts rule identity, historical `RuleVersion`, AST/`DynamicRuleContract`, dependencies, investigation tools, and verdict criteria with **no preliminary verdict** (`ConfigDict(extra="forbid")`).
4. **Agent 2 — INVESTIGATE** (`AgentInvestigate`, tool-driven): Executes investigation plan across preserved raw events, `DeterministicEvidenceNormalizer`, `DependencyResolutionService`, tenant-scoped `OrganizationalContextService`, and `FortiSIEMService` read-only recovery.
5. **Agent 3 — VERIFY** (`AgentVerify`, deterministic): Verifies 11 dimensions and classifies each evidence domain across 6 states (`VERIFIED`, `PARTIALLY_VERIFIED`, `MISSING`, `CONFLICTING`, `UNAVAILABLE`, `NOT_APPLICABLE`), emitting targeted bounded `EvidenceAcquisitionRequest` loops to Agent 2 when mandatory gaps exist.
6. **Agent 4 — ANALYZE & Dynamic Prompt Engine** (`AgentAnalyze` + `DynamicPromptEngine`): Assembles versioned global instructions + cached rule-level instructions (`(rule_id, rule_version, contract_hash, prompt_version)`) + tenant-scoped verified context + untrusted SIEM evidence isolation, executing single-pass LLM reasoning on `Qwen/Qwen3-14B-AWQ`.
7. **Independent Verdict Governance** (`ModularVerdictValidator` + `VerdictGovernanceEngine` + `ValidatorTransitionTracker`): Independently validates claims, evidence citations, authorization validity, and publication eligibility (`operational_publication_enabled=False` enforced).

## Baseline Rollback Preservation
- `AIS42B-CANDIDATE` retains the AIS 4.2b path via `verdict_pipeline.run_shared_verdict_pipeline`; `AIS42C-CANDIDATE` routes into `FourAgentOrchestrator.execute`.
