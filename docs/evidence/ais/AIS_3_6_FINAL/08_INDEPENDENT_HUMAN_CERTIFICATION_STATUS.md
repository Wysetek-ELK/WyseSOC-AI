# 08 — Independent Human Certification Status

- **Status:** `BLOCKED` (`0/40` `GT3_CERTIFIED`; `40/40` `GT0_UNREVIEWED`)
- **Cohort:** `AIS_3_3_PILOT_COHORT` (`40` items: `29` `GDC_NOC`, `11` `Demo-SOC`).
- **Existing User Accounts (`GET /api/users`):** `8` accounts (`admin`, `analyst_a`, `analyst_b`, `viewer` [`GDC_NOC`], `tenant_b_user` [`TENANT_BETA`], `eval_admin`, `eval_analyst`, `eval_other`). Note: `analyst_a`/`analyst_b`/`eval_*` are seeded test/role accounts rather than verified distinct live SOC human reviewers, and `Demo-SOC` (`11` pilot items) has no dedicated analyst tenant account.
- **Required Action:** Owner must onboard/assign 2 independent human SOC analysts with access to both `GDC_NOC` and `Demo-SOC` and complete blind GT-3 reviews on `/human-review-queue`.
