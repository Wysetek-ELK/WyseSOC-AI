# AIS 4.2d — Centralized Manual Action Center Report

**Endpoint & UI:** `GET /api/ais32/manual-actions`, `POST /api/ais32/manual-actions/reconcile`, `POST /api/ais32/manual-actions/{action_id}/resolve` & `Agent Intelligence Studio -> Manual Action Center` (`?tab=manual_actions`)  
**Table:** `manual_action_items` (Alembic Migration `026`)

---

## 1. Live Server 1 Consolidated Action Queue

- **Banner Observed:** `Reconciled Manual Action Center: 1476 opened, 0 updated, 0 auto-resolved.` (Second run after cohort evidence verification: `0 opened, 1476 updated, 0 auto-resolved.`)
- **Totals:** `Total: 1,476` | `Open: 1,476` | `Auto-Resolved: 0` | `Resolved: 0`

### By Category (`7` Consolidated Domains)
| Category | Open Count | Status on Server 1 |
|---|---:|---|
| `RULE_CONTRACT_CERTIFICATION` | `1,240` | Grouped deterministically verified equivalence batches & pending human approvals |
| `FORTISIEM_DEPENDENCY_GAP` | `224` | Unresolved `Group@...` / `DeviceToCMDBAttr:...` FortiSIEM dependencies |
| `UNSUPPORTED_RULE_SEMANTICS` | `11` | Rules with unsupported operators (`FOLLOWED_BY`, `LookupTableHas`, etc.) |
| `DEPLOYMENT_APPROVAL` | `1` | Release/pilot threshold or deployment gate tracking |
| `ORGANIZATIONAL_AUTHORIZATION` | `0` | All `36` existing org records are `APPROVED`, `0 Pending`, `0 Expired` (tenant auth gaps tracked separately in Remaining Manual Actions) |
| `GROUND_TRUTH_CONFLICT` | `0` | `0` unresolved `DISPUTED` / `CONFLICT_PENDING_ADJUDICATION` items |
| `MISSING_AUTHORITATIVE_EVIDENCE` | `0` | `20/20` DEV20 and `100/100` H100 evaluated incidents have `EVIDENCE_PRESENT` |

### By Priority
- `P0`: **`43`** actions (covers high-incident rules/dependencies affecting `24,286` incidents)
- `P1`: **`208`** actions
- `P2`: **`3`** actions
- `P3`: **`1,222`** actions

## 2. Verified Invariants (`test_ais_4_2d_contract_and_action_center.py`)

- **Strict Tenant Isolation:** Non-admin tenant users view strictly `customer == user.customer` or `GLOBAL` actions (`PermissionError` -> HTTP `403` on cross-tenant query).
- **Deduplication & Drift Reopen:** Upserted by `(customer, dedup_key)`; `AUTO_RESOLVED` items reopen cleanly as `REOPENED_BY_RUNTIME_DRIFT` only if underlying state regresses (e.g., hash drift), without re-prompting dismissed/resolved approvals unnecessarily.
- **Auto-Resolution:** Verified end-to-end in `test_manual_action_center_7_domains_tenant_isolation_and_auto_resolve` when adjudicated ground-truth conflicts and recovered evidence snapshots automatically transition open items to `AUTO_RESOLVED`.
