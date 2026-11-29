# Verdictum AI — Architecture Changelog

## AIS 3.2b (2026-11-29)

- **Architecture Before Change:** AIS 3.2a (`82c06ab`) deployed deterministic normalization, 3VL correlation, `VerifiedIntelligencePackage`, `VerdictGovernanceEngine`, and `/api/ais32` Mode A/B/C endpoints, with live GPU benchmarking blocked on Server 1 Admin authentication and no canonical living architecture document in the Kanban Board.
- **Architecture After Change:**
  - `DeterministicEvidenceNormalizer` recognizes FortiSIEM parser-verified `Event Type` (`Event Parse Status == 1` or `Event Parser Name`), preserving `UNVERIFIED` for unmapped raw logs (e.g. FortiGate `FTNT-FGT-100001001`).
  - `DeterministicRuleEngine` parses `"in any N second time window"`, resolves aliased `raw_attributes` keys (`_resolve_event_attr`), uses `event_receive_timestamp_ms` fallback, and prevents `UNKNOWN` windows from collapsing to `NOT_SATISFIED`.
  - `VerdictGovernanceEngine` enforces Principle 15: when `supplied_event_rule_reproduction == SATISFIED` and `detection_objective_established is None`, grounded LLM `FALSE_POSITIVE` / `TRUE_POSITIVE` / `ANALYST_REVIEW` classifications are governed on claim validity rather than forced to `TRUE_POSITIVE`.
  - `UniversalPromptEngine` adds multi-step deterministic compaction (deduplicating repeated identical event fields and summarizing excess timestamps to min/max) eliminating `CONTEXT_OVERFLOW` across all 20 `AIS_2_6E_FROZEN_20` incidents.
  - `AIS32BenchmarkService.evaluate_run()` resolves ground truth across `GT3` -> locked `GT2` -> `GT1_HISTORICAL_ONLY` with explicit provenance reporting.
  - `DeterministicCacheService` binds 12 inputs including contract, completeness, schema, prompt policy, and model config.
  - `Ais32IntelligencePanel` + `/api/ais32/overview` surface live model status, rule contract readiness, 3-way metrics (with explicit `Not measured` states), and acceptance status.
  - `deployment/scripts/rollback_server1.sh` & `verify_server1.sh` auto-resolve `/opt/wysesoc-ai` vs `/opt/ai-verdict`.
  - Canonical living architecture documentation created under `docs/architecture/` and synchronized with Backlog.md Kanban Board (`doc-9` + Kanban cards).
- **Security / DB / Cache Implications:** Zero new DB tables or migrations (remains at Alembic `020_ais32a_hybrid_governance`); 12-factor cache invalidation strengthened; `VAI-18` pre-existing test mismatches resolved without weakening security checks.
- **Known Limitations:** Live Server 1 -> Server 2 GPU benchmark requires authorized Server 1 Admin session + UPLA Gate 1/2 deployment of AIS 3.2b changes; all 51 rule contracts remain `PROVISIONAL`.

## AIS 3.2a (2026-11-29)
- Added deterministic evidence normalization (`3.2a.1`), exact integer ns math, 3VL AST correlation engine, immutable SHA-256 `VerifiedIntelligencePackage`, `ACCEPT`/`REPAIR`/`REPLACE`/`HOLD` governance, `ais32a_governance_decisions` (Migration `020`), and Mode A/B/C evaluation harness.

## Sentinel T2b (2026-11-28)
- Added context-aware token budgeting (`8192` vLLM ceiling), SSE streaming continuation, and PostgreSQL chat persistence (Migration `019`).

## AIS 3.2 (2026-11-28)
- Added 11 universal detection archetypes, `DynamicRuleContract` (`ais32_rule_contracts`), tenant-isolated `OrganizationalContextRecord` (`ais32_organizational_contexts`), and `ModularVerdictValidator` (Migration `018`).
