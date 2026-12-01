"""
AIS 4.0 Enterprise Security Service:
- JWT `jti` revocation (Redis cache + DB persistence)
- Per-user session invalidation (`token_invalid_before`)
- Login brute-force lockout & sliding rate limiting
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional, Set, Tuple
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.revoked_token import RevokedToken
from app.models.user import User
from app.utils.datetime_utils import utc_now

logger = logging.getLogger("ai_verdict.auth_security")

_REDIS_REVOKED_PREFIX = "ais40:auth:revoked:"
_REDIS_USER_INVALID_PREFIX = "ais40:auth:user_invalid_before:"
_REDIS_LOGIN_FAIL_PREFIX = "ais40:auth:login_fail:"

# In-memory fallback for single-process tests / dev when Redis is disabled or offline
_MEM_LOGIN_FAILS: Dict[str, Tuple[int, float]] = {}
_REVOCATION_LOCKS: Dict[str, asyncio.Lock] = {}


def _get_redis_client():
    redis_url = getattr(settings, "REDIS_URL", "")
    if not redis_url or not getattr(settings, "USE_ASYNC_CELERY", False):
        return None
    try:
        import redis  # type: ignore

        return redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=0.5, socket_timeout=0.5)
    except Exception:
        return None


def _to_utc_naive(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


class TokenRevocationService:
    """Manages JWT revocation, user session invalidation, and brute-force login tracking."""

    @classmethod
    async def revoke_token(
        cls,
        db: AsyncSession,
        *,
        jti: Optional[str],
        user_id: Optional[str],
        expires_at: Optional[datetime],
        token_type: str = "access",
        reason: str = "LOGOUT",
    ) -> bool:
        """
        Atomically revokes a token `jti`. Returns True if newly revoked by this call,
        or False if the token `jti` was already revoked (e.g. concurrent refresh replay).
        """
        if not jti:
            return True

        exp_naive = _to_utc_naive(expires_at) if expires_at else (utc_now() + timedelta(minutes=settings.REFRESH_TOKEN_EXPIRE_MINUTES))
        ttl_seconds = max(60, int((exp_naive - utc_now()).total_seconds()))

        lock = _REVOCATION_LOCKS.setdefault(jti, asyncio.Lock())
        async with lock:
            r = _get_redis_client()
            if r is not None:
                try:
                    acquired = r.set(f"{_REDIS_REVOKED_PREFIX}{jti}", reason, ex=ttl_seconds, nx=True)
                    if not acquired:
                        return False
                except Exception:
                    pass

            existing = (await db.execute(select(RevokedToken).where(RevokedToken.jti == jti))).scalar_one_or_none()
            if existing:
                return False

            try:
                async with db.begin_nested():
                    db.add(
                        RevokedToken(
                            jti=jti,
                            user_id=user_id,
                            token_type=token_type,
                            reason=reason[:64],
                            expires_at=exp_naive,
                        )
                    )
                    await db.flush()
                return True
            except IntegrityError:
                return False

    @classmethod
    async def invalidate_user_sessions(
        cls,
        db: AsyncSession,
        user: User,
        *,
        at_time: Optional[datetime] = None,
    ) -> datetime:
        cutoff = _to_utc_naive(at_time) if at_time else utc_now()
        user.token_invalid_before = cutoff
        r = _get_redis_client()
        if r is not None:
            try:
                ttl = max(3600, int(settings.REFRESH_TOKEN_EXPIRE_MINUTES * 60))
                r.setex(f"{_REDIS_USER_INVALID_PREFIX}{user.id}", ttl, str(cutoff.replace(tzinfo=timezone.utc).timestamp()))
            except Exception:
                pass
        await db.flush()
        return cutoff

    @classmethod
    async def is_token_revoked(
        cls,
        db: AsyncSession,
        *,
        jti: Optional[str],
        user: User,
        iat: Optional[float],
    ) -> bool:
        if not user.is_active:
            return True

        invalid_before = getattr(user, "token_invalid_before", None)
        if invalid_before is not None:
            cutoff_ts = invalid_before.replace(tzinfo=timezone.utc).timestamp()
            if iat is not None and float(iat) < cutoff_ts:
                return True

        if not jti:
            return False

        r = _get_redis_client()
        if r is not None:
            try:
                if r.get(f"{_REDIS_REVOKED_PREFIX}{jti}") is not None:
                    return True
            except Exception:
                pass

        found = (
            await db.execute(select(RevokedToken.id).where(RevokedToken.jti == jti))
        ).scalar_one_or_none()
        return found is not None

    @classmethod
    async def purge_expired(cls, db: AsyncSession) -> int:
        res = await db.execute(delete(RevokedToken).where(RevokedToken.expires_at < utc_now()))
        await db.commit()
        return int(res.rowcount or 0)

    @staticmethod
    def _login_key(username: str, ip_address: Optional[str]) -> str:
        return f"{username.strip().lower()}|{ip_address or 'unknown'}"

    @classmethod
    def check_login_lockout(cls, username: str, ip_address: Optional[str]) -> Tuple[bool, int]:
        """Returns (is_locked, retry_after_seconds)."""
        max_attempts = max(1, int(getattr(settings, "AUTH_LOCKOUT_MAX_ATTEMPTS", 5)))
        window_sec = max(30, int(getattr(settings, "AUTH_LOCKOUT_WINDOW_SECONDS", 300)))
        key = cls._login_key(username, ip_address)

        r = _get_redis_client()
        if r is not None:
            try:
                rk = f"{_REDIS_LOGIN_FAIL_PREFIX}{key}"
                cnt_raw = r.get(rk)
                if cnt_raw and int(cnt_raw) >= max_attempts:
                    ttl = int(r.ttl(rk) or window_sec)
                    return True, max(1, ttl)
                return False, 0
            except Exception:
                pass

        now = time.monotonic()
        rec = _MEM_LOGIN_FAILS.get(key)
        if not rec:
            return False, 0
        count, first_ts = rec
        if (now - first_ts) > window_sec:
            _MEM_LOGIN_FAILS.pop(key, None)
            return False, 0
        if count >= max_attempts:
            return True, max(1, int(window_sec - (now - first_ts)))
        return False, 0

    @classmethod
    def record_failed_login(cls, username: str, ip_address: Optional[str]) -> int:
        window_sec = max(30, int(getattr(settings, "AUTH_LOCKOUT_WINDOW_SECONDS", 300)))
        key = cls._login_key(username, ip_address)

        r = _get_redis_client()
        if r is not None:
            try:
                rk = f"{_REDIS_LOGIN_FAIL_PREFIX}{key}"
                val = int(r.incr(rk))
                if val == 1:
                    r.expire(rk, window_sec)
                return val
            except Exception:
                pass

        now = time.monotonic()
        rec = _MEM_LOGIN_FAILS.get(key)
        if not rec or (now - rec[1]) > window_sec:
            _MEM_LOGIN_FAILS[key] = (1, now)
            return 1
        new_count = rec[0] + 1
        _MEM_LOGIN_FAILS[key] = (new_count, rec[1])
        return new_count

    @classmethod
    def clear_failed_login(cls, username: str, ip_address: Optional[str]) -> None:
        key = cls._login_key(username, ip_address)
        _MEM_LOGIN_FAILS.pop(key, None)
        r = _get_redis_client()
        if r is not None:
            try:
                r.delete(f"{_REDIS_LOGIN_FAIL_PREFIX}{key}")
            except Exception:
                pass
