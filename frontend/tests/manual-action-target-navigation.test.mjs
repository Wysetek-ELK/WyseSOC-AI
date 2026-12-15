import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

test("ManualActionCenterPanel disables link prefetching, delegates same-route navigation, and wraps long scope text", () => {
  const panelSrc = fs.readFileSync(
    path.resolve("src/components/compact/ManualActionCenterPanel.tsx"),
    "utf-8"
  );
  const studioSrc = fs.readFileSync(
    path.resolve("src/app/agent-intelligence-studio/page.tsx"),
    "utf-8"
  );

  // Per-card Open Target View Link disables automatic preload/prefetch and supports onNavigateTarget
  assert.match(panelSrc, /onNavigateTarget\?:\s*\(navigationPath:\s*string,\s*action:\s*Record<string,\s*unknown>\)\s*=>\s*boolean\s*\|\s*void/);
  assert.match(panelSrc, /prefetch=\{false\}/);
  assert.match(panelSrc, /onNavigateTarget\(targetPath,\s*a\)/);
  assert.match(panelSrc, /e\.preventDefault\(\)/);
  assert.match(panelSrc, /min-w-0 break-words \[overflow-wrap:anywhere\]/);

  // Agent Intelligence Studio reacts to query param updates and wires handleNavigateManualActionTarget
  assert.match(studioSrc, /import\s*\{\s*useSearchParams\s*\}\s*from\s*"next\/navigation"/);
  assert.match(studioSrc, /const\s+searchParams\s*=\s*useSearchParams\(\)/);
  assert.match(studioSrc, /applyNavigationParams\(new URLSearchParams\(searchParamsKey\)/);
  assert.match(studioSrc, /const\s+handleNavigateManualActionTarget\s*=/);
  assert.match(studioSrc, /onNavigateTarget=\{handleNavigateManualActionTarget\}/);
});

test("ManualActionCenterPanel exposes Administrator-only Historical Gap Reconciliation and batch reopen controls", () => {
  const panelSrc = fs.readFileSync(
    path.resolve("src/components/compact/ManualActionCenterPanel.tsx"),
    "utf-8"
  );
  const apiSrc = fs.readFileSync(
    path.resolve("src/lib/api.ts"),
    "utf-8"
  );

  assert.match(apiSrc, /getHistoricalOrgGaps/);
  assert.match(apiSrc, /\/ais32\/manual-actions\/historical-org-gaps/);
  assert.match(apiSrc, /reopenHistoricalOrgGaps/);
  assert.match(apiSrc, /\/ais32\/manual-actions\/historical-org-gaps\/reopen/);

  assert.match(panelSrc, /data-testid="historical-org-gap-reconciliation"/);
  assert.match(panelSrc, /isAdmin && \(showHistoricalReconciliation \|\| statusFilter === "AUTO_RESOLVED"\)/);
  assert.match(panelSrc, /historicalData\.tenant_groups/);
  assert.match(panelSrc, /type="checkbox"/);
  assert.match(panelSrc, /reopenHistoricalOrgGaps/);
  assert.match(panelSrc, /reason\.length < 5/);
});
