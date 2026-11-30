# 04 — Structured Output & Qwen3 Truncation Root-Cause Analysis

- **Generated:** `2026-11-30` (AIS 3.4 FAST-TRACK Cycle 2)
- **Model:** `Qwen/Qwen3-14B-AWQ` on Server 2 (`vLLM`, `max_model_len = 8192`)
- **Transport:** `OpenAICompatibleProvider` / `ais27_benchmark_runner._dispatch_vllm` with explicit `chat_template_kwargs = {"enable_thinking": false}`

---

## 1. Observed Cycle 1 Truncation Pattern (`AIS34-DEV-CYCLE1-20261130`)

Across the six Cycle 1 Mode B runs, `4 / 6` incidents (`21614`, `15991`, `10`, `106`) exceeded the Cycle 1 completion limit and hit `finish_reason = "length"`:

| Run | Incident Sample | `max_tokens` (Completion Budget) | Input Wire Tokens (Mode B) | Attempt 1 Completion Tokens | Retry / Total Completion | Result |
|---|---|---:|---|---:|---:|---|
| Baseline (`AIS34-DEV-BASE-20261130`) | `21614`, `15991`, `15580`, `10`, `15657` (`106` overflowed Mode B) | `1024` | up to `6,911` (`21614`) | `728–831` | `0` retries (`728–831`) | `5/5` complete, `0` truncations |
| Cycle 1 (`AIS34-DEV-CYCLE1-20261130`) | `21614`, `15991`, `15580`, `10`, `15657`, `106` | `768` | `4,023–7,135` | `768` on `4/6` (`688–716` on `2/6`) | `4/6` retried at identical `768` (`1,536` total) | `4/6` `TRUNCATED_OUTPUT`, `2/6` `VALIDATED` |

---

## 2. Exact Root Causes Established

1. **Aggressive Completion Down-Capping (`verdict_pipeline.py` vs. `llm_config_service.py`):**
   - `verdict_pipeline.py` previously clamped `reserved_comp_tokens` down to `768` (`if reserved_comp_tokens > 768: reserved_comp_tokens = 768`), overriding `1024` even on `8,192`-context models.
   - `OpenAICompatibleProvider.generate_verdict` also defaulted `effective_max_tokens = 768` when `max_tokens_override` was omitted instead of reading `self.max_tokens` / `settings.LOCAL_LLM_MAX_TOKENS`.
   - Meanwhile, Cycle 1 empirical token lengths (`728–831` in Baseline, `688–716` on the two valid Cycle 1 outputs) proved that the prior `16`-key Mode B JSON schema hovered around `700–850` completion tokens, guaranteeing truncation on complex incidents at `max_tokens = 768`.

2. **Verbose Mode B Schema & Duplicate Evidence Keys (`universal_prompt_engine.py`):**
   - `_MODE_B_STRUCTURED_OUTPUT_CONTRACT` instructed the model to emit redundant `cited_evidence_ids` alongside `evidence_ids` inside every `supporting_claims` object, plus unconstrained prose lengths across `reason`, `rule_criteria_assessment`, `claim_text`, `missing_decisive_evidence`, `contradictory_evidence`, `recommended_action`, `uncertainty_reasons`, and `analyst_questions`.

3. **Un-Budgeted Blind Retries (`ais32_benchmark_service.py`):**
   - On `TRUNCATED_OUTPUT` or `INVALID_SCHEMA`, Mode B retried with the exact same `max_tokens` (`768`) without headroom calculation (`available_headroom = eff_max_context - est_retry_wire - 96`) or concise retry framing, wasting `768` completion tokens only to truncate identically (`total = 1,536`).

4. **Thinking Mode vs. Token Budget Verification (`Qwen/Qwen3-14B-AWQ`):**
   - Both `openai_compatible.py` and `ais27_benchmark_runner.py` explicitly set `chat_template_kwargs: {"enable_thinking": False}`.
   - Cycle 2 adds explicit telemetry in `_dispatch_vllm` and `attempt_audit` (`reasoning_content`, `reasoning_tokens`, `has_think_tags`, `thinking_enabled`, `first_attempt_valid`, `first_attempt_truncated`, `first_attempt_finish_reason`) so any accidental reasoning-token or `<think>` leakage is directly measured rather than assumed.

---

## 3. Cycle 2 Fixes Applied

1. **Concise Mode B JSON Contract (`universal_prompt_engine.py`):**
   - Bounded `reason <= 65 words`, `rule_criteria_assessment <= 30 words`, `claim_text <= 18 words`, `recommended_action <= 25 words`, `max 2 supporting_claims`, `max 2 missing_decisive_evidence`, `max 1 contradictory_evidence`, `max 2 uncertainty_reasons`, `max 1 analyst_questions`.
   - Removed duplicate `cited_evidence_ids` from the Mode B prompt example while keeping backward-compatible parser/validator support (`ModelClaimExtractor` / `_ALLOWED_SCHEMA_KEYS`).
2. **Shared Production-Benchmark Token Allocation (`LLMConfigService.resolve_runtime_token_budget`):**
   - Unified `verdict_pipeline.py`, `ais32_benchmark_service.py`, and `openai_compatible.py` on a single allocator (`eff_max_context - eff_max_completion`) without hidden `768` down-caps on `>=8192`-context models.
3. **Bounded Corrective Retry & Telemetry (`ais32_benchmark_service.py`):**
   - First-attempt truncation triggers a compact JSON retry (`max 2 supporting_claims`, concise reason) and only increases `attempt_max_tok` within verified `eff_max_context - est_retry_wire - 96` headroom (`never exceeding context`), while preserving `first_attempt_valid` and `first_attempt_truncations` separately from final-attempt recovery.
