"""
VIM 1.0 — Reusable SSRF-Hardened Prometheus Query Adapter.

Enforces:
- Server-side endpoint allowlisting (no arbitrary PromQL or arbitrary target URLs from clients).
- Connection pooling, bounded timeouts, and bounded retries.
- Controlled query templates with safe label selection.
- Query-range resolution and max-point bounds.
- Honest NaN/Inf filtering without converting missing data into zero.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import math
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

from app.config import settings

logger = logging.getLogger("ai_verdict.prometheus")

MAX_RANGE_POINTS = 1024

WINDOW_RESOLUTION_MAP: Dict[str, Tuple[int, int]] = {
    # window -> (duration_seconds, default_step_seconds)
    "1h": (3600, 15),
    "6h": (21600, 30),
    "24h": (86400, 120),
    "7d": (604800, 600),
}

ALLOWED_HISTORY_METRICS = {
    "overview",
    "compute",
    "memory",
    "gpu_utilization",
    "gpu_vram",
    "gpu_temp",
    "gpu_power",
    "kv_cache",
    "cpu",
    "ram",
    "disk",
    "network",
    "inference",
    "latency",
}


def validate_prometheus_url(url: str, allowed_hosts_csv: Optional[str] = None) -> str:
    """
    Validate and normalize a Prometheus base URL against an explicit server-side allowlist.
    Raises ValueError on unsafe schemes, embedded credentials, link-local metadata IPs,
    or hosts outside PROMETHEUS_ALLOWED_HOSTS.
    """
    raw = str(url or "").strip().rstrip("/")
    if not raw:
        raise ValueError("Prometheus URL is not configured")

    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsupported Prometheus URL scheme: {parsed.scheme!r}")
    if parsed.username or parsed.password:
        raise ValueError("Prometheus URL must not embed credentials")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("Prometheus URL missing hostname")

    # Block cloud metadata / link-local ranges unconditionally
    try:
        ip_obj = ipaddress.ip_address(host)
        if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
            raise ValueError(f"Disallowed Prometheus target IP class: {host}")
    except ValueError as exc:
        if "Disallowed Prometheus target IP" in str(exc):
            raise

    allow_raw = allowed_hosts_csv if allowed_hosts_csv is not None else getattr(
        settings, "PROMETHEUS_ALLOWED_HOSTS", "127.0.0.1,localhost,::1"
    )
    allowed_hosts = {
        h.strip().lower() for h in str(allow_raw or "").split(",") if h.strip()
    }
    if host not in allowed_hosts:
        raise ValueError(
            f"Prometheus host {host!r} is not in server-side allowlist ({sorted(allowed_hosts)})"
        )

    port_part = f":{parsed.port}" if parsed.port else ""
    path_part = parsed.path.rstrip("/")
    return f"{parsed.scheme}://{host if ':' not in host else f'[{host}]'}{port_part}{path_part}"


def parse_prometheus_scalar(raw_val: Any) -> Optional[float]:
    """Convert Prometheus string sample value to finite float, or None on NaN/Inf/invalid."""
    if raw_val is None:
        return None
    try:
        val = float(raw_val)
    except (TypeError, ValueError):
        return None
    if math.isnan(val) or math.isinf(val):
        return None
    return val


def compute_bounded_step(duration_seconds: int, requested_step: int) -> int:
    """Ensure range queries never exceed MAX_RANGE_POINTS."""
    step = max(5, int(requested_step))
    if duration_seconds <= 0:
        return step
    min_step = max(5, math.ceil(duration_seconds / MAX_RANGE_POINTS))
    return max(step, min_step)


class PrometheusClient:
    """Async pooled Prometheus HTTP v1 API client with SSRF guard and bounded retries."""

    _shared_client: Optional[httpx.AsyncClient] = None
    _client_lock: Optional[asyncio.Lock] = None

    def __init__(
        self,
        base_url: Optional[str] = None,
        *,
        allowed_hosts: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        max_retries: Optional[int] = None,
    ):
        raw_url = base_url if base_url is not None else getattr(settings, "PROMETHEUS_BASE_URL", "")
        self.raw_url = str(raw_url or "").strip()
        self.allowed_hosts = allowed_hosts
        self.timeout_seconds = float(
            timeout_seconds
            if timeout_seconds is not None
            else getattr(settings, "PROMETHEUS_TIMEOUT_SECONDS", 3.0)
        )
        self.max_retries = max(
            0,
            min(
                2,
                int(
                    max_retries
                    if max_retries is not None
                    else getattr(settings, "PROMETHEUS_MAX_RETRIES", 1)
                ),
            ),
        )
        self.base_url: Optional[str] = None
        self.config_error: Optional[str] = None
        if self.raw_url:
            try:
                self.base_url = validate_prometheus_url(self.raw_url, allowed_hosts_csv=allowed_hosts)
            except ValueError as exc:
                self.config_error = str(exc)
                logger.warning("Rejected Prometheus URL configuration: %s", exc)

    @property
    def is_configured(self) -> bool:
        return self.base_url is not None

    @classmethod
    async def _get_shared_client(cls) -> httpx.AsyncClient:
        if cls._shared_client is None or cls._shared_client.is_closed:
            cls._shared_client = httpx.AsyncClient(
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
                follow_redirects=False,
            )
        return cls._shared_client

    @classmethod
    async def close_shared_client(cls) -> None:
        if cls._shared_client is not None and not cls._shared_client.is_closed:
            await cls._shared_client.aclose()
            cls._shared_client = None

    async def _get_json(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not self.base_url:
            raise RuntimeError(self.config_error or "Prometheus endpoint not configured")

        target_url = f"{self.base_url}{path}"
        timeout = httpx.Timeout(
            connect=min(1.5, self.timeout_seconds),
            read=self.timeout_seconds,
            write=self.timeout_seconds,
            pool=min(1.5, self.timeout_seconds),
        )
        client = await self._get_shared_client()

        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                resp = await client.get(target_url, params=params, timeout=timeout)
                if resp.status_code != 200:
                    raise RuntimeError(f"Prometheus HTTP {resp.status_code} on {path}")
                payload = resp.json()
                if not isinstance(payload, dict) or payload.get("status") != "success":
                    err_msg = payload.get("error") if isinstance(payload, dict) else "invalid JSON response"
                    raise RuntimeError(f"Prometheus query error: {err_msg}")
                return payload
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    await asyncio.sleep(0.15 * (attempt + 1))
                    continue
                raise RuntimeError(f"Prometheus unreachable ({type(exc).__name__}): {exc}") from exc
        raise RuntimeError(str(last_exc or "Prometheus request failed"))

    async def query_instant(self, promql: str) -> List[Dict[str, Any]]:
        """Execute an instant PromQL query and return sanitized vector samples."""
        payload = await self._get_json("/api/v1/query", params={"query": promql})
        data = payload.get("data") or {}
        if data.get("resultType") != "vector":
            return []
        results: List[Dict[str, Any]] = []
        for item in data.get("result") or []:
            if not isinstance(item, dict):
                continue
            metric_labels = item.get("metric") or {}
            raw_pair = item.get("value") or []
            if len(raw_pair) != 2:
                continue
            ts = parse_prometheus_scalar(raw_pair[0])
            val = parse_prometheus_scalar(raw_pair[1])
            if ts is None or val is None:
                continue
            results.append(
                {
                    "metric": dict(metric_labels),
                    "timestamp": ts,
                    "value": val,
                }
            )
        return results

    async def query_range(
        self,
        promql: str,
        start_ts: float,
        end_ts: float,
        step_seconds: int,
    ) -> List[Dict[str, Any]]:
        """Execute a bounded PromQL query_range and return matrix series without fabricating gaps."""
        bounded_step = compute_bounded_step(int(end_ts - start_ts), step_seconds)
        payload = await self._get_json(
            "/api/v1/query_range",
            params={
                "query": promql,
                "start": f"{start_ts:.3f}",
                "end": f"{end_ts:.3f}",
                "step": str(bounded_step),
            },
        )
        data = payload.get("data") or {}
        if data.get("resultType") != "matrix":
            return []
        series_list: List[Dict[str, Any]] = []
        for item in data.get("result") or []:
            if not isinstance(item, dict):
                continue
            metric_labels = item.get("metric") or {}
            pts: List[Tuple[float, float]] = []
            for pair in item.get("values") or []:
                if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                    continue
                ts = parse_prometheus_scalar(pair[0])
                val = parse_prometheus_scalar(pair[1])
                if ts is None or val is None:
                    continue
                pts.append((ts, val))
            series_list.append({"metric": dict(metric_labels), "values": pts})
        return series_list

    async def get_targets_summary(self) -> Dict[str, Any]:
        """Fetch Prometheus active scrape target health summary."""
        payload = await self._get_json("/api/v1/targets", params={"state": "active"})
        active = (payload.get("data") or {}).get("activeTargets") or []
        targets: Dict[str, Any] = {}
        for tgt in active:
            if not isinstance(tgt, dict):
                continue
            labels = tgt.get("labels") or {}
            job = str(labels.get("job") or "unknown")
            targets[job] = {
                "health": tgt.get("health"),
                "last_scrape": tgt.get("lastScrape"),
                "last_scrape_duration": tgt.get("lastScrapeDuration"),
                "last_error": tgt.get("lastError") or None,
                "server": labels.get("server"),
            }
        return targets

    # ------------------------------------------------------------------
    # Controlled PromQL Query Templates (never accept client-supplied PromQL)
    # ------------------------------------------------------------------

    @staticmethod
    def host_instant_queries(server_label: str, rate_window: str = "1m") -> Dict[str, str]:
        return {
            "up": f'up{{server="{server_label}",role!="vllm-engine",role!="backend-api"}}',
            "cpu_percent": f'100 * (1 - avg(rate(node_cpu_seconds_total{{server="{server_label}",mode="idle"}}[{rate_window}])))',
            "cpu_cores": f'count(count by (cpu) (node_cpu_seconds_total{{server="{server_label}"}}))',
            "load_1": f'node_load1{{server="{server_label}"}}',
            "load_5": f'node_load5{{server="{server_label}"}}',
            "load_15": f'node_load15{{server="{server_label}"}}',
            "mem_total_bytes": f'node_memory_MemTotal_bytes{{server="{server_label}"}}',
            "mem_available_bytes": f'node_memory_MemAvailable_bytes{{server="{server_label}"}}',
            "swap_total_bytes": f'node_memory_SwapTotal_bytes{{server="{server_label}"}}',
            "swap_free_bytes": f'node_memory_SwapFree_bytes{{server="{server_label}"}}',
            "disk_total_bytes": f'node_filesystem_size_bytes{{server="{server_label}",mountpoint="/",fstype!~"tmpfs|devtmpfs|squashfs|overlay|nsfs"}}',
            "disk_avail_bytes": f'node_filesystem_avail_bytes{{server="{server_label}",mountpoint="/",fstype!~"tmpfs|devtmpfs|squashfs|overlay|nsfs"}}',
            "disk_read_bps": f'sum(rate(node_disk_read_bytes_total{{server="{server_label}",device!~"loop.*|ram.*|dm-.*"}}[{rate_window}]))',
            "disk_write_bps": f'sum(rate(node_disk_written_bytes_total{{server="{server_label}",device!~"loop.*|ram.*|dm-.*"}}[{rate_window}]))',
            "net_rx_bps": f'sum(rate(node_network_receive_bytes_total{{server="{server_label}",device!~"lo|veth.*|docker.*|br-.*"}}[{rate_window}]))',
            "net_tx_bps": f'sum(rate(node_network_transmit_bytes_total{{server="{server_label}",device!~"lo|veth.*|docker.*|br-.*"}}[{rate_window}]))',
            "uptime_seconds": f'time() - node_boot_time_seconds{{server="{server_label}"}}',
        }

    @staticmethod
    def gpu_instant_queries(server_label: str = "verdictum-cortex-01") -> Dict[str, str]:
        return {
            "gpu_info": f'verdictum_gpu_info{{server="{server_label}"}}',
            "gpu_utilization_ratio": f'verdictum_gpu_utilization_ratio{{server="{server_label}"}}',
            "gpu_mem_used_bytes": f'verdictum_gpu_memory_used_bytes{{server="{server_label}"}}',
            "gpu_mem_total_bytes": f'verdictum_gpu_memory_total_bytes{{server="{server_label}"}}',
            "gpu_mem_free_bytes": f'verdictum_gpu_memory_free_bytes{{server="{server_label}"}}',
            "gpu_temp_c": f'verdictum_gpu_temperature_celsius{{server="{server_label}"}}',
            "gpu_power_watts": f'verdictum_gpu_power_watts{{server="{server_label}"}}',
            "gpu_power_limit_watts": f'verdictum_gpu_power_limit_watts{{server="{server_label}"}}',
            "gpu_collection_success": f'verdictum_gpu_collection_success{{server="{server_label}"}}',
            "gpu_last_success_ts": f'verdictum_gpu_last_success_timestamp_seconds{{server="{server_label}"}}',
            "gpu_collection_duration_s": f'verdictum_gpu_collection_duration_seconds{{server="{server_label}"}}',
            "gpu_clock_graphics_hz": f'verdictum_gpu_clock_graphics_hertz{{server="{server_label}"}}',
            "gpu_clock_memory_hz": f'verdictum_gpu_clock_memory_hertz{{server="{server_label}"}}',
            "gpu_mem_util_ratio": f'verdictum_gpu_memory_utilization_ratio{{server="{server_label}"}}',
            "gpu_ecc_corrected": f'verdictum_gpu_ecc_errors_corrected_total{{server="{server_label}"}}',
            "gpu_ecc_uncorrected": f'verdictum_gpu_ecc_errors_uncorrected_total{{server="{server_label}"}}',
            "gpu_pstate": f'verdictum_gpu_pstate{{server="{server_label}"}}',
        }

    @staticmethod
    def vllm_instant_queries(server_label: str = "verdictum-cortex-01") -> Dict[str, str]:
        return {
            "vllm_up": f'up{{job="verdictum_cortex_vllm",server="{server_label}"}}',
            "gen_tps": f'sum(rate(vllm:generation_tokens_total{{server="{server_label}"}}[1m]))',
            "prompt_tps": f'sum(rate(vllm:prompt_tokens_total{{server="{server_label}"}}[1m]))',
            "ttft_p50_s": f'histogram_quantile(0.50, sum(rate(vllm:time_to_first_token_seconds_bucket{{server="{server_label}"}}[5m])) by (le))',
            "ttft_p95_s": f'histogram_quantile(0.95, sum(rate(vllm:time_to_first_token_seconds_bucket{{server="{server_label}"}}[5m])) by (le))',
            "e2e_p95_s": f'histogram_quantile(0.95, sum(rate(vllm:e2e_request_latency_seconds_bucket{{server="{server_label}"}}[5m])) by (le))',
            "request_success_rate": f'sum(rate(vllm:request_success_total{{server="{server_label}"}}[5m]))',
        }

    @staticmethod
    def history_range_queries() -> Dict[str, str]:
        return {
            "s1_cpu_pct": '100 * (1 - avg(rate(node_cpu_seconds_total{server="verdictum-app-01",mode="idle"}[1m])))',
            "s1_ram_pct": '100 * (1 - (node_memory_MemAvailable_bytes{server="verdictum-app-01"} / node_memory_MemTotal_bytes{server="verdictum-app-01"}))',
            "s1_disk_pct": '100 * (1 - (node_filesystem_avail_bytes{server="verdictum-app-01",mountpoint="/",fstype!~"tmpfs|devtmpfs|squashfs|overlay|nsfs"} / node_filesystem_size_bytes{server="verdictum-app-01",mountpoint="/",fstype!~"tmpfs|devtmpfs|squashfs|overlay|nsfs"}))',
            "s1_net_rx_bps": 'sum(rate(node_network_receive_bytes_total{server="verdictum-app-01",device!~"lo|veth.*|docker.*|br-.*"}[1m]))',
            "s1_net_tx_bps": 'sum(rate(node_network_transmit_bytes_total{server="verdictum-app-01",device!~"lo|veth.*|docker.*|br-.*"}[1m]))',
            "s2_cpu_pct": '100 * (1 - avg(rate(node_cpu_seconds_total{server="verdictum-cortex-01",mode="idle"}[1m])))',
            "s2_ram_pct": '100 * (1 - (node_memory_MemAvailable_bytes{server="verdictum-cortex-01"} / node_memory_MemTotal_bytes{server="verdictum-cortex-01"}))',
            "s2_disk_pct": '100 * (1 - (node_filesystem_avail_bytes{server="verdictum-cortex-01",mountpoint="/",fstype!~"tmpfs|devtmpfs|squashfs|overlay|nsfs"} / node_filesystem_size_bytes{server="verdictum-cortex-01",mountpoint="/",fstype!~"tmpfs|devtmpfs|squashfs|overlay|nsfs"}))',
            "s2_net_rx_bps": 'sum(rate(node_network_receive_bytes_total{server="verdictum-cortex-01",device!~"lo|veth.*|docker.*|br-.*"}[1m]))',
            "s2_net_tx_bps": 'sum(rate(node_network_transmit_bytes_total{server="verdictum-cortex-01",device!~"lo|veth.*|docker.*|br-.*"}[1m]))',
            "s2_gpu_pct": '100 * avg(verdictum_gpu_utilization_ratio{server="verdictum-cortex-01"})',
            "s2_vram_pct": '100 * (sum(verdictum_gpu_memory_used_bytes{server="verdictum-cortex-01"}) / sum(verdictum_gpu_memory_total_bytes{server="verdictum-cortex-01"}))',
            "s2_gpu_temp_c": 'avg(verdictum_gpu_temperature_celsius{server="verdictum-cortex-01"})',
            "s2_gpu_power_w": 'sum(verdictum_gpu_power_watts{server="verdictum-cortex-01"})',
            "s2_kv_cache_pct": '100 * max(vllm:kv_cache_usage_perc{server="verdictum-cortex-01"} or vllm:gpu_cache_usage_perc{server="verdictum-cortex-01"} or vllm:gpu_cache_usage_factor{server="verdictum-cortex-01"})',
            "s2_gen_tps": 'sum(rate(vllm:generation_tokens_total{server="verdictum-cortex-01"}[1m]))',
            "s2_e2e_p95_ms": '1000 * histogram_quantile(0.95, sum(rate(vllm:e2e_request_latency_seconds_bucket{server="verdictum-cortex-01"}[5m])) by (le))',
        }
