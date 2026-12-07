# HUMAN ACTION REQUIRED — Mandatory Verification Checkpoint (AIS 4.1 Cycle 4c)

> **STOP GATE:** Per Cycle 4c Section 6, full live `AIS_4_1_DEV20` benchmark execution on Server 2 (`Qwen/Qwen3-14B-AWQ`) is **PAUSED** until authorized human owners complete organizational intelligence verification and independent blind GT-3 certification (or confirm exact next actions) and reply with explicit confirmation.

---

## 1. Application Access & Navigation Paths (Server 1)

- **Application URL:** `http://172.26.41.240:3000` (or configured reverse-proxy ingress `/` once Server 1 deployment completes via UPLA Gate 2).
- **Navigation Paths:**
  1. **Organizational Context Verification:**
     Left Sidebar -> **Agent Intelligence Studio** (`/agent-intelligence-studio`) -> **Organizational Intelligence** tab (`/agent-intelligence-studio?tab=organizational_intelligence`, accessible directly without selecting any rule) -> select `Tenant` (`Demo-SOC` / `GDC_NOC`) and filter `Status` = `PENDING` (with record editing, approval controls, and Audit History).
  2. **Blind GT-3 Incident Certification:**
     Left Sidebar -> **Agent Intelligence Studio** (`/agent-intelligence-studio`) -> **Review Incidents** tab -> select **Blind GT-3 Cohort Certification** toggle *(or directly navigate to `/human-review-queue`)*.
  3. **User Account Management (Second Independent Reviewer):**
     Left Sidebar -> **Governance & Access** (`/governance-access`) -> **User Management** *(requires `Administrator` / `SuperAdmin` role)*.

---

## 2. Required User Accounts & Independent Dual-Reviewer Setup

All 20 `AIS_4_1_DEV20` incidents are currently at `GT2_SINGLE_REVIEW` (Reviewer 1 submitted). Promoting an incident to `GT3_DUAL_CERTIFIED` **requires a second, distinct reviewer identity** submitting blindly (without seeing LLM verdicts, benchmark metrics, or Reviewer 1 labels).

If only one human reviewer account currently exists:
1. Log into Verdictum AI as `Administrator` / `SuperAdmin`.
2. Navigate to **Governance & Access** (`/governance-access`) -> **Create User** *(or call `POST /api/v1/users` with Admin cookie)*:
   - Username: `soc_reviewer_2` *(or named independent engineer/analyst)*
   - Password: strong 12+ character unique password (with uppercase, lowercase, digit, special character)
   - Role: `Analyst` or `SOC_Lead` *(or second `Administrator` if cross-tenant access across both `Demo-SOC` and `GDC_NOC` is required)*
   - Customer/Tenant Scope: `GLOBAL` / `ALL` if reviewing both `Demo-SOC` and `GDC_NOC` incidents (or create per-tenant reviewers if tenant-separated).
3. Have Reviewer 2 log in using their own credentials to perform independent blind review on the `Blind GT-3 Cohort Certification` queue.

---

## 3. Organizational Context Records Requiring Verification

### A. 27 Existing `PENDING / PROPOSED` Records (Currently `0/27` Verified)

Review each record in the **Organizational Intelligence** tab under **Agent Intelligence Studio** and click **Approve** (if confirmed with CMDB/network documentation), **Unknown** (if ownership/mask remains unconfirmed — remains `UNKNOWN` safely without assuming benignity), **Edit** (to refine patterns/evidence/validity), or **Reject** (if inaccurate):

