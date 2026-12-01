# Verdictum AI — Engineering & Testing Standards

- **Token Optimization Standard:** [TOKEN_OPTIMIZATION_POLICY.md](TOKEN_OPTIMIZATION_POLICY.md)
- **Governance:** UPLA (`FULL_WORKFLOW`) + local-only Backlog.md (`VAI-*`) + permanent architecture validation (`scripts/validate_architecture_docs.py`).

## 1. Verification Commands

- **Architecture Docs Validator:** `python scripts/validate_architecture_docs.py`
- **Feature Registry Validator:** `python scripts/validate_feature_registry.py`
- **Backend Regression:** `cd backend && .\venv\Scripts\python.exe -m pytest <suites> -q`
- **Frontend Unit & Build:** `cd frontend && npm.cmd test && npm.cmd run build`
- **Isolated Lint & Dependency Audits:**
  - `ruff check backend/app` (use isolated dev tool venv; never install dev tools on Server 1)
  - `pip-audit -r backend/requirements.txt`
  - `cd frontend && npm.cmd run lint && npm.cmd audit`
