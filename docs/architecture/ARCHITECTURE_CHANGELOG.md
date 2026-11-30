# Verdictum AI — Architecture Changelog

## VAI-32 (2026-11-30 — Password Change & User Account Management UI/API)

- **Status:** `NO ARCHITECTURAL CHANGE — VERIFIED` (Zero intelligence pipeline, DB schema, caching, or infrastructure architecture changes).
- **Summary:** Added self-service `POST /api/auth/change-password` (`PASSWORD_CHANGED` audit event), hardened `PATCH /api/users/{user_id}` (duplicate-email, self-lockout, last-active-admin guards, and `customer` field updates), added `<ChangePasswordModal />` in `Header.tsx`, and added Reset Password, Edit Account, and Activate/Deactivate controls in `governance-access/page.tsx`.

## AIS 3.3a (2026-11-29 — Production Intelligence Readiness, Hardening & Human Checkpoint)

- **Architecture Before Change:** AIS 3.3 (`a0a0984`) was deployed to Server 1 via `upla-20261129-083129-9b9b81`, unifying `UniversalPromptEngine.compose_prompt(MODE_B)`, `classify_rule_support()`, native XML parsing, org context scoping, and `AIS_3_3_PILOT_COHORT` APIs, but lacked DTD/XXE/size rejection in `import_authoritative_rule_bundle`, lacked stale contract invalidation when `rule_definition_hash` changes, lacked `REJECT`/`REQUEST_CORRECTION`/history in the Contract Inspector, and did not expose org-context/GT-3 readiness or gate live AIS 3.3 execution on readiness.
- **Architecture After Change:**
  - `fortisiem_service.py` & `schemas/fortisiem.py` enforce `_validate_safe_xml_payload()` (rejecting `<!DOCTYPE`/`<!ENTITY`/`<!ELEMENT`/`<!ATTLIST`, null bytes, and >10 MB payloads) before XML parsing.
  - `rule_intelligence_engine.py` & `dynamic_rule_contract.py` invalidate stale `APPROVED` contracts back to `PROVISIONAL` when `rule_definition_hash` drifts, and support `APPROVE`/`REJECT`/`REQUEST_CORRECTION` plus `/api/ais32/contracts/{rule_identifier}/history`.
  - `ais32_benchmark_service.py` & `ais32_intelligence.py` expose authoritative `org_context_readiness`, `pilot_certification_readiness`, and `ready_for_final_benchmark` in `/api/ais32/overview`, and enforce `get_ais33_benchmark_readiness()` inside `execute_mode_run()` for live AIS 3.3 cohorts.
  - `Ais32IntelligencePanel.tsx` & `api.ts` render compact backend-driven readiness strips, contract authoritative definitions, Reject/Request Fix controls, and certification history.
- **Security / DB / Cache Implications:** Zero schema migrations (`020_ais32a_hybrid_governance`); `106/106` tests across 18 backend suites, `19/19` frontend suites, and `32/32` Next.js build routes verified passing (`test_fortisiem_continuous_sync.py::test_ai_verdict_service_direct` remains pre-existing failure on `DRAFT_NOT_APPROVED`).
- **Known Limitations / Pending Human Gates:** Server 1 (`a0a0984`) is live and healthy (`/api/health` + Nginx UI routes verified), while AIS 3.3a targeted code fixes await UPLA Gate 1/2 approval to deploy, and Server 1 operational onboarding (44 rule XML exports, contract approvals, org context, blind GT-3 certification, and threshold approval) remains at `HUMAN_ACTION_REQUIRED`.

## AIS 3.3 (2026-11-29 — Core Intelligence Closeout Prep / Awaiting Human Gates)

