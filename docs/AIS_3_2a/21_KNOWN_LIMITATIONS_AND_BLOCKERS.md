# 21 — Known Limitations & Blockers

1. Direct workstation access to Server 2 (`13.204.214.64:8000`) is firewalled to Server 1 only.
2. Live Admin credentials for triggering `/api/ais32/runs` on Server 1 are not stored in repo (so live Mode A/B/C GPU run remains `NOT_VERIFIED`).
3. `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST` does not exist in local `backend/ai_verdict.db`.
4. Pre-existing baseline failures in `test_database_migrations.py` & `test_phase1_security_controls.py` remain tracked in `VAI-18`.
