# 03 — Deterministic Evidence & Math Reconciliation

- Preserves parser-verified FortiSIEM `Event Type` (`Event Parse Status == 1` or `Event Parser Name`) without fabricating normalized types for raw FortiGate logs.
- Resolved pre-fix pilot bug (`0c81b12`): separated raw vendor `subtype` (`file`) from FortiSIEM `eventType` (`PaloAltoPrismaSASE-THREAT-file`) so `0/20` false conflicts occur across `AIS_2_6E_FROZEN_20`.
