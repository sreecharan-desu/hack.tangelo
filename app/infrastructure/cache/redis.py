"""Async Redis client with graceful degradation for cache operations.

Permission and OTP cache helpers degrade to a no-op when Redis is unavailable.
When REDIS_URL is set, login lockout fails closed: callers must treat a missing
Redis connection as a denied login. Without REDIS_URL, attempt limits are counted
in the database instead (see app/application/auth/throttle.py).
"""

from __future__ import annotations

import json

import structlog
from redis.asyncio import Redis, from_url

from app.core.config import get_settings

logger = structlog.stdlib.get_logger(__name__)

_client: Redis | None = None


def redis_configured() -> bool:
    """Return True when a Redis URL is present in settings."""
    return get_settings().redis_configured


async def get_redis() -> Redis | None:
    """Return a shared async Redis client, or *None* if Redis is unset or unreachable."""
    global _client
    if _client is not None:
        return _client
    try:
        settings = get_settings()
        if not settings.redis_configured:
            return None
        _client = from_url(
            settings.REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=2,
        )
        await _client.ping()
        return _client
    except Exception:
        await logger.awarning("redis_unavailable", url="<redacted>")
        _client = None
        return None


async def close_redis() -> None:
    global _client
    if _client is not None:
        close = getattr(_client, "aclose", None) or _client.close
        await close()
        _client = None


# ── Permission cache ─────────────────────────────────────────────────

_PERM_TTL = 300  # 5 minutes


async def cache_user_permissions(user_id: str, permissions: set[str]) -> None:
    r = await get_redis()
    if r is None:
        return
    key = f"user:{user_id}:permissions"
    await r.set(key, json.dumps(sorted(permissions)), ex=_PERM_TTL)


async def get_cached_permissions(user_id: str) -> set[str] | None:
    r = await get_redis()
    if r is None:
        return None
    key = f"user:{user_id}:permissions"
    raw = await r.get(key)
    if raw is None:
        return None
    return set(json.loads(raw))


async def invalidate_user_permissions(user_id: str) -> None:
    r = await get_redis()
    if r is None:
        return
    await r.delete(f"user:{user_id}:permissions")


# ── Login lockout ────────────────────────────────────────────────────

_MAX_LOGIN_ATTEMPTS = 5
_LOCKOUT_WINDOW = 900  # 15 minutes


class LockoutStoreUnavailableError(Exception):
    """Raised when login lockout cannot consult a configured Redis instance."""


async def _lockout_redis() -> Redis | None:
    if not redis_configured():
        return None
    r = await get_redis()
    if r is None:
        raise LockoutStoreUnavailableError("Redis is unavailable for login lockout.")
    return r


async def check_login_lockout(email: str, ip: str) -> bool:
    """Return True if the email+ip combo is locked out.

    When Redis is not configured this returns False. When Redis is configured
    but unreachable, raise ``LockoutStoreUnavailableError`` so login can fail
    closed instead of skipping the lockout check.
    """
    r = await _lockout_redis()
    if r is None:
        return False
    key = f"login_lockout:{email}:{ip}"
    try:
        attempts = await r.get(key)
    except Exception as exc:
        raise LockoutStoreUnavailableError("Redis is unavailable for login lockout.") from exc
    return attempts is not None and int(attempts) >= _MAX_LOGIN_ATTEMPTS


async def record_failed_login(email: str, ip: str) -> None:
    r = await _lockout_redis()
    if r is None:
        return
    key = f"login_lockout:{email}:{ip}"
    try:
        pipe = r.pipeline()
        pipe.incr(key)
        pipe.expire(key, _LOCKOUT_WINDOW)
        await pipe.execute()
    except Exception as exc:
        raise LockoutStoreUnavailableError("Redis is unavailable for login lockout.") from exc


async def clear_login_lockout(email: str, ip: str) -> None:
    r = await _lockout_redis()
    if r is None:
        return
    try:
        await r.delete(f"login_lockout:{email}:{ip}")
    except Exception as exc:
        raise LockoutStoreUnavailableError("Redis is unavailable for login lockout.") from exc


# ── OTP store (optional Redis-backed, fallback to DB) ────────────────

_OTP_TTL = 600  # 10 minutes


async def store_otp(email: str, otp_hash: str) -> None:
    r = await get_redis()
    if r is None:
        return
    await r.set(f"otp:{email}", otp_hash, ex=_OTP_TTL)


async def get_stored_otp(email: str) -> str | None:
    r = await get_redis()
    if r is None:
        return None
    return await r.get(f"otp:{email}")


async def delete_otp(email: str) -> None:
    r = await get_redis()
    if r is None:
        return
    await r.delete(f"otp:{email}")


# ── OTP attempt limit ────────────────────────────────────────────────

_MAX_OTP_ATTEMPTS = 5


async def otp_attempts_exceeded(email: str) -> bool:
    r = await get_redis()
    if r is None:
        return False
    raw = await r.get(f"otp_fail:{email}")
    return raw is not None and int(raw) >= _MAX_OTP_ATTEMPTS


async def record_failed_otp(email: str) -> None:
    r = await get_redis()
    if r is None:
        return
    pipe = r.pipeline()
    pipe.incr(f"otp_fail:{email}")
    pipe.expire(f"otp_fail:{email}", _OTP_TTL)
    await pipe.execute()


async def clear_failed_otp(email: str) -> None:
    r = await get_redis()
    if r is None:
        return
    await r.delete(f"otp_fail:{email}")
