# Stage A — Existing Application Architecture Audit

Captured against baseline commit `56b312252f0c7b96d3e7f1dd6d43747ccd1bd2fb` prior to AIS 4.0 mutations:
- **Schema:** 59 SQLAlchemy tables (`backend/alembic/versions/001`..`023_ais36a_dependency_governance_fields`).
- **Security/AAA Gaps Identified:** JWT lacked `jti`/`iss`/`aud`/revocation; `localStorage("ai_verdict_token")` mirrored `HttpOnly` cookie; `/api/audit` allowed `SOC Analyst` global reads without tenant scope; `dashboard`, `investigations/<built-in function id>`, `learning`, `tokens`, `telemetry`, `imports`, `evaluations`, `dry-run`, `pilot`, `verdict-intelligence`, and `ais32/overview|contracts` lacked consistent tenant scoping; `main.py` contained runtime `ALTER TABLE users ADD COLUMN customer` DDL and duplicate `/api/api/health` & `/api/api/metrics` mounts.
- **Performance Gaps Identified:** `/api/ais32/overview` & `/contracts` performed 2 sequential queries per rule (`~7,724` DB round-trips for 3,862 rules); `/api/rules/stats` hydrated all full `Rule` ORM objects; `ensure_all_incidents_have_investigations()` scanned via `NOT IN`.
- **Frontend Debt Identified:** ESLint baseline `440 errors, 254 warnings (694 total)`; `13` shadowed legacy route pages + `7` zero-ref SVG/TSX files; 14-item engineering-heavy sidebar shown to all roles; unconditional `scrollIntoView` fighting manual reading in `/soc-chatbot`.
