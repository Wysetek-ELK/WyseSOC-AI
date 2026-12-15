# 03 — Tenant Environment Intelligence, Discovery, Migration & Scalability Blueprint

- **Document Role:** Consolidated design for Tenant Environment Profile, 4-Tier Trust Model, Automation-First Discovery, Rule Certification Simplification, Non-Destructive Migration, and `10k -> 30k` incidents/day Scalability.
- **Core Rule:** Extend `OrganizationalContextRecord` (`ais32_organizational_contexts`) and `ManualActionCenterService`; do **not** create a duplicate authoritative database.

---

## 1. Tenant Environment Profile Design

The **Tenant Environment Profile** is a centralized, tenant-isolated facade over `OrganizationalContextRecord` (plus a lightweight tenant metadata extension for business hours, timezone, locations, operational environment, and FortiSIEM domain mapping).

- **Ingestion Precondition (Non-Blocking):** Only a valid **tenant identity** (`customer`) and **authorized FortiSIEM organization mapping** are mandatory prior to incident ingestion. Incomplete environment details never block ingestion; missing fields resolve deterministically to `UNKNOWN`.
- **Non-Interruptive Updates:** Profile additions/edits invalidate tenant-scoped Redis cache keys (`ais32:org_ctx:<customer>:approved`) and increment context version hashes without pausing Celery `live_triage` queues.

### Profile Domains, Schema Mapping & Field Classification

| Domain | Profile Elements Covered | `OrganizationalContextRecord` `context_type` Mapping | Field Classification | Epistemic Trust Level |
|---|---|---|---|---|
| **Network** | Internal IP ranges, network zones, org-owned public IP ranges, VPN ranges, cloud networks, NAT info | `INTERNAL_IP_RANGE`, `NETWORK_ZONE`, `ISP_TELECOM_INFRASTRUCTURE` | Optional (Recommended) | Level 1 — Verified Inventory |
| **Infrastructure** | DNS, DHCP, Active Directory, NTP, Proxy, Mail, Backup servers | `AUTHORIZED_DNS_SERVER`, `BACKUP_MONITORING_SYSTEM`, `SERVER_CLASSIFICATION`, `ASSET_INVENTORY` | Optional (`DNS` high-priority) | Level 1 (Inventory) or Level 4 (if explicitly authorized) |
| **Security Tools** | Vulnerability scanners, Firewalls, EDR, SIEM, SOAR | `AUTHORIZED_SCANNER`, `SECURITY_ASSESSMENT_SYSTEM`, `TRUSTED_INTEGRATION`, `SECURITY_POLICY` | Optional (High Impact) | Level 3 (`SECURITY_POLICY`) or Level 4 (`AUTHORIZED_SCANNER`) |
| **Critical Assets** | Production servers, critical applications, databases, ERP systems | `CRITICAL_ASSET`, `AUTHORIZED_APPLICATION`, `AUTHORIZED_SERVICE` | Optional | Level 1 — Verified Inventory |
| **Identity** | Privileged users, administrators, service accounts | `IDENTITY_INFO`, `SERVICE_ACCOUNT` | Optional | Level 1 (Identity) or Level 4 (only if activity-scoped) |
| **Business Context** | Business hours, timezone, locations, operational environment | Tenant Profile metadata (`schedule_window` defaults, UTC offsets, site tags) | **Mandatory:** Tenant ID + FSI Org; Rest Optional | Level 1 — Operational Context |
| **Org Authorization** | Approved external destinations, authorized data transfers, maintenance windows, approved scanning, config changes, customer exceptions | `APPROVED_EXTERNAL_DESTINATION`, `AUTHORIZED_DATA_TRANSFER`, `MAINTENANCE_WINDOW`, `APPROVED_CONFIG_CHANGE`, `CUSTOMER_EXCEPTION` | Optional (Required only for FP exceptions) | Level 4 — Explicit Authorization |

