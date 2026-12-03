#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI VIM 1.0a — Server 2 Local Telemetry & Security Verification
# Validates ONLY Server 2 local collector, metrics, services, sockets, server PKI,
# and rejects plain HTTP / unauthenticated TLS.
# NEVER expects Prometheus client private key or CA private key on Server 2.
# Authenticated mTLS scraping is verified from Server 1.
# ==============================================================================
set -euo pipefail

PKI_DIR="${PKI_DIR:-/etc/prometheus/pki}"
TEXTFILE_DIR="${TEXTFILE_DIR:-/var/lib/prometheus/node-exporter}"
PROM_FILE="$TEXTFILE_DIR/verdictum_gpu.prom"
MAX_AGE_SECONDS="${MAX_AGE_SECONDS:-20}"

echo "=== Verifying Server 2 Native GPU Collector, Node Exporter mTLS & Nginx Proxy ==="

# 1. Required systemd services
for svc in vllm-server.service prometheus-node-exporter.service verdictum-gpu-collector.timer nginx.service; do
  if systemctl is-active --quiet "$svc"; then
    echo "OK: $svc active"
  else
    echo "FAIL: $svc is NOT active" >&2
    exit 1
  fi
done
systemctl is-enabled --quiet verdictum-gpu-collector.timer || { echo "FAIL: verdictum-gpu-collector.timer not enabled" >&2; exit 1; }
echo "  vllm-server.service MainPID=$(systemctl show -p MainPID --value vllm-server.service) Start=$(systemctl show -p ExecMainStartTimestamp --value vllm-server.service)"

# 2. PKI role separation (NO ca.key or prometheus-client.key on Server 2!)
for forbidden in "$PKI_DIR/ca.key" "$PKI_DIR/prometheus-client.key" "$PKI_DIR/prometheus-client.crt"; do
  if [ -e "$forbidden" ]; then
    echo "FAIL: Forbidden credential present on Server 2: $forbidden" >&2
    exit 1
  fi
done
for req in "$PKI_DIR/ca.crt" "$PKI_DIR/server2.crt" "$PKI_DIR/server2.key" /etc/prometheus/node-exporter-web-config.yml; do
  if [ ! -s "$req" ]; then
    echo "FAIL: Missing required file: $req" >&2
    exit 1
  fi
done
openssl verify -CAfile "$PKI_DIR/ca.crt" "$PKI_DIR/server2.crt" >/dev/null
grep -q "RequireAndVerifyClientCert" /etc/prometheus/node-exporter-web-config.yml
grep -q "ssl_verify_client on" /etc/nginx/sites-enabled/verdictum-vllm-metrics.conf
echo "OK: Server 2 PKI separation & mTLS config verified"

# 3. Direct nvidia-smi vs local textfile metrics
echo "--- Direct nvidia-smi baseline ---"
SMI_LINE="$(nvidia-smi --query-gpu=index,name,uuid,driver_version,utilization.gpu,memory.used,memory.total,memory.free,temperature.gpu,power.draw --format=csv,noheader,nounits | head -n1)"
echo "$SMI_LINE"
SMI_UUID="$(echo "$SMI_LINE" | awk -F',' '{gsub(/^[ \t]+|[ \t]+$/, "", $3); print $3}')"
SMI_MEM_TOTAL_MIB="$(echo "$SMI_LINE" | awk -F',' '{gsub(/^[ \t]+|[ \t]+$/, "", $7); print $7}')"

if [ ! -s "$PROM_FILE" ]; then
  echo "FAIL: Collector textfile missing or empty: $PROM_FILE" >&2
  exit 1
fi
grep -q '^verdictum_gpu_collection_success 1$' "$PROM_FILE" || {
  echo "FAIL: verdictum_gpu_collection_success is not 1 in $PROM_FILE" >&2
  exit 1
}
grep -q "$SMI_UUID" "$PROM_FILE" || {
  echo "FAIL: GPU UUID $SMI_UUID missing from $PROM_FILE" >&2
  exit 1
}
EXPECTED_VRAM_BYTES="$((SMI_MEM_TOTAL_MIB * 1048576))"
grep -q "verdictum_gpu_memory_total_bytes{.*${SMI_UUID}.*} ${EXPECTED_VRAM_BYTES}$" "$PROM_FILE" || {
  echo "FAIL: verdictum_gpu_memory_total_bytes does not match ${EXPECTED_VRAM_BYTES}" >&2
  exit 1
}
LAST_TS="$(awk '/^verdictum_gpu_last_success_timestamp_seconds / {print int($2)}' "$PROM_FILE")"
NOW_TS="$(date +%s)"
AGE="$((NOW_TS - LAST_TS))"
if [ "$AGE" -gt "$MAX_AGE_SECONDS" ]; then
  echo "FAIL: GPU collector timestamp age ${AGE}s > ${MAX_AGE_SECONDS}s" >&2
  exit 1
fi
echo "OK: Local GPU textfile metrics fresh (age=${AGE}s, UUID=${SMI_UUID}, VRAM=${EXPECTED_VRAM_BYTES} bytes)"

# 4. Listening sockets
ss -tlnp | grep -qE ':9100\b' || { echo "FAIL: Port 9100 not listening" >&2; exit 1; }
ss -tlnp | grep -qE ':9101\b' || { echo "FAIL: Port 9101 not listening" >&2; exit 1; }
echo "OK: Listening sockets :9100 and :9101 verified"

# 5. Negative security checks (plain HTTP and unauthenticated TLS MUST fail)
if curl -fsS --max-time 3 http://127.0.0.1:9100/metrics >/dev/null 2>&1; then
  echo "FAIL: Node Exporter :9100 disclosed metrics over plain HTTP!" >&2
  exit 1
fi
if curl -fsS --max-time 3 --cacert "$PKI_DIR/ca.crt" https://127.0.0.1:9100/metrics >/dev/null 2>&1; then
  echo "FAIL: Node Exporter :9100 accepted TLS connection without client cert!" >&2
  exit 1
fi
if curl -fsS --max-time 3 http://127.0.0.1:9101/metrics >/dev/null 2>&1; then
  echo "FAIL: Nginx :9101 disclosed metrics over plain HTTP!" >&2
  exit 1
fi
if curl -fsS --max-time 3 --cacert "$PKI_DIR/ca.crt" https://127.0.0.1:9101/metrics >/dev/null 2>&1; then
  echo "FAIL: Nginx :9101 accepted TLS connection without client cert!" >&2
  exit 1
fi
echo "OK: Negative plain-HTTP & missing-client-cert checks rejected on :9100 and :9101"
echo "Server 2 verification PASSED."
