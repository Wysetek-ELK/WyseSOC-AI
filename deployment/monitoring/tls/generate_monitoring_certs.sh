#!/usr/bin/env bash
# ==============================================================================
# Verdictum AI VIM 1.0a — Hardened Mutual TLS PKI Generator & Validator
#
# Modes:
#   default        : Create CA (in --ca-dir) + Server 2 & Client leaf certs if
#                    none exist; if complete valid PKI exists, verify & preserve.
#                    Rejects partial/corrupt/mismatched/expired PKI (never silent).
#   --verify-only  : Validate existing PKI files, key/cert pairs, chain, expiry,
#                    EKUs, SANs, and permissions; exit non-zero on any defect.
#   --rotate-leaves: Re-issue server2 & prometheus-client certs using existing CA.
#   --force-new-ca : Explicitly replace an existing CA (requires explicit flag).
#   --csr-sign     : Sign a host-generated CSR (<csr> <out-crt> <server|client>).
# ==============================================================================
set -euo pipefail
export MSYS_NO_PATHCONV=1
export MSYS2_ARG_CONV_EXCL="*"

OUT_DIR="/etc/verdictum-monitoring/pki"
CA_DIR=""
SERVER2_IP="${SERVER2_IP:-13.204.214.64}"
SERVER2_DNS="${SERVER2_DNS:-verdictum-cortex-01}"
DAYS_CA="${DAYS_CA:-3650}"
DAYS_LEAF="${DAYS_LEAF:-825}"
MIN_VALID_SECONDS="${MIN_VALID_SECONDS:-86400}"
MODE="ensure"
CSR_PATH=""
CSR_OUT=""
CSR_ROLE=""

usage() {
  cat <<EOF
Usage: $0 [OPTIONS] [OUT_DIR]
Options:
  --out-dir <dir>        Output directory for public/leaf bundle (default: /etc/verdictum-monitoring/pki)
  --ca-dir <dir>         Protected CA directory holding ca.key (default: <OUT_DIR>/ca)
  --server2-ip <ip>      Server 2 IP SAN (default: 13.204.214.64)
  --server2-dns <dns>    Server 2 DNS SAN / CN (default: verdictum-cortex-01)
  --verify-only          Validate complete PKI state and exit non-zero on defect
  --rotate-leaves        Rotate leaf certs/keys signed by existing verified CA
  --force-new-ca         Explicitly overwrite existing CA (never done silently)
  --csr-sign <csr> <out> <server|client>  Sign a host-generated CSR with existing CA
  -h, --help             Show this help
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --out-dir) OUT_DIR="$2"; shift 2 ;;
    --ca-dir) CA_DIR="$2"; shift 2 ;;
    --server2-ip) SERVER2_IP="$2"; shift 2 ;;
    --server2-dns) SERVER2_DNS="$2"; shift 2 ;;
    --verify-only) MODE="verify"; shift ;;
    --rotate-leaves) MODE="rotate"; shift ;;
    --force-new-ca) MODE="force-ca"; shift ;;
    --csr-sign)
      MODE="csr-sign"
      CSR_PATH="${2:-}"
      CSR_OUT="${3:-}"
      CSR_ROLE="${4:-}"
      shift 4
      ;;
    -h|--help) usage; exit 0 ;;
    -*)
      echo "[ERROR] Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
    *)
      OUT_DIR="$1"
      shift
      ;;
  esac
done

if [ -z "$CA_DIR" ]; then
  if [ -f "$OUT_DIR/ca.key" ] && [ ! -f "$OUT_DIR/ca/ca.key" ]; then
    CA_DIR="$OUT_DIR"
  else
    CA_DIR="$OUT_DIR/ca"
  fi
fi

if ! command -v openssl >/dev/null 2>&1; then
  echo "[ERROR] openssl is required." >&2
  exit 1
fi

check_key_perms() {
  local key_path="$1"
  if [ "$(uname -s)" != "Linux" ]; then
    return 0
  fi
  local perms
  perms="$(stat -c '%a' "$key_path" 2>/dev/null || echo "")"
  if [ -z "$perms" ]; then
    return 0
  fi
  case "$perms" in
    600|400|640|440) return 0 ;;
    *)
      echo "[ERROR] Insecure permissions ($perms) on private key: $key_path (expected 600/640)." >&2
      return 1
      ;;
  esac
}

verify_key_matches_cert() {
  local key_path="$1"
  local cert_path="$2"
  local key_pub cert_pub
  key_pub="$(openssl pkey -in "$key_path" -pubout 2>/dev/null | sha256sum | awk '{print $1}')"
  cert_pub="$(openssl x509 -in "$cert_path" -pubkey -noout 2>/dev/null | sha256sum | awk '{print $1}')"
  if [ -z "$key_pub" ] || [ "$key_pub" != "$cert_pub" ]; then
    echo "[ERROR] Private key $key_path does NOT match certificate $cert_path." >&2
    return 1
  fi
}

