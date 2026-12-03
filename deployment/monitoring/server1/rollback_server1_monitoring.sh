#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI VIM 1.0a — Server 1 Transaction-Verified Non-Destructive Rollback
# Restores exact transaction backup manifest (with SHA-256 verification)
# while preserving Prometheus TSDB history under /var/lib/prometheus/data.
# ==============================================================================
set -euo pipefail

TX_ID=""
BACKUP_ROOT="/var/backups/verdictum-monitoring"

while [ $# -gt 0 ]; do
  case "$1" in
    --tx-id) TX_ID="$2"; shift 2 ;;
    *) echo "[ERROR] Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [ "$EUID" -ne 0 ]; then
  echo "[ERROR] Run as root / sudo." >&2
  exit 1
fi

if [ -z "$TX_ID" ]; then
  if [ -s "$BACKUP_ROOT/latest_tx_id_server1" ]; then
    TX_ID="$(tr -d '[:space:]' < "$BACKUP_ROOT/latest_tx_id_server1")"
  else
    echo "[ERROR] No --tx-id provided and no $BACKUP_ROOT/latest_tx_id_server1 found." >&2
    exit 1
  fi
fi

MANIFEST="$BACKUP_ROOT/tx-$TX_ID/manifest.env"
if [ ! -s "$MANIFEST" ]; then
  echo "[ERROR] Transaction manifest not found: $MANIFEST" >&2
  exit 1
fi

# shellcheck disable=SC1090
source "$MANIFEST"

verify_bak_sha() {
  local file_path="$1"
  local expected_sha="$2"
  local actual_sha
  actual_sha="$(sha256sum "$file_path" | awk '{print $1}')"
  if [ "$actual_sha" != "$expected_sha" ]; then
    echo "[ERROR] Backup SHA-256 mismatch for $file_path ($actual_sha != $expected_sha)!" >&2
    exit 1
  fi
}

echo "Rolling back Server 1 VIM monitoring transaction: $TX_ID"
if [ "${PROM_WAS_ACTIVE:-false}" != "true" ]; then
  systemctl stop verdictum-prometheus.service || true
  if [ "${PROM_WAS_ENABLED:-false}" != "true" ]; then
    systemctl disable verdictum-prometheus.service || true
  fi
fi

if [ "${PROM_YML_BAK:-none}" != "none" ] && [ -f "$PROM_YML_BAK" ]; then
  verify_bak_sha "$PROM_YML_BAK" "$PROM_YML_SHA"
  cp -p "$PROM_YML_BAK" /etc/prometheus/prometheus.yml
else
  rm -f /etc/prometheus/prometheus.yml
fi

if [ "${PROM_ENV_BAK:-none}" != "none" ] && [ -f "$PROM_ENV_BAK" ]; then
  verify_bak_sha "$PROM_ENV_BAK" "$PROM_ENV_SHA"
  cp -p "$PROM_ENV_BAK" /etc/prometheus/prometheus.env
else
  rm -f /etc/prometheus/prometheus.env
fi

if [ "${PROM_WAS_ACTIVE:-false}" = "true" ]; then
  systemctl restart verdictum-prometheus.service
fi

if [ "${NE_DEFAULT_BAK:-none}" != "none" ] && [ -f "$NE_DEFAULT_BAK" ]; then
  verify_bak_sha "$NE_DEFAULT_BAK" "$NE_DEFAULT_SHA"
  cp -p "$NE_DEFAULT_BAK" /etc/default/prometheus-node-exporter
fi

if [ "${NE_WAS_INSTALLED:-false}" = "true" ]; then
  if [ "${NE_WAS_ACTIVE:-false}" = "true" ]; then
    systemctl restart prometheus-node-exporter.service
  else
    systemctl stop prometheus-node-exporter.service || true
  fi
else
  systemctl stop prometheus-node-exporter.service || true
  systemctl disable prometheus-node-exporter.service || true
fi

echo "Server 1 monitoring rollback complete (TX_ID=$TX_ID, /var/lib/prometheus/data preserved)."
