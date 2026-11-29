# 21 — Known Limitations & Blockers

1. Direct workstation access to Server 2 (`13.204.214.64:8000`) is firewalled to Server 1 only.
2. Server 1 deployment requires explicit UPLA Gate 1 (GitHub) & Gate 2 (Deployment) human approvals.
3. Live Admin credentials for `/api/ais32/runs` execution on Server 1 are not in repo.
4. `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST` does not exist in local `backend/ai_verdict.db`.
5. Pre-existing baseline failures in `test_database_migrations.py` & `test_phase1_security_controls.py` remain tracked in `VAI-18`.
