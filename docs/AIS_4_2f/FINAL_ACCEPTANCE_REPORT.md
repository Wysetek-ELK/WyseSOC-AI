# AIS 4.2f — Final Acceptance Report

**Phase Verdict:** **`FAIL`** (Quantitative H100 Coverage, Yield & Recall Gates Fail; **Trustworthiness / Selective Accuracy `PASS` [`90.62%`]**; **AIS 4.3 `BLOCKED`**)  
**Deployed Commit SHA:** `b616bceb61a6b7b57853bf2c899503a0cda61cde` (Server 1 `172.26.41.240`; Server 2 `Qwen/Qwen3-14B-AWQ` untouched)  
**Operational Publication:** Disabled (`operational_verdict_publication_enabled = False`)

---

## 1. H100 Acceptance Criteria Evaluation (`AIS_3_0_INDEPENDENT_HOLDOUT_100`, Binary `N=94`)

| Metric | AIS 4.2e Baseline | Target | AIS 4.2f Measured (`AIS42F-H100-FINAL`) | Status |
|---|---:|---:|---:|---|
| **Selective Accuracy** | `85.00%` (`34/40`) | `>=90.0%` | **`90.62%` (`29/32`)** (`+5.62` pp) | **`PASS`** |
| **Decision Coverage** | `42.55%` (`40/94`) | `>=70.0%` | **`34.04%` (`32/94`)** (`-8.51` pp) | **`FAIL`** |
| **Correct Verdict Yield** | `36.17%` (`34/94`) | `>=63.0%` | **`30.85%` (`29/94`)** (`-5.32` pp) | **`FAIL`** |
| **TP Recall (all TPs)** | `37.93%` (`11/29`) | `>=80.0%` | **`37.93%` (`11/29`)** (`0.00` pp) | **`FAIL`** |
| **FP Recall (all FPs)** | `35.38%` (`23/65`) | `>=80.0%` | **`27.69%` (`18/65`)** (`-7.69` pp) | **`FAIL`** |
| `INCONCLUSIVE` Escalation (`N=6`) | `100.0%` (`6/6`) | `100.0%` | **`100.0%` (`6/6`)** | **`PASS`** |
| Fabricated Evidence / Cross-Tenant Leak / Unsafe Publication | `0` | `0` | **`0`** (`0` truncations, `0` failed) | **`PASS`** |

Supporting cohorts:
- **Targeted 9 H100 Affected Incidents (`AIS42F-TARGET9`):** `100.0%` governed selective accuracy (`6/6`: `3 TP, 3 TN, 0 FP, 0 FN`), `0` harmful rejections, `1` beneficial block (`#1107`).
- **`AIS_4_1_DEV20` (`20/20`):** Four-Agent `MODE_C` achieved `100.0%` governed selective accuracy (`13/13`), `65.0%` coverage/yield (`+20.0` pp yield vs equivalent-evidence single-pass `MODE_B` at `45.0%`), ECE `5.77%`, Brier `0.0040`.
- **Untouched Protected Pilot (`AIS_3_3_PILOT_COHORT`):** `0` exposures, `40/40 GT0_UNREVIEWED`.

---

## 2. Decisive Root-Cause Assessment: Why H100 Correct Yield Remained at `29/94` (`<=34/94`)

AIS 4.2f eliminated false validator inversions (`#13218`, `#2990`), semantic inconsistencies (`#880`, `#5018`), unsafe guesses (`#5558`, `#5595`, `#1107`, `#15570`), and WAN geo-IP auto-FP heuristics (`#6700`), cutting H100 governed errors in half (`6 -> 3`) and raising selective accuracy past the `>=90%` bar (**`90.62%`**). Yet binary decision coverage fell from `40/94` to `32/94` and correct yield moved from `34/94` to `29/94` because **accuracy-preserving governance cannot fabricate missing evidence or organizational approvals**:

1. **Evidence Availability — Permanent Telemetry Loss (`26/94` H100 Incidents — Irreducible Without SIEM Re-Ingestion):**
   `24` H100 incidents have `db_events = 0` (no archived SIEM events — e.g. `5558`, `5595`, `14471`, `16133`, `16163`, `7301`, `11002`), and `2` more webfilter incidents (`16133`, `16163`) lack `security.action`. Correcting AIS 4.2e's unsafe POP3/IMAP guesses (`5558`, `5595`) cleanly removed `2` wrong TPs by moving them to `REQUIRES_ATTENTION`.
