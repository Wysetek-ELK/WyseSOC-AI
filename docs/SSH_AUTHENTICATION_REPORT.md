# FortiSIEM SSH Authentication Report

- **Execution Date & Time:** `2026-12-03T22:35:12+05:30` (IST)
- **Server Hostname:** `onpremsupervisor.local`
- **Server IP Address:** `172.26.26.31`
- **SSH Port:** `22`
- **SSH Server Software:** `OpenSSH_9.9`
- **Authorized Username:** `antigravity_ro` (`uid=1006(antigravity_ro) gid=1006(antigravity_ro) groups=1006(antigravity_ro)`, unprivileged account with locked password)
- **SSH Key Algorithm:** `Ed25519` (`256`-bit)
- **Public Key Fingerprint:** `256 SHA256:xfKjN14tLPb6XMzJ1+89M7GivENZVlR6gYAPkOCTEMk Antigravity-FortiSIEM (ED25519)`
- **Local SSH Identity Path:** `C:\Users\amits\.ssh\fortisiem_antigravity_ed25519` (outside Git repository)
- **SSH Connection Alias:** `fortisiem-server` (configured in `C:\Users\amits\.ssh\config`)
- **Final Acceptance Verdict:** **`PASS`**

---

## 1. Local Environment Assessment

| Check | Result | Verified Details |
|---|---|---|
| Local Operating System | **PASS** | Windows (`SPIDER\amits`, Interactive Session `1`) |
| OpenSSH Client Availability | **PASS** | `OpenSSH_for_Windows_9.5p2, LibreSSL 3.8.2` (`ssh`, `ssh-keygen`, `ssh-keyscan`, `ssh-add`, `scp`) |
| Existing SSH Keys & Config | **PASS** | Existing `upla_server1_ed25519` (`172.26.41.240`) preserved untouched; no prior FortiSIEM key or `fortisiem-server` alias existed |
| Local SSH Agent | **PASS** | `ssh-agent` service `Running` (`Automatic`) |
| Network Connectivity | **PASS** | `172.26.26.31:22` TCP reachable |

---

## 2. Server Identity & Host Key Verification

Probed via `ssh-keyscan` and cross-checked against authorized project records (`docs/evidence/ais/AIS_3_6a_FINAL/14_FORTISIEM_FUTURE_IMPORT_RUNBOOK.md`) and explicit user confirmation:

| Algorithm | Verified Fingerprint |
|---|---|
| `ED25519` | `256 SHA256:IOT2v6Eeu3XosEAyaFou4NE55EmDRhyIPZkLhc98oc8` |
| `ECDSA` | `256 SHA256:6sMvqaIkeZLY/dVVRUYdhWdmXzr4rYbKE8bmXEqiM0Q` |
| `RSA` | `3072 SHA256:47DQySIx6LXzfM/t7gE2E7gJp58sLBZrdOZDHMXqayw` |

All verified host keys were appended idempotently to `C:\Users\amits\.ssh\known_hosts` with existing entries (`172.26.41.240`) preserved. `StrictHostKeyChecking yes` remains enforced.

---

## 3. Authentication Validation Results

All mandatory validation tests were executed with public-key authentication forced (`-o BatchMode=yes -o PubkeyAuthentication=yes -o PasswordAuthentication=no -o KbdInteractiveAuthentication=no -o PreferredAuthentications=publickey`) and repeated **3 consecutive times**, plus a plain alias check (`ssh -n fortisiem-server`):

| Test | Expected Result | Actual Result | Status |
|---|---|---|---|
| Network connectivity | Successful | `Test-NetConnection 172.26.26.31 -Port 22` -> `True` | **PASS** |
| SSH server connectivity | Successful | Connected to `172.26.26.31:22` (`OpenSSH_9.9`) | **PASS** |
| Server identity verification | Successful | `ED25519 SHA256:IOT2v6Eeu3XosEAyaFou4NE55EmDRhyIPZkLhc98oc8` verified | **PASS** |
| Public key installation | Successful | Appended idempotently (`AUTH_KEYS_BEFORE=0`, `AUTH_KEYS_AFTER=1`, `INSTALL_STATE=ADDED`) | **PASS** |
| SSH key-based login | Successful | 3/3 runs exited `0` using `PreferredAuthentications=publickey` | **PASS** |
| Login without server password | Successful | `PasswordAuthentication=no` & `KbdInteractiveAuthentication=no` succeeded 3/3 times | **PASS** |
| Non-interactive SSH connection | Successful | `BatchMode=yes` succeeded 3/3 times | **PASS** |
| Correct authenticated username | Verified | `whoami` -> `antigravity_ro`; `id` -> `uid=1006(antigravity_ro) gid=1006(antigravity_ro) groups=1006(antigravity_ro)` | **PASS** |
| Correct server hostname | Verified | `hostname` -> `onpremsupervisor.local` | **PASS** |
| Existing authorized keys | Preserved | No existing keys modified or overwritten; other users' SSH configs untouched | **PASS** |
| Private key protection | Verified | Passphrase-encrypted on disk (`ssh-keygen -y -P ""` failed exit `255`: `incorrect passphrase`); Windows ACL restricted to `SYSTEM`, `Administrators`, `SPIDER\amits:(R)`; loaded in `ssh-agent` | **PASS** |
| SSH connection alias | Working | `ssh -n fortisiem-server ...` exited `0`; `sudo -n true` denied as expected | **PASS** |

