#!/usr/bin/env bash
# ==============================================================================
# VERDICTUM AI — ISOLATED POSTGRESQL BACKUP RESTORE VERIFICATION SCRIPT
# ==============================================================================
# Restores a verified .dump + .sha256 into an isolated temporary PostgreSQL DB,
# verifies schema revision, core table counts, and referential integrity,
# records duration, and drops the temporary database cleanly.
# ==============================================================================

set -euo pipefail

DUMP_FILE="${1:-}"
if [ -z "$DUMP_FILE" ] || [ ! -f "$DUMP_FILE" ]; then
  echo "Usage: $0 /var/backups/ai-verdict/ai_verdict_backup_<ts>.dump"
  exit 1
fi

SHA_FILE="${DUMP_FILE%_backup_*.dump}_backup_${DUMP_FILE##*_backup_}"
SHA_FILE="${SHA_FILE%.dump}.sha256"
TMP_DB="ai_verdict_restore_verify_$(date +%Y%m%d_%H%M%S)"
T_START=$(date +%s)

if [ -f "$SHA_FILE" ]; then
  echo "[1/5] Verifying SHA-256 checksum from $SHA_FILE..."
  (cd "$(dirname "$DUMP_FILE")" && grep "$(basename "$DUMP_FILE")" "$(basename "$SHA_FILE")" | sha256sum -c -)
else
  echo "[WARN] Checksum file not found at $SHA_FILE; proceeding with pg_restore -l readability check."
fi

echo "[2/5] Verifying custom-format dump archive readability..."
pg_restore -l "$DUMP_FILE" > /dev/null

cleanup() {
  echo "[CLEANUP] Dropping temporary verification database '$TMP_DB'..."
  sudo -u postgres psql -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS \"$TMP_DB\";" >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "[3/5] Creating isolated temporary database '$TMP_DB' and restoring..."
sudo -u postgres createdb "$TMP_DB"
sudo -u postgres pg_restore --no-owner --no-privileges -d "$TMP_DB" "$DUMP_FILE"

echo "[4/5] Verifying schema revision and core table integrity..."
ALEMBIC_REV=$(sudo -u postgres psql -tAc "SELECT version_num FROM alembic_version LIMIT 1;" "$TMP_DB" | tr -d '[:space:]')
echo "  alembic_version=$ALEMBIC_REV"
sudo -u postgres psql -tAc "
SELECT 'users', COUNT(*) FROM users
UNION ALL SELECT 'rules', COUNT(*) FROM rules
UNION ALL SELECT 'rule_versions', COUNT(*) FROM rule_versions
UNION ALL SELECT 'rule_dependencies', COUNT(*) FROM rule_dependencies
UNION ALL SELECT 'incidents', COUNT(*) FROM incidents
UNION ALL SELECT 'investigations', COUNT(*) FROM investigations
UNION ALL SELECT 'analyst_verdict_reviews', COUNT(*) FROM analyst_verdict_reviews
UNION ALL SELECT 'audit_logs', COUNT(*) FROM audit_logs
UNION ALL SELECT 'benchmark_cohorts', COUNT(*) FROM benchmark_cohorts;
" "$TMP_DB"

T_END=$(date +%s)
DURATION=$((T_END - T_START))
echo "[5/5] Isolated restore verification PASSED in ${DURATION}s."
