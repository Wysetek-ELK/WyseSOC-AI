import asyncio
import json
import time

import pytest
import respx
from httpx import AsyncClient

from app.config import settings
from app.services.prometheus_client import (
    PrometheusClient,
    compute_bounded_step,
    validate_prometheus_url,
)
from app.services.system_monitor_service import (
    SystemMonitorService,
    assess_freshness,
    compute_overall_infrastructure_status,
)


def test_ssrf_allowlist_validation():
    assert validate_prometheus_url("http://127.0.0.1:9090/") == "http://127.0.0.1:9090"
    assert validate_prometheus_url("http://localhost:9090") == "http://localhost:9090"

    for bad_url in (
        "http://169.254.169.254/latest/meta-data",
        "http://13.204.214.64:9090",
        "ftp://127.0.0.1:9090",
        "http://user:pass@127.0.0.1:9090",
        "https://evil.example.com:9090",
    ):
        with pytest.raises(ValueError):
            validate_prometheus_url(bad_url, allowed_hosts_csv="127.0.0.1,localhost")


def test_bounded_step_and_freshness_classification():
    # 7d = 604800s with max 1024 points -> 600s fits cleanly; 1s gets bumped to >= 591s
    assert compute_bounded_step(604800, 600) == 600
    assert compute_bounded_step(604800, 1) >= 591

    now = 1700000100.0
    assert assess_freshness(exporter_up=False, last_success_ts=now, stale_threshold_seconds=15, now_ts=now)[0] == "OFFLINE"
    assert assess_freshness(exporter_up=True, last_success_ts=now - 5, stale_threshold_seconds=15, now_ts=now, collection_success=True)[0] == "LIVE"
    assert assess_freshness(exporter_up=True, last_success_ts=now - 25, stale_threshold_seconds=15, now_ts=now, collection_success=True)[0] == "STALE"
    assert assess_freshness(exporter_up=True, last_success_ts=now - 5, stale_threshold_seconds=15, now_ts=now, collection_success=False) == (
        "ERROR",
        "STALE",
        "Collector failed (last success 5s ago)",
    )
    assert assess_freshness(exporter_up=True, last_success_ts=0.0, stale_threshold_seconds=15, now_ts=now)[0] == "UNAVAILABLE"


def _prom_vector(value: float, ts: float, metric=None):
    return {
        "status": "success",
        "data": {
            "resultType": "vector",
            "result": [{"metric": metric or {}, "value": [ts, str(value)]}],
        },
    }


