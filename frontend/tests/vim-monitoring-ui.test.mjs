import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

test("VIM 1.0 UI: separates Physical GPU VRAM from vLLM KV Cache and gates GPU LIVE on verified freshness", () => {
  const monitorSrc = fs.readFileSync(
    path.resolve("src/components/system/ServerInfrastructureMonitor.tsx"),
    "utf-8"
  );

  assert.match(monitorSrc, /Physical GPU VRAM/);
  assert.match(monitorSrc, /vLLM KV Cache Occupancy/);
  assert.match(monitorSrc, /GPU Compute Load/);
  assert.match(monitorSrc, /s2GpuFreshness === "LIVE" && s2GpuVerified/);
  assert.match(monitorSrc, /KV\/QUEUE ONLY/);
  assert.match(monitorSrc, /GPU \{s2GpuFreshness\}/);
  // Must never fall back missing GPU values to CPU % or fake 20ms latency
  assert.doesNotMatch(monitorSrc, /pt\.gpu_percent \?\? pt\.cpu_percent/);
  assert.doesNotMatch(monitorSrc, /pt\.latency_ms \|\| 20\.0/);
});

test("VIM 1.0 UI: implements 5s live polling, AbortController cleanup, tab visibility pause, and backoff", () => {
  const monitorSrc = fs.readFileSync(
    path.resolve("src/components/system/ServerInfrastructureMonitor.tsx"),
    "utf-8"
  );
  const apiSrc = fs.readFileSync(path.resolve("src/lib/api.ts"), "utf-8");

  assert.match(monitorSrc, /BASE_LIVE_POLL_MS = 5000/);
  assert.match(monitorSrc, /new AbortController\(\)/);
  assert.match(monitorSrc, /visibilitychange/);
  assert.match(monitorSrc, /Math\.pow\(2, failureStreakRef\.current\)/);
  assert.match(apiSrc, /getServersLive\(signal\?: AbortSignal\)/);
  assert.match(apiSrc, /getServersHistory\(\s*window: string = "24h",\s*metric: string = "overview",\s*signal\?: AbortSignal/);
});

test("VIM 1.0 UI: exposes 1H/6H/24H/7D filters, metric selector, coverage range, and preserves RBAC", () => {
  const monitorSrc = fs.readFileSync(
    path.resolve("src/components/system/ServerInfrastructureMonitor.tsx"),
    "utf-8"
  );
  const pageSrc = fs.readFileSync(path.resolve("src/app/page.tsx"), "utf-8");
  const infSrc = fs.readFileSync(path.resolve("src/app/inference-control/page.tsx"), "utf-8");

  for (const w of ['"1h"', '"6h"', '"24h"', '"7d"']) {
    assert.ok(monitorSrc.includes(w), `Missing historical window ${w}`);
  }
  for (const tab of ['"compute"', '"memory"', '"gpu_env"', '"kv_cache"', '"network"', '"disk"', '"latency"']) {
    assert.ok(monitorSrc.includes(tab), `Missing historical metric tab ${tab}`);
  }
  assert.match(monitorSrc, /available_range_start/);
  assert.match(monitorSrc, /retention_days_configured/);
  assert.match(pageSrc, /isAdmin && <ServerInfrastructureMonitor/);
  assert.match(infSrc, /AdminRouteGuard/);
});

test("VIM 1.0a UI: distinguishes OPTIMAL, PARTIAL, DEGRADED, and OFFLINE infrastructure states", () => {
  const monitorSrc = fs.readFileSync(
    path.resolve("src/components/system/ServerInfrastructureMonitor.tsx"),
    "utf-8"
  );
  const apiSrc = fs.readFileSync(path.resolve("src/lib/api.ts"), "utf-8");

  for (const state of ["OPTIMAL", "PARTIAL", "DEGRADED", "OFFLINE"]) {
    assert.ok(monitorSrc.includes(`"${state}"`), `Missing status badge handling for ${state}`);
    assert.ok(apiSrc.includes(`"${state}"`), `Missing API union type for ${state}`);
  }
  assert.match(monitorSrc, /system_health_reason/);
});
