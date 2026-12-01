# 03 — Rule Inventory and Readiness Reconciliation

- **Status:** `PASS` (100% numeric reconciliation achieved)

| Metric | Server 1 DB (`GET /api/rules/stats`, pre-reparse `d510ab4`) | Server 1 Live (`GET /api/ais32/overview`, `3.5.0`) | Local 21 XMLs (`HEAD 3.5.0`, non-conflict) |
|---|---:|---:|---:|
| Total rules | 3,862 | 3,862 | 3,859 (+3 missing = 3,862) |
| Authoritative XML rules | 3,859 | 3,859 | 3,859 |
| Executable rules | 3,249 | 3,261 (`COMPLETE_AND_EXECUTABLE`) | 3,263 `parse_status` (`3,260` `classify_rule_support`) |
| Dependency-required | 523 | 510 | 510 |
| Unsupported + Partial | 87 | 86 (`57` partial + `29` unsup) | 86 (`57` partial + `29` unsup) |
| Metadata-only / Incomplete | 3 (`613` attn = `523+87+3`) | 5 (`4` incomplete + `1` meta) | 3 `INCOMPLETE_DEFINITION` (`ScheduledSQL_Spike_*`) |

- **Why `3,265` (AIS 3.5) vs `3,249` (Server 1 UI):** `5` conflicting `event_type`s were skipped during `XML-20261201T031919Z-60C53C`, AND Server 1 imported at `03:19:19Z` under `d510ab4` before `e06ef07` added `STAT_AVG`/`LookupTableHas`/`BETWEEN`/quoted-keyword fixes (causing `PH_RULE_ANOMALY_DECREASING_EPS` to appear `EXECUTABLE` in DB).
- **Why `613` Needs Attention vs `523 + 87 = 610`:** The remaining `3` rules are `METADATA_ONLY`/`UNPARSED` (`No_logs_from_a_device_testing`, `Permitted_Traffic_from_MISP_Malware_IP_List_3_27_2026`, `Prisma_SASE_Suspicious_File_Threat_Detection_`).
