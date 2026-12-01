# 20 — Kanban Board & Architecture Documentation Synchronization (`m-9`)

- **Local Backlog Store (Non-OneDrive):** `C:\Users\amits\backlog-projects\SOC-AI-Agent`
- **Canonical Architecture Doc (`doc-9`):** Synchronized (`SHA-256 = c58e8ca87102805f0e8acb3e79f95c2d464a6c194a0dc838972a120605a6f799`, `validate_architecture_docs.py` = `OK`).
- **Backlog Milestone `m-9` Card Reconciliation:**

| Card ID | Status | AC Count | Operational Closeout Update Summary |
|---|---|---:|---|
| `VAI-38` | `Completed` | 3/3 | AIS 3.6 engineering & Server 1 live deployment verified (`8a82eef45c`). |
| `VAI-39` | `Blocked` | 0/3 | Live `POST /api/rules/reparse` completed (`3,263` executable / `599` needs attention / `14` executable incidents); 3 missing custom rules, 5 XML conflicts & K03 historical validity attestation remain open. |
| `VAI-40` | `Blocked` | 1/2 | AC #2 verified fail-closed (`UNKNOWN`/`ANALYST_REVIEW`); incident-weighted audit (`8` pilot deps = `97.84%` incidents) + FortiSIEM 7.6.0 export runbook complete; waiting manual FortiSIEM export (#1). |
| `VAI-41` | `Awaiting Approval` | 0/2 | 4 pilot contracts verified `PROVISIONAL`; valid OOXML `ORGANIZATIONAL_KNOWLEDGE_OWNER_TEMPLATE.xlsx` delivered; waiting owner approval in `/agent-intelligence-studio`. |
| `VAI-42` | `Blocked` | 0/2 | `40/40` `AIS_3_3_PILOT_COHORT` still `GT0_UNREVIEWED` (`29 GDC_NOC` + `11 Demo-SOC`); waiting 2 independent analyst accounts & blind GT-3 reviews. |
| `VAI-43` | `Blocked` | 1/3 | AC #1 completed live via `AIS36-DEV-20261201073348Z` on `Qwen/Qwen3-14B-AWQ` (`0` truncations, `0` unsafe definitive publications); AC #2–#3 blocked on `K03–K08`, `K13`, `K20`. |
