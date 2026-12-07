# AIS 4.1 Cycle 4d — Verdict Semantics Isolation & Pre-LLM Evidence Sufficiency

---

## 1. Nine-Dimension Verdict Semantics Isolation

Cycle 4d enforces strict separation across the nine analytical and governance dimensions across [verdict_semantics_engine.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/verdict_semantics_engine.py), [evidence_sufficiency_engine.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/evidence_sufficiency_engine.py), [organizational_context_service.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py), [universal_prompt_engine.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/universal_prompt_engine.py), [modular_verdict_validator.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/modular_verdict_validator.py), and downstream Mode C governance:

| # | Dimension | Implementation Ownership | Cycle 4d Semantic Guarantee |
|---:|---|---|---|
| 1 | **Observed Event Facts** | `EvidenceNormalizationService`, `DeterministicEvidenceNormalizer`, `FACT-DIST-*` | Grounded canonical facts + aggregate distributions preserved independently of rule assumptions or alert wrapper metadata. |
| 2 | **Correlation Rule Trigger Validity** | `DeterministicRuleEngine`, `IntelligencePackageBuilder` | Rule satisfaction confirms rule mechanics fired, **never** automatically establishing a security `TRUE_POSITIVE`. |
| 3 | **Security Detection Intent** | `DetectionArchetypeRegistry`, `RuleIntelligenceAnalyzer`, `SemanticMapping` | Fixed bare `sentbytes` fallback precedence (step 14b after DNS/Scan/Firewall/Bogon/Auth/Policy) and guarded stale `RuleIntelligenceSnapshot` `EXFILTRATION` overrides on `DNS`/`BOGON`/`TRAFFIC_DENIED`/`EXCESS_DENY`. |
| 4 | **Threat / Policy Violation Evidence** | `ModelClaimExtractor`, `ModularVerdictValidator`, `ReasoningIntegrityEngine` | Malicious/blocked probes (`18988`) can be `TRUE_POSITIVE`; absence of TI never proves benignity alone; negated phrases (`"no denied flows"`) never false-trigger contradiction errors. |
| 5 | **Organizational Authorization** | `OrganizationalContextService.classify_authorization_state()` | Four isolated states: `VERIFIED_AUTHORIZED`, `VERIFIED_UNAUTHORIZED`, `UNKNOWN`, `NOT_APPLICABLE`. `ASSET_INVENTORY` and `INTERNAL_IP_RANGE` (`authorizes_activity=False/None`) never equate to `VERIFIED_UNAUTHORIZED`. |
| 6 | **Operational Impact** | `VerdictSemanticsEngine`, `ModularVerdictValidator` | Informational (`PHL_INFO`) log-delay notices and live EPS variance alerts without outage signals map to `operational_impact=NOT_DETECTED` without requiring maintenance authorization. |
| 7 | **Pre-LLM Evidence Sufficiency** | `EvidenceSufficiencyEngine.assess_pre_llm_sufficiency()` | Four testable states (`SUFFICIENT`, `PARTIALLY_SUFFICIENT`, `INSUFFICIENT`, `CONTRADICTORY`) separating material vs non-material gaps before inference. |
| 8 | **Analytical Security Verdict** | `UniversalPromptEngine` + `Qwen/Qwen3-14B-AWQ` + `ModularVerdictValidator` | Unverified historical rule version alone no longer blocks evidence-supported Mode B analytical classification (`RAW` and `VALIDATED` preserved distinctly). |
| 9 | **Independent Publication Eligibility** | `VerdictGovernanceEngine` (Mode C) | `HISTORICAL_RULE_VERSION_UNVERIFIED` remains fail-closed (`0%` automated binary publication -> `ANALYST_REVIEW`) until human audit verifies rule effective timestamps. |

---

## 2. Pre-LLM Evidence Sufficiency Engine (`assess_pre_llm_sufficiency`)

Implemented in [evidence_sufficiency_engine.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/evidence_sufficiency_engine.py) (`PreLLMEvidenceSufficiencyState`, `PreLLMEvidenceSufficiencyResult`), executed prior to LLM prompt composition under `AIS41-C4D-CANDIDATE`:

### 2.1 Extracted Diagnostic Signals (`signals`)
Using canonical `FACT-DIST-*` aggregates (`FACT-DIST-FW-ACTIONS`, `FACT-DIST-BYTES-SENT`, `FACT-DIST-BYTES-RECV`, `FACT-DIST-EPS`, `FACT-DIST-TRAFFIC-SCOPE`, `FACT-DIST-SERVICES`, `FACT-DIST-DEST-PORTS`, `FACT-DIST-DEST-IP-TOP`) alongside normalized `EV-*` records:
- `is_info_op` / `has_active_eps`: Informational `PHL_INFO` log-delay without outage keywords (`crash`, `stopped`, `down`, `offline`, `fatal`), or non-zero EPS telemetry (`avg > 0`).
- `is_browsing_fp`: `NETWORK_RECONNAISSANCE` with browsing service, destination ports strictly in `{80, 443, 53}`, `non_timeout_deny == 0`, `total_in > max(total_out, 1024)`, and `timeout` ratio `<= 15%`.
- `is_public_dns_only`: `DNS_SECURITY` port-53 traffic strictly to standard public resolvers (`_PUBLIC_RECURSIVE_DNS_IPS`) with zero threat-intel hits.
- `is_internal_denied_fw` / `is_bogon_unanswered`: `INTERNAL_TO_INTERNAL` 0-byte denied firewall noise, or single unanswered RFC5737/bogon `timeout` (`total_in == 0`, `total_out <= 1024`, zero TI).
- `is_tunnel_vpn_mismatch`: `AUTHENTICATION_SECURITY` outside-country rule triggered by `ipsec-tunnel-*` state transitions (`ipsec connection status`).
- `has_security_ctrl_disable`: `CONFIGURATION_MONITORING` disabling or deleting security/external-resource controls (`enable->disable` on `system.external-resource`, `firewall.policy`, `system.admin`, `log`, `antivirus`, `ips`).

### 2.2 Explicit Sufficiency Classification & Authorization Materiality
1. **`CONTRADICTORY`:** Divergent telemetry (e.g., `> 100 MB` vs `< 100 KB` outbound byte divergence ratio `> 1000` across events) -> `supports_definitive_verdict=False`.
2. **`INSUFFICIENT`:** Missing mandatory core fields (`MISSING_CORE_FIELD:*`), OR unverified external transfer (`DATA_TRANSFER` with zero TI & `authorization_state == UNKNOWN`), OR non-public/multi-target `DNS_SECURITY` / non-browsing multi-port `NETWORK_RECONNAISSANCE` with `authorization_state == UNKNOWN`.
3. **`PARTIALLY_SUFFICIENT`:** Contextual gap exists (e.g., unapproved configuration edit where no security control disablement or outage occurred), `supports_definitive_verdict=True`.
4. **`SUFFICIENT`:** Core telemetry suffices; non-material upstream gaps (`HISTORICAL_RULE_VERSION_UNVERIFIED`, missing SIEM `STAT_AVG`/`STAT_STDDEV` baselines when observed flow telemetry is complete, or `100`-event sample caps on uniform browsing/internal-deny flows) are placed in `missing_non_material_evidence` and do **not** trigger abstention.

When `authorization_relevant == False`, [universal_prompt_engine.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/universal_prompt_engine.py) emits `Authorization Requirement: NOT_APPLICABLE` and suppresses non-authorizing `ASSET_INVENTORY` / `INTERNAL_IP_RANGE` boilerplate so `Authorizes Activity: False` cannot bias the model toward abstention.
