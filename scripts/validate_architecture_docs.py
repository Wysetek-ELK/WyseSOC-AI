#!/usr/bin/env python3
"""
Lightweight release/CI consistency validator for Verdictum AI canonical architecture documentation.
Verifies:
1. Canonical architecture document exists with all 18 required sections and Mermaid diagrams.
2. ARCHITECTURE_MANIFEST.json exists and its content_sha256 matches the canonical document.
3. AGENTS.md contains the permanent architecture maintenance standard.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ARCH_DIR = REPO_ROOT / "docs" / "architecture"
CANONICAL_DOC = ARCH_DIR / "CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md"
MANIFEST_PATH = ARCH_DIR / "ARCHITECTURE_MANIFEST.json"
AGENTS_MD = REPO_ROOT / "AGENTS.md"

REQUIRED_SECTIONS = [
    "## 1. Executive Architecture Overview",
    "## 2. Current Intelligence Architecture",
    "## 3. Incident Processing Lifecycle",
    "## 4. Deterministic Evidence Architecture",
    "## 5. Correlation Execution Architecture",
    "## 6. LLM Intelligence Architecture",
    "## 7. Independent Governance Architecture",
    "## 8. Database Architecture",
    "## 9. Caching and Asynchronous Processing Architecture",
    "## 10. Security Architecture",
    "## 11. Server Architecture",
    "## 12. Frontend Architecture",
    "## 13. Evaluation Architecture",
    "## 14. Deployment Architecture",
    "## 15. Architecture Limitations",
    "## 16. Future Architecture Roadmap",
    "## 17. Architecture Revision History",
    "## 18. Architecture Acceptance Status",
]


def main() -> int:
    if not CANONICAL_DOC.exists():
        print(f"ERROR: Missing canonical architecture document: {CANONICAL_DOC}", file=sys.stderr)
        return 1

    text = CANONICAL_DOC.read_text(encoding="utf-8")
    missing = [s for s in REQUIRED_SECTIONS if s not in text]
    if missing:
        print(f"ERROR: Missing required sections in {CANONICAL_DOC.name}: {missing}", file=sys.stderr)
        return 1

    if text.count("```mermaid") < 3:
        print("ERROR: Canonical architecture document must include Intelligence, ER, and Infrastructure Mermaid diagrams.", file=sys.stderr)
        return 1

    actual_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if not MANIFEST_PATH.exists():
        print(f"ERROR: Missing architecture manifest: {MANIFEST_PATH}", file=sys.stderr)
        return 1

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if manifest.get("document_sha256") != actual_sha:
        print(
            f"ERROR: ARCHITECTURE_MANIFEST.json hash mismatch: expected {actual_sha}, got {manifest.get('document_sha256')}",
            file=sys.stderr,
        )
        return 1

    agents_text = AGENTS_MD.read_text(encoding="utf-8")
    if "Current Verdictum AI Intelligence Architecture" not in agents_text:
        print("ERROR: AGENTS.md missing mandatory permanent architecture maintenance standard.", file=sys.stderr)
        return 1

    print(f"OK: Canonical architecture documentation verified (sha256={actual_sha[:16]}...).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