validate_ca() {
  local ca_crt="$OUT_DIR/ca.crt"
  local ca_key="$CA_DIR/ca.key"
  [ -s "$ca_crt" ] || { echo "[ERROR] Missing CA certificate: $ca_crt" >&2; return 1; }
  [ -s "$ca_key" ] || { echo "[ERROR] Missing CA private key: $ca_key" >&2; return 1; }
  check_key_perms "$ca_key"
  verify_key_matches_cert "$ca_key" "$ca_crt"
  openssl x509 -in "$ca_crt" -checkend "$MIN_VALID_SECONDS" -noout >/dev/null 2>&1 || {
    echo "[ERROR] CA certificate $ca_crt is expired or expiring within ${MIN_VALID_SECONDS}s." >&2
    return 1
  }
  local ca_text
  ca_text="$(openssl x509 -in "$ca_crt" -noout -text)"
  if ! echo "$ca_text" | grep -q "CA:TRUE"; then
    echo "[ERROR] $ca_crt is missing Basic Constraints CA:TRUE." >&2
    return 1
  fi
}

validate_leaf() {
  local role="$1"
  local cert_path="$2"
  local key_path="$3"
  local ca_crt="$OUT_DIR/ca.crt"

  [ -s "$cert_path" ] || { echo "[ERROR] Missing $role certificate: $cert_path" >&2; return 1; }
  [ -s "$key_path" ] || { echo "[ERROR] Missing $role private key: $key_path" >&2; return 1; }
  check_key_perms "$key_path"
  verify_key_matches_cert "$key_path" "$cert_path"
  openssl verify -CAfile "$ca_crt" "$cert_path" >/dev/null 2>&1 || {
    echo "[ERROR] $role certificate $cert_path failed verification against CA $ca_crt." >&2
    return 1
  }
  openssl x509 -in "$cert_path" -checkend "$MIN_VALID_SECONDS" -noout >/dev/null 2>&1 || {
    echo "[ERROR] $role certificate $cert_path is expired or expiring within ${MIN_VALID_SECONDS}s." >&2
    return 1
  }
  local txt
  txt="$(openssl x509 -in "$cert_path" -noout -text)"
  if echo "$txt" | grep -q "CA:TRUE"; then
    echo "[ERROR] $role certificate $cert_path must have CA:FALSE." >&2
    return 1
  fi
  if [ "$role" = "server2" ]; then
    if ! echo "$txt" | grep -q "TLS Web Server Authentication"; then
      echo "[ERROR] $cert_path missing Extended Key Usage: serverAuth." >&2
      return 1
    fi
    if ! echo "$txt" | grep -q "DNS:${SERVER2_DNS}" || ! echo "$txt" | grep -q "IP Address:${SERVER2_IP}"; then
      echo "[ERROR] $cert_path SAN missing DNS:${SERVER2_DNS} or IP:${SERVER2_IP}." >&2
      return 1
    fi
  elif [ "$role" = "client" ]; then
    if ! echo "$txt" | grep -q "TLS Web Client Authentication"; then
      echo "[ERROR] $cert_path missing Extended Key Usage: clientAuth." >&2
      return 1
    fi
  fi
}

validate_pki_bundle() {
  validate_ca
  validate_leaf "server2" "$OUT_DIR/server2.crt" "$OUT_DIR/server2.key"
  validate_leaf "client" "$OUT_DIR/prometheus-client.crt" "$OUT_DIR/prometheus-client.key"
}

write_server_ext() {
  local ext_file="$1"
  cat > "$ext_file" <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:${SERVER2_DNS},DNS:verdict-llm,DNS:localhost,IP:${SERVER2_IP},IP:127.0.0.1
EOF
}

write_client_ext() {
  local ext_file="$1"
  cat > "$ext_file" <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=clientAuth
EOF
}

generate_ca() {
  local ca_ext
  mkdir -p "$CA_DIR" "$OUT_DIR"
  chmod 700 "$CA_DIR"
  chmod 750 "$OUT_DIR"
  ca_ext="$(mktemp "$CA_DIR/.ca-ext.XXXXXX")"
  cat > "$ca_ext" <<EOF
[req]
distinguished_name=dn
x509_extensions=v3_ca
prompt=no

[dn]
O=Verdictum AI
OU=VIM Monitoring
CN=Verdictum Monitoring Root CA

[v3_ca]
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid:always,issuer
basicConstraints=critical,CA:TRUE,pathlen:0
keyUsage=critical,keyCertSign,cRLSign
EOF
  openssl genrsa -out "$CA_DIR/ca.key" 4096
  chmod 600 "$CA_DIR/ca.key"
  openssl req -x509 -new -nodes -key "$CA_DIR/ca.key" -sha256 -days "$DAYS_CA" \
    -config "$ca_ext" -extensions v3_ca -out "$OUT_DIR/ca.crt"
  chmod 644 "$OUT_DIR/ca.crt"
  rm -f "$ca_ext"
}

