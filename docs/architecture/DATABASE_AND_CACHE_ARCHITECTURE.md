# Verdictum AI — Database & Cache Architecture (AIS 3.2b)

- **Revision:** AIS 3.2b
- **Alembic Head:** `020_ais32a_hybrid_governance` (20 migrations: `001`–`020`)
- **Total SQLAlchemy Tables:** 54

## 1. Database Engines & Migration Policy

- **Production (Server 1)**: PostgreSQL 16+ (`DB_POOL_SIZE=20`, `DB_MAX_OVERFLOW=10`, `DB_POOL_TIMEOUT=30.0`, `DB_POOL_RECYCLE=1800`).
- **Development / Automated Tests**: SQLite (`aiosqlite`) at `backend/ai_verdict.db` or isolated temporary databases.
- **AV-012 Guardrail**: `verify_schema_on_startup()` in `backend/app/services/migration_service.py` enforces exact Alembic head match and blocks runtime DDL in production.

## 2. Core Table Inventory by Domain (54 Tables)

- **Core Operations & Telemetry (5)**: `users`, `audit_logs`, `import_jobs`, `incidents` (27 cols), `incident_events` (8 cols).
- **Rules, Prompts & Contracts (8)**: `rules` (16 cols), `rule_prompts`, `prompt_versions` (30 cols), `rule_intelligence_snapshots`, `policy_quality_assessments`, `policy_drift_events`, `ais32_rule_contracts` (21 cols), `ais32_organizational_contexts` (19 cols).
- **AIS 3.2a/3.2b Hybrid Intelligence & Governance (2)**: `ais32_execution_records` (41 cols), `ais32a_governance_decisions` (23 cols).
- **Investigations & Blind Ground Truth Isolation (6)**: `historical_ground_truth` (11 cols), `investigations`, `investigation_evidence`, `investigation_questions`, `analyst_verdict_reviews` (31 cols), `analyst_review_adjudications`, `benchmark_review_revisions`, `ground_truth_validations`. *(8 tables)*
- **Benchmarks & Empirical Evaluation (6)**: `benchmark_cohorts`, `benchmark_cohort_items`, `ais31_benchmark_runs`, `ais31_benchmark_results`, `historical_evaluation_runs`, `historical_evaluation_results`, `dry_run_configs`, `dry_run_jobs`, `dry_run_results`. *(9 tables)*
- **Learning, Maturity & Pilot Governance (12)**: `learning_records`, `rule_learning_profiles`, `rule_learning_state_history`, `rule_maturity_evaluations`, `rule_promotion_requests`, `rule_promotion_approvals`, `production_automation_policies`, `pilot_configurations`, `pilot_config_history`, `pilot_evaluations`, `evidence_sufficiency_assessments`, `verdict_trust_assessments`, `incident_automation_audits`. *(13 tables)*
- **Sentinel Copilot, Workers & Telemetry (9)**: `sentinel_conversations`, `sentinel_messages`, `actual_llm_prompt_captures`, `queued_tasks`, `distributed_locks`, `token_usage_records`, `telemetry_timeline_records`, `system_server_samples`. *(8 tables)*

## 3. Redis Caching & Celery Queues

- **Package Cache**: `ais32a:intel_pkg:<incident_id>:<sha256>` (`TTL=900s`), 12-component SHA-256 key (`DeterministicCacheService`).
- **Org Context Cache**: `ais32:org_ctx:<customer>:approved` (explicitly invalidated on every `OrganizationalContextService` write).
- **Celery Queues**: `live_triage`, `simulation_replay`, `maintenance` (`worker_concurrency=4`, `task_acks_late=True`, `task_reject_on_worker_lost=True`).
