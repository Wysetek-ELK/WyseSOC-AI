# Phase 1 — Authoritative FortiSIEM XML Source Manifest

- **Source Directory:** `C:\Users\amits\Downloads`
- **XML Files Discovered:** `21` (`Rule.xml`, `Rule (1).xml`..`Rule (20).xml`; `reports.xml` inspected and excluded as non-rule `<cmdbReports>`)
- **Total Correlation Elements:** `3920`
- **Unique `eventType`s:** `3864`
- **Full Manifest:** [XML_SOURCE_MANIFEST.json](XML_SOURCE_MANIFEST.json)
- **Security:** Validated every file via `defusedxml.ElementTree` (`forbid_dtd=True`, `forbid_entities=True`, `forbid_external=True`); XXE and entity expansion blocked.
