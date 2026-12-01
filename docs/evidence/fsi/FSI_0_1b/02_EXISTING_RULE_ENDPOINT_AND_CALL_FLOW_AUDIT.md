# 02 — Existing Rule Endpoint and Call-Flow Audit (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part A — Task A2)
- **Date:** 2026-11-30

---

## 1. Existing Rule-Related Endpoints Resolved from Code

| Endpoint Fragment / Full Path | Present in Codebase? | Code Location | Trigger Mechanism | Single vs Bulk | Returns Complete XML? | Identifier Required | Documented / Supported for 7.6.0? | Fallback & Failure Behavior |
|---|---|---|---|---|---|---|---|---|
| `/phoenix/rest/pub/rule/{id}` | **Yes** | `fortisiem_service.py:852` | `sync_all_rules_from_siem`, `pull_rule_and_register`, `_auto_create_rule_from_incident` | Single | Assumed by parser, unverified | `rule_identifier` (`event_type` / `rule_id`) | **Not confirmed** in FortiSIEM 7.6.0 docs | Falls through loop on non-200 or parse failure |
| `/phoenix/rest/pub/rule?ruleId=` | **Yes** | `fortisiem_service.py:853` | Same as above | Single | Assumed, unverified | `rule_identifier` | **Not confirmed** in FortiSIEM 7.6.0 docs | Falls through loop |
| `/phoenix/rest/pub/rule?name=` | **Yes** | `fortisiem_service.py:854,858` | Same as above | Single | Assumed, unverified | `rule_identifier` or `rule_name` | **Not confirmed** in FortiSIEM 7.6.0 docs | Falls through loop |
| `/phoenix/rest/config/rule/{id}` & `?name=` | **Yes** | `fortisiem_service.py:855-856,859` | Same as above | Single | Assumed, unverified | `rule_identifier` or `rule_name` | **Not confirmed** in FortiSIEM 7.6.0 docs | Falls through loop |
| `/phoenix/rest/incident/ruleDetail?incidentId=` | **Yes** | `fortisiem_service.py:861` | Only when `incident_id` is passed (`_auto_create_rule_from_incident`) | Single | Assumed, unverified | `incident_id` | **Not confirmed** in FortiSIEM 7.6.0 docs | Returns `None` after all 8 probes |
| `/phoenix/rest/pub/incident` | **Yes** | `fortisiem_service.py:136,148` | `sync_all_rules_from_siem` (discovers rules indirectly from incidents) | Bulk (up to 500/call) | **No** (incident metadata only) | Time window (`timeFrom`, `timeTo`) | **Yes** (JSON Incident API 6.3–7.6) | Falls back to `fixtures/Incident json.zip` if empty |
| `/phoenix/rest/dataRequest/rule` | **No** | Not in codebase | N/A | N/A | N/A | N/A | Internal KB / UI endpoint (not public `/pub/`) | N/A |
| `/phoenix/rest/query/cmdb/schema` | **No** | Not in codebase | N/A | N/A | N/A | N/A | **Yes** (Public CMDB Query API 7.1–7.6) | N/A |
| `/phoenix/rest/query/cmdb` | **No** | Not in codebase | N/A | N/A | N/A | N/A | **Yes** (Public CMDB Query API 7.1–7.6) | N/A |

---

## 2. Silent Failure, Auth Error & False-Success Bugs Detected

Inspection of `fortisiem_service.py:867-889`, `_parse_json_rule()` (`343-422`), `_parse_xml_rule()` (`438-570`), and `_auto_create_rule_from_incident()` (`740-802`) reveals **five concrete failure-handling defects**:

1. **HTTP 401/403 Auth Failures Silently Swallowed:** `fetch_rule_from_siem()` only checks `if res.status_code == 200:`. A `401 Unauthorized` or `403 Forbidden` is silently ignored and treated identically to `404 Not Found` (unlike `_query_live_siem_endpoints()` which explicitly raises `502` on `401/403`).
2. **HTML Login Page / Generic XML Risk:** If an endpoint returns `HTTP 200` with an HTML login page (`<html>...`) or generic landing XML (`<error>...</error>`), `_parse_xml_rule()` checks `root.findtext("Name") ... or fallback_name or fallback_id` — if `ET.fromstring` succeeds on XHTML/XML, it returns a **valid-looking dict with `pattern_logic=""`** and `source="AUTHORITATIVE_XML_IMPORT"`!
3. **JSON Metadata Accepted Without Pattern Logic:** `_parse_json_rule()` returns a dict whenever `"name"`, `"ruleName"`, or `"eventType"` is present, even when `pattern_logic == ""` (`has_authoritative_logic == False`).
4. **`_auto_create_rule_from_incident()` Accepts Empty `live_rule`:** At `ingestion_service.py:754`, `if live_rule:` runs without checking `has_executable_rule_syntax(live_rule.get("pattern_logic"))`, potentially persisting a metadata-only response as `FORTISIEM_LIVE_RULE_API`.
5. **Runtime `incidentDetail` Written Into `Rule.pattern_logic` on Fallback:** At `ingestion_service.py:784-815`, when `fetch_rule_from_siem()` returns `None`, `_auto_create_rule_from_incident()` sets `pattern = str(raw_data.get("incidentDetail") or json.dumps(raw_data.get("incidentDetailJson")))` and stores runtime incident counters directly in `Rule.pattern_logic` (bypassing the fix previously applied in `sync_all_rules_from_siem()` line 243).
6. **Fixture Fallback on Rule Sync:** `sync_all_rules_from_siem()` (`fortisiem_service.py:162-175`) falls back to `fixtures/Incident json.zip` unconditionally if `discovered_incidents` is empty — **without checking `FORTISIEM_MOCK_FALLBACK` or `APP_ENV == "production"`**! (Though note fixture fallback creates incident-derived stubs, not full XML rules.)
