# AIS 4.2d — Incident-Weighted Rule Coverage Report

**Authoritative Source:** Live Server 1 `GET /api/ais32/contracts/coverage-report` (executed after full `3,862`-rule deterministic reconciliation on `6a6ff4f4ca507ea31edcc7fb799b72caf5a78823`)

---

## 1. Global Coverage Summary

| Metric | Live Value |
|---|---:|
| Total Synchronized FortiSIEM Rules | `3,862` |
| Active Rules | `3,861` |
| Rules Associated with Observed Incidents | `36` (`0.93%` of rules) |
| Total Observed Incidents in Live DB | `24,300` |
| Deterministically Verified Incident Coverage | **`99.86%`** |
| Human-Certified Incident Coverage | `0.00%` (`1` certified rule currently has `0` historical incidents; `1,799` batch-eligible contracts awaiting human sign-off) |
| Blocked Incident Coverage | **`0.14%`** (`34` incidents across unresolved dependencies / unsupported operators) |

---

## 2. Priority Tier Breakdown (P0–P3)

| Priority Tier | Scope Definition | Rules Count | Incident Count | Share of Total Incidents | Cumulative Incident Coverage |
|---|---|---:|---:|---:|---:|
| **P0** | Rules linked to development/benchmark cohorts | `31` | `24,286` | `99.94%` | `99.94%` |
| **P1** | Top remaining high-volume incident rules | `0` | `0` | `0.00%` | `99.94%` |
| **P2** | Remaining historical incident rules | `5` | `14` | `0.06%` | `100.00%` |
| **P3** | Rules with zero observed incidents | `3,826` | `0` | `0.00%` | `100.00%` |
| **Total** | All FortiSIEM rules | **`3,862`** | **`24,300`** | **`100.00%`** | **`100.00%`** |

---

## 3. Top Incident Coverage Concentration

Just **8** batch-eligible `P0` contract groups cover **`23,972` / `24,300` (`98.65%`)** of all observed incidents:
1. `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST` (`FIREWALL_POLICY_ENFORCEMENT` / `WEB_FILTER_POLICY`) — `23,103` incidents (`95.07%`), `EQ-FIREWALL_POLICY_ENFORCEMENT-be75554b0dde16e7`, `16/16` checks `PASS`.
2. `NETWORK_SCANNING` (`EQ-NETWORK_SCANNING-fcccf3ea91ebe2a3`) — `273` incidents, `16/16` checks `PASS`.
3. `FIREWALL_POLICY_ENFORCEMENT` (`EQ-FIREWALL_POLICY_ENFORCEMENT-84164bd98394a75e`) — `236` incidents, `16/16` checks `PASS`.
4. `FIREWALL_POLICY_ENFORCEMENT` (`EQ-FIREWALL_POLICY_ENFORCEMENT-8c14cbfdf4128a6b`) — `140` incidents, `16/16` checks `PASS`.
5. `CONFIGURATION_CHANGES` (`EQ-CONFIGURATION_CHANGES-19b5920e309c810b`) — `118` incidents, `16/16` checks `PASS`.
6. `DNS_ANOMALIES` (`EQ-DNS_ANOMALIES-91630b39c420bdf9`) — `46` incidents, `16/16` checks `PASS`.
7. `DATA_EXFILTRATION` (`EQ-DATA_EXFILTRATION-c44227d2e1d28227`) — `46` incidents, `16/16` checks `PASS`.
8. `DATA_EXFILTRATION` (`EQ-DATA_EXFILTRATION-8c2ee93180b0513f`) — `46` incidents, `16/16` checks `PASS`.

## 4. Operational Implication

Certifying just the **`31` P0 contracts** (accessible via the default **Actionable Pending** queue sorted by incident volume) transitions verified + human-certified incident coverage from **`0.00%`** to **`>99.8%`**, eliminating manual review of `3,826` zero-incident P3 rules.
