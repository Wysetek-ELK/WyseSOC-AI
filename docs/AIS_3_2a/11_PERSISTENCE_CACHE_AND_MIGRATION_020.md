# 11 — Persistence, Cache Invalidation & Alembic Migration 020

Added `GovernanceDecisionRecord` (`ais32a_governance_decisions`) and `backend/alembic/versions/020_ais32a_hybrid_governance.py` (`down_revision=019_sentinel_chat_persistence`). Verified upgrade and downgrade on SQLite, `AIVerdictService` persistence, and `DeterministicCacheService` 7-component key invalidation.
