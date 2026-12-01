# 08 — Historical Rule Version Integrity & Gate `K03` Correction

## Gate `K03` Reassessment (`PASS` -> **`FAIL` / `BLOCKED`**)

In `AIS_3_6_FINAL`, Gate `K03` was marked `PASS` based on current XML existence (`4/4` pilot rules have `AUTHORITATIVE_XML v1` imported). That assessment did **not** account for historical effective-date validity at incident trigger time. Reconciling against `/api/ais32/pilot/freeze-audit`, `/api/rules/mapping/coverage`, and `/api/rules/*/versions`:

- **`verified_rule_version` (DB):** **`0 / 13,347` (`0.00%`)** (`verified_effective_timestamp = null` on imported `v1` rows)
- **`frozen_rule_sha_matches_live`:** **`0 / 40`** (`40` deltas vs original frozen snapshot)
- **`raw_event_hashes_matched`:** **`40 / 40`** (`0` mismatches)
- **Original Freeze Timestamp:** `2026-11-30T04:46:30Z` (captured pre-XML `AUTO_SYNCED_FROM_INCIDENT` stubs where `pattern_logic=None`)
- **Authoritative XML Import Batch:** `XML-20261201T031919Z-60C53C` at `2026-12-01T03:19:19.240271Z`
- **Pilot Cohort Incident Window:** `2026-11-26` to `2026-11-30`

## Candidate Evaluation Protocol (Preserving Immutability)

1. Original frozen snapshot (`membership_sha256 = 301a762333b4a2e9d1a34258a1683b91f5f0e565c4aa7b042d5a0fc7e36cb57a`) MUST remain immutable.
2. Owner MUST record an explicit historical attestation confirming whether `XML-20261201T031919Z-60C53C` definitions accurately reflect the FortiSIEM rules active during `2026-11-26..2026-11-30`.
3. Only upon owner attestation and K04–K08 completion will a **separate Candidate Evaluation Snapshot** be frozen without altering `original_frozen_snapshot`.
