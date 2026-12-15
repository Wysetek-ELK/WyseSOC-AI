# 08 — Authorization Type & Scope Validation Audit

This report audits all `ALL_SUPPORTED_CONTEXT_TYPES` identifiers and type-specific scope enforcement across storage, forms, and runtime evaluation.

---

## 1. Discovered Authorization Type Identifiers ([`organizational_context_service.py:36-103`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L36-L103))

**29 total `context_type` values** are implemented (`25` in `SUPPORTED_CONTEXT_TYPES` + `4` in `EXTENDED_CONTEXT_TYPES`):
- **Authorizing (`_AUTH_ELIGIBLE_CONTEXT_TYPES`, 16 types):**
  `AUTHORIZED_SCANNER`, `AUTHORIZED_TESTING_WINDOW`, `AUTHORIZED_DNS_SERVER`, `SECURITY_ASSESSMENT_SYSTEM`, `BACKUP_MONITORING_SYSTEM`, `APPROVED_ADMIN_TOOL`, `APPROVED_SOFTWARE`, `APPROVED_SAAS_SERVICE`, `TRUSTED_INTEGRATION`, `CUSTOMER_EXCEPTION`, `MAINTENANCE_WINDOW`, `APPROVED_CONFIG_CHANGE`, `APPROVED_EXTERNAL_DESTINATION`, `AUTHORIZED_DATA_TRANSFER`, `AUTHORIZED_APPLICATION`, `AUTHORIZED_SERVICE`.
- **Conditionally Authorizing (`2` types):**
  `SERVICE_ACCOUNT`, `AUTOMATED_PROCESS` — grant authorization **only** when `metadata_json` contains `allowed_rules` or `allowed_activities` and `grants_authorization != False` (lines 626–630, 812–816).
- **Non-Authorizing Infrastructure (`_NON_AUTHORIZING_INFRA_TYPES`, 9 + `SECURITY_POLICY` = 10 types):**
  `INTERNAL_IP_RANGE`, `ASSET_INVENTORY`, `CRITICAL_ASSET`, `SERVER_CLASSIFICATION`, `NETWORK_ZONE`, `DEVICE_OWNERSHIP`, `ISP_TELECOM_INFRASTRUCTURE`, `IDENTITY_INFO`, `SECURITY_POLICY`. *(Note: `OBSERVED_ACTIVITY_ONLY` / `"OBSERVED_ACTIVITY"` is an epistemic state, not a persisted `context_type` constant.)*
- **Prohibitive / Threat (`2` types):**
  `PROHIBITED_SOFTWARE`, `THREAT_CONTEXT` — trigger `VERIFIED_UNAUTHORIZED` (`resolve_relevant_context:880-889`).

*(Note vs UI Observations: Section 3 noted `"Authorized data transfer"` and `"Authorized configuration changes"`—the actual backend uppercase identifiers are `AUTHORIZED_DATA_TRANSFER` and `APPROVED_CONFIG_CHANGE`.)*

---

## 2. Type-by-Type Scope Evaluation & Gaps (`FND-07`)

[`_scope_allows_incident`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L136-L218) evaluates optional constraints in `metadata_json` (`excluded_rules`, `allowed_rules`, `applicable_archetypes`, `allowed_hosts`, `allowed_users`, `allowed_ips`, `allowed_targets`, `allowed_ports`, `allowed_activities`, `schedule_window`). **However, every single constraint key is optional, and line 154 returns `True, None` whenever `metadata_json` is `{}`:**

| Authorization Type | Required Domain Scope Fields | Actually Enforced on Create / Approve? | Runtime Match Flaws (`FND-07`, `FND-12`) |
|---|---|---|---|
| `AUTHORIZED_SCANNER` | Scanner IP/CIDR, approved targets (`allowed_targets`), ports (`allowed_ports`), rules, time window | **No** | Empty `allowed_targets` / `allowed_ports` / `schedule_window` grants blanket scanner approval for the tenant (`applicability_scope="TENANT_WIDE"` at line 831). Line 768 matches `pat` against flat `ips` (`src` or `dst`), failing directionality. |
| `AUTHORIZED_DNS_SERVER` | Resolver IP, direction (`dst_ips`), port `53`, domain/network scope | **No** | Matches either source or destination IP in `ips`; does not validate destination port `53` unless admin manually adds `"allowed_ports": ["53"]`. |
| `AUTHORIZED_DATA_TRANSFER` | Source, destination (`allowed_targets`), protocol/port, business purpose, validity | **No** | Only checks `match_pattern` (1 IP/domain/host); neither protocol nor source-to-destination pair nor business justification is validated on creation or approval. |
| `APPROVED_EXTERNAL_DESTINATION` | Destination domain/IP (`dst_ips`), permitted traffic, purpose, restrictions | **No** | `resolve_relevant_context:768-771` matches IP/domain regardless of inbound vs outbound direction; `AgentInvestigate:604` omits `domains` completely! |
| `MAINTENANCE_WINDOW` | Approved hosts/devices, change scope, `valid_from`, `valid_until`, timezone | **No** | Allowed to be created/approved with `valid_from=None, valid_until=None` (perpetual maintenance window!); matches by `rule_id` or `pat == "*"` if `has_explicit_scope` is True (`lines 778-791`). |
| `CUSTOMER_EXCEPTION` | Tenant ownership, exception scope, applicable rules, expiration | **Partial** | Tenant + `allowed_rules` checked at runtime if supplied, **but** omitted `allowed_rules` and omitted `valid_until` create an infinite, tenant-wide exception. |
| `APPROVED_CONFIG_CHANGE` | Affected devices, authorized admin (`allowed_users`), change ticket, permitted changes, time window | **No** | `requires_change_ticket=True` blocks auth (`line 809`) only if explicitly set in `metadata_json`; neither `allowed_users` nor `valid_until` nor ticket format is enforced. |

---

## 3. Can One Generic Form Safely Represent All Types?

**No.** Both the `Add Organizational Context Record` form ([`Ais32IntelligencePanel.tsx:1799-1892`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx#L1799-L1892)) and the inline `Edit Scope` form (lines 2534–2577) expose the same generic inputs (`match_pattern`, `allowed_rules`, `valid_until`, `description`, `supporting_evidence`). Neither exposes UI fields for `allowed_targets`, `allowed_ports`, `allowed_hosts`, `allowed_users`, `allowed_activities`, `excluded_rules`, or recurring `schedule_window` (`days_of_week`, `start_hour_utc`, `end_hour_utc`), even though [`_scope_allows_incident`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L170-L216) implements backend checks for all of them!
