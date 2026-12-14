# AIS 4.2g Rule Contract & Manual Action Reconciliation Report

## 1. Priority Rule Contract Status (`GET /api/ais32/contracts/coverage-report`)
- **Total Imported Rules:** `3862` (`3861` active, `36` associated with `24300` incidents)
- **Deterministically Verified Coverage:** `99.86%` | **Certified Coverage:** `98.23%` (`23,871 / 24,300` incidents across `6` certified P0 contracts)

### P0 Breakdown (`31` Rules = `24286` Incidents = `99.94%` Coverage)
| State | Count | Notes |
|---|---:|---|
| **`CERTIFIED`** | **`6`** | Already certified `v3`/`v4`: `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST`, `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT`, `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES`, `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST`, `PH_RULE_FGT_Config_Change`, `PH_RULE_ACCOUNT_LOCKOUT_SYSTEM`. |
| **`HUMAN_APPROVAL_PENDING` (Batch Eligible)** | **`16`** | `16` P0 contracts across `16` equivalence groups passing all `16/16` deterministic checks with resolved dependencies (`priority_tier=P0&only_eligible=true`). Ready for single human certification batch in Studio. |
| **`HUMAN_APPROVAL_PENDING` (Individual Review)** | **`5`** | Anomaly baseline rules (`PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT`, `PH_RULE_ANOMALY_DNS_DEST`, `PH_RULE_ANOMALY_DECREASING_EPS`, `PH_RULE_ANOMALY_TRAFFIC_DENIED_INBOUND_PORT`, `PH_RULE_ANOMALY_OUTBOUND_AGGR_DENY`) flagged for individual human judgment on statistical baseline semantics. |
| **`BLOCKED` (`VERIFICATION_PENDING`)** | **`4`** | Blocked on unresolved `Group@` dependencies (`20` incidents): `PH_Rule_MISP_MalwareIP_Inbound` (`17`), `PH_RULE_EXCESS_FAILED_LOGON_SERVER` (`1`), `PH_RULE_ANOMALY_SUCCESSFUL_LOGON` (`1`), `PH_RULE_IPS_SQL_INJECTION` (`1`). |
| **Total P0** | **`31`** | Exact match (`6 + 16 + 5 + 4 = 31`). (Plus `5` P2 rules: `1` pending batch-eligible, `4` blocked; and `3,826` zero-incident P3 rules). |

---

## 2. Manual Action Reconciliation (`POST /api/ais32/manual-actions/reconcile?persist=true`)
- **Total Candidate Records:** `1517` -> **`1453 OPEN`**, **`64 AUTO_RESOLVED`** (`59` newly auto-resolved in AIS 4.2g; `0` unresolved stale certified P0 actions).

| Domain / Category | Before (AIS 4.2f) | Auto-Resolved (Total) | Open After (AIS 4.2g) | Reconciliation Actions Applied |
|---|---:|---:|---:|---|
| **`ORGANIZATIONAL_AUTHORIZATION`** | `24 OPEN` | `27` | **`13 OPEN`** (`11` P0 + `2` P1) | Deduplicated `DEV20`+`H100` overlaps by `(customer, context_type)`, stripped `AIS_3_3_PILOT_COHORT` leakage (`15818`/`15884`/etc.), eliminated false port-53 DNS requests from scan/bogon rules, added `2` `SECURITY_POLICY` review queue actions. |
| **`RULE_CONTRACT_CERTIFICATION`** | `1,239 OPEN` *(incl. 6 stale certified P0)* | `8` | **`1,233 OPEN`** (`21` P0, `1` P2, `1,211` P3) | Auto-resolved all `6` stale P0 `OPEN` actions for already-certified contracts + `2` P3/duplicate items; embedded live `contract_version` & `contract_hash`. |
| **`FORTISIEM_DEPENDENCY_GAP`** | `224 OPEN` | `29` | **`195 OPEN`** (`9` P0, `186` P1) | Auto-resolved runtime `PH_DYNLIST_*` / `WATCHLIST@*` / `STATIC_WATCHLIST` & `VERIFIED_EMPTY` items (`MA-DEP-E43A548E`, etc.); removed `[:5]` incident-impact truncation (e.g., `Group@PH_SYS_MAL_IP_MISP` now reports exact `17`). |
| **`UNSUPPORTED_RULE_SEMANTICS`** | `11 OPEN` | `0` | `11 OPEN` (`2` P2, `9` P3) | Preserved pending AST/rule support expansion. |
| **`DEPLOYMENT_APPROVAL`** | `1 OPEN` | `0` | `1 OPEN` (`P1`) | Preserved operational verdict publication gate (`DISABLED`). |
