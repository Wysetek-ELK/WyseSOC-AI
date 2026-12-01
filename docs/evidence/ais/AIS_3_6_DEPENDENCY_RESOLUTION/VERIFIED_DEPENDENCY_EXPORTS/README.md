# Verified Dependency Exports (`0 / 8` Retrieved)

This directory is intentionally staged to hold **only** verified, checksummed FortiSIEM group exports retrieved from authoritative sources (`phoenixdb` read-only export, FortiSIEM GUI CSV/XML export, or strict-TLS FNDN CMDB/REST response).

- **Verified Exports Present:** `0 / 8`
- **Fabricated / Heuristic Memberships Added:** `0` (strictly prohibited)
- Once the Owner supplies or authorizes extraction of the 8 groups per `REMAINING_OWNER_ACTIONS.md`, stage the immutable export files here with SHA-256 provenance before invoking `POST /api/rules/dependencies/{dep_id}/resolve`.
