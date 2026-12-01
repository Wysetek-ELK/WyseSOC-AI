# 09 — Remaining Owner Actions (Exact Prerequisites to Unblock Extraction & Pilot)

1. **Run Staged Read-Only Schema Discovery in Authorized IDE Terminal (`K04` Prerequisite):**
   - **Location / Access:** Interactive PowerShell IDE terminal with `sadmin@172.26.26.31` (or dedicated read-only SSH/DB user; verified host `ED25519 SHA256:IOT2v6Eeu3XosEAyaFou4NE55EmDRhyIPZkLhc98oc8`).
   - **Operation:** Execute [stage1_remote.sh](file:///c:/Users/amits/fortisiem-secure-exports/stage1_remote.sh) -> saves output to `C:\Users\amits\fortisiem-secure-exports\stage1_discovery.txt`. (Optionally authorize adding `C:\Users\amits\.ssh\fortisiem_supervisor_ed25519.pub` to `sadmin`'s `authorized_keys` if key-based login is desired.)
2. **Extract 8 Groups Safely Outside Git (or via GUI CSV Export / Fortinet Support):**
   - Run Stage 2 bounded `BEGIN TRANSACTION READ ONLY` extraction derived from the discovered schema for the 8 `PH_SYS_*` groups across `Global`, `GDC_NOC`, `Demo-SOC` (plus GUI **Resources -> Networks -> Export** & **CMDB -> Devices** CSV cross-check). If `172.26.26.31:443` REST access is desired, replace self-signed `CN=localhost` cert with CA-signed `SAN=IP:172.26.26.31` cert.
3. **Remediate 3 Verdictum Evaluation Gaps & Import Verified Memberships (`K04`):**
   - Address CIDR/range matching (`deterministic_rule_engine.py:840-843`), nested `Group@` expansion, and tenant precedence (`incident.customer` lookup in `intelligence_package_builder.py:118-127`) prior to importing CIDR/tenant-overridden groups via `POST /api/rules/dependencies/{dep_id}/resolve`, then run `POST /api/rules/reparse`.
4. **Clear Remaining Protected Pilot Gates:** `K02` (3 missing custom rules + 5 XML conflicts), `K03` (historical rule validity attestation), `K05` (4 pilot rule contracts), `K06` (org context for `Demo-SOC` & `GDC_NOC`), `K07`–`K08` (40×2 blind GT-3 reviews), `K13` (thresholds approval), and `K20` (explicit pilot launch authorization).
