import json
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

from app.database import get_db
from app.models.user import User
from app.api.deps import get_current_user, require_admin
from app.services.system_monitor_service import SystemMonitorService

router = APIRouter(prefix="/system/servers", tags=["System Server Telemetry"])
_REPO_ROOT = Path(__file__).resolve().parents[3]


@router.get("/live")
async def get_live_server_metrics(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Fetch live real-time utilization metrics for Server 1 and Server 2."""
    service = SystemMonitorService(db)
    return await service.get_live_metrics()


@router.get("/history")
async def get_historical_server_metrics(
    window: str = Query("24h", description="Time window: 1h, 6h, 24h, 7d"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Fetch historical utilization time-series for Server 1 and Server 2."""
    if window not in ("1h", "6h", "24h", "7d"):
        window = "24h"
    service = SystemMonitorService(db)
    return await service.get_historical_metrics(window=window)


@router.get("/architecture-docs")
async def get_canonical_architecture_docs(
    current_user: User = Depends(require_admin),
):
    """Administrator-only read-only endpoint surfacing canonical architecture & Kanban doc-9/doc-10 metadata."""
    arch_dir = _REPO_ROOT / "docs" / "architecture"
    manifest_path = arch_dir / "ARCHITECTURE_MANIFEST.json"
    intel_doc = arch_dir / "CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md"
    prod_doc = arch_dir / "VERDICTUM_AI_ENTERPRISE_PRODUCTION_ARCHITECTURE.md"
    if not manifest_path.exists() or not intel_doc.exists():
        raise HTTPException(status_code=404, detail="Canonical architecture documentation not found.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    return {
        "manifest": manifest,
        "kanban_documents": [
            {
                "id": "doc-9",
                "title": "Current Verdictum AI Intelligence Architecture",
                "path": "docs/architecture/CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md",
                "sha256": manifest.get("document_sha256"),
                "preview": "\n".join(intel_doc.read_text(encoding="utf-8").splitlines()[:25]),
            },
            {
                "id": "doc-10",
                "title": "Verdictum AI Enterprise Production Architecture",
                "path": "docs/architecture/VERDICTUM_AI_ENTERPRISE_PRODUCTION_ARCHITECTURE.md",
                "preview": "\n".join(prod_doc.read_text(encoding="utf-8").splitlines()[:25]) if prod_doc.exists() else "",
            },
        ],
    }

