#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI VIM 1.0 — Server 2 Live Telemetry Verification Script
# ==============================================================================
set -euo pipefail

PKI_DIR="${PKI_DIR:-/etc/prometheus/pki}"
echo "=== Verifying Server 2 Native GPU & Node Exporter Integration ==="

systemctl is-active --quiet vllm-server.service && echo "OK: vllm-server.service active (MainPID=$(systemctl show -p MainPID --value vllm-server.service))"
systemctl is-active --quiet prometheus-node-exporter.service && echo "OK: prometheus-node-exporter.service active"
systemctl is-active --quiet verdictum-gpu-collector.timer && echo "OK: verdictum-gpu-collector.timer active"

echo "--- Direct nvidia-smi baseline ---"
nvidia-smi --query-gpu=index,name,uuid,driver_version,utilization.gpu,memory.used,memory.total,memory.free,temperature.gpu,power.draw --format=csv

echo "--- Node Exporter verdictum_gpu_ metrics ---"
if [ -f "$PKI_DIR/ca.crt" ] && [ -f "$PKI_DIR/prometheus-client.crt" ]; then
  curl -fsS --cacert "$PKI_DIR/ca.crt" --cert "$PKI_DIR/prometheus-client.crt" --key "$PKI_DIR/prometheus-client.key" \
    https://127.0.0.1:9100/metrics | grep -E '^verdictum_gpu_|^node_textfile_scrape_error'
else
  curl -fsS http://127.0.0.1:9100/metrics | grep -E '^verdictum_gpu_|^node_textfile_scrape_error'
fi
