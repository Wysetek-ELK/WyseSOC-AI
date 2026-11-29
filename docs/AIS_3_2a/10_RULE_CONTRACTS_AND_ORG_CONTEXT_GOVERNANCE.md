# 10 — Rule Contracts & Organizational Context Governance

Verified in unit & integration tests: expired or cross-tenant organizational context records are excluded cleanly (`authorizes_activity=False`, `context_status=UNKNOWN`), and historical analyst verdicts are forbidden as organizational context sources.
