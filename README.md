# Verdictum AI (`SOC-AI-Agent`) — Enterprise SOC Incident Analysis & Governance Platform

> **Organization:** Wysetek Systems Technologists Pvt. Ltd.  
> **Documentation Entry Point:** [docs/INDEX.md](docs/INDEX.md)

**Verdictum AI** is an evidence-grounded, independently governed Security Operations Center (SOC) alert triage and detection-engineering platform designed for FortiSIEM incident workflows across a native two-server Linux architecture:

- **Server 1 (`verdictum-core-01`):** FastAPI backend (SQLAlchemy 2.x async + PostgreSQL + Alembic `024`), Next.js 16.4.5 frontend, Redis cache/broker, Celery workers, Nginx reverse proxy, and systemd services.
- **Server 2 (`verdictum-cortex-01`):** Local vLLM inference serving `Qwen/Qwen3-14B-AWQ` (`max_model_len=8192`).

## Core Architectural Invariants

1. **Native Deployment Only:** Bare-metal / Ubuntu Server LTS via `systemd` and Nginx (no Docker/Kubernetes).
2. **On-Premise Inference Only:** No external managed LLM APIs (`OpenAI`, `Anthropic`, `Gemini`, etc.).
3. **Deterministic + Governed Verdict Pipeline:** Evidence normalization, 3VL SIEM correlation, and independent `VerdictGovernanceEngine` (`ACCEPT`/`REPAIR`/`REPLACE`/`HOLD`) prevent ungrounded LLM verdicts.
4. **Zero Ground-Truth Leakage:** Historical closure fields (`HistoricalGroundTruth`) are strictly excluded from model-facing payloads and double-blind human review queues.
5. **Enterprise AAA & Multi-Tenant Isolation:** Bound JWTs (`jti`, `iss`, `aud`), rotating single-use refresh tokens, login lockout, and centralized `tenant_scope.py` enforcement.

## Quickstart & Verification

```bash
# Architecture & Feature Registry Validation
python scripts/validate_architecture_docs.py
python scripts/validate_feature_registry.py

# Backend Tests (from backend/)
./venv/bin/python -m pytest tests/test_ais_4_0_enterprise_security.py tests/test_ais_4_0a_security_closeout.py -q

# Frontend Tests & Build (from frontend/)
npm test && npm run build
```

For full documentation, runbooks, architecture specifications, and phase evidence, see [docs/INDEX.md](docs/INDEX.md).
