# 15 — Automated Test Verification Report

Ran 10 backend pytest suites (`test_ais_3_2a_hybrid_governance.py` plus 9 regression suites): **85 passed, 0 failed**. Ran frontend `npm.cmd --prefix frontend test && npm.cmd --prefix frontend run build`: all Node test suites passed and `32/32` Next.js routes compiled cleanly. (Pre-existing known baseline failures in `test_database_migrations.py` & `test_phase1_security_controls.py` remain tracked in `VAI-18`.)
