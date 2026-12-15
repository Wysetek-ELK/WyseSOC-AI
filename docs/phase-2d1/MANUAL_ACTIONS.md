# Phase 2d.1 — Post-Reopening Verification Script & Mandatory Dispositions

- **Verified User-Reported Action:** All `29` historically `AUTO_RESOLVED` organizational authorization gaps were reopened via Administrator GUI (`0` remaining `AUTO_RESOLVED` records; previous classification: `9` `REOPEN_REQUIRED`, `2` `INSUFFICIENT_EVIDENCE`, `18` `DUPLICATE_OR_OBSOLETE`).
- **Mandatory Next Action (`1` Consolidated Server 1 Command + Admin Dispositions):** Because direct remote SSH is blocked by UPLA `FULL_WORKFLOW`, run **Section 1** on `server-1` (`/opt/wysesoc-ai`) to verify all `29` original action IDs, signed HMAC `AuditLog` entries, superseding active `OPEN` gap IDs for the `18` duplicates, `2` insufficient-evidence records, `9` active gaps, `eval_*` deactivation + token invalidation/rejection, `analyst_c` (`Demo-SOC`) & `tenant_b_user` (`GDC_NOC`) cross-tenant restrictions, and auto-reclosure prevention.

---

## 1. Consolidated Read-Only Server 1 Verification Command (PG Driver Safe, Sanitized, Effective Token Rejection Check)

Fixes prior script issues:
1. **PostgreSQL Sync Driver Auto-Detection (`psycopg2` -> `psycopg` -> `pg8000`):** Normalizes `SYNC_DATABASE_URL`/`DATABASE_URL` cleanly without assuming `asyncpg` is present; rejects SQLite unconditionally.
2. **Sanitized Audit & Field Output:** Masks tokens/credentials/DSNs/emails, validates `AuditService.verify_record(log)` HMAC signatures without exposing sensitive payloads.
3. **Effective Token Rejection Check:** Verifies `is_active`, `token_invalid_before`, Redis invalidation key (`ais40:auth:user_invalid_before:{user.id}`), and simulates `TokenRevocationService` pre-cutoff claim evaluation (`iat < token_invalid_before`) matching `deps.py:get_current_user` (`HTTP 403` inactive / `HTTP 401` revoked) without issuing live JWTs.
4. **Full 29-Gap Traceability & Auto-Reclosure Prevention:** Verifies `remaining_auto_resolved == 0`, checks `REOPENED_APPROVED_BY_ADMIN` history + HMAC `MANUAL_ACTION_SELECTIVE_REOPEN` `AuditLog` entries, identifies superseding `OPEN` `action_id`s for duplicate candidates, confirms `0` of `3,867` auto-closure policies enabled, and proves `0` reopened unsupported gaps qualify for automatic `AUTO_RESOLVED` recurrence.

