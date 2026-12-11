# 03 — Verified Organizational Authorization Onboarding (Phase C)

## Inventory vs Explicit Authorization Separation
- Preserved all **36** `APPROVED` non-authorizing inventory records (`17` `Demo-SOC`, `14` `GDC_NOC`, `5` `Super`; `AUTHORIZATION_CLASSIFICATION = VERIFIED_INVENTORY` / `DESCRIPTIVE_INTELLIGENCE`).
- **0** authorizing records were fabricated or auto-approved on behalf of tenant owners (`approved_authorizing_records = 0`).
- Added `AUTHORIZED_APPLICATION` and `AUTHORIZED_SERVICE` to `SUPPORTED_CONTEXT_TYPES` alongside `AUTHORIZED_SCANNER`, `AUTHORIZED_DNS_SERVER`, `AUTHORIZED_DATA_TRANSFER`, `MAINTENANCE_WINDOW`, etc.
- Surfaced `authorization_classification` badge and explicit tenant filtering in [Ais32IntelligencePanel.tsx](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx).

## Root-Cause Reassessment of 53+ Previously Missing-Context Failures
- Many `HEAVY_TCP_HOST_SCAN*` and `ANOMALY_TRAFFIC_DENIED_*` FPs previously attributed to missing authorization were actually deterministic telemetry/normalization gaps (5 browsing scans recovered on H100, 2 on DEV20; bogon & domestic zero-byte denies recovered without fabricating auth).
- True remaining human-authorization items requiring tenant-owner approval: **13** tenant-scoped buckets on H100 (scans, external transfers, firewall config changes, unapproved DNS resolvers) and **12** on DEV20 (see `MANUAL_ACTIONS_REQUIRED.json`).
