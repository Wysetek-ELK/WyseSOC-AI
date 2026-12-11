# AIS 4.2c — Immediate Evidence Preservation & Dynamic Acquisition Results

## 6-State Historical Evidence Availability Taxonomy
AIS 4.2c expands and enforces deterministic classification via `classify_historical_evidence_availability` (`backend/app/services/agents/agent_investigate.py`):
- `CONFIRMED_RETENTION_EXPIRY` — only when `eventQuery` succeeded AND incident age exceeds confirmed retention horizon.
- `INCORRECT_QUERY_SCOPE` — invalid time window or query filter.
- `CONNECTOR_OR_PERMISSION_FAILURE` — upstream HTTP 401/403/404/406/500/502/503 or DNS/network failure (`siem_reachable=False`).
- `EVIDENCE_NOT_RETRIEVED` — local raw events `0` and no upstream acquisition succeeded.
- `GENUINE_ZERO_OBSERVED_EVENTS` — clean local/SIEM query with 0 observed matching rows.
- `CONFIRMED_NON_OCCURRENCE` — corroborated zero-count occurrence within retention window.

## FortiSIEM Empty-Response Fix
`FortiSIEMService._fetch_paginated_triggering_events` and `acquire_complete_incident_events_snapshot` (`backend/app/services/fortisiem_service.py`) now track `http_200_count`, `http_error_statuses`, and `probe_errors`. HTTP 403/404/406 or DNS/network errors no longer falsely report `siem_reachable=True` or `EVIDENCE_UNAVAILABLE_RETENTION`.

## Immediate Preservation & H100 Baseline Reference
- Immediate post-ingestion capture persists rule SHA, dependency snapshot hash, raw events SHA-256, and org context snapshot into `evidence_preservation_snapshots`.
- H100 baseline from AIS 4.2b remains: `62/100` with events, `38/100` archived zero-event incidents (retention window Nov 18–26, 2026), `6` unresolved external FortiSIEM groups (`PH_SYS_DEVICE_Server`, `PH_SYS_EVENT_CodeInjectionExploit`, `PH_SYS_EVENT_HostLogonFailure`, `PH_SYS_EVENT_HostLogonSuccess`, `PH_SYS_EVENT_MultipleHostLogonFailure`, `PH_SYS_MAL_IP_MISP`).
