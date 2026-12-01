# 13 — Local LLM Context Budget & Compaction Report

- Remote vLLM `/tokenize` enabled within `8,192` context (`max_completion_tokens=1024`).
- `0/40` overflows. Mode A avg prompt `5424.2` tokens (max `7061`); Mode B avg prompt `5885.9` tokens (max `7142`).
