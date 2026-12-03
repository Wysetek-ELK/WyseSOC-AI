#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI VIM 1.0 — Server 1 Monitoring Setup (Node Exporter + Prometheus)
# Discovers actual OS, installs/reuses Node Exporter (127.0.0.1:9100) and
# Central Prometheus (127.0.0.1:9090) with 30d / 10GB bounded retention.
# ==============================================================================
set -euo pipefail

if [ "$EUID" -ne 0 ]; then
  echo "[ERROR] Run as root / sudo."
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROM_VERSION="${PROM_VERSION:-2.55.1}"
NODE_EXPORTER_VERSION="${NODE_EXPORTER_VERSION:-1.10.2}"
ARCH="$(uname -m)"
case "$ARCH" in
  x86_64) BIN_ARCH="amd64" ;;
  aarch64|arm64) BIN_ARCH="arm64" ;;
  *) echo "[ERROR] Unsupported architecture: $ARCH"; exit 1 ;;
esac

echo "[1/6] Discovering Server 1 OS baseline..."
cat /etc/os-release
df -h /

if ! id prometheus >/dev/null 2>&1; then
  useradd --system --no-create-home --shell /usr/sbin/nologin prometheus
fi

echo "[2/6] Configuring Server 1 Node Exporter (localhost-only 127.0.0.1:9100)..."
if command -v apt-get >/dev/null 2>&1 && apt-cache show prometheus-node-exporter >/dev/null 2>&1; then
  apt-get -s install --no-install-recommends prometheus-node-exporter
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends prometheus-node-exporter
  cat > /etc/default/prometheus-node-exporter <<EOF
ARGS="--web.listen-address=127.0.0.1:9100"
EOF
  systemctl enable --now prometheus-node-exporter
  systemctl restart prometheus-node-exporter
else
  TMP_NE="$(mktemp -d)"
  trap 'rm -rf "$TMP_NE"' EXIT
  curl -fsSL "https://github.com/prometheus/node_exporter/releases/download/v${NODE_EXPORTER_VERSION}/node_exporter-${NODE_EXPORTER_VERSION}.linux-${BIN_ARCH}.tar.gz" -o "$TMP_NE/ne.tgz"
  curl -fsSL "https://github.com/prometheus/node_exporter/releases/download/v${NODE_EXPORTER_VERSION}/sha256sums.txt" -o "$TMP_NE/sha256sums.txt"
  (cd "$TMP_NE" && grep "node_exporter-${NODE_EXPORTER_VERSION}.linux-${BIN_ARCH}.tar.gz" sha256sums.txt | sed "s/node_exporter-${NODE_EXPORTER_VERSION}.linux-${BIN_ARCH}.tar.gz/ne.tgz/" | sha256sum -c -)
  tar -xzf "$TMP_NE/ne.tgz" -C "$TMP_NE"
  install -m 0755 "$TMP_NE/node_exporter-${NODE_EXPORTER_VERSION}.linux-${BIN_ARCH}/node_exporter" /usr/local/bin/node_exporter
  cat > /etc/systemd/system/prometheus-node-exporter.service <<EOF
[Unit]
Description=Prometheus Node Exporter (Server 1 Localhost)
After=network-online.target

[Service]
Type=simple
User=prometheus
Group=prometheus
ExecStart=/usr/local/bin/node_exporter --web.listen-address=127.0.0.1:9100
Restart=always

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable --now prometheus-node-exporter.service
fi

echo "[3/6] Installing/updating Central Prometheus v${PROM_VERSION} (127.0.0.1:9090)..."
if [ ! -x /usr/local/bin/prometheus ] || [ ! -x /usr/local/bin/promtool ]; then
  TMP_PROM="$(mktemp -d)"
  curl -fsSL "https://github.com/prometheus/prometheus/releases/download/v${PROM_VERSION}/prometheus-${PROM_VERSION}.linux-${BIN_ARCH}.tar.gz" -o "$TMP_PROM/prom.tgz"
  curl -fsSL "https://github.com/prometheus/prometheus/releases/download/v${PROM_VERSION}/sha256sums.txt" -o "$TMP_PROM/sha256sums.txt"
  (cd "$TMP_PROM" && grep "prometheus-${PROM_VERSION}.linux-${BIN_ARCH}.tar.gz" sha256sums.txt | sed "s/prometheus-${PROM_VERSION}.linux-${BIN_ARCH}.tar.gz/prom.tgz/" | sha256sum -c -)
  tar -xzf "$TMP_PROM/prom.tgz" -C "$TMP_PROM"
  install -m 0755 "$TMP_PROM/prometheus-${PROM_VERSION}.linux-${BIN_ARCH}/prometheus" /usr/local/bin/prometheus
  install -m 0755 "$TMP_PROM/prometheus-${PROM_VERSION}.linux-${BIN_ARCH}/promtool" /usr/local/bin/promtool
  rm -rf "$TMP_PROM"
fi

echo "[4/6] Installing Prometheus configuration & verifying permissions..."
mkdir -p /etc/prometheus /etc/prometheus/pki /var/lib/prometheus/data
cp "$SCRIPT_DIR/prometheus.yml" /etc/prometheus/prometheus.yml
chown -R prometheus:prometheus /var/lib/prometheus/data
chown -R root:prometheus /etc/prometheus
chmod 0750 /etc/prometheus /etc/prometheus/pki
chmod 0640 /etc/prometheus/prometheus.yml
if [ -f /etc/prometheus/pki/prometheus-client.key ]; then
  chown root:prometheus /etc/prometheus/pki/prometheus-client.key
  chmod 0640 /etc/prometheus/pki/prometheus-client.key
fi

echo "[5/6] Validating Prometheus configuration with promtool..."
/usr/local/bin/promtool check config /etc/prometheus/prometheus.yml

echo "[6/6] Starting Central Prometheus service..."
cp "$SCRIPT_DIR/prometheus.service" /etc/systemd/system/verdictum-prometheus.service
systemctl daemon-reload
systemctl enable verdictum-prometheus.service
systemctl restart verdictum-prometheus.service
systemctl is-active --quiet verdictum-prometheus.service

curl -fsS http://127.0.0.1:9090/-/ready
echo ""
echo "Server 1 VIM 1.0 monitoring stack ready."
