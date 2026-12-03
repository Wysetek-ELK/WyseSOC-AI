#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI VIM 1.0 — Server 1 Monitoring Rollback Script
# ==============================================================================
set -euo pipefail

if [ "$EUID" -ne 0 ]; then
  echo "[ERROR] Run as root / sudo."
  exit 1
fi

systemctl stop verdictum-prometheus.service || true
systemctl disable verdictum-prometheus.service || true
echo "Stopped verdictum-prometheus.service (TSDB data under /var/lib/prometheus/data preserved)."
