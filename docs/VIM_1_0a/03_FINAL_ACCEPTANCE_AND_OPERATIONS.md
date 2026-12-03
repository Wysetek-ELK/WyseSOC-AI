# VIM 1.0a — Acceptance Reconciliation & Operations Reference

## 1. Reopened 26-Gate Summary

- **Current Outcome:** `VIM_1_0a_BLOCKED` (Pending administrator OS-level execution on Server 1 and Server 2)
- **Gate Counts:** **14 PASS** | **0 FAIL** | **12 BLOCKED**

Previously blocked gates (`VIM-G03`, `VIM-G04`, `VIM-G05`, `VIM-G06`, `VIM-G07`, `VIM-G10`, `VIM-G11`, `VIM-G12`, `VIM-G13`, `VIM-G15`, `VIM-G21`, `VIM-G25`) remain `BLOCKED` strictly because Server 2 SSH/OS execution and Server 1 root monitoring installation require administrator execution outside the UPLA agent sandbox. No unexecuted deployment is claimed complete.

## 2. Operations Reference

- **Final Services & Ports:**
  - Server 1 (`verdictum-app-01`): `prometheus-node-exporter.service` (`127.0.0.1:9100`), `verdictum-prometheus.service` (`127.0.0.1:9090`, 30d / disk-bounded `10GB`, `--web.enable-lifecycle` disabled).
  - Server 2 (`verdictum-cortex-01`): `verdictum-gpu-collector.{service,timer}` (`5s` non-root `prometheus`), `prometheus-node-exporter.service` (`:9100`, mTLS `RequireAndVerifyClientCert`, textfile `/var/lib/prometheus/node-exporter`), `nginx` (`:9101`, mTLS `ssl_verify_client on`, `GET`/`HEAD /metrics` & `/health` only), `vllm-server.service` (`:8000`, untouched).
- **Certificate Renewal (Non-Destructive CA Preservation):**
  ```bash
  sudo bash /opt/wysesoc-ai/deployment/monitoring/tls/generate_monitoring_certs.sh \
    --rotate-leaves --out-dir /etc/verdictum-monitoring/pki --ca-dir /root/.verdictum-ca
  ```
  Then redistribute `server2.{crt,key}` to Server 2 and `prometheus-client.{crt,key}` to Server 1 and reload `nginx`, `prometheus-node-exporter`, and `verdictum-prometheus`.
- **Failure Handling & Storage Bounds:**
  - Collector failure sets `verdictum_gpu_collection_success 0`, preserves `verdictum_gpu_last_success_timestamp_seconds`, omits stale GPU metrics, and flips UI status to `PARTIAL`/`DEGRADED` without affecting `vllm-server.service`.
  - Prometheus `10GB` TSDB cap protects root disk headroom and may cap retention below 30 days under sustained high-cardinality growth.
- **Rollback:** Execute `rollback_server1_monitoring.sh` / `rollback_server2_monitoring.sh` (verifies transaction manifest SHA-256 checksums, preserves TSDB data, never restarts `vllm-server.service`).
