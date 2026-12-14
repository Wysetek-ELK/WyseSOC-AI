import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND_SRC = path.resolve(__dirname, "../src");

test("AIS 4.2h: RuleContractManagementPanel implements Priority Certification Queue, P0 filter, Select All Eligible, and confirmation dialog", () => {
  const filePath = path.join(FRONTEND_SRC, "components/compact/RuleContractManagementPanel.tsx");
  const content = fs.readFileSync(filePath, "utf-8");

  assert.match(content, /data-testid="priority-certification-queue"/, "Must expose Priority Certification Queue");
  assert.match(content, /Priority Tier Filter/, "Must include P0-P3 priority filter");
  assert.match(content, /Select All Eligible/, "Must support Select All Eligible within active filter");
  assert.match(content, /data-testid="contract-certification-confirm-dialog"/, "Must render dedicated confirmation dialog");
  assert.match(content, /Mandatory Review Notes/, "Confirmation dialog must require review notes");
});

test("AIS 4.2h: Ais32IntelligencePanel review queue implements epistemic legend, tenant grouping, type filter, scope edit, and confirmation dialog", () => {
  const filePath = path.join(FRONTEND_SRC, "components/compact/Ais32IntelligencePanel.tsx");
  const content = fs.readFileSync(filePath, "utf-8");

  assert.match(content, /3\. Configured Tech Permission/, "Must distinguish Configured Tech Permission from Explicit Auth");
  assert.match(content, /Queue Authorization Type Filter/, "Must include authorization-type filter");
  assert.match(content, /Group by Tenant/, "Must support tenant-wise grouping");
  assert.match(content, /Edit Scope/, "Must support inline scope editing");
  assert.match(content, /data-testid="org-auth-confirm-dialog"/, "Must render dedicated org authorization confirmation dialog");
});

test("AIS 4.2h: ManualActionCenterPanel displays 5 workflow buckets and completion criteria", () => {
  const filePath = path.join(FRONTEND_SRC, "components/compact/ManualActionCenterPanel.tsx");
  const content = fs.readFileSync(filePath, "utf-8");

  assert.match(content, /READY_FOR_HUMAN_APPROVAL/, "Must include Ready for Human Approval bucket");
  assert.match(content, /REQUIRES_EXTERNAL_FORTISIEM_ACCESS/, "Must include Requires FortiSIEM Access bucket");
  assert.match(content, /Completion Criteria:/, "Must display completion criteria");
});
