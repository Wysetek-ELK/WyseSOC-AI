# 12 — Live CMDB Report Query Validation (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part C — Task C3)
- **Date:** 2026-11-30
- **Live Execution Status:** **`BLOCKED`**

---

## 1. Test Results Summary (`Tests 1–5`)

| Test | Description | Status | Blocker |
|---|---|---|---|
| **Test 1** | Basic CMDB query (`/phoenix/rest/query/cmdb`) | **`BLOCKED`** | TLS self-signed `CN=localhost` (no SAN) on `172.26.26.31` + no Server 1 credential reuse + missing FNDN request schema. |
| **Test 2** | Rule metadata query | **`BLOCKED`** | Dependent on Test 1 & Task C2 `/cmdb/schema`. |
| **Test 3** | Complete XML (`rule_xml`) query | **`BLOCKED`** | Dependent on Task C2 confirming whether `rule_xml` is publicly exposed. |
| **Test 4** | Rule identity, built-in/custom & org mapping | **`BLOCKED`** | Requires live query responses. |
| **Test 5** | Completeness validation | **`BLOCKED`** | Requires live query responses. |

Recorded cleanly in `CMDB_QUERY_TEST_RESULTS.json` (`tests_executed: 0`, `status: "BLOCKED"`).
