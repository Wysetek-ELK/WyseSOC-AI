#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI (SOC-AI-Agent) — Phase 1a Server 1 Read-Only Diagnostics
# Covers OBS-01 (Org Context & Gaps), OBS-02 (User Tenant Scope), OBS-03 (Redis & Workers)
#
# STRICT INVARIANTS:
#   - 100% READ-ONLY (PostgreSQL BEGIN READ ONLY + statement_timeout; Redis SCAN only)
#   - NEVER prints secrets, passwords, API keys, SECRET_KEY, or raw DB/Redis URLs
#   - NEVER installs dependencies, restarts services, mutates DB/Redis/Git, or uses KEYS *
#   - Redacts user PII (hashes/masks usernames & emails if inspected; zero passwords)
# ==============================================================================
set -uo pipefail

APP_DIR="${1:-/opt/wysesoc-ai}"
export BACKEND_DIR="${APP_DIR}/backend"
TS_UTC="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${2:-/tmp/phase1a_server1_diagnostics_${TS_UTC}.txt}"

if [[ ! -d "${APP_DIR}" || ! -d "${BACKEND_DIR}" ]]; then
  echo "[ERROR] Application directory '${APP_DIR}' or backend '${BACKEND_DIR}' not found." >&2
  exit 1
fi

PY_BIN="${BACKEND_DIR}/venv/bin/python"
if [[ ! -x "${PY_BIN}" ]]; then
  PY_BIN="$(command -v python3 || command -v python || true)"
fi
if [[ -z "${PY_BIN}" ]]; then
  echo "[ERROR] Python interpreter not found." >&2
  exit 1
fi

exec > >(tee "${OUT_FILE}") 2>&1

echo "================================================================================"
echo "VERDICTUM AI — PHASE 1A READ-ONLY SERVER 1 DIAGNOSTICS"
echo "Timestamp (UTC): ${TS_UTC}"
echo "App Directory  : ${APP_DIR}"
echo "Output File    : ${OUT_FILE}"
echo "================================================================================"

echo ""
echo "## [1] REPOSITORY, DEPLOYED SHA & SERVICE STATE"
if command -v git >/dev/null 2>&1 && [[ -d "${APP_DIR}/.git" ]]; then
  echo "Git Branch     : $(git -C "${APP_DIR}" branch --show-current 2>/dev/null || echo UNAVAILABLE)"
  echo "Deployed SHA   : $(git -C "${APP_DIR}" rev-parse HEAD 2>/dev/null || echo UNAVAILABLE)"
  echo "Dirty Files Cnt: $(git -C "${APP_DIR}" status --porcelain 2>/dev/null | wc -l | tr -d ' ')"
else
  echo "Git Metadata   : [UNAVAILABLE]"
fi

for svc in ai-verdict-backend.service ai-verdict-frontend.service ai-verdict-worker.service celery redis-server postgresql; do
  if command -v systemctl >/dev/null 2>&1; then
    st="$(systemctl is-active "${svc}" 2>/dev/null || echo inactive_or_missing)"
    printf "Service %-30s : %s\n" "${svc}" "${st}"
  fi
done

echo ""
echo "## [2] RUNTIME CONFIGURATION, ALEMBIC HEAD & AUTO-CLOSURE SAFETY (REDACTED)"
(
  cd "${BACKEND_DIR}" || exit 1
  if [[ -x "./venv/bin/alembic" ]]; then
    echo "Alembic Current: $(./venv/bin/alembic current 2>/dev/null | tr '\n' ' ' || echo UNAVAILABLE)"
    echo "Alembic Heads  : $(./venv/bin/alembic heads 2>/dev/null | tr '\n' ' ' || echo UNAVAILABLE)"
  else
    echo "Alembic        : [UNAVAILABLE]"
  fi
)

echo ""
echo "## [3] POSTGRESQL OBS-01 & OBS-02 + REDIS OBS-03 READ-ONLY DIAGNOSTICS"
"${PY_BIN}" - <<'PYCODE'
import hashlib
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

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
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        env_vals[k] = v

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

def mask_id(val: str) -> str:
    s = str(val or "").strip()
    if not s:
        return "<EMPTY>"
    digest = hashlib.sha256(s.encode("utf-8")).hexdigest()[:8]
    return f"{s[:2]}***({digest})" if len(s) > 2 else f"***({digest})"

db_url = env_vals.get("SYNC_DATABASE_URL") or env_vals.get("DATABASE_URL") or os.getenv("SYNC_DATABASE_URL") or os.getenv("DATABASE_URL") or ""
redis_url = env_vals.get("REDIS_URL") or os.getenv("REDIS_URL") or "redis://localhost:6379/0"
if db_url.startswith("postgresql+asyncpg://"):
    db_url = db_url.replace("postgresql+asyncpg://", "postgresql://", 1)
