#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI VIM 1.0a — Server 1 Monitoring Setup (Hardened)
# - Enforces PKI preflight BEFORE mutating configuration
# - Preserves existing Node Exporter configuration, collectors & overrides
# - Reuses compatible Prometheus/Node Exporter or verifies SHA-256 checksums
# - Bounds TSDB retention size against measured disk headroom
# - Records transaction-ID backup manifest with SHA-256 checksums for rollback
# ==============================================================================
set -euo pipefail

DRY_RUN=0
TX_ID=""
SKIP_BACKEND_PROBE=0
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROM_VERSION="${PROM_VERSION:-2.55.1}"
NODE_EXPORTER_VERSION="${NODE_EXPORTER_VERSION:-1.10.2}"
PKI_DIR="${PKI_DIR:-/etc/prometheus/pki}"
SERVER2_IP="${SERVER2_IP:-13.204.214.64}"
SERVER2_DNS="${SERVER2_DNS:-verdictum-cortex-01}"
BACKUP_ROOT="/var/backups/verdictum-monitoring"

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run|--preflight) DRY_RUN=1; shift ;;
    --tx-id) TX_ID="$2"; shift 2 ;;
    --pki-dir) PKI_DIR="$2"; shift 2 ;;
    --server2-ip) SERVER2_IP="$2"; shift 2 ;;
    --server2-dns) SERVER2_DNS="$2"; shift 2 ;;
    --skip-backend-probe) SKIP_BACKEND_PROBE=1; shift ;;
    *) echo "[ERROR] Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [ "$DRY_RUN" -eq 0 ] && [ "$EUID" -ne 0 ]; then
  echo "[ERROR] Run as root / sudo (or pass --dry-run for preflight inspection)." >&2
  exit 1
fi

if [ -z "$TX_ID" ]; then
  TX_ID="vim1-$(date -u +%Y%m%dT%H%M%SZ)-$$"
fi

ARCH="$(uname -m)"
case "$ARCH" in
  x86_64) BIN_ARCH="amd64" ;;
  aarch64|arm64) BIN_ARCH="arm64" ;;
  *) echo "[ERROR] Unsupported architecture: $ARCH" >&2; exit 1 ;;
esac

preflight_server1_pki() {
  local ca_crt="$PKI_DIR/ca.crt"
  local cli_crt="$PKI_DIR/prometheus-client.crt"
  local cli_key="$PKI_DIR/prometheus-client.key"

  if [ -e "$PKI_DIR/ca.key" ] || [ -e "$PKI_DIR/server2.key" ]; then
    echo "[ERROR] Forbidden CA or Server 2 private key found inside runtime PKI dir ($PKI_DIR)." >&2
    return 1
  fi

  for f in "$ca_crt" "$cli_crt" "$cli_key"; do
    if [ ! -s "$f" ]; then
      echo "[ERROR] Required Server 1 PKI artifact missing or empty: $f" >&2
      return 1
    fi
  done

  local key_pub cert_pub
  key_pub="$(openssl pkey -in "$cli_key" -pubout 2>/dev/null | sha256sum | awk '{print $1}')"
  cert_pub="$(openssl x509 -in "$cli_crt" -pubkey -noout 2>/dev/null | sha256sum | awk '{print $1}')"
  if [ -z "$key_pub" ] || [ "$key_pub" != "$cert_pub" ]; then
    echo "[ERROR] Client private key ($cli_key) does not match certificate ($cli_crt)." >&2
    return 1
  fi

  openssl verify -CAfile "$ca_crt" "$cli_crt" >/dev/null 2>&1 || {
    echo "[ERROR] Client certificate ($cli_crt) failed verification against $ca_crt." >&2
    return 1
  }
  openssl x509 -in "$ca_crt" -checkend 86400 -noout >/dev/null 2>&1 || {
    echo "[ERROR] CA certificate ($ca_crt) is expired or expiring within 24h." >&2
    return 1
  }
  openssl x509 -in "$cli_crt" -checkend 86400 -noout >/dev/null 2>&1 || {
    echo "[ERROR] Client certificate ($cli_crt) is expired or expiring within 24h." >&2
    return 1
  }

  local txt
  txt="$(openssl x509 -in "$cli_crt" -noout -text)"
  if ! echo "$txt" | grep -q "TLS Web Client Authentication"; then
    echo "[ERROR] Client certificate ($cli_crt) missing clientAuth Extended Key Usage." >&2
    return 1
  fi
}

echo "[1/8] Discovering Server 1 OS, storage headroom, and existing monitoring..."
if [ -f /etc/os-release ]; then
  cat /etc/os-release
