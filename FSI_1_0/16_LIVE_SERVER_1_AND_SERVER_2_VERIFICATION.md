# 16 — Live Server 1 & Server 2 Verification Report

- **Deployed Server 1 SHA:** `ee7c18528cca1a27fcc432ab80614cc6e8e37959` (`/opt/wysesoc-ai`, `feature/phase3-compact-ui`, Migrations `021` & `022` applied via UPLA `upla-20261130-155857-401fce` and `upla-20261130-161742-2135cb`).
- **Live Server 1 PostgreSQL Pre-Import Baseline (`GET /api/rules/stats`, `/api/rules/mapping/coverage`):**
  - `47` rules (`46` active, `1` inactive; `28` non-empty `pattern_logic`; `2` XML `raw_rule_text`; `0` parsed/executable under Migration `021` prior to upload).
  - `13,347` incidents.
- **Live Server 1 `Rule (1).xml` (`200` Rules) Import & Idempotency (`http://172.26.41.240/detection-intelligence`):**
  - During the first `POST /api/rules/xml/confirm` (`e95788ee`), `113` rules committed before hitting PostgreSQL `VARCHAR(256)` overflow on `Rule.data_source` (`603` chars in `PH_RULE_BRUTEFORCE_LOGON_SUCCESS`).
  - Deployed Migration `022_fsi10_pg_widen_datasource` (`data_source` -> `TEXT`) + SQL savepoints + lightweight bulk `RuleMappingService.reconcile_incidents()`, then re-ran `Rule (1).xml` import (`XML-20261130T162343Z-2B6879`) -> **HTTP `200 OK` (`0` errors)**:
    - `total_rules`: **`245`** (`200` `authoritative_xml_rules`, `45` legacy `metadata_only_rules`)
    - `executable_rules`: **`182`**
    - `dependency_blocked_rules`: **`15`** (`40` `RuleDependency` rows: `27 EVENT_GROUP`, `3 DEVICE_GROUP`, `2 REGEX_LIST_GROUP`, `2 CMDB_THRESHOLD_ATTR`, `6 DYNAMIC_WATCHLIST_OUTPUT`)
    - `unsupported_rules`: **`3`** (`0` invalid)
    - `incident_mapping_coverage_pct`: **`97.85%`** (`13,060 / 13,347` incidents mapped; `1` incident matched an authoritative `Rule (1).xml` rule: `PH_RULE_ACCOUNT_LOCKOUT_SYSTEM` -> Incident `7515`).
    - Second identical re-upload preview returned `total_detected: 200, new: 0, updated: 0, unchanged: 200`.
- **Bounded Live Incident Smoke Verification (Incident `7515`, `PH_RULE_ACCOUNT_LOCKOUT_SYSTEM` v1):**
  - UI renders the imported authoritative XML description cleanly ([05_incident_7515_xml_rule_context.png](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/FSI_1_0/screenshots/05_incident_7515_xml_rule_context.png)).
  - Triggering `POST /api/incidents/38e2f5e6-b54c-4e07-a7fb-1cf3335c56df/ai-verdict` returned `200 OK` and **correctly enforced preflight governance** (`execution_provenance: "PREFLIGHT_ABSTENTION"`, `validation_status: "DRAFT_NOT_APPROVED"`, `governance_reasons: ["NO_ACTIVE_POLICY_VERSION"]`, `0` tokens) rather than bypassing unapproved policy gates to invoke Server 2.
  - `/api/health` confirms Server 2 (`Qwen/Qwen3-14B-AWQ`) remains `ONLINE` (`circuit_breaker_state: CLOSED`) and unmodified.
- **Screenshots Captured:** [01_xml_import_confirmation.png](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/FSI_1_0/screenshots/01_xml_import_confirmation.png), [02_rule_management_updated.png](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/FSI_1_0/screenshots/02_rule_management_updated.png), [03_rule_drawer_overview.png](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/FSI_1_0/screenshots/03_rule_drawer_overview.png), [04_rule_drawer_versions.png](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/FSI_1_0/screenshots/04_rule_drawer_versions.png), [05_incident_7515_xml_rule_context.png](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/FSI_1_0/screenshots/05_incident_7515_xml_rule_context.png).
