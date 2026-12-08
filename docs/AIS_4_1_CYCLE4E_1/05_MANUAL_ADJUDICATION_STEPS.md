# 05 — Exact Manual Adjudication Steps (`analyst_c`)

1. Sign in to `http://172.26.41.240/login` as `analyst_c` (`SOC_Manager`, independent from Round-1 reviewers `admin` and `analyst_b`).
2. Navigate to **Human Review Queue** (`/human-review-queue`) → select the **Ground Truth Certification** tab → select Cohort **`AIS_4_1_DEV20`**.
3. Set Status filter to **`Conflict Pending`** (`CONFLICT_PENDING_ADJUDICATION`) to list all `10` disputed incidents:
   `13445`, `11990`, `22284`, `5530`, `6562`, `12942`, `18092`, `10548`, `12058`, `21614`.
4. Click **`Certify`** on each incident in turn and inspect ONLY the raw FortiSIEM logs, triggered detection rule definition, normalized telemetry, and verified organizational context (prior reviewer verdicts and AI verdicts remain strictly blind until you lock).
5. In the **Conflict Adjudication (Independent 3rd-Reviewer GT-3 Resolution)** panel:
   - Explicitly select verdict (`TRUE_POSITIVE`, `FALSE_POSITIVE`, or `INCONCLUSIVE`). *(Note: `TRUE_POSITIVE`/`FALSE_POSITIVE` require `SUFFICIENT` or `PARTIAL` evidence sufficiency; if evidence is `INSUFFICIENT`, select `INCONCLUSIVE`.)*
   - Select **Detection Matched Rule?**, **Authorization Context**, **Reviewer Confidence**, and **Evidence Sufficiency**.
   - Enter an **Evidence-Grounded Adjudication Rationale** (minimum 15 characters) and **Supporting Evidence References** (one per line).
   - Confirm all **3 Mandatory Blind Adjudication Attestations** and click **`Issue Binding GT-3 Adjudication`**.
6. Repeat for all `10` conflicts until `Conflicts = 0`, `GT-3 Certified + Certified Inconclusive = 20/20`, and `Single-Review Coverage = 20/20`.
7. Once complete, run a non-GPU `/ais32/runs/AIS41-C4E-OPTIMIZED-20261208T130551Z/evaluate?mode=MODE_B` call (or verification benchmark if desired) to compute full `20/20` GT-3 certified accuracy metrics.
