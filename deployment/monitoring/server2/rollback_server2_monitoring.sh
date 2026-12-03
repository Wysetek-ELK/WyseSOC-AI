#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI VIM 1.0 — Server 2 Monitoring Rollback Script (Non-Destructive)
# Restores /etc/default/prometheus-node-exporter without touching vllm-server.
# ==============================================================================
set -euo pipefail

if [ "$EUID" -ne 0 ]; then
  echo "[ERROR] Run as root / sudo."
  exit 1
fi

BACKUP_DIR="/var/backups/verdictum-monitoring"
LATEST_BAK="$(ls -t "$BACKUP_DIR"/prometheus-node-exporter.*.bak 2>/dev/null | head -n1 || true)"

systemctl stop verdictum-gpu-collector.timer verdictum-gpu-collector.service || true
systemctl disable verdictum-gpu-collector.timer || true
rm -f /var/lib/prometheus/node-exporter/verdictum_gpu.prom

if [ -n "$LATEST_BAK" ] && [ -f "$LATEST_BAK" ]; then
  cp "$LATEST_BAK" /etc/default/prometheus-node-exporter
  systemctl restart prometheus-node-exporter.service
fi

rm -f /etc/nginx/sites-enabled/verdictum-vllm-metrics.conf
if command -v nginx >/dev/null 2>&1 && systemctl is-active --quiet nginx; then
  nginx -t && systemctl reload nginx
fi

echo "Server 2 monitoring rollback complete (vllm-server.service untouched)."
