# 12 — Rule Management UI Design & Verification

- **Route Updated (`frontend/src/app/detection-intelligence/page.tsx` + `frontend/src/lib/api.ts`):**
  - Header titled **Rule Management** with calm non-technical subtitle: *"Rule definitions are managed through FortiSIEM XML imports."*
  - **4 Summary Cards:** `Total Rules`, `Executable Rules`, `Needs Attention`, `Incident Mapping Coverage` driven live from `GET /api/rules/stats`.
  - **Search & Filters:** Search bar plus Category, XML Readiness (`All Readiness States`, `Executable`, `Needs Attention`, `Dependency Required`, `Unsupported Syntax`, `Needs XML Import`), and Production Readiness filters (`All Production Readiness`, `Blocked / Incomplete`, `Ready for Approval`), `SIEM Status` badge (`SIEM ACTIVE`), and sticky-right `Action` link into `/agent-intelligence-studio?rule_id=...`.
  - **Rule Details Drawer (5 Tabs):** `Overview`, `Detection Logic` (human-readable conditions, grouping, window), `Dependencies`, `Versions` (immutable version history + Admin `Activate` button), and `Original XML` (safe copyable code viewer).
  - **Admin Import Wizard (4 Steps):** File upload (`< 10 MB`), staged Preview diff (`new`, `unchanged`, `updated`, `metadata_upgrade`, `conflict`, `dependency_warning`, `unsupported`, `invalid`), Commit progress, and Confirmation summary — plus **Import History** modal backed by `/api/rules/xml/import-history`.
- **Verification:** `npm.cmd --prefix frontend test` (**19/19 suites PASSED**), `npm.cmd --prefix frontend run build` (**32/32 routes compiled, 0 TypeScript errors**).