@pytest.mark.asyncio
@respx.mock
async def test_live_metrics_with_prometheus_gpu_and_stale_detection(monkeypatch):
    SystemMonitorService.clear_caches()
    await PrometheusClient.close_shared_client()

    now_ts = time.time()
    monkeypatch.setattr(settings, "PROMETHEUS_BASE_URL", "http://127.0.0.1:9090")
    monkeypatch.setattr(settings, "PROMETHEUS_ALLOWED_HOSTS", "127.0.0.1,localhost")
    monkeypatch.setattr(settings, "LOCAL_LLM_BASE_URL", "http://198.51.100.10:8000/v1")
    monkeypatch.setattr(settings, "LOCAL_LLM_PROVENANCE", "LIVE_PROVIDER")
    monkeypatch.setattr(settings, "TEST_ENVIRONMENT_ID", "")
    monkeypatch.setattr(settings, "MONITORING_GPU_STALE_SECONDS", 15)

    respx.get("http://198.51.100.10:8000/v1/models").respond(
        200, json={"object": "list", "data": [{"id": "Qwen/Qwen3-14B-AWQ"}]}
    )
    respx.get("http://198.51.100.10:8000/metrics").respond(
        200,
        text="vllm:kv_cache_usage_perc 0.425\nvllm:num_requests_running 2\nvllm:num_requests_waiting 1\n",
    )

    def _prom_handler(request):
        q = request.url.params.get("query", "")
        if "verdictum_gpu_info" in q:
            return respx.MockResponse(200, json=_prom_vector(1, now_ts, {
                "gpu_index": "0",
                "gpu_uuid": "GPU-20a1f202-18bc-090c-db6a-1c13a9bbc7e7",
                "gpu_name": "Tesla T4",
                "driver_version": "580.178.04",
            }))
        if "verdictum_gpu_utilization_ratio" in q:
            return respx.MockResponse(200, json=_prom_vector(0.88, now_ts))
        if "verdictum_gpu_memory_used_bytes" in q:
            return respx.MockResponse(200, json=_prom_vector(13633 * 1048576, now_ts))
        if "verdictum_gpu_memory_total_bytes" in q:
            return respx.MockResponse(200, json=_prom_vector(15360 * 1048576, now_ts))
        if "verdictum_gpu_memory_free_bytes" in q:
            return respx.MockResponse(200, json=_prom_vector(1727 * 1048576, now_ts))
        if "verdictum_gpu_temperature_celsius" in q:
            return respx.MockResponse(200, json=_prom_vector(52.0, now_ts))
        if "verdictum_gpu_power_watts" in q:
            return respx.MockResponse(200, json=_prom_vector(69.5, now_ts))
        if "verdictum_gpu_power_limit_watts" in q:
            return respx.MockResponse(200, json=_prom_vector(70.0, now_ts))
        if "verdictum_gpu_collection_success" in q:
            return respx.MockResponse(200, json=_prom_vector(1.0, now_ts))
        if "verdictum_gpu_last_success_timestamp_seconds" in q:
            return respx.MockResponse(200, json=_prom_vector(now_ts - 2.0, now_ts))
        if "node_cpu_seconds_total" in q and "count(" not in q:
            return respx.MockResponse(200, json=_prom_vector(34.5, now_ts))
        if "count(count by" in q:
            return respx.MockResponse(200, json=_prom_vector(8.0, now_ts))
        if "node_memory_MemTotal_bytes" in q:
            return respx.MockResponse(200, json=_prom_vector(30 * (1024 ** 3), now_ts))
        if "node_memory_MemAvailable_bytes" in q:
            return respx.MockResponse(200, json=_prom_vector(21 * (1024 ** 3), now_ts))
        if "node_filesystem_size_bytes" in q:
            return respx.MockResponse(200, json=_prom_vector(200 * (1024 ** 3), now_ts))
        if "node_filesystem_avail_bytes" in q:
            return respx.MockResponse(200, json=_prom_vector(160 * (1024 ** 3), now_ts))
        if "node_network_receive_bytes_total" in q:
            return respx.MockResponse(200, json=_prom_vector(102400.0, now_ts))
        if "node_network_transmit_bytes_total" in q:
            return respx.MockResponse(200, json=_prom_vector(51200.0, now_ts))
        if "node_boot_time_seconds" in q:
            return respx.MockResponse(200, json=_prom_vector(86400.0, now_ts))
        if q.startswith("up{"):
            return respx.MockResponse(200, json=_prom_vector(1.0, now_ts))
        return respx.MockResponse(200, json={"status": "success", "data": {"resultType": "vector", "result": []}})

    prom_route = respx.get("http://127.0.0.1:9090/api/v1/query").mock(side_effect=_prom_handler)

    svc = SystemMonitorService(db=None)
    live = await svc.get_live_metrics(bypass_cache=True)

    s1 = live["server_1"]
    assert s1["status"] == "ONLINE"
    assert s1["cpu_percent"] == 34.5
    assert s1["memory_percent"] == 30.0
    assert s1["details"]["net_rx_bps"] == 102400.0

    s2 = live["server_2"]
    assert s2["status"] == "ONLINE"
    assert s2["gpu_percent"] == 88.0
    assert s2["gpu_memory_total_gb"] == 15.0  # 15360 MiB == 15.0 GiB
    assert s2["gpu_memory_used_gb"] == pytest.approx(13.31, abs=0.02)
    assert s2["gpu_temp_c"] == 52.0
    assert s2["details"]["gpu_power_watts"] == 69.5
    assert s2["details"]["gpu_uuid"] == "GPU-20a1f202-18bc-090c-db6a-1c13a9bbc7e7"
    assert s2["details"]["gpu_freshness_status"] == "LIVE"
    assert s2["details"]["gpu_telemetry_verified"] is True
    assert s2["details"]["kv_cache_usage_percent"] == 42.5
    assert s2["active_requests"] == 2
    assert s2["details"]["waiting_requests"] == 1

    # Now simulate stale GPU textfile (last_success 60s ago even though Prometheus scrape is fresh)
    def _stale_gpu_handler(request):
        q = request.url.params.get("query", "")
        if "verdictum_gpu_last_success_timestamp_seconds" in q:
            return respx.MockResponse(200, json=_prom_vector(now_ts - 60.0, now_ts))
        return _prom_handler(request)

    prom_route.mock(side_effect=_stale_gpu_handler)
    stale_live = await svc.get_live_metrics(bypass_cache=True)
    assert stale_live["server_2"]["details"]["gpu_freshness_status"] == "STALE"
    assert stale_live["server_2"]["details"]["gpu_telemetry_verified"] is False
    # Server 2 inference & host monitoring remain ONLINE
    assert stale_live["server_2"]["status"] == "ONLINE"
    assert stale_live["server_2"]["cpu_percent"] == 34.5


