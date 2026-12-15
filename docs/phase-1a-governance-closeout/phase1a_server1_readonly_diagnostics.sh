#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI (SOC-AI-Agent) — Phase 1a Hardened Read-Only Server 1 Diagnostics
# Covers OBS-01 (Org Context & Gaps), OBS-02 (User Tenant Scope), OBS-03 (Redis & Workers)
#
# STRICT HARDENING INVARIANTS:
#   - Enforces PostgreSQL target only (rejects SQLite fallback)
#   - 100% READ-ONLY (BEGIN TRANSACTION READ ONLY, statement/lock/connect timeouts)
#   - Restrictive report file permissions (umask 077, chmod 600)
#   - Bounded Redis SCAN (never KEYS *); masks dynamic Redis key tenant/entity tokens
#   - Sanitizes all exception messages; NEVER prints credentials, secrets, or DSNs
#   - Validates actual tenant references & clearly marks incomplete/failed checks
# ==============================================================================
set -uo pipefail
umask 077

APP_DIR="${1:-/opt/wysesoc-ai}"
export BACKEND_DIR="${APP_DIR}/backend"
TS_UTC="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${2:-/tmp/phase1a_server1_diagnostics_${TS_UTC}.txt}"

if [[ ! -d "${APP_DIR}" || ! -d "${BACKEND_DIR}" ]]; then
  echo "[ERROR] Application directory '${APP_DIR}' or backend '${BACKEND_DIR}' not found." >&2
  exit 1
fi

PY_BIN=""
for cand in "${BACKEND_DIR}/venv/bin/python3" "${BACKEND_DIR}/venv/bin/python" "${BACKEND_DIR}/.venv/bin/python3" "${BACKEND_DIR}/.venv/bin/python"; do
  if [[ -x "${cand}" ]]; then
    PY_BIN="${cand}"
    break
  fi
done
if [[ -z "${PY_BIN}" ]]; then
  PY_BIN="$(command -v python3 || command -v python || true)"
fi
if [[ -z "${PY_BIN}" ]]; then
  echo "[ERROR] Python interpreter not found." >&2
  exit 1
fi

: > "${OUT_FILE}"
chmod 600 "${OUT_FILE}"
exec > >(tee "${OUT_FILE}") 2>&1

echo "================================================================================"
echo "VERDICTUM AI — PHASE 1A HARDENED READ-ONLY SERVER 1 DIAGNOSTICS"
echo "Timestamp (UTC)  : ${TS_UTC}"
echo "App Directory    : ${APP_DIR}"
echo "Report File Mode : $(stat -c '%a' "${OUT_FILE}" 2>/dev/null || echo '0600_umask077')"
echo "================================================================================"

echo ""
echo "## [1] REPOSITORY, DEPLOYED SHA & SYSTEMD SERVICE STATE"
if command -v git >/dev/null 2>&1 && [[ -d "${APP_DIR}/.git" ]]; then
  echo "Git Branch       : $(git -C "${APP_DIR}" branch --show-current 2>/dev/null || echo UNAVAILABLE)"
  echo "Deployed SHA     : $(git -C "${APP_DIR}" rev-parse HEAD 2>/dev/null || echo UNAVAILABLE)"
  echo "Dirty Files Cnt  : $(git -C "${APP_DIR}" status --porcelain 2>/dev/null | wc -l | tr -d ' ')"
  echo "Dirty Files List :"
  git -C "${APP_DIR}" status --porcelain 2>/dev/null | sed 's/^/  /' || true
  echo "Tracked Diff Stat:"
  git -C "${APP_DIR}" diff --stat 2>/dev/null | sed 's/^/  /' || true
else
  echo "Git Metadata     : [INCOMPLETE/UNAVAILABLE]"
fi

for svc in ai-verdict-backend.service ai-verdict-frontend.service ai-verdict-worker.service celery redis-server postgresql; do
  if command -v systemctl >/dev/null 2>&1; then
    st="$(systemctl is-active "${svc}" 2>/dev/null || echo inactive_or_missing)"
    printf "Service %-30s : %s\n" "${svc}" "${st}"
  fi