fi
df -h /

FREE_MB="$(df -Pm / | awk 'NR==2 {print $4}')"
FREE_GB="$((FREE_MB / 1024))"
if [ "$FREE_GB" -ge 25 ]; then
  PROM_RETENTION_SIZE="10GB"
elif [ "$FREE_GB" -ge 10 ]; then
  PROM_RETENTION_SIZE="$((FREE_GB / 3))GB"
else
  echo "[ERROR] Insufficient free disk space on / (${FREE_GB} GiB < 10 GiB) for Prometheus TSDB." >&2
  exit 1
fi
echo "  Disk headroom: ${FREE_GB} GiB free -> bounded TSDB retention size=${PROM_RETENTION_SIZE} (time=30d)"

echo "[2/8] Validating Server 1 Prometheus client PKI artifacts..."
preflight_server1_pki
echo "  PKI preflight passed ($PKI_DIR)."

echo "[3/8] Discovering existing Node Exporter & Backend /metrics..."
EXISTING_NE_ARGS=""
if [ -f /etc/default/prometheus-node-exporter ]; then
  EXISTING_NE_ARGS="$(grep -E '^ARGS=' /etc/default/prometheus-node-exporter | head -n1 | sed -E 's/^ARGS=//; s/^"//; s/"$//' || true)"
fi
echo "  Existing Node Exporter ARGS: ${EXISTING_NE_ARGS:-<none>}"

if [ "$SKIP_BACKEND_PROBE" -eq 0 ]; then
  if ! curl -fsS --max-time 5 http://127.0.0.1:8000/metrics | grep -q "ai_verdict_"; then
    echo "[ERROR] Backend metrics endpoint http://127.0.0.1:8000/metrics did not return expected Prometheus metrics." >&2
    exit 1
  fi
  echo "  Verified local backend metrics endpoint http://127.0.0.1:8000/metrics."
fi

if [ "$DRY_RUN" -eq 1 ]; then
  echo "[DRY-RUN] All Server 1 preflight checks passed. No files or services modified."
  exit 0
fi

echo "[4/8] Recording transaction backup manifest ($TX_ID)..."
TX_DIR="$BACKUP_ROOT/tx-$TX_ID"
mkdir -p "$TX_DIR"
chmod 700 "$BACKUP_ROOT" "$TX_DIR"

NE_WAS_INSTALLED="false"
NE_WAS_ACTIVE="false"
NE_WAS_ENABLED="false"
if systemctl list-unit-files prometheus-node-exporter.service >/dev/null 2>&1 && \
   systemctl list-unit-files prometheus-node-exporter.service | grep -q "prometheus-node-exporter.service"; then
  NE_WAS_INSTALLED="true"
  systemctl is-active --quiet prometheus-node-exporter.service && NE_WAS_ACTIVE="true"
  systemctl is-enabled --quiet prometheus-node-exporter.service && NE_WAS_ENABLED="true"
fi

NE_DEFAULT_BAK="none"
NE_DEFAULT_SHA="none"
if [ -f /etc/default/prometheus-node-exporter ]; then
  NE_DEFAULT_BAK="$TX_DIR/prometheus-node-exporter.bak"
  cp -p /etc/default/prometheus-node-exporter "$NE_DEFAULT_BAK"
  NE_DEFAULT_SHA="$(sha256sum "$NE_DEFAULT_BAK" | awk '{print $1}')"
fi

PROM_YML_BAK="none"
PROM_YML_SHA="none"
if [ -f /etc/prometheus/prometheus.yml ]; then
  PROM_YML_BAK="$TX_DIR/prometheus.yml.bak"
  cp -p /etc/prometheus/prometheus.yml "$PROM_YML_BAK"
  PROM_YML_SHA="$(sha256sum "$PROM_YML_BAK" | awk '{print $1}')"
fi

PROM_ENV_BAK="none"
PROM_ENV_SHA="none"
if [ -f /etc/prometheus/prometheus.env ]; then
  PROM_ENV_BAK="$TX_DIR/prometheus.env.bak"
  cp -p /etc/prometheus/prometheus.env "$PROM_ENV_BAK"
  PROM_ENV_SHA="$(sha256sum "$PROM_ENV_BAK" | awk '{print $1}')"
fi

PROM_WAS_ACTIVE="false"
PROM_WAS_ENABLED="false"
systemctl is-active --quiet verdictum-prometheus.service && PROM_WAS_ACTIVE="true"
systemctl is-enabled --quiet verdictum-prometheus.service && PROM_WAS_ENABLED="true"

