# 09 — Live Targeted Optimization Results (`AIS34-C2-TRIAL-*`)

- **Generated:** `2026-11-30` (AIS 3.4 FAST-TRACK Cycle 2 Phase 7)
- **Live Stack:** Server 1 (`172.26.41.240`, commit `1080e2d33021085866c5a0692706e9534d04ad46`) + Server 2 (`Qwen/Qwen3-14B-AWQ`, `max_model_len = 8192`, untouched)
- **Targeted Subset (`N = 4`, failing Cycle 1 incidents):** `21614`, `15991`, `10`, `106` (`Mode B`)

---

## 1. Live Mode B Improvement vs. Cycle 1 (`4/6` Truncations -> `0/4` Truncations)

| Incident | Cycle 1 (`7424/768`, Old Schema) | Trial 0 (`AIS34-C2-TRIAL-768`, Cycle 2 Schema) | Trial A (`AIS34-C2-TRIAL-1024`, Cycle 2 Schema) |
|---|---|---|---|
| `21614` | `TRUNCATED_OUTPUT` (`1,536` ctok, `1` retry, `REPLACE -> ANALYST_REVIEW`) | **`VALIDATED`** (`547` ctok, `7,153` ptok, `0` retries, `ACCEPT -> TP`) | `REJECTED` (`UNSUPPORTED_CLAIM` on `FACT-OBSERVED-DISTINCT-SRC`, `539` ctok, `0` trunc, `REPLACE -> ANALYST_REVIEW`) |
| `15991` | `TRUNCATED_OUTPUT` (`1,536` ctok, `1` retry, `REPLACE -> ANALYST_REVIEW`) | **`VALIDATED`** (`489` ctok, `4,287` ptok, `0` retries, `ACCEPT -> TP`) | **`VALIDATED`** (`489` ctok, `4,287` ptok, `0` retries, `ACCEPT -> TP`) |
| `10` | `TRUNCATED_OUTPUT` (`1,536` ctok, `1` retry, `REPLACE -> ANALYST_REVIEW`) | **`VALIDATED`** (`472` ctok, `4,041` ptok, `0` retries, `ACCEPT -> TP`) | **`VALIDATED`** (`472` ctok, `4,041` ptok, `0` retries, `ACCEPT -> TP`) |
| `106` | **`TRUNCATED_OUTPUT` invalidly `ACCEPT`ed as `TP`** (`1,536` ctok) | **`VALIDATED`** (`552` ctok, `5,892` ptok, `0` retries, `grounding=1.0`, `ACCEPT -> TP`) | **`VALIDATED`** (`552` ctok, `5,892` ptok, `0` retries, `grounding=1.0`, `ACCEPT -> TP`) |

---

## 2. Key Technical Takeaways

1. **Root Cause Eliminated:** Mode B completion lengths dropped from `728–831` (truncating `4/6` at `768`) to `472–552` tokens (`avg 515`), yielding **`4/4 (100%)` first-attempt structured validity** and **`0` truncations** in both Trial 0 and Trial A.
2. **Governance Hardening Verified on Live Qwen3:** In Trial A on `21614`, when `Qwen/Qwen3-14B-AWQ` emitted one valid claim plus one fabricated reference (`FACT-OBSERVED-DISTINCT-SRC`), `ModularVerdictValidator` rejected the claim (`UNSUPPORTED_CLAIM`) and `VerdictGovernanceEngine` demoted `TRUE_POSITIVE` to `REPLACE -> ANALYST_REVIEW` (`PUBLISHED`), leaving `unsupported_claim_total = 1` cleanly tracked instead of leaking an ungrounded `TRUE_POSITIVE`.
3. **Production & Token Parity:** In Trial 0 (`7424/768`), all `4` incidents completed on Attempt 1 with `critical_evidence_dropped = []`, `thinking_enabled = false`, `has_think_tags = false`, and `0` context overflows (`vllm_tokenize_api` wire tokens `4,041–7,153`).
