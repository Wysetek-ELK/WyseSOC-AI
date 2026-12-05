# Dependency Semantic Verification Report (Section 4A, 4B, 4C Closeout)

- **Required DEV20 Dependencies:** `20`
- **Authoritative Group Exports:** `20/20` (`unresolved_count = 0`, `cmdb_inferred_count = 0`)

## 1. Resolution of Section 4A — `Group@PH_SYS_APP_DNS_SERVER` (`0` vs `4` Attribution)

- **Root Cause:** In `backend/app/services/deterministic_rule_engine.py`, multi-group predicates such as Incident `155` (`srcIpAddr NOT IN (Group@PH_SYS_APP_DNS_SERVER, Group@PH_SYS_APP_ACCELOPS, Group@PH_SYS_DEVICE_FSM)`) expanded all group members as a combined set (`0 ∪ 4 ∪ 4 = 4` unique IPs from `PH_SYS_APP_ACCELOPS` / `PH_SYS_DEVICE_FSM`), while `_summarize_dependency_predicates()` recorded only `pnode.values[0]` (`Group@PH_SYS_APP_DNS_SERVER`) as `"dependency_identifier"`.
- **Verification:** `PH_SYS_APP_DNS_SERVER` genuinely contains `0` discovered host IPs and `4` application packages (`app_packages`).
- **Fix Implemented:** `_summarize_dependency_predicates()` now emits `dependency_identifiers`, `is_multi_group_predicate`, `combined_union_member_count`, and per-group `per_dependency[]` metrics (`host_ip_count`, `app_package_count`, `selected_membership_type`, `resolved_member_count`, `verification_status`). `UniversalPromptEngine._fmt_dep_pred()` renders all groups individually plus `union_n` in the LLM prompt.

## 2. Resolution of Section 4B — `Group@PH_SYS_EVENT_PermitNetTraffic` (`245` vs `261` vs `654`)

- **Root Cause:** Identical single-label bug on multi-group `eventType IN (...)` tuples:
  - `12942`: `Group@PH_SYS_EVENT_PermitNetTraffic` alone -> **`245`** members.
  - `12331`, `8562`: `(PermitNetTraffic[245], NetflowTraffic[4], BiNetflowTraffic[12])` union -> **`261`** members.
  - `155`: `(PermitNetTraffic[245], DenyNetTraffic[393], NetflowTraffic[4], BiNetflowTraffic[12])` union -> **`654`** members.
- **Verification:** Authoritative DB memberships were never corrupted; `test_multi_group_predicate_attribution_dns_server_and_event_groups` and live Server 1 runs confirm accurate per-group separation.

## 3. Resolution of Section 4C — `Group@PH_SYS_DEVICE_FSM` `NOT IN` Authenticity Defect

- **Root Cause:** `FortiSIEMService.verify_cohort_dependency_authenticity()` previously flagged missing customer reporting firewalls (`172.26.31.254`, `172.27.31.254`, `OnpremDemoCollector`, etc.) against `Group@PH_SYS_DEVICE_FSM` simply because `"DEVICE_" in ident`.
- **Fix Implemented:** Updated `verify_cohort_dependency_authenticity()` to parse predicate ASTs (`RuleExpressionParser` + fallback regex for unsupported statistical/join rules) and inspect `(attribute, operator)` usages. Since all 6 DEV20 references to `PH_SYS_DEVICE_FSM` are `NOT_IN` predicates on `srcIpAddr` / `hostIpAddr`, `positive_reporting_device_match_required` is `false`.
- **Live Server 1 Post-Deploy Verification:**
  - `completeness_status`: **`AUTHORITATIVE_COMPLETE`**
  - `missing_cohort_reporting_devices`: **`[]`**
  - `predicate_usages`: `6` entries (`155`, `4317`, `12331`, `8562`, `12942`, `18092` — all `NOT_IN`)
