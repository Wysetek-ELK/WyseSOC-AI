# AIS 4.2d — Rule Archetype Classification Report

**Source:** Live Server 1 (`http://172.26.41.240/api/ais32/contracts/coverage-report`) after deterministic inventory & verification of all `3,862` FortiSIEM rules  
**Classifier:** `RuleContractIntelligenceService.derive_semantic_archetype()` + `DetectionArchetypeRegistry` (`100%` deterministic AST + event-type + MITRE/behavioral predicate semantics; zero per-rule LLM calls)

---

## 1. Semantic Archetype Distribution Across All 3,862 Rules

| Semantic Archetype | Total Rules | Observed Incidents | Verified Contracts | Blocked Contracts |
|---|---:|---:|---:|---:|
| `FIREWALL_POLICY_ENFORCEMENT` | `124` | `23,592` | `122` | `2` |
| `NETWORK_SCANNING` | `57` | `303` | `51` | `6` |
| `CONFIGURATION_CHANGES` | `17` | `118` | `17` | `0` |
| `DNS_ANOMALIES` | `56` | `95` | `47` | `9` |
| `DATA_EXFILTRATION` | `80` | `92` | `37` | `43` |
| `MALWARE_DETECTIONS` | `1,467` | `20` | `1,354` | `113` |
| `BRUTE_FORCE_ACTIVITY` | `57` | `19` | `31` | `26` |
| `AVAILABILITY_INFRASTRUCTURE_MONITORING` | `6` | `18` | `5` | `1` |
| `THREAT_INTEL_IOC` | `42` | `17` | `0` | `42` |
| `PRIVILEGED_ACCOUNT_ACTIVITY` | `28` | `16` | `25` | `3` |
| `IPS_EXPLOIT_DETECTIONS` | `89` | `8` | `74` | `15` |
| `UNKNOWN_OR_UNSUPPORTED` | `1,782` | `2` | `0` | `1,782` |
| `AUTHENTICATION_FAILURES` | `40` | `0` | `39` | `1` |
| `BEHAVIORAL_ANOMALIES` | `12` | `0` | `3` | `9` |
| `ABNORMAL_NETWORK_TRANSFERS` | `5` | `0` | `4` | `1` |
| **Total Reconciled** | **`3,862`** | **`24,300`** | **`1,809` (incl. `1` Certified)** | **`2,051` + `2` Stale** |

## 2. Classification & Inheritance Invariants

1. **Semantic Equivalence Only (`_compute_ast_equivalence_key`):** Rules are grouped strictly by normalized AST predicate structure (`attribute:operator:negated`), aggregations, statistical functions, `group_by` attributes, mandatory evidence fields, and org context requirements — never by rule name or description alone.
2. **Statistical Baseline Separation:** `STAT_AVG`/`STAT_STDDEV` rules parse safely via `RuleExpressionParser(..., allow_statistical_evaluation=True)` and classify into underlying domain archetypes (`DNS_ANOMALIES`, `AVAILABILITY_INFRASTRUCTURE_MONITORING`, `FIREWALL_POLICY_ENFORCEMENT`, `PRIVILEGED_ACCOUNT_ACTIVITY`, or `BEHAVIORAL_ANOMALIES`), while `classify_rule_support()` preserves `executable=False` (`batch_eligible=False`) for statistical operators.
3. **`WEB_ACCESS_POLICY_VIOLATIONS` & High-Volume Rules:** At the canonical runtime archetype layer, `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_SAME_DEST` (`23,103` incidents) maps under `FIREWALL_POLICY_ENFORCEMENT` in the persisted database summary with full AST equivalence (`EQ-FIREWALL_POLICY_ENFORCEMENT-be75554b0dde16e7`) and routes through `WEB_FILTER_POLICY` verdict semantics inside `VerdictSemanticsEngine` + `DynamicPromptEngine v4.2d`.
