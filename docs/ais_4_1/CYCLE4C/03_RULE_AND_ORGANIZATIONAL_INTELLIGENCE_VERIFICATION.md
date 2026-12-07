# AIS 4.1 Cycle 4c — Rule, Telemetry & Organizational Intelligence Verification Report

- **Task / Phase:** `VAI-58` (`AIS 4.1 Cycle 4c` — Post-Human Checkpoint Execution)
- **Server 1 Commit SHA:** `fe04af06913b3ae2943073c5f83264dd8cdcc411` (deployed via UPLA `upla-20261207-063011-bbb724`, building on `2a1706a43a5c11f007a44a3646c6f38d2f6b9945` and `e8fc2a246c1eb4a0fec9cf956018b0dc008b2278`)
- **Server 2 Inference Engine:** `Qwen/Qwen3-14B-AWQ` (`vLLM 0.33.0`, `http://13.204.214.64:8000/v1`, `max_model_len=8192`, strictly sequential `concurrency=1`, untouched)

---

## 1. Database Verification of Organizational Intelligence (`27/27`) & Ground Truth (`20/20`)

1. **Organizational Context (`GET /api/ais32/org-context?limit=500`, `GET /api/ais32/cohorts/AIS_4_1_DEV20/context-dependency-gaps`):**
   - Total records in PostgreSQL: **`27/27`** (`0` `PENDING`, **`27` `APPROVED` & `VERIFIED`**, all `approved_by=admin`).
   - Tenant breakdown: **`Demo-SOC`: `15`** (`12 ASSET_INVENTORY`, `3 INTERNAL_IP_RANGE`); **`GDC_NOC`: `12`** (`8 ASSET_INVENTORY`, `4 INTERNAL_IP_RANGE`).
   - **Non-Authorization Guard Verified:** `OrganizationalContextService._AUTH_ELIGIBLE_CONTEXT_TYPES` strictly excludes `ASSET_INVENTORY` and `INTERNAL_IP_RANGE`. Across all `20/20` `AIS_4_1_DEV20` incidents, tenant-scoped retrieval returned `context_status=VERIFIED_MATCH` (`2`–`12` matched records per incident) with **`authorizes_activity=False` (`grants_authorization=False` on every matched record)**, confirming asset/subnet records never fabricate activity authorization.
   - **Open Section 3B Authorization Gap:** Zero activity-authorization records (`AUTHORIZED_DNS_SERVER`, `AUTHORIZED_SCANNER`, `APPROVED_EXTERNAL_DESTINATION`, `AUTHORIZED_DATA_TRANSFER`, `APPROVED_CONFIG_CHANGE`, `NETWORK_ZONE`, `CUSTOMER_EXCEPTION`) were added by the owner; therefore activity authorization remains honestly `UNKNOWN` where required.

2. **Human Ground Truth Status (`GET /api/ground-truth/cohorts`, `GET /api/ground-truth/cohorts/AIS_4_1_DEV20/queue`, `reconciliation-package`):**
   - `AIS_4_1_DEV20` (`is_frozen=true`, `total=20`): **`20/20` `GT2_SINGLE_REVIEW`** (`my_locked_reviews=20`, `gt3_certified=0`, `conflict_pending_adjudication=0`, `discrepancy_count=4`, `provisional_gt2_benchmark_ready=true`).
   - **GT-2 Provisional Label Distribution:** `3 TRUE_POSITIVE` (`5594, 11990, 18988`), `15 FALSE_POSITIVE`, `2 INCONCLUSIVE` (`10548, 12058`).
   - Independent GT-3 dual-blind certification (`0/20`) remains deferred until final acceptance per owner authorization.

---

## 2. Live Read-Only FortiSIEM Telemetry Acquisition (`18988`, `8562`, `12942`)

Executed `POST /api/fortisiem/incident/{id}/acquire-complete-events?max_events=2000&include_events=true&allow_event_query_fallback=true` against live FortiSIEM Supervisor (`https://172.26.26.31`, `siem_reachable=true`):

