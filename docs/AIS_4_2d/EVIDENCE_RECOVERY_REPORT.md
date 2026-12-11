# AIS 4.2d — Evidence Acquisition and Completeness Recovery Report

**Service:** `EvidencePreservationService` (`backend/app/services/agents/agent_investigate.py`) & `POST /api/ais32/evidence-preservation/recover`

---

## 1. Live Server 1 Evidence Recovery Results

Executed live recovery against PostgreSQL + read-only FortiSIEM (`allow_live_siem_query=true`):

| Cohort Key | Total Evaluated | Recovered / Enriched Live | Availability Breakdown |
|---|---:|---:|---|
| `AIS_4_1_DEV20` | `20` | `0` (`20` already complete) | `{"EVIDENCE_PRESENT": 20}` |
| `AIS_3_0_INDEPENDENT_HOLDOUT_100` | `100` | `0` (`100` already complete) | `{"EVIDENCE_PRESENT": 100}` |

## 2. Historical FortiSIEM Dependency Status (`AIS_3_0_INDEPENDENT_HOLDOUT_100` Context Audit)

Audited via `GET /api/ais32/cohorts/AIS_3_0_INDEPENDENT_HOLDOUT_100/context-dependency-gaps`:
- **Supervisor Connectivity:** `supervisor_available: true`, `host: https://172.26.26.31`, latency `62ms` (`incidentDetail` returns `404` on expired historical probes).
- **Dependencies:** `required_count: 26`, `resolved_count: 20`, `unresolved_count: 6` (unresolved includes `Group@PH_SYS_DEVICE_Server`, `Group@PH_SYS_EVENT_CodeInjectionExploit`, etc.).
- **Global Dependency Action Backlog:** `224` unresolved dependency items queued cleanly in `Manual Action Center` under `FORTISIEM_DEPENDENCY_GAP`.

## 3. Immediate Post-Ingestion Preservation & Integrity Controls

- `EvidencePreservationService.preserve_incident_evidence()` creates immutable SHA-256 deduplicated `EvidencePreservationSnapshot` records (`raw_events_sha256`, `snapshot_sha256`, `rule_definition_sha256`, `dependency_snapshot_sha256`, `org_context_snapshot_json`) during ingestion and recovery.
- Classifies unavailable historical events cleanly under the 6-state taxonomy (`CONFIRMED_RETENTION_EXPIRY`, `INCORRECT_QUERY_SCOPE`, `CONNECTOR_OR_PERMISSION_FAILURE`, `EVIDENCE_NOT_RETRIEVED`, `GENUINE_ZERO_OBSERVED_EVENTS`, `CONFIRMED_NON_OCCURRENCE`) — never fabricating events or equating missing evidence with benign activity.
- Verified by `test_evidence_recovery_and_ais42d_four_agent_trace_persistence` (`EVIDENCE_PRESENT` + `EVIDENCE_NOT_RETRIEVED` classification without live SIEM).
