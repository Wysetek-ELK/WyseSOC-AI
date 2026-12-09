# 05. Generalized LLM Intelligence Optimization & Prompt Engineering

**Modified Modules:**  
- `backend/app/services/universal_prompt_engine.py` (`PROMPT_ENGINE_VERSION_AIS42 = "v4.2-generalized"`)  
- `backend/app/services/ais32_benchmark_service.py` (Ablation Profiles)

---

## 1. Neutral, Generalized Prompt Architecture (`v4.2-generalized`)

Rebuilt AIS 4.2 system prompt (`_CORE_POLICY_AIS42`) and archetype guidance (`_ARCHETYPE_GUIDANCE_AIS42`) to emphasize:
- Explicit separation of **correlation rule match**, **security observation**, **policy violation**, **malicious intent**, **compromise**, and **verified authorization**.
- Neutral guidance across `FIREWALL_SECURITY`, `NETWORK_RECONNAISSANCE`, `IPS_IDS`, `OPERATIONAL_MONITORING`, `DNS_SECURITY`, `DATA_TRANSFER`, `AUTHENTICATION_SECURITY`, and `THREAT_INTELLIGENCE`:
  - Blocked traffic neither proves benign intent (e.g., confirmed IPS/MISP attack blocked at perimeter can still be a valid TP threat alert) nor proves confirmed compromise.
  - Denied traffic on single destination ports (`443`/`53`/common SaaS) without threat-intel, payload exploit, or multi-port scan breadth is not malicious probing by default.
  - Missing organizational context does not establish malice; verified authorization context is required to treat IPS/VAPT/cleartext tests as benign.
  - Direct injection of computed `Deterministic Semantics` block (network boundary, firewall action semantics, bidirectional session flag, 7-stage status) cleanly within prompt budget.
- Zero hardcoded incident IDs, IPs, domains, or expected-verdict leakage.

---

## 2. Controlled Ablation Framework (Profiles A–E)

Added deterministic ablation switches in `ais32_benchmark_service.py`:
- `AIS42-ABLATION-A-RAW`: Raw evidence prompt only (no deterministic sufficiency semantics, no verified org context, raw LLM scoring).
- `AIS42-ABLATION-B-DET`: Deterministic rule + evidence semantics enabled, org context omitted.
- `AIS42-ABLATION-C-ORG`: Verified organizational context enabled, deterministic sufficiency hints omitted.
- `AIS42-ABLATION-D-HYBRID`: Full hybrid prompt (`v4.2-generalized` + deterministic intelligence + verified org context), evaluated before validator overrides.
- `AIS42-CANDIDATE`: Full hybrid intelligence + Phase F validator precision + Phase G calibrated trustworthiness + governance layer.

**Verification:** Unit-tested via `test_phase_e_and_g_ablation_prompts_and_calibration`. Live GPU ablation measurement on Server 2 is queued (`MA-42-05`).
