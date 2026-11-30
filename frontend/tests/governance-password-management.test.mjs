import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const srcDir = path.resolve(__dirname, "../src");

test("API client exposes changeMyPassword and updateUser methods", () => {
  const apiSrc = fs.readFileSync(path.join(srcDir, "lib/api.ts"), "utf-8");
  assert.match(apiSrc, /customer\?: string \| null;/, "User type should include optional customer");
  assert.match(apiSrc, /async changeMyPassword\(/, "api.changeMyPassword must exist");
  assert.match(apiSrc, /\/auth\/change-password/, "changeMyPassword must call /auth/change-password");
  assert.match(apiSrc, /async updateUser\(/, "api.updateUser must exist");
  assert.match(apiSrc, /method:\s*"PATCH"/, "updateUser must send PATCH request");
});

test("Header exposes self-service Change Password control and preserves user profile testids", () => {
  const headerSrc = fs.readFileSync(path.join(srcDir, "components/layout/Header.tsx"), "utf-8");
  assert.match(headerSrc, /ChangePasswordModal/, "Header must render ChangePasswordModal");
  assert.match(headerSrc, /data-testid="header-change-password-btn"/, "Header must expose change password trigger");
  assert.match(headerSrc, /data-testid="header-user-name"/, "Header must preserve user name testid");
  assert.match(headerSrc, /data-testid="header-user-role"/, "Header must preserve user role testid");
});

test("Governance & Access page provides password reset, account edit, status toggle, and self-service modal", () => {
  const pageSrc = fs.readFileSync(path.join(srcDir, "app/governance-access/page.tsx"), "utf-8");
  assert.match(pageSrc, /Change My Password/, "Governance page must offer Change My Password");
  assert.match(pageSrc, /Reset Account Password/, "Governance page must include Admin Reset Account Password modal");
  assert.match(pageSrc, /Edit Account Details/, "Governance page must include Edit Account Details modal");
  assert.match(pageSrc, /api\.updateUser\(/, "Governance page must call api.updateUser");
  assert.match(pageSrc, /user-reset-password-/, "Table rows must expose reset password action testids");
  assert.match(pageSrc, /user-edit-/, "Table rows must expose edit account action testids");
  assert.match(pageSrc, /user-toggle-active-/, "Table rows must expose activate/deactivate toggle testids");
});
