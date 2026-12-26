"""Attempt limits must hold when no Redis is configured."""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.application.auth.login import login
from app.application.auth.verify_otp import verify_otp
from app.core.config import get_settings
from app.core.database import Base
from app.core.exceptions import AuthError, RateLimitError
from app.core.security import hash_password
from app.domain.users.enums import UserStatus
from app.infrastructure.database.models.user import User
from app.infrastructure.database.uow import SqlAlchemyUnitOfWork

EMAIL = "throttle@example.com"
PASSWORD = "TestPass123!"


@pytest.fixture
async def sessions(monkeypatch):
    monkeypatch.setattr(get_settings(), "REDIS_URL", "")
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        session.add(
            User(email=EMAIL, password_hash=hash_password(PASSWORD), status=UserStatus.ACTIVE)
        )
        await session.commit()
    yield factory
    await engine.dispose()


async def _login(factory, password: str, ip: str = "10.0.0.1", email: str = EMAIL):
    async with SqlAlchemyUnitOfWork(factory) as uow:
        return await login(email, password, ip, "pytest", uow)


@pytest.mark.asyncio
async def test_login_locks_after_five_failures(sessions):
    for _ in range(5):
        with pytest.raises(AuthError):
            await _login(sessions, "wrong")
    with pytest.raises(RateLimitError):
        await _login(sessions, PASSWORD)
    # Changing the case of the address does not reset the count.
    with pytest.raises(RateLimitError):
        await _login(sessions, "wrong", email=EMAIL.upper())
    # Another client is unaffected.
    assert (await _login(sessions, PASSWORD, ip="10.0.0.2")).access_token


@pytest.mark.asyncio
async def test_successful_login_resets_the_count(sessions):
    for _ in range(4):
        with pytest.raises(AuthError):
            await _login(sessions, "wrong")
    await _login(sessions, PASSWORD)
    for _ in range(4):
        with pytest.raises(AuthError):
            await _login(sessions, "wrong")
    assert (await _login(sessions, PASSWORD)).access_token


@pytest.mark.asyncio
async def test_reset_code_guesses_are_limited(sessions):
    async def guess() -> str:
        async with SqlAlchemyUnitOfWork(sessions) as uow:
            with pytest.raises(AuthError) as error:
                await verify_otp(EMAIL, "000000", uow)
        return str(error.value)

    for _ in range(5):
        assert "Invalid" in await guess()
    assert "Too many attempts" in await guess()
