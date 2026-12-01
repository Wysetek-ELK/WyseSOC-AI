# 09 — FortiSIEM 51-Rule Inventory Reconciliation

Parsed all **51 rules** in `backend/ai_verdict.db`: **49** `EXECUTABLE_SUPPORTED` (0 parse errors), **2** `EMPTY_RULE_TEXT` (`PH_RULE_DEBUG_FUNNEL`, `PH_RULE_HEAVY_TCP_HOST_SCAN_FIXED_PORT`), **0** `PARTIAL_OR_UNPARSED`. Note: `PH_RULE_WEB_POL_VIOLATION_MANY_SRC_SAME_DEST` is absent from local `ai_verdict.db`.