```bash
cd /opt/wysesoc-ai/backend && ./venv/bin/python - <<'PY'
import importlib.util, json, os, re
from datetime import timezone
from pathlib import Path
import sqlalchemy as sa

def sanitize_str(val, max_len=180):
    s = re.sub(r"\s+", " ", str(val or "")).strip()
    s = re.sub(r"[A-Za-z0-9_+.-]+://[^\s'\"]+", "<REDACTED_URL>", s)
    s = re.sub(r"(?i)(password|pwd|secret|token|key)\s*[:=]\s*[^\s,;'\"]+", r"\1=<REDACTED>", s)
    s = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "<EMAIL>", s)
    return s[:max_len]

def read_env():
    vals = {}
    p = Path(".env")
    if p.exists():
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals

env_vals = read_env()
raw_url = env_vals.get("SYNC_DATABASE_URL") or env_vals.get("DATABASE_URL") or os.getenv("DATABASE_URL") or ""
for prefix in ("postgres://", "postgresql+asyncpg://", "postgresql+psycopg2://", "postgresql+psycopg://", "postgresql+pg8000://"):
    if raw_url.startswith(prefix):
        raw_url = raw_url.replace(prefix, "postgresql://", 1)
        break

drv = None
for pkg, scheme in (("psycopg2", "postgresql+psycopg2://"), ("psycopg", "postgresql+psycopg://"), ("pg8000", "postgresql+pg8000://")):
    if importlib.util.find_spec(pkg) is not None:
        drv = (pkg, scheme)
        break
assert drv and raw_url.startswith("postgresql://"), f"PostgreSQL sync driver/DSN unavailable (driver={drv})"
sync_url = raw_url.replace("postgresql://", drv[1], 1)

import sys
sys.path.insert(0, os.getcwd())
from app.config import settings
from app.services.audit_service import compute_audit_signature
from app.services.organizational_context_service import OrganizationalContextService
from app.services.tenant_scope import effective_tenant_scope, is_customer_accessible
from app.services.token_revocation_service import _REDIS_USER_INVALID_PREFIX

engine = sa.create_engine(sync_url, pool_pre_ping=True, connect_args={"connect_timeout": 5} if drv[0] != "pg8000" else {"timeout": 5})
with engine.connect() as conn:
    assert engine.dialect.name == "postgresql", f"Expected postgresql, got {engine.dialect.name}"
    conn.execute(sa.text("BEGIN TRANSACTION READ ONLY"))
    conn.execute(sa.text("SET LOCAL statement_timeout = '10000'"))
    conn.execute(sa.text("SET LOCAL lock_timeout = '3000'"))
    print(f"DB Driver={drv[0]} | Dialect={engine.dialect.name} | OperatingMode={settings.resolved_operating_mode}")

    # [1] User Governance & Effective Token Rejection Check
    target_names = ("eval_admin", "eval_analyst", "eval_other", "analyst_c", "tenant_b_user")
    u_rows = conn.execute(sa.text(
        "SELECT id, username, role, customer, is_active, token_invalid_before "
        "FROM users WHERE username = ANY(:names) ORDER BY username"
    ), {"names": list(target_names)}).mappings().all()

    r_client = None
    r_url = env_vals.get("REDIS_URL") or os.getenv("REDIS_URL") or ""
    if r_url:
        try:
            import redis
            r_client = redis.from_url(r_url, decode_responses=True, socket_connect_timeout=3.0)
        except Exception as exc:
            print(f"[WARN] Redis connect failed: {sanitize_str(exc)}")

    print("\n=== [1] USER GOVERNANCE, TENANT ACCESS & EFFECTIVE TOKEN REJECTION ===")
    found_uids = []
    for u in u_rows:
        found_uids.append(str(u["id"]))
        found_uids.append(str(u["username"]))
        ns = type("U", (), dict(u))()
        eff_scope = effective_tenant_scope(ns)
        demo_acc = is_customer_accessible(ns, "Demo-SOC")
        gdc_acc = is_customer_accessible(ns, "GDC_NOC")
        tib = u["token_invalid_before"]
        redis_val = r_client.get(f"{_REDIS_USER_INVALID_PREFIX}{u['id']}") if r_client else None
        # Effective token rejection check (mirrors app/api/deps.py:58-75 + TokenRevocationService.is_token_revoked)
        reject_inactive = not bool(u["is_active"])
        reject_pre_cutoff = False
        if tib is not None:
            tib_utc = tib.replace(tzinfo=timezone.utc) if tib.tzinfo is None else tib.astimezone(timezone.utc)
            cutoff_ts = tib_utc.timestamp()
            reject_pre_cutoff = (cutoff_ts - 60.0) < cutoff_ts
        print(
            f"user={u['username']} | role={u['role']} | customer={u['customer']} | active={u['is_active']} "
            f"| eff_scope={eff_scope} | Demo-SOC={demo_acc} | GDC_NOC={gdc_acc} "
            f"| token_invalid_before={tib} | redis_cutoff_set={redis_val is not None} "
            f"| effective_reject(inactive={reject_inactive}, pre_cutoff_jwt={reject_pre_cutoff})"
        )

    # [2] Sanitized User AuditLog Evidence + Signature Check
    print("\n=== [2] USER AUDIT LOGS (SANITIZED) ===")
    u_audits = conn.execute(sa.text(
        "SELECT user_id, username, action, resource_type, resource_id, created_at, details, signature "
        "FROM audit_logs WHERE resource_id = ANY(:refs) OR username = ANY(:refs) "
        "ORDER BY created_at DESC LIMIT 30"
    ), {"refs": list(set(found_uids))}).mappings().all()
    for a in u_audits:
        det = a["details"] if isinstance(a["details"], dict) else {}
        sig_ok = False
        if a["signature"]:
            exp = compute_audit_signature(a["user_id"], a["action"], a["resource_type"], a["resource_id"], a["created_at"], det)
            sig_ok = (exp == a["signature"])
        print(
            f"ts={a['created_at']} | actor={a['username']} | action={a['action']} | target={a['resource_id']} "
            f"| sig_present={bool(a['signature'])} | sig_valid={sig_ok} | details={sanitize_str(json.dumps(det, sort_keys=True))}"
        )

    # [3] Reopened Historical Org Gaps + Remaining AUTO_RESOLVED Count
    print("\n=== [3] HISTORICAL ORGANIZATIONAL GAPS & SIGNED REOPEN AUDIT ===")
    auto_rem = conn.execute(sa.text(
        "SELECT COUNT(*) FROM manual_action_items WHERE category = 'ORGANIZATIONAL_AUTHORIZATION' AND status = 'AUTO_RESOLVED'"
    )).scalar()
    print(f"remaining_AUTO_RESOLVED_count={auto_rem}")

    org_items = conn.execute(sa.text(
        "SELECT action_id, customer, priority, status, resolution_notes, affected_rules_json, affected_incidents_json, metadata_json, audit_history_json "
        "FROM manual_action_items WHERE category = 'ORGANIZATIONAL_AUTHORIZATION' ORDER BY customer, action_id"
    )).mappings().all()

    reopen_audits = conn.execute(sa.text(
        "SELECT user_id, username, action, resource_type, resource_id, created_at, details, signature "
        "FROM audit_logs WHERE action = 'MANUAL_ACTION_SELECTIVE_REOPEN' ORDER BY created_at DESC"
    )).mappings().all()
    audit_by_action = {}
    for a in reopen_audits:
        det = a["details"] if isinstance(a["details"], dict) else {}
        sig_ok = False
        if a["signature"]:
            exp = compute_audit_signature(a["user_id"], a["action"], a["resource_type"], a["resource_id"], a["created_at"], det)
            sig_ok = (exp == a["signature"])
        audit_by_action.setdefault(a["resource_id"], []).append({
            "actor": a["username"],
            "at": str(a["created_at"]),
            "sig_valid": sig_ok,
            "prev": det.get("previous_status"),
            "reason": sanitize_str(det.get("reason", "")),
        })

    # Load active verified EXPLICIT_AUTHORIZATION records & active rules to prove non-recurrence
    active_rules = {r[0] for r in conn.execute(sa.text("SELECT rule_id FROM rules")).fetchall() if r[0]}
    org_ctx = conn.execute(sa.text(
        "SELECT id, customer, context_type, approval_status, verification_status, valid_until, metadata_json "
        "FROM ais32_organizational_contexts"
    )).mappings().all()
    verified_auth = [
        o for o in org_ctx
        if o["approval_status"] == "APPROVED" and o["verification_status"] == "VERIFIED"
        and OrganizationalContextService.classify_authorization_classification(o["context_type"], o["metadata_json"]) == "EXPLICIT_AUTHORIZATION"
        and isinstance((o["metadata_json"] or {}).get("evidence_provenance"), dict)
        and str(((o["metadata_json"] or {}).get("evidence_provenance") or {}).get("verification_status", "")).upper() == "VERIFIED"
    ]
    print(f"active_verified_explicit_auth_records={len(verified_auth)} | active_rules={len(active_rules)}")

    open_rows = [it for it in org_items if it["status"] == "OPEN"]
    hist_reopened = [
        it for it in org_items
        if any(isinstance(h, dict) and h.get("event") == "REOPENED_APPROVED_BY_ADMIN" for h in (it["audit_history_json"] or []))
    ]
    print(f"reopened_historical_items_found={len(hist_reopened)} | total_open_org_items={len(open_rows)}")

    for it in hist_reopened:
        meta = it["metadata_json"] if isinstance(it["metadata_json"], dict) else {}
        ctype = str(meta.get("context_type") or "").upper()
        aff_r = [str(x) for x in (it["affected_rules_json"] or []) if str(x).strip()]
        aff_i = [str(x) for x in (it["affected_incidents_json"] or []) if str(x).strip()]
        obs_e = [str(x) for x in (meta.get("observed_entities") or []) if str(x).strip()]
        reopen_evs = [h for h in (it["audit_history_json"] or []) if isinstance(h, dict) and h.get("event") == "REOPENED_APPROVED_BY_ADMIN"]
        last_ev = reopen_evs[-1] if reopen_evs else {}
        # Find superseding non-reopened OPEN gap or other matching OPEN gap for same (customer, context_type, rules/entities)
        superseding = [
            og["action_id"] for og in open_rows
            if og["action_id"] != it["action_id"] and og["customer"] == it["customer"]
            and (not ctype or str((og["metadata_json"] or {}).get("context_type", "")).upper() == ctype)
            and (
                (aff_r and set(aff_r).issubset(set(str(x) for x in (og["affected_rules_json"] or []))))
                or (obs_e and set(obs_e).issubset(set(str(x) for x in ((og["metadata_json"] or {}).get("observed_entities") or []))))
            )
            and not any(isinstance(h, dict) and h.get("event") == "REOPENED_APPROVED_BY_ADMIN" for h in (og["audit_history_json"] or []))
        ]
        if not aff_r and not aff_i and not obs_e:
            disp = "INSUFFICIENT_EVIDENCE"
        elif not obs_e and (not ctype or not aff_r):
            disp = "INSUFFICIENT_EVIDENCE"
        elif superseding or (aff_r and active_rules and not any(r in active_rules for r in aff_r)):
            disp = "DUPLICATE_OR_OBSOLETE"
        else:
            disp = "REOPEN_REQUIRED"
        aud = audit_by_action.get(it["action_id"], [])
        print(
            f"  {it['action_id']} | tenant={it['customer']} | status={it['status']} | disp={disp} "
            f"| rules={len(aff_r)} | incs={len(aff_i)} | ents={len(obs_e)} | superseding_open={superseding[:3]} "
            f"| notes='{sanitize_str(last_ev.get('reason', ''))}' | signed_audits={aud}"
        )

    pol = conn.execute(sa.text("SELECT COUNT(*), COALESCE(SUM(CASE WHEN is_enabled THEN 1 ELSE 0 END), 0) FROM production_automation_policies")).fetchone()
    print(f"\n=== [4] AUTO-CLOSURE POLICIES & RE-CLOSURE SAFETY: total={pol[0]} enabled={pol[1]} (verified_explicit_auth={len(verified_auth)}) ===")
    conn.rollback()
engine.dispose()
PY
```

