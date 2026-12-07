# AIS 4.1 Cycle 4d — Cycle 4c Baseline Reconciliation

> **Reconciliation Scope:** Cross-checks the reported Cycle 4c baseline metrics against archived raw artifacts under [docs/ais_4_1/CYCLE4C/](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/ais_4_1/CYCLE4C/BENCHMARK_RESULTS.json), [c4c_dev20_pre_calibration_eval.json](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/ais_4_1/CYCLE4C/raw_evidence/c4c_dev20_pre_calibration_eval.json), and [c4c_retest9_post_calibration_eval.json](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/ais_4_1/CYCLE4C/raw_evidence/c4c_retest9_post_calibration_eval.json).

---

## 1. Mixed-Configuration Provenance Notice

The Cycle 4c final DEV20 table combines two distinct server configurations rather than representing a single uniform benchmark execution:
- **11 incidents (`AIS41-C4C-DEV20-20261207`):** Executed pre-calibration on commit `2a1706a43a5c11f007a44a3646c6f38d2f6b9945` (`155, 12440, 5594, 8562, 22284, 6562, 12942, 18092, 10548, 12058, 11990`).
- **9 incidents (`AIS41-C4C-RETEST9-20261207`):** Retested post-calibration on commit `fe04af06913b3ae2943073c5f83264dd8cdcc411` (`8531, 6901, 4317, 5530, 21614, 109, 12331, 13445, 18988`).

All Cycle 4c raw JSON artifacts remain preserved verbatim in `docs/ais_4_1/CYCLE4C/raw_evidence/` for controlled comparison against Cycle 4d's clean single-SHA DEV20 run.

---

## 2. Exact Metric Reconciliation

| Metric | Reported Cycle 4c Value | Verified Underlying Denominator & Tier | Reconciliation Status |
|---|---:|---|---|
| **Raw LLM selective accuracy** | `80%` | `4/5` conclusive binary raw verdicts (`TP=2 [5594, 18988], TN=2 [22284, 6562], FP=1 [12331], FN=0`) across `AIS41-C4C-DEV20` (11) + `RETEST9` (9) | **RECONCILED** |
| **Validated selective accuracy** | `100%` | `4/4` conclusive Validated Application verdicts (`TP=2, TN=2, FP=0, FN=0`; validator blocked Raw FP `12331 -> REQUIRES_ATTENTION`) | **RECONCILED** |
| **Binary decision coverage** | `22.22%` | `4/18` Validated Application binary decisions over the `18` GT-2 binary incidents (`2` incidents `10548, 12058` are GT-2 `INCONCLUSIVE`). *(Note: Raw LLM binary coverage was `5/18 = 27.78%`.)* | **RECONCILED** |
| **Correct binary verdict yield** | `20% (4/20)` | Full-cohort correct binary yield (`4/20 = 20.0%` including the `2` GT-2 `INCONCLUSIVE` incidents; `4/18 = 22.22%` over the `18` binary GT-2 incidents) | **RECONCILED** |
| **TP recall** | `66.67%` | `2/3` GT-2 TPs (`5594, 18988` classified; `11990` abstained) | **RECONCILED** |
| **FP recall** | `13.33%` | `2/15` GT-2 FPs (`22284, 6562` classified; `13/15` abstained) | **RECONCILED** |
| **Evidence grounding** | `97.5%` | Mean `claim_grounding_ratio_avg = 0.975` (`19/20` incidents at `1.0`; `8562` abstention at `0.5`); `0` unsupported claims in accepted binary verdicts | **RECONCILED** |
| **JSON validity** | `100%` | `20/20` combined DEV20 valid structured outputs (`51/51` including `Pilot7`, `DEV20`, `Retest9`, and `Repeatability 5x3`); `100%` 1st-attempt valid on combined `DEV20` (`20/20`, with `12331` taking 2 inference requests at `max_single_request_prompt_tokens=7492`) | **RECONCILED** |
| **Repeatability** | `100%` | `5/5` incidents (`5594, 18988, 6562, 155, 10548`) × `3` sequential runs = `15/15` identical raw/validated/Mode-C outputs (`35,701` prompt + `2,844` completion tokens/round) | **RECONCILED** |
| **Context overflow** | `0` | `0` overflows (`max_single_request_prompt_tokens = 7,492 <= 8,192`) | **RECONCILED** |
| **Organizational records approved** | `27/27` | `20 ASSET_INVENTORY` (`12 Demo-SOC, 8 GDC_NOC`) + `7 INTERNAL_IP_RANGE` (`3 Demo-SOC, 4 GDC_NOC`), all `VERIFIED` | **RECONCILED** |
| **Activity authorization records** | `0` | All `27` records have `authorizes_activity=None/False`; `0` Section 3B authorization records (`AUTHORIZED_DNS_SERVER`, `AUTHORIZED_SCANNER`, `APPROVED_CONFIG_CHANGE`, etc.) | **RECONCILED** |
| **GT-2 human reviews** | `20/20` | `20/20` `GT2_SINGLE_REVIEW_PROVISIONAL` (`3 TP, 15 FP, 2 INCONCLUSIVE`, `4` single-reviewer notes flagging confirmation on `8531, 18092, 10548, 12058`) | **RECONCILED** |
| **GT-3 certification** | `0/20` | Second independent blind reviewer has not certified any DEV20 incident | **RECONCILED** |
| **Automated binary publication** | `0%` | Mode C issued `0/18` automated binary decisions (`20/20` `ANALYST_REVIEW`) due to `HISTORICAL_RULE_VERSION_UNVERIFIED` (`0/20` verified effective timestamps) | **RECONCILED** |
| **Peak Server 1 RAM utilization** | `98.5%` | `15.13 / 15.36 GB` during long unpooled sequential DEV20 loop, triggering transient worker restarts (`HTTP 500` / socket reset) before recovery | **RECONCILED** |

