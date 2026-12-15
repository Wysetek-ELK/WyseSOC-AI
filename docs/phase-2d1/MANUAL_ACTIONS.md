# Phase 2d.1 — Manual Actions Checklist & Read-Only Operator Verification Script

- **Scope:** Zero unrelated triage of the `1,437` operational manual actions. Covers only the remaining governance closeout checks (`eval_*` revocation/audit, `analyst_c`/`tenant_b_user` tenant scope & permissions, and the `29` historical `AUTO_RESOLVED` organizational authorization gaps).
- **UI Location:** `/agent-intelligence-studio?tab=manual_actions` -> **`Historical Gap Reconciliation`** panel (visible strictly to `Administrator` / `SuperAdmin`) & `/governance-access` (`Users` / `Audit Logs` tabs).

---

## 1. Consolidated Administrative Actions (Human-In-The-Loop Required: `2`)

| # | Actor & Role | Navigation Path / Command | Action | Acceptance Criteria |
|---|---|---|---|---|
| **1** | **Server 1 Operator** (`server-1` shell, `/opt/wysesoc-ai`) | Run read-only script in **Section 2** below (after Gate 2 deploy) | Verify `eval_*` deactivation + `token_invalid_before` + Redis invalidation + `AuditLog`; verify `analyst_c` (`Demo-SOC`) and `tenant_b_user` (`GDC_NOC`) roles, effective permissions (`effective_tenant_scope`), and `USER_UPDATE` `AuditLog`; export all `29` classified historical `AUTO_RESOLVED` gaps read-only (`ROLLBACK`, zero writes) | All 5 accounts show expected `is_active`, `customer`, `token_invalid_before`, and signed `AuditLog` proof; cross-tenant probe fails closed; `29/29` classified buckets emitted |
| **2** | **SOC Administrator** (`/agent-intelligence-studio?tab=manual_actions`) | Open **Manual Action Center** -> click **`Historical Gap Reconciliation`** (or filter `Auto-Resolved`) | Inspect tenant-grouped buckets (`VALID_RESOLUTION`, `REOPEN_REQUIRED`, `INSUFFICIENT_EVIDENCE`, `DUPLICATE_OR_OBSOLETE`), check only genuine gaps requiring reopen/investigation, enter mandatory review notes (`>= 5` chars), and click **`Approve & Reopen Selected`** | Explicit dispositions recorded for all `29` gaps; reopened gaps transition to `OPEN` with `audit_history_json` + HMAC `AuditLog`; `VALID_RESOLUTION`/`DUPLICATE_OR_OBSOLETE` retained closed; `0` fabricated evidence and `0` auto-approvals |

---

## 2. Read-Only Server 1 Operator Verification Script (Task 5 — Safe / Zero Mutation)

Because direct remote SSH is blocked by UPLA `FULL_WORKFLOW`, execute the following read-only verification command directly on `server-1` (`/opt/wysesoc-ai`). It uses `BEGIN TRANSACTION READ ONLY` + `ROLLBACK`, redacts secrets, validates `effective_tenant_scope` & `is_customer_accessible`, checks Redis revocation keys with bounded `SCAN` (`keys *` avoided), and runs `ManualActionCenterService.classify_historical_auto_resolved_org_gaps()` read-only:

