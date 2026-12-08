# 04 — Verdict Error & Abstention Root Cause Analysis (Phase D)

## Overview
- Across the `10` GT-3 certified incidents, the baseline produced `0` incorrect definitive verdicts (`0 FP`, `0 FN`) and `3` abstentions (`155`, `12331`, `8562`), plus `1` browsing abstention among conflicts (`12942`).

## Five-Dimension Separation Assessment
| Incident | Rule | 1. Rule Satisfied? | 2. Activity Occurred? | 3. Policy Violation? | 4. Malicious/Compromise? | 5. Telemetry Supports Binary Verdict? | Classification & RCA |
|---|---|---|---|---|---|---|---|
| `8562` | `PH_RULE_HEAVY_TCP_HOST_SCAN` | Partial sample (72 < 200 cap) | Yes (`service=Browsing`, ports 443/53) | No (`denied_flows=0`, `bytes_in >> bytes_out`) | No | Yes (`FALSE_POSITIVE`) | **Prompt & Evidence Signal Gap:** Deterministic browsing profile (`teardown<=15%`, `bytes_in >> bytes_out`, `denied=0`) was hidden in generic stats, while prompt treated 72/100 sample cap as ambiguity -> unjustified `REQUIRES_ATTENTION`. |
| `12942` (diag) | `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT` | Sample capped (60 destinations) | Yes (`service=Browsing`, port 443) | No (`denied_flows=0`, `bytes_in=2.02GB >> bytes_out`) | No | Yes (`FALSE_POSITIVE`) | **Same General Root Cause (`NETWORK_RECONNAISSANCE` Browsing FP):** Client-resets on HTTPS browsing (`8% <= 15%`) misread as mixed firewall blocking. |
| `155` | `PH_RULE_UNAUTH_DNS_QUERY` | Yes | Yes (33 distinct external DNS servers) | Possible | Unverified | No (`REQUIRES_ATTENTION`) | **Correct Abstention (Missing Context):** No `AUTHORIZED_DNS_SERVER` registry record confirming the 33 destinations; must not fabricate FP. |
| `12331` | `PH_RULE_HEAVY_TCP_PORT_SCAN` | Yes | Yes (25 distinct restricted ports, 0 bytes_in, timeout) | Unverified | Unverified | No (`REQUIRES_ATTENTION`) | **Correct Abstention (Missing Context):** Genuine restricted multi-port probe without `AUTHORIZED_SCANNER` verification. |
| `10548` / `12058` (diag) | `PH_RULE_LARGE_OUTBOUND_XFER*` | Yes | Yes (SSH/HTTPS large outbound transfer) | Unverified | Unverified | No (`REQUIRES_ATTENTION`) | **Correct Abstention (Missing Context):** Lacks `AUTHORIZED_DATA_TRANSFER` / endpoint confirmation. |