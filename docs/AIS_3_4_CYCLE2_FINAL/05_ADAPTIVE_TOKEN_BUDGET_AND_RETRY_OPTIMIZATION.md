# 05 — Adaptive Token Budget & Bounded Retry Optimization

- **Generated:** `2026-11-30` (AIS 3.4 FAST-TRACK Cycle 2)
- **Model:** `Qwen/Qwen3-14B-AWQ` (`max_context_tokens = 8192`, `enable_thinking = False`)
- **Frozen Cycle 2 Allocation:** `target_input_budget = 7424`, `reserved_completion_tokens = 768`

---

## 1. Shared Production-Benchmark Token Allocator

Cycle 2 eliminates inline allocation overrides between production triage (`verdict_pipeline.py`), `OpenAICompatibleProvider` (`openai_compatible.py`), and offline/online benchmark execution (`ais32_benchmark_service.py`) by routing all callers through `LLMConfigService.resolve_runtime_token_budget()`:

- Inputs: `model_name`, `max_context_tokens`, `max_completion_tokens`, `target_input_budget`.
- Removed `verdict_pipeline.py` hardcoded `if reserved_comp_tokens > 768: reserved_comp_tokens = 768` clamp when higher explicit overrides are tested.
- Replaced hardcoded `effective_max_tokens = 768` in `OpenAICompatibleProvider.generate_verdict` with `self.max_tokens` / `settings.LOCAL_LLM_MAX_TOKENS` (preserving `>= 768` and the `3328/768` rule when `configured_max_context <= 4096`).

---

## 2. Adaptive Headroom-Safe Corrective Retry (`ais32_benchmark_service.py`)

When Attempt 1 produces `TRUNCATED_OUTPUT` (`finish_reason = "length"` or truncated JSON) or `INVALID_SCHEMA`:
1. Attempt-1 metadata (`first_attempt_valid`, `first_attempt_truncated`, `first_attempt_finish_reason`, `first_attempt_completion_tokens`, `first_attempt_prompt_tokens`) is immutable and always reported separately from final retry recovery.
2. Before dispatching the single bounded corrective retry, actual prompt + retry suffix tokens are counted via `ModelTokenizerService.count_wire_prompt_tokens(...)`.
3. `safe_headroom = max(0, eff_max_context - est_retry_wire - 96)`.
4. If Attempt 1 truncated and `safe_headroom > eff_max_completion`, `attempt_max_tok` scales adaptively up to `min(max(eff_max_completion, 1280), safe_headroom)` strictly within the remaining verified context headroom.
5. If `est_retry_wire + attempt_max_tok > eff_max_context`, the retry suffix is dropped and `attempt_max_tok` is capped safely under `eff_max_context - attempt1_wire_tokens - 64` so a retry can never trigger a context overflow.

---

## 3. Live Empirical Comparison & Selected Configuration

| Candidate | Input / Completion Budget | `21614` Input Wire Margin | Valid Struct (1st Try) | Truncations | Validator Outcome (`21614,15991,10,106`) | Selected |
|---|---|---:|---:|---:|---|---|
| **Trial 0 (Selected)** (`AIS34-C2-TRIAL-768`) | `7424 / 768` | **`+271`** (`7,153 <= 7,424`) | **`4/4 (100%)`** | **`0/4`** (`472–552` ctok) | `4/4` `VALIDATED`, `4/4` `ACCEPT` (`PUBLISHED`), `0` unsupported claims | **YES** |
| **Trial A** (`AIS34-C2-TRIAL-1024`) | `7168 / 1024` | `+15` (`7,153 <= 7,168`) | `4/4 (100%)` | `0/4` (`472–552` ctok) | `3/4` `VALIDATED`, `1/4` `REJECTED` (`21614` `UNSUPPORTED_CLAIM` -> `REPLACE -> ANALYST_REVIEW`) | No |
| **Trial B** (`AIS34-C2-TRIAL-1536`) | `6656 / 1536` | N/A | — | — | Skipped (`0` truncations / overflows in Trial 0 & Trial A) | No |

**Rationale:** Because the concise Mode B contract cut output token usage from `728–831` down to `472–552` tokens (`216+` tokens below `768`), keeping `7424 / 768` preserves `271` tokens of input headroom on Incident `21614`, maintains `100%` `VALIDATED` first-attempt execution with `0` retries, and keeps `100%` zero-drift parity with Server 1's `/api/llm/config`.
