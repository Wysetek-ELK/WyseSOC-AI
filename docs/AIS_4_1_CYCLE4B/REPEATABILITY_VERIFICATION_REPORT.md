# Stage E Repeatability Verification Report (`5 Incidents × 3 Sequential Runs = 15 Runs`)

- **Run Keys:** `AIS41-C4B-REP-R1-20261204`, `AIS41-C4B-REP-R2-20261204`, `AIS41-C4B-REP-R3-20261204`
- **Model & Params:** `Qwen/Qwen3-14B-AWQ`, `temperature = 0.0`, `top_p = 1.0`, `enable_thinking = False`, strictly sequential (`concurrency = 1`)
- **Result Summary:** **`5/5 (100.0%)` exact agreement** on `raw_llm_verdict`, `validated_verdict`, `effective_operational_verdict`, `prompt_tokens`, `completion_tokens`, AND `canonical_request_sha256` across all 3 runs!

| Incident | Rule ID | Raw LLM Verdicts (Match) | Validated Verdicts (Match) | Mode C Eff (Match) | Prompt Tokens | Completion Tokens | Prompt SHA Match |
|---|---|---|---|---|---|---|---|
| `155` | `PH_RULE_UNAUTH_DNS_QUERY` | `['TRUE_POSITIVE', 'TRUE_POSITIVE', 'TRUE_POSITIVE']` (True) | `['TRUE_POSITIVE', 'TRUE_POSITIVE', 'TRUE_POSITIVE']` (True) | `['ANALYST_REVIEW', 'ANALYST_REVIEW', 'ANALYST_REVIEW']` (True) | `[6793, 6793, 6793]` | `[598, 598, 598]` | `True` (`0e3e78d133d8...`) |
| `5594` | `PH_RULE_CLEARTEXT_PWD_OUTBOUND` | `['TRUE_POSITIVE', 'TRUE_POSITIVE', 'TRUE_POSITIVE']` (True) | `['TRUE_POSITIVE', 'TRUE_POSITIVE', 'TRUE_POSITIVE']` (True) | `['ANALYST_REVIEW', 'ANALYST_REVIEW', 'ANALYST_REVIEW']` (True) | `[13522, 13522, 13522]` | `[1189, 1189, 1189]` | `True` (`0aef603666fc...`) |
| `5530` | `PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES` | `['FALSE_POSITIVE', 'FALSE_POSITIVE', 'FALSE_POSITIVE']` (True) | `['FALSE_POSITIVE', 'FALSE_POSITIVE', 'FALSE_POSITIVE']` (True) | `['ANALYST_REVIEW', 'ANALYST_REVIEW', 'ANALYST_REVIEW']` (True) | `[7274, 7274, 7274]` | `[442, 442, 442]` | `True` (`738610a309da...`) |
| `6901` | `PH_RULE_NO_LOGS_VIA_AO` | `['FALSE_POSITIVE', 'FALSE_POSITIVE', 'FALSE_POSITIVE']` (True) | `['FALSE_POSITIVE', 'FALSE_POSITIVE', 'FALSE_POSITIVE']` (True) | `['ANALYST_REVIEW', 'ANALYST_REVIEW', 'ANALYST_REVIEW']` (True) | `[5714, 5714, 5714]` | `[479, 479, 479]` | `True` (`1e529ef5251f...`) |
| `11990` | `PH_RULE_FGT_Config_Change` | `['REQUIRES_ATTENTION', 'REQUIRES_ATTENTION', 'REQUIRES_ATTENTION']` (True) | `['REQUIRES_ATTENTION', 'REQUIRES_ATTENTION', 'REQUIRES_ATTENTION']` (True) | `['ANALYST_REVIEW', 'ANALYST_REVIEW', 'ANALYST_REVIEW']` (True) | `[6946, 6946, 6946]` | `[508, 508, 508]` | `True` (`ef8c665b08f7...`) |
