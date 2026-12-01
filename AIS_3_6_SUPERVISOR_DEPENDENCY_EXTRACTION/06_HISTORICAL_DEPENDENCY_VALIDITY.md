# 06 — Historical Dependency & Rule Validity (`FAIL / BLOCKED — K03 & K04`)

- **Protected Pilot Incident Window:** `2026-11-26` to `2026-11-30` (UTC)
- **Historical Rule Validity (`Gate K03`):** **`FAIL`** — `verified_rule_version = 0 / 13,347` (`0.00%`); `frozen_rule_sha_matches_live = 0 / 40` (frozen `2026-11-30T04:46:30Z` vs XML import `XML-20261201T031919Z-60C53C` at `2026-12-01T03:19:19Z`, `verified_effective_timestamp = null`). `raw_event_hashes_matched = 40 / 40` preserved immutably.
- **Historical Dependency Validity:** **`NOT_VERIFIED` (`BLOCKED`)** — `0 / 8` current or historical memberships extracted. Even when current FortiSIEM memberships are extracted later, `GDC_NOC`/`Demo-SOC` network/device/app lists remain mutable infrastructure state that cannot be assumed historically valid for `2026-11-26..2026-11-30` without change-control / audit verification or explicit Owner protocol sign-off.
