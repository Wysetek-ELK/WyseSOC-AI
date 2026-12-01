# 04 — Universal Three-Valued Correlation Execution Engine

Implemented in `backend/app/services/deterministic_rule_engine.py`: safe recursive-descent Boolean AST parser (without `eval`/`exec`), `NOT > AND > OR` precedence, `IN (...)`, `REGEXP` / `NOT REGEXP`, `COUNT` / `COUNT_DISTINCT` / `SUM` / `MIN` / `MAX` / `AVG`, `GROUP BY`, sliding/fixed time windows, 3VL logic (`SATISFIED`, `NOT_SATISFIED`, `UNKNOWN`), and explicit `UNSUPPORTED` handling for temporal `FOLLOWED BY` / `ABSENCE` operators.
