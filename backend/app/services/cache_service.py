"""
AIS 4.0 Unified Namespaced Redis Cache Service.

Provides tenant-isolated read-through JSON caching and deterministic prefix invalidation
while failing open gracefully when Redis is disabled (SQLite / local dev / pytest).
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, Optional

from app.config import settings

logger = logging.getLogger("ai_verdict.cache")


class CacheService:
    """Tenant-isolated Redis JSON cache with explicit TTL policies."""

    NS_DASHBOARD = "ais40:cache:dashboard"
    NS_RULES_STATS = "ais40:cache:rules_stats"
    NS_AIS32_OVERVIEW = "ais40:cache:ais32_overview"

    TTL_DASHBOARD_SECONDS = 30
    TTL_RULES_STATS_SECONDS = 60
    TTL_AIS32_OVERVIEW_SECONDS = 60

    @staticmethod
    def _client():
        redis_url = getattr(settings, "REDIS_URL", "")
        if not redis_url or not getattr(settings, "USE_ASYNC_CELERY", False):
            return None
        try:
            import redis  # type: ignore

            return redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=0.4, socket_timeout=0.4)
        except Exception:
            return None

    @classmethod
    def build_key(cls, namespace: str, *parts: Optional[str]) -> str:
        norm = [str(p or "GLOBAL").strip().replace(" ", "_") for p in parts]
        return f"{namespace}:{':'.join(norm)}"

    @classmethod
    def get_json(cls, key: str) -> Optional[Dict[str, Any]]:
        r = cls._client()
        if r is None:
            return None
        try:
            raw = r.get(key)
            if not raw:
                return None
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except Exception as exc:
            logger.debug("Redis get_json bypassed for %s: %s", key, exc)
            return None

    @classmethod
    def set_json(cls, key: str, value: Dict[str, Any], ttl_seconds: int) -> bool:
        r = cls._client()
        if r is None:
            return False
        try:
            r.setex(key, max(5, int(ttl_seconds)), json.dumps(value, default=str))
            return True
        except Exception as exc:
            logger.debug("Redis set_json bypassed for %s: %s", key, exc)
            return False

    @classmethod
    def invalidate_prefix(cls, prefix: str) -> int:
        r = cls._client()
        if r is None:
            return 0
        removed = 0
        try:
            keys = list(r.scan_iter(match=f"{prefix}*", count=200))
            if keys:
                removed = int(r.delete(*keys) or 0)
        except Exception as exc:
            logger.debug("Redis invalidate_prefix bypassed for %s: %s", prefix, exc)
        return removed

    @classmethod
    def invalidate_rule_intelligence_caches(cls) -> None:
        cls.invalidate_prefix(cls.NS_RULES_STATS)
        cls.invalidate_prefix(cls.NS_AIS32_OVERVIEW)

    @classmethod
    def invalidate_tenant_caches(cls, customer: Optional[str]) -> Dict[str, Any]:
        """
        Invalidates ONLY the specified tenant's Redis JSON cache keys and bumps
        ONLY that tenant's OrganizationalContextService cache version.
        Other tenants' cached entries remain intact.
        """
        from app.services.organizational_context_service import OrganizationalContextService

        raw_customer = str(customer or "GLOBAL").strip() or "GLOBAL"
        norm_cust = raw_customer.replace(" ", "_")
        removed = 0
        for ns in (cls.NS_DASHBOARD, cls.NS_RULES_STATS, cls.NS_AIS32_OVERVIEW):
            removed += cls.invalidate_prefix(f"{ns}:{norm_cust}")
        org_ver = OrganizationalContextService.invalidate_tenant_cache(raw_customer)
        return {
            "tenant": raw_customer,
            "redis_keys_invalidated": removed,
            "org_context_cache_version": org_ver,
            "other_tenants_preserved": True,
        }

    @classmethod
    def invalidate_incident_caches(cls) -> None:
        cls.invalidate_prefix(cls.NS_DASHBOARD)
        cls.invalidate_prefix(cls.NS_RULES_STATS)
        cls.invalidate_prefix(cls.NS_AIS32_OVERVIEW)
