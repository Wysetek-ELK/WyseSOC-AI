# AIS 4.1 Cycle 4a — Human Intervention Checklist

**Status:** All independently executable Cycle 4a engineering, FortiSIEM verification/probes, organizational context discovery (`27` `PENDING`/`PROPOSED` records), blind GT-3 queue sealing, and sequential GPU execution controls are complete and live on `http://172.26.41.240`. Dependent GPU benchmark runs (`Mode A` + `3x sequential Mode B`) are **PAUSED** awaiting the three human actions below.

---

## Checklist Item 1: Authoritative FortiSIEM `Group@` Dependency Exports (`18` Unresolved + `2` CMDB-Inferred)

- **What you need to do:** Export authoritative group memberships from the FortiSIEM Supervisor UI (`https://172.26.26.31`) for the `18` unresolved dependencies (FortiSIEM REST returned `403`/`404`/`406` under `super/test`) and the `2` CMDB-inferred device groups (`Group@PH_SYS_DEVICE_FIREWALL`, `Group@PH_SYS_DEVICE_FSM`) so CMDB heuristics are replaced by true authoritative `Group@` exports.
- **Exact FortiSIEM GUI Navigation:**
  - **Device Groups (`PH_SYS_DEVICE_FIREWALL`, `PH_SYS_DEVICE_FSM`, `PH_SYS_DEVICE_ROUTER_SWITCH`):** `CMDB > Groups > Device Groups` -> select each group -> Export (XML/CSV).
  - **Event Groups (`PH_SYS_EVENT_BiNetflowTraffic`, `PH_SYS_EVENT_ConfigChange`, `PH_SYS_EVENT_DenyNetTraffic`, `PH_SYS_EVENT_DenyWebTraffic`, `PH_SYS_EVENT_NetflowTraffic`, `PH_SYS_EVENT_PermitNetTraffic`, `PH_SYS_EVENT_PermitWebTraffic`, `PH_SYS_EVENT_VPNLogoff`, `PH_SYS_EVENT_VPNLogonSuccess`, `PH_SYS_EVENT_WebsiteCategoryViolation`):** `Resources > Event Types > Groups` (or `Admin > General Settings > Event Groups`) -> select each group -> Export exact `eventType` members.
  - **Network / Application / Country Reference Lists (`PH_COUNTRY_GROUP_MYHOME`, `PH_SYS_APP_ACCELOPS`, `PH_SYS_APP_DNS_SERVER`, `PH_SYS_NETWORK_BOGON_NET`, `PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET`, `PH_SYS_NETWORK_GUEST`, `PH_SYS_NETWORK_PUBLIC_DNS`):** `Admin > Settings > System > Named Values / Network & Application Groups` -> export IP/CIDR/country values.
- **Required Information / Files:** Exported XML/CSV/JSON files (or member lists per `Group@` identifier and tenant scope `GLOBAL` / `Demo-SOC` / `GDC_NOC`).
- **Import in Verdictum AI:**
  - Navigate to `http://172.26.41.240/detection-intelligence` (Rule Management / Dependencies) or submit via `POST /api/rules/dependencies/import-batch`.
- **Expected Result:** Authoritative `RuleDependency` rows updated with `resolution_status="RESOLVED"`, `approval_state="APPROVED"`, and `authoritative_group_membership=true`.
- **How to Verify Completion:** Call `GET /api/ais32/cohorts/AIS_4_1_DEV20/context-dependency-gaps` and confirm `dependencies.unresolved_count` drops from `18` toward `0` and `authenticity_audit.authoritative_group_count` increases toward `20`.

---

## Checklist Item 2: Verify & Approve Proposed Organizational Context + Supply Missing Authorizations (`Demo-SOC` & `GDC_NOC`)

