# 25 — Regression and Existing System Integrity (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part G — Task G1)
- **Date:** 2026-11-30
- **Code Changes Made in FSI 0.1b:** **Zero** (documentation, architecture sync, Kanban updates, and sanitized evidence only). No deployment was triggered.

---

## 1. Environment & Integrity Verification Results

| Component / Invariant | Verification Method | Result |
|---|---|---|
| **Server 1 Application & Backend** | `GET http://172.26.41.240/api/health` | **`200 OK` (`healthy`)** — `environment="production"`, `version="1.0.0"`, PostgreSQL connected (`latency_ms=1.92`, `pool_size=20`), Redis reachable (`live_triage_queue_depth=0`). |
| **Server 1 Frontend** | `GET http://172.26.41.240:3000/login` | **`200 OK`** |
| **Server 2 (`Qwen/Qwen3-14B-AWQ`)** | Read-only via Server 1 `/api/health` (`local_llm`) | **`ONLINE`** (`endpoint_provenance="LIVE_PROVIDER"`, `circuit_breaker_state="CLOSED"`, `active_concurrent_slots=0/4`). Server 2 was never restarted, reconfigured, or benchmarked. |
| **AIS Policies, Deterministic Engine, Governance, Publication Safety** | `git status --short` + targeted pytest suites | **Unchanged & Verified** (`0` files modified under `backend/`, `frontend/`, `deployment/`, `scripts/`). |
| **Frozen Benchmarks & Certified Ground Truth** | `git status --short` + `test_phase1_security_controls.py` | **Unchanged & Verified** (`AIS_2_6E_FROZEN_20`, `AIS_3_0_INDEPENDENT_HOLDOUT_100`, `AIS_3_3_PILOT_COHORT`, `LOCKED_TEST`, `historical_ground_truth` untouched). |
| **Production FortiSIEM (`172.26.26.31`)** | No authenticated mutations or rule edits | **Unchanged** (`0` API write calls). |
| **Deployment Identity** | `upla-20261130-075724-439a51` + `git diff 1080e2d3..HEAD -- backend/ frontend/` | **`1080e2d3` in `/opt/wysesoc-ai`** (100% code parity with local `HEAD`). |
| **Architecture Docs Validation** | `.\backend\venv\Scripts\python.exe scripts\validate_architecture_docs.py` | **`PASS`** (`sha256=34dccc5ac9256ee3...`). |
| **Targeted Regression Tests** | `pytest backend/tests/test_fortisiem_pull.py backend/tests/test_fortisiem_multiworker_sync.py backend/tests/test_phase1_security_controls.py backend/tests/test_ais_3_3a_readiness.py backend/tests/test_rule_parser.py -q` | **`37 passed in 23.99s`** (`0` failures, `0` skipped). |
