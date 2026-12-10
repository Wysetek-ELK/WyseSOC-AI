# AIS 4.2a — Verdict Error Analysis & Phase F Recovery (Phase F)

## 1. Phase F Fixes Deployed (`41180ff2befd5d43f33593582266a53119d2b593`)
1. `model_claim_extractor.py`: Expanded negative reputation qualifier regex (`no confirmed/verified/observed malicious activity`) preventing false `UNSUPPORTED_PREDICATE` rejections (`16133` Pattern); added `telemetry.log_detail`/`security.alert_title` alias compatibility (`7301`/`6901`).
2. `modular_verdict_validator.py` & `verdict_semantics_engine.py`: Added `AIS42A-` profile recognition and bogon zero-receive `FALSE_POSITIVE` support (`5119`, `12609`).
3. `universal_prompt_engine.py`: Added isolated `_ARCHETYPE_GUIDANCE_AIS42A` clarifying `PHL_INFO`/active-EPS operational delay alerts, sustained foreign inbound perimeter probing, supervisor logon brute-force/lockouts vs `ipsec-tunnel-down` misfires, MISP feed hits, and blocked outbound IPS without verified scanner context.

## 2. Remaining Error & Non-Definitive Breakdown on `AIS42A-CANDIDATE` (Tier B1, N=120)
Total non-exact binary verdicts (wrong definitive + abstained binary): **84**
- **1. LLM reasoning limitation**: `18` incidents
- **10. Ground truth ambiguity**: `4` incidents
- **3. Missing raw telemetry**: `6` incidents
- **4. Missing verified organizational context**: `53` incidents
- **7. Validator defect**: `3` incidents

| FID | Rule ID | GT | Raw | Validated | Root Cause Category |
|---|---|---|---|---|---|
| `155` | `PH_RULE_UNAUTH_DNS_QUERY` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `12331` | `PH_RULE_HEAVY_TCP_PORT_SCAN` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `11990` | `PH_RULE_FGT_Config_Change` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `10548` | `PH_RULE_LARGE_OUTBOUND_XFER` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `18988` | `PH_RULE_EXCESS_DENY_EXT_COUNTRY` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 1. LLM reasoning limitation |
| `8562` | `PH_RULE_HEAVY_TCP_HOST_SCAN` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `12942` | `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `12058` | `PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `5563` | `PH_RULE_HEAVY_TCP_PORT_SCAN` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `15755` | `PH_RULE_ANOMALY_DNS_DEST` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `10534` | `PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 1. LLM reasoning limitation |
| `12450` | `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST` | `TRUE_POSITIVE` | `FALSE_POSITIVE` | `FALSE_POSITIVE` | 10. Ground truth ambiguity |
| `4470` | `PH_RULE_HEAVY_TCP_HOST_SCAN` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `12116` | `PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `12117` | `PH_RULE_LARGE_OUTBOUND_XFER` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `8777` | `PH_RULE_EXCESS_DENY_SRC` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 1. LLM reasoning limitation |
| `141` | `PH_RULE_EXCESS_DENY_EXT_COUNTRY` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `5595` | `PH_RULE_CLEARTEXT_PWD_OUTBOUND` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `7572` | `PH_RULE_UNAUTH_DNS_QUERY` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `14205` | `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `8411` | `PH_RULE_ANOMALY_TRAFFIC_DENIED_INBOUND_PORT` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `14259` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 3. Missing raw telemetry |
| `15811` | `PH_RULE_ANOMALY_DNS_DEST` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `12542` | `PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `10723` | `PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT` | `FALSE_POSITIVE` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | 1. LLM reasoning limitation |
| `8714` | `PH_RULE_EXCESS_DNS_QUERY` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `8833` | `PH_RULE_EXCESS_DENY_SRC` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 3. Missing raw telemetry |
| `12543` | `PH_RULE_LARGE_OUTBOUND_XFER` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `2043` | `PH_RULE_EXCESS_DENY_EXT_COUNTRY` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 1. LLM reasoning limitation |
| `14341` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 3. Missing raw telemetry |
| `13960` | `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `13947` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` | `TRUE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 3. Missing raw telemetry |
| `14263` | `PH_RULE_ANOMALY_DNS_DEST` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
| `16164` | `PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT` | `FALSE_POSITIVE` | `TRUE_POSITIVE` | `TRUE_POSITIVE` | 1. LLM reasoning limitation |
| `11055` | `PH_RULE_HEAVY_TCP_HOST_SCAN` | `FALSE_POSITIVE` | `REQUIRES_ATTENTION` | `REQUIRES_ATTENTION` | 4. Missing verified organizational context |
