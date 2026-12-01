# Phase 0 — Existing AIS & FSI Architecture and Implementation Audit

- **Generated:** `2026-12-01T04:47:28Z`
- **Workspace Branch / HEAD Baseline:** `feature/phase3-compact-ui` (post-`d510ab4` AIS 3.5 edits)
- **Server 1 Runtime Baseline:** `172.26.41.240` `/api/health` -> `200 OK` (PostgreSQL healthy, Redis healthy, `local_llm=Qwen/Qwen3-14B-AWQ`, `current_s2_health=ONLINE`, `circuit_breaker_state=CLOSED`)
- **Capability Matrix:** [EXISTING_CAPABILITY_MATRIX.json](EXISTING_CAPABILITY_MATRIX.json)
- **AIS 3.4 Gate Reconciliation:** [AIS34_ACCEPTANCE_GATE_RECONCILIATION.json](AIS34_ACCEPTANCE_GATE_RECONCILIATION.json)

## Key Reconciliation Findings
1. Existing FSI 1.0 + VAI-36 multi-file XML importer (`fortisiem_xml_importer.py`, `/api/rules/xml/*`, `/detection-intelligence`) is reused cleanly without introducing a parallel importer or rule engine.
2. Cycle 2 evidence reported `24/35` PASS (`11` non-pass: `3` toolchain debt `G25-G27`, `7` human/owner readiness prerequisites `G28-G34`, `1` permanent safety ban `G35`).
3. Deep AIS 3.5 code inspection uncovered 4 hidden engineering defects in Cycle 2: partial-rule LLM rubber-stamp bypass in `ais32_benchmark_service.py` & `verdict_pipeline.py`, dead `AUTHORIZATION_REQUIRED` string check & Incident 106 blocked-without-auth FP gap in `VerdictGovernanceEngine`, parser gaps (`STAT_AVG`, `LookupTableHas`, quoted section keywords, `BETWEEN`, multi-`WHERE OR`), and `allow_provisional_gt2` bypassing rule/org/threshold gates. All 4 have been fixed and regression-tested.