| Tenant | Type | Count | Proposed Patterns (`PENDING`) | Associated DEV20 Incidents | Required Human Evidence |
|---|---|---:|---|---|---|
| `GDC_NOC` | `INTERNAL_IP_RANGE` | 4 | `172.25.27.0/24`, `172.25.26.0/24`, `172.25.25.0/24`, `172.25.24.0/24` | `10548, 13445, 8562, 6562, 12440, 12942, 22284, 5530` | Confirm exact internal CIDR masks in IPAM/firewall interface inventory |
| `Demo-SOC` | `INTERNAL_IP_RANGE` | 3 | `172.27.29.0/24`, `172.26.41.0/24`, `172.26.27.0/24` | `12331, 155, 18092, 5594, 12058, 8531` | Confirm exact internal CIDR masks in IPAM/firewall interface inventory |
| `GDC_NOC` | `ASSET_INVENTORY` | 9 | `45.64.199.219`, `HOST-45.64.199.219`, `172.26.41.41`, `172.26.26.{31,41,42,200}`, `GDC-NOC_Collector` | `10548, 12440, 12942, 13445, 21614, 22284, 5530, 6562, 8562, 6901` | Verify asset role (`FIREWALL`/`SIEM_COLLECTOR`/WAN gateway), owner & tenant in CMDB |
| `Demo-SOC` | `ASSET_INVENTORY` | 11 | `172.27.31.254`, `HOST-172.27.31.254`, `172.26.31.254`, `HOST-172.26.31.254`, `HOST-172.26.31.254,HOST-172.27.31.254`, `172.26.26.{31,41,42,50,51,200}`, `OnpremDemoCollector` | `109, 12331, 155, 18988, 11990, 12058, 18092, 5594, 8531, 4317` | Verify asset role (`FIREWALL`/`SIEM_COLLECTOR`), owner & tenant in CMDB |

### B. Missing Authorization / Policy Context Records Needed for Decisive Verdicts

Use **Add Context Record** inside the **Organizational Intelligence** tab (scoped strictly to the selected tenant `Demo-SOC` or `GDC_NOC`) to add authoritative records for these unresolved activities (or mark unknown if unconfirmed):

| Incident(s) | Tenant | Suggested Context Type | Entity / Question to Verify |
|---|---|---|---|
| **155, 18092** | `Demo-SOC` | `AUTHORIZED_DNS_SERVER` | Verify whether internal DNS server(s) (e.g., `172.27.29.x` AD/DNS) or public resolvers (`8.8.8.8`) are approved or prohibited DNS infrastructure for `Demo-SOC`. |
| **10548** | `GDC_NOC` | `APPROVED_EXTERNAL_DESTINATION` / `AUTHORIZED_DATA_TRANSFER` | Verify source host, external destination ownership/application, transfer direction, and business approval for large outbound transfer. |
| **12058** | `Demo-SOC` | `APPROVED_EXTERNAL_DESTINATION` / `AUTHORIZED_DATA_TRANSFER` | Verify source host, out-of-country destination ownership, protocol/application, and approved transfer/backup policy. |
| **8562, 12942** | `GDC_NOC` | `AUTHORIZED_SCANNER` | Confirm whether source hosts in `172.25.27.x` / `172.25.25.x` were approved vulnerability scanners or unauthorized internal hosts performing host/port sweeps. |
| **12331** | `Demo-SOC` | `AUTHORIZED_SCANNER` / `APPROVED_APPLICATION` | Verify source host purpose on `172.27.29.x` (authorized scanner, proxy/updater, or unauthorized scanning). |
| **11990** | `Demo-SOC` | `APPROVED_CONFIG_CHANGE` / `MAINTENANCE_WINDOW` | Confirm FortiGate (`172.26.31.254`) configuration change ticket/window or confirm unapproved modification. |
| **8531** | `Demo-SOC` | `NETWORK_ZONE` / `CUSTOMER_EXCEPTION` | Verify bogon/unroutable traffic interface/VLAN source and whether any lab/NAT exception applies. |

---

## 4. Incidents Requiring Independent GT-3 Certification (`0/20` Currently)

Prioritize the **4 open owner-discrepancy incidents** plus **`155`** first in **Blind GT-3 Cohort Certification**:

