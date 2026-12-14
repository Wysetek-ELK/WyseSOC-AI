# AIS 4.2g Intelligence & Evidence Recovery Report

## 1. Workstream A — Automated Organizational Intelligence Discovery & Epistemic Classification
- **Previous State (AIS 4.2f):** `37 APPROVED` records, `0 PENDING`, with all `37` consisting solely of non-authorizing inventory (`26 ASSET_INVENTORY` + `11 INTERNAL_IP_RANGE`). Zero `EXPLICIT_AUTHORIZATION` or `SECURITY_POLICY` records existed.
- **Enhancements Implemented (`organizational_context_service.py`):**
  - Enforced 4-tier epistemic classification (`classify_epistemic_category`):
    1. `OBSERVED_ACTIVITY` (telemetry observations — never treated as authorization)
    2. `VERIFIED_INVENTORY` (`ASSET_INVENTORY`, `INTERNAL_IP_RANGE`, `SERVER_CLASSIFICATION`, `NETWORK_ZONE`, etc. — non-authorizing)
    3. `CONFIGURED_TECHNICAL_PERMISSION` (`SECURITY_POLICY` firewall allow/permit policy observations)
    4. `EXPLICIT_AUTHORIZATION` (`AUTHORIZED_SCANNER`, `AUTHORIZED_DNS_SERVER`, `APPROVED_EXTERNAL_DESTINATION`, `AUTHORIZED_DATA_TRANSFER`, `MAINTENANCE_WINDOW`, `APPROVED_CONFIG_CHANGE`, `SERVICE_ACCOUNT`, `CUSTOMER_EXCEPTION`, etc. — requires explicit human approval)
  - Enhanced `discover_proposed_context_for_cohort()` to inspect `DEV20` + `H100` incidents and FortiSIEM CMDB (`172.26.26.31` `/cmdbDeviceInfo/devices`), quarantining ambiguous `GLOBAL` host entries (`172.26.26.31`, `172.26.26.41`, `172.26.26.42`, `172.26.26.200`), fixing false DNS port-53 triggering on port-scan/bogon rules, preventing duplicates, and generating scoped proposals with provenance, source reliability, and approval eligibility.
- **Live Server 1 Discovery Results:**
  - `AIS_4_1_DEV20`: `36` proposals inspected -> `21` newly persisted, `15` skipped duplicates, `4` ambiguous `GLOBAL` devices quarantined, `13` manual gap items identified.
  - `AIS_3_0_INDEPENDENT_HOLDOUT_100`: `77` proposals inspected -> `42` newly persisted, `35` skipped duplicates (`63` total newly persisted `SECURITY_POLICY` proposals across both cohorts: `39 Demo-SOC`, `24 GDC_NOC`).
  - **Live Registry Totals (`GET /api/ais32/org-context`):** **`100` records** (`37 APPROVED VERIFIED_INVENTORY` + `63 PENDING CONFIGURED_TECHNICAL_PERMISSION` `SECURITY_POLICY` proposals; `0` synthetic auto-approved business authorizations).

---

## 2. Workstream B — Assisted Authorization Onboarding UI & Review Queue
- **Backend & UI Enhancements (`api/ais32_intelligence.py`, `frontend/src/components/compact/Ais32IntelligencePanel.tsx`, `frontend/src/lib/api.ts`):**
  - Added `GET /api/ais32/org-context/review-queue` and `POST /api/ais32/org-context/batch-decision`.
  - Added `REQUEST_EVIDENCE` (`NEEDS_EVIDENCE`) action alongside `APPROVE` and `REJECT` (`EDIT` via existing update form + Gap Pre-fill Onboarding).
  - Enforced strict single-tenant, non-empty `supporting_evidence` validation before batch-approving `EXPLICIT_AUTHORIZATION` records (verified via unit test + live queue).
  - Wired automatic `ManualActionCenterService.reconcile_actions()` hooks into creation, single approval, and batch decisions.
