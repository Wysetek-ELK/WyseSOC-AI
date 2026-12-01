# Verdictum AI — Token Optimization & Engineering Efficiency Policy

- **Effective Date:** 2026-12-01 (AIS 4.0a)
- **Status:** Active Project Standard

## 1. Purpose

Eliminate wasted LLM context and redundant token consumption caused by reading full historical phase directories, duplicating JSON/Markdown evidence, rewriting complete architecture documents, or running repetitive unmotivated checks.

## 2. Mandatory Rules

1. **Targeted Reading Only:** Read only source files relevant to the active task, the latest phase executive summary, and the latest acceptance/regression matrices. Use bounded line ranges and targeted search. Do not bulk-read historical phase folders.
2. **Reuse Verified Findings:** Reuse verified evidence from prior phases unless affected by code or environment changes.
3. **No Redundant Execution:** Do not repeatedly inspect unchanged files or re-execute identical test suites without a relevant change or diagnostic need.
4. **Concise Outputs:** Prefer structured command summaries over raw logs, large JSON dumps, or full directory listings.
5. **Compact Evidence (Max 5 Artifacts):** Consolidate phase evidence into at most five artifacts (`FINAL_REPORT.md`, `VERIFICATION_RESULTS.json`, `ACCEPTANCE_GATE_MATRIX.json`, `CHANGE_MANIFEST.json`, `SHA256SUMS.txt`). Do not duplicate Markdown and JSON prose or copy canonical architecture documents into phase evidence directories.
6. **Incremental Architecture & Kanban Sync:** Update only sections of `docs/architecture/CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md` and `VERDICTUM_AI_ENTERPRISE_PRODUCTION_ARCHITECTURE.md` affected by actual changes. If unchanged, record `NO ARCHITECTURAL CHANGE`. Synchronize Kanban primarily at phase closeout.
7. **Deterministic Tooling for Mechanical Work:** Use Python/shell scripts for file inventory, relocation, reference replacement, SHA-256 checksums, duplicate detection, test aggregation, and link validation.
8. **Quality & Safety Non-Negotiable:** Token optimization must never weaken security scans, skip required testing, or omit governance/rollback evidence. Report actual token usage only when exposed by verified environment metrics; never fabricate savings.
