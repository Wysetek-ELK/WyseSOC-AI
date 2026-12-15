# Phase 2 Report 2 — Discovery, Evidence Integration & Workload Validation

## 1. Discovery Source Coverage & Controls

`TenantDiscoveryService.discover_tenant_environment()` supports incremental, bounded, idempotent tenant discovery across authoritative sources:
- **Authoritative Sources Supported:** `EXISTING_ORG_CONTEXT`, `INCIDENT_AND_EVENT_TELEMETRY`, `EVIDENCE_PRESERVATION_SNAPSHOTS`, `IMPORTED_RULE_XML`, `VERIFIED_RULE_DEPENDENCIES` (resolved with verified memberships only — never fabricated), plus bounded optional FortiSIEM CMDB/Domain/Reference-List sync (`allow_live_siem_poll=False` by default, capped by `max_api_requests`, never probing unsupported `/pub/group` or `/pub/rule`).
- **Operational Safeguards:**
  - Incremental `since_timestamp` / `discovery_watermark` stored on `TENANT_PROFILE_METADATA`.
  - `_compute_dedup_hash` deduplication & idempotent refresh updates (never creates duplicates or auto-approves authorizations).
  - Intra-tenant CIDR overlap detection (`ipaddress.ip_network.overlaps()`), expiry (`valid_until <= now`), expiring-soon (`<= 7d`), and stale discovery (`> 30d`) detection.
  - Identical RFC 1918 private IPs (`10.x` / `172.16.x` / `192.168.x`) across distinct tenants remain strictly isolated per `customer`.
  - Protected `AIS_3_3_PILOT_COHORT` and `AIS_4_2_INDEPENDENT_HOLDOUT` (150 incidents) artifacts are excluded via `is_protected_cohort()`.

---

## 2. Four-Agent Intelligence & Evidence Preservation

- **Agent 1 (`AgentUnderstand`):** Populates `tenant_intelligence_requirements` with compact profile readiness metadata without blocking on missing optional fields.
- **Agent 2 (`AgentInvestigate`):** Calls `OrganizationalContextService.resolve_relevant_context()` (versioned cache + directional `src_ips`/`dst_ips` + temporal validity) and attaches compact `tenant_environment_summary` + `applied_intelligence_refs`.
- **Agent 3 (`AgentVerify`):** Dimension 9 verifies authorization state (`VERIFIED_AUTHORIZED` / `VERIFIED_UNAUTHORIZED` / `UNKNOWN`); Dimension 11 explicitly blocks any inventory/policy/unverified-legacy conflation with authorization.
- **Agent 4 (`AgentAnalyze` + `UniversalPromptEngine`):** Receives `<= 12` compact incident-relevant `matched_records` strictly inside `<UNTRUSTED_ORG_CONTEXT_DATA>` in `user_content`. Full customer profiles are never injected.
- **Governance Traceability (`FourAgentOrchestrator` & `FourAgentInvestigationTrace`):** Preserves separately `raw_llm_verdict`, `evidence_sufficiency_result`, `validator_summary`, `final_governed_verdict`, `applied_intelligence_refs` (`id`, `record_version`), and `closure_eligibility` (`auto_closure_enabled=False`, `operational_publication_enabled=False`).

---

## 3. Manual Action Workload Optimization & Historical Gap Reconciliation

