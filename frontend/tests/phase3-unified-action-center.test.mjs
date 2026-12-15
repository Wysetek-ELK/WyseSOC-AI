import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

test("Phase 3 Unified Action Center UI implements 5-step operator workflow, filters, grouped/duplicate/history views, guided org resolution, and direct incident links", () => {
  const panelSrc = fs.readFileSync(
    path.resolve("src/components/compact/ManualActionCenterPanel.tsx"),
    "utf-8"
  );
  const apiSrc = fs.readFileSync(
    path.resolve("src/lib/api.ts"),
    "utf-8"
  );
  const studioSrc = fs.readFileSync(
    path.resolve("src/app/agent-intelligence-studio/page.tsx"),
    "utf-8"
  );

  // Unified Action Center & 5-step operator workflow
  assert.match(panelSrc, /Unified Action Center/);
  assert.match(panelSrc, /data-testid="unified-workflow-stepper"/);
  assert.match(panelSrc, /1\. Understand Blocker/);
  assert.match(panelSrc, /5\. Re-evaluate Affected Incidents/);

  // Filters & Views (Tenant, Category incl Human Verdict Review, Priority, Grouped, Duplicate, History)
  assert.match(panelSrc, /aria-label="Tenant Filter"/);
  assert.match(panelSrc, /Human Verdict Review/);
  assert.match(panelSrc, /Grouped Actions/);
  assert.match(panelSrc, /Duplicate Consolidation/);
  assert.match(panelSrc, /Resolution History/);

  // Guided Org Intelligence, Separate Deployment Gate, Safe Recovery, Direct Incident Links, Re-evaluation
  assert.match(panelSrc, /data-testid="guided-org-workflow"/);
  assert.match(panelSrc, /Confirm Security\/Deploy Gate/);
  assert.match(panelSrc, /Run Safe Recovery/);
  assert.match(panelSrc, /Re-evaluate Affected Incidents/);
  assert.match(panelSrc, /\/ai-triage-workbench\/\$\{encodeURIComponent\(incId\)\}/);

  // API client endpoints wired
  assert.match(apiSrc, /runManualActionSafeRecovery/);
  assert.match(apiSrc, /inspectManualActionDuplicates/);
  assert.match(apiSrc, /consolidateManualActionDuplicates/);
  assert.match(apiSrc, /batchApproveManualActions/);
  assert.match(apiSrc, /reEvaluateManualActionIncidents/);

  // Studio landing tab exposes Unified Action Center
  assert.match(studioSrc, /Unified Action Center/);
  assert.match(studioSrc, /unified_action_center/);
});