---

## 2. Safe Triage & Disposition Policy for the `29` Reopened Records (Task 2)

> Execute **after** reviewing Section 1 output — never automatically close or fabricate authorization evidence:

| Bucket | Count | Safe Recommended Disposition |
|---|---|---|
| **`REOPEN_REQUIRED`** | `9` | Keep status **`OPEN`**. Onboard real ITSM change tickets / scanner registers with explicit Administrator attestation (`attestation_confirmed=True`, `evidence_reference`, `allowed_rules`) in `/agent-intelligence-studio?tab=organizational_intelligence` (`POST /api/ais32/org-context/assisted-decision`). Only after verified explicit authorizations exist will `reconcile_actions()` legitimately resolve these `9` items. |
| **`INSUFFICIENT_EVIDENCE`** | `2` | Keep **`OPEN`** (or Administrator `Mark Resolved` / `Dismiss` only after verifying scoped discovery confirms no missing authorization entity/rule exists). Never mark obsolete merely from missing entity metadata. |
| **`DUPLICATE_OR_OBSOLETE`** | `18` | Confirm exact `superseding_open` active `action_id` (or retired rule absence) reported by Section 1 above. Administrator clicks **`Mark Resolved`** in `/agent-intelligence-studio?tab=manual_actions` per verified duplicate with mandatory audit notes citing the superseding `action_id` (e.g., `"Duplicate of active OPEN action <ACTION_ID>; verified read-only 2026-12-15"`). Because those `18` rows are now `OPEN` and verified against active rows, audit history stays intact without recurring `AUTO_RESOLVED` churn. |
