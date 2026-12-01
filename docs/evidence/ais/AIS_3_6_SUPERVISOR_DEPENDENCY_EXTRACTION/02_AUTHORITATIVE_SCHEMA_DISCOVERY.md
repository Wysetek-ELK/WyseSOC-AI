# 02 — Authoritative Schema Discovery (`BLOCKED / NOT_EXECUTED`)

- **Status:** **`BLOCKED`** (Remote Stage 1 PostgreSQL metadata query `stage1_remote.sh` was NOT executed because direct agent `ssh` is blocked by UPLA Gate 2 PreToolUse hook and interactive IDE terminal execution was not completed.)
- **PostgreSQL Schema Hypothesis Status:** The previously suggested table names (`ph_group`, `ph_group_item`, `ph_event_type`, `ph_drq_rule`) remain **`UNVERIFIED_HYPOTHESIS`** against live `172.26.26.31`. Per Section 8 invariant, **no guessed SQL extraction queries were executed**.
- **Staged Read-Only Discovery Command Ready in Access-Controlled Local Path:**
  - Script: `C:\Users\amits\fortisiem-secure-exports\stage1_remote.sh`
  - Inspects: FortiSIEM release/version files, `/opt/phoenix/config/phoenix_config.txt` non-secret role metadata, running processes, `sudo -n -l`, and `information_schema.tables` matching `(group|event|net|app|dev|domain|org|cust|rule|audit|cmdb)` inside `BEGIN TRANSACTION READ ONLY; SET LOCAL statement_timeout='5000';`.