| Priority | Incident ID | Tenant | Rule ID | Current Status & Discrepancy Notes | Evidence to Inspect in Drawer |
|---|---|---|---|---|---|
| **P0** | **8531** | `Demo-SOC` | `PH_RULE_BOGON_TRAFFIC` | `GT2_SINGLE_REVIEW` — `NOTES_REQUEST_EXTERNAL_OR_OWNER_CONFIRMATION` | Bogon src/dst IPs, firewall interface role, whether spoofing vs misconfigured NAT/routing |
| **P0** | **18092** | `Demo-SOC` | `PH_RULE_EXCESS_DNS_QUERY` | `GT2_SINGLE_REVIEW` — `NOTES_REQUEST_EXTERNAL_OR_OWNER_CONFIRMATION` | Flow vs Server DNS query counts (`>=500` threshold), whether source host is authorized DNS/proxy/scanner |
| **P0** | **10548** | `GDC_NOC` | `PH_RULE_LARGE_OUTBOUND_XFER` | `GT2_SINGLE_REVIEW` — `VERDICT_INCONCLUSIVE_WITH_SUFFICIENT_METADATA`, `NOTES_REQUEST_EXTERNAL_OR_OWNER_CONFIRMATION` | Bytes out/in direction, destination org/app, whether approved backup/SaaS transfer vs exfiltration |
| **P0** | **12058** | `Demo-SOC` | `PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY` | `GT2_SINGLE_REVIEW` — `VERDICT_INCONCLUSIVE_WITH_SUFFICIENT_METADATA` | Destination country, app/protocol, bytes transferred, business owner authorization |
| **P0** | **155** | `Demo-SOC` | `PH_RULE_OUTBOUND_DNS_NON_APPROVED` (`PH_RULE_UNAUTH_DNS_QUERY`) | `GT2_SINGLE_REVIEW` — DNS policy ambiguity caused Cycle 4b Stage D FP | Source IP, destination DNS resolver (`8.8.8.8` vs internal), port 53 traffic & DNS authorization policy |
| **P1** | `18988`, `8562`, `12942` | `Demo-SOC` / `GDC_NOC` | `PH_RULE_EXCESS_DENY_EXT_COUNTRY`, `PH_RULE_HEAVY_TCP_HOST_SCAN*` | `GT2_SINGLE_REVIEW` (partial/capped telemetry checks) | Raw event sample, scan ports/denies, historical retention window |
| **P1** | `12440`, `13445`, `21614` | `GDC_NOC` | Statistical baseline rules (`DNS_DEST`, `DENIED_OUTBOUND_PORT`, `DECREASING_EPS`) | `GT2_SINGLE_REVIEW` | Statistical rule `WHERE` conditions, missing SIEM historical baseline, EPS telemetry (`21614`) |
| **P2** | `5594`, `109`, `12331`, `11990`, `6901`, `4317`, `22284`, `5530`, `6562` | Both | Auth, Config, Ops, Web Filter, Port Scan | `GT2_SINGLE_REVIEW` | Deterministic filter/agg results, IPsec tunnel state (`109`), cleartext creds (`5594`), web filter (`22284/5530/6562`) |

---

## 5. Historical Rule Version Effective-Date Verification (`0/20` Unblocked Governance Prerequisite)

To unblock automated `PUBLISHED` binary Mode C decisions (`HISTORICAL_RULE_VERSION_UNVERIFIED`), an **Administrator** can inspect SIEM rule creation/activation audit dates and verify effective timestamps via the new immutable version endpoint:
- **Endpoint:** `POST /api/rules/versions/verify-effective` (authenticated as `Administrator` with verified SIEM audit timestamp & non-empty evidence note).
- This creates a new immutable `RuleVersion` (`verified_effective_timestamp`) and automatically reconciles `IncidentRuleMapping` (`HISTORICAL_RULE_VERSION_UNVERIFIED` -> `VERIFIED_EFFECTIVE`) without mutating historical facts.

---

## 6. Exact Manual Steps & Completion Indicators

1. **Create Reviewer 2** (Section 2) and log in as Reviewer 2.
2. **Verify Org Intelligence** in **Agent Intelligence Studio -> Organizational Intelligence** tab: decide all 27 pending records (`Approve` / `Unknown` / `Reject`) and add verified tenant-scoped records for Section 3B where known.
3. **Complete Blind GT-3 Certification** for all 20 DEV20 items (starting with `8531`, `18092`, `10548`, `12058`, `155`) in `Blind GT-3 Cohort Certification` -> select classification (`TRUE_POSITIVE` / `FALSE_POSITIVE` / `INSUFFICIENT_EVIDENCE`), cite evidence IDs & justification, click **Submit Certification**. Adjudicate any `Disputed` (`CONFLICT_PENDING_ADJUDICATION`) items via an Admin/Supervisor reviewer.
4. **Expected Completion Indicators:**
   - **Organizational Intelligence Tab:** `PENDING` count = `0` for `Demo-SOC` and `GDC_NOC` (`27/27` reviewed cleanly).
   - **Blind GT-3 Cohort Summary:** `Certified` (`GT3_CERTIFIED`) + resolved `Insufficient Evidence` = `20/20` (`Pending Review = 0`, `Disputed = 0`).
5. **Confirm Readiness:** Reply in chat to confirm human actions are complete and authorize execution of the Cycle 4c live DEV20 benchmark on Server 2 (`concurrency=1`).
