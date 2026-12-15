#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI — Phase 1a Isolated PostgreSQL & Redis Integration Test Runner
# Executes ONLY: backend/tests/test_phase1a_pg_redis_integration.py
#
# MANDATORY ISOLATION INVARIANTS:
#   - Supports Rocky Linux (/usr/pgsql-*/bin/) & Debian/Ubuntu PG binary paths
#   - Uses mktemp -d for unique /tmp workspace; verifies ownership before cleanup
#   - Distinguishes native host ports (55432/16379) vs mapped container ports
#   - NEVER reads backend/.env or production credentials, DBs, or ports 5432/6379
#   - NEVER installs packages or restarts/modifies production services/migrations
#   - Verifies all app service calls use isolated PG & Redis instances
#   - Fails acceptance if either required integration test is skipped
# ==============================================================================
set -uo pipefail
umask 077

APP_DIR="${1:-/opt/wysesoc-ai}"
BACKEND_DIR="${APP_DIR}/backend"
TS_UTC="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${2:-/tmp/phase1a_isolated_integration_${TS_UTC}_$$.txt}"

ISO_PG_PORT=55432
ISO_REDIS_PORT=16379
ISO_PG_DB="p1a_iso_db_${TS_UTC,,}_$$"
ISO_PG_USER="p1a_iso_user"
ISO_PG_CONTAINER="p1a_iso_pg_${TS_UTC}_$$"
ISO_REDIS_CONTAINER="p1a_iso_redis_${TS_UTC}_$$"

WORK_ROOT=""
ISO_PG_DIR=""
ISO_REDIS_DIR=""
PG_MODE=""
REDIS_MODE=""
CREATED_PG_DIR=0
CREATED_PG_STARTED=0
CREATED_PG_CONTAINER=""
CREATED_REDIS_DIR=0
CREATED_REDIS_PID=""
CREATED_REDIS_CONTAINER=""
PG_CTL_BIN=""
PG_SOCK_DIR=""
SELF_UID="$(id -u)"

# Refuse any ambient production DSNs from environment
unset DATABASE_URL SYNC_DATABASE_URL REDIS_URL TEST_PG_DATABASE_URL TEST_REDIS_URL || true

if [[ ! -d "${BACKEND_DIR}" ]] || [[ ! -f "${BACKEND_DIR}/tests/test_phase1a_pg_redis_integration.py" ]]; then
  echo "[ERROR] Expected '${BACKEND_DIR}/tests/test_phase1a_pg_redis_integration.py' not found." >&2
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
  echo "[ERROR] Backend virtualenv Python not found under '${BACKEND_DIR}'. Refusing automatic install." >&2
  exit 2
fi

: > "${OUT_FILE}"
chmod 600 "${OUT_FILE}"
exec > >(tee "${OUT_FILE}") 2>&1

