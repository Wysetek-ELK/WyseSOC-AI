# AIS 4.2c — Consolidated Manual Action Execution Guide

All manual items below block either deployment/benchmarking or operational publication. Development and offline validation proceeded cleanly without blocking.

1. **UPLA Gate 1 (GitHub Sync) & Gate 2 (Server 1 Deploy)** — Respond to Antigravity UPLA `ask_question` prompts to sync `feat/vim-1.0-infrastructure-monitoring`, migrate Alembic `025`, and unlock live Mode B/C GPU benchmarking on Server 1 + Server 2.
2. **25 Tenant Organizational Authorization Buckets (13 H100 + 12 DEV20)** — Navigate to `/agent-intelligence-studio?tab=organizational_intelligence`, filter tenant (`Demo-SOC` / `GDC_NOC`), enter authoritative CMDB/ITSM ticket evidence + effective/expiry dates + allowed entities/ports, ensure `EXPLICIT_AUTHORIZATION`, and approve (Role: *Tenant Owner / SOC Admin*).
3. **21 Rule Contract Certifications (`HUMAN_APPROVAL_PENDING`)** — Navigate to `/agent-intelligence-studio` -> Select Rule -> Contract/Prompt approval view -> Review AST & Evidence Contract -> Approve (Role: *Detection Engineer / SOC Lead*).
4. **9 Blocked Rule Contracts (`VERIFICATION_PENDING`) & 6 Missing FortiSIEM Dependencies** — Navigate to `/detection-intelligence` and `/agent-configuration` -> SIEM Connectors, supply read-only privileged FortiSIEM credentials or offline XML/watchlist exports for `PH_SYS_DEVICE_Server, PH_SYS_EVENT_CodeInjectionExploit, PH_SYS_EVENT_HostLogonFailure, PH_SYS_EVENT_HostLogonSuccess, PH_SYS_EVENT_MultipleHostLogonFailure, PH_SYS_MAL_IP_MISP` plus historical baseline windows (Role: *FortiSIEM Admin / Detection Engineer*).
5. **2 Optional GT Clarifications (`16135`, `12450`)** — `/human-review-queue` (Role: *Adjudicator / SOC Lead*). Do not edit locked frozen cohorts silently.

Full machine-readable inventory: `docs/AIS_4_2c/MANUAL_ACTIONS_REQUIRED.json`.
