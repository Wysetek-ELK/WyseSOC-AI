# 03 — Live Sequential GPU Baseline Results (Cycle 4d Runtime)

- **Run Key:** `AIS41-C4E-BASELINE-20261208T123710Z`
- **Candidate Profile Executed:** `AIS41-C4D-CANDIDATE` (untouched Cycle 4d runtime on Server 1 before Cycle 4e optimizations).
- **GPU Model Verified:** `Qwen/Qwen3-14B-AWQ` on Server 2 (`models_http_status=200`), executed strictly sequentially (`concurrency=1`).
- **Execution Wall Time:** `1107.13s` (`20/20` completed, `0` failures, `0` context overflows, `0` retries).

## Certified GT-3 Population (`N=10`, Conflicts Excluded)
- **Validated Confusion Matrix:** `TP=2`, `TN=5`, `FP=0`, `FN=0`, `Abstentions=3`
- **Selective Binary Accuracy:** `7/7` (`100.0%`)
- **Decision Coverage:** `7/10` (`70.0%`)
- **Correct Verdict Yield:** `7/10` (`70.0%`)
- **TP Precision / Recall:** `2/2` (`100.0%`) / `2/2` (`100.0%`)
- **FP Precision / Overall Recall:** `5/5` (`100.0%`) / `5/8` (`62.5%`)
- **Average Latency / Tokens (GT-3):** `55368.43 ms`, `avg_prompt=5624.0`, `avg_completion=480.9`, `avg_grounding=1.0`

## Diagnostic Results on Unresolved Conflicts (`N=10`, Excluded from Accuracy)
- Definitive FP (`6`): `13445`, `22284`, `5530`, `6562`, `18092`, `21614`
- Definitive TP (`1`): `11990`
- Abstentions (`3`): `12942`, `10548`, `12058`