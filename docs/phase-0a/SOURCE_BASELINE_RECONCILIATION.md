# Phase 0a — Repository Baseline Reconciliation & Critical Finding Revalidation

- **Execution Mode:** Strictly Read-Only Baseline Reconciliation & Finding Revalidation (NO source code, schema, config, approval, benchmark, or deployment changes).
- **Authoritative Sources Verified:** Git repository history & tree, `backend/` & `frontend/` source code at `HEAD`, [17_CONSOLIDATED_FINDINGS_REGISTER.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/organizational-authorization-audit/17_CONSOLIDATED_FINDINGS_REGISTER.md), [DEPLOYMENT_REPORT.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/upla/upla-20261215-032844-5fe404/DEPLOYMENT_REPORT.md), [GITHUB_SYNC_REPORT.md](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/upla/upla-20261215-032844-5fe404/GITHUB_SYNC_REPORT.md), [BENCHMARK_MANIFEST.json](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/ais_4_2/BENCHMARK_MANIFEST.json), [SHA256SUMS.txt](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/docs/ais_4_2h/SHA256SUMS.txt).

---

## 1. Verified Repository Identity

| Property | Verified Value | Evidence Source |
|---|---|---|
| **Repository Root (Abs Path)** | `C:/Users/amits/OneDrive/Documents/SOC-AI-Agent` | `git rev-parse --show-toplevel` |
| **Git Remote Origin** | `https://github.com/Wysetek-ELK/WyseSOC-AI.git` *(no embedded credentials)* | `git remote -v` |
| **Current Branch** | `feat/vim-1.0-infrastructure-monitoring` | `git branch --show-current` |
| **Full `HEAD` Commit SHA** | `22777f35ecf004194ca412ba96b46e82cdd1b0b2` | `git rev-parse HEAD` |
| **Working Tree Status** | Only untracked `docs/phase-0-consolidated-blueprint/` (+ gitignored `*.zip`, `docs/upla/`) prior to Phase 0a; **0 tracked modifications** | `git status --short`, `git diff --stat` |
| **Latest Authorized GitHub Commit** | `22777f35ecf004194ca412ba96b46e82cdd1b0b2` (`origin/feat/vim-1.0-infrastructure-monitoring`) | `git show-ref` + UPLA `upla-20261215-032844-5fe404` `GITHUB_SYNC_REPORT.md` |
| **Server 1 Deployed Commit SHA** | `22777f35ecf004194ca412ba96b46e82cdd1b0b2` (`verdictum-core-01`, `172.26.41.240`, `/opt/wysesoc-ai`) | UPLA `upla-20261215-032844-5fe404` `DEPLOYMENT_REPORT.md` *(updated from `ec729fa` and earlier `c71186b`)* |
| **Alembic Migration Head** | `026_ais42d_contract_intelligence_and_manual_actions` *(revises `025_ais42c_four_agent_and_evidence_preservation`)* | [026_ais42d_contract_intelligence_and_manual_actions.py](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/alembic/versions/026_ais42d_contract_intelligence_and_manual_actions.py#L19-L20) |

---

## 2. Commit Ancestry & Version Differences

`git merge-base --is-ancestor` confirms a **single linear commit chain** in the same repository (`SOC-AI-Agent`):

```text
c71186b683c116092703bced48a185a96d3747e7  (2026-12-14 20:34 +0530) fix(ais-4.2h): validator/web/recon code
   └──► ec729fa9c10ebea7a0facb2c619db87fa70fbac9  (2026-12-14 22:44 +0530) docs(ais-4.2h): +7 docs under docs/AIS_4_2h/
           └──► 22777f35ecf004194ca412ba96b46e82cdd1b0b2  (2026-12-15 09:03 +0530) docs(audit): +23 docs under docs/organizational-authorization-audit/ [HEAD & Server 1]
```

| Comparison Range | Files Changed | Source Code / Schema / Config Diff | Meaning |
|---|---|---|---|
| `c71186b..HEAD` (`22777f3`) | `30` files (`+3,248` lines), **100% under `docs/`** (`7` `AIS_4_2h` + `23` audit docs) | **0 bytes changed** in `backend/` or `frontend/` | Application runtime code & DB schema at `HEAD` and Server 1 (`22777f3`) are **identical** to `c71186b` and `ec729fa` |
| `ec729fa..HEAD` (`22777f3`) | `23` files (`+1,204` lines), **100% under `docs/organizational-authorization-audit/`** | **0 bytes changed** in `backend/` or `frontend/` | Original audit (`ec729fa`) and Phase 0 (`22777f3`) inspected the exact same code |

---

## 3. Revalidated 16-Finding Status Matrix (`HEAD` = `22777f3`)

All `16` confirmed findings from `17_CONSOLIDATED_FINDINGS_REGISTER.md` were re-checked directly against current source code (`0` `ALREADY FIXED`, `0` `PARTIALLY FIXED`, `16` `STILL PRESENT`). No remediation is duplicated.

| ID | Priority | Revalidation Status | Verified Source Evidence (`HEAD` = `22777f3`) |
|---|---|---|---|
| **FND-01** | **P0** | **STILL PRESENT** | [`manual_action_center_service.py:244-255, 315, 619-634`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py#L244-L255): `_is_scope_authorized` ignores `observed_entities`; line `315` suppresses gap creation whenever `org_pending_groups` has any record for `(cust, ctype)`. |
| **FND-02** | **P0** | **STILL PRESENT** | [`ais32_intelligence.py:757, 767, 860-1035`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/ais32_intelligence.py#L755-L1038), [`tenant_scope.py:26-35`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/tenant_scope.py#L26-L35), [`Sidebar.tsx:132`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/layout/Sidebar.tsx#L132): `user_cust and user_cust != "DEFAULT"` fails open on null/`"DEFAULT"` non-admins; `role == "Administrator"` breaks `SuperAdmin` parity. |
| **FND-03** | **P0** | **STILL PRESENT** | [`organizational_context_service.py:315-337, 395`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L314-L396), [`Ais32IntelligencePanel.tsx:371`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx#L371): `auto_approve=True` skips evidence/ambiguity checks; `approve_or_revoke_record` requires `has_ev` only for `AUTO_DISCOVERY`. |
| **FND-04** | **P0** | **STILL PRESENT** | [`universal_prompt_engine.py:1065-1079`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/universal_prompt_engine.py#L1065-L1079), [`intelligence_package_builder.py:49-64`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/intelligence_package_builder.py#L49-L64): raw `context_value`/`match_reason` interpolated unescaped into prompt; `detect_prompt_injection_signals` scans only `incident_meta` & `raw_events`. |
| **FND-09** | **P1 (Crit)** | **STILL PRESENT** | [`verdict_governance_engine.py:456-457, 503-505`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/verdict_governance_engine.py#L456-L505), [`modular_verdict_validator.py:605-612`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/modular_verdict_validator.py#L605-L612): unconditional `FALSE_POSITIVE` (`VERIFIED_LEGITIMATE_EXCEPTION`) before checking `ti_malicious`; blanket `BENIGN_CONTEXT_CONTRADICTION` TP block. |
| **FND-05** | **P1** | **STILL PRESENT** | [`Ais32IntelligencePanel.tsx:486-495`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx#L486-L495): `handlePrefillGapOnboarding` copies strictly `ents[0]`, discarding remaining entities and gap/incident links. |
| **FND-06** | **P1** | **STILL PRESENT** | [`organizational_context_service.py:389-396, 450, 1751-1785`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L1751-L1785), [`manual_action_center_service.py:796-817`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py#L796-L817), [`Ais32IntelligencePanel.tsx:2027-2064`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx#L2027-L2064): 1-char `has_ev`, per-item commit loop in `batch_decide_records`, unguarded `MA-ORG` resolution, and inline table bypassing confirmation modal. |
| **FND-07** | **P1** | **STILL PRESENT** | [`organizational_context_service.py:154-155, 768`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L154-L218): empty `metadata_json` returns `(True, None)`; `resolve_relevant_context` matches `ips` without directionality. |
| **FND-08** | **P1** | **STILL PRESENT** | [`organizational_context_service.py:385-413, 817-856`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L385-L425), [`Ais32IntelligencePanel.tsx:368`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx#L368): unconstrained state re-approvals, stale `VERIFIED` on `REVOKE`, `historical_applicability` ignored in `grants_auth`, midnight date truncation, no optimistic version lock. |
| **FND-10** | **P1** | **STILL PRESENT** | [`manual_action_center_service.py:301, 315`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py#L300-L318), [`organizational_context_service.py:1650-1677`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L1650-L1677): hardcoded 2-cohort filter, broad pending suppression, exact-string overlap check only. |
| **FND-11** | **P2** | **STILL PRESENT** | [`organizational_context_service.py:340, 433, 519`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L340-L535), [`manual_action_center_service.py:833`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/manual_action_center_service.py#L833), [`agent_investigate.py:740-744`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/agents/agent_investigate.py#L732-L748): unsigned `AuditLog` ORM inserts bypass `AuditService.log()`; trace omits matched org `(id, record_version)`. |
| **FND-12** | **P2** | **STILL PRESENT** | [`agent_investigate.py:604-630`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/agents/agent_investigate.py#L604-L630): extracts only `ips`, `hosts`, `users`, `ports`, dropping `domains`, `processes`, `activities`, `dst_ips`. |
| **FND-13** | **P2** | **STILL PRESENT** | [`organizational_context_service.py:246-265, 600-661`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L600-L661): overlapping `classify_epistemic_category` vs `classify_authorization_classification`; write-only `_REDIS_PREFIX`. |
| **FND-14** | **P2** | **STILL PRESENT** | `backend/tests/test_ais_*.py` & `frontend/tests/` unchanged since `ec729fa`; security/multi-entity/injection/batch-rollback blindspots remain open. |
| **FND-15** | **P3** | **STILL PRESENT** | [`organizational_context_service.py:330, 399`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L330-L405), [`Ais32IntelligencePanel.tsx:2027-2064`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/frontend/src/components/compact/Ais32IntelligencePanel.tsx#L2027-L2064): self-approval (`created_by == approved_by`) permitted; inline table UX bypasses modal. |
| **FND-16** | **P3** | **STILL PRESENT** | [`organizational_context_service.py:1399-1427`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/services/organizational_context_service.py#L1399-L1427), [`ais32_intelligence.py:1047-1056`](file:///c:/Users/amits/OneDrive/Documents/SOC-AI-Agent/backend/app/api/ais32_intelligence.py#L1047-L1056): `get_record_audit_history` has no tenant filter; `/org-context/{record_id}/audit-history` uses `require_admin`, blocking tenant `SOC_Manager` reviewers. |

---

## 4. Four Runtime-Unverified Observations (`UNVERIFIED` — Read-Only Scope)

| ID | Observation | Status | Phase 1 Entry Verification Plan |
|---|---|---|---|
| **OBS-01** | Exact PostgreSQL row breakdown behind UI counts (`100` approved, `11` gaps, `7` Demo-SOC gaps, `0` overlaps) | **UNVERIFIED** | Read-only SQL grouping `ais32_organizational_contexts` & `manual_action_items` on Server 1 before any migration. |
| **OBS-02** | Whether any active non-admin `users` rows in PostgreSQL have `customer IS NULL` / `""` / `"DEFAULT"` (`FND-02`) | **UNVERIFIED** | Read-only query on `users`; remediate/bind any matched active non-admin accounts before enabling strict `403`. |
| **OBS-03** | Live Redis `ais32*` key state & Celery worker behavior under concurrent batch decisions | **UNVERIFIED** | Read-only `redis-cli KEYS "ais32*"` / `TTL` check + staging concurrency parity test. |
| **OBS-04** | Quantitative DEV20 / Holdout100 verdict delta after fixing `FND-01`, `FND-07`, `FND-09` | **UNVERIFIED** | Controlled `MODE_C` replay on DEV20 & H100 (frozen `AIS_4_2_INDEPENDENT_HOLDOUT` untouched) after Phase 1 + AIS 4.2i. |

---

## 5. Phase 0 Blueprint Compatibility, Benchmark Provenance & Phase 1 Corrections

1. **Phase 0 Blueprint & Phase 1 Scope Compatibility:** All five deliverables under `docs/phase-0-consolidated-blueprint/` remain **100% compatible** with the verified source code at `HEAD` (`22777f3`). All target file paths, line numbers, symbol names, and Phase 1 deliverables (`FND-01`, `FND-02`, `FND-03`, `FND-04`, `FND-09` governor fix, `OBS-01..03`, read-only DB impact assessment) remain exact and valid.
2. **Minor Metadata Correction Required (Documentation Only):** Update future Phase 1/blueprint notes referencing `"c71186b deployed on Server 1"` to note that UPLA `upla-20261215-032844-5fe404` subsequently deployed `22777f3` onto Server 1 (`172.26.41.240`), with identical application code and Alembic head `026` to `c71186b`.
3. **Benchmark Provenance Preserved:**
   - `docs/ais_4_2h/SHA256SUMS.txt` (`6/6` SHA-256 digests verified matching locally, including `LIVE_BENCHMARK_COMPARISON.json`).
   - `AIS_4_1_DEV20` (`20`), `AIS_3_0_INDEPENDENT_HOLDOUT_100` (`100`, manifest `6943dc8c...`), frozen `AIS_4_2_INDEPENDENT_HOLDOUT` (`150` unseen, `0` exposures), and `AIS_3_3_PILOT_COHORT` (`40/40 GT0`, `0` exposures) remain preserved and untouched; zero new LLM benchmarks executed.

---

## 6. Read-Only Integrity Verification & Final Decision

- **Integrity Check:** `git diff --stat` is empty; no tracked source, test, migration, or config file was modified. Only `docs/phase-0a/SOURCE_BASELINE_RECONCILIATION.md` was created for Phase 0a.
- **Final Decision:** **`READY`** — Repository identity, commit ancestry, Server 1 SHA parity, benchmark provenance, and all `16` findings are reconciled and verified. **STOPPING HERE** — Phase 1 implementation remains unstarted pending explicit human authorization.