@pytest.mark.asyncio
@respx.mock
async def test_partial_exporter_outage_and_prometheus_history_gaps(monkeypatch):
    SystemMonitorService.clear_caches()
    await PrometheusClient.close_shared_client()

    now_ts = time.time()
    monkeypatch.setattr(settings, "PROMETHEUS_BASE_URL", "http://127.0.0.1:9090")
    monkeypatch.setattr(settings, "PROMETHEUS_ALLOWED_HOSTS", "127.0.0.1,localhost")
    monkeypatch.setattr(settings, "LOCAL_LLM_BASE_URL", "http://198.51.100.10:8000/v1")
    monkeypatch.setattr(settings, "LOCAL_LLM_PROVENANCE", "LIVE_PROVIDER")
    monkeypatch.setattr(settings, "TEST_ENVIRONMENT_ID", "")

    # vLLM is ONLINE, but Prometheus is returning 503
    respx.get("http://198.51.100.10:8000/v1/models").respond(
        200, json={"object": "list", "data": [{"id": "Qwen/Qwen3-14B-AWQ"}]}
    )
    respx.get("http://198.51.100.10:8000/metrics").respond(
        200, text="vllm:kv_cache_usage_perc 0.15\nvllm:num_requests_running 0\n"
    )
    respx.get("http://127.0.0.1:9090/api/v1/query").respond(503)

    svc = SystemMonitorService(db=None)
    live = await svc.get_live_metrics(bypass_cache=True)
    assert live["server_1"]["status"] == "ONLINE"  # psutil fallback works
    assert live["server_2"]["status"] == "ONLINE"  # vLLM is healthy
    assert live["server_2"]["gpu_percent"] is None  # never 0 fallback
    assert live["server_2"]["details"]["kv_cache_usage_percent"] == 15.0

    # History query_range with a gap in GPU series
    t1 = int(now_ts) - 120
    t2 = int(now_ts) - 60
    t3 = int(now_ts)

    def _range_handler(request):
        q = request.url.params.get("query", "")
        if "verdictum_gpu_utilization_ratio" in q:
            # Missing t2 gap must remain None (not zero-filled!)
            vals = [[t1, "55.0"], [t3, "75.0"]]
        elif "node_cpu_seconds_total" in q:
            vals = [[t1, "10.0"], [t2, "20.0"], [t3, "30.0"]]
        else:
            vals = []
        return respx.MockResponse(
            200,
            json={
                "status": "success",
                "data": {"resultType": "matrix", "result": [{"metric": {}, "values": vals}]} if vals else {"resultType": "matrix", "result": []},
            },
        )

    respx.get("http://127.0.0.1:9090/api/v1/query_range").mock(side_effect=_range_handler)
    hist = await svc.get_historical_metrics(window="1h", metric="compute")
    assert hist["prometheus_available"] is True
    assert len(hist["server_2_series"]) == 3
    assert hist["server_2_series"][0]["gpu_percent"] == 55.0
    assert hist["server_2_series"][1]["gpu_percent"] is None
    assert hist["server_2_series"][2]["gpu_percent"] == 75.0
    assert hist["stats"]["server_2"]["gpu"]["avg"] == 65.0
    assert hist["stats"]["server_2"]["gpu"]["max"] == 75.0
    assert hist["stats"]["server_2"]["gpu_temp"]["avg"] is None


