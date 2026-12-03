#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI VIM 1.0a — Server 2 (verdict-llm) Monitoring Setup (Hardened)
# - Enforces PKI preflight BEFORE any mutation (fails securely if missing/invalid)
# - Preserves existing Node Exporter flags/collectors & Nginx sites
# - Records transaction-ID backup manifest with SHA-256 checksums for rollback
# - Never touches or restarts vllm-server.service
# ==============================================================================
set -euo pipefail

DRY_RUN=0
TX_ID=""
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVER1_OUTBOUND_IP="${SERVER1_OUTBOUND_IP:-45.64.199.13}"
SERVER2_DNS="${SERVER2_DNS:-verdictum-cortex-01}"
INSTALL_DIR="/opt/verdictum-monitoring"
TEXTFILE_DIR="${TEXTFILE_DIR:-/var/lib/prometheus/node-exporter}"
PKI_DIR="${PKI_DIR:-/etc/prometheus/pki}"
BACKUP_ROOT="/var/backups/verdictum-monitoring"

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run|--preflight) DRY_RUN=1; shift ;;
    --tx-id) TX_ID="$2"; shift 2 ;;
    --pki-dir) PKI_DIR="$2"; shift 2 ;;
    --textfile-dir) TEXTFILE_DIR="$2"; shift 2 ;;
    --server1-ip) SERVER1_OUTBOUND_IP="$2"; shift 2 ;;
    --server2-dns) SERVER2_DNS="$2"; shift 2 ;;
    *)
      echo "[ERROR] Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [ "$DRY_RUN" -eq 0 ] && [ "$EUID" -ne 0 ]; then
  echo "[ERROR] Run as root / sudo (or pass --dry-run for preflight inspection)." >&2
  exit 1
fi

if [ -z "$TX_ID" ]; then
  TX_ID="vim2-$(date -u +%Y%m%dT%H%M%SZ)-$$"
fi

preflight_server2_pki() {
  local ca_crt="$PKI_DIR/ca.crt"
  local s2_crt="$PKI_DIR/server2.crt"
  local s2_key="$PKI_DIR/server2.key"

  if [ -e "$PKI_DIR/ca.key" ] || [ -e "$PKI_DIR/prometheus-client.key" ] || [ -e "$PKI_DIR/prometheus-client.crt" ]; then
    echo "[ERROR] Forbidden CA or Prometheus client credentials found in Server 2 PKI dir ($PKI_DIR)." >&2
    return 1
  fi

  for f in "$ca_crt" "$s2_crt" "$s2_key"; do
    if [ ! -s "$f" ]; then
      echo "[ERROR] Required Server 2 PKI artifact missing or empty: $f" >&2
      return 1
    fi
  done

  local key_pub cert_pub
  key_pub="$(openssl pkey -in "$s2_key" -pubout 2>/dev/null | sha256sum | awk '{print $1}')"
  cert_pub="$(openssl x509 -in "$s2_crt" -pubkey -noout 2>/dev/null | sha256sum | awk '{print $1}')"
  if [ -z "$key_pub" ] || [ "$key_pub" != "$cert_pub" ]; then
    echo "[ERROR] Server 2 private key ($s2_key) does not match certificate ($s2_crt)." >&2
    return 1
  fi

  openssl verify -CAfile "$ca_crt" "$s2_crt" >/dev/null 2>&1 || {
    echo "[ERROR] Server 2 certificate ($s2_crt) failed chain verification against $ca_crt." >&2
    return 1
  }
  openssl x509 -in "$ca_crt" -checkend 86400 -noout >/dev/null 2>&1 || {
    echo "[ERROR] CA certificate ($ca_crt) is expired or expiring within 24h." >&2
    return 1
  }
  openssl x509 -in "$s2_crt" -checkend 86400 -noout >/dev/null 2>&1 || {
    echo "[ERROR] Server 2 certificate ($s2_crt) is expired or expiring within 24h." >&2
    return 1
  }

  local txt
  txt="$(openssl x509 -in "$s2_crt" -noout -text)"
  if ! echo "$txt" | grep -q "TLS Web Server Authentication"; then
    echo "[ERROR] Server 2 certificate ($s2_crt) missing serverAuth Extended Key Usage." >&2
    return 1
  fi
  if ! echo "$txt" | grep -q "DNS:${SERVER2_DNS}"; then
    echo "[ERROR] Server 2 certificate ($s2_crt) missing SAN DNS:${SERVER2_DNS}." >&2
    return 1
  fi
}

