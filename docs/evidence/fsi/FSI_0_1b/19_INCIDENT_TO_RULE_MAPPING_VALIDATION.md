# 19 — Incident-to-Rule Mapping Validation (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part D — Task D5)
- **Date:** 2026-11-30

---

## 1. Local & Remote Mapping Findings

- **Live Server 1 Incident-to-Rule Audit:** **`BLOCKED`** (Server 1 SSH blocked by UPLA Gate 2 hook; protected incident/rule APIs return `401 Unauthorized`).
- **Local SQLite (`backend/ai_verdict.db`, read-only):** `23` incidents (`20` mapped to `2` distinct rules via `Incident.rule_id`, `3` unmapped `rule_id IS NULL`), `51` rules (`0` with raw XML).
- **Mapping Reliability Defects Found in Code (`ingestion_service.py:497-516`):**
  1. Matches by `Rule.event_type == event_type` or `Rule.rule_id == event_type` or `Rule.name == eventName` — **not** scoped by `(siem_instance_id, organization_id)`.
  2. Points `Incident.rule_id` to mutable `rules.id` — cannot distinguish `EXACT_HISTORICAL_VERSION` vs `VERIFIED_UNCHANGED_VERSION` vs `CURRENT_VERSION_ONLY` vs `AMBIGUOUS_RULE_VERSION`.
  3. On cache miss, `_auto_create_rule_from_incident()` creates a rule whose `pattern_logic` falls back to `incidentDetail`, creating `INCOMPLETE_RULE_DEFINITION` / `MISSING_RULE_DEFINITION` ambiguity.
- **Live Validation Status:** **`NOT_TESTED`** for Server 1 live incidents against API-retrieved rules.
