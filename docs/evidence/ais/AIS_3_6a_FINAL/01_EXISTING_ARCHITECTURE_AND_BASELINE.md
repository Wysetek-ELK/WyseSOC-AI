# 01 — Existing Architecture & Baseline (`AIS 3.6a`)

- **Generated At:** 2026-12-01T18:22:00+05:30
- **Local Base Commit:** `89a100da143d327f800043bd8ac49bbac19ce636`
- **Live Server 1 Code Commit:** `8a82eef45c2e37a37e58d7840a00555269190473` (`http://172.26.41.240`, `verdictum-core-01`)
- **Live Server 1 Health:** `healthy` (PostgreSQL `16.19ms`, Redis `healthy`, `Qwen/Qwen3-14B-AWQ` `ONLINE`, `circuit_breaker_state=CLOSED`)
- **Server 2 (`verdictum-cortex-01`):** `Qwen/Qwen3-14B-AWQ` `ONLINE`, unchanged and untouched.
- **FortiSIEM Supervisor (`172.26.26.31`):** `BLOCKED_EXTERNAL_ACCESS` (zero SSH/DB/TLS bypass attempts).

## Historical Operational Baseline (Preserved Unchanged)

| Metric | Value | Status |
|---|---:|---|
| Total rules | 3,862 | Verified |
| Authoritative XML rules | 3,859 | Verified |
| Executable rules (`stats`) | 3,263 | Verified |
| Dependency-blocked rules | 510 | Verified |
| Unsupported / partial rules | 86 | Verified |
| Metadata-only rules | 3 | Verified |
| Total incidents | 13,347 | Verified |
| Executable incident coverage | 14 (0.10%) | Verified |
| Total dependency records | 244 (215 unresolved input, 29 output-only, 0 resolved) | Verified |
| Priority pilot dependencies resolved | 0 / 8 | BLOCKED |
| Executable pilot rules | 0 / 4 | BLOCKED |
| Protected pilot incidents / blind GT-3 | 40 / 0 certified | NO-GO |