---

## 3. Root Causes Behind Cycle 4c Excessive Abstention (`14/18` Binary Items)

1. **Verdict Semantics & Authorization Coupling:** Prompts injected `Authorizes Activity: False` (`ASSET_INVENTORY` / `INTERNAL_IP_RANGE` only) alongside `HISTORICAL_RULE_VERSION_UNVERIFIED` (a Mode C publication control), biasing `Qwen/Qwen3-14B-AWQ` to abstain on operational monitoring (`6901, 4317, 21614`), web policy filtering (`5530`), VPN tunnel state (`109`), internal zero-byte denies (`13445`), bogon timeouts (`8531`), and browsing scans (`8562, 12942`).
2. **Archetype Misrouting (`detection_archetype_registry.py` & `RuleIntelligenceSnapshot`):** `any("sentbytes" in f ...)` prematurely captured DNS and firewall rules into `DATA_TRANSFER`, distorting prompt contracts and deterministic feature selection.
3. **Evidence Extraction Gaps (`evidence_normalization_service.py` & `model_claim_extractor.py`):** Fortinet configuration attributes (`cfgpath`, `cfgobj`, `cfgattr`, `ui`, `logdesc`) were absent from normalized canonical facts, blocking config-change verification (`11990`); telemetry naming mismatches (`events_per_sec_metrics`, `distinct_destination_ip_count`) caused claim-grounding drops on statistical alerts (`21614, 12440`).
4. **Prompt Bloat (`149,806` prompt tokens / `7,490` avg across combined DEV20):** Repeated instructions, payload severity shadowing (`MEDIUM` overwriting event `PHL_INFO`), redundant evidence serialization, and non-material blocker warnings pushed single requests up to `7,492 / 8,192` tokens.
5. **Server 1 Memory Growth:** Loading full `Incident` ORM graphs for all 20 items inside one SQLAlchemy session, instantiating ephemeral `httpx.AsyncClient` objects per call, and retaining completed `asyncio.Task` objects in `_ACTIVE_RUN_TASKS` caused memory saturation up to `98.5%`.
