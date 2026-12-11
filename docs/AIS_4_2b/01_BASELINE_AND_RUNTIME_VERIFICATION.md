# 01 — Baseline and Live Runtime Verification (Phase A)

- **Deployed Server 1 SHA (final AIS 4.2b)**: `f7620078dc9902c13f973044ffd953ddd4c00790` (upgraded via UPLA Gate 1/2 from AIS 4.2a `41180ff2befd5d43f33593582266a53119d2b593`).
- **Server 2 GPU Runtime**: `verdictum-cortex-01` (`Tesla T4`, `Qwen/Qwen3-14B-AWQ`, `12.98 / 15.0 GiB` VRAM pre-run -> `N/A / N/A GiB` post-H100). GPU was not restarted, resized, or modified.
- **Database / Redis / FortiSIEM Health**: PostgreSQL healthy, Redis `queue_depth=0`, FortiSIEM `LIVE`.
- **Protected Cohort Integrity**: `AIS_2_6E_FROZEN_20` (20), `AIS_3_0_INDEPENDENT_HOLDOUT_100` (100, 245 locked reviews), **`AIS_3_3_PILOT_COHORT` (40 items, 0 locked reviews — UNTOUCHED)**, `AIS_4_2_INDEPENDENT_HOLDOUT` (0).
- **AIS 4.2a Reconciled Baseline**: H100 Val `72.00%` sel acc (`4 TP, 14 TN, 3 FP, 4 FN, 69 Abst, 1 Inc-Def`), `26.60%` coverage, `19.15%` yield, `13.79%` TP recall, `21.54%` FP recall, `16.67%` inconclusive definitive rate, `0` operational definitive verdicts, `15.03%` OOF ECE.
