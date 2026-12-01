# 04 — Rule Syntax and Dependency Inventory (`FSI 1.0`)

- **Phase:** `FSI 1.0` (Phase B)
- **Source Artifact:** `C:\Users\amits\Downloads\Rule (1).xml` (`200` rules)

---

## 1. Expression & Operator Inventory

| Construct | Occurrences | Parser Action in FSI 1.0 |
|---|---:|---|
| `=` / `!=` | `152` / `4` | Supported (equality / inequality) |
| `>=` / `>` / `<` | `4` / `6` / `1` | Supported (numeric comparisons) |
| `AND` / `OR` / `NOT` | `46` / `5` / `7` | Supported (recursive-descent 3VL boolean AST) |
| `IN` | `32` | Supported for literal lists; marked `DEPENDENCY_REQUIRED` when referencing `Group@...` |
| `CONTAIN` / `NOT CONTAIN` | `35` / `1` | **Added to parser** (existing parser only recognized plural `CONTAINS`/`NOT CONTAINS`) |
| `REGEXP` | `4` | **Fixed parenthesized string unwrapping** `REGEXP ("...")`; marked `DEPENDENCY_REQUIRED` for `REGEXP (Group@...)` |
| `IS NOT NULL` | `6` | Supported via explicit field availability |
| `COUNT(*) >= N` | `194` | Supported (`>=1`: 186, `>=2`: 1, `>=5`: 4, `>=10`: 3) |
| `COUNT(DISTINCT attr) >= N` | `3` | **Fixed `_resolve_event_attr` lookup** (`receiverMailAddr`: 2, `destDomain`: 1) |
| `AVG(healthScore)` + `DeviceToCMDBAttr(...)` | `6` rules (`9` `AVG` calls) | Marked `DEPENDENCY_REQUIRED` (requires CMDB device attribute threshold resolution) |
| Multi-`SubPattern` + `FOLLOWED_BY` / `GlobalConstr` | `3` rules | Preserved verbatim in AST/metadata; classified `UNSUPPORTED` (fail-closed) for deterministic correlation |
| Empty `GroupEvtConstr` | `2` subpatterns | Handled safely (no crash; count threshold omitted on those subpatterns) |

---

## 2. External Dependency Inventory

### A. Input Dependencies (`32` Unique `Group@...` across `34` occurrences + `2` `DeviceToCMDBAttr` attributes)
- **Device Groups (`3` unique, `4` occurrences):** `Group@PH_SYS_DEVICE_NETWORK_IPS` (2), `Group@PH_SYS_DEVICE_Network` (1), `Group@PH_SYS_DEVICE_Server` (1)
- **Event Groups (`27` unique, `28` occurrences):** `Group@PH_SYS_EVENT_ARPExploit`, `Group@PH_SYS_EVENT_AppLogonFailure`, `Group@PH_SYS_EVENT_AppLogonSuccess`, `Group@PH_SYS_EVENT_Backdoor_Found`, `Group@PH_SYS_EVENT_BlockedFileExec`, `Group@PH_SYS_EVENT_DBLogonFailure`, `Group@PH_SYS_EVENT_DBLogonSuccess`, `Group@PH_SYS_EVENT_DomainAccountLocked`, `Group@PH_SYS_EVENT_DomainLogonFailure`, `Group@PH_SYS_EVENT_DomainLogonSuccess`, `Group@PH_SYS_EVENT_Fatal`, `Group@PH_SYS_EVENT_HostAccountLocked` (2), `Group@PH_SYS_EVENT_HostLogonFailure`, `Group@PH_SYS_EVENT_HostLogonSuccess`, `Group@PH_SYS_EVENT_MultipleAppLogonFailure`, `Group@PH_SYS_EVENT_MultipleDBLogonFailure`, `Group@PH_SYS_EVENT_MultipleDomainLogonFailure`, `Group@PH_SYS_EVENT_MultipleHostLogonFailure`, `Group@PH_SYS_EVENT_MultipleVPNLogonFailure`, `Group@PH_SYS_EVENT_MultipleWebLogonFailure`, `Group@PH_SYS_EVENT_PermitWebTraffic`, `Group@PH_SYS_EVENT_VMware_LogonFailure`, `Group@PH_SYS_EVENT_VMware_LogonSuccess`, `Group@PH_SYS_EVENT_VPNLogonFailure`, `Group@PH_SYS_EVENT_VPNLogonSuccess`, `Group@PH_SYS_EVENT_WebLogonFailure`, `Group@PH_SYS_EVENT_WebLogonSuccess`
- **Regex / List Groups (`2` unique, `2` occurrences):** `Group@PH_SYS_HTTP_UA_BLACKLIST`, `Group@PH_SYS_MAL_PROC_ADWARE`
- **CMDB Device Threshold Attributes (`2` unique across `6` Cisco ACI rules):** `DeviceToCMDBAttr(ACIHealthScoreThreshCrit)`, `DeviceToCMDBAttr(ACIHealthScoreThreshWarn)`

### B. Dynamic Watchlist Output Actions (`6` Unique Watchlists across `19` rules — NOT Trigger Input Dependencies)
- `PH_DYNLIST_ACCT_LOCKOUT(user)` (4)
- `PH_DYNLIST_MALWARE_FOUND(hostName)` (2)
- `PH_DYNLIST_LIKELY_MALWARE(srcIpAddr)` (6)
- `PH_DYNLIST_AVAIL_ISSUE(hostName)` (2)
- `PH_DYNLIST_ROUTING_ISSUE(hostName)` (1)
- `PH_DYNLIST_SUSPICIOUS_DOMAINS(srcDomain)` (4)
