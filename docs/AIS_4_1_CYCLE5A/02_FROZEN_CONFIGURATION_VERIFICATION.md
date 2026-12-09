# 02 — Frozen Configuration & Integrity Verification (`AIS41-C4F-CANDIDATE`)

## Effective Runtime Verification
Verified identically across local codebase (`AIS32BenchmarkService.get_frozen_cycle5_configuration()`), Server 1 `/api/ais32/acceptance-thresholds`, `/api/ais32/overview`, `/api/llm/config`, and `/api/ground-truth/ais27/runtime-verify`:

| Component | Frozen Runtime Value | Verification |
|---|---|---|
| Freeze Version / Profile | `AIS_4_1_CYCLE4F_FROZEN_FOR_CYCLE5` / `AIS41-C4F-CANDIDATE` | Identical local & Server 1 (`84fd9166`) |
| LLM Model & Engine | `Qwen/Qwen3-14B-AWQ` on `vLLM 0.33.0` (`http://13.204.214.64:8000/v1`) | Never restarted, replaced, or modified |
| Inference Parameters | `temperature=0.0`, `top_p=1.0`, `enable_thinking=false`, `concurrency=1` | Enforced in `_execute_mode_run_locked` |
| Token Budget | `max_context=8192`, `max_completion=768`, `target_input=7424` | Remote `/tokenize`: `100/100` fit (`max=7413`, `overflow=0`) |
| Prompt Engine | `AIS41_C4F_TRUSTWORTHY_v4.1-c4f-trustworthy` | `UniversalPromptEngine` |
| Deterministic Evaluator | `3.6.1` (`3405/3862` AST-executable rules; `20/26` cohort deps resolved) | `RuleIntelligenceEngine 3.2.0` |
| Organizational Context | `27` approved & verified records (`0` pending) | `OrganizationalContextService` |
| Validators & Governance | `ModularVerdictValidator 3.2.0` / `VerdictGovernanceEngine 3.5.0` | Shared operational pipeline |
| Configuration Hash | `64e08e75e936b3b530fa898e106cacadf646d2bb742ff1542082340d54a54fb4` | Exact SHA-256 match |
| Threshold Hash | `72ffe6365a7cbf079a6e2813588b5157533e896c37b85084048ee9f5d8c8562b` | Exact SHA-256 match |

## Ground Truth & Learning Isolation
- `build_model_facing_payload()` + `HistoricalGroundTruthValidator.sanitize_incident_for_inference()` strip all GT/review/operational AI labels.
- `manifest_sha256` (`include_ground_truth=false`): `6943dc8cdcdd87c269b8d3004932a6d8d6e4a9cc83c46396b540d9ae67244aef` (`rag_excluded=true`, `memory_excluded=true`).
- `in_learning_records = 0/100`, `DEV20 overlap = 0/100`.
