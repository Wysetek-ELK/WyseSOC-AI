# 12 — AI Context Injection & Verdict Impact Audit

This audit traces how organizational authorization is retrieved, represented, passed to Qwen3-14B-AWQ, and weighed during verdict validation and governance.

---

## 1. Retrieval & Representation

1. **Three Invocation Paths:**
   - [`verdict_pipeline.py:746-753`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/verdict_pipeline.py#L746-L753) (uses `UniversalPromptEngine.extract_observed_entities(norm_result, rule)` -> includes `ips`, `src_ips`, `dst_ips`, `domains`, `hosts`, `users`, `processes`, `ports`, `activities`, `rule_id`).
   - [`ais32_benchmark_service.py:746-752`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/ais32_benchmark_service.py#L746-L752) (uses `extract_observed_entities` for `MODE_B`; disables for `MODE_A` & `AIS42-ABLATION-B-DET`).
   - [`agent_investigate.py:604-649`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/agents/agent_investigate.py#L604-L649) (**Gap `FND-12`:** manually builds `observed_entities` with only `ips`, `hosts`, `users`, `ports`, omitting `domains`, `processes`, `activities`, and `dst_ips` — so `APPROVED_SOFTWARE`, `APPROVED_ADMIN_TOOL`, `PROHIBITED_SOFTWARE`, `APPROVED_SAAS_SERVICE`, and domain-based `APPROVED_EXTERNAL_DESTINATION` records fail to match inside the Four-Agent pipeline!).
2. **Absence & Inventory Epistemic State Handling (Verified Compliant):**
   - Missing authorization returns `context_status="UNKNOWN"`, `authorization_state="UNKNOWN"`, `authorizes_activity=False` (`organizational_context_service.py:892-903`).
   - `INTERNAL_IP_RANGE` / `ASSET_INVENTORY` matches return `context_status="VERIFIED_MATCH"` with `authorizes_activity=False` and `authorization_state="UNKNOWN"`, and `UniversalPromptEngine` (`line 1070`) explicitly labels: `Asset/IP inventory matched (grants_auth=False; infrastructure metadata only, NOT unauthorized)`.
   - `EvidenceSufficiencyEngine` (`lines 646-649, 715-724`) distinguishes `NOT_APPLICABLE` (so missing org records do NOT cause false abstentions when telemetry settles the rule) from `UNKNOWN` on auth-material archetypes (`DATA_TRANSFER`, `DNS_SECURITY`, `NETWORK_RECONNAISSANCE`, `CONFIGURATION_MONITORING`).

---

## 2. CRITICAL Verdict Safety Flaws (`FND-09`, `FND-07`)

### Flaw A: Unconditional `FALSE_POSITIVE` Override in `VerdictGovernanceEngine.govern` (`FND-09`)
Inspect [`verdict_governance_engine.py:456-505`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/verdict_governance_engine.py#L456-L505):
```python
        has_verified_exception = bool(org.get("authorizes_activity") is True)
        covers_represented = bool(org.get("covers_all_represented_activity", has_verified_exception))
        ...
        if has_verified_exception and covers_represented:
            policy_verdict = GovernedClassification.FALSE_POSITIVE
            reason_codes.append("VERIFIED_LEGITIMATE_EXCEPTION")
```
**Why This Is Dangerous:**
1. `covers_all_represented_activity` is **never populated** by `resolve_relevant_context`, so `covers_represented` always defaults to `has_verified_exception`!
2. Lines 503–505 run **first**—before evaluating:
   - Whether `ti_malicious` (`verified_current_threat_intel`, computed on line 463) is `True`,
   - Whether `has_edr_compromise` or prohibited activity coexists,
   - Whether `corr.supplied_event_rule_reproduction` shows malicious out-of-band behavior,
   - Whether a multi-entity or mixed-traffic incident contains unauthorized alongside authorized flows!
3. If an approved `AUTHORIZED_SCANNER` IP (especially an unscoped `TENANT_WIDE` record, `FND-07`) matches **any** event in an incident, `VerdictGovernanceEngine` forces `policy_verdict = FALSE_POSITIVE` (`VERIFIED_LEGITIMATE_EXCEPTION`). Only if the validator happens to reject (e.g. semantic mismatch) can line 642 pull it back to `ANALYST_REVIEW` — otherwise even a `TRUE_POSITIVE` proposal from the LLM is **replaced with `FALSE_POSITIVE`** (`REPLACE` at line 647)!

### Flaw B: Automatic `TRUE_POSITIVE` Block in `ModularVerdictValidator.validate` (`FND-09`)
In [`modular_verdict_validator.py:605-612`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/modular_verdict_validator.py#L605-L612):
```python
elif has_org_auth and canon_arch in ("NETWORK_RECONNAISSANCE", "CONFIGURATION_MONITORING", "DNS_SECURITY", "DATA_TRANSFER"):
    final_verdict = "REQUIRES_ATTENTION"
    validation_status = "REJECTED"
    reason_codes.append("BENIGN_CONTEXT_CONTRADICTION")
```
Whenever `has_org_auth` (`authorizes_activity == True`) is set, a `TRUE_POSITIVE` verdict is automatically rejected for those 4 archetypes—even if confirmatory MISP threat intelligence, exploit indicators, or unauthorized secondary targets exist alongside a scanner IP (and note [`AgentInvestigate:605`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/agents/agent_investigate.py#L605) puts `source_ip` AND `destination_ip` in `ips`, so even *inbound attacks targeting an approved scanner's IP* match `pat` at `organizational_context_service.py:768`!).

### Flaw C: Intelligence Package `malicious_est` Auto-Negation
In [`intelligence_package_builder.py:412-416`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/intelligence_package_builder.py#L412-L416):
`malicious_est = "ESTABLISHED" if (ti_matches or has_edr_compromise) else ("NOT_ESTABLISHED" if org_auth_granted else "UNKNOWN")` — treats `authorizes_activity=True` as establishing non-maliciousness (`NOT_ESTABLISHED`) whenever TI/EDR flags are absent, reinforcing confirmation bias.

---

## 3. Direct Answers on Verdict Impact

- **Can missing authorization be treated as legitimate or malicious?** `EvidenceSufficiencyEngine` + `ModularVerdictValidator` enforce `UNKNOWN` semantics well: missing auth blocks uncorroborated TP on `DNS_SECURITY`, `CONFIGURATION_MONITORING`, `DATA_TRANSFER`, and `NETWORK_RECONNAISSANCE` (`AUTHORIZATION_UNVERIFIED`), without inferring malice from empty context.
- **Can authorized scanner IP automatically force every incident from that IP to `FALSE_POSITIVE`?** **Yes — Confirmed (`FND-07` + `FND-09`).** Without mandatory `allowed_targets`/`allowed_ports`/`schedule_window` and directional matching, an approved `AUTHORIZED_SCANNER` yields `authorizes_activity=True`, causing `VerdictGovernanceEngine` line 503 to emit `FALSE_POSITIVE` (`VERIFIED_LEGITIMATE_EXCEPTION`) and `ModularVerdictValidator` line 605 to block `TRUE_POSITIVE`.