elif db_url.startswith("sqlite+aiosqlite://"):
    db_url = db_url.replace("sqlite+aiosqlite://", "sqlite://", 1)

print(f"DB Target (Redacted)    : {redact_url(db_url)}")
print(f"Redis Target (Redacted) : {redact_url(redis_url)}")
print(f"APP_ENV                 : {env_vals.get('APP_ENV', os.getenv('APP_ENV', 'UNSET'))}")
print(f"PLATFORM_OPERATING_MODE : {env_vals.get('PLATFORM_OPERATING_MODE', os.getenv('PLATFORM_OPERATING_MODE', 'UNSET'))}")
print(f"USE_ASYNC_CELERY        : {env_vals.get('USE_ASYNC_CELERY', os.getenv('USE_ASYNC_CELERY', 'UNSET'))}")
print(f"FORTISIEM_AUTO_POLL     : {env_vals.get('FORTISIEM_AUTO_POLL_ENABLED', os.getenv('FORTISIEM_AUTO_POLL_ENABLED', 'UNSET'))}")

sys.path.insert(0, str(backend_dir))
try:
    import sqlalchemy as sa
    engine = sa.create_engine(db_url, pool_pre_ping=True)
    with engine.connect() as conn:
        dialect = engine.dialect.name
        if dialect == "postgresql":
            conn.execute(sa.text("BEGIN TRANSACTION READ ONLY"))
            conn.execute(sa.text("SET LOCAL statement_timeout = '10000'"))
        print(f"\n[PG/DB] Dialect={dialect} (READ-ONLY TRANSACTION ACTIVE)")

        insp = sa.inspect(conn)
        tables = sorted(insp.get_table_names())
        print(f"[PG/DB] Discovered Tables ({len(tables)}): {', '.join(tables)}")

        if "ais32_organizational_contexts" in tables:
            cols = {c["name"] for c in insp.get_columns("ais32_organizational_contexts")}
            print(f"\n### OBS-01a: ais32_organizational_contexts (cols={sorted(cols)})")
            total = conn.execute(sa.text("SELECT COUNT(*) FROM ais32_organizational_contexts")).scalar()
            print(f"Total Context Records: {total}")
            rows = conn.execute(sa.text("""
                SELECT COALESCE(customer, '<NULL>') AS customer,
                       COALESCE(context_type, '<NULL>') AS context_type,
                       COALESCE(approval_status, '<NULL>') AS approval_status,
                       COALESCE(verification_status, '<NULL>') AS verification_status,
                       COUNT(*) AS cnt,
                       SUM(CASE WHEN valid_until IS NOT NULL AND valid_until < CURRENT_TIMESTAMP THEN 1 ELSE 0 END) AS expired_cnt,
                       SUM(CASE WHEN COALESCE(TRIM(match_pattern), '') = '*' OR COALESCE(TRIM(match_pattern), '') = '' THEN 1 ELSE 0 END) AS wildcard_or_empty_cnt
                FROM ais32_organizational_contexts
                GROUP BY customer, context_type, approval_status, verification_status
                ORDER BY customer, cnt DESC
            """)).fetchall()
            for r in rows:
                print(f"  tenant={r[0]} | type={r[1]} | approval={r[2]} | verify={r[3]} | count={r[4]} | expired={r[5]} | wildcard_empty={r[6]}")

            meta_rows = conn.execute(sa.text("""
                SELECT id, customer, context_type, approval_status, verification_status, valid_until, metadata_json
                FROM ais32_organizational_contexts
            """)).fetchall()
            prov_stats = {"verified_provenance": 0, "missing_provenance": 0, "empty_evidence": 0, "ambiguous_tenant": 0, "approved_explicit_auth": 0, "approved_unverified_explicit_auth": 0}
            explicit_types = {
                "AUTHORIZED_SCANNER", "SECURITY_ASSESSMENT_SYSTEM", "AUTHORIZED_DNS_SERVER",
                "APPROVED_EXTERNAL_DESTINATION", "AUTHORIZED_DATA_TRANSFER", "MAINTENANCE_WINDOW",
                "AUTHORIZED_TESTING_WINDOW", "APPROVED_CONFIG_CHANGE", "CUSTOMER_EXCEPTION",
                "TRUSTED_GATEWAY", "WHITELISTED_PROCESS",
            }
            for rid, cust, ctype, app_st, ver_st, v_until, meta in meta_rows:
                m = meta if isinstance(meta, dict) else {}
                if not cust or str(cust).strip().upper() in ("", "DEFAULT", "GLOBAL", "ALL", "UNKNOWN") or m.get("ownership_ambiguous"):
                    prov_stats["ambiguous_tenant"] += 1
                prov = m.get("evidence_provenance")
                ev = str((prov or {}).get("evidence_reference") if isinstance(prov, dict) else (m.get("supporting_evidence") or m.get("evidence_reference") or "")).strip()
                if isinstance(prov, dict) and str(prov.get("verification_status") or "").upper() == "VERIFIED":
                    prov_stats["verified_provenance"] += 1
                else:
                    prov_stats["missing_provenance"] += 1
                if len(ev) < 3:
                    prov_stats["empty_evidence"] += 1
                if str(ctype or "").upper() in explicit_types and app_st == "APPROVED":
                    prov_stats["approved_explicit_auth"] += 1
                    if not (isinstance(prov, dict) and str(prov.get("verification_status") or "").upper() == "VERIFIED"):
                        prov_stats["approved_unverified_explicit_auth"] += 1
            print(f"Provenance Breakdown: {prov_stats}")
        else:
            print("[OBS-01a] Table 'ais32_organizational_contexts' NOT FOUND")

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

        if "production_automation_policies" in tables:
            p_rows = conn.execute(sa.text("""
                SELECT COUNT(*), SUM(CASE WHEN is_enabled THEN 1 ELSE 0 END), SUM(CASE WHEN emergency_disable THEN 1 ELSE 0 END)
                FROM production_automation_policies
            """)).fetchone()
            print(f"\n### Auto-Closure Policies: total={p_rows[0]}, enabled={p_rows[1]}, emergency_disabled={p_rows[2]}")

        if "users" in tables:
            print("\n### OBS-02: Active Non-Admin Tenant Assignment Audit (Redacted)")
            u_rows = conn.execute(sa.text("""
                SELECT id, username, role, customer, is_active
                FROM users
                ORDER BY role, customer
            """)).fetchall()
            bad_users = []
            role_summary = {}
            for uid, uname, role, cust, active in u_rows:
                key = (str(role or ""), str(cust or "<NULL>"), bool(active))
                role_summary[key] = role_summary.get(key, 0) + 1
                if active and str(role or "") not in ("Administrator", "SuperAdmin"):
                    cust_s = str(cust or "").strip()
                    if not cust_s or cust_s.upper() in ("DEFAULT", "GLOBAL", "ALL", "UNKNOWN", "UNASSIGNED"):
                        bad_users.append((uid, mask_id(uname), role, cust or "<NULL_OR_EMPTY>"))
            for (r_k, c_k, act_k), cnt in sorted(role_summary.items()):
                print(f"  role={r_k} | customer={c_k} | active={act_k} | count={cnt}")
            print(f"Flagged Active Non-Admin Unassigned/DEFAULT Accounts: {len(bad_users)}")
            for bu in bad_users:
                print(f"  [FLAGGED] id={bu[0]} user={bu[1]} role={bu[2]} customer={bu[3]}")
        else:
            print("[OBS-02] Table 'users' NOT FOUND")

        if dialect == "postgresql":
            conn.rollback()