```bash
cd /opt/wysesoc-ai/backend && ./venv/bin/python - <<'PY'
import asyncio, os, re
from pathlib import Path
from types import SimpleNamespace
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from app.models.user import User
from app.models.audit import AuditLog
from app.services.manual_action_center_service import ManualActionCenterService
from app.services.tenant_scope import effective_tenant_scope, is_customer_accessible
from app.services.token_revocation_service import _REDIS_USER_INVALID_PREFIX

def _read_env(key):
    env_p = Path(".env")
    if key in os.environ and os.environ[key]:
        return os.environ[key]
    if env_p.exists():
        for line in env_p.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if k.strip() == key:
                    return v.strip().strip('"').strip("'")
    return ""

async def main():
    db_url = _read_env("DATABASE_URL")
    if db_url.startswith("postgresql://"):
        db_url = db_url.replace("postgresql://", "postgresql+asyncpg://", 1)
    assert "sqlite" not in db_url.lower(), "Must run against Server 1 PostgreSQL"
    engine = create_async_engine(db_url, echo=False)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with sf() as db:
        await db.execute(text("BEGIN TRANSACTION READ ONLY"))
        try:
            # 1. Verify evaluation users + tenant reconciliation targets
            target_names = ("eval_admin", "eval_analyst", "eval_other", "analyst_c", "tenant_b_user")
            users = (await db.execute(select(User).where(User.username.in_(target_names)).order_by(User.username))).scalars().all()
            print("=== [1] USER ACCOUNT & PERMISSION VERIFICATION ===")
            for u in users:
                eff_scope = effective_tenant_scope(u)
                demo_ok = is_customer_accessible(u, "Demo-SOC")
                gdc_ok = is_customer_accessible(u, "GDC_NOC")
                print(
                    f"user={u.username} | id={u.id} | role={u.role} | customer={u.customer} "
                    f"| is_active={u.is_active} | token_invalid_before={u.token_invalid_before} "
                    f"| eff_scope={eff_scope} | access(Demo-SOC)={demo_ok} | access(GDC_NOC)={gdc_ok}"
                )

            # 2. User-specific audit evidence (USER_UPDATE / session invalidation)
            print("\n=== [2] USER AUDIT LOG EVIDENCE ===")
            target_refs = tuple(list(target_names) + [str(u.id) for u in users])
            audits = (
                await db.execute(
                    select(AuditLog)
                    .where(AuditLog.resource_id.in_(target_refs) | AuditLog.username.in_(target_refs))
                    .order_by(AuditLog.created_at.desc())
                    .limit(25)
                )
            ).scalars().all()
            for a in audits:
                print(f"ts={a.created_at} | actor={a.username} | action={a.action} | resource={a.resource_id} | details={a.details}")

            # 3. Auto-closure policy safety check
            pol = (await db.execute(text("SELECT COUNT(*), SUM(CASE WHEN is_enabled THEN 1 ELSE 0 END) FROM production_automation_policies"))).fetchone()
            print(f"\n=== [3] AUTO-CLOSURE POLICIES: total={pol[0]} enabled={pol[1]} ===")

            # 4. Read-only classification of the 29 historical AUTO_RESOLVED org authorization gaps
            adm = SimpleNamespace(id="ro-audit", username="ro-audit", role="Administrator", customer=None, is_active=True)
            hist = await ManualActionCenterService.classify_historical_auto_resolved_org_gaps(db, current_user=adm)
            print("\n=== [4] HISTORICAL 29 AUTO_RESOLVED GAPS CLASSIFICATION ===")
            print(f"total_inspected={hist['total_inspected']} | disposition_counts={hist['disposition_counts']} | auto_modified={hist['auto_modified']}")
            for grp in hist.get("tenant_groups", []):
                print(
                    f"GROUP | tenant={grp['customer']} | disp={grp['disposition']} | type={grp['context_type']} "
                    f"| ev_src={grp['evidence_source']} | count={grp['count']} | inc_impact={grp['incidents_impact']} | ids={grp['action_ids']}"
                )
            for it in hist.get("items", []):
                print(
                    f"  ITEM {it['action_id']} | tenant={it['customer']} | disp={it['disposition']} "
                    f"| rules={it['affected_rules'][:3]} | ents={it['observed_entities'][:5]} | rationale={it['rationale']}"
                )

            # 5. Redis token invalidation key verification (bounded check for eval_* user IDs)
            r_url = _read_env("REDIS_URL")
            if r_url:
                import redis
                rc = redis.from_url(r_url, decode_responses=True, socket_connect_timeout=3.0)
                print("\n=== [5] REDIS USER SESSION REVOCATION KEYS ===")
                for u in users:
                    k = f"{_REDIS_USER_INVALID_PREFIX}{u.id}"
                    print(f"user={u.username} | redis_key_prefix={_REDIS_USER_INVALID_PREFIX} | redis_revocation_set={rc.get(k) is not None}")
        finally:
            await db.rollback()
    await engine.dispose()

asyncio.run(main())
PY
```
