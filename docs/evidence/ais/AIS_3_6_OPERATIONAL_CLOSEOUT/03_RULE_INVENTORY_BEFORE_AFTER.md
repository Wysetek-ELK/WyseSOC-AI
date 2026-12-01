# 03 — Rule Inventory Before & After Reconciliation

## Before vs After Live `POST /api/rules/reparse`

| Inventory Field | Before Reparse | After Reparse | Delta | Source Endpoint |
|---|---:|---:|---:|---|
| `total_rules` | 3,862 | 3,862 | 0 | `GET /api/rules/stats` |
| `authoritative_xml_rules` | 3,859 | 3,859 | 0 | `GET /api/rules/stats` |
| `executable_rules` | 3,249 | **3,263** | +14 | `GET /api/rules/stats` |
| `needs_attention_rules` | 613 | **599** | -14 | `GET /api/rules/stats` |
| `dependency_blocked_rules` | 523 | **510** | -13 | `GET /api/rules/stats` |
| `unsupported_rules` | 87 | **86** | -1 | `GET /api/rules/stats` |
| `metadata_only_rules` | 3 | 3 | 0 | `GET /api/rules/stats` |
| `executable_rule_coverage` (incidents) | 20 / 13,347 (0.15%) | **14 / 13,347 (0.10%)** | -6 | `GET /api/rules/mapping/coverage` |

## Exact Reconciliation: `3,263` (`stats`) vs `3,261` (`/api/ais32/overview`)

The remaining 2-rule difference between persisted `executable_rules = 3,263` and `/api/ais32/overview` `executable_ast_supported = 3,261` is completely accounted for without code changes:

1. **Minus 3 (`Rule (7).xml` `GROUP BY`-only rules):** `PH_RULE_ScheduledSQL_Spike_InboundDenied_Traffic`, `PH_RULE_ScheduledSQL_Spike_OutboundDenied_Traffic`, and `PH_RULE_ScheduledSQL_Spike_UnknownEventsFromHost` have `parse_status = 'EXECUTABLE'` in the persisted XML column, whereas `classify_rule_support()` in `rule_mapping_service.py` marks them `INCOMPLETE_DEFINITION` because they contain `GROUP BY` without a standard filter `Pattern`.
2. **Plus 1 (non-XML stub with `pattern_logic`):** `Prisma_SASE_Suspicious_File_Threat_Detection_` has `source_type = 'UNKNOWN'` / `parse_status = 'UNPARSED'` (`metadata_only_rules` in stats), yet its non-XML `pattern_logic` string (`Pattern: Filter_1\nIF\n...`) satisfies `classify_rule_support()` as `COMPLETE_AND_EXECUTABLE`.
3. **Exact Identity:** `3,263 - 3 + 1 = 3,261`.
