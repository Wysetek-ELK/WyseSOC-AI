# 02 — Authenticated Server 1 Readiness Report

- Authenticated via `POST /api/auth/login` with short-lived in-memory bearer session (zero credentials persisted).
- `/api/health`: `200 OK`, PostgreSQL + Redis healthy, circuit breaker `CLOSED`.
- `/api/llm/config`: `model_name=Qwen/Qwen3-14B-AWQ`, `verified_max_model_len=8192`, `is_online=true`, `operating_mode=advisory`.