cleanup() {
  local rc=$?
  echo ""
  echo "## [CLEANUP] Removing ONLY script-created isolated resources..."
  if [[ -n "${CREATED_REDIS_PID}" ]] && kill -0 "${CREATED_REDIS_PID}" 2>/dev/null; then
    if [[ -O "/proc/${CREATED_REDIS_PID}" ]] 2>/dev/null || [[ "${SELF_UID}" -eq 0 ]]; then
      kill "${CREATED_REDIS_PID}" 2>/dev/null || true
      wait "${CREATED_REDIS_PID}" 2>/dev/null || true
    fi
  fi
  if [[ -n "${CREATED_REDIS_CONTAINER}" ]]; then
    if [[ "${REDIS_MODE}" == "docker" ]]; then
      docker rm -f "${CREATED_REDIS_CONTAINER}" >/dev/null 2>&1 || true
    elif [[ "${REDIS_MODE}" == "podman" ]]; then
      podman rm -f "${CREATED_REDIS_CONTAINER}" >/dev/null 2>&1 || true
    fi
  fi
  if [[ "${CREATED_PG_STARTED}" -eq 1 ]] && [[ -n "${PG_CTL_BIN}" ]] && [[ -n "${ISO_PG_DIR}" ]]; then
    if [[ "${SELF_UID}" -eq 0 ]] && id postgres >/dev/null 2>&1; then
      su -s /bin/sh postgres -c "'${PG_CTL_BIN}' -D '${ISO_PG_DIR}/data' -m immediate stop" >/dev/null 2>&1 || true
    else
      "${PG_CTL_BIN}" -D "${ISO_PG_DIR}/data" -m immediate stop >/dev/null 2>&1 || true
    fi
  fi
  if [[ -n "${CREATED_PG_CONTAINER}" ]]; then
    if [[ "${PG_MODE}" == "docker" ]]; then
      docker rm -f "${CREATED_PG_CONTAINER}" >/dev/null 2>&1 || true
    elif [[ "${PG_MODE}" == "podman" ]]; then
      podman rm -f "${CREATED_PG_CONTAINER}" >/dev/null 2>&1 || true
    fi
  fi
  # Verify ownership & mktemp prefix before deleting directories
  if [[ -n "${WORK_ROOT}" ]] && [[ -d "${WORK_ROOT}" ]] && [[ "${WORK_ROOT}" == /tmp/p1a_iso.* ]]; then
    local root_uid
    root_uid="$(stat -c '%u' "${WORK_ROOT}" 2>/dev/null || echo -1)"
    if [[ "${root_uid}" == "${SELF_UID}" ]]; then
      if [[ "${CREATED_REDIS_DIR}" -eq 1 ]] && [[ -d "${ISO_REDIS_DIR}" ]] && [[ "$(stat -c '%u' "${ISO_REDIS_DIR}" 2>/dev/null || echo -1)" == "${SELF_UID}" ]]; then
        rm -rf "${ISO_REDIS_DIR}" 2>/dev/null || true
      fi
      if [[ "${CREATED_PG_DIR}" -eq 1 ]] && [[ -d "${ISO_PG_DIR}" ]]; then
        local pg_uid pg_user_uid
        pg_uid="$(stat -c '%u' "${ISO_PG_DIR}" 2>/dev/null || echo -1)"
        pg_user_uid="$(id -u postgres 2>/dev/null || echo -2)"
        if [[ "${pg_uid}" == "${SELF_UID}" || "${pg_uid}" == "${pg_user_uid}" ]]; then
          rm -rf "${ISO_PG_DIR}" 2>/dev/null || true
        fi
      fi
      rmdir "${WORK_ROOT}" 2>/dev/null || true
    fi
  fi
  echo "Cleanup complete (exit=${rc}). Report: ${OUT_FILE}"
  return "${rc}"
}
trap cleanup EXIT INT TERM

WORK_ROOT="$(mktemp -d /tmp/p1a_iso.XXXXXXXXXX)"
chmod 700 "${WORK_ROOT}"
ISO_PG_DIR="${WORK_ROOT}/pg"
ISO_REDIS_DIR="${WORK_ROOT}/redis"

echo "================================================================================"
echo "VERDICTUM AI — PHASE 1A ISOLATED POSTGRESQL & REDIS INTEGRATION TESTS"
echo "Timestamp (UTC) : ${TS_UTC}"
echo "Backend Dir     : ${BACKEND_DIR}"
echo "Work Root       : ${WORK_ROOT}"
echo "Python          : ${PY_BIN}"
echo "Isolated Ports  : PG=127.0.0.1:${ISO_PG_PORT}, Redis=127.0.0.1:${ISO_REDIS_PORT}"
echo "================================================================================"

# Verify isolated ports are currently free (never collide with running services)
"${PY_BIN}" - <<PYPORT
import socket, sys
for p in (${ISO_PG_PORT}, ${ISO_REDIS_PORT}):
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", p)) == 0:
            print(f"[BLOCKED] Port 127.0.0.1:{p} is already bound. Refusing to continue.", file=sys.stderr)
            sys.exit(2)
PYPORT
if [[ $? -ne 0 ]]; then exit 2; fi

ISO_PG_PASS="$("${PY_BIN}" -c "import secrets; print(secrets.token_hex(16))")"
ISO_REDIS_PASS="$("${PY_BIN}" -c "import secrets; print(secrets.token_hex(16))")"

# Locate Rocky Linux (/usr/pgsql-*/bin/) & Debian (/usr/lib/postgresql/*/bin/) & container runtimes without installing packages
INITDB_BIN="$(command -v initdb 2>/dev/null || true)"
if [[ -z "${INITDB_BIN}" ]]; then
  INITDB_BIN="$(ls /usr/pgsql-*/bin/initdb /usr/lib/postgresql/*/bin/initdb 2>/dev/null | sort -V | tail -n1 || true)"
fi
if [[ -n "${INITDB_BIN}" ]]; then
  PG_BIN_DIR="$(dirname "${INITDB_BIN}")"
  PG_CTL_BIN="${PG_BIN_DIR}/pg_ctl"
  PSQL_BIN="${PG_BIN_DIR}/psql"
else
  PG_CTL_BIN=""
  PSQL_BIN=""