### Guided Onboarding, Bulk Import, Provenance & Overlap Handling
1. **Guided Onboarding Wizard:** Step 1 (**Mandatory:** Tenant ID + FortiSIEM Domain mapping) -> Step 2 (CSV/Excel bulk import + FortiSIEM CMDB auto-pull) -> Step 3 (Optional critical assets, identity & scanners) -> Step 4 (Review & activate).
2. **CSV/Excel Bulk Import:** Validates schema per `context_type`, checks `ipaddress.ip_network` syntax, flags cross-record CIDR overlaps (`ip_network.overlaps()`), and inserts `PENDING` rows with provenance (`source_system="BULK_CSV_IMPORT"`) rather than auto-approving (`FND-03`).
3. **Provenance, Validity & Version History:** Every record stores `source_system`, `evidence_reference`, `created_by`, `approved_by`, `valid_from`, `valid_until`, `record_version`, and HMAC-signed `AuditLog` history (`FND-11`).
4. **Tenant-Specific IP Ownership & Overlap:** RFC 1918 private IPs (e.g., `10.0.0.0/8`) are scoped strictly per `customer`; CIDR overlaps within a tenant trigger explicit conflict warnings (`FND-10`), and cross-tenant IPs never share authorization (`resolve_relevant_context` filters `customer == tenant`).

---

## 2. Organizational Intelligence Trust Model (4-Level Hierarchy)

```mermaid
flowchart BT
    L1["LEVEL 1 — Verified Inventory\n(Internal IPs, CMDB, Critical Assets, Zones)\nNEVER authorizes activity"] --> L2["LEVEL 2 — Observed Activity\n(Raw SIEM Events, Recurring Traffic, History)\nNEVER authorizes activity"]
    L2 --> L3["LEVEL 3 — Configured Technical Permission\n(Firewall Allow Rules / SECURITY_POLICY)\nNEVER implies business approval"]
    L3 --> L4["LEVEL 4 — Explicit Organizational Authorization\n(Verified Source + Approver + Scope + Target + Expiry + Tenant)\nSupporting Evidence Only — Never Blind FP"]
```

- **Strict Prohibitions:** Private/internal IPs, CMDB membership, historical activity, repeated network behaviour, firewall allow policies, AI-generated recommendations, and historical FP verdicts **never** independently establish business authorization.
- **Explicit Authorization Requirements:** Must have a verified authoritative source, appropriate admin approval, defined activity scope, applicable entities/targets, applicable validity period, and strict tenant isolation.
- **Scanner & Missing-Auth Invariants:** A known `AUTHORIZED_SCANNER` is authorized **only** for its declared `allowed_targets`, `allowed_ports`, `allowed_rules`, and `schedule_window` (`FND-07`). Missing authorization always remains `UNKNOWN`, never automatically malicious or legitimate.

---

## 3. Automation-First Context Discovery (Grounded in Verified Integrations)

Discovery uses **only empirically verified integrations** ([FORTISIEM_API_AND_EVIDENCE_RECOVERY_REPORT.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/ais_4_2h/FORTISIEM_API_AND_EVIDENCE_RECOVERY_REPORT.md)) — never assuming unsupported APIs (`/pub/group` = `404`, `/pub/rule` = `403`):

| Source Category | Supported Sources | Acquisition Channel | Epistemic Output |
|---|---|---|---|
| **Verified Live FortiSIEM APIs** | FortiSIEM incidents & raw events (`/pub/incident`, `/pub/incident/triggeringEvents`), FortiSIEM CMDB (`/cmdbDeviceInfo/devices`, `/query/cmdb/schema`, `/config/Domain`), watchlists/lookup tables | `FortiSIEMService` incremental poll | Level 1 Inventory & Level 2 Observed Activity |
| **Authoritative Rule & Dependency Imports** | Existing rule XML exports & `RuleDependency` imports (`/api/rules/xml/confirm`, `/api/rules/dependencies/import-batch`) | `FortiSIEMXmlImportService`, `DependencyResolutionService` | Candidate infrastructure/service entities & rule evidence needs |
| **Customer / External Imports** | Network & infrastructure inventory, Firewall config exports, Vulnerability scanner inventory, Identity systems (AD/IAM), Change management tickets, Customer-approved reference documents | CSV/Excel bulk import (`/api/ais32/org-context/import`) & structured evidence refs | Level 1/3 facts; Level 4 **only** when imported from verified change/exception registers |