- **What you need to do:**
  1. Review the **`27` `PENDING`/`PROPOSED` records** already discovered in PostgreSQL (`7` observed LAN `/24` subnets for `Demo-SOC` & `GDC_NOC`, and `20` `ASSET_INVENTORY` records) and click **Approve** (or **Reject** if inaccurate).
  2. Manually create & approve missing authorization records that cannot be inferred automatically:
     - **`AUTHORIZED_DNS_SERVER`**: Confirm whether observed query sources/servers (`172.25.25.45`, `172.25.27.98`, `172.26.41.49`, `172.27.29.100`) or enterprise resolvers are authorized DNS servers (needed for `155`, `18092`, `12440`).
     - **`AUTHORIZED_SCANNER`**: Confirm whether observed scanning sources (`172.25.25.14`, `172.25.27.98`, `172.27.29.50`) are authorized vulnerability scanners (needed for `8562`, `12331`, `12942`).
     - **`APPROVED_EXTERNAL_DESTINATION` / `AUTHORIZED_DATA_TRANSFER`**: Confirm whether `172.40.20.250` (`GDC_NOC`, incident `10548`) and `13.107.139.11` (`Demo-SOC`, incident `12058`) are business-authorized transfer destinations.
     - **`APPROVED_CONFIG_CHANGE` / `MAINTENANCE_WINDOW`**: Provide change ticket / window if FortiGate `system.external-resource` change (`11990`, `Demo-SOC`) or VPN event (`109`, `Demo-SOC`) was planned.
     - **`CUSTOMER_EXCEPTION` / `SECURITY_POLICY`**: Add any tenant-specific policy exceptions (`109`, `18988`).
- **Exact GUI Navigation:**
  1. Open `http://172.26.41.240/agent-intelligence-studio` (Overview tab).
  2. Click **Org Context (0 approved)** to open *Verified Organizational Context Registry (Tenant-Isolated)*.
  3. Review each `PENDING` (`Verif: PROPOSED`) row and click **Approve** or **Reject**.
  4. Use the top form (`Tenant / Customer`, `Type`, `Context Value`, `IP/CIDR/Domain/Host Pattern`) to add missing authorization records.
- **Expected Result:** Verified records transition from `PENDING` to `APPROVED` (`Verif: VERIFIED`).
- **How to Verify Completion:** Overview card displays `Org Context Registry: <N> Approved, 0 Pending`, and `GET /api/ais32/org-context?only_approved=true` returns your approved records.

---

## Checklist Item 3: Independent Blind GT-3 Reconciliation (`8531, 12331, 10548, 12058, 11990`)

- **What you need to do:** Complete independent second-reviewer blind certification (`GT-3`) for incidents **`8531`, `12331`, `10548`, `12058`, `11990`** using a **second distinct reviewer account** (not the original `admin` GT-2 reviewer; if `admin` also wishes to revise their own GT-2 review first, click **Unlock Review**, enter a reason, update, and re-lock).
- **Exact GUI Navigation:**
  1. Log in as an independent second reviewer (`SOC Analyst` or second `Administrator`) at `http://172.26.41.240/login`.
  2. Navigate to `http://172.26.41.240/human-review-queue`.
  3. Select the **Ground Truth Certification** tab and choose cohort **`AIS_4_1_DEV20 (20)`** from the cohort dropdown.
  4. For each of `8531`, `12331`, `10548`, `12058`, `11990`:
     - Click **Certify**.
     - Inspect *Triggered FortiSIEM Rule Definition*, *Resolved / Unresolved Dependencies*, *Original Raw Security Logs*, and *Normalized Canonical Evidence*.
     - Select **Independent Human Verdict** (`TRUE_POSITIVE` / `FALSE_POSITIVE` / `INCONCLUSIVE`), set *Detection Matched Rule?*, *Authorization Context*, *Reviewer Confidence*, and *Evidence Sufficiency*.
     - Enter an evidence-grounded rationale (min 15 chars), check all three *Mandatory Independence Attestations*, and click **Submit & Lock Independent Review**.
  5. If the second review disagrees with the first (`CONFLICT_PENDING_ADJUDICATION`), a third independent Administrator opens the incident drawer and submits **Issue Binding GT-3 Adjudication**.
- **Expected Result:** All 5 incidents transition from `GT2_SINGLE_REVIEW` to `GT3_CERTIFIED` (or `CERTIFIED_INCONCLUSIVE`) with full audit trail and zero leakage of prior labels or AI verdicts.
- **How to Verify Completion:** Progress bar on `/human-review-queue` shows `GT-3 Certified` updated for all 5 target IDs, and `GET /api/ground-truth/cohorts/AIS_4_1_DEV20/queue` shows `certification_status` in `GT3_CERTIFIED` / `CERTIFIED_INCONCLUSIVE`.