### Observed Validation Output Summary (3x Public-Key-Only Runs)
- **Run 1 (`22:35:10`):** `onpremsupervisor.local` | `antigravity_ro` | `uid=1006(antigravity_ro)` | `exit=0`
- **Run 2 (`22:35:11`):** `onpremsupervisor.local` | `antigravity_ro` | `uid=1006(antigravity_ro)` | `exit=0`
- **Run 3 (`22:35:12`):** `onpremsupervisor.local` | `antigravity_ro` | `uid=1006(antigravity_ro)` | `exit=0`

---

## 4. Local & Server-Side Changes Performed

### Local Changes (`SPIDER\amits`)
1. Generated dedicated Ed25519 key pair at `C:\Users\amits\.ssh\fortisiem_antigravity_ed25519` and `C:\Users\amits\.ssh\fortisiem_antigravity_ed25519.pub` (outside Git repository), protected by a randomly generated passphrase and restricted via `icacls` (`/inheritance:r`, `NT AUTHORITY\SYSTEM:(F)`, `BUILTIN\Administrators:(F)`, `SPIDER\amits:(R)`).
2. Added `fortisiem_antigravity_ed25519` to Windows `ssh-agent` (`256 SHA256:xfKjN14tLPb6XMzJ1+89M7GivENZVlR6gYAPkOCTEMk Antigravity-FortiSIEM`).
3. Added verified host keys for `172.26.26.31` to `C:\Users\amits\.ssh\known_hosts`.
4. Created `C:\Users\amits\.ssh\config` entry for alias `fortisiem-server` (`HostName 172.26.26.31`, `Port 22`, `User antigravity_ro`, `IdentityFile C:\Users\amits\.ssh\fortisiem_antigravity_ed25519`, `IdentitiesOnly yes`, `StrictHostKeyChecking yes`, `ConnectTimeout 10`).

### Server-Side Changes (`172.26.26.31` / `onpremsupervisor.local`)
1. **User-Authorized Exception (Least-Privilege Account):** Because `sadmin` login returned `Permission denied` while `root` login succeeded, the user explicitly authorized creating one unprivileged account (`antigravity_ro`, `uid=1006`, no `wheel`/`sudo` group membership, password locked via `passwd -l`).
2. Created `/home/antigravity_ro/.ssh` (`chmod 700`, `antigravity_ro:antigravity_ro`) and `/home/antigravity_ro/.ssh/authorized_keys` (`chmod 600`, `antigravity_ro:antigravity_ro`) containing only the `Antigravity-FortiSIEM` Ed25519 public key.
3. No changes were made to `/etc/ssh/sshd_config`, `sudoers`, firewall, SELinux, FortiSIEM configurations, services, packages, or databases.

---

## 5. Security Compliance Status & Notes

| Requirement | Status | Notes |
|---|---|---|
| No FortiSIEM config/service/DB/package changes | **PASS** | Zero application, service, firewall, SELinux, package, or DB modifications |
| No `sshd_config` or existing user changes | **PASS** | `sshd_config` unmodified (`SSHD_USER_FILTERS=NONE`); other users' SSH files untouched |
| Private key never copied to server | **PASS** | Only `.pub` key appended to `/home/antigravity_ro/.ssh/authorized_keys` |
| Passwords/passphrases excluded from files, logs & reports | **PASS** | Temporary credentials handled in memory via user-ACL named pipe and discarded |
| No passwords saved in `.env` | **PASS** | Rejected `.env` password storage per policy; `ssh-agent` + key auth eliminates server password storage |
| UPLA governance preserved | **PASS** | Temporary session pause authorized by user for initial SSH setup and resumed afterward |

### Advisory Note
- During initial troubleshooting of the failed `sadmin` login, a `sadmin` password was entered into the chat prompt by the user. Although `sadmin` authentication was rejected by `172.26.26.31` and that password was never stored in any file or report, rotating that password wherever it is used is recommended as standard security hygiene.

---

## 6. Outstanding Issues

- `sadmin@172.26.26.31` remains unable to authenticate via SSH password (`Permission denied`); resolved for Antigravity read-only access via the user-authorized `antigravity_ro` account.
- FortiSIEM dependency discovery, API integration, and database inspection were explicitly excluded from this task's scope (`"Stop after successful SSH authentication validation"`).

---

## 7. SSH Public Key Revocation Procedure

To immediately revoke this specific Antigravity SSH identity:

1. **Server-side revocation (on `172.26.26.31` as `root`):**
   ```bash
   # Remove the Antigravity-FortiSIEM key from authorized_keys
   sed -i '/Antigravity-FortiSIEM/d' /home/antigravity_ro/.ssh/authorized_keys
   # Optional: lock or remove the dedicated read-only user if no longer needed
   usermod -L antigravity_ro
   ```
2. **Local cleanup (on Windows workstation):**
   ```powershell
   ssh-add -d "$env:USERPROFILE\.ssh\fortisiem_antigravity_ed25519"
   Remove-Item "$env:USERPROFILE\.ssh\fortisiem_antigravity_ed25519", "$env:USERPROFILE\.ssh\fortisiem_antigravity_ed25519.pub" -Force
   ```
   *(And remove the `Host fortisiem-server` block from `C:\Users\amits\.ssh\config`.)*

---

## 8. Final Acceptance Verdict

**VERDICT: `PASS`** — Dedicated passphrase-protected Ed25519 key-based authentication via alias `fortisiem-server` (`antigravity_ro@172.26.26.31:22`) is established, non-interactive public-key-only validation passed 3/3 times, least-privilege restrictions are verified, and zero credentials or private keys were persisted insecurely.
