# Prompt Budget & Wire Token Accounting Audit Report (Stage D Final DEV20)

- **Configured Model & Limit:** `Qwen/Qwen3-14B-AWQ`, `max_context_limit = 8192`, `reserved_completion_tokens = 768`, `target_input_budget = 7424`.
- **Context Overflows (`AIS41-C4B-D-FINAL-20261204`):** **`0 / 20`** (`max_single_request_prompt_tokens = 7394`).
- **Remote Tokenizer Verification:** **`20 / 20` (`vllm_tokenize_api`)** via Server 2 `/tokenize` with `messages` chat template (`enable_thinking=False`).
- **Critical Evidence Retention:** `0` critical evidence fields dropped across all `20/20` runs.

| Incident | Raw Ev Est | Sys Tok | User Tok | Rule Tok | Dep Tok | Org Tok | Template OH | Actual Wire Tok | Compl Budget | Headroom | Tokenizer Source |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `155` | 111,957 | 4,077 | 2,469 | 715 | 681 | 119 | 247 | **6,793** | 768 | 631 | `vllm_tokenize_api` |
| `8531` | 1,548 | 3,781 | 3,098 | 506 | 531 | 119 | 371 | **7,250** | 768 | 174 | `vllm_tokenize_api` |
| `6901` | 480 | 3,138 | 2,354 | 314 | 286 | 117 | 222 | **5,714** | 768 | 1710 | `vllm_tokenize_api` |
| `13445` | 136,005 | 3,676 | 3,247 | 441 | 286 | 117 | 396 | **7,319** | 768 | 105 | `vllm_tokenize_api` |
| `6562` | 12,507 | 3,811 | 3,063 | 542 | 433 | 117 | 299 | **7,173** | 768 | 251 | `vllm_tokenize_api` |
| `4317` | 580 | 3,278 | 2,666 | 396 | 383 | 119 | 253 | **6,197** | 768 | 1227 | `vllm_tokenize_api` |
| `12331` | 38,535 | 3,956 | 3,065 | 657 | 544 | 119 | 373 | **7,394** | 768 | 30 | `vllm_tokenize_api` |
| `11990` | 3,333 | 3,358 | 3,272 | 321 | 337 | 119 | 316 | **6,946** | 768 | 478 | `vllm_tokenize_api` |
| `5530` | 49,694 | 3,941 | 3,095 | 547 | 433 | 117 | 238 | **7,274** | 768 | 150 | `vllm_tokenize_api` |
| `12440` | 60,440 | 3,597 | 2,979 | 471 | 286 | 117 | 346 | **6,922** | 768 | 502 | `vllm_tokenize_api` |
| `5594` | 3,258 | 3,855 | 2,596 | 559 | 534 | 119 | 257 | **6,708** | 768 | 716 | `vllm_tokenize_api` |
| `109` | 5,739 | 3,570 | 3,238 | 461 | 422 | 119 | 410 | **7,218** | 768 | 206 | `vllm_tokenize_api` |
| `18988` | 127,728 | 3,981 | 2,598 | 345 | 377 | 119 | 333 | **6,912** | 768 | 512 | `vllm_tokenize_api` |
| `8562` | 180,404 | 4,081 | 2,500 | 558 | 544 | 117 | 286 | **6,867** | 768 | 557 | `vllm_tokenize_api` |
| `22284` | 13,049 | 3,750 | 2,770 | 524 | 433 | 117 | 247 | **6,767** | 768 | 657 | `vllm_tokenize_api` |
| `12942` | 183,103 | 4,058 | 2,554 | 621 | 504 | 117 | 294 | **6,906** | 768 | 518 | `vllm_tokenize_api` |
| `18092` | 158,514 | 3,611 | 3,320 | 975 | 286 | 119 | 385 | **7,316** | 768 | 108 | `vllm_tokenize_api` |
| `10548` | 6,966 | 3,830 | 2,775 | 532 | 536 | 117 | 397 | **7,002** | 768 | 422 | `vllm_tokenize_api` |
| `12058` | 30,800 | 3,912 | 2,348 | 602 | 571 | 119 | 328 | **6,588** | 768 | 836 | `vllm_tokenize_api` |
| `21614` | 10,528 | 3,226 | 3,319 | 417 | 286 | 117 | 408 | **6,953** | 768 | 471 | `vllm_tokenize_api` |