generate_leaves() {
  local tmp_dir
  mkdir -p "$OUT_DIR"
  tmp_dir="$(mktemp -d "$OUT_DIR/.tmp-pki.XXXXXX")"
  write_server_ext "$tmp_dir/server2.ext"
  write_client_ext "$tmp_dir/client.ext"

  openssl genrsa -out "$OUT_DIR/server2.key" 2048
  chmod 600 "$OUT_DIR/server2.key"
  openssl req -new -key "$OUT_DIR/server2.key" \
    -subj "/O=Verdictum AI/OU=Verdictum Cortex/CN=${SERVER2_DNS}" \
    -out "$tmp_dir/server2.csr"
  openssl x509 -req -in "$tmp_dir/server2.csr" -CA "$OUT_DIR/ca.crt" -CAkey "$CA_DIR/ca.key" \
    -CAcreateserial -CAserial "$tmp_dir/ca.srl" -out "$OUT_DIR/server2.crt" \
    -days "$DAYS_LEAF" -sha256 -extfile "$tmp_dir/server2.ext"
  chmod 644 "$OUT_DIR/server2.crt"

  openssl genrsa -out "$OUT_DIR/prometheus-client.key" 2048
  chmod 600 "$OUT_DIR/prometheus-client.key"
  openssl req -new -key "$OUT_DIR/prometheus-client.key" \
    -subj "/O=Verdictum AI/OU=Verdictum Core/CN=verdictum-prometheus-client" \
    -out "$tmp_dir/prometheus-client.csr"
  openssl x509 -req -in "$tmp_dir/prometheus-client.csr" -CA "$OUT_DIR/ca.crt" -CAkey "$CA_DIR/ca.key" \
    -CAserial "$tmp_dir/ca.srl" -out "$OUT_DIR/prometheus-client.crt" \
    -days "$DAYS_LEAF" -sha256 -extfile "$tmp_dir/client.ext"
  chmod 644 "$OUT_DIR/prometheus-client.crt"

  rm -rf "$tmp_dir"
}

umask 077

case "$MODE" in
  verify)
    validate_pki_bundle
    echo "[OK] VIM mTLS PKI bundle verified cleanly in $OUT_DIR (CA key in $CA_DIR)."
    exit 0
    ;;
  csr-sign)
    [ -s "$CSR_PATH" ] || { echo "[ERROR] CSR not found: $CSR_PATH" >&2; exit 1; }
    [ -n "$CSR_OUT" ] || { echo "[ERROR] Output certificate path required." >&2; exit 1; }
    validate_ca
    tmp_dir="$(mktemp -d "$OUT_DIR/.tmp-csr.XXXXXX")"
    if [ "$CSR_ROLE" = "server" ]; then
      write_server_ext "$tmp_dir/ext.cnf"
    elif [ "$CSR_ROLE" = "client" ]; then
      write_client_ext "$tmp_dir/ext.cnf"
    else
      rm -rf "$tmp_dir"
      echo "[ERROR] CSR role must be 'server' or 'client'." >&2
      exit 2
    fi
    openssl x509 -req -in "$CSR_PATH" -CA "$OUT_DIR/ca.crt" -CAkey "$CA_DIR/ca.key" \
      -CAcreateserial -CAserial "$tmp_dir/ca.srl" -out "$CSR_OUT" \
      -days "$DAYS_LEAF" -sha256 -extfile "$tmp_dir/ext.cnf"
    chmod 644 "$CSR_OUT"
    rm -rf "$tmp_dir"
    echo "[OK] Signed $CSR_ROLE certificate at $CSR_OUT"
    exit 0
    ;;
  rotate)
    validate_ca
    generate_leaves
    validate_pki_bundle
    echo "[OK] Rotated Server 2 and Prometheus client leaf certificates using existing CA."
    exit 0
    ;;
  force-ca)
    generate_ca
    generate_leaves
    validate_pki_bundle
    echo "[OK] Generated fresh CA and leaf PKI bundle in $OUT_DIR (CA key isolated in $CA_DIR)."
    exit 0
    ;;
  ensure)
    any_present=0
    for f in "$OUT_DIR/ca.crt" "$CA_DIR/ca.key" "$OUT_DIR/server2.crt" "$OUT_DIR/server2.key" "$OUT_DIR/prometheus-client.crt" "$OUT_DIR/prometheus-client.key"; do
      if [ -e "$f" ]; then
        any_present=1
        break
      fi
    done

    if [ "$any_present" -eq 1 ]; then
      # Validate completely; reject partial or inconsistent PKI rather than silently regenerating CA
      validate_pki_bundle
      echo "[INFO] Verified existing VIM mTLS PKI bundle in $OUT_DIR; preserving existing CA and certificates."
      exit 0
    fi

    generate_ca
    generate_leaves
    validate_pki_bundle
    echo "[OK] Generated VIM mTLS PKI bundle in $OUT_DIR (CA key isolated in $CA_DIR)."
    echo "     CA Admin ONLY : $CA_DIR/ca.key (NEVER copy to Server 2 or runtime /etc/prometheus/pki)"
    echo "     Server 1 files: ca.crt, prometheus-client.crt, prometheus-client.key"
    echo "     Server 2 files: ca.crt, server2.crt, server2.key"
    ;;
esac
