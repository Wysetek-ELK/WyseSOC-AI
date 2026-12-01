"""
AIS 3.2a — Deterministic Package & Correlation Result Cache.

Cache keys strictly bind:
- incident_id
- evidence_hash
- rule_definition_hash
- normalization_version
- evaluator_version
- context_version
- governance_policy_version

Prevents stale cached facts from ever applying to changed evidence, rule definitions,
or organizational context.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, Optional

from app.config import settings
from app.schemas.intelligence_package import VerifiedIntelligencePackage, canonical_sha256

logger = logging.getLogger("ai_verdict.deterministic_cache")


class DeterministicCacheService:
    """Version-bound Redis cache for deterministic VerifiedIntelligencePackage objects."""

    _PREFIX = "ais32a:intel_pkg"
    DEFAULT_TTL_SECONDS = 900

    @classmethod
    def build_cache_key(
        cls,
        *,
        incident_id: str,
        evidence_hash: str,
        rule_definition_hash: str,
        normalization_version: str,
        evaluator_version: str,
        context_version: str,
        governance_policy_version: str,
        contract_hash: str = "",
        completeness_hash: str = "",
        package_schema_version: str = "3.2a.1",
        prompt_policy_hash: str = "",
        model_config_hash: str = "",
        tenant_scope: str = "GLOBAL",
        dependency_snapshot_hash: str = "",
    ) -> str:
        components = {
            "incident_id": str(incident_id),
            "evidence_hash": str(evidence_hash),
            "rule_definition_hash": str(rule_definition_hash),
            "normalization_version": str(normalization_version),
            "evaluator_version": str(evaluator_version),
            "context_version": str(context_version),
            "governance_policy_version": str(governance_policy_version),
            "contract_hash": str(contract_hash),
            "completeness_hash": str(completeness_hash),
            "package_schema_version": str(package_schema_version),
            "prompt_policy_hash": str(prompt_policy_hash),
            "model_config_hash": str(model_config_hash),
            "tenant_scope": str(tenant_scope),
            "dependency_snapshot_hash": str(dependency_snapshot_hash),
        }
        digest = canonical_sha256(components)
        return f"{cls._PREFIX}:{incident_id}:{digest}"

    @classmethod
    def _get_client(cls):
        try:
            import redis  # type: ignore
            return redis.from_url(settings.REDIS_URL, decode_responses=True, socket_connect_timeout=0.5)
        except Exception:
            return None

    @classmethod
    def get_package(cls, cache_key: str) -> Optional[VerifiedIntelligencePackage]:
        client = cls._get_client()
        if not client:
            return None
        try:
            raw = client.get(cache_key)
            if not raw:
                return None
            return VerifiedIntelligencePackage.model_validate_json(raw)
        except Exception as exc:
            logger.debug("Deterministic cache read miss/error for %s: %s", cache_key, exc)
            return None

    @classmethod
    def set_package(
        cls,
        cache_key: str,
        package: VerifiedIntelligencePackage,
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
    ) -> bool:
        client = cls._get_client()
        if not client:
            return False
        try:
            client.set(cache_key, package.model_dump_json(), ex=ttl_seconds)
            return True
        except Exception as exc:
            logger.debug("Deterministic cache write skipped for %s: %s", cache_key, exc)
            return False

    @classmethod
    def invalidate_incident(cls, incident_id: str) -> int:
        client = cls._get_client()
        if not client:
            return 0
        try:
            keys = list(client.scan_iter(match=f"{cls._PREFIX}:{incident_id}:*"))
            if keys:
                return int(client.delete(*keys) or 0)
        except Exception:
            pass
        return 0
