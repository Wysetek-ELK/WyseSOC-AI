# 04 — Deterministic Rule-Contract Certification (Phase D)

## Root Cause of All 3,862 Contracts Previously Being `PROVISIONAL`
- Legacy workflow exposed only `PROVISIONAL` / `APPROVED` / `REJECTED` and lacked a deterministic 16-point technical verification stage before human certification.
- Additionally, `classify_rule_support()` passed default `allow_cross_subpattern=False` and omitted `ast.subpatterns` checks, and legacy AST checks failed `PH_RULE_EXCESS_DNS_QUERY` & `PH_RULE_EXCESS_FAILED_LOGON_SERVER`.

## Lifecycle Implemented & Live Verification Run
- Lifecycle states in `ContractApprovalState`: `PROVISIONAL` -> `VERIFICATION_PENDING` -> `HUMAN_APPROVAL_PENDING` (16-point check passed, awaiting owner) -> `CERTIFIED` (`APPROVED` alias preserved) / `REJECTED` / `EXPIRED` / `SUPERSEDED`.
- Added `Tech Verify` (16-point matrix view) & `Certify` controls to Contract Inspector Drawer in UI.
- Executed `POST /api/ais32/contracts/verify-prioritized` across all **30** distinct rules in DEV20 + H100:
  - **21 rules PASSED 16/16 checks** -> transitioned to **`HUMAN_APPROVAL_PENDING`** (0 auto-certified).
  - **9 rules** -> **`VERIFICATION_PENDING`** with explicit blockers (`6` requiring historical statistical baseline threshold data `STATISTICAL_BASELINE_REQUIRES_HISTORICAL_WINDOW`; `4` blocked by the `6` unavailable FortiSIEM `Group@` dependencies under current `super/test` REST credentials).