- **Architecture Before Change:** AIS 3.2b (`0c81b12`) ran Benchmark Mode B through `UniversalPromptEngine.compose_prompt` while Production live triage (`verdict_pipeline.py`) compiled prompts via `PolicyCompilerService`, skipped `ModularVerdictValidator` on CS/Prisma rules, exhibited a 3-vs-4 executable rule discrepancy between `/overview` and detailed inventory, lacked FortiSIEM `<PatternClause><SubPattern>` XML parsing and bulk rule XML ingestion, lacked scope/temporal enforcement and D2 categories in `OrganizationalContextService`, collapsed `D/N` vs `DB/B` denominators in `ACCURACY_METRICS.json`, and had no isolated 20–40 incident unseen pilot cohort builder.
- **Architecture After Change:**
  - `verdict_pipeline.py` now routes hybrid inference through `UniversalPromptEngine.compose_prompt(mode="MODE_B")` with uniform `prioritize_evidence_records` ordering prior to `IntelligencePackageBuilder.build_package` and uniform `ModularVerdictValidator.validate()`, while `OpenAICompatibleProvider.build_system_instruction()` preserves Section 10 canonical prompts verbatim (verified bit-for-bit in `test_production_and_benchmark_canonical_request_parity`).
  - `deterministic_rule_engine.py` centralizes `has_executable_rule_syntax()` and 8-state `classify_rule_support()` across `IntelligencePackageBuilder` and `/api/ais32/overview`, supports bare predicate filter expressions cleanly without breaking SQL/SELECT stubs, and eliminates the 3-vs-4 discrepancy.
  - `fortisiem_service.py` adds native FortiSIEM `<Rule><PatternClause><SubPattern>` XML parsing, preserves authoritative `pattern_logic` during `sync_all_rules_from_siem(fetch_definitions=True)`, and exposes bulk XML import via `POST /api/fortisiem/import-rules-bundle`.
  - `organizational_context_service.py` enforces scope restrictions (`allowed_hosts`, `allowed_users`, `allowed_rules`, `allowed_ips`, `requires_change_ticket`), `incident_timestamp` temporal bounds, 4 extended D2 categories (`PROHIBITED_SOFTWARE`, `SECURITY_POLICY`, `TRUSTED_INTEGRATION`, `THREAT_CONTEXT`), `POST /api/ais32/org-context/import`, and `context_version_hash` cache invalidation.
  - `ais32_benchmark_service.py` reports explicit `D/N`, `DB/B`, `C/N`, `C/B`, and TP/FP abstention rates, and exposes `POST /api/ais32/cohorts/ais33-pilot/ensure` (`AIS_3_3_PILOT_COHORT`, 20–40 unseen isolated incidents) plus `GET /api/ais32/acceptance-thresholds` (`AIS33_PREREGISTERED_THRESHOLDS`).
  - `Ais32IntelligencePanel.tsx` displays explicit `C/DB` and `D/N` denominators and AIS 3.3 independent pilot `20–40` target.
- **Security / DB / Cache Implications:** Zero schema changes (Alembic remains at `020_ais32a_hybrid_governance`); `98/98` tests across 16 AIS/security/core backend suites, `19/19` frontend suites, and `32/32` Next.js build routes verified passing (`test_fortisiem_continuous_sync.py::test_ai_verdict_service_direct` remains a pre-existing failure on `DRAFT_NOT_APPROVED`).
- **Known Limitations / Pending Human Gates:** Server 1 (`172.26.41.240`) deployment awaits UPLA Gate 1 (GitHub sync) and Gate 2 (remote deployment); 44 FortiSIEM metadata stubs await authoritative XML/API rule export; 47 rule contracts await human approval; production organizational context awaits analyst/admin onboarding; `AIS_3_3_PILOT_COHORT` blind review (`GT-2`/`GT-3`) and live `Qwen/Qwen3-14B-AWQ` benchmark remain unexecuted pending those human gates.

## AIS 3.2b (2026-11-29)

