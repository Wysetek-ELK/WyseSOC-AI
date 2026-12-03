# VIM 1.0a — Deployment Hardening & UPLA Authorization Reconciliation

## 1. Identified VIM 1.0 Deployment Defects Corrected (B1–B10 & Phase J)

| ID | Defect Corrected | Implementation |
|---|---|---|
| **B1** | Missing PKI allowed Server 2 plain-HTTP fallback | `setup_server2_monitoring.sh` & `setup_server1_monitoring.sh` run fail-closed `openssl` PKI preflight (`ca.crt`, leaf cert/key pubkey match, CA chain verify, expiry >= 24h, `serverAuth`/`clientAuth` EKU, SAN `DNS:verdictum-cortex-01`) before mutating any service. |
| **B2** | Server 2 verify script expected Prometheus client key locally | `verify_server2_monitoring.sh` rejects `ca.key`/`prometheus-client.{crt,key}` on Server 2, removes HTTP fallback, and tests local collector/services/sockets/negative HTTP+TLS; authenticated mTLS verification runs from Server 1 in `verify_server1_monitoring.sh`. |
| **B3** | Server 1/2 setup could overwrite or duplicate Node Exporter `ARGS` | `setup_server1_monitoring.sh` & `setup_server2_monitoring.sh` preserve existing `/etc/default/prometheus-node-exporter` flags, inspect systemd drop-ins, detect `--collector.textfile.directory` conflicts, and avoid duplicate flags. |
| **B4** | Server 2 setup removed `/etc/nginx/sites-enabled/default` | `setup_server2_monitoring.sh` preserves all unrelated Nginx sites, verifies `:9101` is unallocated, removes HTTP/2 listen deprecation warning in `nginx-vllm-metrics-mtls.conf`, validates `nginx -t`, and prefers `systemctl reload nginx`. |
| **B5** | Incomplete rollback without transaction manifests | Both setup scripts record `/var/backups/verdictum-monitoring/tx-<TX_ID>/manifest.env` with SHA-256 checksums; `rollback_server1_monitoring.sh` & `rollback_server2_monitoring.sh` verify checksums, restore prior configs/service states, preserve TSDB data, and leave `vllm-server.service` untouched. |
| **B6** | Cert generator only checked file presence | `generate_monitoring_certs.sh` validates full bundle integrity, isolates `ca.key` in `--ca-dir`, supports `--verify-only`, `--rotate-leaves`, `--csr-sign`, explicit `--force-new-ca`, and X.509 v3 `CA:TRUE,pathlen:0` constraints. |
| **B7** | Hardcoded `SupplementaryGroups=video render` & directory perms | `setup_server2_monitoring.sh` detects existing `video`/`render` groups into `10-gpu-groups.conf`; runtime PKI directories exclude `ca.key` and avoid blind recursive ownership mutations. |
| **B8** | Unconditional binary overwrite / package updates | `setup_server1_monitoring.sh` reuses compatible existing binaries, installs only missing packages with `--no-install-recommends`, and verifies SHA-256 checksums (`sha256sum -c`). |
| **B9** | `\|\| true` masked verification failures | Removed `\|\| true` from critical checks in `verify_server1_monitoring.sh`; verifies loopback-only `:9090`/`:9100`, mTLS positive/negative tests, all 5 Prometheus `up` targets, and live GPU PromQL samples. |
| **G** | Unnecessary `--web.enable-lifecycle` in Prometheus | Removed `--web.enable-lifecycle` from `prometheus.service`; retention size dynamically bounded against disk headroom (`10GB` when >= 25 GiB free). |
| **J** | Overall `OPTIMAL` badge shown while GPU/host telemetry unavailable | Added `compute_overall_infrastructure_status()` (`OPTIMAL`, `PARTIAL`, `DEGRADED`, `OFFLINE`) and `prometheus_reachable` in `system_monitor_service.py`, `api.ts`, and `ServerInfrastructureMonitor.tsx`. |

---

## 2. Phase A — UPLA Dual-Server Authorization Assessment