fi
REDIS_BIN="$(command -v redis-server 2>/dev/null || ls /usr/bin/redis-server /usr/local/bin/redis-server 2>/dev/null | head -n1 || true)"
HAS_DOCKER=0
if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then HAS_DOCKER=1; fi
HAS_PODMAN=0
if command -v podman >/dev/null 2>&1 && podman info >/dev/null 2>&1; then HAS_PODMAN=1; fi

echo "Detected Runtimes: initdb=${INITDB_BIN:-NONE} pg_ctl=${PG_CTL_BIN:-NONE} psql=${PSQL_BIN:-NONE} redis-server=${REDIS_BIN:-NONE} docker=${HAS_DOCKER} podman=${HAS_PODMAN}"

# 1. Start completely isolated temporary PostgreSQL
if [[ -n "${INITDB_BIN}" ]] && [[ -x "${PG_CTL_BIN}" ]] && [[ -x "${PSQL_BIN}" ]]; then
  PG_MODE="native"
  PG_SOCK_DIR="${ISO_PG_DIR}/sock"
  mkdir -p "${ISO_PG_DIR}/data" "${PG_SOCK_DIR}"
  CREATED_PG_DIR=1
  PW_FILE="${ISO_PG_DIR}/pgpass.txt"
  printf "%s\n" "${ISO_PG_PASS}" > "${PW_FILE}"
  chmod 600 "${PW_FILE}"
  if [[ "${SELF_UID}" -eq 0 ]]; then
    if ! id postgres >/dev/null 2>&1; then
      echo "[BLOCKED] System user 'postgres' missing for isolated initdb." >&2
      exit 2
    fi
    chmod 755 "${WORK_ROOT}"
    chown -R postgres:postgres "${ISO_PG_DIR}"
    chmod 700 "${ISO_PG_DIR}/data"
    su -s /bin/sh postgres -c "'${INITDB_BIN}' -D '${ISO_PG_DIR}/data' -U '${ISO_PG_USER}' --pwfile='${PW_FILE}' --auth=scram-sha-256 --encoding=UTF8 >/dev/null" \
      || { echo "[ERROR] Isolated PostgreSQL initdb (root) failed." >&2; exit 2; }
    su -s /bin/sh postgres -c "'${PG_CTL_BIN}' -D '${ISO_PG_DIR}/data' -l '${ISO_PG_DIR}/pg.log' -o \"-h 127.0.0.1 -p ${ISO_PG_PORT} -k '${PG_SOCK_DIR}' -c max_connections=20 -c shared_buffers=64MB -c statement_timeout=15000 -c lock_timeout=5000\" start" \
      || { echo "[ERROR] Isolated PostgreSQL startup (root) failed." >&2; cat "${ISO_PG_DIR}/pg.log" >&2 || true; exit 2; }
    CREATED_PG_STARTED=1
  else
    chmod 700 "${ISO_PG_DIR}/data"
    "${INITDB_BIN}" -D "${ISO_PG_DIR}/data" -U "${ISO_PG_USER}" --pwfile="${PW_FILE}" --auth=scram-sha-256 --encoding=UTF8 >/dev/null \
      || { echo "[ERROR] Isolated PostgreSQL initdb failed." >&2; exit 2; }
    "${PG_CTL_BIN}" -D "${ISO_PG_DIR}/data" -l "${ISO_PG_DIR}/pg.log" -o "-h 127.0.0.1 -p ${ISO_PG_PORT} -k '${PG_SOCK_DIR}' -c max_connections=20 -c shared_buffers=64MB -c statement_timeout=15000 -c lock_timeout=5000" start \
      || { echo "[ERROR] Isolated PostgreSQL startup failed." >&2; cat "${ISO_PG_DIR}/pg.log" >&2 || true; exit 2; }
    CREATED_PG_STARTED=1
  fi
  rm -f "${PW_FILE}"
  PGPASSWORD="${ISO_PG_PASS}" "${PSQL_BIN}" -h 127.0.0.1 -p "${ISO_PG_PORT}" -U "${ISO_PG_USER}" -d postgres -c "CREATE DATABASE \"${ISO_PG_DB}\";" >/dev/null \
    || { echo "[ERROR] Failed to create isolated PostgreSQL database '${ISO_PG_DB}'." >&2; exit 2; }
elif [[ "${HAS_DOCKER}" -eq 1 ]]; then
  PG_MODE="docker"
  docker run -d --name "${ISO_PG_CONTAINER}" --rm \
    --memory=512m --cpus=1 \
    -p "127.0.0.1:${ISO_PG_PORT}:5432" \
    -e "POSTGRES_USER=${ISO_PG_USER}" \
    -e "POSTGRES_PASSWORD=${ISO_PG_PASS}" \
    -e "POSTGRES_DB=${ISO_PG_DB}" \
    postgres:16-alpine -c max_connections=20 -c statement_timeout=15000 -c lock_timeout=5000 >/dev/null || exit 2
  CREATED_PG_CONTAINER="${ISO_PG_CONTAINER}"
