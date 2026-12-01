# 02 — Live Rule Reparse Execution & Results (`POST /api/rules/reparse`)

- **Executed Via:** Authenticated Admin Chrome session on `http://172.26.41.240/detection-intelligence`
- **Endpoint:** `POST /api/rules/reparse` (`backend/app/api/rules.py:799-803`, supports full authoritative XML reparse; no `?dry_run` flag exists in current endpoint)
- **Evaluator Version Applied:** `3.5.0`
- **Total XML Rules Reparsed:** `3859`
- **Database Rows Updated (`updated_count`):** `64`
- **Immutable `RuleVersion` Rows Preserved:** Yes (no historical rows deleted or rewritten)

## Reparse Status Breakdown (`POST /api/rules/reparse` Response)

| Persisted `parse_status` | Count After Reparse |
|---|---:|
| `EXECUTABLE` | 3263 |
| `DEPENDENCY_REQUIRED` | 510 |
| `PARTIALLY_SUPPORTED` | 57 |
| `UNSUPPORTED` | 29 |
| **Total XML Rules Reparsed** | **3859** |

## Critical Correction Verified

- `PH_RULE_ANOMALY_DECREASING_EPS` (6 DB/dev incidents) transitioned from false `EXECUTABLE` / `ELIGIBLE` / `ACTIVE` -> `UNSUPPORTED` / `BLOCKED_UNSUPPORTED_SYNTAX` / `BLOCKED`.
- UI verification on `/detection-intelligence` after reparse confirmed live cards displaying `Executable Rules: 3,263` and `Needs Attention: 599 (510 deps · 86 unsupported)`.
