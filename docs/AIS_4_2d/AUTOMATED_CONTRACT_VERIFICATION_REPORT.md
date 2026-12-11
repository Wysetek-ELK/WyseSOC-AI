# AIS 4.2d — Automated Contract Verification Report

**Execution Endpoint:** `POST /api/ais32/contracts/reconcile-inventory?persist=true`  
**Execution Banner (Live Server 1):** `Reconciled 3862 rule contracts (3830 created, 32 updated, 1 certified preserved).`  
**LLM Inference Calls Executed for Verification:** `0` (`100%` deterministic)

---

## 1. Live Contract Lifecycle Distribution (`3,862` Rules)

| Lifecycle State | UI Card Count | Notes & Semantics |
|---|---:|---|
| **Total Rules Inventoried** | `3,862` | Exact match against PostgreSQL `rules` table |
| **Certified (`CERTIFIED` / `APPROVED`)** | `1` | Preserved intact because rule hash, dependencies & verification remained valid |
| **Machine Verified (`MACHINE_VERIFIED` total)** | `1,808` | Passed deterministic 16-point technical verification (includes `1,807` `HUMAN_APPROVAL_PENDING` + `1` `ELIGIBLE_MACHINE_VERIFIED`); **never treated as human certification** |
| **Pending Human Approval (`HUMAN_APPROVAL_PENDING`)** | `1,807` | Ready for risk-based human review or batch certification |
| **Batch Eligible** | `1,799` | Satisfy all 8 Section 7 prerequisites (authoritative XML, 16-point PASS, resolved deps, non-statistical, AST equiv key, non-stale) |
| **Blocked (`BLOCKED`)** | `2,051` | Unresolved FortiSIEM dependencies (`Group@...` / `DeviceToCMDBAttr:...`), unsupported correlation operators (`FOLLOWED_BY`, `LookupTableHas`, etc.), or missing XML |
| **Stale (`STALE`)** | `2` | Previously certified/reviewed contracts invalidated cleanly upon rule hash/dependency/verification drift |
| **Provisional (`PROVISIONAL`)** | `0` | Zero contracts left un-evaluated after inventory run (`3,850 -> 0`) |
| **Rejected (`REJECTED`)** | `0` | None batch-rejected |

---

## 2. 16-Point Deterministic Verification Design (`RuleContractIntelligenceService`)

Every rule undergoes deterministic evaluation without any LLM invocation:
1. Authoritative XML definition presence (`source_type == AUTHORITATIVE_XML` and verified trigger logic)
2. Rule version recorded (`current_version_number >= 1`)
3. Mandatory `WHERE` / `IF` AST conditions parsed
4. Event filter predicates parsed
5–7. Event group, Device group, and Network/Application reference-list dependency resolution via `resolve_tenant_dependencies_from_rows`
8–11. Aggregation logic, grouping attributes (`GROUP BY`), thresholds, and correlation time window extraction
12. Unsupported correlation operator screening (`TEMPORAL_SEQUENCE_FOLLOWED_BY`, `LookupTableHas`, etc.)
13. Required evidence fields populated
14. Trigger condition resolution (`successfully_parsed` or statistical AST parse via `allow_statistical_evaluation=True`)
15. Archetype verdict semantics (`tp_criteria` & `fp_criteria` non-GENERIC_UNKNOWN)
16. Deterministic execution correctness

## 3. Sample Live Inspection (`PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST`)

- Inspected live in Agent Intelligence Studio Contract Drawer (`DRC-PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST-V1`):
- `Support Classification`: `COMPLETE_AND_EXECUTABLE`, `Window`: `600s`, `Aggregation`: `COUNT(*) >= 1`, `Mandatory Fields`: `network.source_ip, security.event_type, event.timestamp`.
- `16-Point Deterministic Verification`: **PASSED (`16/16` checks `PASS`, `0` blockers)**.
