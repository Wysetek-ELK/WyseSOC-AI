# 11 — Consolidated Human Action Execution Guide (Phase N)

1. **Tenant-Owner Organizational Authorization (13 H100 buckets + 12 DEV20 buckets, `MANDATORY_FOR_FP_COVERAGE`)**:
   - Navigate to `/agent-intelligence-studio?tab=organizational_intelligence`, filter strict Tenant (`Demo-SOC` or `GDC_NOC`), create/approve explicit authorization records (`AUTHORIZED_SCANNER`, `AUTHORIZED_DNS_SERVER`, `AUTHORIZED_DATA_TRANSFER`, `APPROVED_CONFIG_CHANGE`, `MAINTENANCE_WINDOW`, `CUSTOMER_EXCEPTION`, `SECURITY_POLICY`) with change tickets & expiry dates.
2. **Rule-Contract Certification (`21` rules ready in `HUMAN_APPROVAL_PENDING`, `MANDATORY_FOR_OPERATIONAL_PUBLICATION`)**:
   - Navigate to `/agent-intelligence-studio` -> `Rule Intelligence & Dynamic Contracts`, inspect each `HUMAN_APPROVAL_PENDING` rule (16-point audit already `PASSED`), and click **Certify** (`SOC Lead / Admin`).
3. **Historical Rule Verification (`9` rules in `VERIFICATION_PENDING`)**:
   - Supply historical statistical baseline metadata (`6` anomaly rules) and FortiSIEM group dependencies (`4` rules).
4. **Optional Ground-Truth Clarification (`16135` & `12450`)**:
   - Optional Adjudicator clarification under `/human-review-queue` without modifying frozen labels.
5. **Unavailable Authoritative External Evidence (`6` FortiSIEM Groups + `38` Retention-Expired Incidents)**:
   - Re-sync FortiSIEM dependencies with elevated API permissions (`super/test` returned HTTP 403/404/406). `38/100` Nov 18–26 incidents return `EMPTY_UPSTREAM` from live FortiSIEM retention.

Full machine-readable per-item steps are stored in [MANUAL_ACTIONS_REQUIRED.json](MANUAL_ACTIONS_REQUIRED.json).
