# 02 — Frozen Configuration & Cohort Integrity (`AIS_4_1_CYCLE5`)

## Immutable Runtime Configuration (`AIS41-C4F-CANDIDATE`)
Verified identically across local codebase (`AIS32BenchmarkService.get_frozen_cycle5_configuration()`) and live Server 1 (`/api/ais32/acceptance-thresholds`):

| Parameter | Frozen Value | Source / Verification |
|---|---|---|
| Freeze Version | `AIS_4_1_CYCLE4F_FROZEN_FOR_CYCLE5` | `ais32_benchmark_service.py:2141` |
| Candidate Profile | `AIS41-C4F-CANDIDATE` | `ais32_benchmark_service.py:2143` |
| Model Identifier | `Qwen/Qwen3-14B-AWQ` | Server 2 `vLLM 0.33.0` (`max_model_len=8192`) |
| Inference Parameters | `temperature=0.0`, `top_p=1.0`, `enable_thinking=false`, `concurrency=1` | `ais32_benchmark_service.py:2151-2153` |
| Token Budget | `max_context=8192`, `max_completion=768`, `target_input=7424` | Remote `/tokenize`: `100/100` fit (`max=7413`, `overflow=0`) |
| Prompt Engine Version | `AIS41_C4F_TRUSTWORTHY_v4.1-c4f-trustworthy` | `universal_prompt_engine.py:53` |
| Deterministic Evaluator | `3.6.1` | `deterministic_rule_engine.py:34` |
| Rule Intelligence Engine | `3.2.0` | `ais32_benchmark_service.py:2149` |
| Modular Verdict Validator | `3.2.0` | `ais32_benchmark_service.py:2146` |
| Governance Policy & Validator | `3.5.0` / `3.5.0` | `verdict_governance_engine.py:36-37` |
| Threshold Hash (SHA-256) | `72ffe6365a7cbf079a6e2813588b5157533e896c37b85084048ee9f5d8c8562b` | Identical local & Server 1 |
| Configuration Hash (SHA-256) | `64e08e75e936b3b530fa898e106cacadf646d2bb742ff1542082340d54a54fb4` | Identical local & Server 1 |

## Ground Truth Isolation Proof
1. **Inference Payload Isolation:** `build_model_facing_payload()` (`model_payload_allowlist.py`) and `UniversalPromptEngine` (`universal_prompt_engine.py:5-15`) strip `ground_truth`, `resolution`, `cleared_reason`, `analyst_verdict`, `ai_verdict`, `AnalystVerdictReview`, and `BenchmarkCohortItem.certified_verdict`.
2. **Holdout Manifest Separation:** `AIS31BenchmarkService.build_frozen_manifest(include_ground_truth=false)` (`manifest_sha256: 89b2434258b87dcd7a30830304ea84a4efda99cca18098a54286be5d64b6768a`) emits zero human GT labels (`rag_excluded=true`, `memory_excluded=true`).
3. **Zero Learning / Cohort Contamination:** `in_learning_records=0/100`, `in_other_benchmark_cohort=0/100`, `DEV20` overlap `0/100`.
4. **No Code Modifications:** `git rev-parse HEAD` remains `84fd9166c235b7c0b85af2978930084865cb0745` (`AIS41-C4F-CANDIDATE` prompts, deterministic AST rules, validators, and thresholds untouched).
