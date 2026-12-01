# 02 — FortiSIEM XML Import Integrity

- **Status:** `PASS` (with `PARTIAL_COMMITTED` intra-file conflict notice)
- **Live Server 1 Import History (`GET /api/rules/xml/import-history`):**
  1. `XML-20261201T031919Z-60C53C` (`Rule (20).xml (+19 more)`, `2026-12-01T03:19:19Z`, `admin`): `PARTIAL_COMMITTED`, `total_detected=3870`, `new=3617`, `unchanged=200`, `metadata_upgrades=42`, `versions_created=3659`, `invalid=0`, `conflicts=11` (5 unique `event_type`s with intra-file conflicts).
  2. `XML-20261130T162343Z-2B6879` (`Rule (1).xml`): `COMMITTED`, `200` detected, `86` new, `1` metadata_upgrade, `113` unchanged.
  3. `XML-20261130T161016Z-38A249` (`Rule (1).xml`): `COMMITTED`, `200` detected, `198` new, `2` metadata_upgrade.
- **Idempotency & Security:** Verified in `test_fsi_1_0_xml_lifecycle.py` and `test_ais_3_5_readiness.py` (`defusedxml 0.7.1`, `forbid_dtd=True`, `forbid_entities=True`, `forbid_external=True`).
- **5 Intra-File Conflict Event Types Excluded:** `PH_RULE_Invoke_Obfuscation_Obfuscated_IEX_Invocation`, `PH_RULE_Invoke_Obfuscation_STDIN_Launcher`, `PH_RULE_Invoke_Obfuscation_VAR_Launcher`, `PH_RULE_Rclone_Config_File_Creation`, `PH_RULE_WMI_Persistence`
