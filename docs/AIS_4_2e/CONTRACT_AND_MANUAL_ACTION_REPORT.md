# AIS 4.2e — Rule Contract & Manual Action Center Reconciliation Report

---

## 1. Runtime & Migration Verification

- **Live Server 1 (`http://172.26.41.240`):** Deployed commit `13c2e0c8d9b41f8a6a3ca649d8916c062b229e8b`, Alembic head `026_ais42d_contract_intelligence_and_manual_actions` (`alembic upgrade head` verified during UPLA deploy).
- **Health Check (`/api/health`):** **`healthy`** — `postgresql` `1.37 ms`, `redis_celery` queue `0`, `Qwen/Qwen3-14B-AWQ` `ONLINE`, `circuit_breaker_state: CLOSED`, `active_concurrent_slots: 0/4`.

---

## 2. Audit of the `5` Manually Closed P0 Contract Actions & Guard Fix

Inspection prior to AIS 4.2e deployment proved a **split-brain audit defect**: all five P0 `ManualActionItem` rows had been marked `RESOLVED` by `admin` on `2026-12-11` (`"Testing"`/`"testing"` notes), while every underlying `RuleContractRecord` remained **`HUMAN_APPROVAL_PENDING`**, `batch-history` count was **`0`**, and `certified_incident_coverage_pct` was **`0.0%`**.

**AIS 4.2e Fix (`manual_action_center_service.py`):**
- `resolve_action(..., "RESOLVED")` now rejects `RULE_CONTRACT_CERTIFICATION` items (`HTTP 400`) unless the underlying active `RuleContractRecord` rows are actually `CERTIFIED`/`APPROVED`.
- `reconcile_actions()` automatically reopens any `RESOLVED` `RULE_CONTRACT_CERTIFICATION` item whose contracts remain uncertified and logs `REOPENED_UNVERIFIED_CONTRACT` in `audit_history_json`.

| Action ID | P0 Target Key | Current Status | Prior Note | Reconciliation Audit Result |
|---|---|---|---|---|
| `MA-CERT-C8026636` | `None` | `OPEN` | `Testing` | Reopened via `REOPENED_UNVERIFIED_CONTRACT` (`RuleContractRecord.approval_state=HUMAN_APPROVAL_PENDING`) |
| `MA-CERT-D248C246` | `None` | `OPEN` | `Testing` | Reopened via `REOPENED_UNVERIFIED_CONTRACT` (`RuleContractRecord.approval_state=HUMAN_APPROVAL_PENDING`) |
| `MA-CERT-1A649EA9` | `None` | `OPEN` | `Testing` | Reopened via `REOPENED_UNVERIFIED_CONTRACT` (`RuleContractRecord.approval_state=HUMAN_APPROVAL_PENDING`) |
| `MA-CERT-67F23F2F` | `None` | `OPEN` | `Testing` | Reopened via `REOPENED_UNVERIFIED_CONTRACT` (`RuleContractRecord.approval_state=HUMAN_APPROVAL_PENDING`) |
| `MA-CERT-A8BB43E8` | `None` | `OPEN` | `Testing` | Reopened via `REOPENED_UNVERIFIED_CONTRACT` (`RuleContractRecord.approval_state=HUMAN_APPROVAL_PENDING`) |

---

## 3. Incident-Weighted Contract Coverage & Consolidated Action Queue

From live `POST /api/ais32/contracts/reconcile-inventory?persist=true` and `GET /api/ais32/contracts/coverage-report`:

| Priority Band | Rules | Observed Incidents | Incident Share | Verified Rules | Certified Rules | Blocked Rules |
|---|---:|---:|---:|---:|---:|---:|
| **P0** (Benchmark Priority) | **31** | **24,286** | **99.94%** | **27** | **1** | **4** |
| **P2** (Remaining Historical) | 5 | 14 | 0.06% | 1 | 0 | 4 |
| **P3** (Zero-Incident / Inactive) | 3,826 | 0 | 0.0% | 1,781 | 0 | 2,045 |
| **Total** | **3,862** | **24,300** | **100.00%** | **99.86% inc cov** | **0.0% inc cov** | **0.14% inc cov** |

- **Manual Action Center (`POST /api/ais32/manual-actions/reconcile?persist=true`):**
  - `total_active_candidates`: **`1,497`** | `opened`: **`23`** | `updated`: **`1,474`** | `auto_resolved`: **`2`**
  - Open Breakdown: `RULE_CONTRACT_CERTIFICATION: 1,238`, `FORTISIEM_DEPENDENCY_GAP: 224`, `ORGANIZATIONAL_AUTHORIZATION: 23`, `UNSUPPORTED_RULE_SEMANTICS: 11`, `DEPLOYMENT_APPROVAL: 1` (`P0: 66`, `P1: 208`, `P2: 3`, `P3: 1,220`).
  - Auto-resolved items (`2`): `MA-AUTH-187DA7CC` (`Super`, historical verified context), `MA-ORG-9D7A9E7E`.
