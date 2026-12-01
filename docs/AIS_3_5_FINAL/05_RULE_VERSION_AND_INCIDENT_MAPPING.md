# Phase 4 — Rule Version and Incident Mapping

- Implemented in `RuleMappingService` (`backend/app/services/rule_mapping_service.py`) and Migration `021`.
- Preserves strict historical version provenance: when an incident timestamp precedes XML `import_timestamp` without an explicit `verified_effective_timestamp`, `RuleMappingService` classifies it `CURRENT_RULE_VERSION_UNVERIFIED_HISTORY` and sets `HISTORICAL_RULE_VERSION_UNVERIFIED`, which `VerdictGovernanceEngine` v3.5.0 treats as a material unknown blocking unverified definitive TP/FP.
- **Manifest:** [RULE_VERSION_MAPPING_MANIFEST.json](RULE_VERSION_MAPPING_MANIFEST.json)
