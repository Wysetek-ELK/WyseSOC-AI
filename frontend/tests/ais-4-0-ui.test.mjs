import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

test("AIS 4.0 Security: removes JWT localStorage persistence and adds sliding HttpOnly refresh", () => {
  const apiSrc = fs.readFileSync(path.resolve("src/lib/api.ts"), "utf-8");
  const ctxSrc = fs.readFileSync(path.resolve("src/context/AppContext.tsx"), "utf-8");

  assert.doesNotMatch(apiSrc, /ai_verdict_token/, "api.ts must not store/read JWT in localStorage");
  assert.doesNotMatch(ctxSrc, /ai_verdict_token/, "AppContext.tsx must not store/read JWT in localStorage");
  assert.match(apiSrc, /attemptCookieSessionRefresh/);
  assert.match(apiSrc, /\/auth\/refresh/);
  assert.match(apiSrc, /credentials:\s*"include"/);
});

test("AIS 4.0 UI Clarity: Sidebar gates engineering routes cleanly and Header shows tenant scope", () => {
  const sidebarSrc = fs.readFileSync(path.resolve("src/components/layout/Sidebar.tsx"), "utf-8");
  const headerSrc = fs.readFileSync(path.resolve("src/components/layout/Header.tsx"), "utf-8");
  const overviewSrc = fs.readFileSync(path.resolve("src/app/page.tsx"), "utf-8");

  assert.match(sidebarSrc, /adminOnly:\s*true/);
  assert.match(sidebarSrc, /isAdmin \|\| !it\.adminOnly/);
  assert.match(headerSrc, /data-testid="header-user-tenant"/);
  assert.match(overviewSrc, /data-testid="soc-quick-actions"/);
  assert.match(overviewSrc, /isAdmin && <ServerInfrastructureMonitor/);
});

test("AIS 4.0 Sentinel UX: smart scroll respects manual reading position with Jump to latest", () => {
  const chatSrc = fs.readFileSync(path.resolve("src/app/soc-chatbot/page.tsx"), "utf-8");
  assert.match(chatSrc, /chatViewportRef/);
  assert.match(chatSrc, /isNearBottomRef/);
  assert.match(chatSrc, /handleViewportScroll/);
  assert.match(chatSrc, /Jump to latest/);
});
