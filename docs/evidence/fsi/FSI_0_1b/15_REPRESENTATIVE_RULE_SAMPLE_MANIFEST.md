# 15 — Representative Rule Sample Manifest (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part D — Task D1)
- **Date:** 2026-11-30
- **Live Retrieval Status:** **`NOT_TESTED / BLOCKED`** (Zero live rules retrieved from `172.26.26.31`; zero authoritative GUI XML reference exports supplied in session)

---

## 1. Non-Benchmark Discovery Target Matrix (`R01`–`R10`)

AIS benchmark cohorts (`AIS_2_6E_FROZEN_20`, `AIS_3_0_INDEPENDENT_HOLDOUT_100`, `AIS_3_3_PILOT_COHORT`, `LOCKED_TEST`) were strictly untouched. When TLS + FNDN + read-only credentials are unblocked, select 10 separate discovery rules covering:

| Slot | Required Rule Characteristic | Retrieved Status | Reference GUI XML Available? |
|---|---|---|---|
| R01 | Single-event rule | `NOT_TESTED` | No |
| R02 | Aggregation and threshold | `NOT_TESTED` | No |
| R03 | Multiple `<SubPattern>` blocks | `NOT_TESTED` | No |
| R04 | Time-window correlation | `NOT_TESTED` | No |
| R05 | Nested mandatory `WHERE` conditions | `NOT_TESTED` | No |
| R06 | `<Exception>` or exclusion clause | `NOT_TESTED` | No |
| R07 | Watchlist dependency | `NOT_TESTED` | No |
| R08 | Lookup-table dependency (`LookupTableGet`/`Has`) | `NOT_TESTED` | No |
| R09 | Built-in rule | `NOT_TESTED` | No |
| R10 | Custom or organization-scoped rule | `NOT_TESTED` | No |
