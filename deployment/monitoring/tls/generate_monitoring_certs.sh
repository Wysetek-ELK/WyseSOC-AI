#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI VIM 1.0 — Mutual TLS Certificate Generator for Monitoring Transport
# Generates an internal CA, Server 2 (verdictum-cortex-01) server certificate,
# and Server 1 (Prometheus) client certificate. Private keys are chmod 0600.
# ==============================================================================
set -euo pipefail

OUT_DIR="${1:-/etc/verdictum-monitoring/pki}"
SERVER2_IP="${SERVER2_IP:-13.204.214.64}"
SERVER2_DNS="${SERVER2_DNS:-verdictum-cortex-01}"
DAYS_CA="${DAYS_CA:-3650}"
DAYS_LEAF="${DAYS_LEAF:-825}"

umask 077
mkdir -p "$OUT_DIR"
chmod 700 "$OUT_DIR"

if [ -f "$OUT_DIR/ca.crt" ] && [ -f "$OUT_DIR/server2.crt" ] && [ -f "$OUT_DIR/prometheus-client.crt" ]; then
  echo "[INFO] Existing VIM 1.0 PKI artifacts detected in $OUT_DIR; preserving existing certificates."
  exit 0
fi

# 1. Internal Root CA
openssl genrsa -out "$OUT_DIR/ca.key" 4096
chmod 600 "$OUT_DIR/ca.key"
openssl req -x509 -new -nodes -key "$OUT_DIR/ca.key" -sha256 -days "$DAYS_CA" \
  -subj "/O=Verdictum AI/OU=VIM Monitoring/CN=Verdictum Monitoring Root CA" \
  -out "$OUT_DIR/ca.crt"
chmod 644 "$OUT_DIR/ca.crt"

# 2. Server 2 Exporter + vLLM Metrics Proxy Server Certificate
cat > "$OUT_DIR/server2.ext" <<EOF
basicConstraints=CA:FALSE
keyUsage=digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:${SERVER2_DNS},DNS:verdict-llm,DNS:localhost,IP:${SERVER2_IP},IP:127.0.0.1
EOF

openssl genrsa -out "$OUT_DIR/server2.key" 2048
chmod 600 "$OUT_DIR/server2.key"
openssl req -new -key "$OUT_DIR/server2.key" \
  -subj "/O=Verdictum AI/OU=Verdictum Cortex/CN=${SERVER2_DNS}" \
  -out "$OUT_DIR/server2.csr"
openssl x509 -req -in "$OUT_DIR/server2.csr" -CA "$OUT_DIR/ca.crt" -CAkey "$OUT_DIR/ca.key" \
  -CAcreateserial -out "$OUT_DIR/server2.crt" -days "$DAYS_LEAF" -sha256 -extfile "$OUT_DIR/server2.ext"
chmod 644 "$OUT_DIR/server2.crt"

# 3. Server 1 Prometheus Client Certificate (mTLS)
cat > "$OUT_DIR/client.ext" <<EOF
basicConstraints=CA:FALSE
keyUsage=digitalSignature,keyEncipherment
extendedKeyUsage=clientAuth
EOF

openssl genrsa -out "$OUT_DIR/prometheus-client.key" 2048
chmod 600 "$OUT_DIR/prometheus-client.key"
openssl req -new -key "$OUT_DIR/prometheus-client.key" \
  -subj "/O=Verdictum AI/OU=Verdictum Core/CN=verdictum-prometheus-client" \
  -out "$OUT_DIR/prometheus-client.csr"
openssl x509 -req -in "$OUT_DIR/prometheus-client.csr" -CA "$OUT_DIR/ca.crt" -CAkey "$OUT_DIR/ca.key" \
  -CAcreateserial -out "$OUT_DIR/prometheus-client.crt" -days "$DAYS_LEAF" -sha256 -extfile "$OUT_DIR/client.ext"
chmod 644 "$OUT_DIR/prometheus-client.crt"

rm -f "$OUT_DIR"/*.csr "$OUT_DIR"/*.ext "$OUT_DIR"/*.srl

echo "[OK] Generated VIM 1.0 mTLS PKI bundle in $OUT_DIR"
echo "     Server 2 files: ca.crt, server2.crt, server2.key"
echo "     Server 1 files: ca.crt, prometheus-client.crt, prometheus-client.key"