- **Architecture Before Change:** AIS 3.2a (`82c06ab`) deployed deterministic normalization, 3VL correlation, `VerifiedIntelligencePackage`, `VerdictGovernanceEngine`, and `/api/ais32` Mode A/B/C endpoints, with live GPU benchmarking blocked on Server 1 Admin authentication and no canonical living architecture document in the Kanban Board.
- **Architecture After Change:**
  - `DeterministicEvidenceNormalizer` separates vendor `subtype`/`raw_event_type` from FortiSIEM `eventType` (resolving false Prisma SASE `['file', 'PaloAltoPrismaSASE-THREAT-file']` conflicts uncovered in pre-fix pilot) and recognizes parser-verified `Event Type` (`Event Parse Status == 1` or `Event Parser Name`).
  - `VerdictGovernanceEngine` enforces Principle 15 and validates incident-scoped canonical `EV-{inc}-{event}-{field}` evidence references passed from `ais32_benchmark_service.py` / `verdict_pipeline.py` while rejecting cross-incident/fabricated citations.
  - `DeterministicRuleEngine` parses `"in any N second time window"`, resolves aliased `raw_attributes` keys (`_resolve_event_attr`), uses `event_receive_timestamp_ms` fallback, and prevents `UNKNOWN` windows from collapsing to `NOT_SATISFIED`.
  - `VerdictGovernanceEngine` enforces Principle 15: when `supplied_event_rule_reproduction == SATISFIED` and `detection_objective_established is None`, grounded LLM `FALSE_POSITIVE` / `TRUE_POSITIVE` / `ANALYST_REVIEW` classifications are governed on claim validity rather than forced to `TRUE_POSITIVE`.
  - `UniversalPromptEngine` adds multi-step deterministic compaction (deduplicating repeated identical event fields and summarizing excess timestamps to min/max) eliminating `CONTEXT_OVERFLOW` across all 20 `AIS_2_6E_FROZEN_20` incidents.
  - `AIS32BenchmarkService.evaluate_run()` resolves ground truth across `GT3` -> locked `GT2` -> `GT1_HISTORICAL_ONLY` with explicit provenance reporting.
  - `DeterministicCacheService` binds 12 inputs including contract, completeness, schema, prompt policy, and model config.
  - `Ais32IntelligencePanel` + `/api/ais32/overview` surface live model status, rule contract readiness, 3-way metrics (with explicit `Not measured` states), and acceptance status.
  - `deployment/scripts/rollback_server1.sh` & `verify_server1.sh` auto-resolve `/opt/wysesoc-ai` vs `/opt/ai-verdict`.
  - Canonical living architecture documentation created under `docs/architecture/` and synchronized with Backlog.md Kanban Board (`doc-9` + Kanban cards).
- **Security / DB / Cache Implications:** Zero new DB tables or migrations (remains at Alembic `020_ais32a_hybrid_governance`); 12-factor cache invalidation strengthened; `VAI-18` pre-existing test mismatches resolved without weakening security checks.
- **Known Limitations:** `0/47` Server 1 rule contracts human-approved (`PROVISIONAL`), `44/47` Server 1 rules are metadata ingestion stubs, `0` organizational context records exist on Server 1, `AIS_2_6E_FROZEN_20` uses provisional `GT2_SINGLE_REVIEW` with confirmed exposure caveats (`AIS_3_3_INDEPENDENT_HOLDOUT` `N>=240` `GT-3` pending), and Server 2 hardware telemetry (`VAI-5`) / mTLS (`VAI-4`) remain planned. Live GPU benchmark `AIS32B-LIVE-CLEAN-20261129` executed cleanly (`20/20` Mode A/B/C at SHA `0c81b12817f490cae77402bfbbea1d44b656c013`).

## AIS 3.2a (2026-11-29)
- Added deterministic evidence normalization (`3.2a.1`), exact integer ns math, 3VL AST correlation engine, immutable SHA-256 `VerifiedIntelligencePackage`, `ACCEPT`/`REPAIR`/`REPLACE`/`HOLD` governance, `ais32a_governance_decisions` (Migration `020`), and Mode A/B/C evaluation harness.

## Sentinel T2b (2026-11-28)
- Added context-aware token budgeting (`8192` vLLM ceiling), SSE streaming continuation, and PostgreSQL chat persistence (Migration `019`).

## AIS 3.2 (2026-11-28)
- Added 11 universal detection archetypes, `DynamicRuleContract` (`ais32_rule_contracts`), tenant-isolated `OrganizationalContextRecord` (`ais32_organizational_contexts`), and `ModularVerdictValidator` (Migration `018`).
