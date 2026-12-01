# 11 — AIS Intelligence & Governance Integration

- **Unified Shared Rule Context (`IntelligencePackageBuilder.load_fsi_rule_context()`):**
  - Loads immutable `RuleVersion` metadata (`raw_artifact_sha256`, `canonical_definition_sha256`, `correlation_operators`, `global_constraints`, `version_number`), `IncidentRuleMapping.historical_version_status`, and resolved `RuleDependency` members into `VerifiedIntelligencePackage`.
  - Used symmetrically by BOTH live triage (`verdict_pipeline.py`) and benchmark Mode B (`ais32_benchmark_service.py` -> `UniversalPromptEngine.compose_prompt`), verified bit-for-bit by `test_production_and_benchmark_canonical_request_parity`.
- **12-Factor Cache Key Binding:** `DeterministicCacheService.build_cache_key()` binds `rule_version`, resolved dependency keys, and `historical_version_status` inside `context_version` so XML rule upgrades or dependency resolutions invalidate stale cached packages immediately.
- **Untrusted Rule Text Prompt-Injection Guard:** `IntelligencePackageBuilder.build_package()` runs `detect_prompt_injection_signals()` on imported `Description`, `Remediation`, and `pattern_logic`, wrapping rule specs inside `<UNTRUSTED_INCIDENT_DATA>` delimiters and surfacing warnings cleanly.
- **Governance Preservation:** `VerdictGovernanceEngine.govern()` and all existing AIS 3.4 principles (Principles 15 & 16, `ACCEPT`/`REPAIR`/`REPLACE`/`HOLD`, Mode B ceiling parity) remain unchanged and verified.
