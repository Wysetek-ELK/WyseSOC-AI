# HUMAN ACTION REQUIRED — Material Organizational & Certification Requests (AIS 4.1 Cycle 4d)

> **Preservation Notice:** All **27/27** existing Organizational Context records (`20 ASSET_INVENTORY`, `7 INTERNAL_IP_RANGE`) and **20/20** GT-2 single-reviewer classifications are preserved and **do NOT need to be re-approved or repeated**. No approved authorization records were auto-created during Cycle 4d.

---

## 1. Non-Blocking Triage Outcome Summary (No Context Required)

Cycle 4d evaluated all 10 Section 7 candidate incidents against sufficiency & semantic rules:
- **Resolved Decisively Without Activity Authorization (`18092`, `8531`, `109`):**
  - `18092` (`Demo-SOC`, `PH_RULE_EXCESS_DNS_QUERY` -> `8.8.8.8:53`, `2026-11-27..11-30`): Resolved `FALSE_POSITIVE` (`8.8.8.8` public resolver, symmetric traffic, zero TI).
  - `8531` (`Demo-SOC`, `PH_RULE_BOGON_TRAFFIC`, `172.26.27.50 -> 192.0.2.50`, `2026-11-23 02:49:45 UTC`): Resolved `FALSE_POSITIVE` (unanswered RFC5737 test-net timeout, `0` received bytes).
  - `109` (`Demo-SOC`, `PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY`, `203.134.248.147`, `amits`, `2026-11-17..11-19`): Resolved `FALSE_POSITIVE` (`FortiGate-ipsec-tunnel-up` misfire with `VERIFIED_EMPTY` `PH_COUNTRY_GROUP_MYHOME`).
- **Resolved as Security TP (`11990`):**
  - `11990` (`Demo-SOC`, `PH_RULE_FGT_Config_Change`, `GDC-MSSP-FW2` / `172.26.31.254`, `system.external-resource` object `Test` `status[enable->disable]` by `rohitp`, `2026-11-24 07:06:15..07:11:30 UTC`): Classified `TRUE_POSITIVE` directly from control-disablement telemetry. *(Only add `APPROVED_CONFIG_CHANGE` if an approved ITSM change ticket actually authorized disabling external-resource threat feeds during that window.)*

---

## 2. Material Actionable Organizational Context Requests

Only the requests below genuinely affect remaining verdict coverage (`REQUIRES_ATTENTION` abstentions on DEV20):

### Request 1 — Authorized External DNS Resolvers (`155`)
- **Tenant / Customer:** `Demo-SOC`
- **Related Incident IDs:** `155` (`PH_RULE_UNAUTH_DNS_QUERY`)
- **Required Organizational Context Type:** `AUTHORIZED_DNS_SERVER`
- **Exact Observed Activity:** Internal host `172.27.29.100` (reported via FortiGate `172.27.31.254`) issued port-`53` DNS queries to `33` distinct external/root DNS servers (e.g., `199.7.91.13`, `198.41.0.4`, `192.203.230.10`, `incidentCount=24`).
- **Relevant Time Period:** `2026-11-17 14:03:45 UTC` to `2026-11-20 03:43:00 UTC`
- **Required Supporting Evidence:** Network/DNS architecture inventory or firewall DNS relay policy confirming whether `172.27.29.100` is an authorized local recursive/root-hint resolver (or approved DNS proxy) vs an unauthorized client bypassing corporate DNS.
- **Why It Affects Verdict Correctness:** `155` previously emitted an incorrect raw `TRUE_POSITIVE` in Cycle 4c and now fails closed at `REQUIRES_ATTENTION`; without confirming `172.27.29.100`'s DNS server role or external resolver whitelist, unauthorized DNS tunneling/bypass cannot be separated from authorized local recursion.
- **Exact GUI Navigation:** `Agent Intelligence Studio` (`/agent-intelligence-studio?tab=organizational_intelligence`) -> Select Tenant `Demo-SOC` -> `Add Context Record` -> Type `AUTHORIZED_DNS_SERVER`.
- **Handling When Unavailable:** Keep incident verdict as `REQUIRES_ATTENTION` (`ANALYST_REVIEW`) and mark source host status `UNKNOWN` until DNS team confirms.

### Request 2 — Authorized Port Scanner Confirmation (`12331`)
- **Tenant / Customer:** `Demo-SOC`
- **Related Incident IDs:** `12331` (`PH_RULE_HEAVY_TCP_PORT_SCAN`)
- **Required Organizational Context Type:** `AUTHORIZED_SCANNER` (or `SECURITY_ASSESSMENT_SYSTEM`)
- **Exact Observed Activity:** Source IP `172.27.29.50` scanned `25` distinct TCP ports on internal destination `172.20.22.92` (`action=timeout`, `0` bytes received, reported via `172.27.31.254`).
- **Relevant Time Period:** `2026-11-24 09:35:45 UTC`
- **Required Supporting Evidence:** Vulnerability management asset registry (e.g., Nessus/Qualys/OpenVAS scanner host list or CMDB owner record for `172.27.29.50`) and authorized internal scan scope/schedule covering `172.20.22.92`.
- **Why It Affects Verdict Correctness:** Multi-port `timeout` probing across `25` ports with `0` bytes received is behaviorally indistinguishable from lateral/internal reconnaissance unless `172.27.29.50` is verified as an authorized scanner.
- **Exact GUI Navigation:** `Agent Intelligence Studio` (`/agent-intelligence-studio?tab=organizational_intelligence`) -> Select Tenant `Demo-SOC` -> `Add Context Record` -> Type `AUTHORIZED_SCANNER`.
- **Handling When Unavailable:** Keep verdict `REQUIRES_ATTENTION` (`ANALYST_REVIEW`); escalate to host owner for endpoint triage.

