# AIS 4.2c — Dynamic Prompt Engine & Independent Verdict Governance

## Dynamic Prompt Engine (`v4.2c-four-agent`)
- Implemented in `backend/app/services/agents/dynamic_prompt_engine.py`, wrapping `UniversalPromptEngine.compose_prompt`.
- Caches reusable rule-level instructions in memory strictly by `(rule_id, rule_version, contract_hash, prompt_version)` — **never** caching tenant-specific organizational context or incident telemetry across tenants.
- Treats SIEM logs and external attributes explicitly as untrusted data; preserves `UniversalPromptEngine.is_ais42c` while retaining `AIS42B-CANDIDATE` prompt assembly unchanged.

## Independent Verdict Governance & Validator Refinements
- AIS 4.2b baseline H100 validator effectiveness: `+3` beneficial corrections (`10534`, `10402`, `1107`) vs `-4` harmful rejections (`13002`, `10425`, `2990`, `11055`), net `-1`, alongside `54` `AUTHORITATIVE_INPUT_CONFLICT` governance hits.
- AIS 4.2c refinements (`ModularVerdictValidator` + `VerdictGovernanceEngine` + `AgentAnalyze` with `use_ais42c`):
  - Derives canonical `EV-*` `supporting_claims` when omitted on verified grounded telemetry (e.g., MISP `13002` class).
  - Applies bounded tolerance for non-material secondary fields when `grounded_claims >= 1` and `not has_hallucinations` (`2990`/`11055` scan class).
  - Accepts single non-restricted outbound zero-byte firewall deny FPs cleanly (`10425` class).
  - Filters non-benign secondary conflicts cleanly before blocking clear detections and instruments `ValidatorTransitionTracker` for beneficial/harmful attribution.
  - Enforces `operational_publication_enabled=False`.
