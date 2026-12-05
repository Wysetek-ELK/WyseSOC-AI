# Telemetry Completeness & Attribute Recovery Report

## 1. Cycle 4b Recoverable Attribute Normalization (`3/6` `INSUFFICIENT_EVIDENCE` -> `RULE_SATISFIED`)

Inspecting the 6 pre-Cycle 4b `INSUFFICIENT_EVIDENCE` DEV20 incidents (`155, 12331, 11990, 18988, 8562, 12942`) proved 3 failed strictly from missing attribute aliases in `deterministic_rule_engine.py`:

| Incident | Rule ID | Missing Attribute Before C4b | Telemetry Already Present in Raw Events | Post-C4b Deterministic Result |
|---|---|---|---|---|
| `155` | `PH_RULE_UNAUTH_DNS_QUERY` | `ipProto = 17` | `"IP Protocol": "17 (UDP)"`, `"proto": 17` | **`RULE_SATISFIED`** |
| `12331` | `PH_RULE_HEAVY_TCP_PORT_SCAN` | `ipProto = 6` | `"IP Protocol": "6 (TCP)"`, `"proto": 6` | **`RULE_SATISFIED`** |
| `11990` | `PH_RULE_FGT_Config_Change` | `reptModel`, `osObjName`, `configValue` | `"Reporting Model": "FortiOS"`, `"Object Name": "Test"`, `"Config Value": "status[enable->disable]"` | **`RULE_SATISFIED`** |

- Overall DEV20 deterministic breakdown after Cycle 4b: **`13` `RULE_SATISFIED`**, **`3` `INSUFFICIENT_EVIDENCE`** (`18988`, `8562`, `12942`), **`4` `UNSUPPORTED_RULE`** (`12440`, `13445`, `18092`, `21614`).

## 2. Read-Only Paginated Complete Event Acquisition (`POST /api/fortisiem/incident/{id}/acquire-complete-events`)

Implemented bounded paginated `triggeringEvents` + optional `eventQuery` snapshot retrieval (`frozen_db_mutated: false` enforced by read-only `SELECT` query, zero DB writes to `incident_events`).

| Incident | Frozen DB Events | Method Used | Retrieved Events | Completeness Status | Frozen DB Mutated | Snapshot SHA-256 (prefix) |
|---|---:|---|---:|---|---|---|
| `18988` | 100 | `PAGINATED_TRIGGERING_EVENTS` | 100 | `RETRIEVED_UNKNOWN_TOTAL` | `False` | `86aaf3adca93ebcd...` |
| `8562` | 100 | `PAGINATED_TRIGGERING_EVENTS` | 0 | `EMPTY_UPSTREAM` | `False` | `4f53cda18c2baa0c...` |
| `12942` | 100 | `PAGINATED_TRIGGERING_EVENTS` | 0 | `EMPTY_UPSTREAM` | `False` | `4f53cda18c2baa0c...` |

- **Finding:** FortiSIEM Supervisor `pub/incident/triggeringEvents` for `18988` capped returned events at `100` (`frozen_db_event_count=100`, rule threshold `>= 500`), while older incidents `8562` and `12942` returned `0` events live (`EMPTY_UPSTREAM` cache age-out). Honest `INSUFFICIENT_EVIDENCE` / `INCOMPLETE_OR_UNKNOWN_POPULATION_TRIGGER_UNRESOLVED` uncertainty is preserved on all 3.

## 3. Verified Explicit `UNSUPPORTED_RULE` Boundaries (`4/20`)

- `12440`, `13445`, `21614`: `STATISTICAL_BASELINE_FUNCTION` (`STAT_AVG`, `STAT_STDDEV` against historical multi-day baseline profiles).
- `18092`: `CROSS_SUBPATTERN_JOIN` (`ExcessiveDNSFromFlow.srcIpAddr = ExcessiveDNSFromServer.srcIpAddr`).
- In Stage D Final, Mode C Governance placed **`HOLD` (`UNSUPPORTED_RULE_SEMANTICS`) -> `NOT_ISSUED`** on all `4/4` (`100%` fail-closed accuracy).