@pytest.mark.asyncio
@respx.mock
async def test_coalescing_concurrent_requests_and_api_rbac_validation(
    client: AsyncClient, admin_token: str, analyst_token: str, monkeypatch
):
    SystemMonitorService.clear_caches()
    await PrometheusClient.close_shared_client()

    # 1. Auth & RBAC enforcement
    unauth = await client.get("/api/system/servers/live")
    assert unauth.status_code == 401

    analyst_sources = await client.get(
        "/api/system/servers/sources",
        headers={"Authorization": f"Bearer {analyst_token}"},
    )
    assert analyst_sources.status_code == 403

    admin_sources = await client.get(
        "/api/system/servers/sources",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert admin_sources.status_code == 200

    # 2. Query param validation
    bad_win = await client.get(
        "/api/system/servers/history?window=30d",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert bad_win.status_code == 422

    bad_metric = await client.get(
        "/api/system/servers/history?window=1h&metric=sum(up)",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert bad_metric.status_code == 422

    # 3. Request coalescing across concurrent callers
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "PROMETHEUS_BASE_URL", "")
    monkeypatch.setattr(settings, "LOCAL_LLM_BASE_URL", "http://198.51.100.11:8000/v1")
    models_route = respx.get("http://198.51.100.11:8000/v1/models").respond(
        200, json={"object": "list", "data": [{"id": "Qwen/Qwen3-14B-AWQ"}]}
    )
    respx.get("http://198.51.100.11:8000/metrics").respond(200, text="vllm:num_requests_running 0\n")

    svc = SystemMonitorService(db=None)
    results = await asyncio.gather(*[svc.get_live_metrics() for _ in range(8)])
    assert len(results) == 8
    assert models_route.call_count == 1


def test_overall_infrastructure_status_aggregation_semantics():
    healthy_app = {"database": {"status": "healthy", "connected": True}, "cache": {"status": "healthy"}}
    base_s1_live = {
        "status": "ONLINE",
        "details": {
            "telemetry_source": "prometheus_node_exporter",
            "freshness_status": "LIVE",
            "application_health": healthy_app,
        },
    }
    base_s2_live = {
        "status": "ONLINE",
        "gpu_percent": 98.5,
        "gpu_memory_percent": 92.0,
        "details": {
            "host_telemetry_available": True,
            "host_freshness_status": "LIVE",
            "gpu_freshness_status": "LIVE",
            "gpu_telemetry_verified": True,
            "metrics_available": True,
        },
    }

    # 1. OPTIMAL even under legitimate high GPU load & high vLLM VRAM allocation
    status, _ = compute_overall_infrastructure_status(base_s1_live, base_s2_live, prom_configured=True)
    assert status == "OPTIMAL"

    # 2. PARTIAL when Prometheus is unconfigured or Server 2 GPU telemetry is unavailable/stale
    status_no_prom, reason_no_prom = compute_overall_infrastructure_status(
        base_s1_live, base_s2_live, prom_configured=False
    )
    assert status_no_prom == "PARTIAL"
    assert "Prometheus" in reason_no_prom

    s2_stale = {
        **base_s2_live,
        "details": {**base_s2_live["details"], "gpu_freshness_status": "STALE", "gpu_telemetry_verified": False},
    }
    status_stale, _ = compute_overall_infrastructure_status(base_s1_live, s2_stale, prom_configured=True)
    assert status_stale == "PARTIAL"

    # 3. DEGRADED on collector ERROR or unhealthy Redis/DB
    s2_err = {
        **base_s2_live,
        "details": {**base_s2_live["details"], "gpu_freshness_status": "ERROR", "gpu_telemetry_verified": False},
    }
    status_deg, _ = compute_overall_infrastructure_status(base_s1_live, s2_err, prom_configured=True)
    assert status_deg == "DEGRADED"

    s1_bad_cache = {
        "status": "ONLINE",
        "details": {
            **base_s1_live["details"],
            "application_health": {"database": {"status": "healthy", "connected": True}, "cache": {"status": "unreachable"}},
        },
    }
    assert compute_overall_infrastructure_status(s1_bad_cache, base_s2_live, prom_configured=True)[0] == "DEGRADED"

    # 4. OFFLINE when Server 2 or DB is offline/disconnected
    assert compute_overall_infrastructure_status(base_s1_live, {**base_s2_live, "status": "OFFLINE"}, prom_configured=True)[0] == "OFFLINE"
    s1_db_down = {
        "status": "ONLINE",
        "details": {
            **base_s1_live["details"],
            "application_health": {"database": {"status": "unhealthy", "connected": False}, "cache": {"status": "healthy"}},
        },
    }
    assert compute_overall_infrastructure_status(s1_db_down, base_s2_live, prom_configured=True)[0] == "OFFLINE"


@pytest.mark.asyncio
@respx.mock
async def test_live_metrics_reports_partial_and_unreachable_prometheus_honestly(monkeypatch):
    SystemMonitorService.clear_caches()
    await PrometheusClient.close_shared_client()

    monkeypatch.setattr(settings, "PROMETHEUS_BASE_URL", "http://127.0.0.1:9090")
    monkeypatch.setattr(settings, "PROMETHEUS_ALLOWED_HOSTS", "127.0.0.1,localhost")
    monkeypatch.setattr(settings, "LOCAL_LLM_BASE_URL", "http://198.51.100.10:8000/v1")
    monkeypatch.setattr(settings, "LOCAL_LLM_PROVENANCE", "LIVE_PROVIDER")
    monkeypatch.setattr(settings, "TEST_ENVIRONMENT_ID", "")

    respx.get("http://198.51.100.10:8000/v1/models").respond(
        200, json={"object": "list", "data": [{"id": "Qwen/Qwen3-14B-AWQ"}]}
    )
    respx.get("http://198.51.100.10:8000/metrics").respond(
        200, text="vllm:kv_cache_usage_perc 0.25\nvllm:num_requests_running 0\n"
    )
    respx.get("http://127.0.0.1:9090/api/v1/query").respond(503)

    svc = SystemMonitorService(db=None)
    live = await svc.get_live_metrics(bypass_cache=True)
    assert live["prometheus_configured"] is True
    assert live["prometheus_reachable"] is False
    assert live["system_health"] == "PARTIAL"


def test_monitoring_scripts_hardening_and_pki_lifecycle(tmp_path):
    import os
    import shutil
    import subprocess
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[2]
    mon_root = repo_root / "deployment" / "monitoring"

    # 1. Verify hardened script invariants (B1-B9 + Phase G)
    s2_setup = (mon_root / "server2" / "setup_server2_monitoring.sh").read_text(encoding="utf-8")
    assert "preflight_server2_pki" in s2_setup
    assert "skipping Node Exporter mTLS" not in s2_setup
    assert "rm -f /etc/nginx/sites-enabled/default" not in s2_setup
    assert "manifest.env" in s2_setup

    s2_verify = (mon_root / "server2" / "verify_server2_monitoring.sh").read_text(encoding="utf-8")
    assert "prometheus-client.key" in s2_verify  # Explicitly asserts forbidden presence on Server 2
    assert "http://127.0.0.1:9100/metrics" in s2_verify
    assert "Failed" not in s2_verify or "disclosed metrics over plain HTTP" in s2_verify

    s1_setup = (mon_root / "server1" / "setup_server1_monitoring.sh").read_text(encoding="utf-8")
    assert "preflight_server1_pki" in s1_setup
    assert "reconcile_ne_args" in s1_setup
    assert "sha256sum -c" in s1_setup

    s1_verify = (mon_root / "server1" / "verify_server1_monitoring.sh").read_text(encoding="utf-8")
    assert "targets?state=active" in s1_verify
    assert "|| true" not in s1_verify

    prom_svc = (mon_root / "server1" / "prometheus.service").read_text(encoding="utf-8")
    assert "--web.enable-lifecycle" not in prom_svc

    rb1 = (mon_root / "server1" / "rollback_server1_monitoring.sh").read_text(encoding="utf-8")
    rb2 = (mon_root / "server2" / "rollback_server2_monitoring.sh").read_text(encoding="utf-8")
    assert "verify_bak_sha" in rb1 and "verify_bak_sha" in rb2
    assert "vllm-server.service" in rb2

    # 2. Bash syntax check + real OpenSSL PKI generation/verification/rotation/tampering test
    bash_exe = shutil.which("bash")
    if not bash_exe and os.name == "nt":
        git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")
        if git_bash.exists():
            bash_exe = str(git_bash)
    if not bash_exe:
        pytest.skip("bash not available for shell script verification")

    for sh in mon_root.rglob("*.sh"):
        res = subprocess.run([bash_exe, "-n", str(sh)], capture_output=True, text=True)
        assert res.returncode == 0, f"bash -n failed for {sh}: {res.stderr}"

    openssl_chk = subprocess.run([bash_exe, "-c", "command -v openssl"], capture_output=True, text=True)
    if openssl_chk.returncode != 0:
        pytest.skip("openssl not available inside bash")

    cert_script = (mon_root / "tls" / "generate_monitoring_certs.sh").as_posix()
    pki_out = tmp_path / "pki"
    ca_dir = tmp_path / "ca"
    env = {**os.environ, "MSYS_NO_PATHCONV": "1", "MSYS2_ARG_CONV_EXCL": "*"}

    # Generate initial PKI
    r1 = subprocess.run(
        [bash_exe, cert_script, "--out-dir", "pki", "--ca-dir", "ca"],
        capture_output=True, text=True, env=env, cwd=tmp_path,
    )
    assert r1.returncode == 0, r1.stderr + r1.stdout
    assert (ca_dir / "ca.key").exists()
    assert not (pki_out / "ca.key").exists()
    assert (pki_out / "server2.crt").exists()
    assert (pki_out / "prometheus-client.crt").exists()

    ca_before = (pki_out / "ca.crt").read_bytes()
    s2_before = (pki_out / "server2.crt").read_bytes()

    # Idempotent ensure preserves existing CA & certs
    r2 = subprocess.run(
        [bash_exe, cert_script, "--out-dir", "pki", "--ca-dir", "ca"],
        capture_output=True, text=True, env=env, cwd=tmp_path,
    )
    assert r2.returncode == 0, r2.stderr + r2.stdout
    assert (pki_out / "ca.crt").read_bytes() == ca_before
    assert (pki_out / "server2.crt").read_bytes() == s2_before

    # Leaf rotation preserves CA and rotates leaf cert
    r3 = subprocess.run(
        [bash_exe, cert_script, "--rotate-leaves", "--out-dir", "pki", "--ca-dir", "ca"],
        capture_output=True, text=True, env=env, cwd=tmp_path,
    )
    assert r3.returncode == 0, r3.stderr + r3.stdout
    assert (pki_out / "ca.crt").read_bytes() == ca_before
    assert (pki_out / "server2.crt").read_bytes() != s2_before

    # Tampered/mismatched key must FAIL securely (never silently overwrite CA)
    (pki_out / "server2.key").write_text("CORRUPT-KEY", encoding="utf-8")
    r4 = subprocess.run(
        [bash_exe, cert_script, "--verify-only", "--out-dir", "pki", "--ca-dir", "ca"],
        capture_output=True, text=True, env=env, cwd=tmp_path,
    )
    assert r4.returncode != 0
    r5 = subprocess.run(
        [bash_exe, cert_script, "--out-dir", "pki", "--ca-dir", "ca"],
        capture_output=True, text=True, env=env, cwd=tmp_path,
    )
    assert r5.returncode != 0
