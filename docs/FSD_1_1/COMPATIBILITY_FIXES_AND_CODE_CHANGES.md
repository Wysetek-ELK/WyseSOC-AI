# FSD 1.1 — Compatibility Fixes & Code Changes

- **Generated At (UTC):** `2026-12-04T15:14:59.091183+00:00`
- **Deployed Server 1 SHA:** `dc3d42033d2c1805305eac39e941ac4f9859610d` (following initial FSD 1.1 commit `56dce50fa872fe882ffd868894b16693ca4e0250`)

## Root Causes Identified & Remediated

### 1. Authoritative Empty Membership Support (`VERIFIED_EMPTY`)
- **Prior Behavior:** `OfflineDependencyValidator` unconditionally rejected `members == []` with `INCOMPLETE_EMPTY_MEMBERS_LIST`.
- **Fix (`dependency_resolution_service.py`):**
  - Accepts `members == []` ONLY when `verification_status == "VERIFIED_EMPTY"` AND authoritative `provenance`, `source_revision`, and `extracted_at` are supplied (non-synthetic, non-unverified).
  - Explicitly rejects `MISSING`, `INACCESSIBLE`, `PARTIALLY_ACQUIRED`, `ACCESS_BLOCKED`, `NOT_FOUND`, `UNRESOLVED`, `STALE`, and `INCOMPLETE` via `AUTHORITATIVE_VERIFICATION_FAILED:<status>`.
  - Added `"COUNTRY_GROUP"` to `VALID_DEPENDENCY_TYPES` for `Group@PH_COUNTRY_GROUP_MYHOME` (exact FortiSIEM identifier).
  - Verified 3VL evaluation (`IN`/`NOT IN`/`EQUALS`) against known empty sets vs `UNKNOWN` for missing/unresolved groups.

### 2. Application Package vs. Application Host Intelligence (`APPLICATION_GROUP`)
- **Prior Behavior:** `PH_SYS_APP_DNS_SERVER` failed with `INCOMPLETE_EMPTY_MEMBERS_LIST` (0 discovered server IPs) or `INVALID_NETWORK_OR_IP_MEMBER` if package names were passed in `members`.
- **Fix (`dependency_resolution_service.py`, `deterministic_rule_engine.py`, `intelligence_package_builder.py`):**
  - Preserves distinct `app_packages`, `app_instances`, and `host_ips` cleanly in `RuleDependency.metadata_json` and `TenantDependencyResolutionResult.metadata_by_id`.
  - Prevents an empty `host_ips` projection from classifying `PH_SYS_APP_DNS_SERVER` (4 authoritative packages) as `VERIFIED_EMPTY`.
  - `_select_typed_dependency_members()` selects `host_ips` when the rule predicate targets an IP attribute (`destIpAddr`, `srcIpAddr`, `hostIpAddr`, `reptDevIpAddr`) and selects `app_packages` when targeting non-IP application attributes (`appName`, `appPackage`, `service`).

### 3. Large & Nested Event Group Resolution (`PH_SYS_EVENT_ConfigChange`) + Regex Bugs Found During Validation
- **Prior Behavior:** `MAX_EXPANDED_GROUP_MEMBERS = 10_000` truncated/blocked `ConfigChange` (20,359 event types). Testing against the full 20,359 real FortiSIEM `eventType` identifiers uncovered two additional defects in existing validation/expression code:
  1. Single spaces appear in genuine FortiSIEM `eventType` identifiers (e.g., `Cisco-CSA-Agent UI control`), which triggered `INVALID_EVENT_TYPE_IDENTIFIER`.
  2. Case-insensitive `\b(?:AND|OR)\b` in `_UNSUPPORTED_GROUP_EXPR_RE` matched hyphens/lowercase English words inside `eventType` IDs (e.g., `DarkTrace-IaaS-Compliance-Unusual-Key-Create-Or-Import`, `FortiMail-Event-System-idle-and-auth-timeout-changed`, `G42_IAM_createCredential and addCredential`).
- **Fixes (`deterministic_rule_engine.py`, `dependency_resolution_service.py`):**
  - Raised `MAX_EXPANDED_GROUP_MEMBERS` to `100_000` (bounded depth `10`).
  - Added per-execution expansion & `frozenset` membership caches for O(1) lookup across 20,359+ items.
  - Hardened `_UNSUPPORTED_GROUP_EXPR_RE` to detect Boolean operators (`AND`/`OR` surrounded by whitespace in uppercase, leading `NOT`/`EXCLUDE` + whitespace, `!`, ` - `) without false-matching literal hyphenated eventType identifiers.
  - Restricted `EVENT_GROUP` control-char/whitespace check to newline/tab/NUL chars (`\r`, `\n`, `\t`, `\x00`).
  - Fixed `_resolve_event_attr()` to compare canonical attributes consistently after adding `appname`/`hostipaddr`/`reptdevipaddr`/`destipport`/`srcipport` aliases.
- **Hierarchy Reconciliation (`18` vs `19`):** Confirmed `docs/FSD_1_0/target_groups_tree.csv` and `EVENT_GROUP_MEMBERSHIPS.json` record **19 descendant groups** (9 depth-1 children + 10 depth-2 grandchildren), totaling **18,988 direct + 1,371 nested = 20,359 effective unique event types**; `"18 child groups"` in FSD 1.0 prose was a clerical typo.

### 4. Tenant-Aware Resolution & Multi-Tenant Aggregation
- **Fixes (`dependency_resolution_service.py`, `ais32_intelligence.py`, `fortisiem_service.py`, `rules.py`):**
  - Preserved FortiSIEM `Super` (`cust_org_id=1`) as distinct from `GLOBAL` (`normalize_tenant_scope("Super") == "Super"`), and fail closed on unknown/malformed tenant strings (`is_valid_tenant_scope()`).
  - Fixed `ais32_intelligence.py` `/context-dependency-gaps` overwriting multi-tenant rows via dict comprehension (`{d.dependency_identifier: d}`).
  - Updated `fortisiem_service.py` `verify_cohort_dependency_authenticity()` to recognize `FORTISIEM_SUPERVISOR_READONLY_PGSQL` provenance and `AUTHORITATIVE_VERIFIED_EMPTY` status.

### 5. PostgreSQL Naive-UTC Normalization (Discovered During Live UAT Import)
- **Root Cause:** FSD 1.0 `extracted_at` ISO timestamps (`+00:00`) produced timezone-aware Python `datetime`s, causing `asyncpg` `TIMESTAMP WITHOUT TIME ZONE` errors on live Server 1 PostgreSQL (`HTTP 500` on initial import attempt).
- **Fix (`backend/app/utils/datetime_utils.py`, `rules.py`, `dependency_resolution_service.py`):** Added `to_naive_utc()` normalization on write and comparison paths, verified by re-deploying (`dc3d4203`) and completing clean HTTP 200 live UAT batch import (`25/25`).
