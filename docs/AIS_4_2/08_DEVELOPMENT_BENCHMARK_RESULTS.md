# 08. Development Benchmark Results and Ablation Plan

**Current Status:** **`NOT_EXECUTED_AWAITING_DEPLOY_AND_LIVE_GPU_RUN`**

---

## 1. Execution Scope Constraint & Integrity Statement

In strict adherence to Verdictum AI empirical integrity rules:
- All empirical benchmarks MUST execute real sequential inference using `Qwen/Qwen3-14B-AWQ` on Server 2 (`13.204.214.64:8000/v1`) via Server 1 (`172.26.41.240`).
- Direct SSH/deployment to Server 1 is gated behind UPLA Gate 1 (GitHub synchronization) and Gate 2 (human deployment approval), and Server 2 firewall allows ingress only from Server 1.
- Therefore, **no live GPU development or ablation scores are fabricated or extrapolated here.**

---

## 2. Prepared Controlled Benchmark & Ablation Matrix (Ready for Execution on Server 1/2)

Once deployed under UPLA Gate 1/2, execute sequentially against Tier B1 (`AIS_4_1_DEV20` + `AIS_3_0_INDEPENDENT_HOLDOUT_100` post organizational context verification):

| Profile ID | Deterministic Rules | Verified Org Context | Validator & Calibration | Purpose |
|---|---:|---:|---:|---|
| `AIS42-ABLATION-A-RAW` | Off | Off | Off | Measure raw `Qwen3-14B-AWQ` baseline with unified evidence |
| `AIS42-ABLATION-B-DET` | On | Off | Off | Measure marginal contribution of Phase D 7-stage deterministic evidence |
| `AIS42-ABLATION-C-ORG` | Off | On | Off | Measure marginal contribution of Phase C tenant-verified org context |
| `AIS42-ABLATION-D-HYBRID` | On | On | Off | Measure complete hybrid prompt & reasoning without validator pruning |
| `AIS42-CANDIDATE` | On | On | On | Full AIS 4.2 candidate pipeline (Target: dev stabilization prior to Phase I freeze) |

Track exact metrics specified in Phase H: Raw/Validated/Governed accuracy, TP/FP recall, F1, Balanced accuracy, Coverage, Yield, ECE, Brier score, Validator net contribution, Token usage, and Latency/GPU utilization (`MA-42-05`).
