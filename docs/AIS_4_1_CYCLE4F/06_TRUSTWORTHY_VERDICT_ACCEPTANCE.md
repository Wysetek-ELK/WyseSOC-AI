# 06 — End-to-End Trustworthy Verdict Architecture Acceptance (Phase F)

## Verified 9-Stage Architecture Pipeline
`Raw FortiSIEM Evidence -> Verified Detection Rule Semantics -> Deterministic Rule Evaluation -> Verified Organizational Context -> Evidence Sufficiency Intelligence -> LLM Reasoning (Qwen/Qwen3-14B-AWQ) -> Independent Verdict Validation -> Confidence & Publication Governance -> Final Trustworthy Verdict`

## Architectural Distinction Matrix (Empirically Verified on DEV20 + Cycle 4f)
| Principle | Verification Evidence |
|---|---|
| **Detection Trigger != Malicious Incident** | `5530`, `22284`, `6562`, `18092`, `8531`, `8562`, `12942`, `6901`, `4317`, `12440`, `13445`, `21614` all triggered valid FortiSIEM rules (`detection_validity=CONFIRMED` or operational match) while accurately classified `FALSE_POSITIVE`. |
| **Absence of Compromise != Automatic False Positive** | `155` (unverified external DNS), `12331` (unverified multi-port scan), `11990` (unverified admin GUI config edit), `10548` & `12058` (unverified large outbound transfers) have zero confirmed compromise telemetry yet strictly abstain (`REQUIRES_ATTENTION`) rather than fabricating `FALSE_POSITIVE`. |
| **Observed Activity vs Organizational Authorization** | `27/27` `ASSET_INVENTORY` / `INTERNAL_IP_RANGE` records supply infrastructure context (`grants_authorization=false`) without ever fabricating `VERIFIED_AUTHORIZED` or `VERIFIED_UNAUTHORIZED`. |
| **Policy Violation vs Security Compromise** | `22284`, `5530`, `6562` (`WEB_FILTER_POLICY`) isolate blocked consumer/advertising web policy alerts from malware/compromise (`0` unsupported claims). |
| **Zero Runtime Human GT Dependency** | `ais32_benchmark_service.py` and `verdict_pipeline.py` operate strictly on SIEM telemetry, authoritative XML rules, dependencies, and approved org context; `HistoricalGroundTruth` and `BenchmarkCohortItem.certified_verdict` are never queried during inference. |