done

echo ""
echo "## [2] RUNTIME CONFIGURATION & ALEMBIC HEAD"
(
  cd "${BACKEND_DIR}" || exit 1
  if [[ -x "./venv/bin/alembic" ]]; then
    echo "Alembic Current  : $(./venv/bin/alembic current 2>/dev/null | tr '\n' ' ' || echo UNAVAILABLE)"
    echo "Alembic Heads    : $(./venv/bin/alembic heads 2>/dev/null | tr '\n' ' ' || echo UNAVAILABLE)"
  else
    echo "Alembic          : [UNAVAILABLE]"
  fi
)

echo ""
echo "## [3] POSTGRESQL OBS-01 & OBS-02 + REDIS OBS-03 READ-ONLY DIAGNOSTICS"
"${PY_BIN}" - <<'PYCODE'
import hashlib
import importlib.util
import os
import re
import sys
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

statuses = {
    "POSTGRES_DRIVER": "NOT_RUN",
    "POSTGRES_TARGET": "NOT_RUN",
    "RUNTIME_CONFIG": "NOT_RUN",
    "OBS_01_CONTEXT_INVENTORY": "NOT_RUN",
    "OBS_01C_AUTO_RESOLVED_GAPS": "NOT_RUN",
    "OBS_02_TENANT_REFERENCES": "NOT_RUN",
    "AUTO_CLOSURE_SAFETY": "NOT_RUN",
    "OBS_03_REDIS_SCAN": "NOT_RUN",
    "OBS_03_WORKER_QUEUES": "NOT_RUN",
    "LIVE_SMOKE_CHECK": "NOT_RUN",
}

def sanitize_exc(exc: Exception) -> str:
    msg = f"{type(exc).__name__}: {exc}"
    msg = re.sub(r"[A-Za-z0-9_+.-]+://[^\s'\"]+", "<REDACTED_URL>", msg)
    msg = re.sub(r"(?i)(password|pwd|secret|token|key)\s*[:=]\s*[^\s,;'\"]+", r"\1=<REDACTED>", msg)
    return msg[:280]

def redact_url(raw: str) -> str:
    if not raw:
        return "<UNSET>"
    try:
        p = urlparse(raw)
        host = p.hostname or "unknown"
        port = f":{p.port}" if p.port else ""
        db = p.path or ""
        return f"{p.scheme}://***:***@{host}{port}{db}"
    except Exception:
        return "<REDACTED>"

def mask_token(val: str) -> str:
    s = str(val or "").strip()
    if not s:
        return "<EMPTY>"
    digest = hashlib.sha256(s.encode("utf-8")).hexdigest()[:10]
    return f"{s[:2]}***({digest})" if len(s) > 2 else f"***({digest})"

def mask_redis_key(key: str) -> str:
    parts = str(key or "").split(":")
    if len(parts) <= 2:
        return f"{parts[0]}:<hash:{hashlib.sha256(key.encode('utf-8')).hexdigest()[:10]}>"
    safe_head = ":".join(parts[:2])
    safe_tail = parts[-1] if parts[-1] in ("approved", "pending", "meta", "version") else f"h({hashlib.sha256(parts[-1].encode('utf-8')).hexdigest()[:8]})"
    mid_hash = hashlib.sha256(":".join(parts[2:-1] or [parts[2]]).encode("utf-8")).hexdigest()[:10]
    return f"{safe_head}:tenant_id({mid_hash}):{safe_tail}"

backend_dir = Path(os.environ.get("BACKEND_DIR", "/opt/wysesoc-ai/backend"))
if not backend_dir.exists():
    backend_dir = Path.cwd() / "backend"

env_file = backend_dir / ".env"
env_vals = {}
if env_file.exists():
    for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env_vals[k.strip()] = v.strip().strip('"').strip("'")