cat > "$TX_DIR/manifest.env" <<EOF
TX_ID="$TX_ID"
CREATED_AT="$(date -u +%Y-%m-%dT%H%M%SZ)"
PKI_DIR="$PKI_DIR"
NE_WAS_INSTALLED="$NE_WAS_INSTALLED"
NE_WAS_ACTIVE="$NE_WAS_ACTIVE"
NE_WAS_ENABLED="$NE_WAS_ENABLED"
NE_DEFAULT_BAK="$NE_DEFAULT_BAK"
NE_DEFAULT_SHA="$NE_DEFAULT_SHA"
PROM_YML_BAK="$PROM_YML_BAK"
PROM_YML_SHA="$PROM_YML_SHA"
PROM_ENV_BAK="$PROM_ENV_BAK"
PROM_ENV_SHA="$PROM_ENV_SHA"
PROM_WAS_ACTIVE="$PROM_WAS_ACTIVE"
PROM_WAS_ENABLED="$PROM_WAS_ENABLED"
EOF
chmod 600 "$TX_DIR/manifest.env"

if ! id prometheus >/dev/null 2>&1; then
  useradd --system --no-create-home --shell /usr/sbin/nologin prometheus
fi

echo "[5/8] Configuring Server 1 Node Exporter (preserving existing flags, binding 127.0.0.1:9100)..."
reconcile_ne_args() {
  local current="$1"
  if [[ "$current" == *"--web.listen-address="* ]]; then
    echo "$current" | sed -E 's|--web\.listen-address=[^ ]+|--web.listen-address=127.0.0.1:9100|g'
  else
    echo "${current} --web.listen-address=127.0.0.1:9100"
  fi
}

if command -v apt-get >/dev/null 2>&1 && apt-cache show prometheus-node-exporter >/dev/null 2>&1; then
  if ! dpkg -s prometheus-node-exporter >/dev/null 2>&1; then
    DEBIAN_FRONTEND=noninteractive apt-get update -y
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends prometheus-node-exporter
  fi
  RECONCILED_ARGS="$(reconcile_ne_args "$EXISTING_NE_ARGS" | xargs)"
  cat > /etc/default/prometheus-node-exporter <<EOF
# Managed by Verdictum VIM 1.0a (tx=$TX_ID; existing flags preserved)
ARGS="${RECONCILED_ARGS}"
EOF
  systemctl enable prometheus-node-exporter.service
  systemctl restart prometheus-node-exporter.service
else
  if ! command -v node_exporter >/dev/null 2>&1 && [ ! -x /usr/local/bin/node_exporter ]; then
    TMP_NE="$(mktemp -d)"
    curl -fsSL "https://github.com/prometheus/node_exporter/releases/download/v${NODE_EXPORTER_VERSION}/node_exporter-${NODE_EXPORTER_VERSION}.linux-${BIN_ARCH}.tar.gz" -o "$TMP_NE/ne.tgz"
    curl -fsSL "https://github.com/prometheus/node_exporter/releases/download/v${NODE_EXPORTER_VERSION}/sha256sums.txt" -o "$TMP_NE/sha256sums.txt"
    (cd "$TMP_NE" && grep "node_exporter-${NODE_EXPORTER_VERSION}.linux-${BIN_ARCH}.tar.gz" sha256sums.txt | sed "s/node_exporter-${NODE_EXPORTER_VERSION}.linux-${BIN_ARCH}.tar.gz/ne.tgz/" | sha256sum -c -)
    tar -xzf "$TMP_NE/ne.tgz" -C "$TMP_NE"
    install -m 0755 "$TMP_NE/node_exporter-${NODE_EXPORTER_VERSION}.linux-${BIN_ARCH}/node_exporter" /usr/local/bin/node_exporter
    rm -rf "$TMP_NE"
  fi
  NE_BIN="$(command -v node_exporter || echo /usr/local/bin/node_exporter)"
  if [ ! -f /etc/systemd/system/prometheus-node-exporter.service ]; then
    cat > /etc/systemd/system/prometheus-node-exporter.service <<EOF
[Unit]
Description=Prometheus Node Exporter (Server 1 Localhost)
After=network-online.target

[Service]
Type=simple
User=prometheus
Group=prometheus
ExecStart=${NE_BIN} --web.listen-address=127.0.0.1:9100
Restart=always

[Install]
WantedBy=multi-user.target
EOF
    systemctl daemon-reload
  fi
  systemctl enable --now prometheus-node-exporter.service
fi
systemctl is-active --quiet prometheus-node-exporter.service

