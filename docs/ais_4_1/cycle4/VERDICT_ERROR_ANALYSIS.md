# AIS 4.1 Cycle 4 — Verdict & Evidence Error Analysis

## 1. Frozen `AIS_4_1_DEV20` Incident Breakdown (Baseline Cycle 3 vs Cycle 4 Blockers)

Cohort composition (`N=20`): **`3 TRUE_POSITIVE`**, **`15 FALSE_POSITIVE`**, **`2 INCONCLUSIVE`** (all currently at `GT2_SINGLE_REVIEW`).

- **Already Solved & Validated Correctly in Cycle 3 (`7/18`, `100%` Selective Accuracy):**
  - `5594` (`TP`, `PH_RULE_CLEARTEXT_PWD_OUTBOUND`)
  - `4317`, `6901` (`FP`, log gap / CPU)
  - `22284`, `5530`, `6562` (`FP`, web filtering / informational category)
  - `21614` (`FP`, informational)
- **Human Blind GT-3 Reconciliation Required (`5` incidents):**
  - `8531` (`GT2=FP`, bogon traffic `192.0.2.50` — 5 unresolved `Group@` deps)
  - `12331` (`GT2=FP`, 25-port scan `21,22,23,111,135,161,445` — no authorized scanner org context)
  - `11990` (`GT2=TP`, FortiGate config change — no approved change ticket / `PH_SYS_EVENT_ConfigChange` unresolved)
  - `10548`, `12058` (`GT2=INCONCLUSIVE`, large outbound transfer — need external destination org context + GT-3)
- **Remaining Unresolved Binary Incidents Driven by External/Context Blockers (`8` incidents):**
  - `155`, `18092`, `12440` (`FP` — require human-approved `AUTHORIZED_DNS_SERVER` / `Group@PH_SYS_APP_DNS_SERVER` / `PH_SYS_NETWORK_PUBLIC_DNS`)
  - `109` (`FP` — `PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY` tested in `AIS41-C4-PILOT`: abstained citing unresolved `Group@PH_COUNTRY_GROUP_MYHOME` & `PH_SYS_EVENT_VPNLogonSuccess`)
  - `13445` (`FP` — `PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT` tested in both `C4-PILOT` and `C4-TGT`: correctly extracted `INTERNAL_TO_INTERNAL:100` & `0 bytes` with `grounding_ratio=1.0`, abstained cleanly because `Group@PH_SYS_EVENT_DenyNetTraffic`/`ENTERPRISE_INTERNAL_NET` & org context remain unresolved)
  - `18988` (`TP` — `PH_RULE_EXCESS_DENY_EXT_COUNTRY` tested in `C4-PILOT`: observed `0` bytes_in and `deny:100` from Netherlands to India with `grounding_ratio=1.0`, abstained citing unresolved `PH_SYS_EVENT_DenyNetTraffic` & `PH_SYS_NETWORK_ENTERPRISE_INTERNAL_NET` + missing org context; timed out at `180011ms` in `C4-TGT` when overlapped with `C4-PILOT`)
  - `12942` (`FP` — tested in both `C4-PILOT` and `C4-TGT`: port 443 across 60 hosts with `client-rst=70, accept=12, close=10`; conservatively abstained lacking scanner/destination org context)
  - `8562` (`FP` — `PH_RULE_HEAVY_TCP_HOST_SCAN`: timed out at `180009ms` during overlapping pilot execution on Server 2; lacks resolved internal-net/scanner context)

## 2. Operational Transport Finding During Targeted Pilots

When two background runs (`AIS41-C4-PILOT` and `AIS41-C4-TGT`) overlapped on Server 1 / Server 2 (`Qwen/Qwen3-14B-AWQ`), sequential ~7.1k-7.4k-token prefill + decode latencies pushed overlapping requests past the `180s` inference read timeout (`PROVIDER_FAILURE`: `8562`, `18988` in `C4-TGT`). Non-overlapping runs completed in `84s–177s` with `0` context overflows and `100%` structured output validity. **Operational rule:** never execute overlapping benchmark jobs concurrently against single-GPU Server 2.
