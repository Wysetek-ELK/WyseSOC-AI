# 01 — Architecture & Runtime Truth Audit

- **Commit:** `0c81b12817f490cae77402bfbbea1d44b656c013` | **Server 1 Dir:** `/opt/wysesoc-ai` | **Server 2:** `http://13.204.214.64:8000/v1` (`Qwen/Qwen3-14B-AWQ`, untouched).
- Verified production pipeline (`verdict_pipeline.py`) vs benchmark harness (`ais32_benchmark_service.py`) both construct SHA-256-sealed `VerifiedIntelligencePackage` objects and govern via `VerdictGovernanceEngine.govern()`. Noted one remaining alignment item (`VAI-25`): live triage uses `PolicyCompilerService` while Mode B uses `UniversalPromptEngine.compose_prompt`.
