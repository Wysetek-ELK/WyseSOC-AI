# 03 — Typed CIDR and IP-Range Membership Evaluation (Phase B)

Implemented in `backend/app/services/deterministic_rule_engine.py` (`EVALUATOR_VERSION = "3.6.0"`):
- **Typed Attribute Scoping (`is_ip_attribute`):** Applied strictly to IP-typed attributes (`source_ip`, `destination_ip`, `reporting_ip`, `srcipaddr`, `destipaddr`, `reptdevipaddr`, `hostipaddr`, `relayipaddr`, `*_ip`, `*_ip_addr`, `*ipaddr`). Preserves exact lowercase string evaluation for `eventType`, application names, device identifiers, and ordinary string lists.
- **Supported Formats (`parse_ip_member_matcher`):**
  1. Exact IPv4 and IPv6 addresses (`ipaddress.ip_address`), including canonical IPv6 equivalence (`2001:0db8::1 == 2001:db8::1`).
  2. Strict IPv4 and IPv6 CIDR networks (`ipaddress.ip_network(..., strict=True)`), including `/32`, `/128`, network/broadcast boundaries, and rejection of host-bits-set CIDRs (`10.20.30.100/29`).
  3. Inclusive lower/upper IP ranges (`lo-hi` and `lo TO hi`) in `IN`, `NOT_IN`, `RANGE`, and `NOT_RANGE`.
  4. Mixed valid IPv4 + IPv6 lists.
- **Three-Valued Logic (`_eval_ip_membership_3vl`):**
  - Malformed observed IP -> `UNKNOWN` for both `IN` and `NOT_IN`.
  - Reversed ranges (`lo > hi`), mixed-family single ranges (`10.0.0.1-2001:db8::1`), malformed CIDRs, or missing dependencies -> `UNKNOWN` (and `NOT UNKNOWN == UNKNOWN`).
  - Partial list soundness: if a valid entry matches (`TRUE OR UNKNOWN == TRUE`), `IN` returns `SATISFIED` and `NOT_IN` returns `NOT_SATISFIED`; non-matching against partial/invalid entries returns `UNKNOWN`.
  - Verified empty list `[]` -> `NOT_SATISFIED` for `IN`, `SATISFIED` for `NOT_IN`; missing (`None`) -> `UNKNOWN`.
