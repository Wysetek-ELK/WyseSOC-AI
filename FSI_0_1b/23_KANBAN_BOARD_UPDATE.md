# 23 — Kanban Board Update (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part F — Task F1)
- **Date:** 2026-11-30
- **Kanban Board URL:** `http://127.0.0.1:6420` (`HTTP 200 OK`)

---

## 1. Kanban Cards Tracked

- **Existing FSI 0.1 Card:** `VAI-34` (*FSI 0.1 — FortiSIEM CMDB Schema Discovery, Native API Validation & Automated Rule Retrieval Feasibility*, Status: `Blocked`).
- **New Follow-Up Card Created:** **`VAI-35`** — *FSI 0.1b — Remote Live CMDB Discovery, Existing Rule Fetcher Validation & Native Rule Retrieval Feasibility*
  - **Status:** `Blocked` (does NOT mark automatic rule sync as implemented)
  - **Dependencies:** `VAI-34`, `VAI-8`
  - **Checked ACs:** `#1` (Part A audit complete), `#2` (Server 1 parity `1080e2d3` in `/opt/wysesoc-ai`, TLS `172.26.26.31` inspected), `#4` (Reuse plan, security closeout, `doc-9` sync, `FSI_0_1b_FINAL.zip`)
  - **Open AC:** `#3` (Live CMDB Schema/Query & existing fetcher validation — blocked on self-signed `CN=localhost` no-SAN cert on `172.26.26.31`, S1 remote shell UPLA hook / `401` Admin API auth, and FNDN `2627-fortisiem` login)
  - **References:** `FSI_0_1b/FINAL_EVIDENCE.json`, `FSI_0_1b/27_FINAL_FEASIBILITY_AND_NEXT_PHASE.md`, `docs/architecture/CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md`
- **Canonical Architecture Doc (`doc-9`):** Updated via `PUT http://127.0.0.1:6420/api/docs/doc-9` (`200 OK`, `updatedDate: 2026-11-30T14:06:09Z`).
