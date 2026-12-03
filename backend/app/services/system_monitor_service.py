"""
VIM 1.0 — Dual-Server Infrastructure & Inference Health Monitoring Service.

Combines:
- Central Prometheus instant and range queries (Server 1 & Server 2 host metrics,
  native NVIDIA GPU textfile metrics, and vLLM historical rates/histograms).
- Direct bounded vLLM runtime probes (/v1/models, /health, /metrics) for live
  model discovery, health ping, KV cache occupancy, and running/waiting queue.
- Lightweight Server 1 application health checks (DB, Redis/Celery, FortiSIEM).
- Strict freshness & availability classification (LIVE, STALE, UNAVAILABLE,
  OFFLINE, ERROR, UNSUPPORTED) without fabricating missing metrics or turning
  unsupported/missing metrics into zero.
- Bounded in-memory TTL cache + single-flight request coalescing (+ optional Redis
  read-through cache via CacheService).
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

try:
    import psutil
except ImportError:
    psutil = None

from app.config import settings
from app.database import check_db_health
from app.models.system_metric import SystemServerSample
from app.services.cache_service import CacheService
from app.services.prometheus_client import (
    ALLOWED_HISTORY_METRICS,
    WINDOW_RESOLUTION_MAP,
    PrometheusClient,
    compute_bounded_step,
)
from app.services.provenance import classify_endpoint_status, is_mock_http_endpoint
from app.utils.datetime_utils import utc_now
from app.workers.celery_app import get_queue_depth, is_redis_available

logger = logging.getLogger(__name__)

BYTES_PER_GIB = 1024 ** 3
MAX_LOCAL_CACHE_ENTRIES = 64


def _round_opt(value: Optional[float], digits: int = 1) -> Optional[float]:
    if value is None:
        return None
    return round(float(value), digits)


def _iso_utc(ts_seconds: Optional[float] = None) -> str:
    if ts_seconds is None:
        return utc_now().isoformat() + "Z"
    return datetime.fromtimestamp(float(ts_seconds), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def assess_freshness(
    *,
    exporter_up: Optional[bool],
    last_success_ts: Optional[float],
    stale_threshold_seconds: int,
    now_ts: float,
    collection_success: Optional[bool] = None,
) -> Tuple[str, str, Optional[str]]:
    """
    Classify telemetry freshness & availability without conflating old scraped files with live samples.
    Returns (freshness_status, availability_status, diagnostic_reason).
    """
    if exporter_up is False:
        return "OFFLINE", "OFFLINE", "Exporter target unreachable or down"
    if collection_success is False:
        if last_success_ts and last_success_ts > 0:
            age = max(0.0, now_ts - last_success_ts)
            return "ERROR", "STALE", f"Collector failed (last success {age:.0f}s ago)"
        return "ERROR", "UNAVAILABLE", "Collector reported failure"
    if last_success_ts is None or last_success_ts <= 0:
        return "UNAVAILABLE", "UNAVAILABLE", "No successful sample recorded"
    age = max(0.0, now_ts - last_success_ts)
    if age > float(stale_threshold_seconds):
        return "STALE", "STALE", f"Sample age {age:.0f}s exceeds {stale_threshold_seconds}s freshness threshold"
    return "LIVE", "LIVE", None


def make_normalized_metric(
    *,
    metric_id: str,
    server_id: str,
    value: Any,
    unit: str,
    source: str,
    sample_timestamp: Optional[str],
    last_success_timestamp: Optional[str],
    freshness_status: str,
    availability_status: str,
    diagnostic_reason: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "metric_id": metric_id,
        "server_id": server_id,
        "value": value,
        "unit": unit,
        "source": source,
        "sample_timestamp": sample_timestamp,
        "last_success_timestamp": last_success_timestamp,
        "freshness_status": freshness_status,
        "availability_status": availability_status,
        "diagnostic_reason": diagnostic_reason,
    }


def compute_overall_infrastructure_status(
    s1: Dict[str, Any],
    s2: Dict[str, Any],
    *,
    prom_configured: bool,
) -> Tuple[str, str]:
    """
    Aggregate overall dual-server infrastructure status separating service health,
    telemetry freshness, and legitimate resource utilization.

    Returns (status, reason) where status is one of:
    - OFFLINE: verified service or host unavailability
    - DEGRADED: required service health problem or collector error
    - PARTIAL: operational services healthy, but >=1 required telemetry source unavailable/stale
    - OPTIMAL: all required services healthy AND all required telemetry sources fresh/live
    """
    s1_det = s1.get("details") or {}
    s2_det = s2.get("details") or {}
    app_health = s1_det.get("application_health") or {}
    db_info = app_health.get("database") or {}
    cache_info = app_health.get("cache") or {}

    offline_reasons: List[str] = []
    if s1.get("status") == "OFFLINE":
        offline_reasons.append("Server 1 offline")
    if s2.get("status") == "OFFLINE":
        offline_reasons.append("Server 2 inference endpoint offline")
    if db_info.get("connected") is False:
        offline_reasons.append("Database disconnected")
    if offline_reasons:
        return "OFFLINE", "; ".join(offline_reasons)

    degraded_reasons: List[str] = []
    if s1.get("status") == "DEGRADED":
        degraded_reasons.append("Server 1 degraded")
    if s2.get("status") == "DEGRADED":
        degraded_reasons.append("Server 2 inference degraded")
    if db_info.get("status") == "unhealthy":
        degraded_reasons.append("Database unhealthy")
    if cache_info.get("status") == "unreachable":
        degraded_reasons.append("Redis cache unreachable")
    if s2_det.get("gpu_freshness_status") == "ERROR":
        degraded_reasons.append("Server 2 GPU collector error")
    if degraded_reasons:
        return "DEGRADED", "; ".join(degraded_reasons)

    partial_reasons: List[str] = []
    if not prom_configured:
        partial_reasons.append("Prometheus not configured")
    else:
        if s1_det.get("prometheus_error") or s1_det.get("telemetry_source") != "prometheus_node_exporter":
            partial_reasons.append("Server 1 Prometheus Node Exporter unavailable")
        elif s1_det.get("freshness_status") != "LIVE":
            partial_reasons.append(f"Server 1 host telemetry {s1_det.get('freshness_status', 'UNAVAILABLE')}")

        if s2_det.get("prometheus_host_error") or not s2_det.get("host_telemetry_available"):
            partial_reasons.append("Server 2 host telemetry unavailable")
        elif s2_det.get("host_freshness_status") != "LIVE":
            partial_reasons.append(f"Server 2 host telemetry {s2_det.get('host_freshness_status', 'UNAVAILABLE')}")

        if s2_det.get("prometheus_gpu_error") or not s2_det.get("gpu_telemetry_verified"):
            partial_reasons.append(f"Server 2 GPU telemetry {s2_det.get('gpu_freshness_status', 'UNAVAILABLE')}")

    if not s2_det.get("metrics_available"):
        partial_reasons.append("vLLM /metrics unavailable")

    if partial_reasons:
        return "PARTIAL", "; ".join(partial_reasons)

    return "OPTIMAL", "All required services healthy and dual-server telemetry live"


class InferenceHealthMonitor:
    """
    Inference Health Monitor (formerly SystemMonitorService).
    Monitors dual-server hardware health, CPU/Memory/Disk/Network metrics,
    native NVIDIA GPU utilization/VRAM/temperature/power, vLLM KV/queue/latency,
    and Server 1 application health.
    """

    _local_cache: "OrderedDict[str, Tuple[float, Dict[str, Any]]]" = OrderedDict()
    _inflight: Dict[str, asyncio.Future] = {}

    def __init__(self, db: Optional[AsyncSession] = None):
        self.db = db

    @classmethod
    def clear_caches(cls) -> None:
        cls._local_cache.clear()
        cls._inflight.clear()

    @classmethod
    def _cache_get(cls, key: str, ttl_seconds: float) -> Optional[Dict[str, Any]]:
        if ttl_seconds <= 0:
            return None
        entry = cls._local_cache.get(key)
        if entry is not None:
            expires_at, payload = entry
            if time.monotonic() < expires_at:
                cls._local_cache.move_to_end(key)
                return payload
            cls._local_cache.pop(key, None)

        if getattr(settings, "USE_ASYNC_CELERY", False):
            redis_payload = CacheService.get_json(key)
            if redis_payload is not None:
                cls._cache_set(key, redis_payload, ttl_seconds, write_redis=False)
                return redis_payload
        return None

    @classmethod
    def _cache_set(
        cls,
        key: str,
        payload: Dict[str, Any],
        ttl_seconds: float,
        *,
        write_redis: bool = True,
    ) -> None:
        if ttl_seconds <= 0:
            return
        cls._local_cache[key] = (time.monotonic() + ttl_seconds, payload)
        cls._local_cache.move_to_end(key)
        while len(cls._local_cache) > MAX_LOCAL_CACHE_ENTRIES:
            cls._local_cache.popitem(last=False)
        if write_redis and getattr(settings, "USE_ASYNC_CELERY", False):
            CacheService.set_json(key, payload, int(max(5, round(ttl_seconds))))

    @classmethod
    async def _coalesced(cls, key: str, ttl_seconds: float, loader) -> Dict[str, Any]:
        cached = cls._cache_get(key, ttl_seconds)
        if cached is not None:
            return cached

        existing_fut = cls._inflight.get(key)
        if existing_fut is not None and not existing_fut.done():
            return await asyncio.shield(existing_fut)

        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        cls._inflight[key] = fut
        try:
            result = await loader()
            cls._cache_set(key, result, ttl_seconds)
            if not fut.done():
                fut.set_result(result)
            return result
        except Exception as exc:
            if not fut.done():
                fut.set_exception(exc)
            raise
        finally:
            if cls._inflight.get(key) is fut:
                cls._inflight.pop(key, None)

    @staticmethod
    def _prometheus_client() -> PrometheusClient:
        return PrometheusClient()

    async def _query_prometheus_map(
        self,
        prom: PrometheusClient,
        queries: Dict[str, str],
    ) -> Tuple[Dict[str, List[Dict[str, Any]]], Optional[str]]:
        if not prom.is_configured:
            return {}, prom.config_error or "Prometheus not configured"

        keys = list(queries.keys())
        tasks = [prom.query_instant(queries[k]) for k in keys]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        out: Dict[str, List[Dict[str, Any]]] = {}
        first_err: Optional[str] = None
        success_count = 0
        for key, res in zip(keys, results):
            if isinstance(res, Exception):
                if first_err is None:
                    first_err = str(res)
                out[key] = []
            else:
                success_count += 1
                out[key] = res

        if success_count == 0 and first_err is not None:
            return out, first_err
        return out, None

    @staticmethod
    def _first_scalar(prom_map: Dict[str, List[Dict[str, Any]]], key: str) -> Tuple[Optional[float], Optional[float], Dict[str, str]]:
        items = prom_map.get(key) or []
        if not items:
            return None, None, {}
        first = items[0]
        return first.get("value"), first.get("timestamp"), first.get("metric") or {}

    async def _collect_app_health(self) -> Dict[str, Any]:
        """Lightweight read-only application dependency health for Server 1 card."""
        db_info: Dict[str, Any] = {"status": "unverified", "connected": None, "latency_ms": None}
        if self.db is not None:
            try:
                db_h = await check_db_health(self.db)
                db_info = {
                    "status": db_h.get("status", "unknown"),
                    "connected": bool(db_h.get("connected")),
                    "latency_ms": db_h.get("latency_ms"),
                    "database_type": db_h.get("database_type"),
                }
            except Exception as exc:
                db_info = {"status": "unhealthy", "connected": False, "latency_ms": None, "error": str(exc)}

        use_celery = bool(getattr(settings, "USE_ASYNC_CELERY", False))
        if use_celery:
            try:
                redis_ok = is_redis_available()
                q_depth = get_queue_depth("live_triage") if redis_ok else 0
                cache_info = {
                    "status": "healthy" if redis_ok else "unreachable",
                    "reachable": redis_ok,
                    "queue_depth": q_depth,
                }
            except Exception as exc:
                cache_info = {"status": "unreachable", "reachable": False, "error": str(exc)}
        else:
            cache_info = {"status": "in_memory_only", "reachable": None, "queue_depth": 0}

        try:
            from app.services.fortisiem_scheduler import fortisiem_scheduler
            sched = fortisiem_scheduler.get_status()
        except Exception:
            sched = {}

        fs_host = str(getattr(settings, "FORTISIEM_HOST", "") or "").strip()
        fs_configured = bool(fs_host)
        fs_status = (
            "configured_polling"
            if (fs_configured and sched.get("is_running"))
            else ("configured" if fs_configured else "not_configured")
        )

        return {
            "backend_api": {"status": "healthy"},
            "database": db_info,
            "cache": cache_info,
            "fortisiem": {
                "status": fs_status,
                "configured": fs_configured,
                "scheduler_running": bool(sched.get("is_running")),
                "last_poll_error": sched.get("last_error"),
            },
        }

    def _sample_local_host_fallback(self) -> Dict[str, Any]:
        """Collect local Server 1 OS metrics via psutil or /proc when Prometheus is unavailable."""
        cpu_percent: Optional[float] = None
        mem_percent: Optional[float] = None
        mem_used_gb: Optional[float] = None
        mem_total_gb: Optional[float] = None
        mem_avail_gb: Optional[float] = None
        swap_used_gb: Optional[float] = None
        swap_total_gb: Optional[float] = None
        disk_percent: Optional[float] = None
        disk_used_gb: Optional[float] = None
        disk_total_gb: Optional[float] = None
        load_avg: Optional[List[float]] = None
        uptime_sec: Optional[int] = None
        cpu_cores: Optional[int] = os.cpu_count()

        if psutil:
            try:
                cpu_percent = round(psutil.cpu_percent(interval=None), 1)
                vm = psutil.virtual_memory()
                used_bytes = vm.total - vm.available
                mem_total_gb = round(vm.total / BYTES_PER_GIB, 2)
                mem_avail_gb = round(vm.available / BYTES_PER_GIB, 2)
                mem_used_gb = round(used_bytes / BYTES_PER_GIB, 2)
                mem_percent = round((used_bytes / vm.total) * 100.0, 1) if vm.total > 0 else None

                sm = psutil.swap_memory()
                swap_total_gb = round(sm.total / BYTES_PER_GIB, 2)
                swap_used_gb = round(sm.used / BYTES_PER_GIB, 2)

                du = psutil.disk_usage(os.getcwd())
                disk_percent = round(du.percent, 1)
                disk_used_gb = round(du.used / BYTES_PER_GIB, 2)
                disk_total_gb = round(du.total / BYTES_PER_GIB, 2)

                uptime_sec = int(max(0.0, time.time() - psutil.boot_time()))
            except Exception as e:
                logger.warning(f"Error reading psutil metrics: {e}")
        else:
            try:
                if os.path.exists("/proc/meminfo"):
                    meminfo: Dict[str, str] = {}
                    with open("/proc/meminfo", "r", encoding="utf-8") as f:
                        for line in f:
                            parts = line.split(":")
                            if len(parts) == 2:
                                meminfo[parts[0].strip()] = parts[1].strip()
                    total_kb = float(meminfo.get("MemTotal", "0 kB").split()[0])
                    avail_kb = float(meminfo.get("MemAvailable", meminfo.get("MemFree", "0 kB")).split()[0])
                    if total_kb > 0:
                        mem_total_gb = round(total_kb / (1024 * 1024), 2)
                        mem_avail_gb = round(avail_kb / (1024 * 1024), 2)
                        mem_used_gb = round((total_kb - avail_kb) / (1024 * 1024), 2)
                        mem_percent = round(((total_kb - avail_kb) / total_kb) * 100.0, 1)

                du = shutil.disk_usage(os.getcwd())
                disk_total_gb = round(du.total / BYTES_PER_GIB, 2)
                disk_used_gb = round(du.used / BYTES_PER_GIB, 2)
                disk_percent = round((du.used / du.total) * 100.0, 1) if du.total > 0 else None

                if os.path.exists("/proc/uptime"):
                    with open("/proc/uptime", "r", encoding="utf-8") as f:
                        uptime_sec = int(float(f.readline().split()[0]))
            except Exception as e:
                logger.warning(f"Error reading native linux metrics: {e}")

        try:
            if hasattr(os, "getloadavg"):
                load_avg = [round(x, 2) for x in os.getloadavg()]
        except Exception:
            load_avg = None

        return {
            "cpu_percent": cpu_percent,
            "cpu_cores": cpu_cores,
            "memory_percent": mem_percent,
            "memory_used_gb": mem_used_gb,
            "memory_available_gb": mem_avail_gb,
            "memory_total_gb": mem_total_gb,
            "swap_used_gb": swap_used_gb,
            "swap_total_gb": swap_total_gb,
            "disk_percent": disk_percent,
            "disk_used_gb": disk_used_gb,
            "disk_total_gb": disk_total_gb,
            "disk_read_bps": None,
            "disk_write_bps": None,
            "net_rx_bps": None,
            "net_tx_bps": None,
            "load_avg": load_avg,
            "uptime_seconds": uptime_sec,
        }

    def _extract_host_from_prometheus(
        self,
        prom_map: Dict[str, List[Dict[str, Any]]],
        stale_seconds: int,
        now_ts: float,
    ) -> Dict[str, Any]:
        up_val, up_ts, _ = self._first_scalar(prom_map, "up")
        exporter_up = (up_val == 1.0) if up_val is not None else False
        freshness, availability, diag = assess_freshness(
            exporter_up=exporter_up,
            last_success_ts=up_ts,
            stale_threshold_seconds=stale_seconds,
            now_ts=now_ts,
        )

        cpu_pct, _, _ = self._first_scalar(prom_map, "cpu_percent")
        cpu_cores, _, _ = self._first_scalar(prom_map, "cpu_cores")
        l1, _, _ = self._first_scalar(prom_map, "load_1")
        l5, _, _ = self._first_scalar(prom_map, "load_5")
        l15, _, _ = self._first_scalar(prom_map, "load_15")
        mem_tot, _, _ = self._first_scalar(prom_map, "mem_total_bytes")
        mem_avail, _, _ = self._first_scalar(prom_map, "mem_available_bytes")
        swap_tot, _, _ = self._first_scalar(prom_map, "swap_total_bytes")
        swap_free, _, _ = self._first_scalar(prom_map, "swap_free_bytes")
        disk_tot, _, _ = self._first_scalar(prom_map, "disk_total_bytes")
        disk_avail, _, _ = self._first_scalar(prom_map, "disk_avail_bytes")
        disk_r, _, _ = self._first_scalar(prom_map, "disk_read_bps")
        disk_w, _, _ = self._first_scalar(prom_map, "disk_write_bps")
        net_rx, _, _ = self._first_scalar(prom_map, "net_rx_bps")
        net_tx, _, _ = self._first_scalar(prom_map, "net_tx_bps")
        uptime_s, _, _ = self._first_scalar(prom_map, "uptime_seconds")

        mem_used_gb = mem_tot_gb = mem_avail_gb = mem_pct = None
        if mem_tot is not None and mem_tot > 0 and mem_avail is not None:
            used_b = max(0.0, mem_tot - mem_avail)
            mem_tot_gb = round(mem_tot / BYTES_PER_GIB, 2)
            mem_avail_gb = round(mem_avail / BYTES_PER_GIB, 2)
            mem_used_gb = round(used_b / BYTES_PER_GIB, 2)
            mem_pct = round((used_b / mem_tot) * 100.0, 1)

        swap_tot_gb = swap_used_gb = None
        if swap_tot is not None and swap_free is not None:
            swap_tot_gb = round(swap_tot / BYTES_PER_GIB, 2)
            swap_used_gb = round(max(0.0, swap_tot - swap_free) / BYTES_PER_GIB, 2)

        disk_tot_gb = disk_used_gb = disk_pct = None
        if disk_tot is not None and disk_tot > 0 and disk_avail is not None:
            used_d = max(0.0, disk_tot - disk_avail)
            disk_tot_gb = round(disk_tot / BYTES_PER_GIB, 2)
            disk_used_gb = round(used_d / BYTES_PER_GIB, 2)
            disk_pct = round((used_d / disk_tot) * 100.0, 1)

        load_avg = (
            [round(l1, 2), round(l5, 2), round(l15, 2)]
            if (l1 is not None and l5 is not None and l15 is not None)
            else None
        )

        return {
            "exporter_up": exporter_up,
            "sample_timestamp": _iso_utc(up_ts) if up_ts else None,
            "freshness_status": freshness,
            "availability_status": availability,
            "diagnostic_reason": diag,
            "cpu_percent": _round_opt(max(0.0, min(100.0, cpu_pct)), 1) if cpu_pct is not None else None,
            "cpu_cores": int(round(cpu_cores)) if cpu_cores is not None else None,
            "memory_percent": mem_pct,
            "memory_used_gb": mem_used_gb,
            "memory_available_gb": mem_avail_gb,
            "memory_total_gb": mem_tot_gb,
            "swap_used_gb": swap_used_gb,
            "swap_total_gb": swap_tot_gb,
            "disk_percent": disk_pct,
            "disk_used_gb": disk_used_gb,
            "disk_total_gb": disk_tot_gb,
            "disk_read_bps": _round_opt(disk_r, 1),
            "disk_write_bps": _round_opt(disk_w, 1),
            "net_rx_bps": _round_opt(net_rx, 1),
            "net_tx_bps": _round_opt(net_tx, 1),
            "load_avg": load_avg,
            "uptime_seconds": int(round(uptime_s)) if uptime_s is not None else None,
        }

    def _sample_server_1(self) -> Dict[str, Any]:
        """Synchronous local Server 1 snapshot (preserved for direct compatibility)."""
        now_ts = time.time()
        local = self._sample_local_host_fallback()
        uptime_sec = local.get("uptime_seconds")
        return {
            "server_id": "server-1",
            "server_name": "Verdictum AI — Application Server",
            "logical_hostname": "verdictum-app-01",
            "timestamp": _iso_utc(now_ts),
            "status": "ONLINE",
            "cpu_percent": local["cpu_percent"],
            "memory_percent": local["memory_percent"],
            "memory_used_gb": local["memory_used_gb"],
            "memory_total_gb": local["memory_total_gb"],
            "disk_percent": local["disk_percent"],
            "disk_used_gb": local["disk_used_gb"],
            "disk_total_gb": local["disk_total_gb"],
            "gpu_percent": None,
            "gpu_memory_percent": None,
            "gpu_memory_used_gb": None,
            "gpu_memory_total_gb": None,
            "gpu_temp_c": None,
            "latency_ms": None,
            "active_requests": None,
            "details": {
                "role": "FastAPI Backend, Next.js UI, PostgreSQL, Redis, Prometheus",
                "component": "Verdictum Core",
                "logical_hostname": "verdictum-app-01",
                "legacy_hostname": "verdictum-core-01",
                "cpu_cores": local["cpu_cores"],
                "memory_available_gb": local["memory_available_gb"],
                "swap_used_gb": local["swap_used_gb"],
                "swap_total_gb": local["swap_total_gb"],
                "disk_read_bps": None,
                "disk_write_bps": None,
                "net_rx_bps": None,
                "net_tx_bps": None,
                "load_avg": local["load_avg"],
                "uptime_seconds": uptime_sec,
                "uptime_formatted": self._format_uptime(uptime_sec) if uptime_sec is not None else None,
                "telemetry_source": "local_psutil_fallback",
                "freshness_status": "LIVE",
                "availability_status": "LIVE",
                "environment": getattr(settings, "APP_ENV", "development"),
            },
        }

    async def _sample_server_1_async(self, prom: Optional[PrometheusClient] = None) -> Dict[str, Any]:
        """Collect Server 1 OS metrics from Prometheus (fallback to local psutil) + app health."""
        now_ts = time.time()
        client = prom or self._prometheus_client()
        prom_host: Optional[Dict[str, Any]] = None
        prom_err: Optional[str] = None

        if client.is_configured:
            prom_map, prom_err = await self._query_prometheus_map(
                client, client.host_instant_queries("verdictum-app-01", rate_window="1m")
            )
            if prom_err is None:
                parsed = self._extract_host_from_prometheus(
                    prom_map,
                    stale_seconds=int(getattr(settings, "MONITORING_SERVER1_STALE_SECONDS", 45)),
                    now_ts=now_ts,
                )
                if parsed["cpu_percent"] is not None or parsed["memory_total_gb"] is not None:
                    prom_host = parsed

        app_health = await self._collect_app_health()

        if prom_host is not None:
            host_data = prom_host
            source = "prometheus_node_exporter"
            freshness = prom_host["freshness_status"]
            availability = prom_host["availability_status"]
            sample_ts = prom_host["sample_timestamp"] or _iso_utc(now_ts)
            status = "ONLINE" if availability == "LIVE" else ("DEGRADED" if availability == "STALE" else "OFFLINE")
        else:
            host_data = self._sample_local_host_fallback()
            source = "local_psutil_fallback"
            freshness = "LIVE" if host_data["cpu_percent"] is not None else "UNAVAILABLE"
            availability = freshness
            sample_ts = _iso_utc(now_ts)
            status = "ONLINE"

        uptime_sec = host_data.get("uptime_seconds")
        server_id = "server-1"
        normalized_metrics = {
            "cpu_utilization": make_normalized_metric(
                metric_id="server1.cpu_utilization",
                server_id=server_id,
                value=host_data["cpu_percent"],
                unit="percent",
                source=source,
                sample_timestamp=sample_ts,
                last_success_timestamp=sample_ts if freshness == "LIVE" else None,
                freshness_status=freshness,
                availability_status=availability,
            ),
            "memory_utilization": make_normalized_metric(
                metric_id="server1.memory_utilization",
                server_id=server_id,
                value=host_data["memory_percent"],
                unit="percent",
                source=source,
                sample_timestamp=sample_ts,
                last_success_timestamp=sample_ts if freshness == "LIVE" else None,
                freshness_status=freshness,
                availability_status=availability,
            ),
            "disk_utilization": make_normalized_metric(
                metric_id="server1.disk_utilization",
                server_id=server_id,
                value=host_data["disk_percent"],
                unit="percent",
                source=source,
                sample_timestamp=sample_ts,
                last_success_timestamp=sample_ts if freshness == "LIVE" else None,
                freshness_status=freshness,
                availability_status=availability,
            ),
            "network_rx_bps": make_normalized_metric(
                metric_id="server1.network_rx_bps",
                server_id=server_id,
                value=host_data.get("net_rx_bps"),
                unit="bytes_per_sec",
                source=source,
                sample_timestamp=sample_ts,
                last_success_timestamp=sample_ts if host_data.get("net_rx_bps") is not None else None,
                freshness_status=freshness if host_data.get("net_rx_bps") is not None else "UNAVAILABLE",
                availability_status=availability if host_data.get("net_rx_bps") is not None else "UNAVAILABLE",
                diagnostic_reason=None if host_data.get("net_rx_bps") is not None else "Prometheus node_exporter unavailable",
            ),
            "network_tx_bps": make_normalized_metric(
                metric_id="server1.network_tx_bps",
                server_id=server_id,
                value=host_data.get("net_tx_bps"),
                unit="bytes_per_sec",
                source=source,
                sample_timestamp=sample_ts,
                last_success_timestamp=sample_ts if host_data.get("net_tx_bps") is not None else None,
                freshness_status=freshness if host_data.get("net_tx_bps") is not None else "UNAVAILABLE",
                availability_status=availability if host_data.get("net_tx_bps") is not None else "UNAVAILABLE",
                diagnostic_reason=None if host_data.get("net_tx_bps") is not None else "Prometheus node_exporter unavailable",
            ),
        }

        return {
            "server_id": server_id,
            "server_name": "Verdictum AI — Application Server",
            "logical_hostname": "verdictum-app-01",
            "timestamp": _iso_utc(now_ts),
            "status": status,
            "cpu_percent": host_data["cpu_percent"],
            "memory_percent": host_data["memory_percent"],
            "memory_used_gb": host_data["memory_used_gb"],
            "memory_total_gb": host_data["memory_total_gb"],
            "disk_percent": host_data["disk_percent"],
            "disk_used_gb": host_data["disk_used_gb"],
            "disk_total_gb": host_data["disk_total_gb"],
            "gpu_percent": None,
            "gpu_memory_percent": None,
            "gpu_memory_used_gb": None,
            "gpu_memory_total_gb": None,
            "gpu_temp_c": None,
            "latency_ms": app_health["database"].get("latency_ms"),
            "active_requests": app_health["cache"].get("queue_depth"),
            "details": {
                "role": "FastAPI Backend, Next.js UI, PostgreSQL, Redis, Prometheus",
                "component": "Verdictum Core",
                "logical_hostname": "verdictum-app-01",
                "legacy_hostname": "verdictum-core-01",
                "cpu_cores": host_data.get("cpu_cores"),
                "memory_available_gb": host_data.get("memory_available_gb"),
                "swap_used_gb": host_data.get("swap_used_gb"),
                "swap_total_gb": host_data.get("swap_total_gb"),
                "disk_read_bps": host_data.get("disk_read_bps"),
                "disk_write_bps": host_data.get("disk_write_bps"),
                "net_rx_bps": host_data.get("net_rx_bps"),
                "net_tx_bps": host_data.get("net_tx_bps"),
                "load_avg": host_data.get("load_avg"),
                "uptime_seconds": uptime_sec,
                "uptime_formatted": self._format_uptime(uptime_sec) if uptime_sec is not None else None,
                "telemetry_source": source,
                "prometheus_configured": client.is_configured,
                "prometheus_error": prom_err,
                "freshness_status": freshness,
                "availability_status": availability,
                "application_health": app_health,
                "environment": getattr(settings, "APP_ENV", "development"),
            },
            "normalized_metrics": normalized_metrics,
        }

    async def _sample_server_2(self, prom: Optional[PrometheusClient] = None) -> Dict[str, Any]:
        """
        Probe and collect Server 2 host, native NVIDIA GPU, and vLLM inference metrics.
        Honest telemetry: never fabricates CPU/RAM/VRAM/GPU numbers when unavailable,
        and never classifies stale textfile metrics as live GPU telemetry.
        """
        now_ts = time.time()
        from app.services.llm_config_service import LLMConfigService

        LLMConfigService.sync_runtime_settings()
        parsed_llm = LLMConfigService.parse_llm_url(settings.LOCAL_LLM_BASE_URL)
        base_url = parsed_llm["base_url"]
        root_url = base_url[:-3] if base_url.endswith("/v1") else base_url
        auth_headers = {"Authorization": f"Bearer {settings.LOCAL_LLM_API_KEY}"}
        mock_endpoint = is_mock_http_endpoint(base_url=base_url)

        status = "OFFLINE"
        latency_ms: Optional[float] = None
        discovered_model: Optional[str] = None
        active_requests: Optional[int] = None
        waiting_requests: Optional[int] = None
        kv_cache_usage_percent: Optional[float] = None
        metrics_available = False
        telemetry_source = "health_probe_only"
        vllm_metrics_dict: Dict[str, Any] = {}

        # GPU hardware fields
        gpu_percent: Optional[float] = None
        gpu_memory_percent: Optional[float] = None
        gpu_memory_used_gb: Optional[float] = None
        gpu_memory_total_gb: Optional[float] = None
        gpu_memory_free_gb: Optional[float] = None
        gpu_temp_c: Optional[float] = None
        gpu_power_watts: Optional[float] = None
        gpu_power_limit_watts: Optional[float] = None
        gpu_name: Optional[str] = None
        gpu_uuid: Optional[str] = None
        gpu_index: Optional[str] = None
        gpu_driver_version: Optional[str] = None
        gpu_clock_graphics_mhz: Optional[float] = None
        gpu_clock_memory_mhz: Optional[float] = None
        gpu_ecc_corrected: Optional[int] = None
        gpu_ecc_uncorrected: Optional[int] = None
        gpu_pstate: Optional[int] = None
        gpu_last_success_iso: Optional[str] = None
        gpu_sample_iso: Optional[str] = None
        gpu_freshness_status = "UNAVAILABLE"
        gpu_availability_status = "UNAVAILABLE"
        gpu_diag_reason: Optional[str] = None
        hardware_telemetry_available = False

        # Host OS fields from Prometheus Node Exporter
        cpu_percent: Optional[float] = None
        cpu_cores: Optional[int] = None
        memory_percent: Optional[float] = None
        memory_used_gb: Optional[float] = None
        memory_available_gb: Optional[float] = None
        memory_total_gb: Optional[float] = None
        disk_percent: Optional[float] = None
        disk_used_gb: Optional[float] = None
        disk_total_gb: Optional[float] = None
        disk_read_bps: Optional[float] = None
        disk_write_bps: Optional[float] = None
        net_rx_bps: Optional[float] = None
        net_tx_bps: Optional[float] = None
        load_avg: Optional[List[float]] = None
        uptime_seconds: Optional[int] = None
        host_freshness_status = "UNAVAILABLE"
        host_availability_status = "UNAVAILABLE"
        host_telemetry_available = False

        # vLLM Prometheus rate/histogram fields
        ttft_p50_ms: Optional[float] = None
        ttft_p95_ms: Optional[float] = None
        e2e_latency_p95_ms: Optional[float] = None

        details: Dict[str, Any] = {
            "role": "HTTP Test/Mock Endpoint (Non-GPU)" if mock_endpoint else "Local LLM Inference Engine (vLLM)",
            "model_name": settings.LOCAL_LLM_MODEL_NAME,
            "discovered_model_name": None,
            "engine": "Mock OpenAI-Compatible HTTP" if mock_endpoint else "vLLM / PyTorch CUDA",
            "metrics_available": False,
            "hardware_telemetry_available": False,
            "host_telemetry_available": False,
            "telemetry_source": "health_probe_only",
            "kv_cache_usage_percent": None,
            "waiting_requests": None,
            "health_check_latency_ms": None,
            "inference_latency_ms": None,
            "configured_provider": "OPENAI_COMPATIBLE",
        }

        probe_timeout = httpx.Timeout(connect=4.0, read=6.0, write=5.0, pool=4.0)
        try:
            async with httpx.AsyncClient(timeout=probe_timeout) as client:
                t0 = time.perf_counter()
                models_res = None
                try:
                    models_res = await client.get(f"{base_url}/models", headers=auth_headers)
                except Exception as models_exc:
                    details["models_error"] = str(models_exc)

                if models_res is not None and models_res.status_code == 200:
                    latency_ms = round((time.perf_counter() - t0) * 1000, 1)
                    status = "ONLINE"
                    details.pop("error", None)
                    try:
                        m_payload = models_res.json()
                        models_list = [
                            m.get("id") for m in (m_payload.get("data") or []) if isinstance(m, dict) and m.get("id")
                        ]
                        if models_list:
                            discovered_model = str(models_list[0])
                            details["discovered_model_name"] = discovered_model
                            details["models_reported"] = models_list
                    except Exception:
                        pass
                else:
                    health_res = await client.get(f"{root_url}/health", headers=auth_headers)
                    latency_ms = round((time.perf_counter() - t0) * 1000, 1)
                    if health_res.status_code == 200:
                        status = "ONLINE"
                        details.pop("error", None)
                    else:
                        code = models_res.status_code if models_res is not None else health_res.status_code
                        status = "DEGRADED"
                        details["error"] = f"HTTP {code}"

                details["health_check_latency_ms"] = latency_ms

                if status == "ONLINE":
                    try:
                        metrics_res = await client.get(f"{root_url}/metrics", headers=auth_headers, timeout=2.5)
                        if metrics_res.status_code == 200:
                            parsed_metrics = self._parse_vllm_metrics(metrics_res.text)
                            if parsed_metrics:
                                metrics_available = True
                                telemetry_source = "vllm_prometheus"
                                vllm_metrics_dict = parsed_metrics
                                active_requests = parsed_metrics.get("active_requests", 0)
                                waiting_requests = parsed_metrics.get("waiting_requests", 0)
                                kv_cache_usage_percent = parsed_metrics.get("kv_cache_usage_percent")
                                details["vllm_metrics"] = parsed_metrics
                                details["kv_cache_usage_percent"] = kv_cache_usage_percent
                                details["waiting_requests"] = waiting_requests
                                if not mock_endpoint and parsed_metrics.get("hardware_telemetry_present"):
                                    hardware_telemetry_available = True
                                    gpu_freshness_status = "LIVE"
                                    gpu_availability_status = "LIVE"
                                    telemetry_source = parsed_metrics.get("hardware_source", "dcgm_nvml_prometheus")
                                    gpu_percent = parsed_metrics.get("hw_gpu_percent")
                                    gpu_memory_used_gb = parsed_metrics.get("hw_vram_used_gb")
                                    gpu_memory_total_gb = parsed_metrics.get("hw_vram_total_gb")
                                    gpu_memory_percent = parsed_metrics.get("hw_vram_percent")
                                    gpu_temp_c = parsed_metrics.get("hw_temp_c")
                    except Exception:
                        pass

                    # Optional explicit GPU exporter URL (legacy fallback)
                    hw_url = str(getattr(settings, "LOCAL_LLM_GPU_TELEMETRY_URL", "") or "").strip()
                    if hw_url and not mock_endpoint and not hardware_telemetry_available:
                        try:
                            hw_res = await client.get(hw_url, headers=auth_headers, timeout=2.5)
                            if hw_res.status_code == 200:
                                parsed_hw = self._parse_vllm_metrics(hw_res.text)
                                if not parsed_hw.get("hardware_telemetry_present"):
                                    try:
                                        hw_json = hw_res.json()
                                        if isinstance(hw_json, dict) and hw_json.get("memory_total_gb"):
                                            parsed_hw = {
                                                "hardware_telemetry_present": True,
                                                "hardware_source": hw_json.get("source", "nvidia_smi_json"),
                                                "hw_gpu_percent": hw_json.get("gpu_utilization_percent"),
                                                "hw_vram_used_gb": hw_json.get("memory_used_gb"),
                                                "hw_vram_total_gb": hw_json.get("memory_total_gb"),
                                                "hw_vram_percent": hw_json.get("memory_percent"),
                                                "hw_temp_c": hw_json.get("temperature_c"),
                                            }
                                    except Exception:
                                        pass
                                if parsed_hw.get("hardware_telemetry_present"):
                                    hardware_telemetry_available = True
                                    gpu_freshness_status = "LIVE"
                                    gpu_availability_status = "LIVE"
                                    telemetry_source = parsed_hw.get("hardware_source", "gpu_exporter")
                                    gpu_percent = parsed_hw.get("hw_gpu_percent")
                                    gpu_memory_used_gb = parsed_hw.get("hw_vram_used_gb")
                                    gpu_memory_total_gb = parsed_hw.get("hw_vram_total_gb")
                                    gpu_memory_percent = parsed_hw.get("hw_vram_percent")
                                    gpu_temp_c = parsed_hw.get("hw_temp_c")
                        except Exception:
                            pass
        except Exception as e:
            status = "OFFLINE"
            latency_ms = None
            details["error"] = str(e)

        # Query central Prometheus for Server 2 host, native GPU, and vLLM rate metrics
        # Never bypass HTTP_MOCK isolation in tests.
        prom_client = prom or self._prometheus_client()
        if prom_client.is_configured and not mock_endpoint:
            host_q = prom_client.host_instant_queries("verdictum-cortex-01", rate_window="1m")
            gpu_q = prom_client.gpu_instant_queries("verdictum-cortex-01")
            vllm_q = prom_client.vllm_instant_queries("verdictum-cortex-01")

            (host_map, host_err), (gpu_map, gpu_err), (vllm_map, vllm_err) = await asyncio.gather(
                self._query_prometheus_map(prom_client, host_q),
                self._query_prometheus_map(prom_client, gpu_q),
                self._query_prometheus_map(prom_client, vllm_q),
            )

            if host_err is None:
                parsed_s2_host = self._extract_host_from_prometheus(
                    host_map,
                    stale_seconds=int(getattr(settings, "MONITORING_SERVER2_STALE_SECONDS", 15)),
                    now_ts=now_ts,
                )
                host_freshness_status = parsed_s2_host["freshness_status"]
                host_availability_status = parsed_s2_host["availability_status"]
                if parsed_s2_host["cpu_percent"] is not None or parsed_s2_host["memory_total_gb"] is not None:
                    host_telemetry_available = parsed_s2_host["availability_status"] in ("LIVE", "STALE")
                    cpu_percent = parsed_s2_host["cpu_percent"]
                    cpu_cores = parsed_s2_host["cpu_cores"]
                    memory_percent = parsed_s2_host["memory_percent"]
                    memory_used_gb = parsed_s2_host["memory_used_gb"]
                    memory_available_gb = parsed_s2_host["memory_available_gb"]
                    memory_total_gb = parsed_s2_host["memory_total_gb"]
                    disk_percent = parsed_s2_host["disk_percent"]
                    disk_used_gb = parsed_s2_host["disk_used_gb"]
                    disk_total_gb = parsed_s2_host["disk_total_gb"]
                    disk_read_bps = parsed_s2_host["disk_read_bps"]
                    disk_write_bps = parsed_s2_host["disk_write_bps"]
                    net_rx_bps = parsed_s2_host["net_rx_bps"]
                    net_tx_bps = parsed_s2_host["net_tx_bps"]
                    load_avg = parsed_s2_host["load_avg"]
                    uptime_seconds = parsed_s2_host["uptime_seconds"]
            else:
                details["prometheus_host_error"] = host_err

            if gpu_err is None:
                up_val, _, _ = self._first_scalar(host_map, "up") if host_err is None else (None, None, {})
                exporter_up = (up_val == 1.0) if up_val is not None else None
                coll_succ, coll_ts, _ = self._first_scalar(gpu_map, "gpu_collection_success")
                last_succ_ts, _, _ = self._first_scalar(gpu_map, "gpu_last_success_ts")
                collection_ok = (coll_succ == 1.0) if coll_succ is not None else None

                gpu_freshness_status, gpu_availability_status, gpu_diag_reason = assess_freshness(
                    exporter_up=exporter_up,
                    last_success_ts=last_succ_ts,
                    stale_threshold_seconds=int(getattr(settings, "MONITORING_GPU_STALE_SECONDS", 15)),
                    now_ts=now_ts,
                    collection_success=collection_ok,
                )
                gpu_last_success_iso = _iso_utc(last_succ_ts) if last_succ_ts and last_succ_ts > 0 else None
                gpu_sample_iso = _iso_utc(coll_ts) if coll_ts else None

                _, _, info_labels = self._first_scalar(gpu_map, "gpu_info")
                if info_labels:
                    gpu_name = info_labels.get("gpu_name") or None
                    gpu_uuid = info_labels.get("gpu_uuid") or None
                    gpu_index = info_labels.get("gpu_index") or None
                    gpu_driver_version = info_labels.get("driver_version") or None

                util_ratio, _, _ = self._first_scalar(gpu_map, "gpu_utilization_ratio")
                mem_used_b, _, _ = self._first_scalar(gpu_map, "gpu_mem_used_bytes")
                mem_total_b, _, _ = self._first_scalar(gpu_map, "gpu_mem_total_bytes")
                mem_free_b, _, _ = self._first_scalar(gpu_map, "gpu_mem_free_bytes")
                temp_val, _, _ = self._first_scalar(gpu_map, "gpu_temp_c")
                pwr_val, _, _ = self._first_scalar(gpu_map, "gpu_power_watts")
                pwr_lim_val, _, _ = self._first_scalar(gpu_map, "gpu_power_limit_watts")
                clk_gfx_hz, _, _ = self._first_scalar(gpu_map, "gpu_clock_graphics_hz")
                clk_mem_hz, _, _ = self._first_scalar(gpu_map, "gpu_clock_memory_hz")
                ecc_c, _, _ = self._first_scalar(gpu_map, "gpu_ecc_corrected")
                ecc_u, _, _ = self._first_scalar(gpu_map, "gpu_ecc_uncorrected")
                pstate_val, _, _ = self._first_scalar(gpu_map, "gpu_pstate")

                if gpu_freshness_status in ("LIVE", "STALE") and (
                    util_ratio is not None or mem_total_b is not None
                ):
                    gpu_percent = round(max(0.0, min(100.0, util_ratio * 100.0)), 1) if util_ratio is not None else None
                    if mem_used_b is not None and mem_total_b is not None and mem_total_b > 0:
                        gpu_memory_used_gb = round(mem_used_b / BYTES_PER_GIB, 2)
                        gpu_memory_total_gb = round(mem_total_b / BYTES_PER_GIB, 2)
                        gpu_memory_free_gb = (
                            round(mem_free_b / BYTES_PER_GIB, 2)
                            if mem_free_b is not None
                            else round(max(0.0, mem_total_b - mem_used_b) / BYTES_PER_GIB, 2)
                        )
                        gpu_memory_percent = round((mem_used_b / mem_total_b) * 100.0, 1)
                    gpu_temp_c = _round_opt(temp_val, 1)
                    gpu_power_watts = _round_opt(pwr_val, 1)
                    gpu_power_limit_watts = _round_opt(pwr_lim_val, 1)
                    gpu_clock_graphics_mhz = _round_opt(clk_gfx_hz / 1_000_000.0, 0) if clk_gfx_hz is not None else None
                    gpu_clock_memory_mhz = _round_opt(clk_mem_hz / 1_000_000.0, 0) if clk_mem_hz is not None else None
                    gpu_ecc_corrected = int(round(ecc_c)) if ecc_c is not None else None
                    gpu_ecc_uncorrected = int(round(ecc_u)) if ecc_u is not None else None
                    gpu_pstate = int(round(pstate_val)) if pstate_val is not None else None

                if gpu_freshness_status == "LIVE" and (gpu_percent is not None or gpu_memory_total_gb is not None):
                    hardware_telemetry_available = True
                    telemetry_source = "prometheus_nvidia_textfile" + ("+vllm" if metrics_available else "")
                elif metrics_available:
                    telemetry_source = "vllm_prometheus"
            else:
                details["prometheus_gpu_error"] = gpu_err

            if vllm_err is None:
                gen_tps, _, _ = self._first_scalar(vllm_map, "gen_tps")
                prompt_tps, _, _ = self._first_scalar(vllm_map, "prompt_tps")
                t50, _, _ = self._first_scalar(vllm_map, "ttft_p50_s")
                t95, _, _ = self._first_scalar(vllm_map, "ttft_p95_s")
                e95, _, _ = self._first_scalar(vllm_map, "e2e_p95_s")
                if gen_tps is not None:
                    vllm_metrics_dict["tokens_per_second"] = round(gen_tps, 1)
                if prompt_tps is not None:
                    vllm_metrics_dict["prompt_tokens_per_second"] = round(prompt_tps, 1)
                if t50 is not None:
                    ttft_p50_ms = round(t50 * 1000.0, 1)
                if t95 is not None:
                    ttft_p95_ms = round(t95 * 1000.0, 1)
                if e95 is not None:
                    e2e_latency_p95_ms = round(e95 * 1000.0, 1)
                if vllm_metrics_dict:
                    details["vllm_metrics"] = vllm_metrics_dict

        prov = classify_endpoint_status(
            is_healthy=(status == "ONLINE"),
            raw_status=status,
            base_url=base_url,
            metrics_available=metrics_available,
            hardware_telemetry_available=hardware_telemetry_available,
            configured_provider="OPENAI_COMPATIBLE",
        )

        effective_model = discovered_model or settings.LOCAL_LLM_MODEL_NAME
        details["model_name"] = effective_model
        details["configured_model_name"] = settings.LOCAL_LLM_MODEL_NAME
        details["metrics_available"] = metrics_available
        details["hardware_telemetry_available"] = hardware_telemetry_available
        details["host_telemetry_available"] = host_telemetry_available
        details["telemetry_source"] = telemetry_source
        details["endpoint_provenance"] = prov["endpoint_provenance"]
        details["current_s2_health"] = prov["current_s2_health"]
        details["gpu_telemetry_verified"] = prov["gpu_telemetry_verified"]
        details["test_environment"] = prov["test_environment"]
        details["logical_hostname"] = "verdictum-cortex-01"
        details["component"] = "Verdictum Cortex"
        details["inference_latency_ms"] = e2e_latency_p95_ms
        details["ttft_p50_ms"] = ttft_p50_ms
        details["ttft_p95_ms"] = ttft_p95_ms
        details["e2e_latency_p95_ms"] = e2e_latency_p95_ms
        details["gpu_name"] = gpu_name
        details["gpu_uuid"] = gpu_uuid
        details["gpu_index"] = gpu_index
        details["gpu_driver_version"] = gpu_driver_version
        details["gpu_memory_free_gb"] = gpu_memory_free_gb
        details["gpu_power_watts"] = gpu_power_watts
        details["gpu_power_limit_watts"] = gpu_power_limit_watts
        details["gpu_clock_graphics_mhz"] = gpu_clock_graphics_mhz
        details["gpu_clock_memory_mhz"] = gpu_clock_memory_mhz
        details["gpu_ecc_corrected"] = gpu_ecc_corrected
        details["gpu_ecc_uncorrected"] = gpu_ecc_uncorrected
        details["gpu_pstate"] = gpu_pstate
        details["gpu_freshness_status"] = gpu_freshness_status
        details["gpu_availability_status"] = gpu_availability_status
        details["gpu_diagnostic_reason"] = gpu_diag_reason
        details["gpu_last_success_timestamp"] = gpu_last_success_iso
        details["gpu_sample_timestamp"] = gpu_sample_iso
        details["host_freshness_status"] = host_freshness_status
        details["host_availability_status"] = host_availability_status
        details["cpu_cores"] = cpu_cores
        details["memory_available_gb"] = memory_available_gb
        details["disk_read_bps"] = disk_read_bps
        details["disk_write_bps"] = disk_write_bps
        details["net_rx_bps"] = net_rx_bps
        details["net_tx_bps"] = net_tx_bps
        details["load_avg"] = load_avg
        details["uptime_seconds"] = uptime_seconds
        details["uptime_formatted"] = self._format_uptime(uptime_seconds) if uptime_seconds is not None else None

        server_id = "server-2"
        now_iso = _iso_utc(now_ts)
        normalized_metrics = {
            "gpu_compute_utilization": make_normalized_metric(
                metric_id="server2.gpu_compute_utilization",
                server_id=server_id,
                value=gpu_percent,
                unit="percent",
                source="nvidia_smi_textfile" if gpu_percent is not None else "unavailable",
                sample_timestamp=gpu_sample_iso,
                last_success_timestamp=gpu_last_success_iso,
                freshness_status=gpu_freshness_status,
                availability_status=gpu_availability_status,
                diagnostic_reason=gpu_diag_reason,
            ),
            "gpu_vram_used_gb": make_normalized_metric(
                metric_id="server2.gpu_vram_used_gb",
                server_id=server_id,
                value=gpu_memory_used_gb,
                unit="GiB",
                source="nvidia_smi_textfile" if gpu_memory_used_gb is not None else "unavailable",
                sample_timestamp=gpu_sample_iso,
                last_success_timestamp=gpu_last_success_iso,
                freshness_status=gpu_freshness_status,
                availability_status=gpu_availability_status,
                diagnostic_reason=gpu_diag_reason,
            ),
            "gpu_temperature_c": make_normalized_metric(
                metric_id="server2.gpu_temperature_c",
                server_id=server_id,
                value=gpu_temp_c,
                unit="celsius",
                source="nvidia_smi_textfile" if gpu_temp_c is not None else "unavailable",
                sample_timestamp=gpu_sample_iso,
                last_success_timestamp=gpu_last_success_iso,
                freshness_status=gpu_freshness_status,
                availability_status=gpu_availability_status,
                diagnostic_reason=gpu_diag_reason,
            ),
            "gpu_power_watts": make_normalized_metric(
                metric_id="server2.gpu_power_watts",
                server_id=server_id,
                value=gpu_power_watts,
                unit="watts",
                source="nvidia_smi_textfile" if gpu_power_watts is not None else "unavailable",
                sample_timestamp=gpu_sample_iso,
                last_success_timestamp=gpu_last_success_iso,
                freshness_status=gpu_freshness_status,
                availability_status=gpu_availability_status,
                diagnostic_reason=gpu_diag_reason,
            ),
            "vllm_kv_cache_percent": make_normalized_metric(
                metric_id="server2.vllm_kv_cache_percent",
                server_id=server_id,
                value=kv_cache_usage_percent,
                unit="percent",
                source="vllm_metrics" if kv_cache_usage_percent is not None else "unavailable",
                sample_timestamp=now_iso if kv_cache_usage_percent is not None else None,
                last_success_timestamp=now_iso if metrics_available else None,
                freshness_status="LIVE" if metrics_available else ("OFFLINE" if status == "OFFLINE" else "UNAVAILABLE"),
                availability_status="LIVE" if metrics_available else ("OFFLINE" if status == "OFFLINE" else "UNAVAILABLE"),
            ),
            "host_cpu_utilization": make_normalized_metric(
                metric_id="server2.host_cpu_utilization",
                server_id=server_id,
                value=cpu_percent,
                unit="percent",
                source="prometheus_node_exporter" if cpu_percent is not None else "unavailable",
                sample_timestamp=now_iso if cpu_percent is not None else None,
                last_success_timestamp=now_iso if host_freshness_status == "LIVE" else None,
                freshness_status=host_freshness_status,
                availability_status=host_availability_status,
            ),
        }

        return {
            "server_id": server_id,
            "server_name": "Mock HTTP Endpoint (Non-GPU Test Target)" if mock_endpoint else "Verdictum Cortex (AI Inference Engine)",
            "logical_hostname": "verdictum-cortex-01",
            "timestamp": now_iso,
            "status": status,
            "cpu_percent": cpu_percent,
            "memory_percent": memory_percent,
            "memory_used_gb": memory_used_gb,
            "memory_total_gb": memory_total_gb,
            "disk_percent": disk_percent,
            "disk_used_gb": disk_used_gb,
            "disk_total_gb": disk_total_gb,
            "gpu_percent": gpu_percent,
            "gpu_memory_percent": gpu_memory_percent,
            "gpu_memory_used_gb": gpu_memory_used_gb,
            "gpu_memory_total_gb": gpu_memory_total_gb,
            "gpu_temp_c": gpu_temp_c,
            "latency_ms": latency_ms,
            "active_requests": active_requests,
            "details": details,
            "normalized_metrics": normalized_metrics,
        }

    def _parse_vllm_metrics(self, raw_text: str) -> Dict[str, Any]:
        """Extract authentic vLLM queue/KV metrics and optional real DCGM/NVML/Verdictum hardware gauges."""
        res: Dict[str, Any] = {}
        dcgm_used_mb: Optional[float] = None
        dcgm_free_mb: Optional[float] = None
        nvml_used_bytes: Optional[float] = None
        nvml_total_bytes: Optional[float] = None

        for line in raw_text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            metric_name = line.split("{")[0].split()[0]
            try:
                val = float(line.split()[-1])
            except Exception:
                continue

            if (
                "vllm:gpu_cache_usage_factor" in metric_name
                or "vllm:gpu_cache_usage_perc" in metric_name
                or "vllm:kv_cache_usage_perc" in metric_name
            ):
                res["gpu_cache_usage"] = val
                res["kv_cache_usage_percent"] = round(val * 100.0, 1) if val <= 1.0 else round(val, 1)
            elif "vllm:num_requests_running" in metric_name:
                res["active_requests"] = int(val)
            elif "vllm:num_requests_waiting" in metric_name:
                res["waiting_requests"] = int(val)
            elif "vllm:avg_generation_throughput_tok_per_s" in metric_name:
                res["tokens_per_second"] = round(val, 1)
            elif "vllm:avg_prompt_throughput_tok_per_s" in metric_name:
                res["prompt_tokens_per_second"] = round(val, 1)
            elif metric_name == "DCGM_FI_DEV_GPU_UTIL":
                res["hw_gpu_percent"] = round(val, 1)
                res["hardware_telemetry_present"] = True
                res["hardware_source"] = "dcgm_exporter"
            elif metric_name == "DCGM_FI_DEV_GPU_TEMP":
                res["hw_temp_c"] = round(val, 1)
            elif metric_name == "DCGM_FI_DEV_FB_USED":
                dcgm_used_mb = val
            elif metric_name == "DCGM_FI_DEV_FB_FREE":
                dcgm_free_mb = val
            elif metric_name in ("nvidia_smi_utilization_gpu_ratio", "verdictum_gpu_utilization_ratio"):
                res["hw_gpu_percent"] = round(val * 100.0, 1) if val <= 1.0 else round(val, 1)
                res["hardware_telemetry_present"] = True
                res["hardware_source"] = "nvidia_smi_exporter"
            elif metric_name in ("nvidia_smi_temperature_gpu", "verdictum_gpu_temperature_celsius"):
                res["hw_temp_c"] = round(val, 1)
            elif metric_name in ("nvidia_smi_memory_used_bytes", "verdictum_gpu_memory_used_bytes"):
                nvml_used_bytes = val
            elif metric_name in ("nvidia_smi_memory_total_bytes", "verdictum_gpu_memory_total_bytes"):
                nvml_total_bytes = val

        if dcgm_used_mb is not None and dcgm_free_mb is not None and (dcgm_used_mb + dcgm_free_mb) > 0:
            total_mb = dcgm_used_mb + dcgm_free_mb
            res["hw_vram_used_gb"] = round(dcgm_used_mb / 1024.0, 2)
            res["hw_vram_total_gb"] = round(total_mb / 1024.0, 2)
            res["hw_vram_percent"] = round((dcgm_used_mb / total_mb) * 100.0, 1)
            res["hardware_telemetry_present"] = True
            res.setdefault("hardware_source", "dcgm_exporter")
        elif nvml_used_bytes is not None and nvml_total_bytes is not None and nvml_total_bytes > 0:
            res["hw_vram_used_gb"] = round(nvml_used_bytes / BYTES_PER_GIB, 2)
            res["hw_vram_total_gb"] = round(nvml_total_bytes / BYTES_PER_GIB, 2)
            res["hw_vram_percent"] = round((nvml_used_bytes / nvml_total_bytes) * 100.0, 1)
            res["hardware_telemetry_present"] = True
            res.setdefault("hardware_source", "nvidia_smi_exporter")

        return res

    def _format_uptime(self, seconds: int) -> str:
        days = seconds // 86400
        hours = (seconds % 86400) // 3600
        mins = (seconds % 3600) // 60
        if days > 0:
            return f"{days}d {hours}h {mins}m"
        return f"{hours}h {mins}m"

    async def get_live_metrics(self, *, bypass_cache: bool = False) -> Dict[str, Any]:
        """Fetch live utilization status for both Server 1 and Server 2 with coalescing."""
        from app.services.llm_config_service import LLMConfigService
        LLMConfigService.sync_runtime_settings()
        is_test_env = getattr(settings, "APP_ENV", "development").lower() in ("testing", "test")
        ttl = 0.0 if (bypass_cache or is_test_env) else float(
            getattr(settings, "MONITORING_LIVE_CACHE_TTL_SECONDS", 4.0)
        )
        cache_key = CacheService.build_key(
            "vim:live",
            getattr(settings, "PROMETHEUS_BASE_URL", ""),
            getattr(settings, "LOCAL_LLM_BASE_URL", ""),
            getattr(settings, "LOCAL_LLM_PROVENANCE", ""),
            getattr(settings, "TEST_ENVIRONMENT_ID", ""),
        )

        async def _load() -> Dict[str, Any]:
            prom = self._prometheus_client()
            s1, s2 = await asyncio.gather(
                self._sample_server_1_async(prom),
                self._sample_server_2(prom),
            )

            # Only persist fallback SQL snapshots when Prometheus is not configured,
            # so time-series samples are never duplicated into PostgreSQL.
            if self.db is not None and not prom.is_configured:
                await self._maybe_record_snapshot([s1, s2])

            system_health, system_health_reason = compute_overall_infrastructure_status(
                s1,
                s2,
                prom_configured=prom.is_configured,
            )
            prom_reachable = bool(
                prom.is_configured
                and not (s1.get("details") or {}).get("prometheus_error")
                and (s1.get("details") or {}).get("telemetry_source") == "prometheus_node_exporter"
            )

            return {
                "timestamp": _iso_utc(),
                "server_1": s1,
                "server_2": s2,
                "system_health": system_health,
                "system_health_reason": system_health_reason,
                "prometheus_configured": prom.is_configured,
                "prometheus_reachable": prom_reachable,
            }

        return await self._coalesced(cache_key, ttl, _load)

    @staticmethod
    def _coerce_naive_utc_datetime(ts_value: Any) -> datetime:
        """Converts ISO timestamps or aware datetimes into naive UTC datetime for DateTime columns."""
        if isinstance(ts_value, datetime):
            if ts_value.tzinfo is not None:
                return ts_value.astimezone(timezone.utc).replace(tzinfo=None)
            return ts_value
        if isinstance(ts_value, str) and ts_value.strip():
            cleaned = ts_value.strip()
            if cleaned.endswith("Z"):
                cleaned = cleaned[:-1] + "+00:00"
            try:
                parsed = datetime.fromisoformat(cleaned)
                if parsed.tzinfo is not None:
                    return parsed.astimezone(timezone.utc).replace(tzinfo=None)
                return parsed
            except ValueError:
                pass
        return utc_now()

    async def _maybe_record_snapshot(self, samples: List[Dict[str, Any]]):
        """Record sample if last sample in DB is older than 45s (legacy non-Prometheus mode only)."""
        try:
            query = select(SystemServerSample).order_by(desc(SystemServerSample.timestamp)).limit(1)
            result = await self.db.execute(query)
            latest = result.scalars().first()

            now = utc_now()
            if latest and (now - latest.timestamp).total_seconds() < 45.0:
                return

            for s in samples:
                record = SystemServerSample(
                    server_id=s["server_id"],
                    server_name=s["server_name"],
                    timestamp=self._coerce_naive_utc_datetime(s.get("timestamp")),
                    status=s["status"],
                    cpu_percent=float(s["cpu_percent"]) if s.get("cpu_percent") is not None else 0.0,
                    memory_percent=float(s["memory_percent"]) if s.get("memory_percent") is not None else 0.0,
                    memory_used_gb=float(s["memory_used_gb"]) if s.get("memory_used_gb") is not None else 0.0,
                    memory_total_gb=float(s["memory_total_gb"]) if s.get("memory_total_gb") is not None else 0.0,
                    disk_percent=s.get("disk_percent"),
                    disk_used_gb=s.get("disk_used_gb"),
                    disk_total_gb=s.get("disk_total_gb"),
                    gpu_percent=s.get("gpu_percent"),
                    gpu_memory_percent=s.get("gpu_memory_percent"),
                    gpu_memory_used_gb=s.get("gpu_memory_used_gb"),
                    gpu_memory_total_gb=s.get("gpu_memory_total_gb"),
                    gpu_temp_c=s.get("gpu_temp_c"),
                    latency_ms=s.get("latency_ms"),
                    active_requests=s.get("active_requests"),
                    details=s.get("details", {}),
                )
                self.db.add(record)

            await self.db.commit()
        except Exception as e:
            logger.warning(f"Failed to record system metrics snapshot: {e}")
            try:
                await self.db.rollback()
            except Exception:
                pass

    @staticmethod
    def _calc_stats(series: List[Dict[str, Any]], field: str) -> Dict[str, Any]:
        vals = [pt[field] for pt in series if pt.get(field) is not None]
        if not vals:
            return {"avg": None, "max": None, "min": None, "latest": None, "sample_count": 0}
        return {
            "avg": round(sum(vals) / len(vals), 1),
            "max": round(max(vals), 1),
            "min": round(min(vals), 1),
            "latest": round(vals[-1], 1),
            "sample_count": len(vals),
        }

    async def _query_prometheus_history(
        self,
        prom: PrometheusClient,
        window: str,
        step_seconds: int,
    ) -> Optional[Dict[str, Any]]:
        duration_sec, _ = WINDOW_RESOLUTION_MAP[window]
        end_ts = time.time()
        start_ts = end_ts - duration_sec
        bounded_step = compute_bounded_step(duration_sec, step_seconds)

        range_queries = prom.history_range_queries()
        keys = list(range_queries.keys())
        tasks = [
            prom.query_range(range_queries[k], start_ts, end_ts, bounded_step)
            for k in keys
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        series_by_key: Dict[str, Dict[int, float]] = {}
        all_timestamps: set[int] = set()
        success_count = 0

        for key, res in zip(keys, results):
            ts_map: Dict[int, float] = {}
            if not isinstance(res, Exception):
                success_count += 1
                if res:
                    for ts_val, num_val in res[0].get("values") or []:
                        ts_bucket = int(round(ts_val))
                        ts_map[ts_bucket] = num_val
                        all_timestamps.add(ts_bucket)
            series_by_key[key] = ts_map

        if success_count == 0:
            return None

        sorted_ts = sorted(all_timestamps)
        if not sorted_ts:
            return {
                "window": window,
                "resolution_seconds": bounded_step,
                "prometheus_available": True,
                "available_range_start": None,
                "available_range_end": None,
                "retention_days_configured": int(getattr(settings, "PROMETHEUS_RETENTION_DAYS", 30)),
                "cutoff": _iso_utc(start_ts),
                "server_1_series": [],
                "server_2_series": [],
                "stats": self._build_history_stats([], []),
            }

        s1_series: List[Dict[str, Any]] = []
        s2_series: List[Dict[str, Any]] = []

        for ts_bucket in sorted_ts:
            dt_utc = datetime.fromtimestamp(ts_bucket, tz=timezone.utc)
            iso_ts = dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
            label = dt_utc.strftime("%H:%M" if window in ("1h", "6h", "24h") else "%m/%d %H:%M")

            s1_cpu = series_by_key["s1_cpu_pct"].get(ts_bucket)
            s1_ram = series_by_key["s1_ram_pct"].get(ts_bucket)
            s1_disk = series_by_key["s1_disk_pct"].get(ts_bucket)
            s1_rx = series_by_key["s1_net_rx_bps"].get(ts_bucket)
            s1_tx = series_by_key["s1_net_tx_bps"].get(ts_bucket)

            s1_series.append({
                "timestamp": iso_ts,
                "time_label": label,
                "cpu_percent": _round_opt(max(0.0, min(100.0, s1_cpu)), 1) if s1_cpu is not None else None,
                "memory_percent": _round_opt(max(0.0, min(100.0, s1_ram)), 1) if s1_ram is not None else None,
                "memory_used_gb": None,
                "memory_total_gb": None,
                "disk_percent": _round_opt(max(0.0, min(100.0, s1_disk)), 1) if s1_disk is not None else None,
                "net_rx_bps": _round_opt(s1_rx, 1),
                "net_tx_bps": _round_opt(s1_tx, 1),
                "status": "ONLINE" if (s1_cpu is not None or s1_ram is not None) else "UNAVAILABLE",
                "gpu_percent": None,
                "gpu_memory_percent": None,
                "gpu_memory_used_gb": None,
                "gpu_temp_c": None,
                "gpu_power_watts": None,
                "latency_ms": None,
                "active_requests": None,
            })

            s2_cpu = series_by_key["s2_cpu_pct"].get(ts_bucket)
            s2_ram = series_by_key["s2_ram_pct"].get(ts_bucket)
            s2_disk = series_by_key["s2_disk_pct"].get(ts_bucket)
            s2_rx = series_by_key["s2_net_rx_bps"].get(ts_bucket)
            s2_tx = series_by_key["s2_net_tx_bps"].get(ts_bucket)
            s2_gpu = series_by_key["s2_gpu_pct"].get(ts_bucket)
            s2_vram = series_by_key["s2_vram_pct"].get(ts_bucket)
            s2_temp = series_by_key["s2_gpu_temp_c"].get(ts_bucket)
            s2_pwr = series_by_key["s2_gpu_power_w"].get(ts_bucket)
            s2_kv_raw = series_by_key["s2_kv_cache_pct"].get(ts_bucket)
            s2_kv = (s2_kv_raw / 100.0 if s2_kv_raw > 100.0 else s2_kv_raw) if s2_kv_raw is not None else None
            # Note: query_range `s2_kv_cache_pct` already multiplied by 100; clamp safely 0..100
            if s2_kv_raw is not None and s2_kv_raw > 100.0:
                s2_kv = round(s2_kv_raw / 100.0, 1)
            elif s2_kv_raw is not None:
                s2_kv = round(s2_kv_raw, 1)
            s2_tps = series_by_key["s2_gen_tps"].get(ts_bucket)
            s2_lat = series_by_key["s2_e2e_p95_ms"].get(ts_bucket)

            s2_series.append({
                "timestamp": iso_ts,
                "time_label": label,
                "cpu_percent": _round_opt(max(0.0, min(100.0, s2_cpu)), 1) if s2_cpu is not None else None,
                "memory_percent": _round_opt(max(0.0, min(100.0, s2_ram)), 1) if s2_ram is not None else None,
                "memory_used_gb": None,
                "memory_total_gb": None,
                "disk_percent": _round_opt(max(0.0, min(100.0, s2_disk)), 1) if s2_disk is not None else None,
                "net_rx_bps": _round_opt(s2_rx, 1),
                "net_tx_bps": _round_opt(s2_tx, 1),
                "status": "ONLINE" if (s2_gpu is not None or s2_cpu is not None or s2_kv is not None) else "UNAVAILABLE",
                "gpu_percent": _round_opt(max(0.0, min(100.0, s2_gpu)), 1) if s2_gpu is not None else None,
                "gpu_memory_percent": _round_opt(max(0.0, min(100.0, s2_vram)), 1) if s2_vram is not None else None,
                "gpu_memory_used_gb": None,
                "gpu_temp_c": _round_opt(s2_temp, 1),
                "gpu_power_watts": _round_opt(s2_pwr, 1),
                "kv_cache_usage_percent": s2_kv,
                "tokens_per_second": _round_opt(s2_tps, 1),
                "latency_ms": _round_opt(s2_lat, 1),
                "active_requests": None,
            })

        return {
            "window": window,
            "resolution_seconds": bounded_step,
            "prometheus_available": True,
            "available_range_start": s1_series[0]["timestamp"],
            "available_range_end": s1_series[-1]["timestamp"],
            "retention_days_configured": int(getattr(settings, "PROMETHEUS_RETENTION_DAYS", 30)),
            "cutoff": _iso_utc(start_ts),
            "server_1_series": s1_series,
            "server_2_series": s2_series,
            "stats": self._build_history_stats(s1_series, s2_series),
        }

    def _build_history_stats(
        self,
        s1_series: List[Dict[str, Any]],
        s2_series: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        return {
            "server_1": {
                "cpu": self._calc_stats(s1_series, "cpu_percent"),
                "memory": self._calc_stats(s1_series, "memory_percent"),
                "disk": self._calc_stats(s1_series, "disk_percent"),
                "net_rx_bps": self._calc_stats(s1_series, "net_rx_bps"),
                "samples_count": len(s1_series),
            },
            "server_2": {
                "cpu": self._calc_stats(s2_series, "cpu_percent"),
                "memory": self._calc_stats(s2_series, "memory_percent"),
                "gpu": self._calc_stats(s2_series, "gpu_percent"),
                "gpu_vram": self._calc_stats(s2_series, "gpu_memory_percent"),
                "gpu_temp": self._calc_stats(s2_series, "gpu_temp_c"),
                "gpu_power": self._calc_stats(s2_series, "gpu_power_watts"),
                "kv_cache": self._calc_stats(s2_series, "kv_cache_usage_percent"),
                "tokens_per_second": self._calc_stats(s2_series, "tokens_per_second"),
                "latency": self._calc_stats(s2_series, "latency_ms"),
                "samples_count": len(s2_series),
            },
        }

    async def get_historical_metrics(
        self,
        window: str = "24h",
        metric: str = "overview",
        resolution_seconds: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Fetch historical metrics from Prometheus (primary) or persisted DB samples (fallback)."""
        if window not in WINDOW_RESOLUTION_MAP:
            raise ValueError(f"Unsupported history window: {window!r}")
        if metric not in ALLOWED_HISTORY_METRICS:
            raise ValueError(f"Unsupported history metric: {metric!r}")

        duration_sec, default_step = WINDOW_RESOLUTION_MAP[window]
        step_sec = compute_bounded_step(duration_sec, resolution_seconds or default_step)

        is_test_env = getattr(settings, "APP_ENV", "development").lower() in ("testing", "test")
        ttl = 0.0 if is_test_env else float(getattr(settings, "MONITORING_HISTORY_CACHE_TTL_SECONDS", 15.0))
        cache_key = CacheService.build_key(
            "vim:history",
            window,
            metric,
            str(step_sec),
            getattr(settings, "PROMETHEUS_BASE_URL", ""),
        )

        async def _load_history() -> Dict[str, Any]:
            prom = self._prometheus_client()
            if prom.is_configured:
                prom_hist = await self._query_prometheus_history(prom, window, step_sec)
                if prom_hist is not None:
                    prom_hist["metric"] = metric
                    prom_hist["aggregation_semantics"] = "step_instant_and_rate_window"
                    return prom_hist

            # Fallback to persisted DB rows without fabricating missing data
            cutoff = utc_now() - timedelta(seconds=duration_sec)
            if self.db is not None:
                try:
                    await self.get_live_metrics()
                except Exception as exc:
                    logger.warning(f"Error sampling live metrics during history fetch: {exc}")

            samples: List[SystemServerSample] = []
            if self.db is not None:
                try:
                    query = (
                        select(SystemServerSample)
                        .where(SystemServerSample.timestamp >= cutoff)
                        .order_by(SystemServerSample.timestamp.asc())
                    )
                    res = await self.db.execute(query)
                    samples = list(res.scalars().all())
                except Exception as exc:
                    logger.warning(f"Error querying historical samples: {exc}")
                    try:
                        await self.db.rollback()
                    except Exception:
                        pass

            s1_series: List[Dict[str, Any]] = []
            s2_series: List[Dict[str, Any]] = []

            for sample in samples:
                iso_ts = sample.timestamp.isoformat()
                if not iso_ts.endswith("Z") and "+" not in iso_ts:
                    iso_ts += "Z"
                det = sample.details if isinstance(sample.details, dict) else {}

                if sample.server_id == "server-1":
                    s1_series.append({
                        "timestamp": iso_ts,
                        "time_label": sample.timestamp.strftime("%H:%M" if window in ("1h", "6h", "24h") else "%m/%d %H:%M"),
                        "cpu_percent": sample.cpu_percent,
                        "memory_percent": sample.memory_percent,
                        "memory_used_gb": sample.memory_used_gb,
                        "memory_total_gb": sample.memory_total_gb,
                        "disk_percent": sample.disk_percent,
                        "net_rx_bps": det.get("net_rx_bps"),
                        "net_tx_bps": det.get("net_tx_bps"),
                        "status": sample.status,
                        "gpu_percent": None,
                        "gpu_memory_percent": None,
                        "gpu_memory_used_gb": None,
                        "gpu_temp_c": None,
                        "gpu_power_watts": None,
                        "latency_ms": sample.latency_ms,
                        "active_requests": sample.active_requests,
                    })
                elif sample.server_id == "server-2":
                    host_ok = bool(det.get("host_telemetry_available"))
                    s2_series.append({
                        "timestamp": iso_ts,
                        "time_label": sample.timestamp.strftime("%H:%M" if window in ("1h", "6h", "24h") else "%m/%d %H:%M"),
                        "cpu_percent": sample.cpu_percent if host_ok else None,
                        "memory_percent": sample.memory_percent if host_ok else None,
                        "memory_used_gb": sample.memory_used_gb if host_ok else None,
                        "memory_total_gb": sample.memory_total_gb if host_ok else None,
                        "disk_percent": sample.disk_percent if host_ok else None,
                        "net_rx_bps": det.get("net_rx_bps"),
                        "net_tx_bps": det.get("net_tx_bps"),
                        "status": sample.status,
                        "gpu_percent": sample.gpu_percent,
                        "gpu_memory_percent": sample.gpu_memory_percent,
                        "gpu_memory_used_gb": sample.gpu_memory_used_gb,
                        "gpu_temp_c": sample.gpu_temp_c,
                        "gpu_power_watts": det.get("gpu_power_watts"),
                        "kv_cache_usage_percent": det.get("kv_cache_usage_percent"),
                        "tokens_per_second": (det.get("vllm_metrics") or {}).get("tokens_per_second") if isinstance(det.get("vllm_metrics"), dict) else None,
                        "latency_ms": sample.latency_ms,
                        "active_requests": sample.active_requests,
                    })

            avail_start = (s1_series or s2_series)[0]["timestamp"] if (s1_series or s2_series) else None
            avail_end = (s1_series or s2_series)[-1]["timestamp"] if (s1_series or s2_series) else None

            return {
                "window": window,
                "metric": metric,
                "resolution_seconds": step_sec,
                "prometheus_available": False,
                "available_range_start": avail_start,
                "available_range_end": avail_end,
                "retention_days_configured": int(getattr(settings, "PROMETHEUS_RETENTION_DAYS", 30)),
                "aggregation_semantics": "persisted_snapshot_fallback",
                "cutoff": cutoff.isoformat() + "Z",
                "server_1_series": s1_series,
                "server_2_series": s2_series,
                "stats": self._build_history_stats(s1_series, s2_series),
            }

        return await self._coalesced(cache_key, ttl, _load_history)

    async def get_monitoring_sources_status(self) -> Dict[str, Any]:
        """Return safe diagnostics about Prometheus and target scrape availability."""
        prom = self._prometheus_client()
        if not prom.is_configured:
            return {
                "prometheus_configured": False,
                "prometheus_reachable": False,
                "reason": prom.config_error or "PROMETHEUS_BASE_URL not configured",
                "targets": {},
            }
        try:
            targets = await prom.get_targets_summary()
            return {
                "prometheus_configured": True,
                "prometheus_reachable": True,
                "targets": targets,
            }
        except Exception as exc:
            return {
                "prometheus_configured": True,
                "prometheus_reachable": False,
                "reason": str(exc),
                "targets": {},
            }


# Backward compatibility alias
SystemMonitorService = InferenceHealthMonitor
