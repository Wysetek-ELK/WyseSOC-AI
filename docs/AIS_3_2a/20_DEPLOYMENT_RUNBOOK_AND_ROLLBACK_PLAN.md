# 20 — Deployment Runbook & Rollback Plan

Target: `172.26.41.240:/opt/wysesoc-ai` via UPLA Gate 1 (`git push` / GitHub SHA verification) and Gate 2 (`deployDir=/opt/wysesoc-ai`, `alembic upgrade head` -> `020_ais32a_hybrid_governance`, `systemctl restart verdictum-backend verdictum-worker verdictum-frontend`, health probe `http://172.26.41.240/api/health`). Rollback: `alembic downgrade 019_sentinel_chat_persistence` + previous release commit.