elif [[ "${HAS_PODMAN}" -eq 1 ]]; then
  PG_MODE="podman"
  podman run -d --name "${ISO_PG_CONTAINER}" --rm \
    --memory=512m --cpus=1 \
    -p "127.0.0.1:${ISO_PG_PORT}:5432" \
    -e "POSTGRES_USER=${ISO_PG_USER}" \
    -e "POSTGRES_PASSWORD=${ISO_PG_PASS}" \
    -e "POSTGRES_DB=${ISO_PG_DB}" \
    postgres:16-alpine -c max_connections=20 -c statement_timeout=15000 -c lock_timeout=5000 >/dev/null || exit 2
  CREATED_PG_CONTAINER="${ISO_PG_CONTAINER}"
else
  echo "[BLOCKED] No isolated PostgreSQL runtime (/usr/pgsql-*/bin, /usr/lib/postgresql/*/bin, docker, or podman) available. Refusing live ai_verdict." >&2
  exit 2
fi

# 2. Start completely isolated temporary Redis
if [[ -n "${REDIS_BIN}" ]] && [[ -x "${REDIS_BIN}" ]]; then
  REDIS_MODE="native"
  mkdir -p "${ISO_REDIS_DIR}"
  CREATED_REDIS_DIR=1
  chmod 700 "${ISO_REDIS_DIR}"
  "${REDIS_BIN}" \
    --bind 127.0.0.1 \
    --port "${ISO_REDIS_PORT}" \
    --dir "${ISO_REDIS_DIR}" \
    --save "" \
    --appendonly no \
    --maxmemory 128mb \
    --maxclients 64 \
    --timeout 30 \
    --requirepass "${ISO_REDIS_PASS}" \
    --loglevel warning >/dev/null 2>&1 &
  CREATED_REDIS_PID=$!
  sleep 0.3
  if ! kill -0 "${CREATED_REDIS_PID}" 2>/dev/null; then
    echo "[ERROR] Isolated Redis server failed to start on 127.0.0.1:${ISO_REDIS_PORT}." >&2
    exit 2
  fi
elif [[ "${HAS_DOCKER}" -eq 1 ]]; then
  REDIS_MODE="docker"
  docker run -d --name "${ISO_REDIS_CONTAINER}" --rm \
    --memory=192m --cpus=0.5 \
    -p "127.0.0.1:${ISO_REDIS_PORT}:6379" \
    redis:7-alpine --save "" --appendonly no --maxmemory 128mb --maxclients 64 --requirepass "${ISO_REDIS_PASS}" >/dev/null || exit 2
  CREATED_REDIS_CONTAINER="${ISO_REDIS_CONTAINER}"
elif [[ "${HAS_PODMAN}" -eq 1 ]]; then
  REDIS_MODE="podman"
  podman run -d --name "${ISO_REDIS_CONTAINER}" --rm \
    --memory=192m --cpus=0.5 \
    -p "127.0.0.1:${ISO_REDIS_PORT}:6379" \
    redis:7-alpine --save "" --appendonly no --maxmemory 128mb --maxclients 64 --requirepass "${ISO_REDIS_PASS}" >/dev/null || exit 2
  CREATED_REDIS_CONTAINER="${ISO_REDIS_CONTAINER}"
else
  echo "[BLOCKED] No isolated Redis runtime (redis-server, docker, or podman) available. Refusing live Redis." >&2
  exit 2
fi

export TEST_PG_DATABASE_URL="postgresql+asyncpg://${ISO_PG_USER}:${ISO_PG_PASS}@127.0.0.1:${ISO_PG_PORT}/${ISO_PG_DB}"
export TEST_REDIS_URL="redis://:${ISO_REDIS_PASS}@127.0.0.1:${ISO_REDIS_PORT}/1"
export REDIS_URL="${TEST_REDIS_URL}"
export APP_ENV="testing"
export AI_VERDICT_TEST_ENV="phase1a-isolated-integration"
export DATABASE_URL="sqlite+aiosqlite:///:memory:"
export SYNC_DATABASE_URL="sqlite:///:memory:"
export REQUIRE_ISOLATED_PG_REDIS="1"
export PG_MODE REDIS_MODE ISO_PG_PORT ISO_REDIS_PORT ISO_PG_CONTAINER ISO_REDIS_CONTAINER

