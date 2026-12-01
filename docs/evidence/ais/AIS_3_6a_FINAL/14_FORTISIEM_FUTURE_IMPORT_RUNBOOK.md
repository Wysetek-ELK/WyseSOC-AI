# FortiSIEM Future Dependency Extraction & Import Runbook (`AIS 3.6a` Continuation)

- **Status:** `READY_FOR_AUTHORIZED_EXECUTION` (External Supervisor access currently `BLOCKED_EXTERNAL_ACCESS` — tracked in `VAI-40` & `VAI-45`)
- **Target Template:** [FORTISIEM_DEPENDENCY_IMPORT_TEMPLATE.json](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/AIS_3_6a_FINAL/FORTISIEM_DEPENDENCY_IMPORT_TEMPLATE.json)
- **Existing Stage 1 Discovery Script (Outside Git):** `C:\Users\amits\fortisiem-secure-exports\stage1_remote.sh`
- **Target Endpoint:** `POST /api/rules/dependencies/validate-offline` (dry-run) -> `POST /api/rules/dependencies/{dep_id}/resolve` -> `POST /api/rules/reparse`

## 1. Continuation Checkpoint & Preconditions (Do Not Repeat AIS 3.6a Work)

AIS 3.6a has already completed and verified:
- Typed IPv4/IPv6, strict CIDR, inclusive IP-range, and string `IN`/`NOT_IN` evaluation (`EVALUATOR_VERSION = 3.6.0`).
- Bounded nested `Group@` expansion (cycle detection, `MAX_GROUP_EXPANSION_DEPTH = 10`, `MAX_EXPANDED_GROUP_MEMBERS = 10000`, unsupported expression guard).
- Deterministic tenant-scoped dependency resolution (`GLOBAL`, `GDC_NOC`, `Demo-SOC`) with explicit `scope_resolution_policy` (`TENANT_OVERRIDE`, `TENANT_UNION_GLOBAL`, `TENANT_ONLY`, `GLOBAL_ONLY`, `GLOBAL_FALLBACK`) and tenant/snapshot cache key isolation.
- Migration `023_ais36a_dependency_governance_fields` extending `rule_dependencies` with provenance, effective window, validation, approval, checksum, and policy fields.

**Do NOT repeat AIS 3.6a engineering corrections or re-run bulk XML discovery.** Resume strictly at Step 2 below once authorized FortiSIEM Supervisor access is granted.

## 2. Step-by-Step Continuation Procedure (When Supervisor Access Is Available)

1. **Verify Authorized Supervisor Access (Human/IDE Terminal):**
   - Confirm interactive SSH access (`sadmin@172.26.26.31`, host key `ED25519 SHA256:IOT2v6Eeu3XosEAyaFou4NE55EmDRhyIPZkLhc98oc8`) or CA-signed SAN TLS certificate + dedicated read-only REST API user (`FORTISIEM_VERIFY_SSL=true`).
2. **Resume Existing Stage 1 Schema Discovery:**
   - Run `C:\Users\amits\fortisiem-secure-exports\stage1_remote.sh` in the authorized IDE terminal to generate `C:\Users\amits\fortisiem-secure-exports\stage1_discovery.txt` (`BEGIN TRANSACTION READ ONLY; SET LOCAL statement_timeout='5000';`).
3. **Retrieve the Eight Authoritative Priority Dependencies:**
   - `Group@PH_SYS_EVENT_DenyWebTraffic` (`EVENT_GROUP`)
   - `Group@PH_SYS_EVENT_WebsiteCategoryViolation` (`EVENT_GROUP`)
   - `Group@PH_SYS_EVENT_PermitWebTraffic` (`EVENT_GROUP`)
   - `Group@PH_SYS_EVENT_PermitNetTraffic` (`EVENT_GROUP`)
   - `Group@PH_SYS_EVENT_BiNetflowTraffic` (`EVENT_GROUP`)
   - `Group@PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET` (`REFERENCE_LIST` / `NETWORK_GROUP`)
   - `Group@PH_SYS_APP_ACCELOPS` (`REFERENCE_LIST` / `APPLICATION_GROUP`)
   - `Group@PH_SYS_DEVICE_FSM` (`DEVICE_GROUP`)
   - Export per-tenant definitions for `GLOBAL`, `GDC_NOC`, and `Demo-SOC` into an access-controlled directory **outside Git** (`C:\Users\amits\fortisiem-secure-exports\`).
4. **Validate Source Membership Semantics, Tenant Scope & Nested Groups:**
   - Confirm FortiSIEM inheritance behavior between `GLOBAL` and tenant scopes (`TENANT_OVERRIDE` vs `TENANT_UNION_GLOBAL` vs `TENANT_ONLY`).
   - Confirm whether any of the 8 groups contain nested child `Group@` references; export all child groups recursively.
   - Verify IP/CIDR/range formatting for `PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET`, `PH_SYS_APP_ACCELOPS`, and `PH_SYS_DEVICE_FSM` (`srcIpAddr` predicates).
5. **Validate Historical Provenance (Gate K03):**
   - Capture `source_revision`, `version_or_snapshot`, `extracted_at`, `effective_from`, and `effective_until` alongside historical rule effective timestamps.
6. **Stage Genuine Dependency Payloads & Run Offline Validation:**
   - Populate working JSON payloads outside Git (never commit sensitive customer network topology to Git) and run `POST /api/rules/dependencies/validate-offline` (with `strict_provenance=true`, genuine provenance such as `FORTISIEM_SUPERVISOR_READONLY` or `FORTISIEM_GUI_CSV`).
   - Verify `valid == true`, `errors == []`, deterministic `membership_checksum`, and zero `SYNTHETIC_TEST_ONLY` markers.
   - Optionally call `POST /api/rules/dependencies/{dep_id}/resolve` with `stage_only=true` to persist staged checksum/validation metadata while keeping `resolution_status="UNRESOLVED"`.
7. **Obtain Explicit Owner Approval:**
   - Present validated member counts, tenant scope policies, and checksums to the Project Owner / FortiSIEM Admin for explicit approval (`approval_state="APPROVED"`).
8. **Import Through Existing Dependency Registry:**
   - Execute `POST /api/rules/dependencies/{dep_id}/resolve` (Administrator RBAC) for each approved record (resolving child groups first or together, passing `scope_resolution_policy`, `source_revision`, `version_or_snapshot`, `extracted_at`, `effective_from`, `membership_checksum`, `approval_state="APPROVED"`).
   - Verify `AuditLog` entries (`RULE_DEPENDENCY_RESOLVED`) and verify `RuleVersion` rows remain immutable.
9. **Recalculate Rule and Incident Readiness:**
   - Run `POST /api/rules/reparse` (`EVALUATOR_VERSION=3.6.0`).
   - Verify `GET /api/rules/stats`, `GET /api/ais32/overview`, and `GET /api/rules/mapping/coverage` show consistent updated counts (`EXECUTABLE` pilot rules `4/4`, resolved pilot dependencies `8/8`).
10. **Reassess Protected Pilot Acceptance Gates:**
    - Re-evaluate Gate `K04` (`DEPENDENCY_REQUIRED` cleared) and verify remaining gates (`K02`, `K03`, `K05`, `K06`, `K07`, `K08`, `K13`, `K20`) before authorizing any `AIS_3_3_PILOT_COHORT` benchmark execution.