echo "[1/8] Checking vLLM baseline (read-only; vllm-server.service will NEVER be restarted)..."
if systemctl is-active --quiet vllm-server.service; then
  VLLM_PID_BEFORE="$(systemctl show -p MainPID --value vllm-server.service)"
  VLLM_START_BEFORE="$(systemctl show -p ExecMainStartTimestamp --value vllm-server.service)"
  echo "  vllm-server.service active (MainPID=$VLLM_PID_BEFORE, Start=$VLLM_START_BEFORE)"
else
  echo "[ERROR] vllm-server.service is not active; aborting." >&2
  exit 1
fi

echo "[2/8] Validating Server 2 mTLS PKI artifacts before mutating services..."
preflight_server2_pki
echo "  PKI preflight passed ($PKI_DIR)."

echo "[3/8] Discovering existing Node Exporter, Nginx, listeners, and GPU permissions..."
NVIDIA_SMI_BIN="$(command -v nvidia-smi || true)"
if [ -z "$NVIDIA_SMI_BIN" ]; then
  echo "[ERROR] nvidia-smi not found on Server 2." >&2
  exit 1
fi
if ! id prometheus >/dev/null 2>&1; then
  echo "[ERROR] Expected service user 'prometheus' does not exist on Server 2." >&2
  exit 1
fi

EXISTING_ARGS=""
if [ -f /etc/default/prometheus-node-exporter ]; then
  EXISTING_ARGS="$(grep -E '^ARGS=' /etc/default/prometheus-node-exporter | head -n1 | sed -E 's/^ARGS=//; s/^"//; s/"$//' || true)"
fi
echo "  Existing Node Exporter ARGS: ${EXISTING_ARGS:-<none>}"

if [[ "$EXISTING_ARGS" == *"--collector.textfile.directory="* ]]; then
  CURRENT_TF_DIR="$(echo "$EXISTING_ARGS" | sed -nE 's/.*--collector\.textfile\.directory=([^ ]+).*/\1/p')"
  if [ -n "$CURRENT_TF_DIR" ] && [ "$CURRENT_TF_DIR" != "$TEXTFILE_DIR" ]; then
    echo "[ERROR] Existing Node Exporter textfile directory ($CURRENT_TF_DIR) conflicts with $TEXTFILE_DIR. Pass --textfile-dir $CURRENT_TF_DIR to align." >&2
    exit 1
  fi
fi

# Check systemd drop-ins on prometheus-node-exporter
if [ -d /etc/systemd/system/prometheus-node-exporter.service.d ]; then
  echo "  Detected Node Exporter systemd overrides under /etc/systemd/system/prometheus-node-exporter.service.d/"
fi

# Check whether port 9101 is already owned by a non-Nginx process
if command -v ss >/dev/null 2>&1; then
  P9101_OWNER="$(ss -tlnp 2>/dev/null | grep -E ':9101\b' || true)"
  if [ -n "$P9101_OWNER" ] && [[ "$P9101_OWNER" != *"nginx"* ]]; then
    echo "[ERROR] Port 9101 is already bound by a non-Nginx process: $P9101_OWNER" >&2
    exit 1
  fi
fi

# Discover existing GPU groups cleanly
GPU_GROUPS=""
for grp in video render; do
  if getent group "$grp" >/dev/null 2>&1; then
    GPU_GROUPS="${GPU_GROUPS} ${grp}"
  fi
done
GPU_GROUPS="$(echo "$GPU_GROUPS" | xargs)"
echo "  Detected GPU access groups: ${GPU_GROUPS:-<none>}"

if [ "$DRY_RUN" -eq 1 ]; then
  echo "[DRY-RUN] All Server 2 preflight checks passed. No files or services modified."
  exit 0
fi

echo "[4/8] Recording transaction backup manifest ($TX_ID)..."
TX_DIR="$BACKUP_ROOT/tx-$TX_ID"
mkdir -p "$TX_DIR"
chmod 700 "$BACKUP_ROOT" "$TX_DIR"

NE_WAS_ACTIVE="false"
NE_WAS_ENABLED="false"
systemctl is-active --quiet prometheus-node-exporter.service && NE_WAS_ACTIVE="true"
systemctl is-enabled --quiet prometheus-node-exporter.service && NE_WAS_ENABLED="true"

NE_DEFAULT_BAK="none"
NE_DEFAULT_SHA="none"
if [ -f /etc/default/prometheus-node-exporter ]; then
  NE_DEFAULT_BAK="$TX_DIR/prometheus-node-exporter.bak"
  cp -p /etc/default/prometheus-node-exporter "$NE_DEFAULT_BAK"
  NE_DEFAULT_SHA="$(sha256sum "$NE_DEFAULT_BAK" | awk '{print $1}')"
fi