raw_db_url = (
    env_vals.get("SYNC_DATABASE_URL")
    or env_vals.get("DATABASE_URL")
    or os.getenv("SYNC_DATABASE_URL")
    or os.getenv("DATABASE_URL")
    or ""
)
if raw_db_url.startswith("postgres://"):
    raw_db_url = raw_db_url.replace("postgres://", "postgresql://", 1)
elif raw_db_url.startswith("postgresql+asyncpg://"):
    raw_db_url = raw_db_url.replace("postgresql+asyncpg://", "postgresql://", 1)
elif raw_db_url.startswith("postgresql+psycopg2://"):
    raw_db_url = raw_db_url.replace("postgresql+psycopg2://", "postgresql://", 1)
elif raw_db_url.startswith("postgresql+psycopg://"):
    raw_db_url = raw_db_url.replace("postgresql+psycopg://", "postgresql://", 1)

selected_pg_driver = None
for drv_pkg, drv_scheme in (("psycopg2", "postgresql+psycopg2://"), ("psycopg", "postgresql+psycopg://"), ("pg8000", "postgresql+pg8000://")):
    if importlib.util.find_spec(drv_pkg) is not None:
        selected_pg_driver = (drv_pkg, drv_scheme)
        break

if selected_pg_driver and raw_db_url.startswith("postgresql://"):
    sync_db_url = raw_db_url.replace("postgresql://", selected_pg_driver[1], 1)
    statuses["POSTGRES_DRIVER"] = f"PASS ({selected_pg_driver[0]})"
else:
    sync_db_url = raw_db_url
    statuses["POSTGRES_DRIVER"] = f"FAILED ({'no sync PG driver in ' + sys.executable if not selected_pg_driver else 'non-pg url'})"

redis_url = env_vals.get("REDIS_URL") or os.getenv("REDIS_URL") or "redis://localhost:6379/0"

print(f"Python Interpreter      : {sys.executable}")
print(f"Selected PG Driver      : {statuses['POSTGRES_DRIVER']}")
print(f"DB Target (Redacted)    : {redact_url(sync_db_url)}")
print(f"Redis Target (Redacted) : {redact_url(redis_url)}")

sys.path.insert(0, str(backend_dir))
try:
    from app.config import settings
    print(f"Runtime APP_ENV         : {settings.APP_ENV}")
    print(f"Runtime Operating Mode  : {settings.resolved_operating_mode}")
    print(f"Runtime USE_ASYNC_CELERY: {settings.USE_ASYNC_CELERY}")
    print(f"Runtime AUTO_POLL       : {settings.FORTISIEM_AUTO_POLL_ENABLED}")
    statuses["RUNTIME_CONFIG"] = "PASS"
except Exception as exc:
    print(f"Runtime Config Inspect  : [WARN] Fallback to redacted .env ({sanitize_exc(exc)})")
    print(f"ENV APP_ENV             : {env_vals.get('APP_ENV', 'UNSET')}")
    print(f"ENV PLATFORM_OP_MODE    : {env_vals.get('PLATFORM_OPERATING_MODE', 'UNSET')}")
    print(f"ENV USE_ASYNC_CELERY    : {env_vals.get('USE_ASYNC_CELERY', 'UNSET')}")
    statuses["RUNTIME_CONFIG"] = "PARTIAL"

# Enforce strict PostgreSQL target & available sync driver — reject SQLite fallback unconditionally
if not sync_db_url or not sync_db_url.startswith("postgresql") or not selected_pg_driver:
    print("[FAILED] POSTGRES_TARGET/DRIVER: PostgreSQL DSN with installed sync driver (psycopg2/psycopg/pg8000) required; SQLite fallback prohibited.")
    statuses["POSTGRES_TARGET"] = "FAILED"
    statuses["OBS_01_CONTEXT_INVENTORY"] = "INCOMPLETE"
    statuses["OBS_01C_AUTO_RESOLVED_GAPS"] = "INCOMPLETE"
    statuses["OBS_02_TENANT_REFERENCES"] = "INCOMPLETE"
    statuses["AUTO_CLOSURE_SAFETY"] = "INCOMPLETE"