# 3. Verify native vs mapped container ports, DB identity & app settings isolation BEFORE running tests
"${PY_BIN}" - <<'PYVERIFY'
import asyncio, os, subprocess, sys, time
import asyncpg, redis

pg_dsn = os.environ["TEST_PG_DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://", 1)
r_url = os.environ["TEST_REDIS_URL"]
pg_mode = os.environ["PG_MODE"]
redis_mode = os.environ["REDIS_MODE"]
host_pg_port = int(os.environ["ISO_PG_PORT"])
host_redis_port = int(os.environ["ISO_REDIS_PORT"])

async def _verify_pg():
    for _ in range(30):
        try:
            conn = await asyncpg.connect(pg_dsn, timeout=2.0)
            row = await conn.fetchrow("SELECT current_database() AS db, inet_server_port() AS srv_port, inet_server_addr()::text AS srv_addr")
            peer = conn._transport.get_extra_info("peername") if getattr(conn, "_transport", None) else None
            await conn.close()
            assert row["db"] != "ai_verdict" and row["db"].startswith("p1a_iso_db_")
            if peer is not None:
                assert peer[0] == "127.0.0.1" and int(peer[1]) == host_pg_port
            if pg_mode == "native":
                assert int(row["srv_port"]) == host_pg_port and int(row["srv_port"]) != 5432
                print(f"[PASS] Verified native isolated PostgreSQL: db={row['db']} host_port={host_pg_port} server_port={row['srv_port']}")
            else:
                mapping = subprocess.check_output([pg_mode, "port", os.environ["ISO_PG_CONTAINER"], "5432/tcp"], text=True).strip()
                assert f"127.0.0.1:{host_pg_port}" in mapping
                assert int(row["srv_port"]) == 5432
                print(f"[PASS] Verified container isolated PostgreSQL: db={row['db']} host_port={host_pg_port} -> container_port={row['srv_port']} ({mapping})")
            return
        except AssertionError:
            raise
        except Exception:
            await asyncio.sleep(0.5)
    raise RuntimeError("Isolated PostgreSQL failed readiness/identity check")

asyncio.run(_verify_pg())

for _ in range(20):
    try:
        r = redis.from_url(r_url, decode_responses=True, socket_connect_timeout=2.0, socket_timeout=2.0)
        assert r.ping() is True
        cfg_port = int((r.config_get("port") or {}).get("port") or 0)
        assert r.dbsize() == 0
        if redis_mode == "native":
            assert cfg_port == host_redis_port and cfg_port != 6379
            print(f"[PASS] Verified native isolated Redis: host_port={host_redis_port} server_port={cfg_port} db=1 dbsize=0")
        else:
            mapping = subprocess.check_output([redis_mode, "port", os.environ["ISO_REDIS_CONTAINER"], "6379/tcp"], text=True).strip()
            assert f"127.0.0.1:{host_redis_port}" in mapping
            assert cfg_port == 6379
            print(f"[PASS] Verified container isolated Redis: host_port={host_redis_port} -> container_port={cfg_port} db=1 dbsize=0 ({mapping})")
        break
    except AssertionError:
        raise
    except Exception:
        time.sleep(0.3)
else:
    raise RuntimeError("Isolated Redis failed readiness/identity check")
PYVERIFY
if [[ $? -ne 0 ]]; then exit 2; fi

# Verify backend app settings strictly point to isolated resources (never production)
cd "${BACKEND_DIR}" || exit 1
"${PY_BIN}" - <<'PYSETTINGS'
import os
from app.config import settings
assert "sqlite" in str(settings.DATABASE_URL).lower(), f"Unsafe DATABASE_URL: {settings.DATABASE_URL}"
assert settings.REDIS_URL == os.environ["TEST_REDIS_URL"], f"REDIS_URL mismatch: {settings.REDIS_URL}"
print("[PASS] Verified app.config.settings uses isolated test settings only (no production DB/Redis loaded)")
PYSETTINGS
if [[ $? -ne 0 ]]; then exit 2; fi

# 4. Run Phase 1a PostgreSQL + Redis integration tests; fail if ANY test skips
PYTEST_LOG="${WORK_ROOT}/pytest_iso.log"
timeout 120s "${PY_BIN}" -m pytest tests/test_phase1a_pg_redis_integration.py -v --tb=short 2>&1 | tee "${PYTEST_LOG}"
TEST_RC=${PIPESTATUS[0]}
echo "Pytest exit code: ${TEST_RC}"
if grep -E "SKIPPED|[0-9]+ skipped" "${PYTEST_LOG}" >/dev/null 2>&1; then
  echo "[FAILED] Acceptance gate violated: one or more integration tests were SKIPPED."
  exit 3
fi
exit "${TEST_RC}"
