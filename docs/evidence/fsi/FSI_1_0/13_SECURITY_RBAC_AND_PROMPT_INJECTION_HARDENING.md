# 13 — Security, RBAC & Prompt-Injection Hardening

- **XML Attack Defense (`defusedxml==0.7.1`):** Rejects XXE, external entities, `<!DOCTYPE>`, `<!ENTITY>`, billion laughs, null bytes, unsupported encodings, non-rule root elements, `> 10 MB` payloads, `> 100,000` elements, and nesting depth `> 32` (`SECURITY_TEST_RESULTS.json`).
- **RBAC & Tenant/Org Scoping (`backend/app/api/rules.py`):**
  - Non-admin roles (`Analyst`, `Viewer`) are denied HTTP 403 by `_require_rule_admin` on `/api/rules/xml/preview`, `/confirm`, `/import`, `/dependencies/{dep_id}/resolve`, `/mapping/reconcile`, and `/{identifier}/versions/{version_id}/activate`, with HMAC-signed `RULE_ACCESS_DENIED` entries in `audit_logs`.
  - Cross-organization confirmation (`Org A` preview confirmed with `Org B` scope) is rejected; reads and dependency queries filter by user organization scope.
- **Prompt Injection Defense:** Imported XML fields (`Description`, `Remediation`, `pattern_logic`) are wrapped in `<UNTRUSTED_INCIDENT_DATA>` delimiters and scanned by `detect_prompt_injection_signals()` in `IntelligencePackageBuilder.build_package()`.
- **Credential & Git Hygiene:** `Rule (1).xml`, `.env`, and runtime credentials are never committed to GitHub (`test_fsi_1_0_xml_lifecycle.py` & UPLA checks).