else:
    try:
        import sqlalchemy as sa
        conn_args = {"connect_timeout": 5} if selected_pg_driver[0] in ("psycopg2", "psycopg") else {"timeout": 5}
        engine = sa.create_engine(
            sync_db_url,
            pool_pre_ping=True,
            connect_args=conn_args,
        )
        with engine.connect() as conn:
            if engine.dialect.name != "postgresql":
                raise RuntimeError(f"Expected postgresql dialect, got {engine.dialect.name}")
            conn.execute(sa.text("BEGIN TRANSACTION READ ONLY"))
            conn.execute(sa.text("SET LOCAL statement_timeout = '10000'"))
            conn.execute(sa.text("SET LOCAL lock_timeout = '3000'"))
            pg_ver, pg_db, pg_schema = conn.execute(
                sa.text("SELECT version(), current_database(), current_schema()")
            ).fetchone()
            print(f"[PASS] POSTGRES_TARGET: db={pg_db} schema={pg_schema} ({str(pg_ver).splitlines()[0][:72]})")
            statuses["POSTGRES_TARGET"] = "PASS"

            insp = sa.inspect(conn)
            tables = sorted(insp.get_table_names())
            print(f"Discovered Tables ({len(tables)}): {', '.join(tables)}")

            known_tenants = set()
            if "incidents" in tables:
                for (t_val,) in conn.execute(sa.text("SELECT DISTINCT customer FROM incidents WHERE customer IS NOT NULL")).fetchall():
                    ts = str(t_val or "").strip()
                    if ts and ts.upper() not in ("", "DEFAULT", "GLOBAL", "ALL", "UNKNOWN"):
                        known_tenants.add(ts)

            if "ais32_organizational_contexts" in tables:
                cols = sorted(c["name"] for c in insp.get_columns("ais32_organizational_contexts"))
                print(f"\n### OBS-01a: ais32_organizational_contexts (cols={cols})")
                total = conn.execute(sa.text("SELECT COUNT(*) FROM ais32_organizational_contexts")).scalar()
                print(f"Total Context Records: {total}")
                rows = conn.execute(sa.text("""
                    SELECT COALESCE(customer, '<NULL>') AS customer,
                           COALESCE(context_type, '<NULL>') AS context_type,
                           COALESCE(approval_status, '<NULL>') AS approval_status,
                           COALESCE(verification_status, '<NULL>') AS verification_status,
                           COUNT(*) AS cnt,
                           SUM(CASE WHEN valid_until IS NOT NULL AND valid_until < CURRENT_TIMESTAMP THEN 1 ELSE 0 END) AS expired_cnt,
                           SUM(CASE WHEN COALESCE(TRIM(match_pattern), '') IN ('*', '') THEN 1 ELSE 0 END) AS wildcard_or_empty_cnt
                    FROM ais32_organizational_contexts
                    GROUP BY customer, context_type, approval_status, verification_status
                    ORDER BY customer, cnt DESC
                """)).fetchall()
                for r in rows:
                    if str(r[0]) not in ("<NULL>", "DEFAULT", "GLOBAL", "ALL", "UNKNOWN", ""):
                        known_tenants.add(str(r[0]).strip())
                    print(f"  tenant={r[0]} | type={r[1]} | approval={r[2]} | verify={r[3]} | count={r[4]} | expired={r[5]} | wildcard_empty={r[6]}")

                meta_rows = conn.execute(sa.text("""
                    SELECT customer, context_type, approval_status, metadata_json
                    FROM ais32_organizational_contexts
                """)).fetchall()
                explicit_types = {
                    "AUTHORIZED_SCANNER", "SECURITY_ASSESSMENT_SYSTEM", "AUTHORIZED_DNS_SERVER",
                    "APPROVED_EXTERNAL_DESTINATION", "AUTHORIZED_DATA_TRANSFER", "MAINTENANCE_WINDOW",
                    "AUTHORIZED_TESTING_WINDOW", "APPROVED_CONFIG_CHANGE", "CUSTOMER_EXCEPTION",
                    "AUTHORIZED_APPLICATION", "AUTHORIZED_SERVICE",
                }
                stats = {"verified_provenance": 0, "missing_provenance": 0, "empty_evidence": 0, "ambiguous_tenant": 0, "approved_explicit": 0, "approved_unverified_explicit": 0}
                for cust, ctype, app_st, meta in meta_rows:
                    m = meta if isinstance(meta, dict) else {}
                    if not cust or str(cust).strip().upper() in ("", "DEFAULT", "GLOBAL", "ALL", "UNKNOWN", "UNASSIGNED") or m.get("ownership_ambiguous"):
                        stats["ambiguous_tenant"] += 1
                    prov = m.get("evidence_provenance")
                    ev = str((prov or {}).get("evidence_reference") if isinstance(prov, dict) else (m.get("supporting_evidence") or m.get("evidence_reference") or "")).strip()
                    is_vp = isinstance(prov, dict) and str(prov.get("verification_status") or "").upper() == "VERIFIED"
                    stats["verified_provenance" if is_vp else "missing_provenance"] += 1
                    if len(ev) < 3:
                        stats["empty_evidence"] += 1
                    if str(ctype or "").upper() in explicit_types and app_st == "APPROVED":
                        stats["approved_explicit"] += 1
                        if not is_vp:
                            stats["approved_unverified_explicit"] += 1
                print(f"Provenance Breakdown: {stats}")
                statuses["OBS_01_CONTEXT_INVENTORY"] = "PASS"
            else:
                print("[FAILED] OBS-01a: Table 'ais32_organizational_contexts' missing.")
                statuses["OBS_01_CONTEXT_INVENTORY"] = "FAILED"

            if "manual_action_items" in tables:
                print("\n### OBS-01b: manual_action_items")
                g_rows = conn.execute(sa.text("""
                    SELECT COALESCE(customer, '<NULL>') AS customer,
                           category,
                           status,
                           COUNT(*) AS cnt,
                           COALESCE(SUM(incident_coverage_impact), 0) AS impact_sum
                    FROM manual_action_items
                    GROUP BY customer, category, status
                    ORDER BY customer, cnt DESC
                """)).fetchall()
                for r in g_rows:
                    print(f"  tenant={r[0]} | cat={r[1]} | status={r[2]} | count={r[3]} | inc_impact={r[4]}")

                print("\n### OBS-01c: AUTO_RESOLVED Organizational Authorization Gaps (Reconciliation Detail)")
                ar_rows = conn.execute(sa.text("""
                    SELECT action_id,
                           COALESCE(customer, '<NULL>') AS customer,
                           priority,
                           resolved_by,
                           resolved_at,
                           resolution_notes,
                           affected_rules_json,
                           affected_incidents_json,
                           metadata_json
                    FROM manual_action_items
                    WHERE category = 'ORGANIZATIONAL_AUTHORIZATION' AND status = 'AUTO_RESOLVED'
                    ORDER BY resolved_at DESC NULLS LAST, action_id
                    LIMIT 100
                """)).fetchall()
                print(f"AUTO_RESOLVED Org Gap Rows Sampled: {len(ar_rows)}")
                for aid, acust, aprio, rby, rat, rnotes, arules, ainc, ameta in ar_rows:
                    m = ameta if isinstance(ameta, dict) else {}
                    ents = m.get("observed_entities") or []
                    rules_cnt = len(arules) if isinstance(arules, list) else 0
                    inc_cnt = len(ainc) if isinstance(ainc, list) else 0
                    matched_ids = m.get("matched_context_ids") or m.get("reconciled_context_ids") or []
                    safe_notes = re.sub(r"\s+", " ", str(rnotes or "")).strip()[:110]
                    print(
                        f"  action_id={aid} | tenant={acust} | prio={aprio} | by={mask_token(rby or 'system')} "
                        f"| at={rat} | ents={len(ents) if isinstance(ents, list) else 0} | rules={rules_cnt} "
                        f"| incs={inc_cnt} | ctx_refs={len(matched_ids) if isinstance(matched_ids, list) else 0} "
                        f"| rec_state={m.get('reconciliation_status', 'UNSET')} | notes={safe_notes}"
                    )
                if "audit_logs" in tables:
                    al_rows = conn.execute(sa.text("""
                        SELECT action, resource_type, COUNT(*) AS cnt
                        FROM audit_logs
                        WHERE resource_type ILIKE '%ORG%' OR action ILIKE '%CONTEXT%' OR action ILIKE '%ACTION%'
                        GROUP BY action, resource_type
                        ORDER BY cnt DESC
                    """)).fetchall()
                    print(f"Related AuditLog Summary ({len(al_rows)} groups):")
                    for aact, ares, acnt in al_rows[:25]:
                        print(f"  action={aact} | resource_type={ares} | count={acnt}")
                statuses["OBS_01C_AUTO_RESOLVED_GAPS"] = "PASS"

            if "production_automation_policies" in tables:
                p_row = conn.execute(sa.text("""
                    SELECT COUNT(*),
                           COALESCE(SUM(CASE WHEN is_enabled THEN 1 ELSE 0 END), 0),
                           COALESCE(SUM(CASE WHEN emergency_disable THEN 1 ELSE 0 END), 0)
                    FROM production_automation_policies
                """)).fetchone()
                print(f"\n### Auto-Closure Policies: total={p_row[0]}, enabled={p_row[1]}, emergency_disabled={p_row[2]}")
                statuses["AUTO_CLOSURE_SAFETY"] = "PASS" if int(p_row[1] or 0) == 0 else "WARN"
            else:
                statuses["AUTO_CLOSURE_SAFETY"] = "INCOMPLETE"

            if "users" in tables:
                print(f"\n### OBS-02: Active Non-Admin Tenant Assignment & Reference Audit (known_tenants={sorted(known_tenants)})")
                u_rows = conn.execute(sa.text("SELECT id, username, role, customer, is_active FROM users ORDER BY role, customer")).fetchall()
                bad_null_def = []
                unknown_ref = []
                role_summary = {}
                for uid, uname, role, cust, active in u_rows:
                    key = (str(role or ""), str(cust or "<NULL>"), bool(active))
                    role_summary[key] = role_summary.get(key, 0) + 1
                    if active and str(role or "") not in ("Administrator", "SuperAdmin"):
                        cs = str(cust or "").strip()
                        if not cs or cs.upper() in ("DEFAULT", "GLOBAL", "ALL", "UNKNOWN", "UNASSIGNED"):
                            bad_null_def.append((uid, mask_token(uname), role, cust or "<NULL_OR_EMPTY>"))
                        elif known_tenants and cs not in known_tenants:
                            unknown_ref.append((uid, mask_token(uname), role, cs))
                for (rk, ck, ak), cnt in sorted(role_summary.items()):
                    print(f"  role={rk} | customer={ck} | active={ak} | count={cnt}")
                print("Privileged Admin Accounts (Masked):")
                for uid, uname, role, cust, active in u_rows:
                    if str(role or "") in ("Administrator", "SuperAdmin"):
                        print(f"  [PRIVILEGED] id={uid} user={mask_token(uname)} role={role} customer={cust or '<NULL>'} active={active}")
                print(f"Flagged Unassigned/DEFAULT Active Non-Admin Accounts: {len(bad_null_def)}")
                for b in bad_null_def:
                    print(f"  [FLAGGED_NULL_DEFAULT] id={b[0]} user={b[1]} role={b[2]} customer={b[3]}")
                print(f"Flagged Unknown Tenant Reference Active Non-Admin Accounts: {len(unknown_ref)}")
                for u in unknown_ref:
                    print(f"  [FLAGGED_UNKNOWN_TENANT] id={u[0]} user={u[1]} role={u[2]} customer={u[3]}")
                statuses["OBS_02_TENANT_REFERENCES"] = "PASS" if (not bad_null_def and not unknown_ref) else "WARN"
            else:
                statuses["OBS_02_TENANT_REFERENCES"] = "FAILED"

            conn.rollback()
    except Exception as exc:
        print(f"[FAILED] PostgreSQL Diagnostics Error: {sanitize_exc(exc)}")
        for k in ("POSTGRES_TARGET", "OBS_01_CONTEXT_INVENTORY", "OBS_02_TENANT_REFERENCES", "AUTO_CLOSURE_SAFETY"):
            if statuses[k] == "NOT_RUN":
                statuses[k] = "FAILED"

