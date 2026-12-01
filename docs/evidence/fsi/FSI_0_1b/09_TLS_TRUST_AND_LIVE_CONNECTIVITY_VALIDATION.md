# 09 — TLS Trust and Live Connectivity Validation (`FSI 0.1b`)

- **Phase:** `FSI 0.1b` (Part B — Task B4)
- **Date:** 2026-11-30
- **Evidence Artifact:** `SANITIZED_LIVE_API_EVIDENCE/01_fortisiem_tls_certificate_probe.json`

---

## 1. Live TLS Certificate Inspection (`172.26.26.31:443`, Zero Credentials Sent)

| TLS Attribute | Observed Live Result |
|---|---|
| **TCP Connect (`172.26.26.31:443`)** | **`CONNECTED`** |
| **Verified TLS Handshake (`ssl.create_default_context()`)** | **`FAILED`** — `SSLCertVerificationError: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: self-signed certificate` |
| **Certificate Subject** | `CN=localhost, O=Fortinet, L=SunnyVale, S=CA, C=US` |
| **Certificate Issuer** | `CN=localhost, O=Fortinet, L=SunnyVale, S=CA, C=US` (**Self-signed factory default**) |
| **Subject Alternative Names (SAN)** | **Empty (`""`)** — neither `172.26.26.31` nor any Supervisor FQDN is present |
| **Validity Window** | `2026-11-17T16:55:56+05:30` to `2036-11-14T16:55:56+05:30` |
| **TLS Protocol & Cipher** | `TLSv1.3` / `AES-256` |
| **PEM SHA-256** | `1d21fb033cf7ee90b88e054333729a46be7beb0ecf8b5a7515f52b0e0ee2d603` |

### TLS Blocker Analysis
1. Because `172.26.26.31` presents a self-signed certificate with `CN=localhost` and **zero SAN entries**, verified TLS (`verify=True` with system/internal CA) fails **both** on untrusted issuer AND on IP/hostname mismatch (`HostnameMismatch`).
2. `curl -k` / `verify=False` / `--insecure` are prohibited in FSI 0.1b.
3. **Administrator Action Required:** Provision a certificate on the FortiSIEM Supervisor (`172.26.26.31`) signed by an internal enterprise CA (or trusted PKI) containing `SAN=IP:172.26.26.31` and the Supervisor FQDN (e.g., `DNS:siem.corp.internal`), and install the root/intermediate CA bundle on Server 1 (`/etc/ssl/certs` / `FORTISIEM_CA_BUNDLE_PATH`).

---

## 2. Audit of Existing UI `Test Connection` Button (`28 ms` Result)

Inspected `FortiSIEMService.test_siem_connection()` (`backend/app/services/fortisiem_service.py:2538-2620`):
- Calls `GET https://{host}/phoenix/rest/incident/incidentDetail?incidentId=0` with HTTP Basic Auth and `verify=verify_ssl` (`false` in current Server 1 UI).
- Returns `success: True` on HTTP `200` **or `404`**.
- **What the `28 ms` UI success proves:** TCP reachability + unverified TLS (`verify_ssl=False`) + Basic Auth acceptance on `/phoenix/rest/incident/incidentDetail`.
- **What it does NOT prove:** Trusted TLS/SAN verification, CMDB Schema API access, CMDB Report Query authorization, `/pub/incident` permissions, OAuth 2.0 readiness, or any rule retrieval capability.
