"use client";

import React, { useState, useEffect, useRef, useCallback } from "react";
import {
  Server,
  Cpu,
  HardDrive,
  Zap,
  Activity,
  Clock,
  RefreshCw,
  AlertTriangle,
  Layers,
  Thermometer,
  Gauge,
  TrendingUp,
  Radio,
  Network,
} from "lucide-react";
import {
  api,
  ServersLiveResponse,
  ServersHistoryResponse,
  ServerHistoryDataPoint,
} from "@/lib/api";

interface ServerInfrastructureMonitorProps {
  compact?: boolean;
}

type WindowRange = "1h" | "6h" | "24h" | "7d";
type MetricTab =
  | "compute"
  | "memory"
  | "gpu_env"
  | "kv_cache"
  | "network"
  | "disk"
  | "latency";

const BASE_LIVE_POLL_MS = 5000;
const MAX_BACKOFF_MS = 30000;
const HISTORY_POLL_MS = 15000;

function formatRateBps(bps?: number | null): string {
  if (bps === null || bps === undefined || Number.isNaN(bps)) return "Unavailable";
  if (bps >= 1024 * 1024) return `${(bps / (1024 * 1024)).toFixed(2)} MB/s`;
  if (bps >= 1024) return `${(bps / 1024).toFixed(1)} KB/s`;
  return `${Math.round(bps)} B/s`;
}

function formatAgeLabel(isoString?: string | null): string {
  if (!isoString) return "Unavailable";
  const ts = Date.parse(isoString);
  if (Number.isNaN(ts)) return isoString;
  const ageSec = Math.max(0, Math.round((Date.now() - ts) / 1000));
  const localStr = new Date(ts).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
  return `${localStr} (${ageSec}s ago)`;
}

function formatAxisTime(isoString?: string | null, windowRange: WindowRange = "24h"): string {
  if (!isoString) return "";
  try {
    const normalized =
      isoString.endsWith("Z") || isoString.includes("+") ? isoString : `${isoString}Z`;
    const d = new Date(normalized);
    if (Number.isNaN(d.getTime())) return isoString;
    if (windowRange === "7d") {
      return (
        d.toLocaleDateString([], { month: "short", day: "numeric" }) +
        " " +
        d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false })
      );
    }
    return d.toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      second: windowRange === "1h" ? "2-digit" : undefined,
      hour12: false,
    });
  } catch {
    return isoString;
  }
}