print("\n### OBS-03: REDIS BOUNDED SCAN (MASKED KEYS) & WORKER QUEUE DIAGNOSTICS")
try:
    import redis  # type: ignore
    r = redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=3.0, socket_timeout=3.0)
    r.ping()
    cursor = 0
    iterations = 0
    sampled = []
    while iterations < 200:
        cursor, batch = r.scan(cursor=cursor, match="ais32*", count=200)
        sampled.extend(batch)
        iterations += 1
        if cursor == 0 or len(sampled) >= 500:
            break
    print(f"Redis Ping: OK | Bounded SCAN iterations={iterations} | ais32* sampled={len(sampled)}")
    for k in sorted(sampled)[:30]:
        ttl = r.ttl(k)
        print(f"  masked_key={mask_redis_key(k)} | ttl={ttl}s")
    statuses["OBS_03_REDIS_SCAN"] = "PASS" if cursor == 0 else "PARTIAL"
    for qname in ("celery", "live_triage", "default"):
        qlen = r.llen(qname)
        print(f"  queue={qname} | pending_len={qlen}")
    statuses["OBS_03_WORKER_QUEUES"] = "PASS"
except Exception as exc:
    print(f"[UNAVAILABLE/FAILED] Redis Diagnostics Error: {sanitize_exc(exc)}")
    statuses["OBS_03_REDIS_SCAN"] = "UNAVAILABLE"
    statuses["OBS_03_WORKER_QUEUES"] = "UNAVAILABLE"