### Discovery Classification, Controls & Prioritization
1. **Six Discovery Classifications:** (a) Automatically verified facts (Level 1), (b) Observed but unverified information (Level 2), (c) Candidate infrastructure/service identity, (d) Verified organizational authorization (only from authoritative imported change/exception records), (e) Authorization requiring human confirmation, (f) Conflicting, expired, or incomplete information.
2. **Operational Scope (`FND-10` Fix):** Remove `if ck not in ("AIS_4_1_DEV20", "AIS_3_0_INDEPENDENT_HOLDOUT_100")` hardcoding. Support incremental watermarked `updated_at` discovery windows, `dedup_hash` deduplication, evidence provenance, entity correlation, strict tenant isolation, expiry sweeps (`valid_until <= now + 7d`), context versioning, and CIDR overlap/conflict detection (`ip_network.overlaps()`).
3. **Noise-Control Prioritization:** Rank missing-information prompts by `(incident_impact * recurrence * security_risk * expected_verdict_improvement)`. Never generate manual actions for every incident or every rule.

---

## 4. Authorization Scope & Lifecycle State Machine (`FND-07`, `FND-08`)

- **Type-Specific Pydantic Scope Schemas:**
  - `AUTHORIZED_SCANNER` / `SECURITY_ASSESSMENT_SYSTEM`: Mandatory `src_ips`, `allowed_targets` (CIDR/host), `allowed_ports` (or explicit wildcard with dual signoff), `allowed_rules`.
  - `AUTHORIZED_DATA_TRANSFER` / `APPROVED_EXTERNAL_DESTINATION`: Mandatory directional `src_ips` -> `dst_ips`/domains, protocol/ports, business owner, `valid_until`.
  - `MAINTENANCE_WINDOW` / `AUTHORIZED_TESTING_WINDOW` / `APPROVED_CONFIG_CHANGE`: Mandatory `start_utc`/`end_utc` or `schedule_window`, change ticket ref, target hosts/rules.
  - `CUSTOMER_EXCEPTION`: Mandatory `allowed_rules` or `applicable_archetypes`, scoped entities, `valid_until`, evidence ref.
- **Strict Lifecycle FSM (`FND-08`):** `PROPOSED -> PENDING -> APPROVED -> (EXPIRED | REVOKED | SUPERSEDED)`; `PENDING -> (REJECTED | NEEDS_EVIDENCE)`. Direct transitions from `REVOKED`/`REJECTED`/expired to `APPROVED` are blocked (must clone into a new versioned `PENDING` record with fresh evidence). Optimistic locking (`expected_record_version`), end-of-day UTC normalization (`23:59:59Z`), and `historical_applicability` enforcement are mandatory.

---

## 5. Rule Intelligence & 3,862-Rule Certification Simplification

Across the live reconciled `3,862`-rule inventory ([CERTIFICATION_AUTHORIZATION_UI_REPORT.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/ais_4_2h/CERTIFICATION_AUTHORIZATION_UI_REPORT.md)): `31` P0 (`8` certified, `14` batch-eligible [`216` incidents], `5` individual, `4` blocked), `0` P1, `5` P2 (`1` batch-eligible, `4` blocked), `3,826` P3 (`11` certified, `1,765` batch-eligible, `4` individual, `2,045` blocked, `1` other):
1. **Automated Pipeline (`0` per-rule LLM calls):** XML `defusedxml` parse -> detection objective & archetype extraction -> required evidence identification -> tenant-aware `Group@` dependency resolution -> 16-point contract generation & validation -> automatic certification eligibility check.
2. **Risk-Based Batch Certification:** Equivalent AST groups and low-risk `ELIGIBLE_MACHINE_VERIFIED` contracts are surfaced for **risk-based batch review** without weakening certification gates or requiring manual certification of every rule.
3. **Consolidated Human Exceptions:** Only unresolved contracts requiring human judgment (e.g., `5` P0 individual reviews, `4` P0 blocked `Group@` dependencies, `11` unsupported semantics) route into the **Unified Action Center**.

