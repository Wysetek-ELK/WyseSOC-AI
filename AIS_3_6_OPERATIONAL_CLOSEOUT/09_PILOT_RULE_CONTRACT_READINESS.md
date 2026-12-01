# 09 — Pilot Rule Contract Readiness (`0/4 Approved`)

All 4 rules in `AIS_3_3_PILOT_COHORT` now have authoritative XML definitions imported and normalized structured contract drafts in `/agent-intelligence-studio`, but **`0 / 4` are approved** (`approval_state = PROVISIONAL`):

| Pilot Rule ID | Pilot Incidents | Window | Dependencies | Contract Status | Live SHA Prefix |
|---|---:|---:|---|---|---|
| `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST` | 22 | 600s | 3 Web `EVENT_GROUP`s | `PROVISIONAL` | Verified via API |
| `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | 12 | 180s | 2 `EVENT_GROUP`, 2 `REFERENCE_LIST`, 1 `DEVICE_GROUP` | `PROVISIONAL` | Verified via API |
| `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` | 5 | 3,600s | 3 Web `EVENT_GROUP`s | `PROVISIONAL` | Verified via API |
| `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST` | 1 | 3,600s | 3 Web `EVENT_GROUP`s | `PROVISIONAL` | Verified via API |

No rule contract was auto-approved. Owner human review in `/agent-intelligence-studio -> Rule Contracts` is mandatory after Gate `K04` dependency resolution.