print("\n### [3b] NON-MUTATING LOCAL HTTP SMOKE VERIFICATION")
try:
    health_code = None
    unauth_ais32_code = None
    login_code = None
    with urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=3.0) as resp:
        health_code = resp.status
    req_unauth = urllib.request.Request("http://127.0.0.1:8000/api/ais32/org-context", method="GET")
    try:
        with urllib.request.urlopen(req_unauth, timeout=3.0) as resp:
            unauth_ais32_code = resp.status
    except urllib.error.HTTPError as he:
        unauth_ais32_code = he.code
    with urllib.request.urlopen("http://127.0.0.1:3000/login", timeout=3.0) as resp:
        login_code = resp.status
    print(f"Smoke HTTP: /api/health={health_code} | unauth /api/ais32/org-context={unauth_ais32_code} | /login={login_code}")
    if health_code == 200 and unauth_ais32_code in (401, 403) and login_code == 200:
        statuses["LIVE_SMOKE_CHECK"] = "PASS"
    else:
        statuses["LIVE_SMOKE_CHECK"] = "WARN"
except Exception as exc:
    print(f"[UNAVAILABLE] Non-mutating HTTP Smoke Error: {sanitize_exc(exc)}")
    statuses["LIVE_SMOKE_CHECK"] = "UNAVAILABLE"

print("\n## [4] DIAGNOSTIC CHECK SUMMARY")
for chk, st in statuses.items():
    print(f"  {chk:<28s} : {st}")
print("================================================================================")
PYCODE
