# Phase 2d.1 — Deferred Operational Intelligence Dispositions & Audit Summary

- **Governance Closeout Status:** All `29` historically `AUTO_RESOLVED` organizational authorization gaps are now **`OPEN`** (`0` remaining `AUTO_RESOLVED`; `40` total `OPEN` organizational authorization items), all `3,867` auto-closure policies are disabled, and all `29` selective reopenings carry valid HMAC-signed `MANUAL_ACTION_SELECTIVE_REOPEN` `AuditLog` entries.
- **Recorded Administrator Reopening Note (Verbatim):** `"Its a testing"` *(preserved untouched in `audit_history_json` and `AuditLog`; supplemented operationally as: reopened during controlled Phase 2d.1 governance closeout because zero live explicit authorizations covered those historical gaps)*.

---

## 1. Deferred Operational Intelligence Breakdown (`40` Open Org Gaps — Non-Blocking for Phase 3)

| Operational Group | Count | Current Status | Safe Administrative Handling (No Auto-Closure / No Evidence Fabrication) |
|---|---|---|---|
| **Baseline Open Org Gaps** | `11` | `OPEN` | Onboard tenant-specific change tickets via `/agent-intelligence-studio?tab=organizational_intelligence` when operational evidence is available. |
| **Reopened — `REOPEN_REQUIRED`** | `9` | `OPEN` | **Retain `OPEN` as operational intelligence tasks.** Require valid ITSM/scanner ticket + Method B `attestation_confirmed=True` before resolving. |
| **Reopened — `INSUFFICIENT_EVIDENCE`** | `2` | `OPEN` | **Retain `OPEN` as operational intelligence tasks.** Do not infer obsolescence from missing entity details; schedule scoped discovery or close individually only if verified obsolete. |
| **Reopened — `DUPLICATE_OR_OBSOLETE` Candidates** | `18` | `OPEN` | **Keep uncertain records `OPEN`.** Before manual resolution in `/agent-intelligence-studio?tab=manual_actions`, validate each against `ManualActionCenterService._is_complete_duplicate_coverage(candidate, superseding_open)` checking complete `(customer, context_type, activity_scope, observed_entities, affected_rules, affected_incidents)` coverage; mark resolved manually only for confirmed full-coverage duplicates referencing the exact superseding `OPEN` `action_id`. |

---

## 2. Optional Read-Only Full-Coverage Check for the `18` Duplicate Candidates (Task 4)

Administrators can verify which of the `29` reopened `OPEN` rows have **100% verified full coverage** by a non-reopened active `OPEN` row (after `e5963b` + `ManualActionCenterService._is_complete_duplicate_coverage` deployment) using this non-mutating check on `server-1`:

```bash
cd /opt/wysesoc-ai/backend && ./venv/bin/python - <<'PY'
import importlib.util, os, sys
from pathlib import Path
from types import SimpleNamespace
import sqlalchemy as sa

env_vals = {}
if Path(".env").exists():
    for line in Path(".env").read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env_vals[k.strip()] = v.strip().strip('"').strip("'")

raw = env_vals.get("SYNC_DATABASE_URL") or env_vals.get("DATABASE_URL") or os.getenv("DATABASE_URL") or ""
for p in ("postgres://", "postgresql+asyncpg://", "postgresql+psycopg2://", "postgresql+psycopg://", "postgresql+pg8000://"):
    if raw.startswith(p):
        raw = raw.replace(p, "postgresql://", 1); break
drv = next(((pk, sc) for pk, sc in (("psycopg2", "postgresql+psycopg2://"), ("psycopg", "postgresql+psycopg://"), ("pg8000", "postgresql+pg8000://")) if importlib.util.find_spec(pk) is not None), None)
assert drv and raw.startswith("postgresql://")
sys.path.insert(0, os.getcwd())
from app.services.manual_action_center_service import ManualActionCenterService

eng = sa.create_engine(raw.replace("postgresql://", drv[1], 1), pool_pre_ping=True)
with eng.connect() as c:
    c.execute(sa.text("BEGIN TRANSACTION READ ONLY"))
    rows = [SimpleNamespace(**dict(r)) for r in c.execute(sa.text(
        "SELECT action_id, customer, status, affected_rules_json, affected_incidents_json, metadata_json, audit_history_json "
        "FROM manual_action_items WHERE category = 'ORGANIZATIONAL_AUTHORIZATION' AND status = 'OPEN'"
    )).mappings().all()]
    reopened = [r for r in rows if any(isinstance(h, dict) and h.get("event") == "REOPENED_APPROVED_BY_ADMIN" for h in (r.audit_history_json or []))]
    active = [r for r in rows if r not in reopened]
    for cand in reopened:
        full_sup = [og.action_id for og in active if ManualActionCenterService._is_complete_duplicate_coverage(cand, og)]
        print(f"{cand.action_id} | tenant={cand.customer} | full_coverage_superseding={full_sup or ['KEEP_OPEN_UNCERTAIN']}")
    c.rollback()
eng.dispose()
PY
```
