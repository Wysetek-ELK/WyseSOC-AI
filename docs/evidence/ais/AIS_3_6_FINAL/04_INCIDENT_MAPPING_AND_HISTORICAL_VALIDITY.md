# 04 — Incident Mapping and Historical Validity

- **Status:** `PASS` (Distinction verified; historical validity `0%` honestly reported)

| Coverage Level | Server 1 Live API | True Under AIS 3.5 (`3.5.0`) |
|---|---|---|
| 1. Incident mapped to rule identity | `13,347 / 13,347 (100.00%)` | `13,347 / 13,347 (100.00%)` |
| 2. Mapped to authoritative XML definition | `13,337 / 13,347 (99.93%)` | `13,337 / 13,347 (99.93%)` |
| 3. Mapped to verified rule version | `0 / 13,347 (0.00%)` | `0 / 13,347 (0.00%)` |
| 4. Historically valid rule version (`VERIFIED_EFFECTIVE`) | `0 / 13,347 (0.00%)` | `0 / 13,347 (0.00%)` |
| 5. Executable logic & resolved dependencies | `20 / 13,347 (0.15%)` | `14 / 13,347 (0.10%)` (`6` `PH_RULE_ANOMALY_DECREASING_EPS` are `STAT_AVG`) |
| 6. Dependency-required incidents | `13,298` (pre-reparse) | `13,233 / 13,347 (99.15%)` |
| 7. Unsupported / Partial / Missing XML | `29` + `10` missing | `71` `UNSUPPORTED` + `19` `PARTIAL` + `10` `MISSING_XML` |

- **Missing Custom Rules Status:** All 3 custom rules remain absent on Server 1 and in the 21 XML exports. Only `Prisma_SASE_Suspicious_File_Threat_Detection_` has affected incidents (`10` incidents; `0` in `AIS_3_3_PILOT_COHORT`).
