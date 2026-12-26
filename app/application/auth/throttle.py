"""Attempt limits for login and password reset codes.

Redis holds the counters when ``REDIS_URL`` is set, and requests fail closed if it
cannot be reached. Without Redis the counters live in ``audit_logs``, so the limit
still applies, including across serverless instances.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.infrastructure.cache import redis as cache
from app.infrastructure.database.models.audit import AuditLog
from app.infrastructure.database.uow import SqlAlchemyUnitOfWork

_MAX_ATTEMPTS = 5
_LOGIN_WINDOW = timedelta(minutes=15)
_OTP_WINDOW = timedelta(minutes=10)

_ENTITY = "auth_throttle"
_FAILED = "auth.attempt_failed"
_CLEARED = "auth.attempts_cleared"


def _key(*parts: str) -> str:
    return hashlib.sha256("|".join(p.lower() for p in parts).encode()).hexdigest()[:36]


async def _db_failures(uow: SqlAlchemyUnitOfWork, key: str, window: timedelta) -> int:
    since = datetime.now(UTC) - window
    rows = AuditLog.entity_type == _ENTITY, AuditLog.entity_id == key
    cleared = await uow.session.scalar(
        select(func.max(AuditLog.created_at)).where(*rows, AuditLog.action == _CLEARED)
    )
    if cleared is not None:
        since = max(since, cleared if cleared.tzinfo else cleared.replace(tzinfo=UTC))
    count = await uow.session.scalar(
        select(func.count())
        .select_from(AuditLog)
        .where(*rows, AuditLog.action == _FAILED, AuditLog.created_at > since)
    )
    return int(count or 0)


async def _db_add(uow: SqlAlchemyUnitOfWork, key: str, action: str, ip: str | None) -> None:
    uow.session.add(
        AuditLog(
            action=action,
            entity_type=_ENTITY,
            entity_id=key,
            ip_address=ip,
            created_at=datetime.now(UTC),
        )
    )
    # Committed here: the caller raises next, which rolls the unit of work back.
    await uow.commit()


async def login_locked(email: str, ip: str, uow: SqlAlchemyUnitOfWork) -> bool:
    if cache.redis_configured():
        return await cache.check_login_lockout(email.lower(), ip)
    return await _db_failures(uow, _key("login", email, ip), _LOGIN_WINDOW) >= _MAX_ATTEMPTS


async def login_failed(email: str, ip: str, uow: SqlAlchemyUnitOfWork) -> None:
    if cache.redis_configured():
        await cache.record_failed_login(email.lower(), ip)
        return
    await _db_add(uow, _key("login", email, ip), _FAILED, ip)


async def login_succeeded(email: str, ip: str, uow: SqlAlchemyUnitOfWork) -> None:
    if cache.redis_configured():
        await cache.clear_login_lockout(email.lower(), ip)
        return
    key = _key("login", email, ip)
    if await _db_failures(uow, key, _LOGIN_WINDOW):
        await _db_add(uow, key, _CLEARED, ip)


async def otp_locked(email: str, uow: SqlAlchemyUnitOfWork) -> bool:
    if cache.redis_configured():
        if await cache.get_redis() is None:
            raise cache.LockoutStoreUnavailableError("Redis is unavailable for code attempts.")
        return await cache.otp_attempts_exceeded(email.lower())
    return await _db_failures(uow, _key("otp", email), _OTP_WINDOW) >= _MAX_ATTEMPTS


async def otp_failed(email: str, uow: SqlAlchemyUnitOfWork) -> None:
    if cache.redis_configured():
        await cache.record_failed_otp(email.lower())
        return
    await _db_add(uow, _key("otp", email), _FAILED, None)


async def otp_succeeded(email: str, uow: SqlAlchemyUnitOfWork) -> None:
    if cache.redis_configured():
        await cache.clear_failed_otp(email.lower())
        return
    key = _key("otp", email)
    if await _db_failures(uow, key, _OTP_WINDOW):
        await _db_add(uow, key, _CLEARED, None)
