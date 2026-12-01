#!/usr/bin/env bash
# ==============================================================================
# VERDICTUM AI — POSTGRESQL AUTOMATED BACKUP & CHECKSUM SCRIPT (AIS 4.0 / VAI-6)
# ==============================================================================

set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/var/backups/ai-verdict}"
EXTERNAL_BACKUP_DIR="${EXTERNAL_BACKUP_DIR:-}"
DB_NAME="${DB_NAME:-ai_verdict}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_DUMP="$BACKUP_DIR/${DB_NAME}_backup_${TIMESTAMP}.dump"
BACKUP_SQL_GZ="$BACKUP_DIR/${DB_NAME}_backup_${TIMESTAMP}.sql.gz"
MANIFEST_FILE="$BACKUP_DIR/${DB_NAME}_backup_${TIMESTAMP}.sha256"

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

echo "Creating compressed custom-format PostgreSQL backup for '$DB_NAME'..."
sudo -u postgres pg_dump -Fc -Z 6 "$DB_NAME" -f "$BACKUP_DUMP"
chmod 600 "$BACKUP_DUMP"

echo "Creating gzipped SQL portability snapshot..."
sudo -u postgres pg_dump "$DB_NAME" | gzip > "$BACKUP_SQL_GZ"
chmod 600 "$BACKUP_SQL_GZ"

sha256sum "$BACKUP_DUMP" "$BACKUP_SQL_GZ" > "$MANIFEST_FILE"
chmod 600 "$MANIFEST_FILE"

if [ -n "$EXTERNAL_BACKUP_DIR" ] && [ -d "$EXTERNAL_BACKUP_DIR" ]; then
    cp -p "$BACKUP_DUMP" "$BACKUP_SQL_GZ" "$MANIFEST_FILE" "$EXTERNAL_BACKUP_DIR/"
    echo "Replicated verified backup artifacts to external target: $EXTERNAL_BACKUP_DIR"
fi

echo "Backup created successfully: $BACKUP_DUMP ($(du -h "$BACKUP_DUMP" | cut -f1))"

# Retention: Delete local backups older than RETENTION_DAYS
echo "Purging backups older than ${RETENTION_DAYS} days..."
find "$BACKUP_DIR" -type f \( -name "${DB_NAME}_backup_*.sql.gz" -o -name "${DB_NAME}_backup_*.dump" -o -name "${DB_NAME}_backup_*.sha256" \) -mtime +"$RETENTION_DAYS" -delete

echo "Backup rotation complete."

