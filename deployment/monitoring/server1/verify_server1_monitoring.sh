#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI VIM 1.0a — Server 1 Monitoring & mTLS Live Verification
# Fails non-zero on ANY missing service, non-loopback listener, PKI leak,
# failed mTLS positive check, failed negative security check, down Prometheus
# target, or missing live GPU/host PromQL metric.
# ==============================================================================
set -euo pipefail

PKI_DIR="${PKI_DIR:-/etc/prometheus/pki}"
SERVER2_IP="${SERVER2_IP:-13.204.214.64}"
SERVER2_DNS="${SERVER2_DNS:-verdictum-cortex-01}"
PROMTOOL_BIN="$(command -v promtool || echo /usr/local/bin/promtool)"

echo "=== Verifying Server 1 Monitoring, mTLS Transport & Live Prometheus ==="

# 1. Systemd services & promtool config check
systemctl is-active --quiet prometheus-node-exporter.service || { echo "FAIL: prometheus-node-exporter.service inactive" >&2; exit 1; }
systemctl is-active --quiet verdictum-prometheus.service || { echo "FAIL: verdictum-prometheus.service inactive" >&2; exit 1; }
"$PROMTOOL_BIN" check config /etc/prometheus/prometheus.yml
echo "OK: Services active and prometheus.yml validated"

# 2. Loopback-only listeners (must NOT bind 0.0.0.0 or * / [::])
SOCKETS="$(ss -tlnp | grep -E ':9090\b|:9100\b')" || {
  echo "FAIL: Neither :9090 nor :9100 is listening" >&2
  exit 1
}
echo "$SOCKETS"
echo "$SOCKETS" | grep -q "127.0.0.1:9090" || { echo "FAIL: Prometheus not bound to 127.0.0.1:9090" >&2; exit 1; }
echo "$SOCKETS" | grep -q "127.0.0.1:9100" || { echo "FAIL: Node Exporter not bound to 127.0.0.1:9100" >&2; exit 1; }
if echo "$SOCKETS" | grep -qE '(0\.0\.0\.0|\*|\[::\]):(9090|9100)\b'; then
  echo "FAIL: Monitoring port exposed on non-loopback address!" >&2
  exit 1
fi
echo "OK: Local monitoring listeners bound strictly to 127.0.0.1"

# 3. PKI role separation & permissions
for forbidden in "$PKI_DIR/ca.key" "$PKI_DIR/server2.key"; do
  if [ -e "$forbidden" ]; then
    echo "FAIL: Forbidden private key in Server 1 runtime PKI dir: $forbidden" >&2
    exit 1
  fi
done
KEY_PERM="$(stat -c '%a' "$PKI_DIR/prometheus-client.key")"
case "$KEY_PERM" in
  600|640|400|440) ;;
  *) echo "FAIL: Insecure permissions ($KEY_PERM) on $PKI_DIR/prometheus-client.key" >&2; exit 1 ;;
esac
echo "OK: Server 1 PKI permissions and key separation verified"

# 4. Positive mTLS connectivity from Server 1 -> Server 2 (:9100 and :9101)
echo "--- Authenticated mTLS tests to Server 2 ($SERVER2_DNS @ $SERVER2_IP) ---"
curl --fail --silent --show-error --connect-timeout 5 --max-time 15 \
  --cacert "$PKI_DIR/ca.crt" \
  --cert "$PKI_DIR/prometheus-client.crt" \
  --key "$PKI_DIR/prometheus-client.key" \
  --resolve "${SERVER2_DNS}:9100:${SERVER2_IP}" \
  "https://${SERVER2_DNS}:9100/metrics" | grep -q '^verdictum_gpu_collection_success 1$'

curl --fail --silent --show-error --connect-timeout 5 --max-time 15 \
  --cacert "$PKI_DIR/ca.crt" \
  --cert "$PKI_DIR/prometheus-client.crt" \
  --key "$PKI_DIR/prometheus-client.key" \
  --resolve "${SERVER2_DNS}:9101:${SERVER2_IP}" \
  "https://${SERVER2_DNS}:9101/health" >/dev/null

curl --fail --silent --show-error --connect-timeout 5 --max-time 15 \
  --cacert "$PKI_DIR/ca.crt" \
  --cert "$PKI_DIR/prometheus-client.crt" \
  --key "$PKI_DIR/prometheus-client.key" \
  --resolve "${SERVER2_DNS}:9101:${SERVER2_IP}" \
  "https://${SERVER2_DNS}:9101/metrics" | grep -q 'vllm:'
echo "OK: Authenticated mTLS scrapes succeeded on :9100 and :9101"

# 5. Negative mTLS security checks from Server 1 -> Server 2
echo "--- Negative mTLS security checks ---"
# Missing client certificate must fail
if curl -fsS --connect-timeout 4 --max-time 8 --cacert "$PKI_DIR/ca.crt" \
  --resolve "${SERVER2_DNS}:9100:${SERVER2_IP}" "https://${SERVER2_DNS}:9100/metrics" >/dev/null 2>&1; then
  echo "FAIL: Server 2 :9100 accepted TLS without client cert!" >&2
  exit 1
