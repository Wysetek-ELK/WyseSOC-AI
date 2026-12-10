# AIS 4.2a — Live Runtime and Deployment Verification (Phase A)

- **Baseline Deployed SHA (Phase A entry)**: `de48a112bdb3521e510f7157ac37af776c1631ca` (following `e2f2e90b7a95ea4fdcd680ea21e0bdebd57f5bcc`)
- **Final Verified Candidate SHA (`AIS42A-CANDIDATE`)**: `41180ff2befd5d43f33593582266a53119d2b593` (`feat/vim-1.0-infrastructure-monitoring`)
- **Architecture Status**: `NO ARCHITECTURAL CHANGE — VERIFIED` (`scripts/validate_architecture_docs.py` passed; canonical doc SHA `7ac2340c6b6d58a016b9404d60f07cf3f546b0dec2c4c28ac6b41609c783f236`)

## Server 1 & Server 2 Verification

| Component | Verified Value | Status |
|---|---|---|
| Server 1 (`verdictum-app-01`) | `172.26.41.240`, `/opt/wysesoc-ai`, PostgreSQL (`2.04ms`), Redis (`queue_depth=0`) | PASS |
| Server 2 (`verdictum-cortex-01`) | `http://13.204.214.64:8000/v1`, model `Qwen/Qwen3-14B-AWQ`, vLLM `0.33.0`, `max_model_len=8192` | PASS |
| Inference Budgets | `context_budget=8192`, `max_tokens=768`, `target_input_budget=7424`, `operating_mode=advisory` | PASS |
| FortiSIEM Integration | `https://172.26.26.31`, `mode=LIVE`, `is_configured=True` | PASS |
| RBAC & Auth Probe | Unauthenticated `/ais32/ais42/dataset-governance` -> HTTP `401` | PASS |
| Live Smoke Test | `chatcmpl-886c476cf0fb62ab` (`823.33 ms`), output `{"smoke_test":"OK","engine":"vllm"}`, SHA `f1f83c121dd10f2bcad8c509410ba31c9520f4920d3862cff844be57908f5d6a` | PASS |
| Tokenizer Fidelity | 6/6 `/ais27/tokenize-verify` cases passed (`near_limit`: `6410` actual vs `6370` est) | PASS |
