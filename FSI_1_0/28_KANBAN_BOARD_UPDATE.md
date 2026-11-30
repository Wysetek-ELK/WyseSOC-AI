# 28 — Kanban Board Update

- **CLI Used:** Native `backlog.md@1.57.4` CLI (`$env:BACKLOG_CWD = "C:\Users\amits\backlog-projects\SOC-AI-Agent"`, strictly outside OneDrive).
- **Updated Tasks & Documents:**
  - **`VAI-35` (FSI 0.1b):** Transitioned `Blocked -> Deferred` with explicit implementation note recording FSI 1.0 ADR adoption (FortiSIEM GUI XML acquisition primary; FSI 0.1c remote rule API discovery deferred/superseded; `FORTISIEM_REMOTE_RULE_FETCH_ENABLED=False`; native API feasibility NOT marked verified).
  - **`VAI-8` (Deploy Authoritative FortiSIEM XML Rule Exporter Sync Pipeline):** Transitioned `Pending -> Awaiting Approval`; Definition of Done #1, #2, #3 checked with Stage-1 metrics (`200/200` `Rule (1).xml` rules: `182 EXECUTABLE`, `15 DEPENDENCY_REQUIRED`, `2 PARTIALLY_SUPPORTED`, `1 UNSUPPORTED`, `0 INVALID`); Acceptance Criteria #1 & #2 kept unchecked (`[ ]`) honestly until Server 1 live XML import & Gate G1 pass post-Gate 2 deployment.
  - **`doc-9` (Current Verdictum AI Intelligence Architecture):** Synced Sections 1–18 with FSI 1.0 architecture updates and XML-to-Verdict + updated ER Mermaid diagrams via native `backlog.md/cli.js doc update doc-9`.