NE_WEB_CFG_BAK="none"
NE_WEB_CFG_SHA="none"
if [ -f /etc/prometheus/node-exporter-web-config.yml ]; then
  NE_WEB_CFG_BAK="$TX_DIR/node-exporter-web-config.yml.bak"
  cp -p /etc/prometheus/node-exporter-web-config.yml "$NE_WEB_CFG_BAK"
  NE_WEB_CFG_SHA="$(sha256sum "$NE_WEB_CFG_BAK" | awk '{print $1}')"
fi

NGINX_WAS_INSTALLED="false"
NGINX_WAS_ACTIVE="false"
NGINX_WAS_ENABLED="false"
if command -v nginx >/dev/null 2>&1; then
  NGINX_WAS_INSTALLED="true"
  systemctl is-active --quiet nginx && NGINX_WAS_ACTIVE="true"
  systemctl is-enabled --quiet nginx && NGINX_WAS_ENABLED="true"
fi

NGINX_SITE_BAK="none"
NGINX_SITE_SHA="none"
if [ -f /etc/nginx/sites-available/verdictum-vllm-metrics.conf ]; then
  NGINX_SITE_BAK="$TX_DIR/verdictum-vllm-metrics.conf.bak"
  cp -p /etc/nginx/sites-available/verdictum-vllm-metrics.conf "$NGINX_SITE_BAK"
  NGINX_SITE_SHA="$(sha256sum "$NGINX_SITE_BAK" | awk '{print $1}')"
fi

cat > "$TX_DIR/manifest.env" <<EOF
TX_ID="$TX_ID"
CREATED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
VLLM_PID_BEFORE="$VLLM_PID_BEFORE"
TEXTFILE_DIR="$TEXTFILE_DIR"
PKI_DIR="$PKI_DIR"
NE_WAS_ACTIVE="$NE_WAS_ACTIVE"
NE_WAS_ENABLED="$NE_WAS_ENABLED"
NE_DEFAULT_BAK="$NE_DEFAULT_BAK"
NE_DEFAULT_SHA="$NE_DEFAULT_SHA"
NE_WEB_CFG_BAK="$NE_WEB_CFG_BAK"
NE_WEB_CFG_SHA="$NE_WEB_CFG_SHA"
NGINX_WAS_INSTALLED="$NGINX_WAS_INSTALLED"
NGINX_WAS_ACTIVE="$NGINX_WAS_ACTIVE"
NGINX_WAS_ENABLED="$NGINX_WAS_ENABLED"
NGINX_SITE_BAK="$NGINX_SITE_BAK"
NGINX_SITE_SHA="$NGINX_SITE_SHA"
EOF
chmod 600 "$TX_DIR/manifest.env"

echo "[5/8] Configuring non-root GPU collector & verifying nvidia-smi access..."
for grp in $GPU_GROUPS; do
  usermod -aG "$grp" prometheus
done
if ! su -s /bin/sh prometheus -c "$NVIDIA_SMI_BIN --query-gpu=name,uuid,driver_version --format=csv,noheader" >/dev/null 2>&1; then
  echo "[ERROR] User 'prometheus' cannot execute nvidia-smi without root privileges." >&2
  exit 1
fi

mkdir -p "$INSTALL_DIR" "$TEXTFILE_DIR"
chown root:root "$INSTALL_DIR"
chmod 0755 "$INSTALL_DIR"
install -m 0755 -o root -g root "$SCRIPT_DIR/verdictum_gpu_collector.py" "$INSTALL_DIR/verdictum_gpu_collector.py"
chown prometheus:prometheus "$TEXTFILE_DIR"
chmod 0755 "$TEXTFILE_DIR"

install -m 0644 -o root -g root "$SCRIPT_DIR/verdictum-gpu-collector.service" /etc/systemd/system/verdictum-gpu-collector.service
install -m 0644 -o root -g root "$SCRIPT_DIR/verdictum-gpu-collector.timer" /etc/systemd/system/verdictum-gpu-collector.timer

# Update ExecStart textfile-dir if custom TEXTFILE_DIR was supplied
if [ "$TEXTFILE_DIR" != "/var/lib/prometheus/node-exporter" ]; then
  sed -i "s|--textfile-dir /var/lib/prometheus/node-exporter|--textfile-dir ${TEXTFILE_DIR}|g" /etc/systemd/system/verdictum-gpu-collector.service
  sed -i "s|ReadWritePaths=/var/lib/prometheus/node-exporter|ReadWritePaths=${TEXTFILE_DIR}|g" /etc/systemd/system/verdictum-gpu-collector.service
fi

