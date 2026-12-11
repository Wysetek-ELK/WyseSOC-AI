# AIS 4.2d — Remaining Manual Actions Required (Prioritized Queue)

All `1,476` consolidated unresolved actions on live Server 1 are directly accessible in the UI under:  
**Agent Intelligence Studio -> Manual Action Center** (`http://172.26.41.240/agent-intelligence-studio?tab=manual_actions`) and **Contracts & Batch Cert** (`http://172.26.41.240/agent-intelligence-studio?tab=contracts`).

---

## 1. Priority P0 Actions (`43` consolidated items — covering `24,286` / `99.94%` of incidents)

1. **Human Certification of High-Volume P0 Batch Groups**
   - **GUI Navigation:** `Agent Intelligence Studio -> Contracts & Batch Cert -> Batch Groups` (`?tab=contracts`) or `Manual Action Center` (`?tab=manual_actions`, filter `Priority: P0`, `Category: RULE_CONTRACT_CERTIFICATION`).
   - **Top Immediate Actions (sorted by incident impact):**
     - `MA-CERT-C8026636` — Certify `FIREWALL_POLICY_ENFORCEMENT` / `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST` (`EQ-FIREWALL_POLICY_ENFORCEMENT-be75554b0dde16e7`, `23,103` incidents, `16/16` checks `PASS`)
     - `MA-CERT-D248C246` — Certify `NETWORK_SCANNING` (`EQ-NETWORK_SCANNING-fcccf3ea91ebe2a3`, `273` incidents)
     - `MA-CERT-1A649EA9` — Certify `FIREWALL_POLICY_ENFORCEMENT` (`EQ-FIREWALL_POLICY_ENFORCEMENT-84164bd98394a75e`, `236` incidents)
     - `MA-CERT-67F23F2F` — Certify `FIREWALL_POLICY_ENFORCEMENT` (`EQ-FIREWALL_POLICY_ENFORCEMENT-8c14cbfdf4128a6b`, `140` incidents)
     - `MA-CERT-A8BB43E8` — Certify `CONFIGURATION_CHANGES` (`EQ-CONFIGURATION_CHANGES-19b5920e309c810b`, `118` incidents)
     - `MA-CERT-96883979`, `MA-CERT-A028C61B`, `MA-CERT-72FC5CE0`, `MA-CERT-29D353B1` (`65`, `46`, `46`, `46` incidents)
   - **Responsible Role:** `Administrator` / `Detection Engineer`

---

## 2. Priority P1 Actions (`208` consolidated items)

1. **FortiSIEM Missing Group / CMDB Dependency Extraction (`224` total dependency items across P0/P1/P2)**
   - **GUI Navigation:** `Detection Intelligence` (`/detection-intelligence`) or `Agent Configuration` (`/agent-configuration`) -> upload verified FortiSIEM Supervisor dependency exports / trigger read-only sync for unresolved items (e.g., `Group@PH_SYS_DEVICE_Server`, `Group@PH_SYS_EVENT_CodeInjectionExploit`, `Group@PH_SYS_EVENT_Syslog_Stopped`, etc.).
   - **Responsible Role:** `FortiSIEM Admin / Detection Engineer`
2. **Organizational Authorization Onboarding (for Uncovered Tenant Workflows)**
   - **GUI Navigation:** `Agent Intelligence Studio -> Organizational Intelligence` (`?tab=organizational_intelligence`).
   - **Scope:** Review and onboard authoritative supporting tickets / approved scanner / approved external SaaS / authorized DNS / approved data-transfer records per tenant (`Demo-SOC`, `GDC_NOC`, `Super`, `Forbes_Marshall`, `Tosoh`, `WSTPL`) with explicit `supporting_evidence` and UTC validity windows.
3. **AIS 3.3 Unseen Pilot Blind GT-3 Certification & Pilot Sign-Off**
   - **GUI Navigation:** `Human Review Queue -> Ground Truth Certification` (`/human-review-queue`) to complete dual-blind review of `AIS_3_3_PILOT_COHORT` (`0 / 40` certified), followed by `Agent Intelligence Studio -> More Actions -> Acceptance Thresholds` (`?tab=acceptance_thresholds`) once pilot contracts and GT-3 complete.
   - **Responsible Role:** `SOC Analysts (2 blind reviewers)` + `SOC Lead / Administrator`

---

## 3. Automated & Ongoing Maintenance (`P2`: `3`, `P3`: `1,222`)

- **Unsupported Operators (`11` manual action items):** Review or keep fail-closed `FOLLOWED_BY` / `LookupTableHas` rules under human triage.
- **Zero-Incident P3 Contracts (`1,222` items):** Do **NOT** require immediate manual review; remain deprioritized behind `P0`/`P1`/`P2` in the paginated queue until incidents arrive or batch review is scheduled.