echo "[6/8] Installing/reusing Central Prometheus (127.0.0.1:9090)..."
PROM_BIN="$(command -v prometheus || true)"
PROMTOOL_BIN="$(command -v promtool || true)"
if [ -z "$PROM_BIN" ] || [ -z "$PROMTOOL_BIN" ]; then
  TMP_PROM="$(mktemp -d)"
  curl -fsSL "https://github.com/prometheus/prometheus/releases/download/v${PROM_VERSION}/prometheus-${PROM_VERSION}.linux-${BIN_ARCH}.tar.gz" -o "$TMP_PROM/prom.tgz"
  curl -fsSL "https://github.com/prometheus/prometheus/releases/download/v${PROM_VERSION}/sha256sums.txt" -o "$TMP_PROM/sha256sums.txt"
  (cd "$TMP_PROM" && grep "prometheus-${PROM_VERSION}.linux-${BIN_ARCH}.tar.gz" sha256sums.txt | sed "s/prometheus-${PROM_VERSION}.linux-${BIN_ARCH}.tar.gz/prom.tgz/" | sha256sum -c -)
  tar -xzf "$TMP_PROM/prom.tgz" -C "$TMP_PROM"
  install -m 0755 "$TMP_PROM/prometheus-${PROM_VERSION}.linux-${BIN_ARCH}/prometheus" /usr/local/bin/prometheus
  install -m 0755 "$TMP_PROM/prometheus-${PROM_VERSION}.linux-${BIN_ARCH}/promtool" /usr/local/bin/promtool
  rm -rf "$TMP_PROM"
  PROM_BIN="/usr/local/bin/prometheus"
  PROMTOOL_BIN="/usr/local/bin/promtool"
fi
echo "  Using Prometheus binary: $PROM_BIN ($($PROM_BIN --version 2>&1 | head -n1))"

echo "[7/8] Installing Prometheus config, PKI permissions, and validating via promtool..."
mkdir -p /etc/prometheus "$PKI_DIR" /var/lib/prometheus/data
chown root:prometheus /etc/prometheus "$PKI_DIR"
chmod 0750 /etc/prometheus "$PKI_DIR"
chown prometheus:prometheus /var/lib/prometheus/data
chmod 0750 /var/lib/prometheus/data

install -m 0640 -o root -g prometheus "$SCRIPT_DIR/prometheus.yml" /etc/prometheus/prometheus.yml
if [ "$SERVER2_IP" != "13.204.214.64" ]; then
  sed -i "s|13.204.214.64:|${SERVER2_IP}:|g" /etc/prometheus/prometheus.yml
fi
if [ "$SERVER2_DNS" != "verdictum-cortex-01" ]; then
  sed -i "s|server_name: verdictum-cortex-01|server_name: ${SERVER2_DNS}|g" /etc/prometheus/prometheus.yml
fi

cat > /etc/prometheus/prometheus.env <<EOF
PROM_RETENTION_SIZE=${PROM_RETENTION_SIZE}
EOF
chown root:prometheus /etc/prometheus/prometheus.env
chmod 0640 /etc/prometheus/prometheus.env

chown root:prometheus "$PKI_DIR/prometheus-client.key"
chmod 0640 "$PKI_DIR/prometheus-client.key"
chown root:prometheus "$PKI_DIR/ca.crt" "$PKI_DIR/prometheus-client.crt"
chmod 0644 "$PKI_DIR/ca.crt" "$PKI_DIR/prometheus-client.crt"

"$PROMTOOL_BIN" check config /etc/prometheus/prometheus.yml

echo "[8/8] Starting Central Prometheus service..."
install -m 0644 -o root -g root "$SCRIPT_DIR/prometheus.service" /etc/systemd/system/verdictum-prometheus.service
if [ "$PROM_BIN" != "/usr/local/bin/prometheus" ]; then
  sed -i "s|ExecStart=/usr/local/bin/prometheus|ExecStart=${PROM_BIN}|g" /etc/systemd/system/verdictum-prometheus.service
fi
systemctl daemon-reload
systemctl enable verdictum-prometheus.service
systemctl restart verdictum-prometheus.service
systemctl is-active --quiet verdictum-prometheus.service

for _ in 1 2 3 4 5 6 7 8 9 10; do
  if curl -fsS http://127.0.0.1:9090/-/ready >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
curl -fsS http://127.0.0.1:9090/-/ready

printf '%s\n' "$TX_ID" > "$BACKUP_ROOT/latest_tx_id_server1"
chmod 600 "$BACKUP_ROOT/latest_tx_id_server1"
echo ""
echo "Server 1 VIM 1.0a monitoring stack ready (TX_ID=$TX_ID)."
