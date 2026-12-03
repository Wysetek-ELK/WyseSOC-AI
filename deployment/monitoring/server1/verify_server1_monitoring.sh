#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI VIM 1.0 — Server 1 Monitoring Verification Script
# ==============================================================================
set -euo pipefail

echo "=== Verifying Server 1 Node Exporter & Prometheus ==="
systemctl is-active --quiet prometheus-node-exporter.service && echo "OK: Server 1 Node Exporter active"
systemctl is-active --quiet verdictum-prometheus.service && echo "OK: verdictum-prometheus.service active"

promtool check config /etc/prometheus/prometheus.yml

echo "--- Listening sockets (must bind 127.0.0.1 only) ---"
ss -tlnp | grep -E ':9090|:9100' || true

echo "--- Prometheus Targets Health ---"
curl -fsS http://127.0.0.1:9090/api/v1/targets | python3 -m json.tool | grep -E '"job"|"health"|"lastError"' || true
