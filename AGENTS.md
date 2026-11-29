# Verdictum AI (`SOC-AI-Agent`) — Antigravity Governance & Backlog.md Tracking Rules

> **Governance Precedence:** This file augments existing **UPLA (`FULL_WORKFLOW`)** rules configured in `.upla/config.json` and `~/.gemini/config/plugins/upla/rules/AGENTS.md`. UPLA safety invariants, security gates, Gate 1 (GitHub), and Gate 2 (Remote Deployment) remain mandatory and unchanged.

## 1. Centralized Backlog.md Configuration (Local-Only, Non-OneDrive)

- **Approved Package:** `backlog.md@1.57.4` (no auto-upgrades; no MCP integration; no third-party IDE extensions).
- **Task Prefix:** `VAI` (`Verdictum AI`).
- **Local Data & Tracking Store (Outside OneDrive):** `C:\Users\amits\backlog-projects\SOC-AI-Agent`
  - Backlog data: `C:\Users\amits\backlog-projects\SOC-AI-Agent\backlog\`
  - Tracking reports: `C:\Users\amits\backlog-projects\SOC-AI-Agent\docs\project-tracking\`
- **Security Invariants:**
  - `filesystemOnly: true` (`--no-git`), `remoteOperations: false`, `autoCommit: false`, `checkActiveBranches: false`, `bypassGitHooks: false`.
  - Browser dashboard restricted strictly to `http://127.0.0.1:6420` (`browser_hostname: "127.0.0.1"`). Never bind to `0.0.0.0` or LAN IPs.
  - Never store passwords, API keys, tokens, private keys, `.env` values, or customer-sensitive telemetry in Backlog.md tasks, docs, or tracking reports.
  - Never place `backlog/` or `/docs/project-tracking/` inside OneDrive or push backlog data to remote Git/SaaS.

### Exact CLI Invocation Pattern (Windows PowerShell)

```powershell
$env:BACKLOG_CWD = "C:\Users\amits\backlog-projects\SOC-AI-Agent"
& "$env:APPDATA\npm\backlog.cmd" task list --plain
& "$env:APPDATA\npm\backlog.cmd" milestone list --plain
& "$env:APPDATA\npm\backlog.cmd" doc list --plain
& "$env:APPDATA\npm\backlog.cmd" decision list --plain
& "$env:APPDATA\npm\backlog.cmd" browser --port 6420 --host 127.0.0.1 --no-open
```

*(Use `backlog.cmd` or `node "%APPDATA%\npm\node_modules\backlog.md\cli.js"` when PowerShell ExecutionPolicy blocks `.ps1` shims.)*

---

## 2. Mandatory Antigravity Agent Workflow

### A. At the Beginning of Every New Session
1. Retrieve current project context from Backlog.md (`task list`, `milestone list`, `doc list`).
2. Identify `In Progress`, `Blocked`, `Awaiting Approval`, and `Pending` tasks.
3. Review incomplete implementation plans (`C:\Users\amits\backlog-projects\SOC-AI-Agent\backlog\docs\plans\`) and the consolidated roadmap (`08_RECOMMENDED_CONSOLIDATED_ROADMAP.md`).
4. Avoid repeating already-verified `Completed` work and recommend the next logical action.

### B. Before Starting Any Development Activity
*(Only register actionable development requests; do NOT turn general questions or exploratory discussions into implementation tasks.)*
1. Retrieve existing project tasks (`backlog task list --plain`) and search for duplicates (`backlog search "<topic>" --plain`).
2. Review relevant implementation plans and roadmap milestones.
3. Identify dependencies (`--dep`) and blockers.
4. Register a new `VAI-*` task only if the actionable requirement is not already tracked; separate AI-proposed recommendations (`ai-recommendation` label, `Proposed` status) from approved scope (`approved-scope` label).
5. Record clear Acceptance Criteria (`--ac`) and Definition of Done items.
6. Update task status (`Planned` -> `In Progress`) and obtain required human/UPLA approvals before implementation.

### C. During Implementation
1. Keep task status accurate (`In Progress`, `Implemented`, `Testing`, `Security Review`, `UAT Validation`, `Blocked`).
2. Record actual implementation progress (`--notes`) and newly discovered bugs or gaps as separate linked tasks.
3. Update associated implementation plan documents and track any deviations from approved scope.
4. Record verifiable evidence references (`--ref`) and keep dependencies/blockers current.

### D. After Implementation
1. Execute applicable functional tests, regression tests, and security/UPLA governance checks.
2. Verify governance compliance and update documentation (`--ref`, `--final-summary`).
3. Record Git commit SHA references where available and UAT evidence where required.
4. **Evidence Gate:** Never mark a task `Completed` solely from memory or unverified claims. If acceptance criteria, security gates, or human/UPLA deployment approvals (Gate 1 / Gate 2) remain open, keep status at `Implemented`, `Testing`, `Awaiting Approval`, or `Unverified`.
5. Recalculate plan and roadmap completion percentages from actual linked task statuses and identify recommended next actions.

### E. At the End of Every Implementation Session
1. Reconcile actual work performed against registered `VAI-*` tasks.
2. Update task statuses, plan documents, and remaining work items.
3. Update associated milestones and verification evidence.
4. Generate a concise session summary citing verified evidence and open blockers.

---

## 3. Operational Boundaries & Limitations

- Workspace `AGENTS.md` rules guide Antigravity agents and **cannot guarantee** capture of every external conversation or enforce every state transition automatically without CLI usage and native Backlog.md Definition of Done / UPLA hook enforcement.
- Use native Backlog.md CLI commands (`backlog task create/edit/view`, `backlog doc create/update`, `backlog milestone`, `backlog decision`) rather than modifying Backlog.md internals.

---

## 4. Mandatory Permanent Architecture Maintenance Standard

> Every Verdictum AI implementation phase must audit and maintain the canonical Current Verdictum AI Intelligence Architecture document (`docs/architecture/CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md`), update its architecture revision history, verify consistency with the actual implementation, and update the existing Kanban Board architecture document. No implementation phase may be marked complete without architecture documentation reconciliation and evidence that the Kanban Board document is accessible through the authorized application UI.

Every future phase must document (either in `docs/architecture/ARCHITECTURE_CHANGELOG.md` and `CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md`, or explicitly record `NO ARCHITECTURAL CHANGE — VERIFIED`):
- Architecture before the change and after the change.
- Affected components and new or modified data flows.
- Security, database, caching, infrastructure, and deployment implications.
- Verified implementation status, known limitations, and architecture diagram changes.
- Run `python scripts/validate_architecture_docs.py` as part of release/CI verification.
