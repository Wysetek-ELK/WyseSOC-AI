# 01 — Supervisor Access and Safety Verification (`AIS 3.6`)

- **Timestamp:** `2026-12-01T15:32:00+05:30`
- **Target FortiSIEM Supervisor:** `172.26.26.31`
- **Overall Access Execution Status:** **`BLOCKED`**

## Verified Access & Environment Checks

| Check | Outcome | Status | Verified Details |
|---|---|---|---|
| Network TCP Reachability (`172.26.26.31:22`) | Socket connect returned `rc=0` | **PASS** | Port 22 SSH daemon open on `172.26.26.31`. |
| SSH Host Identity (`172.26.26.31`) | Matched `C:\Users\amits\.ssh\known_hosts` lines 4–6 | **PASS** | `ED25519 SHA256:IOT2v6Eeu3XosEAyaFou4NE55EmDRhyIPZkLhc98oc8`, `ECDSA SHA256:6sMvqaIkeZLY/dVVRUYdhWdmXzr4rYbKE8bmXEqiM0Q`, `RSA SHA256:47DQySIx6LXzfM/t7gE2E7gJp58sLBZrdOZDHMXqayw`. |
| Local Key Generation (`~/.ssh/fortisiem_supervisor_ed25519`) | Keypair generated cleanly outside Git | **PASS** | Public key fingerprint `SHA256:ahJIQTUdUuFgXxyppZyOkb6jQCux3l54ip3Algyzyo0`. Remote `authorized_keys` intentionally NOT modified. |
| Agent Direct SSH Execution (`ssh sadmin@172.26.26.31`) | Denied by UPLA PreToolUse safety hook | **BLOCKED** | Hook message: `UPLA Gate 2 Enforcement: Direct remote SSH/SCP/rsync/plink operation is blocked in FULL_WORKFLOW mode.` |
| Interactive IDE Terminal Stage-1 Script (`C:\Users\amits\fortisiem-secure-exports\stage1_remote.sh`) | Staged locally; `stage1_discovery.txt` absent | **NOT_EXECUTED** | Strictly read-only bash + `BEGIN TRANSACTION READ ONLY; SET LOCAL statement_timeout='5000';` metadata query generated with 0 secrets; not yet executed in Owner IDE terminal. |
| FortiSIEM HTTPS API (`172.26.26.31:443`) | Strict TLS verification fails | **FAIL** | `SSLCertVerificationError: certificate verify failed: self-signed certificate` (`CN=localhost`, no SAN). Per policy, `verify=False` / `-k` was NOT used. |

## Strict Zero-Mutation & Zero-Credential Compliance

- Database writes on FortiSIEM: **`0`**
- Service restarts on FortiSIEM or Server 2: **`0`**
- Config/rule/user/permission modifications on FortiSIEM: **`0`**
- Passwords or private keys stored in repo, scripts, logs, or reports: **`0`**