---

## 6. Non-Destructive Historical Migration & Shadow-Mode Re-evaluation

- **Eight Migration Targets:** Existing tenants (`Demo-SOC`, `GDC_NOC`, `DEFAULT`), `~100` approved org context records, `13` open `MA-ORG` gaps, `1,451` open manual actions, `3,862` rule contracts, historical `ai_verdict`s, `RuleLearningProfile`s, and `AuditLog`s.
- **Five Classification Criteria:** Classify every existing authorization record across **Verification quality**, **Scope completeness**, **Potential risk**, **Evidence integrity**, and **Tenant applicability** (`SAFE_VALID`, `NEEDS_SCOPE_COMPLETION`, `QUARANTINE_CANDIDATE`). Quarantine unsafe records in-place without silent deletion.
- **Point-in-Time Historical Applicability & Shadow Mode:** Historical verdicts and HMAC audit trails remain immutable. Re-evaluations compare `incident.created_at` against historical `(valid_from, valid_until)` and `historical_applicability` — new authorizations never retroactively legitimize prior activity. Execute shadow-mode re-evaluation (`operational_verdict_publication_enabled=False`) before any operational verdict change.

---

## 7. Scalability & Operational Efficiency (`10,000 -> 30,000` Incidents/Day)

Grounded in verified infrastructure ([CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/architecture/CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md)): Server 1 (`verdictum-core-01`, FastAPI 4 Uvicorn workers, PostgreSQL `pool_size=20/max_overflow=10`, Redis `900s` package cache, Celery `worker_concurrency=4`, VIM 1.0 Prometheus `:9090` & Node Exporter) and Server 2 (`verdictum-cortex-01`, `Qwen/Qwen3-14B-AWQ` `max_model_len=8192`, `LLM_MAX_CONCURRENT_REQUESTS=4`, `GPUServerCircuitBreaker`, `verdictum_gpu_collector.py`):

| Measurable Acceptance Criterion | Initial (`10k/day` ≈ `7/min` avg, `25/min` peak) | Future (`30k/day` ≈ `21/min` avg, `75/min` peak) | Scaling Mechanism (Without Architecture Replacement) |
|---|---|---|---|
| **Deterministic Pre-LLM Latency** | `< 250 ms` p95 | `< 350 ms` p95 | Indexed PostgreSQL queries, bulk contract fetch (`2` queries vs `7,724`), Redis org-context cache |
| **LLM Token Budget / Incident** | `<= 5,800` avg input tokens | `<= 5,200` avg input tokens | Deterministic evidence compaction, `(rule_id, rule_version, contract_hash)` prompt cache, stripped noise |
| **LLM Inference Latency & Bypass** | `<= 45s` p50, `<= 75s` p95 | Horizontal vLLM replicas behind OpenAI-compatible LB | Deterministic pre-LLM short-circuiting for `NOT_SATISFIED` complete-population FPs & duplicate incident hashes |
| **Queue, Backpressure & Recovery** | `1` core node (`4` Celery workers) | Tenant-aware queues + horizontal Celery workers | Idempotent task keys, `DistributedLockManager`, `GPUServerCircuitBreaker` (`5` fails/`30s` cooldown), `DEAD_LETTER` retry |
| **Incremental Discovery Cycle** | `< 5 min` / cycle | `< 5 min` / cycle | Watermarked `updated_at` scans, `dedup_hash`, and Prometheus/VIM 1.0 operational metrics |
