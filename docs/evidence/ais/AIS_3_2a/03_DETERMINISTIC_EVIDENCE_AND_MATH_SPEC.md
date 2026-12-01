# 03 — Deterministic Evidence Normalization & Exact Math Specification

Implemented in `backend/app/services/deterministic_evidence_engine.py`: 8 `FieldValueState` values (`MISSING`, `EXPLICIT_NULL`, `EMPTY`, `ZERO`, `INVALID`, `UNVERIFIED`, `CONFLICTING`, `VERIFIED`), SHA-256 raw event hashing, no zero-coercion for missing counts/bytes, exact integer nanosecond timestamp arithmetic (`eventtime` / `eventTime`), and 4 `PopulationStatus` states (`COMPLETE`, `INCOMPLETE`, `UNKNOWN`, `CONFLICTING`).
