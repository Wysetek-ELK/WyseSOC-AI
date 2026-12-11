# 06 — Validator Precision & `AIS42B-CANDIDATE` Optimization (Phases F–G)

## Validator Fixes Verified on Holdout100 & DEV20
- **15570 & 21614 (`PH_RULE_ANOMALY_DECREASING_EPS`)**: Recovered `15570` (`ABST -> CORRECT`) via active-EPS variance phrasing; blocked `21614` false TP on DEV20 (`OPERATIONAL_ACTIVE_EPS_CHECK`).
- **7515 (`PH_RULE_ACCOUNT_LOCKOUT_SYSTEM`)**: Fixed `OPERATIONAL_ISSUE` + `TRUE_POSITIVE` semantic compatibility (`ABST -> CORRECT`).
- **5119, 12609, 9620, 8531 (`PH_RULE_BOGON_TRAFFIC`)**: Fixed bogon port-53/browsing FP acceptance (`ABST -> CORRECT` on `5119`, `12609`, `9620` H100 + `8531` DEV20) while blocking uncorroborated zero-byte bogon TP.
- **6552 (`PH_RULE_ANOMALY_SUCCESSFUL_LOGON`)**: Eliminated AIS 4.2a inconclusive-definitive error (`INC_DEF -> ABST`; inconclusive definitive rate **`16.67% -> 0.00%`**).
- **10402, 10723, 16164, 10534 (`PH_RULE_ANOMALY_TRAFFIC_DENIED_OUTBOUND_PORT`)**: Blocked single non-restricted outbound port zero-byte TPs (`WRONG -> ABST`), while preserving internal `INTERNAL_TO_INTERNAL` port-7680 FP (`13445` DEV20) and `15482` (`ABST -> CORRECT`).
- **Validator Net Contribution (H100)**: Improved from **`-2`** in AIS 4.2a (`2` beneficial / `4` harmful) to **`-1`** (`3` wrong-binary TPs caught / `4` conservative FP/TP rejections; **0** inconclusive definitive leaks).