- **Server 1 (`server-1`, `172.26.41.240`, `/opt/wysesoc-ai`):** Registered in `.upla/config.json` with authorized SSH key (`C:\Users\amits\.ssh\upla_server1_ed25519`). UPLA Gate 2 deploys application code + `deployment/monitoring/` scripts into `/opt/wysesoc-ai/`, but `server-1` `restartCommands` do not execute OS-level Prometheus/Node Exporter/PKI setup or edit `/opt/wysesoc-ai/backend/.env`.
- **Server 2 (`verdictum-cortex-01` / `verdict-llm`, `13.204.214.64`):**
  1. Not registered in protected `.upla/config.json` (`protectedFiles` blocks unapproved modification).
  2. No Server 2 SSH key exists on the control workstation (`C:\Users\amits\.ssh\` holds only `upla_server1_ed25519`), and UPLA PreToolUse hook blocks direct agent SSH/SCP.
  3. Server 2 hosts `/opt/llm-server` (no Git clone of `WyseSOC-AI`, which `upla.ps1 remote-deploy` requires).
- **Decision:** Per Section 5 Deployment Authorization Fallback, do **not** bypass protected UPLA config or fabricate remote execution. Provide exact, ordered administrator commands below and resume acceptance validation once execution evidence is returned.

---

## 3. Ordered Administrator Execution Runbook (Server 1 & Server 2)

> **Safety Notice:** Observed Server 1 `/api/health` showed `active_concurrent_slots=4/4` on `Qwen/Qwen3-14B-AWQ`. Wait until active AIS 4.1 inference jobs finish before restarting `ai-verdict-backend.service` on Server 1. **NEVER** stop or restart `vllm-server.service` on Server 2.

### Step 1 — Server 1 (`SOC-AI-Agent`, `172.26.41.240`): Record Baseline & Generate PKI

```bash
# On Server 1 (root):
cd /opt/wysesoc-ai
git status -sb && git rev-parse HEAD
cat /etc/os-release && df -h /
curl -fsS http://127.0.0.1:8000/api/health | python3 -m json.tool
curl -fsS http://127.0.0.1:8000/metrics | head -n 15

# Generate monitoring CA (ca.key isolated in /root/.verdictum-ca) + leaf certs:
sudo bash /opt/wysesoc-ai/deployment/monitoring/tls/generate_monitoring_certs.sh \
  --out-dir /etc/verdictum-monitoring/pki \
  --ca-dir /root/.verdictum-ca \
  --server2-ip 13.204.214.64 \
  --server2-dns verdictum-cortex-01

# Install ONLY ca.crt + prometheus-client.{crt,key} into Server 1 runtime PKI:
sudo install -d -m 0750 -o root -g prometheus /etc/prometheus /etc/prometheus/pki
sudo install -m 0644 -o root -g prometheus /etc/verdictum-monitoring/pki/ca.crt /etc/prometheus/pki/ca.crt
sudo install -m 0644 -o root -g prometheus /etc/verdictum-monitoring/pki/prometheus-client.crt /etc/prometheus/pki/prometheus-client.crt
sudo install -m 0640 -o root -g prometheus /etc/verdictum-monitoring/pki/prometheus-client.key /etc/prometheus/pki/prometheus-client.key
```

### Step 2 — Secure File Transfer to Server 2 (`verdict-llm`, `13.204.214.64`)

Transfer **only** the `server2/` directory and **only** `ca.crt`, `server2.crt`, `server2.key` (NEVER `ca.key` or `prometheus-client.key`) using verified SSH host-key checking (`StrictHostKeyChecking=yes`):

```bash
# From an authorized operator host with SSH key access to Server 2:
scp -o StrictHostKeyChecking=yes -r /opt/wysesoc-ai/deployment/monitoring/server2 <admin>@13.204.214.64:/tmp/vim_server2
scp -o StrictHostKeyChecking=yes \
  /etc/verdictum-monitoring/pki/ca.crt \
  /etc/verdictum-monitoring/pki/server2.crt \
  /etc/verdictum-monitoring/pki/server2.key \
  <admin>@13.204.214.64:/tmp/vim_s2_pki/
```

### Step 3 — Server 2 (`verdict-llm`, `13.204.214.64`): Baseline, Install, UFW & Verify

```bash
# On Server 2 (root / sudo):
# 3a. Record immutable vLLM baseline (MUST stay unchanged throughout)
systemctl is-active vllm-server.service
systemctl show vllm-server.service -p MainPID -p ExecMainStartTimestamp
nvidia-smi --query-gpu=name,uuid,driver_version,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw --format=csv
sudo ufw status numbered

# 3b. Install Server 2 PKI (excluding ca.key and prometheus-client.key)
sudo install -d -m 0750 -o root -g prometheus /etc/prometheus/pki
sudo install -m 0644 -o root -g root /tmp/vim_s2_pki/ca.crt /etc/prometheus/pki/ca.crt
sudo install -m 0644 -o root -g root /tmp/vim_s2_pki/server2.crt /etc/prometheus/pki/server2.crt
sudo install -m 0640 -o root -g prometheus /tmp/vim_s2_pki/server2.key /etc/prometheus/pki/server2.key
rm -rf /tmp/vim_s2_pki

# 3c. Preflight dry-run, then live setup
sudo bash /tmp/vim_server2/setup_server2_monitoring.sh --dry-run
sudo bash /tmp/vim_server2/setup_server2_monitoring.sh --server1-ip 45.64.199.13

# 3d. Verify local collector, mTLS config, negative checks, and untouched vLLM PID
sudo bash /tmp/vim_server2/verify_server2_monitoring.sh
```

**Expected Server 2 result:** `Server 2 verification PASSED.` with `verdictum_gpu_collection_success 1`, matching Tesla T4 UUID `GPU-20a1f202-18bc-090c-db6a-1c13a9bbc7e7` & `16106127360` bytes (`15360 MiB`), and identical `vllm-server.service` `MainPID`.

**AWS EC2 Security Group Action (Administrator):** Add inbound rule on Server 2 EC2 Security Group:
- Type: `Custom TCP` | Port: `9101` | Source: `45.64.199.13/32` | Description: `Verdictum Secure vLLM Monitoring`

### Step 4 — Server 1 (`SOC-AI-Agent`, `172.26.41.240`): Install Prometheus, Verify mTLS & Activate Backend

```bash
# On Server 1 (root / sudo):
sudo bash /opt/wysesoc-ai/deployment/monitoring/server1/setup_server1_monitoring.sh --dry-run
sudo bash /opt/wysesoc-ai/deployment/monitoring/server1/setup_server1_monitoring.sh
sudo bash /opt/wysesoc-ai/deployment/monitoring/server1/verify_server1_monitoring.sh

# Configure PROMETHEUS_BASE_URL safely in /opt/wysesoc-ai/backend/.env (only after active AIS jobs finish):
grep -q '^PROMETHEUS_BASE_URL=' /opt/wysesoc-ai/backend/.env || \
  printf '\nPROMETHEUS_BASE_URL="http://127.0.0.1:9090"\n' | sudo tee -a /opt/wysesoc-ai/backend/.env >/dev/null
sudo systemctl restart ai-verdict-backend.service
curl -fsS http://127.0.0.1:8000/api/health | python3 -m json.tool
```

**Expected Server 1 result:** `Server 1 monitoring & mTLS verification PASSED.` with all 5 Prometheus targets (`prometheus`, `verdictum_app_node`, `verdictum_app_backend`, `verdictum_cortex_node`, `verdictum_cortex_vllm`) `up` and live GPU metrics returned by `/api/v1/query`.

### Step 5 — Transaction-Verified Rollback Commands (If Needed)

```bash
# Server 2 rollback (preserves vllm-server.service untouched):
sudo bash /tmp/vim_server2/rollback_server2_monitoring.sh

# Server 1 rollback (preserves /var/lib/prometheus/data TSDB history):
sudo bash /opt/wysesoc-ai/deployment/monitoring/server1/rollback_server1_monitoring.sh
```