export function ServerInfrastructureMonitor({ compact = false }: ServerInfrastructureMonitorProps) {
  const [liveData, setLiveData] = useState<ServersLiveResponse | null>(null);
  const [historyData, setHistoryData] = useState<ServersHistoryResponse | null>(null);
  const [windowRange, setWindowRange] = useState<WindowRange>("24h");
  const [activeMetricTab, setActiveMetricTab] = useState<MetricTab>("compute");
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isRefreshing, setIsRefreshing] = useState<boolean>(false);
  const [autoRefresh, setAutoRefresh] = useState<boolean>(true);
  const [isTabHidden, setIsTabHidden] = useState<boolean>(false);
  const [hoveredPointIdx, setHoveredPointIdx] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const liveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const liveAbortRef = useRef<AbortController | null>(null);
  const historyAbortRef = useRef<AbortController | null>(null);
  const liveInFlightRef = useRef<boolean>(false);
  const historyInFlightRef = useRef<boolean>(false);
  const lastHistoryFetchRef = useRef<number>(0);
  const failureStreakRef = useRef<number>(0);
  const lastS2StatusRef = useRef<string | null>(null);
  const mountedRef = useRef<boolean>(true);

  const fetchLive = useCallback(async (isManual = false) => {
    if (liveInFlightRef.current && !isManual) return;
    if (liveAbortRef.current) liveAbortRef.current.abort();
    const controller = new AbortController();
    liveAbortRef.current = controller;
    liveInFlightRef.current = true;

    try {
      const live = await api.getServersLive(controller.signal);
      if (!mountedRef.current || controller.signal.aborted) return;

      failureStreakRef.current = 0;
      setLiveData(live);
      setError(null);

      const nextS2Status = live?.server_2?.status ?? null;
      if (
        typeof window !== "undefined" &&
        nextS2Status &&
        (isManual || lastS2StatusRef.current !== nextS2Status)
      ) {
        lastS2StatusRef.current = nextS2Status;
        window.dispatchEvent(
          new CustomEvent("llm-status-change", {
            detail: {
              is_healthy: nextS2Status === "ONLINE",
              model: live.server_2?.details?.model_name,
              endpoint_provenance: live.server_2?.details?.endpoint_provenance,
              current_s2_health: live.server_2?.details?.current_s2_health,
              gpu_telemetry_verified: live.server_2?.details?.gpu_telemetry_verified,
              test_environment: live.server_2?.details?.test_environment,
            },
          })
        );
      }
    } catch (err: unknown) {
      if ((err as { name?: string })?.name === "AbortError" || !mountedRef.current) return;
      failureStreakRef.current = Math.min(4, failureStreakRef.current + 1);
      setError(err instanceof Error ? err.message : "Failed to load live infrastructure telemetry");
    } finally {
      liveInFlightRef.current = false;
      if (mountedRef.current) setIsLoading(false);
    }
  }, []);

  const fetchHistory = useCallback(
    async (force = false) => {
      const now = Date.now();
      if (!force && historyInFlightRef.current) return;
      if (!force && now - lastHistoryFetchRef.current < HISTORY_POLL_MS - 1000) return;

      if (historyAbortRef.current) historyAbortRef.current.abort();
      const controller = new AbortController();
      historyAbortRef.current = controller;
      historyInFlightRef.current = true;

      try {
        const apiMetric = activeMetricTab === "gpu_env" ? "gpu_temp" : activeMetricTab;
        const hist = await api.getServersHistory(windowRange, apiMetric, controller.signal);
        if (!mountedRef.current || controller.signal.aborted) return;
        lastHistoryFetchRef.current = Date.now();
        setHistoryData(hist);
      } catch (err: unknown) {
        if ((err as { name?: string })?.name === "AbortError" || !mountedRef.current) return;
        setError((prev) => prev || (err instanceof Error ? err.message : "Failed to load server historical telemetry"));
      } finally {
        historyInFlightRef.current = false;
      }
    },
    [windowRange, activeMetricTab]
  );

  const handleManualRefresh = useCallback(async () => {
    setIsRefreshing(true);
    try {
      await Promise.all([fetchLive(true), fetchHistory(true)]);
    } finally {
      if (mountedRef.current) setIsRefreshing(false);
    }
  }, [fetchLive, fetchHistory]);

  useEffect(() => {
    mountedRef.current = true;
    const onVisibilityChange = () => {
      const hidden = typeof document !== "undefined" && document.visibilityState === "hidden";
      setIsTabHidden(hidden);
      if (!hidden && autoRefresh) {
        void fetchLive(false);
        void fetchHistory(false);
      }
    };
    if (typeof document !== "undefined") {
      setIsTabHidden(document.visibilityState === "hidden");
      document.addEventListener("visibilitychange", onVisibilityChange);
    }
    return () => {
      mountedRef.current = false;
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", onVisibilityChange);
      }
      if (liveTimerRef.current) clearTimeout(liveTimerRef.current);
      if (liveAbortRef.current) liveAbortRef.current.abort();
      if (historyAbortRef.current) historyAbortRef.current.abort();
    };
  }, [autoRefresh, fetchLive, fetchHistory]);

  useEffect(() => {
    void fetchHistory(true);
  }, [windowRange, activeMetricTab, fetchHistory]);

  useEffect(() => {
    if (liveTimerRef.current) {
      clearTimeout(liveTimerRef.current);
      liveTimerRef.current = null;
    }

    if (!autoRefresh || isTabHidden) return;

    let cancelled = false;
    const scheduleNext = () => {
      if (cancelled || !mountedRef.current) return;
      const delay = Math.min(
        MAX_BACKOFF_MS,
        BASE_LIVE_POLL_MS * Math.pow(2, failureStreakRef.current)
      );
      liveTimerRef.current = setTimeout(async () => {
        if (cancelled || !mountedRef.current) return;
        await fetchLive(false);
        await fetchHistory(false);
        scheduleNext();
      }, delay);
    };

    void fetchLive(false);
    scheduleNext();

    return () => {
      cancelled = true;
      if (liveTimerRef.current) {
        clearTimeout(liveTimerRef.current);
        liveTimerRef.current = null;
      }
    };
  }, [autoRefresh, isTabHidden, fetchLive, fetchHistory]);

  const s1 = liveData?.server_1;
  const s2 = liveData?.server_2;
  const s1Det = s1?.details || {};
  const s2Det = s2?.details || {};
  const appHealth = s1Det.application_health || {};

  const s2GpuFreshness: string = s2Det.gpu_freshness_status || "UNAVAILABLE";
  const s2GpuVerified = Boolean(s2Det.gpu_telemetry_verified);
  const s2Provenance: string = s2Det.endpoint_provenance || "";

  const renderGpuStatusBadge = () => {
    if (!s2) {
      return (
        <span className="px-1.5 py-0.2 rounded text-[9px] font-mono font-semibold border bg-slate-900 text-slate-400 border-slate-700">
          ● CHECKING
        </span>
      );
    }
    if (s2Provenance === "HTTP_MOCK") {
      return (
        <span className="px-1.5 py-0.2 rounded text-[9px] font-mono font-semibold border bg-cyan-950/70 text-cyan-300 border-cyan-800">
          ● HTTP_MOCK
        </span>
      );
    }
    if (s2.status === "OFFLINE") {
      return (
        <span className="px-1.5 py-0.2 rounded text-[9px] font-mono font-semibold border bg-rose-950/70 text-rose-300 border-rose-800">
          ● OFFLINE
        </span>
      );
    }
    if (s2GpuFreshness === "LIVE" && s2GpuVerified) {
      return (
        <span className="px-1.5 py-0.2 rounded text-[9px] font-mono font-semibold border bg-emerald-950/70 text-emerald-300 border-emerald-700">
          ● GPU LIVE
        </span>
      );
    }
    if (s2GpuFreshness === "STALE" || s2GpuFreshness === "ERROR") {
      return (
        <span className="px-1.5 py-0.2 rounded text-[9px] font-mono font-semibold border bg-amber-950/70 text-amber-300 border-amber-700">
          ● GPU {s2GpuFreshness}
        </span>
      );
    }
    if (s2Det.metrics_available) {
      return (
        <span className="px-1.5 py-0.2 rounded text-[9px] font-mono font-semibold border bg-indigo-950/70 text-indigo-300 border-indigo-700">
          ● KV/QUEUE ONLY
        </span>
      );
    }
    return (
      <span className="px-1.5 py-0.2 rounded text-[9px] font-mono font-semibold border bg-amber-950/70 text-amber-300 border-amber-800">
        ● {s2.status}
      </span>
    );
  };

  const renderAreaChart = () => {
    if (!historyData) return null;
    const s1Series = historyData.server_1_series || [];
    const s2Series = historyData.server_2_series || [];
    const primarySeries = s1Series.length >= s2Series.length ? s1Series : s2Series;
    if (primarySeries.length < 2) {
      return (
        <div className="flex h-36 items-center justify-center text-xs font-mono text-slate-500">
          No historical samples collected yet for {windowRange.toUpperCase()} window.
        </div>
      );
    }

    const extractPair = (
      pt1: ServerHistoryDataPoint | undefined,
      pt2: ServerHistoryDataPoint | undefined
    ): { v1: number | null; v2: number | null } => {
      switch (activeMetricTab) {
        case "compute":
          return { v1: pt1?.cpu_percent ?? null, v2: pt2?.gpu_percent ?? null };
        case "memory":
          return { v1: pt1?.memory_percent ?? null, v2: pt2?.gpu_memory_percent ?? null };
        case "gpu_env":
          return { v1: pt2?.gpu_temp_c ?? null, v2: pt2?.gpu_power_watts ?? null };
        case "kv_cache":
          return { v1: pt2?.kv_cache_usage_percent ?? null, v2: pt2?.tokens_per_second ?? null };
        case "network":
          return {
            v1: pt1?.net_rx_bps != null ? Number((pt1.net_rx_bps / 1024).toFixed(1)) : null,
            v2: pt2?.net_rx_bps != null ? Number((pt2.net_rx_bps / 1024).toFixed(1)) : null,
          };
        case "disk":
          return { v1: pt1?.disk_percent ?? null, v2: pt2?.disk_percent ?? null };
        case "latency":
          return { v1: pt1?.latency_ms ?? null, v2: pt2?.latency_ms ?? null };
      }
    };

    const paired = primarySeries.map((_, idx) => {
      const pt1 = s1Series[idx];
      const pt2 = s2Series[idx];
      const ts = pt1?.timestamp || pt2?.timestamp || "";
      const { v1, v2 } = extractPair(pt1, pt2);
      return { ts, v1, v2 };
    });

    const hasAnyValue = paired.some((p) => p.v1 !== null || p.v2 !== null);
    if (!hasAnyValue) {
      return (
        <div className="flex h-36 items-center justify-center text-xs font-mono text-slate-500">
          Metric unavailable in current {windowRange.toUpperCase()} history (no fabricated placeholders).
        </div>
      );
    }

    const width = 800;
    const height = 210;
    const paddingX = 44;
    const paddingY = 22;
    const chartW = width - paddingX * 2;
    const chartH = height - paddingY * 2;

    let maxY = 100;
    let unitSuffix = "%";
    if (activeMetricTab === "latency") {
      const vals = paired.flatMap((p) => [p.v1, p.v2]).filter((v): v is number => v !== null);
      maxY = Math.max(20, Math.ceil((Math.max(...vals, 10) * 1.2) / 10) * 10);
      unitSuffix = "ms";
    } else if (activeMetricTab === "gpu_env") {
      const vals = paired.flatMap((p) => [p.v1, p.v2]).filter((v): v is number => v !== null);
      maxY = Math.max(80, Math.ceil((Math.max(...vals, 60) * 1.15) / 10) * 10);
      unitSuffix = "";
    } else if (activeMetricTab === "network") {
      const vals = paired.flatMap((p) => [p.v1, p.v2]).filter((v): v is number => v !== null);
      maxY = Math.max(100, Math.ceil((Math.max(...vals, 50) * 1.2) / 50) * 50);
      unitSuffix = "KB/s";
    } else if (activeMetricTab === "kv_cache") {
      const vals = paired.flatMap((p) => [p.v1, p.v2]).filter((v): v is number => v !== null);
      maxY = Math.max(100, Math.ceil((Math.max(...vals, 100) * 1.1) / 10) * 10);
      unitSuffix = "";
    }

    const getX = (idx: number) =>
      paired.length <= 1 ? paddingX : paddingX + (idx / (paired.length - 1)) * chartW;
    const getY = (val: number) => {
      const clamped = Math.max(0, Math.min(val, maxY));
      return height - paddingY - (clamped / maxY) * chartH;
    };

    // Build gap-aware SVG path segments (never bridge nulls with zero)
    const buildSegmentedPath = (values: Array<number | null>) => {
      const segments: string[] = [];
      let currentPts: Array<{ x: number; y: number }> = [];
      values.forEach((v, idx) => {
        if (v === null || v === undefined || Number.isNaN(v)) {
          if (currentPts.length > 0) {
            segments.push(
              currentPts
                .map((pt, j) => `${j === 0 ? "M" : "L"} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`)
                .join(" ")
            );
            currentPts = [];
          }
        } else {
          currentPts.push({ x: getX(idx), y: getY(v) });
        }
      });
      if (currentPts.length > 0) {
        segments.push(
          currentPts
            .map((pt, j) => `${j === 0 ? "M" : "L"} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`)
            .join(" ")
        );
      }
      return segments.join(" ");
    };

    const s1Path = buildSegmentedPath(paired.map((p) => p.v1));
    const s2Path = buildSegmentedPath(paired.map((p) => p.v2));

    const labelPair = (() => {
      switch (activeMetricTab) {
        case "compute":
          return ["Core CPU %", "Cortex GPU %"];
        case "memory":
          return ["Core RAM %", "Cortex VRAM %"];
        case "gpu_env":
          return ["GPU Temp (°C)", "GPU Power (W)"];
        case "kv_cache":
          return ["KV Cache (%)", "Gen Speed (tok/s)"];
        case "network":
          return ["Core Net Rx (KB/s)", "Cortex Net Rx (KB/s)"];
        case "disk":
          return ["Core Disk %", "Cortex Disk %"];
        case "latency":
          return ["Core Ping (ms)", "Cortex E2E/Ping (ms)"];
      }
    })();

    return (
      <div className="relative w-full overflow-hidden">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="w-full h-36 select-none"
          preserveAspectRatio="none"
        >
          {[0, 25, 50, 75, 100].map((pct) => {
            const y = height - paddingY - (pct / 100) * chartH;
            const labelVal = Math.round((pct / 100) * maxY);
            return (
              <g key={pct}>
                <line
                  x1={paddingX}
                  y1={y}
                  x2={width - paddingX}
                  y2={y}
                  stroke="#334155"
                  strokeDasharray="3 3"
                  strokeOpacity="0.4"
                />
                <text
                  x={paddingX - 6}
                  y={y + 3}
                  textAnchor="end"
                  fontSize="9"
                  fill="#64748b"
                  fontFamily="monospace"
                >
                  {labelVal}
                  {unitSuffix}
                </text>
              </g>
            );
          })}

          {s1Path && (
            <path d={s1Path} fill="none" stroke="#06b6d4" strokeWidth="2" strokeLinecap="round" />
          )}
          {s2Path && (
            <path d={s2Path} fill="none" stroke="#a855f7" strokeWidth="2" strokeLinecap="round" />
          )}

          {hoveredPointIdx !== null && paired[hoveredPointIdx] && (
            <g>
              <line
                x1={getX(hoveredPointIdx)}
                y1={paddingY}
                x2={getX(hoveredPointIdx)}
                y2={height - paddingY}
                stroke="#94a3b8"
                strokeWidth="1"
                strokeDasharray="2 2"
              />
              {paired[hoveredPointIdx].v1 !== null && (
                <circle
                  cx={getX(hoveredPointIdx)}
                  cy={getY(paired[hoveredPointIdx].v1 as number)}
                  r="4"
                  fill="#06b6d4"
                  stroke="#0f172a"
                  strokeWidth="2"
                />
              )}
              {paired[hoveredPointIdx].v2 !== null && (
                <circle
                  cx={getX(hoveredPointIdx)}
                  cy={getY(paired[hoveredPointIdx].v2 as number)}
                  r="4"
                  fill="#a855f7"
                  stroke="#0f172a"
                  strokeWidth="2"
                />
              )}
            </g>
          )}

          {paired.map((_, i) => (
            <rect
              key={i}
              x={getX(i) - chartW / (paired.length * 2)}
              y={paddingY}
              width={Math.max(2, chartW / paired.length)}
              height={chartH}
              fill="transparent"
              className="cursor-pointer"
              onMouseEnter={() => setHoveredPointIdx(i)}
              onMouseLeave={() => setHoveredPointIdx(null)}
            />
          ))}

          {paired.map((pt, i) => {
            const step = Math.max(1, Math.floor(paired.length / 6));
            if (i % step !== 0 && i !== paired.length - 1) return null;
            return (
              <text
                key={i}
                x={getX(i)}
                y={height - 6}
                textAnchor="middle"
                fontSize="9"
                fill="#64748b"
                fontFamily="monospace"
              >
                {formatAxisTime(pt.ts, windowRange)}
              </text>
            );
          })}
        </svg>

        {hoveredPointIdx !== null && paired[hoveredPointIdx] && (
          <div
            className="absolute top-2 pointer-events-none rounded-md bg-slate-900/95 border border-slate-700 p-2 shadow-xl text-xs font-mono backdrop-blur-sm z-20 space-y-1"
            style={{
              left: `${Math.min(Math.max(12, (getX(hoveredPointIdx) / width) * 100), 75)}%`,
            }}
          >
            <div className="text-[10px] text-slate-400 border-b border-slate-800 pb-1">
              {formatAxisTime(paired[hoveredPointIdx].ts, windowRange)}
            </div>
            <div className="flex items-center gap-2 text-cyan-300">
              <span className="h-2 w-2 rounded-full bg-cyan-400"></span>
              <span>{labelPair[0]}:</span>
              <strong>
                {paired[hoveredPointIdx].v1 !== null ? paired[hoveredPointIdx].v1 : "N/A"}
              </strong>
            </div>
            <div className="flex items-center gap-2 text-purple-300">
              <span className="h-2 w-2 rounded-full bg-purple-400"></span>
              <span>{labelPair[1]}:</span>
              <strong>
                {paired[hoveredPointIdx].v2 !== null ? paired[hoveredPointIdx].v2 : "N/A"}
              </strong>
            </div>
          </div>
        )}
      </div>
    );
  };

  const renderStatVal = (val?: number | null, unit = "%") =>
    val === null || val === undefined ? "Unavailable" : `${val}${unit}`;

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-950 p-3.5 space-y-3.5 shadow-sm" data-testid="server-infrastructure-monitor">
      {/* Header Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 pb-2.5">
        <div className="flex items-center gap-2">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-indigo-950/60 text-indigo-400 border border-indigo-800/60">
            <Radio className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-xs sm:text-sm font-bold text-slate-100 flex items-center gap-2">
              Dual-Server Infrastructure &amp; Telemetry Monitor
              <span
                title={liveData?.system_health_reason || undefined}
                className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.2 text-[9px] font-semibold ${
                  liveData?.system_health === "OPTIMAL"
                    ? "bg-emerald-950/60 border-emerald-800/80 text-emerald-300"
                    : liveData?.system_health === "PARTIAL"
                    ? "bg-indigo-950/60 border-indigo-700/80 text-indigo-300"
                    : liveData?.system_health === "OFFLINE"
                    ? "bg-rose-950/60 border-rose-800/80 text-rose-300"
                    : "bg-amber-950/60 border-amber-800/80 text-amber-300"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    liveData?.system_health === "OPTIMAL"
                      ? "bg-emerald-400"
                      : liveData?.system_health === "PARTIAL"
                      ? "bg-indigo-400"
                      : liveData?.system_health === "OFFLINE"
                      ? "bg-rose-400"
                      : "bg-amber-400"
                  }`}
                ></span>
                {liveData?.system_health || "PROBING"}
              </span>
            </h2>
            <p className="text-[10px] text-slate-400">
              Live hardware, NVIDIA GPU &amp; vLLM telemetry · Last sync:{" "}
              <span className="font-mono text-slate-300">
                {liveData?.timestamp ? formatAgeLabel(liveData.timestamp) : "Pending"}
              </span>
            </p>
          </div>
        </div>

        {/* Global Controls */}
        <div className="flex items-center gap-2">
          <button
            onClick={() => setAutoRefresh(!autoRefresh)}
            className={`flex items-center gap-1 rounded px-2 py-0.5 text-[10px] font-mono border transition-all ${
              autoRefresh && !isTabHidden
                ? "bg-cyan-950/50 text-cyan-300 border-cyan-800/80"
                : "bg-slate-900 text-slate-500 border-slate-800 hover:text-slate-300"
            }`}
            title="Live auto-refresh every 5 seconds (pauses when tab is hidden)"
          >
            <Clock className="h-2.5 w-2.5" />
            {!autoRefresh ? "Paused" : isTabHidden ? "Tab Hidden" : "Auto (5s)"}
          </button>

          <button
            onClick={handleManualRefresh}
            disabled={isRefreshing}
            className="flex items-center gap-1 rounded border border-slate-800 bg-slate-900 hover:bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300 font-medium transition-colors"
          >
            <RefreshCw className={`h-2.5 w-2.5 ${isRefreshing ? "animate-spin text-cyan-400" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-amber-800/80 bg-amber-950/40 p-2 text-xs text-amber-300 flex items-center gap-2">
          <AlertTriangle className="h-3.5 w-3.5 text-amber-400 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Dual Server Live Utilization Cards Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {/* ================= SERVER 1: VERDICTUM AI APPLICATION SERVER ================= */}
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3 space-y-2.5">
          <div className="flex items-center justify-between border-b border-slate-800/80 pb-1.5">
            <div className="flex items-center gap-2">
              <Server className="h-4 w-4 text-cyan-400" />
              <div>
                <span className="text-xs font-bold text-slate-100">
                  Verdictum AI — Application Server
                </span>
                <span className="text-[10px] text-slate-500 block font-mono">
                  {s1?.logical_hostname || "verdictum-app-01"} ·{" "}
                  {s1Det.cpu_cores ? `${s1Det.cpu_cores} vCPU` : "App / DB / Prometheus"}
                </span>
              </div>
            </div>
            <span
              className={`px-1.5 py-0.2 rounded text-[9px] font-mono font-semibold border ${
                s1?.status === "ONLINE"
                  ? "bg-emerald-950/70 text-emerald-300 border-emerald-800"
                  : s1?.status === "DEGRADED"
                  ? "bg-amber-950/70 text-amber-300 border-amber-800"
                  : "bg-rose-950/70 text-rose-300 border-rose-800"
              }`}
            >
              ● {s1?.status || "CHECKING"}
            </span>
          </div>

          <div className="space-y-2 text-xs">
            {/* CPU */}
            <div className="space-y-0.5">
              <div className="flex justify-between text-[11px] font-mono">
                <span className="text-slate-400 flex items-center gap-1">
                  <Cpu className="h-3 w-3 text-cyan-400" /> CPU Utilization
                </span>
                <span className="text-slate-200 font-bold">
                  {s1?.cpu_percent != null ? `${s1.cpu_percent}%` : "Unavailable"}
                </span>
              </div>
              <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
                <div
                  className={`h-full transition-all duration-300 ${
                    (s1?.cpu_percent || 0) > 85
                      ? "bg-rose-500"
                      : (s1?.cpu_percent || 0) > 65
                      ? "bg-amber-500"
                      : "bg-cyan-400"
                  }`}
                  style={{ width: `${s1?.cpu_percent != null ? Math.min(100, Math.max(2, s1.cpu_percent)) : 0}%` }}
                />
              </div>
            </div>

            {/* RAM */}
            <div className="space-y-0.5">
              <div className="flex justify-between text-[11px] font-mono">
                <span className="text-slate-400 flex items-center gap-1">
                  <Activity className="h-3 w-3 text-blue-400" /> Memory (RAM)
                </span>
                <span className="text-slate-200 font-bold">
                  {s1?.memory_percent != null ? (
                    <>
                      {s1.memory_percent}%{" "}
                      <span className="text-[10px] text-slate-400 font-normal">
                        ({s1.memory_used_gb ?? "N/A"} / {s1.memory_total_gb ?? "N/A"} GiB)
                      </span>
                    </>
                  ) : (
                    "Unavailable"
                  )}
                </span>
              </div>
              <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-blue-500 transition-all duration-300"
                  style={{ width: `${s1?.memory_percent != null ? Math.min(100, Math.max(2, s1.memory_percent)) : 0}%` }}
                />
              </div>
            </div>

            {/* Disk */}
            <div className="space-y-0.5">
              <div className="flex justify-between text-[11px] font-mono">
                <span className="text-slate-400 flex items-center gap-1">
                  <HardDrive className="h-3 w-3 text-indigo-400" /> Root Disk
                </span>
                <span className="text-slate-200 font-bold">
                  {s1?.disk_percent != null ? (
                    <>
                      {s1.disk_percent}%{" "}
                      <span className="text-[10px] text-slate-400 font-normal">
                        ({s1.disk_used_gb ?? "N/A"} / {s1.disk_total_gb ?? "N/A"} GiB)
                      </span>
                    </>
                  ) : (
                    "Unavailable"
                  )}
                </span>
              </div>
              <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-indigo-500 transition-all duration-300"
                  style={{ width: `${s1?.disk_percent != null ? Math.min(100, Math.max(2, s1.disk_percent)) : 0}%` }}
                />
              </div>
            </div>
          </div>

          {/* Secondary App & Network Summary */}
          <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono text-slate-400 pt-1 border-t border-slate-800/80">
            <span>
              Uptime: <strong className="text-slate-300">{s1Det.uptime_formatted || "Unavailable"}</strong>
            </span>
            <span>
              Load:{" "}
              <strong className="text-slate-300">
                {Array.isArray(s1Det.load_avg) ? s1Det.load_avg.join(", ") : "Unavailable"}
              </strong>
            </span>
            <span className="flex items-center gap-1">
              <Network className="h-3 w-3 text-cyan-400" />
              Rx/Tx:{" "}
              <strong className="text-slate-300">
                {s1Det.net_rx_bps != null
                  ? `${formatRateBps(s1Det.net_rx_bps)} / ${formatRateBps(s1Det.net_tx_bps)}`
                  : "Unavailable"}
              </strong>
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[10px] font-mono text-slate-400">
            <span>
              DB:{" "}
              <strong className={appHealth.database?.connected ? "text-emerald-400" : "text-amber-300"}>
                {appHealth.database?.connected
                  ? `${appHealth.database.latency_ms ?? "?"} ms`
                  : appHealth.database?.status || "unknown"}
              </strong>
            </span>
            <span>·</span>
            <span>
              Cache:{" "}
              <strong className="text-slate-300">{appHealth.cache?.status || "unknown"}</strong>
            </span>
            <span>·</span>
            <span>
              FortiSIEM:{" "}
              <strong className="text-slate-300">{appHealth.fortisiem?.status || "unknown"}</strong>
            </span>
          </div>
        </div>

        {/* ================= SERVER 2: VERDICTUM CORTEX (AI INFERENCE ENGINE) ================= */}
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3 space-y-2.5">
          <div className="flex items-center justify-between border-b border-slate-800/80 pb-1.5">
            <div className="flex items-center gap-2">
              <Zap className="h-4 w-4 text-purple-400" />
              <div>
                <span className="text-xs font-bold text-slate-100">
                  Verdictum Cortex (AI Inference Engine)
                </span>
                <span
                  className="text-[10px] text-purple-400 block font-mono"
                  title={s2Det.gpu_uuid ? `UUID: ${s2Det.gpu_uuid}` : undefined}
                >
                  {s2?.logical_hostname || "verdictum-cortex-01"} ·{" "}
                  {s2Det.model_name || "Qwen/Qwen3-14B-AWQ"}
                  {s2Det.gpu_name ? ` · ${s2Det.gpu_name}` : ""}
                </span>
              </div>
            </div>
            {renderGpuStatusBadge()}
          </div>

          <div className="space-y-2 text-xs">
            {/* GPU Compute Load */}
            <div className="space-y-0.5">
              <div className="flex justify-between text-[11px] font-mono">
                <span className="text-slate-400 flex items-center gap-1">
                  <Gauge className="h-3 w-3 text-purple-400" /> GPU Compute Load
                </span>
                <span className="text-purple-300 font-bold">
                  {s2?.gpu_percent != null
                    ? `${s2.gpu_percent}%${s2GpuFreshness === "STALE" ? " (STALE)" : ""}`
                    : s2GpuFreshness === "STALE" || s2GpuFreshness === "ERROR"
                    ? `${s2GpuFreshness}`
                    : "Unavailable"}
                </span>
              </div>
              <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-purple-500 transition-all duration-300"
                  style={{ width: `${s2?.gpu_percent != null ? Math.min(100, Math.max(2, s2.gpu_percent)) : 0}%` }}
                />
              </div>
            </div>

            {/* Physical GPU VRAM */}
            <div className="space-y-0.5">
              <div className="flex justify-between text-[11px] font-mono">
                <span className="text-slate-400 flex items-center gap-1">
                  <Layers className="h-3 w-3 text-pink-400" /> Physical GPU VRAM
                </span>
                <span className="text-pink-300 font-bold">
                  {s2?.gpu_memory_percent != null && s2?.gpu_memory_total_gb != null ? (
                    <>
                      {s2.gpu_memory_percent}%{" "}
                      <span className="text-[10px] text-slate-400 font-normal">
                        ({s2.gpu_memory_used_gb ?? "N/A"} / {s2.gpu_memory_total_gb} GiB
                        {s2Det.gpu_memory_free_gb != null ? `, ${s2Det.gpu_memory_free_gb} free` : ""})
                      </span>
                    </>
                  ) : (
                    "Unavailable"
                  )}
                </span>
              </div>
              <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-pink-500 transition-all duration-300"
                  style={{ width: `${s2?.gpu_memory_percent != null ? Math.min(100, Math.max(2, s2.gpu_memory_percent)) : 0}%` }}
                />
              </div>
            </div>

            {/* vLLM KV Cache Occupancy */}
            <div className="space-y-0.5">
              <div className="flex justify-between text-[11px] font-mono">
                <span className="text-slate-400 flex items-center gap-1">
                  <Layers className="h-3 w-3 text-indigo-400" /> vLLM KV Cache Occupancy
                </span>
                <span className="text-indigo-300 font-bold">
                  {s2Det.kv_cache_usage_percent != null
                    ? `${s2Det.kv_cache_usage_percent}%`
                    : "Unavailable"}
                  {s2Det.vllm_metrics?.tokens_per_second != null && (
                    <span className="text-[10px] text-slate-400 font-normal ml-1">
                      ({s2Det.vllm_metrics.tokens_per_second} tok/s)
                    </span>
                  )}
                </span>
              </div>
              <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-indigo-500 transition-all duration-300"
                  style={{
                    width: `${
                      s2Det.kv_cache_usage_percent != null
                        ? Math.min(100, Math.max(2, s2Det.kv_cache_usage_percent))
                        : 0
                    }%`,
                  }}
                />
              </div>
            </div>

            {/* Health Ping & vLLM Queue */}
            <div className="space-y-0.5">
              <div className="flex justify-between text-[11px] font-mono">
                <span className="text-slate-400 flex items-center gap-1">
                  <Clock className="h-3 w-3 text-emerald-400" /> Health Ping &amp; vLLM Queue
                </span>
                <span className="text-emerald-300 font-bold">
                  {s2?.latency_ms != null ? `${s2.latency_ms} ms` : "Unavailable"}{" "}
                  {s2?.active_requests != null && (
                    <span className="text-[10px] text-slate-400 font-normal">
                      ({s2.active_requests} running, {s2Det.waiting_requests ?? 0} waiting)
                    </span>
                  )}
                </span>
              </div>
              <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-emerald-500 transition-all duration-300"
                  style={{ width: `${s2?.latency_ms != null ? Math.min(100, Math.max(3, (s2.latency_ms / 200) * 100)) : 0}%` }}
                />
              </div>
            </div>
          </div>

          {/* Footer Host + Hardware Metadata */}
          <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono text-slate-400 pt-1 border-t border-slate-800/80">
            <span className="flex items-center gap-1">
              <Thermometer className="h-3 w-3 text-amber-400" />
              Temp:{" "}
              <strong className="text-slate-300">
                {s2?.gpu_temp_c != null ? `${s2.gpu_temp_c}°C` : "Unavailable"}
              </strong>
            </span>
            <span>
              Power:{" "}
              <strong className="text-slate-300">
                {s2Det.gpu_power_watts != null
                  ? `${s2Det.gpu_power_watts}W${s2Det.gpu_power_limit_watts ? ` / ${s2Det.gpu_power_limit_watts}W` : ""}`
                  : "Unavailable"}
              </strong>
            </span>
            <span>
              Host:{" "}
              <strong className="text-slate-300">
                {s2?.cpu_percent != null
                  ? `CPU ${s2.cpu_percent}% · RAM ${s2.memory_percent ?? "?"}% · Disk ${s2.disk_percent ?? "?"}%`
                  : "Unavailable"}
              </strong>
            </span>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono text-slate-500">
            <span>
              GPU Updated:{" "}
              <strong className="text-slate-300">
                {formatAgeLabel(s2Det.gpu_last_success_timestamp)}
              </strong>
            </span>
            <span>
              Source:{" "}
              <strong className={s2GpuVerified ? "text-emerald-400" : "text-slate-400"}>
                {s2Det.telemetry_source || "health_probe_only"}
              </strong>
            </span>
          </div>
        </div>
      </div>

      {/* ================= HISTORICAL UTILIZATION TRENDS ================= */}
      {!compact && (
        <div className="pt-2 border-t border-slate-800/80 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <TrendingUp className="h-3.5 w-3.5 text-cyan-400" />
              <span className="text-xs font-bold text-slate-200">Historical Telemetry Timeline</span>
              <div className="flex flex-wrap rounded-md bg-slate-900 border border-slate-800 p-0.5 text-[10px] font-mono">
                {(
                  [
                    ["compute", "CPU / GPU"],
                    ["memory", "RAM / VRAM"],
                    ["gpu_env", "Temp / Power"],
                    ["kv_cache", "KV / tok/s"],
                    ["network", "Network"],
                    ["disk", "Disk"],
                    ["latency", "Latency"],
                  ] as Array<[MetricTab, string]>
                ).map(([tabId, label]) => (
                  <button
                    key={tabId}
                    onClick={() => setActiveMetricTab(tabId)}
                    className={`px-2 py-0.5 rounded transition-all ${
                      activeMetricTab === tabId
                        ? "bg-slate-800 text-white font-bold"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {/* Time Window Pills */}
            <div className="flex items-center gap-1 text-[10px] font-mono">
              {(["1h", "6h", "24h", "7d"] as const).map((w) => (
                <button
                  key={w}
                  onClick={() => setWindowRange(w)}
                  className={`px-2 py-0.5 rounded border transition-all ${
                    windowRange === w
                      ? "bg-cyan-950 text-cyan-300 border-cyan-700 font-bold"
                      : "bg-slate-900 text-slate-400 border-slate-800 hover:text-slate-200"
                  }`}
                >
                  {w.toUpperCase()}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono text-slate-400">
            <span>
              Coverage:{" "}
              <strong className="text-slate-300">
                {historyData?.available_range_start && historyData?.available_range_end
                  ? `${formatAxisTime(historyData.available_range_start, windowRange)} → ${formatAxisTime(historyData.available_range_end, windowRange)}`
                  : "No samples yet"}
              </strong>{" "}
              ({historyData?.prometheus_available ? "Prometheus TSDB" : "Snapshot Fallback"} ·{" "}
              {historyData?.resolution_seconds ? `${historyData.resolution_seconds}s step` : "auto"} ·{" "}
              {historyData?.retention_days_configured ?? 30}d retention)
            </span>
          </div>

          <div className="rounded-lg border border-slate-800/80 bg-slate-900/40 p-2">
            {isLoading && !historyData ? (
              <div className="flex h-36 items-center justify-center text-xs font-mono text-slate-500">
                <RefreshCw className="h-4 w-4 animate-spin text-cyan-400 mr-2" />
                Loading Historical Telemetry Series...
              </div>
            ) : (
              renderAreaChart()
            )}
          </div>

          {historyData?.stats && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1 text-[11px] font-mono">
              <div className="rounded border border-slate-800/80 bg-slate-900/60 p-1.5">
                <span className="text-slate-400 text-[10px] block">Verdictum App Avg CPU</span>
                <strong className="text-cyan-300 text-xs">
                  {renderStatVal(historyData.stats.server_1.cpu.avg)}
                </strong>{" "}
                <span className="text-[10px] text-slate-500">
                  (Peak: {renderStatVal(historyData.stats.server_1.cpu.max)})
                </span>
              </div>

              <div className="rounded border border-slate-800/80 bg-slate-900/60 p-1.5">
                <span className="text-slate-400 text-[10px] block">Verdictum App Avg RAM</span>
                <strong className="text-blue-300 text-xs">
                  {renderStatVal(historyData.stats.server_1.memory.avg)}
                </strong>{" "}
                <span className="text-[10px] text-slate-500">
                  (Peak: {renderStatVal(historyData.stats.server_1.memory.max)})
                </span>
              </div>

              <div className="rounded border border-slate-800/80 bg-slate-900/60 p-1.5">
                <span className="text-slate-400 text-[10px] block">Verdictum Cortex Avg GPU</span>
                <strong className="text-purple-300 text-xs">
                  {renderStatVal(historyData.stats.server_2.gpu.avg)}
                </strong>{" "}
                <span className="text-[10px] text-slate-500">
                  (Peak: {renderStatVal(historyData.stats.server_2.gpu.max)})
                </span>
              </div>

              <div className="rounded border border-slate-800/80 bg-slate-900/60 p-1.5">
                <span className="text-slate-400 text-[10px] block">Verdictum Cortex Avg Latency</span>
                <strong className="text-emerald-300 text-xs">
                  {renderStatVal(historyData.stats.server_2.latency.avg, " ms")}
                </strong>{" "}
                <span className="text-[10px] text-slate-500">
                  (Min: {renderStatVal(historyData.stats.server_2.latency.min, " ms")})
                </span>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