- **Live Review Queue (`GET /api/ais32/org-context/review-queue`):** **`87` total items** = `63` `PROPOSED_RECORD` (`SECURITY_POLICY`, `TECHNICAL_PERMISSION_ONLY`) + `24` `AUTHORIZATION_GAP` (`20` `EXPLICIT_AUTHORIZATION`, `4` `CONFIGURED_TECHNICAL_PERMISSION`), consolidated without auto-approving unsupported records.

---

## 3. Workstream D — FortiSIEM Evidence Recovery & Dependency Probing
- **FortiSIEM Connector Probes (`POST /api/fortisiem/sync-dependencies` against `172.26.26.31`):**
  - CMDB `/cmdbDeviceInfo/devices`: HTTP `200` (`4 GLOBAL` devices discovered).
  - Event/Rule/Watchlist/Group endpoints (`/pub/incident/triggeringEvents` HTTP `400`, `/incident/triggeringEvents` HTTP `403`, `/eventQuery` `0` rows, `/watchlist/all` `406`, `/pub/group` `404`): Service account `super/test` lacks read privileges for raw incident triggering events and `PH_SYS_*` group member exports (`resolved_count = 0` for the 6 H100 `Group@` dependencies: `PH_SYS_DEVICE_Server`, `PH_SYS_EVENT_HostLogonFailure`, `PH_SYS_EVENT_MultipleHostLogonFailure`, `PH_SYS_EVENT_HostLogonSuccess`, `PH_SYS_EVENT_CodeInjectionExploit`, `PH_SYS_MAL_IP_MISP`).
- **Bounded H100 Evidence Recovery (`POST /api/ais32/evidence-preservation/recover?cohort_key=AIS_3_0_INDEPENDENT_HOLDOUT_100&allow_live_siem_query=true`):**
  - **Total Evaluated:** `100` unique H100 incidents.
  - **`EVIDENCE_RECOVERED` (`db_events > 0`):** **`62`** incidents (preserved SHA-256 raw-event snapshots).
  - **`PERMISSION_DENIED` (`db_events == 0`):** **`38`** incidents (`21 Demo-SOC`, `17 GDC_NOC`), all accurately classified as `PERMISSION_DENIED` (`Upstream SIEM connector or permission failure prevented event retrieval: HTTP 403`) rather than mislabeled `EVIDENCE_UNAVAILABLE_RETENTION` or fabricated `0` events.
  - Note: Summary `raw_payload.incidentDetailJson` telemetry snapshots yield `availability_breakdown={'EVIDENCE_PRESENT': 100}`, while genuine correlated raw-event recovery subclassification exposes the exact `62 EVIDENCE_RECOVERED` vs `38 PERMISSION_DENIED` split across Agent 2 (`agent_investigate.py`) and Agent 3 (`agent_verify.py`).

---

## 4. Workstream F & G — Targeted Verdict Recovery & Unseen Cohort Integrity
- **Validator & Normalization Corrections:**
  - Mapped `description -> security.log_description` (`evidence_normalization_service.py`) and exempted IPsec tunnel-status misfires from cumulative sentbyte vs 0B variance contradictions (`evidence_sufficiency_engine.py`).
  - Added `ModularVerdictValidator._event_level_event_types()` to strip incident-level `PH_RULE_*` `event_type` headers from raw event-type checks so `#14270`, `#6826`, and `#6834` (`FortiGate-ipsec-tunnel-up/down`) consistently validate as `FALSE_POSITIVE` (`3/3` recovered!).
  - Extended `SCAN_AUTHORIZATION_CHECK` (`modular_verdict_validator.py`) to `INTERNAL_TO_EXTERNAL` unanswered `timeout` scans, preventing the false `TRUE_POSITIVE` error on `#5590` (`REQUIRES_ATTENTION`).
- **Unseen Evaluation Cohort (`AIS_4_2_INDEPENDENT_HOLDOUT`):** Built & frozen (`150` incidents, `17` unique rules, `120 GDC_NOC` + `30 Demo-SOC`, `0` B1/B3 overlap, `manifest_sha256=3605846de7029e00e66868ce40b558016b63f58efd2e455ddcf3c9c8cfcf8c83`), awaiting blind GT-3 certification before execution.
