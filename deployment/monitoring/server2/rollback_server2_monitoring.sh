#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI VIM 1.0a — Server 2 Transaction-Verified Non-Destructive Rollback
# Restores exact transaction backup manifest (with SHA-256 verification)
# without touching or restarting vllm-server.service.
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
  if [ -s "$BACKUP_ROOT/latest_tx_id_server2" ]; then
    TX_ID="$(tr -d '[:space:]' < "$BACKUP_ROOT/latest_tx_id_server2")"
  else
    echo "[ERROR] No --tx-id provided and no $BACKUP_ROOT/latest_tx_id_server2 found." >&2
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

VLLM_PID_BEFORE="$(systemctl show -p MainPID --value vllm-server.service || echo "")"

echo "Rolling back Server 2 VIM monitoring transaction: $TX_ID"
systemctl stop verdictum-gpu-collector.timer verdictum-gpu-collector.service || true
systemctl disable verdictum-gpu-collector.timer || true
rm -f /etc/systemd/system/verdictum-gpu-collector.service.d/10-gpu-groups.conf
rmdir /etc/systemd/system/verdictum-gpu-collector.service.d 2>/dev/null || true
rm -f /etc/systemd/system/verdictum-gpu-collector.service /etc/systemd/system/verdictum-gpu-collector.timer
systemctl daemon-reload
rm -f "${TEXTFILE_DIR:-/var/lib/prometheus/node-exporter}/verdictum_gpu.prom" \
      "${TEXTFILE_DIR:-/var/lib/prometheus/node-exporter}/.verdictum_gpu_last_success" \
      "${TEXTFILE_DIR:-/var/lib/prometheus/node-exporter}/.verdictum_gpu_collector.lock"

if [ "${NE_WEB_CFG_BAK:-none}" != "none" ] && [ -f "$NE_WEB_CFG_BAK" ]; then
  verify_bak_sha "$NE_WEB_CFG_BAK" "$NE_WEB_CFG_SHA"
  cp -p "$NE_WEB_CFG_BAK" /etc/prometheus/node-exporter-web-config.yml
else
  rm -f /etc/prometheus/node-exporter-web-config.yml
fi

if [ "${NE_DEFAULT_BAK:-none}" != "none" ] && [ -f "$NE_DEFAULT_BAK" ]; then
  verify_bak_sha "$NE_DEFAULT_BAK" "$NE_DEFAULT_SHA"
  cp -p "$NE_DEFAULT_BAK" /etc/default/prometheus-node-exporter
fi
if [ "${NE_WAS_ACTIVE:-false}" = "true" ]; then
  systemctl restart prometheus-node-exporter.service
fi

if [ "${NGINX_SITE_BAK:-none}" != "none" ] && [ -f "$NGINX_SITE_BAK" ]; then
  verify_bak_sha "$NGINX_SITE_BAK" "$NGINX_SITE_SHA"
  cp -p "$NGINX_SITE_BAK" /etc/nginx/sites-available/verdictum-vllm-metrics.conf
else
  rm -f /etc/nginx/sites-enabled/verdictum-vllm-metrics.conf /etc/nginx/sites-available/verdictum-vllm-metrics.conf
fi

if command -v nginx >/dev/null 2>&1; then
  if [ "${NGINX_WAS_ACTIVE:-false}" = "true" ]; then
    nginx -t && systemctl reload nginx
  else
    systemctl stop nginx || true
    if [ "${NGINX_WAS_ENABLED:-false}" != "true" ]; then
      systemctl disable nginx || true
    fi
  fi
fi

VLLM_PID_AFTER="$(systemctl show -p MainPID --value vllm-server.service || echo "")"
if [ -n "$VLLM_PID_BEFORE" ] && [ "$VLLM_PID_BEFORE" != "$VLLM_PID_AFTER" ]; then
  echo "[ERROR] vllm-server.service MainPID changed during rollback!" >&2
  exit 1
fi
echo "Server 2 monitoring rollback complete (TX_ID=$TX_ID, vllm-server.service untouched MainPID=$VLLM_PID_AFTER)."