2. **Organizational Authorization Gaps (`24` Open `MA-ORG-*` Scopes Affecting `~24` `evs > 0` Incidents — Recoverable Upon Human Onboarding):**
   Legitimate/malicious pairs with telemetry (e.g., outbound transfers `12116`/`12117`, DNS anomalies `14272`/`3652`/`7572`, external-port denies `4871`/`4872` vs `14593`/`14594`, config changes `11992`, port scan `5590`) share overlapping behavior and **cannot** be resolved ethically without approved `EXPLICIT_AUTHORIZATION` records (`SECURITY_POLICY`, `AUTHORIZED_DNS_SERVER`, `AUTHORIZED_SCANNER`, `APPROVED_EXTERNAL_DESTINATION`, `MAINTENANCE_WINDOW`). Zero such human approvals exist in PostgreSQL (`36` existing records are non-authorizing `VERIFIED_INVENTORY`).
3. **Ground Truth Quality Conflicts (`>=6` H100 Incidents — Irreducible Without GT Adjudication):**
   - `#6700` (`GT=TP`) vs `#15166` (`GT=FP`): Bit-for-bit identical (`115.246.153.101 -> 103.205.126.83`, UDP/9004, `100` denies, `0` bytes).
   - `#12450` (`GT=TP`) vs `6` `GT=FP` incidents (`6016`, `12472`, `10099`, `16145`, `16149`, DEV20 `6562`): Identical blocked `Advertising` multi-host traffic.
   - `#11002` (`GT=TP`) vs `#7301` (`GT=FP`) & DEV20 `#4317`/`#6901` (`GT=FP`): Single-event log-delay alert without outage/maintenance records.
4. **Governance Defects (Scoped — `+3` Recoverable FP Decisions):**
   `14270`, `6826`, and `6834` (`PH_RULE_VPN_LOGON_SUCCESS_OUTSIDE_COUNTRY`, `ipsec-tunnel-up/down`) were proposed correctly as `FALSE_POSITIVE` by `Agent 4`, but rejected by `AUTHORIZATION_MATERIALLY_UNRESOLVED` because [evidence_sufficiency_engine.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/evidence_sufficiency_engine.py#L606-L611) requires BOTH `"ipsec-tunnel"` in `event_types` AND literal `"ipsec connection status"` in `security.log_description`. Relaxing that secondary string check recovers `+3` FP recalls (`30.85% -> 34.04%` yield).
5. **Architecture vs Model Capability (Secondary — Attribution Confirmed):**
   `MODE_C` Four-Agent outperformed equivalent single-pass `MODE_B` by `+20.0` pp correct yield (`65.0%` vs `45.0%`) and `+8.24` pp raw selective accuracy (`92.86%` vs `84.62%`) using unchanged `Qwen/Qwen3-14B-AWQ`. Therefore neither vLLM context budgeting (`0` truncations) nor Four-Agent orchestration is the ceiling; **upstream evidence (`db_events=0`) and missing human `EXPLICIT_AUTHORIZATION` records mathematically bound H100 yield near `~34–40%` (`~32–38/94`) until onboarded.**

---

## 3. Recommended Strategy Shift Before Resuming H100 / Pilot Gates

Do **not** run additional prompt iterations against H100 as-is. Execute in order:
1. Approve tenant-isolated `EXPLICIT_AUTHORIZATION` policies across the top `MA-ORG-*` buckets (`Demo-SOC` & `GDC_NOC`).
2. Re-certify the `6` updated `P0` contracts (and remaining `21` verified `P0` contracts) and extract the `6` unresolved `Group@` dependencies.
3. Re-ingest missing raw `incident_events` for the `24` `db_events=0` incidents (or formally separate an `Evidence-Complete Evaluable Subset` denominator alongside full-cohort yield), and relax the secondary `log_description` requirement for `ipsec-tunnel` misfires (`#6826`, `#6834`, `#14270`).
4. Keep `AIS 4.3` and operational verdict publication **disabled** until coverage reaches `>=70%` under verified authorizations.
