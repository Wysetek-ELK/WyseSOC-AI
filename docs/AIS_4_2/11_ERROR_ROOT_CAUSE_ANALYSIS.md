# 11. Error Root-Cause Analysis & Resolution Mapping (Cycle 5a -> AIS 4.2)

**Audited Baseline:** `100` incidents (`AIS41-C5A-HOLDOUT100-20261209T130526Z`)

---

## 1. Taxonomy of Resolved vs Externally Blocked Causes

Every validated incorrect verdict (`22` binary + `1` inconclusive-definitive FID `6552`) and validator rejection (`5`) in Cycle 5a was classified by root cause:

| Root Cause Category | Cycle 5a Count | Representative Rules / FIDs | AIS 4.2 Local Code Fix Status | External Human / Server Dependency |
|---|---:|---|---|---|
| **Missing Organizational Context (False TP on VAPT/Auth)** | `8` wrong + `11` FP abst + `8` TP abst | `PH_RULE_HIGH_SEV_SEC_IPS_OUT_DENY` (`5597`, `1107`, `5596`), `PH_RULE_IPS_SQL_INJECTION` (`1007`), `PH_RULE_CLEARTEXT_PWD_OUTBOUND` (`5558`, `5595`) | **Implemented** (`AUTHORIZED_TESTING_WINDOW`, strict scanner/port/schedule scoping, checklist API) | **Requires Tenant Owner verification** of scanner IPs, SaaS/DNS/ISP allowlists (`MA-42-04`) |
| **Missing Organizational Context + Denied-Probe Over-Suspicion (SaaS/DNS/ISP)** | `6` wrong (`11068`, `10402`, `13314`, `10425`, `4659`, `14`, `10534`, `10723` etc.) | `PH_RULE_EXCESS_DENY_SRC`, `PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT`, `PH_RULE_EXCESS_DENY_EXT_COUNTRY`, `PH_RULE_ANOMALY_DNS_DEST` | **Implemented** (`APPROVED_SAAS_SERVICE`, `ISP_TELECOM_INFRASTRUCTURE`, neutral firewall port-profile prompt) | **Requires Tenant Owner verification** of approved SaaS/DNS/ISP infrastructure + live Phase H verification |
| **LLM Reasoning / Single-Port & Bogon Over-Suspicion** | `4` wrong (`16164`, `15166`, `5119`, `7002`) | `PH_RULE_ANOMALY_TRAFFIC_DENIED_*_PORT`, `PH_RULE_BOGON_TRAFFIC` | **Implemented** (Phase D IP boundary + zero-recv detection; Phase E neutral prompt; Phase F narrative gating on `5119`) | Requires Phase H live GPU verification (`MA-42-05`) |
| **Operational Log-Stoppage Prompt Overfit** | `2` FN (`7301`, `11002`) | `PH_RULE_NO_LOGS_VIA_AO`, `PH_RULE_NO_LOGS_FROM_DEVICE` | **Implemented** (Separated log-stoppage vs `PHL_INFO` in Phase D & Phase E) | Requires Phase H live GPU verification |
| **Rule / GT Rationale Discrepancy** | `2` (`16135`, `12450`) | `PH_RULE_WEB_POL_VIOLATION_*` (`Advertising` blocked) | Preserved locked GT verbatim | **Requires authorized human GT audit** on Server 1 (`MA-42-03`) |
| **Validator Harmful Rejections** | `4` (`12609`, `13002`, `16145`, `16149`) | `BOGON_TRAFFIC`, `MISP_MalwareIP`, `WEB_POL_VIOLATION` | **Fixed & Unit-Tested** (`ModelClaimExtractor` + `ModularVerdictValidator`) | Beneficial rejection `15482` preserved |
| **Unsupported Narrative High-Risk Claims Not Blocked** | `2` (`5597`, `5119`) | `malicious_reputation`, `endpoint_compromise` | **Fixed & Unit-Tested** (Pre-publication block in validator) | — |
| **Confidence Overcalibration & Inconclusive Definitive** | `ECE=39.27%`, FID `6552` | `PH_RULE_ANOMALY_SUCCESSFUL_LOGON` (`conf=85`) | **Implemented** (`EvidenceConfidenceCalibrator` + ECE/Brier suite) | Requires live calibration fit verification on Tier B1 (`MA-42-05`) |