mkdir -p /etc/systemd/system/verdictum-gpu-collector.service.d
if [ -n "$GPU_GROUPS" ]; then
  cat > /etc/systemd/system/verdictum-gpu-collector.service.d/10-gpu-groups.conf <<EOF
[Service]
SupplementaryGroups=${GPU_GROUPS}
EOF
else
  rm -f /etc/systemd/system/verdictum-gpu-collector.service.d/10-gpu-groups.conf
fi

systemctl daemon-reload
systemctl enable verdictum-gpu-collector.timer
systemctl start verdictum-gpu-collector.service
systemctl start verdictum-gpu-collector.timer

echo "[6/8] Configuring Node Exporter textfile & mandatory mTLS..."
mkdir -p /etc/prometheus "$PKI_DIR"
chmod 0755 /etc/prometheus
chown root:prometheus "$PKI_DIR"
chmod 0750 "$PKI_DIR"
chown root:prometheus "$PKI_DIR/server2.key"
chmod 0640 "$PKI_DIR/server2.key"
chown root:root "$PKI_DIR/server2.crt" "$PKI_DIR/ca.crt"
chmod 0644 "$PKI_DIR/server2.crt" "$PKI_DIR/ca.crt"

install -m 0640 -o root -g prometheus "$SCRIPT_DIR/node-exporter-web-config.yml" /etc/prometheus/node-exporter-web-config.yml

NEW_ARGS="$EXISTING_ARGS"
if [[ "$NEW_ARGS" != *"--collector.textfile.directory"* ]]; then
  NEW_ARGS="${NEW_ARGS} --collector.textfile.directory=${TEXTFILE_DIR}"
fi
if [[ "$NEW_ARGS" != *"--web.config.file="* ]]; then
  NEW_ARGS="${NEW_ARGS} --web.config.file=/etc/prometheus/node-exporter-web-config.yml"
fi
NEW_ARGS="$(echo "$NEW_ARGS" | xargs)"

cat > /etc/default/prometheus-node-exporter <<EOF
# Managed by Verdictum VIM 1.0a (tx=$TX_ID; existing arguments preserved)
ARGS="${NEW_ARGS}"
EOF

systemctl restart prometheus-node-exporter.service
systemctl is-active --quiet prometheus-node-exporter.service

echo "[7/8] Configuring Nginx mTLS proxy (:9101 -> 127.0.0.1:8000/metrics, preserving existing sites)..."
if ! command -v nginx >/dev/null 2>&1; then
  DEBIAN_FRONTEND=noninteractive apt-get update -y
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends nginx-light || \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends nginx
fi

install -m 0644 -o root -g root "$SCRIPT_DIR/nginx-vllm-metrics-mtls.conf" /etc/nginx/sites-available/verdictum-vllm-metrics.conf
ln -sf /etc/nginx/sites-available/verdictum-vllm-metrics.conf /etc/nginx/sites-enabled/verdictum-vllm-metrics.conf
# Never remove /etc/nginx/sites-enabled/default or unrelated sites
nginx -t
systemctl enable nginx
if systemctl is-active --quiet nginx; then
  systemctl reload nginx
else
  systemctl start nginx
fi
systemctl is-active --quiet nginx

echo "[8/8] Enforcing source-restricted UFW rules & verifying vLLM preservation..."
if command -v ufw >/dev/null 2>&1; then
  ufw allow from "$SERVER1_OUTBOUND_IP" to any port 9100 proto tcp comment "VIM 1.0 Server 1 Node Exporter mTLS"
  ufw allow from "$SERVER1_OUTBOUND_IP" to any port 9101 proto tcp comment "VIM 1.0 Server 1 vLLM Metrics mTLS"
fi

VLLM_PID_AFTER="$(systemctl show -p MainPID --value vllm-server.service)"
VLLM_START_AFTER="$(systemctl show -p ExecMainStartTimestamp --value vllm-server.service)"
if [ "$VLLM_PID_BEFORE" != "$VLLM_PID_AFTER" ] || [ "$VLLM_START_BEFORE" != "$VLLM_START_AFTER" ]; then
  echo "[ERROR] vllm-server.service identity changed ($VLLM_PID_BEFORE -> $VLLM_PID_AFTER)!" >&2
  exit 1
fi

printf '%s\n' "$TX_ID" > "$BACKUP_ROOT/latest_tx_id_server2"
chmod 600 "$BACKUP_ROOT/latest_tx_id_server2"

echo "  Verified vllm-server.service untouched (MainPID=$VLLM_PID_AFTER, Start=$VLLM_START_AFTER)."
echo "Server 2 VIM 1.0a setup complete (TX_ID=$TX_ID)."