- **Live Baseline Recorded (from Phase 1a Server 1 Summary — Recalculation on Live DB Pending):** `1,437` open manual actions (`1,217` rule contract certification, `195` FortiSIEM dependency gaps, `11` organizational authorization, `11` unsupported rule semantics, `2` missing authoritative evidence, `1` deployment approval), plus `29` historical `AUTO_RESOLVED` org gaps. *(Local workspace has no production PostgreSQL database; live Server 1 baseline recalculation runs post-approval.)*
- **Non-Closure Invariant Fixed:** `ManualActionCenterService.reconcile_actions()` no longer auto-resolves `OPEN` actions merely because their key disappeared from discovery (`_is_authoritatively_verified_resolved` verifies DB completion first; otherwise `status="OPEN"` and `audit_history_json` are preserved).
- **Workload Classification, Grouping & Prioritization (`get_workload_optimization_summary`):**
  - Classifies open actions into `AUTOMATICALLY_VERIFIABLE`, `AUTOMATICALLY_RECOVERABLE`, `DUPLICATE_OR_SUPERSEDED`, `REQUIRES_AUTHORITATIVE_EVIDENCE`, `REQUIRES_ADMINISTRATOR_DECISION`, and `REQUIRES_ENGINEERING_CORRECTION`.
  - Groups equivalent actions by `(tenant, category, entity/rule_semantics/dependency)` and scores priority from severity, incident impact, recurrence, and recoverability.
  - Reports `actual_workload_reduction` separately from `grouping_and_deduplication`.
- **Safe Targeted Recovery (`execute_safe_targeted_recovery`):** Resolves only `FORTISIEM_DEPENDENCY_GAP` / `MISSING_AUTHORITATIVE_EVIDENCE` actions backed by verified DB dependencies/snapshots; never bulk-certifies unsupported contracts and never auto-authorizes org gaps.
- **Historical 29 `AUTO_RESOLVED` Org Gap Classifier (`classify_historical_auto_resolved_org_gaps` & `reopen_selected_org_gaps`):** Classifies each row into `VALID_RESOLUTION`, `DUPLICATE_OR_OBSOLETE` (missing entity details alone never prove obsolescence), `STILL_UNRESOLVED`, or `INSUFFICIENT_HISTORICAL_EVIDENCE` without modifying live data; reopening requires explicit admin `action_ids` + `approval_reason` and writes HMAC-signed `AuditLog` entries.

---

## 4. Targeted Validation & Regression Results (Executed After Final Code Edit)

| Suite / Check | Scope & Environment | Outcome |
|---|---|---|
| **Phase 2 Synthetic Suite** ([test_phase2_tenant_intelligence.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/tests/test_phase2_tenant_intelligence.py)) | Isolated `:memory:` SQLite (pre/post-ingestion onboarding, incremental/idempotent/HOLDOUT-excluded discovery, shared RFC1918 isolation, versioned cache invalidation, partial multi-entity onboarding, 4-agent prompt cap, non-closure, safe recovery, historical gap classification & signed audit) | **5 passed, 0 failed, 0 skipped** |
| **Phase 1/1a Governance & Closure** (`test_phase1_governance_remediation.py`, `test_v1_2_3_integrity_closure.py`, `test_phase1a_pg_redis_integration.py`) | Isolated `:memory:` SQLite + live-DB/Redis refusal safeguard | **17 passed, 0 failed, 2 skipped** *(PG/Redis runtime tests skipped: Docker/Podman/WSL/PG/Redis unavailable on Windows host)* |
| **AIS 4.0 & 4.2 Regression** (`test_ais_4_2c_four_agent.py`, `test_ais_4_2d_contract_and_action_center.py`, `test_ais_4_2g_closeout.py`, `test_ais_4_2h_workflows.py`, `test_ais_4_0_enterprise_security.py`) | Four-agent pipeline, contract certification, action center, dependency workflows, enterprise RBAC/security | **30 passed, 0 failed, 0 skipped** |
| **Frontend Verification** (`npx tsc --noEmit`, `npm test`, `npm run build`, `eslint TenantEnvironmentProfilePanel.tsx`) | TypeScript, 22 unit test suites (`97` tests), `21/21` Next.js production routes, new UI component lint | **PASS** (`0` TS errors, **97/97** tests, `21/21` routes, `0` lint issues in new panel) |
| **Architecture Docs & HOLDOUT Integrity** | `scripts/validate_architecture_docs.py` & `docs/ais_4_2h/SHA256SUMS.txt` | **PASS** (`OK`, `6/6` HOLDOUT hashes verified intact) |