fi
if curl -fsS --connect-timeout 4 --max-time 8 --cacert "$PKI_DIR/ca.crt" \
  --resolve "${SERVER2_DNS}:9101:${SERVER2_IP}" "https://${SERVER2_DNS}:9101/metrics" >/dev/null 2>&1; then
  echo "FAIL: Server 2 :9101 accepted TLS without client cert!" >&2
  exit 1
fi
# Incorrect server identity must fail
if curl -fsS --connect-timeout 4 --max-time 8 \
  --cacert "$PKI_DIR/ca.crt" --cert "$PKI_DIR/prometheus-client.crt" --key "$PKI_DIR/prometheus-client.key" \
  --resolve "wrong-host.invalid:9100:${SERVER2_IP}" "https://wrong-host.invalid:9100/metrics" >/dev/null 2>&1; then
  echo "FAIL: Wrong TLS server identity accepted!" >&2
  exit 1
fi
# Plain HTTP must not disclose metrics
if curl -fsS --connect-timeout 4 --max-time 8 "http://${SERVER2_IP}:9100/metrics" >/dev/null 2>&1; then
  echo "FAIL: Plain HTTP :9100 disclosed metrics!" >&2
  exit 1
fi
if curl -fsS --connect-timeout 4 --max-time 8 "http://${SERVER2_IP}:9101/metrics" >/dev/null 2>&1; then
  echo "FAIL: Plain HTTP :9101 disclosed metrics!" >&2
  exit 1
fi
# Inference endpoints must be rejected on :9101 proxy
HTTP_MODELS_CODE="$(curl -s -o /dev/null -w '%{http_code}' --connect-timeout 4 --max-time 8 \
  --cacert "$PKI_DIR/ca.crt" --cert "$PKI_DIR/prometheus-client.crt" --key "$PKI_DIR/prometheus-client.key" \
  --resolve "${SERVER2_DNS}:9101:${SERVER2_IP}" "https://${SERVER2_DNS}:9101/v1/models")"
if [ "$HTTP_MODELS_CODE" != "404" ]; then
  echo "FAIL: :9101 proxy did not return 404 for /v1/models (got $HTTP_MODELS_CODE)" >&2
  exit 1
fi
HTTP_POST_CODE="$(curl -s -o /dev/null -w '%{http_code}' -X POST --connect-timeout 4 --max-time 8 \
  --cacert "$PKI_DIR/ca.crt" --cert "$PKI_DIR/prometheus-client.crt" --key "$PKI_DIR/prometheus-client.key" \
  --resolve "${SERVER2_DNS}:9101:${SERVER2_IP}" "https://${SERVER2_DNS}:9101/metrics")"
if [ "$HTTP_POST_CODE" != "403" ] && [ "$HTTP_POST_CODE" != "405" ]; then
  echo "FAIL: :9101 proxy permitted non-GET method POST /metrics (got $HTTP_POST_CODE)" >&2
  exit 1
fi
echo "OK: All negative mTLS, plain-HTTP, identity, and proxy path/method checks rejected"

# 6. Verify all 5 Prometheus scrape targets are UP and live GPU metrics exist
echo "--- Prometheus Targets & Live Query Validation ---"
python3 - <<'PY'
import json
import sys
import urllib.request

with urllib.request.urlopen("http://127.0.0.1:9090/api/v1/targets?state=active", timeout=5) as resp:
    payload = json.loads(resp.read().decode("utf-8"))

targets = payload.get("data", {}).get("activeTargets", [])
expected_jobs = {
    "prometheus",
    "verdictum_app_node",
    "verdictum_app_backend",
    "verdictum_cortex_node",
    "verdictum_cortex_vllm",
}
found = {}
for t in targets:
    job = t.get("labels", {}).get("job")
    found[job] = (t.get("health"), t.get("lastError", ""))

missing = expected_jobs - set(found.keys())
if missing:
    print(f"FAIL: Missing Prometheus jobs: {sorted(missing)}", file=sys.stderr)
    sys.exit(1)

bad = {j: info for j, info in found.items() if j in expected_jobs and info[0] != "up"}
if bad:
    print(f"FAIL: Unhealthy Prometheus targets: {bad}", file=sys.stderr)
    sys.exit(1)

for j in sorted(expected_jobs):
    print(f"  Target {j}: {found[j][0]}")

for promql in (
    'verdictum_gpu_collection_success{server="verdictum-cortex-01"}',
    'verdictum_gpu_memory_total_bytes{server="verdictum-cortex-01"}',
    'verdictum_gpu_utilization_ratio{server="verdictum-cortex-01"}',
):
    url = "http://127.0.0.1:9090/api/v1/query?query=" + urllib.request.quote(promql)
    with urllib.request.urlopen(url, timeout=5) as r:
        q = json.loads(r.read().decode("utf-8"))
    res = q.get("data", {}).get("result", [])
    if not res:
        print(f"FAIL: Empty Prometheus query result for {promql}", file=sys.stderr)
        sys.exit(1)
    print(f"  Query {promql} -> {res[0]['value'][1]}")
PY

echo "Server 1 monitoring & mTLS verification PASSED."