except Exception as exc:
    print(f"[FAILED] PostgreSQL/DB Inspection Error: {type(exc).__name__}: {exc}")

print("\n### OBS-03: REDIS NON-BLOCKING SCAN & WORKER QUEUE DIAGNOSTICS")
try:
    import redis  # type: ignore
    r = redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=3.0)
    r.ping()
    cursor = 0
    iterations = 0
    matched_keys = []
    while iterations < 200:
        cursor, batch = r.scan(cursor=cursor, match="ais32*", count=200)
        matched_keys.extend(batch)
        iterations += 1
        if cursor == 0 or len(matched_keys) >= 500:
            break
    print(f"Redis Ping: OK | Bounded SCAN iterations={iterations} | ais32* keys sampled={len(matched_keys)}")
    for k in sorted(matched_keys)[:30]:
        ttl = r.ttl(k)
        print(f"  key={k} | ttl={ttl}s")
    for qname in ("celery", "live_triage", "default"):
        qlen = r.llen(qname)
        if qlen:
            print(f"  queue={qname} | pending_len={qlen}")
except Exception as exc:
    print(f"[UNAVAILABLE/FAILED] Redis Inspection: {type(exc).__name__}: {exc}")

print("\n================================================================================")
print("END OF PHASE 1A SERVER 1 READ-ONLY DIAGNOSTICS")
print("================================================================================")
PYCODE
