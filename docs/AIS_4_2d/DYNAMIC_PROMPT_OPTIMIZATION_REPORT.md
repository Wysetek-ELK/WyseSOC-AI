# AIS 4.2d — Dynamic Prompt Intelligence Optimization Report

**Engine:** `DynamicPromptEngine` (`DYNAMIC_PROMPT_ENGINE_VERSION_42D = "v4.2d-four-agent"`) integrated with `UniversalPromptEngine` and `AgentAnalyze`

---

## 1. Architecture & Pipeline Formula

```text
Verified Rule Contract
          +
Detection Objective (Agent 1)
          +
Verified Incident Evidence & FACT-DIST-* (Agent 2 -> Agent 3)
          +
Tenant-Specific Organizational Context (Agent 2, isolated)
          +
Evidence Completeness State (Agent 3 Verification Ledger)
          +
Neutral Verdict Instructions (v4.2d Archetype Templates)
          =
Evidence-Grounded LLM Request (<UNTRUSTED_INCIDENT_DATA> isolated)
```

---

## 2. Generalized Optimizations & Bug Fixes Applied in AIS 4.2d

1. **Resolved `AIS42D-` Profile Inheritance Bugs:**
   - Fixed `UniversalPromptEngine.compose_prompt`, `VerdictSemanticsEngine`, and `verdict_pipeline.py` so `AIS42D-*` profiles inherit all `AIS42` deterministic `FACT-DIST-*` summaries, `EvidenceSufficiencyEngine` states, and semantic compatibility overrides (including `PH_RULE_ACCOUNT_LOCKOUT_SYSTEM` and `WEB_FILTER_POLICY`).
2. **Eliminated Duplicate Archetype Overhead & Budget Drops:**
   - Fixed `DynamicPromptEngine.assemble_prompt()` so `four_agent_header` deduplicates the legacy `ARCHETYPE (...)` block from `base_sys` and preserves `v4.2d-four-agent` + `_ARCHETYPE_GUIDANCE_AIS42D` within the `target_input_budget=3584` (max context `8192`) without triggering `CONTEXT_WINDOW_EXCEEDED`.
3. **Generalized Archetype Guidance (`_ARCHETYPE_GUIDANCE_AIS42D`):**
   - `DNS_SECURITY`: Expanded safe resolver handling (RFC1918 + standard public recursive resolvers e.g. `8.8.8.8`/`1.1.1.1`/`9.9.9.9`/`208.67.222.222`/`4.2.2.*` + domestic normal UDP/53 traffic with zero DGA/tunneling/TI -> `FALSE_POSITIVE`), while separating `PH_RULE_UNAUTH_DNS_QUERY` external bypasses and DGA/TI (`TRUE_POSITIVE`).
   - `NETWORK_RECONNAISSANCE`: Distinguished bidirectional standard web/CDN/app traffic (`80,443,53,8080,8443`, `bytes_received_total > 0`, `<=20%` teardown, zero restricted ports -> `FALSE_POSITIVE`) from unapproved external restricted-port/multi-port scans (`TRUE_POSITIVE`).
   - `FIREWALL_SECURITY` & `WEB_FILTER_POLICY`: Clarified external restricted-port inbound probes vs `INTERNAL_TO_INTERNAL` zero-byte noise / UDP-137 NetBIOS / bogon zero-recv / blocked benign web categories (`FALSE_POSITIVE`).
4. **Prompt Injection & Leakage Controls Preserved:**
   - Rule instruction cache keyed strictly by `(rule_id, rule_version, contract_hash, prompt_version)` with zero incident or tenant values.
   - All raw logs wrapped in `<UNTRUSTED_INCIDENT_DATA>` delimiters.
   - `HistoricalGroundTruth` keys and closure labels stripped before prompt construction.
