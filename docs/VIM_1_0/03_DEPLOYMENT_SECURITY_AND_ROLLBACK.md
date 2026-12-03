# VIM 1.0 — Deployment, Security Boundaries & Rollback Procedures

## 1. Security Boundaries

1. **Public Exposure Prevention:**
   - Server 1 Prometheus (`127.0.0.1:9090`) and Server 1 Node Exporter (`127.0.0.1:9100`) bind strictly to loopback.
   - Server 2 Node Exporter (`:9100`) and Nginx vLLM metrics proxy (`:9101`) require TLS 1.2/1.3 + mutual TLS client certificate verification (`RequireAndVerifyClientCert` / `ssl_verify_client on`) and are UFW-restricted strictly to Server 1 outbound IP `45.64.199.13`.
   - Port `9400` is unused and closed; `vllm-server.service` on `:8000` is never modified or restarted.
   - *Separate Limitation Note (`VAI-4`):* Existing inference traffic on `:8000/v1` remains outside VIM 1.0 scope and continues to use firewall-restricted HTTP until `VAI-4` is scheduled independently.
2. **Backend SSRF & RBAC Controls:**
   - `PrometheusClient` enforces `PROMETHEUS_ALLOWED_HOSTS` allowlisting, blocks `169.254.0.0/16` link-local metadata and embedded credentials, disables redirects, and exposes only server-side PromQL templates (no client PromQL input).
   - `/api/system/servers/live` and `/api/system/servers/history` require authenticated JWT/cookie (`get_current_user`); `/api/system/servers/sources` requires `Administrator` (`require_admin`); `<ServerInfrastructureMonitor />` is rendered only for Administrators on Agent Mission Control and Inference Control.
3. **Least-Privilege Systemd Hardening:**
   - `verdictum-gpu-collector.service` runs as non-root `prometheus` (`SupplementaryGroups=video render`, `NoNewPrivileges=true`, `ProtectSystem=strict`, `ProtectHome=true`, `PrivateTmp=true`, `CapabilityBoundingSet=`).
   - Private TLS keys (`*.key`) are restricted to `0600` / `0640` (`root:prometheus`).

## 2. Deployment Artifacts

- **Certificate Generation:** `deployment/monitoring/tls/generate_monitoring_certs.sh`
- **Server 2 (`verdict-llm`, `13.204.214.64`):**
  - `deployment/monitoring/server2/verdictum_gpu_collector.py`
  - `deployment/monitoring/server2/verdictum-gpu-collector.service`
  - `deployment/monitoring/server2/verdictum-gpu-collector.timer`
  - `deployment/monitoring/server2/node-exporter-web-config.yml`
  - `deployment/monitoring/server2/nginx-vllm-metrics-mtls.conf`
  - `deployment/monitoring/server2/setup_server2_monitoring.sh`
  - `deployment/monitoring/server2/verify_server2_monitoring.sh`
- **Server 1 (`SOC-AI-Agent`, `172.26.41.240`):**
  - `deployment/monitoring/server1/prometheus.yml`
  - `deployment/monitoring/server1/prometheus.service`
  - `deployment/monitoring/server1/setup_server1_monitoring.sh`
  - `deployment/monitoring/server1/verify_server1_monitoring.sh`
  - Backend `.env` additions: `PROMETHEUS_BASE_URL="http://127.0.0.1:9090"`

## 3. Rollback Procedures

- **Server 2 Rollback:** `sudo bash deployment/monitoring/server2/rollback_server2_monitoring.sh` stops/disables `verdictum-gpu-collector.{timer,service}`, removes `verdictum_gpu.prom` and Nginx `:9101` site, restores the timestamped backup of `/etc/default/prometheus-node-exporter`, and restarts ONLY `prometheus-node-exporter.service` (`vllm-server.service` untouched).
- **Server 1 Monitoring Rollback:** `sudo bash deployment/monitoring/server1/rollback_server1_monitoring.sh` stops/disables `verdictum-prometheus.service` while preserving TSDB history.
- **Application Rollback:** `bash /opt/wysesoc-ai/deployment/scripts/rollback_server1.sh` (using UPLA pre-deploy SHA backup).
