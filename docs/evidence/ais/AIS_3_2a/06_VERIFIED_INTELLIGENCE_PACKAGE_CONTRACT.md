# 06 — Verified Intelligence Package Contract

Schema version `3.2a.1` defined in `backend/app/schemas/intelligence_package.py` and sealed via `IntelligencePackageBuilder.build_package` with SHA-256 `authoritative_facts_sha256`. Tampering triggers `GOVERNANCE HOLD -> NOT_ISSUED`. See `INTELLIGENCE_PACKAGE_SCHEMA.json`.