### Request 3 — Large Outbound SSH Transfer Authorization (`10548`)
- **Tenant / Customer:** `GDC_NOC`
- **Related Incident IDs:** `10548` (`PH_RULE_LARGE_OUTBOUND_XFER`, GT-2 `INCONCLUSIVE`)
- **Required Organizational Context Type:** `AUTHORIZED_DATA_TRANSFER` / `APPROVED_EXTERNAL_DESTINATION`
- **Exact Observed Activity:** Internal host `172.25.27.99` transferred `5,644,682,395` bytes (`~5.64 GB`) outbound over SSH to `172.40.20.250` (reported via FortiGate `45.64.199.219`).
- **Relevant Time Period:** `2026-11-23 10:22:45 UTC` to `2026-11-23 10:24:45 UTC`
- **Required Supporting Evidence:** Change/backup/replication ticket or vendor agreement confirming business ownership of `172.40.20.250` and approval for SSH bulk transfers from `172.25.27.99`.
- **Why It Affects Verdict Correctness:** `5.64 GB` outbound over SSH with `0` threat-intel matches cannot be distinguished between legitimate data replication/backup vs exfiltration (`INCONCLUSIVE` in GT-2).
- **Exact GUI Navigation:** `Agent Intelligence Studio` (`/agent-intelligence-studio?tab=organizational_intelligence`) -> Select Tenant `GDC_NOC` -> `Add Context Record` -> Type `AUTHORIZED_DATA_TRANSFER` / `APPROVED_EXTERNAL_DESTINATION`.
- **Handling When Unavailable:** Preserve `REQUIRES_ATTENTION` (`INCONCLUSIVE`) and route to Tier-2 / host owner verification.

### Request 4 — Out-of-Country Large Outbound Transfer Authorization (`12058`)
- **Tenant / Customer:** `Demo-SOC`
- **Related Incident IDs:** `12058` (`PH_RULE_LARGE_OUTBOUND_XFER_OUTSIDE_COUNTRY`, GT-2 `INCONCLUSIVE`)
- **Required Organizational Context Type:** `AUTHORIZED_DATA_TRANSFER` / `APPROVED_EXTERNAL_DESTINATION`
- **Exact Observed Activity:** Internal host `172.26.27.50` transferred `2,787,544,257` bytes (`~2.79 GB`) outbound to `13.107.139.11` (`United States`, Microsoft/cloud endpoint range, reported via `172.26.31.254`).
- **Relevant Time Period:** `2026-11-24 07:36:15 UTC`
- **Required Supporting Evidence:** Approved SaaS/cloud backup or M365/Azure sync inventory authorizing `172.26.27.50` -> `13.107.139.11` cross-border bulk uploads.
- **Why It Affects Verdict Correctness:** Cross-border multi-GB outbound volume cannot be dismissed safely without verifying tenant cloud/SaaS policy (`INCONCLUSIVE` in GT-2).
- **Exact GUI Navigation:** `Agent Intelligence Studio` (`/agent-intelligence-studio?tab=organizational_intelligence`) -> Select Tenant `Demo-SOC` -> `Add Context Record` -> Type `AUTHORIZED_DATA_TRANSFER` / `APPROVED_EXTERNAL_DESTINATION`.
- **Handling When Unavailable:** Preserve `REQUIRES_ATTENTION` (`INCONCLUSIVE`) and verify `172.26.27.50` workload with system owner.

### Request 5 — Optional Host/Proxy Role Clarification for Conservative Browsing Alerts (`8562`, `12942`)
- **Tenant / Customer:** `GDC_NOC`
- **Related Incident IDs:** `8562` (`PH_RULE_HEAVY_TCP_HOST_SCAN`), `12942` (`PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT`)
- **Required Organizational Context Type:** `CUSTOMER_EXCEPTION` / `NETWORK_ZONE` / `AUTHORIZED_SCANNER` *(if proxies/monitoring agents)*
- **Exact Observed Activity:** `8562` (`172.25.27.98` -> `72` destination IPs on ports `443:99, 53:1`, `18.45 MB` received, `service=Browsing`, `2026-11-23 03:09:15 UTC`); `12942` (`172.25.25.14` -> `60` destination IPs on port `443`, `service=Browsing`, mixed `client-rst`/close actions, `2026-11-24 16:45:45 UTC`), both reported via `45.64.199.219`.
- **Why It Affects Verdict Correctness:** Both alerts remained conservatively `REQUIRES_ATTENTION` in Stage B (`11/15 = 73.33%` FP recall overall); confirming whether `172.25.27.98` / `172.25.25.14` are NAT gateways, user workstations, or web proxies allows safe automated closure without relaxing multi-port scanner protections.
- **Exact GUI Navigation:** `Agent Intelligence Studio` (`/agent-intelligence-studio?tab=organizational_intelligence`) -> Select Tenant `GDC_NOC` -> `Add Context Record`.
- **Handling When Unavailable:** Keep `REQUIRES_ATTENTION` (conservative safe routing).

---

## 3. Final Acceptance Prerequisites Outside Model Tuning

1. **Independent Blind GT-3 Certification (`0/20 -> 20/20`):** A second distinct human reviewer must complete blind certification via `Agent Intelligence Studio -> Review Incidents -> Blind GT-3 Cohort Certification` (`/human-review-queue`) before GT-3 acceptance or independent holdout evaluation.
2. **Historical Rule Version Effective-Date Verification (`0/20` Verified -> Mode C Unblocking):** An Administrator must verify FortiSIEM rule creation/activation timestamps (`POST /api/rules/{id}/versions/{vid}/verify-effective`) so Mode C governance can transition eligible validated verdicts from `ANALYST_REVIEW` (`0%` automated) to governed binary publication.