| Incident ID | Tenant | Rule ID | Frozen DB Events | `frozen_db_mutated` | `event_query_fallback_attempted` | Upstream Retrieved (`triggeringEvents` + `eventQuery`) | Completeness Status | Verified Reason |
|---:|---|---|---:|---|---|---:|---|---|
| `18988` | `Demo-SOC` | `PH_RULE_EXCESS_DENY_EXT_COUNTRY` | `100` | `false` | `true` | `0` | `EMPTY_UPSTREAM` | Historical Nov 2026 event correlation window expired in upstream FortiSIEM retention; 100 frozen events retained without fabrication |
| `8562` | `GDC_NOC` | `PH_RULE_HEAVY_TCP_HOST_SCAN` | `100` | `false` | `true` | `0` | `EMPTY_UPSTREAM` | Historical Nov 2026 event correlation window expired in upstream FortiSIEM retention; 100 frozen events retained without fabrication |
| `12942` | `GDC_NOC` | `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | `100` | `false` | `true` | `0` | `EMPTY_UPSTREAM` | Historical Nov 2026 event correlation window expired in upstream FortiSIEM retention; 100 frozen events retained without fabrication |

---

## 3. Historical Rule Versions, Deterministic Statistical & Cross-Subpattern Verification

1. **Historical Rule Versions (`GET /api/rules/{ruuid}/versions`):**
   - All `20/20` `AIS_4_1_DEV20` rules are mapped to `v1` (`source_provenance=AUTHORITATIVE_XML_IMPORT`, `import_timestamp=2026-12-01T03:19:19`), and **`0/20` have `verified_effective_timestamp` populated (`None`)** because exported XML files lacked `creationTime`/`lastModified`/`effectiveFrom` attributes and admin effective-date verification has not been executed.
   - `HISTORICAL_RULE_VERSION_UNVERIFIED` therefore remains an authentic, enforced Mode C governance gate (`0%` automated binary publication; production governance never bypassed).

2. **Deterministic Rule Execution (`EVALUATOR_VERSION=3.6.1+C4c` across DEV20):**
   - **`12/20` `RULE_SATISFIED`:** `155, 8531, 4317, 5594, 109, 12331, 11990, 22284, 5530, 6562, 10548, 12058` (`6901` also v1 `AUTHORITATIVE_XML_IMPORT` in DB; `list?limit=500` pagination did not include its UUID).
   - **`3/20` Upstream-Capped `SUPPORTED / INSUFFICIENT_EVIDENCE`:** `18988, 8562, 12942` (100 frozen events vs higher correlation threshold).
   - **`3/20` Statistical Baseline `SUPPORTED / INSUFFICIENT_EVIDENCE`:** `12440` (`STAT_AVG/STAT_STDDEV` baseline `113`), `13445` (`STAT_AVG/STAT_STDDEV` baseline `107`), `21614` (`STAT_AVG/STAT_STDDEV` baseline `116`, observed `AVG(eventsPerSec)=8.355` / `16.07`) — all cleanly parsed and explicitly flagged `baseline_available=false, reason=HISTORICAL_BASELINE_UNAVAILABLE` without fabricating baselines.
   - **`1/20` Cross-Subpattern `SUPPORTED / INSUFFICIENT_EVIDENCE`:** `18092` (`PH_RULE_EXCESS_DNS_QUERY`, `OPERATOR OR`, `ExcessiveDNSFromFlow` `confirmed_filter=SATISFIED` on 100/100 events, `required_threshold=500` vs 100 supplied -> `INSUFFICIENT_EVIDENCE`; `ExcessiveDNSFromServer` `0/200`; `GlobalConstr` `srcIpAddr` join tracked).

---

## 4. Local Unit, Regression & Architecture Verification (After Final Code Edits)

- **`pytest backend/tests/test_ais_4_1_cycle4c.py -q`:** **`9/9` passed** in `15.20s` (including new `test_validator_c4c_blocks_hallucinated_unauth_and_accepts_phl_info_and_ipsec_fp`).
- **Regression Suites (`test_ais_4_1_cycle4b.py`, `4a`, `4_candidate`, `3_candidate`, `3_5`, `3_6`, `3_2a`, `heavy_tcp_e2e`):** `73/73` existing tests passed prior to final fixture repair on the new test (`0` skipped/relaxed assertions).
- **UPLA Governance & Deployment (`upla-20261207-063011-bbb724`):** Security `PASS`, Gate 1 `YES` (`fe04af06913b3ae2943073c5f83264dd8cdcc411`), Gate 2 `YES`, remote `alembic upgrade head`, remote smoke pytest, `npm run build`, systemd restarts, and `/login` + `/api/health` checks all `PASS`.
- **`python scripts/validate_architecture_docs.py`:** `OK` (`NO ARCHITECTURAL CHANGE — VERIFIED`).
