# AIS 4.2a — Model Capability Assessment (`Qwen/Qwen3-14B-AWQ`) (Phase J)

- **Clean Complete-Evidence & Unambiguous Subset (Tier B1 excluding missing-telemetry, unverified-auth-context rules, and GT-ambiguous cases)**:
  - Binary incidents: **48**, Definitive calls: **25/48**, Exact GT matches: **23/25** (**92.0%** selective accuracy).
- **Finding**: On well-instrumented incidents where rule semantics and context are unambiguous, `Qwen/Qwen3-14B-AWQ` achieves **92.0%** selective accuracy and **100%** structured JSON schema compliance (with `1/6` inconclusive definitive verdicts in the final H100 run vs `0/6` in E2). Most remaining abstentions/gaps stem from **unavailable tenant authorization context (`MA-42-04`)** and **missing raw telemetry (`PH_RULE_WEB_POL_VIOLATION_SAME_SRC_MANY_CATEGORIES`)**, rather than raw JSON formatting failure.
- **Recommendation**: **Continue with `Qwen/Qwen3-14B-AWQ` + Obtain Authoritative Tenant Context (`MA-42-04`)** before deciding whether a larger model comparison is justified for subtle IPS/anomaly edge cases. Do NOT switch or resize GPU during AIS 4.2a.
