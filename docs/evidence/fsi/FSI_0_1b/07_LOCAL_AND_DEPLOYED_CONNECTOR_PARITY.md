# 07 — Local and Deployed Connector Parity (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part B — Task B2)
- **Date:** 2026-11-30

---

## 1. Evidence Category Separation

| Category | Source & Verification Status |
|---|---|
| **`LOCAL_IMPLEMENTATION`** | Git branch `feature/phase3-compact-ui` @ `278643d18d503e784539d9256d4765d97bb66a8e`. Verified directly from workspace files. |
| **`DEPLOYED_IMPLEMENTATION`** | Server 1 (`/opt/wysesoc-ai`) deployed at Git SHA `1080e2d33021085866c5a0692706e9534d04ad46` via `upla-20261130-075724-439a51` (`DEPLOYED_AND_VERIFIED`). `git diff --name-only 1080e2d3..HEAD -- backend/ frontend/ deployment/ scripts/` returned **0 changed files** — proving 100% code parity between deployed `1080e2d3` and local `HEAD`. |
| **`RUNTIME_EFFECTIVE_CONFIGURATION`** | Confirmed by administrator & UI (`https://172.26.26.31`, `super/test`, timeout `25s`, `mock_fallback=false`, `verify_ssl=false`), while direct runtime `.env` / `fortisiem_config_state.json` inspection on Server 1 is `BLOCKED` by UPLA SSH hook + `401` API auth. |

---

## 2. SHA-256 Hashes of Core Connector & Parser Files (`1080e2d3` == `HEAD`)

| File | Bytes | SHA-256 |
|---|---|---|
| `backend/app/services/fortisiem_service.py` | 143,776 | `cc3e90360da4e41bcb91943413cb78527e972fa3f09a41b8558ef43e33b9d661` |
| `backend/app/api/fortisiem.py` | 16,888 | `2cbe0c3eeb864cdb6bac0b722b704dfc54f7ff1265df5061af1865b2f9de7947` |
| `backend/app/services/fortisiem_scheduler.py` | 34,333 | `652978e78f552195d461d3ca605a2afdda6dabfdb7d14fc526232c4a1ad70c18` |
| `backend/app/services/ingestion_service.py` | 35,267 | `74bf41fdbf70ca5195808fa76e4db48d5455d40318863bb630372a371bbc72dd` |
| `backend/app/services/deterministic_rule_engine.py` | 51,739 | `7dc9c6f6855f2117d7bbd5d076cb369c5241821bbd8a8d08a3d459bebd54ebda` |
| `backend/app/services/rule_intelligence_analyzer.py` | 31,377 | `03d324106c288538979e5f0f14c51af118e6fd52fec8796d0c6a973ab64bc093` |
| `backend/app/services/rule_intelligence_engine.py` | 40,716 | `9902be12e204f274fe8eb27cd910132328c54f3e8a7f722c86ce399d7fdcbc39` |
| `backend/app/models/rule.py` | 1,750 | `c0e720aa14c9b51be7059dc21fe22d47064f9806488c5e8d9a2cd7442b0fbd80` |
| `backend/app/models/incident.py` | 5,924 | `e89796ff2235536cd8af9ff85e424ac14136cbe7c73c63e37ddd63bced47ed27` |
| `backend/app/config.py` | 9,739 | `d3399177cbbfa1c15f1c4d823b8a06f76277929a5c76319da4a0aaf2f15b20e1` |
