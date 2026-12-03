#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI VIM 1.0 — Server 2 (verdict-llm) Monitoring Setup (Idempotent)
# Installs native NVIDIA GPU collector, configures Node Exporter textfile + mTLS,
# and configures Nginx mTLS proxy (:9101) for vLLM /metrics without touching vLLM.
# ==============================================================================
set -euo pipefail

if [ "$EUID" -ne 0 ]; then
  echo "[ERROR] Run as root / sudo."
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVER1_OUTBOUND_IP="${SERVER1_OUTBOUND_IP:-45.64.199.13}"
INSTALL_DIR="/opt/verdictum-monitoring"
TEXTFILE_DIR="/var/lib/prometheus/node-exporter"
PKI_DIR="/etc/prometheus/pki"
BACKUP_DIR="/var/backups/verdictum-monitoring"

mkdir -p "$BACKUP_DIR"

echo "[1/7] Recording vLLM baseline (read-only; vllm-server.service will NOT be restarted)..."
if systemctl is-active --quiet vllm-server.service; then
  VLLM_PID_BEFORE="$(systemctl show -p MainPID --value vllm-server.service)"
  echo "  vllm-server.service active (MainPID=$VLLM_PID_BEFORE)"
else
  echo "[ERROR] vllm-server.service is not active; aborting to preserve safety."
  exit 1
fi

echo "[2/7] Verifying nvidia-smi binary and non-root prometheus user access..."
NVIDIA_SMI_BIN="$(command -v nvidia-smi || true)"
if [ -z "$NVIDIA_SMI_BIN" ]; then
  echo "[ERROR] nvidia-smi not found on Server 2."
  exit 1
fi
for grp in video render; do
  if getent group "$grp" >/dev/null 2>&1; then
    usermod -aG "$grp" prometheus || true
  fi
done
if ! su -s /bin/sh prometheus -c "$NVIDIA_SMI_BIN --query-gpu=name,uuid,driver_version --format=csv,noheader" >/dev/null 2>&1; then
  echo "[ERROR] User 'prometheus' cannot query nvidia-smi without privileges. Check /dev/nvidia* permissions."
  exit 1
fi
echo "  Verified non-root nvidia-smi access for user 'prometheus'."

echo "[3/7] Installing native GPU collector script and systemd units..."
mkdir -p "$INSTALL_DIR" "$TEXTFILE_DIR"
cp "$SCRIPT_DIR/verdictum_gpu_collector.py" "$INSTALL_DIR/verdictum_gpu_collector.py"
chmod 0755 "$INSTALL_DIR/verdictum_gpu_collector.py"
chown -R root:root "$INSTALL_DIR"
chown -R prometheus:prometheus "$TEXTFILE_DIR"
chmod 0755 "$TEXTFILE_DIR"

cp "$SCRIPT_DIR/verdictum-gpu-collector.service" /etc/systemd/system/verdictum-gpu-collector.service
cp "$SCRIPT_DIR/verdictum-gpu-collector.timer" /etc/systemd/system/verdictum-gpu-collector.timer
systemctl daemon-reload
systemctl enable verdictum-gpu-collector.timer
systemctl start verdictum-gpu-collector.service
systemctl start verdictum-gpu-collector.timer

echo "[4/7] Configuring Node Exporter textfile collector and mTLS..."
if [ -f /etc/default/prometheus-node-exporter ]; then
  cp /etc/default/prometheus-node-exporter "$BACKUP_DIR/prometheus-node-exporter.$(date +%Y%m%d%H%M%S).bak"
fi

# Preserve existing ARGS from /etc/default/prometheus-node-exporter
EXISTING_ARGS=""
if [ -f /etc/default/prometheus-node-exporter ]; then
  EXISTING_ARGS="$(grep -E '^ARGS=' /etc/default/prometheus-node-exporter | head -n1 | sed -E 's/^ARGS=//; s/^"//; s/"$//')"
fi

NEW_ARGS="$EXISTING_ARGS"
if [[ "$NEW_ARGS" != *"--collector.textfile.directory"* ]]; then
  NEW_ARGS="${NEW_ARGS} --collector.textfile.directory=${TEXTFILE_DIR}"
fi

if [ -f "$PKI_DIR/server2.crt" ] && [ -f "$PKI_DIR/server2.key" ] && [ -f "$PKI_DIR/ca.crt" ]; then
  cp "$SCRIPT_DIR/node-exporter-web-config.yml" /etc/prometheus/node-exporter-web-config.yml
  chown root:prometheus /etc/prometheus/node-exporter-web-config.yml /etc/prometheus/pki/server2.key
  chmod 0640 /etc/prometheus/node-exporter-web-config.yml /etc/prometheus/pki/server2.key
  chmod 0644 "$PKI_DIR/server2.crt" "$PKI_DIR/ca.crt"
  if [[ "$NEW_ARGS" != *"--web.config.file"* ]]; then
    NEW_ARGS="${NEW_ARGS} --web.config.file=/etc/prometheus/node-exporter-web-config.yml"
  fi
else
  echo "[WARNING] PKI files missing in $PKI_DIR; skipping Node Exporter mTLS enablement until certs are copied."
fi

NEW_ARGS="$(echo "$NEW_ARGS" | xargs)"
cat > /etc/default/prometheus-node-exporter <<EOF
# Managed safely by VIM 1.0 (existing arguments preserved)
ARGS="${NEW_ARGS}"
EOF

echo "[5/7] Restarting ONLY prometheus-node-exporter.service..."
systemctl restart prometheus-node-exporter.service
systemctl is-active --quiet prometheus-node-exporter.service

echo "[6/7] Configuring Nginx mTLS proxy (:9101 -> 127.0.0.1:8000/metrics) if PKI is present..."
if [ -f "$PKI_DIR/server2.crt" ] && [ -f "$PKI_DIR/server2.key" ] && [ -f "$PKI_DIR/ca.crt" ]; then
  if ! command -v nginx >/dev/null 2>&1; then
    DEBIAN_FRONTEND=noninteractive apt-get update -y
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends nginx-light || \
      DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends nginx
  fi
  cp "$SCRIPT_DIR/nginx-vllm-metrics-mtls.conf" /etc/nginx/sites-available/verdictum-vllm-metrics.conf
  ln -sf /etc/nginx/sites-available/verdictum-vllm-metrics.conf /etc/nginx/sites-enabled/verdictum-vllm-metrics.conf
  rm -f /etc/nginx/sites-enabled/default
  nginx -t
  systemctl enable nginx
  systemctl reload nginx || systemctl restart nginx
fi

echo "[7/7] Verifying UFW monitoring port restrictions and vLLM identity..."
if command -v ufw >/dev/null 2>&1; then
  ufw allow from "$SERVER1_OUTBOUND_IP" to any port 9100 proto tcp comment "VIM 1.0 Server 1 Node Exporter mTLS" >/dev/null || true
  ufw allow from "$SERVER1_OUTBOUND_IP" to any port 9101 proto tcp comment "VIM 1.0 Server 1 vLLM Metrics mTLS" >/dev/null || true
fi

VLLM_PID_AFTER="$(systemctl show -p MainPID --value vllm-server.service)"
if [ "$VLLM_PID_BEFORE" != "$VLLM_PID_AFTER" ]; then
  echo "[ERROR] vllm-server.service MainPID changed ($VLLM_PID_BEFORE -> $VLLM_PID_AFTER)!"
  exit 1
fi
echo "  Verified vllm-server.service untouched (MainPID=$VLLM_PID_AFTER)."
echo "Server 2 VIM 1.0 setup complete."
