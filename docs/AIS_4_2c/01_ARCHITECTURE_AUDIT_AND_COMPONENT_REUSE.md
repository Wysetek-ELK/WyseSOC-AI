# AIS 4.2c — Existing Intelligence Architecture Audit & Component Reuse

## Audit Scope & Principles
AIS 4.2c consolidates and refactors Verdictum AI's AIS 4.2b components rather than rebuilding from scratch. No duplicate microservices, secondary databases, conversational agent meshes, or LLM runtime changes were introduced (`Qwen/Qwen3-14B-AWQ` on Server 2 Tesla T4 remains unchanged; Server 1 baseline SHA `f7620078dc9902c13f973044ffd953ddd4c00790`).

## Component-to-Agent Mapping

| Existing Component | Target 4-Agent Stage | Decision | Implementation Notes |
|---|---|---|---|
| `app/services/fortisiem_service.py` | `INGESTION_AND_AGENT_2_INVESTIGATE` | `REUSE_AND_REFACTOR` | Refactored empty-result probing to track HTTP 200 vs 403/404/406 vs DNS/network exceptions via 6-state taxonomy; zero fake EMPTY_UPSTREAM. |
| `app/services/ingestion_service.py` | `IMMEDIATE_EVIDENCE_PRESERVATION` | `CONSOLIDATE_WITH_PRESERVATION` | Triggers EvidencePreservationService.preserve_incident_evidence immediately post-ingestion & rule resolution. |
| `app/services/rule_intelligence_engine.py` | `AGENT_1_UNDERSTAND` | `REUSE` | Reused XML parser, AST extraction, DynamicRuleContract compilation, dependency extraction, without preliminary verdict. |
| `app/services/rule_mapping_service.py` | `AGENT_1_UNDERSTAND` | `REUSE` | Resolves authoritative rule_id and historical RuleVersion applicability cleanly. |
| `app/services/deterministic_evidence_engine.py` | `AGENT_2_AND_AGENT_3` | `REUSE` | Normalizes FortiSIEM UI/XML display names and canonical EV-* evidence records. |
| `app/services/dependency_resolution_service.py` | `AGENT_2_INVESTIGATE` | `REUSE` | Resolves Group@PH_SYS_* memberships and marks unresolved external groups honestly. |
| `app/services/organizational_context_service.py` | `AGENT_2_AND_AGENT_3` | `REUSE` | Strictly separates non-authorizing inventory (36 rows) from tenant-scoped EXPLICIT_AUTHORIZATION records. |
| `app/services/deterministic_rule_engine.py` | `AGENT_3_VERIFY` | `REUSE` | Verifies rule conditions, thresholds, correlation windows, and missing condition gaps deterministically. |
| `app/services/evidence_sufficiency_engine.py` | `AGENT_3_VERIFY` | `CONSOLIDATE_INTO_AGENT_3` | Feeds material vs immaterial completeness states into Agent 3 6-state verifier. |
| `app/services/universal_prompt_engine.py` | `AGENT_4_DYNAMIC_PROMPT_ENGINE` | `REFACTOR_AND_WRAP` | Preserves AIS42B-CANDIDATE path while exposing AIS42C-CANDIDATE DynamicPromptEngine integration & rule-instruction cache. |
| `app/services/model_provider/openai_compatible.py` | `AGENT_4_ANALYZE` | `REUSE_UNCHANGED` | Retains Qwen/Qwen3-14B-AWQ on Server 2 Tesla T4 and token overflow/lock controls. |
| `app/services/modular_verdict_validator.py` | `INDEPENDENT_VERDICT_GOVERNANCE` | `REUSE_AND_REFINE` | Adds use_ais42c precision fixes (non-material secondary field tolerance, POP3/IMAP auth, UDP/137 NetBIOS noise, domestic restricted ports, NO_LOGS operational stoppage, zero-byte deny) while preserving security controls. |
| `app/services/verdict_governance_engine.py` | `INDEPENDENT_VERDICT_GOVERNANCE` | `REUSE_AND_INSTRUMENT` | Adds non-benign conflict filter and ValidatorTransitionTracker. |
| `app/services/verdict_pipeline.py` | `INTELLIGENCE_ORCHESTRATOR` | `CONSOLIDATE_ROUTING` | Routes AIS42C-* profiles to FourAgentOrchestrator while keeping AIS42B-CANDIDATE reproducible rollback intact. |
| `app/services/ais32_benchmark_service.py` | `BENCHMARK_MODE_C` | `EXTEND_REUSING_LOCK` | Adds MODE_C (FOUR_AGENT) under existing sequential GPU execution lock. |
| `app/services/agents/*` | `FOUR_AGENT_ORCHESTRATION` | `NEW_MODULAR_CONSOLIDATION` | Thin modular orchestrator + 4 typed agents + DynamicPromptEngine within existing monolith (no separate microservices or LLMs). |

Machine-readable record: `docs/AIS_4_2c/AGENT_COMPONENT_MAPPING.json`.
