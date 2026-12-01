# 13 — Local LLM Reasoning & Token Budgeting

`UniversalPromptEngine` upgraded to `v3.2a.1` consuming compact deterministic summaries (`deterministic_facts_summary`, compact `correlation_execution`, compact `population_completeness`). Identified and fixed a context overflow where verbose fact objects exceeded the 3328-token budget; compacted payload fits safely within both 4096 and Server 2's 8192-token window.
