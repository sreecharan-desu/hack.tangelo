"""Regression tests for lockout IP trust, Redis fail-closed login, cookies, and Origin."""

from __future__ import annotations

import os

os.environ["JWT_SECRET_KEY"] = "test-secret-key-32-bytes-long!!!"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite://"
os.environ["APP_ENV"] = "development"

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.core.database as _db_mod

_engine = create_async_engine(
    "sqlite+aiosqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
_Session = async_sessionmaker(_engine, class_=AsyncSession, expire_on_commit=False)
_db_mod.engine = _engine
_db_mod.async_session_factory = _Session

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

import app.infrastructure.cache.redis as rc
from app.core.config import get_settings
from app.core.database import Base
from app.core.security import hash_password
from app.domain.users.enums import UserStatus
from app.infrastructure.database.models.user import Role, User
from app.infrastructure.database.uow import SqlAlchemyUnitOfWork


@pytest_asyncio.fixture(autouse=True)
async def _db():
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with _Session() as session:
        role = Role(name="EMPLOYEE")
        session.add(role)
        await session.flush()
        session.add(
            User(
                email="lockout@example.com",
                password_hash=hash_password("TestPass123!"),
                status=UserStatus.ACTIVE,
                roles=[role],
            )
        )
        await session.commit()
    yield
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture
async def client():
    orig = SqlAlchemyUnitOfWork.__init__

    def patched(self, session_factory=_Session):
        orig(self, session_factory=session_factory)

    SqlAlchemyUnitOfWork.__init__ = patched  # type: ignore[assignment]
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    SqlAlchemyUnitOfWork.__init__ = orig  # type: ignore[assignment]


@pytest_asyncio.fixture
async def live_redis(monkeypatch):
    monkeypatch.setattr(get_settings(), "REDIS_URL", "redis://127.0.0.1:6379/0")
    rc._client = None
    redis = await rc.get_redis()
    if redis is None:
        pytest.skip("Redis is required for lockout tests")
    await redis.flushdb()
    yield redis
    await redis.flushdb()
    await rc.close_redis()


@pytest.mark.asyncio
async def test_login_fails_closed_when_redis_unavailable(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "REDIS_URL", "redis://127.0.0.1:1/0")
    rc._client = None
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "lockout@example.com", "password": "TestPass123!"},
    )
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    await rc.close_redis()
    rc._client = None


@pytest.mark.asyncio
async def test_spoofed_forwarded_for_does_not_bypass_lockout(client, live_redis):
    for i in range(5):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "lockout@example.com", "password": "wrong-pass"},
            headers={"X-Forwarded-For": f"198.51.100.{i + 1}"},
        )
        assert resp.status_code == 401
    locked = await client.post(
        "/api/v1/auth/login",
        json={"email": "lockout@example.com", "password": "TestPass123!"},
        headers={"X-Forwarded-For": "203.0.113.50"},
    )
    assert locked.status_code == 429
    keys = await live_redis.keys("login_lockout:lockout@example.com:*")
    assert len(keys) == 1
    assert not any("198.51.100." in key or "203.0.113.50" in key for key in keys)


async def _flush_lockout_keys() -> None:
    rc._client = None
    redis = await rc.get_redis()
    if redis is not None:
        await redis.flushdb()


@pytest.mark.asyncio
async def test_production_refresh_cookie_is_secure_and_samesite_lax(client, monkeypatch):
    await _flush_lockout_keys()
    monkeypatch.setattr(get_settings(), "APP_ENV", "production")
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "lockout@example.com", "password": "TestPass123!"},
    )
    assert resp.status_code == 200, resp.text
    cookie = resp.headers["set-cookie"].lower()
    assert "samesite=lax" in cookie
    assert "secure" in cookie
    assert "samesite=none" not in cookie
    monkeypatch.setattr(get_settings(), "APP_ENV", "development")


@pytest.mark.asyncio
async def test_cookie_refresh_requires_allowed_origin(client):
    await _flush_lockout_keys()
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "lockout@example.com", "password": "TestPass123!"},
    )
    assert login.status_code == 200
    missing = await client.post("/api/v1/auth/refresh")
    assert missing.status_code == 403
    foreign = await client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": "https://evil.example"},
    )
    assert foreign.status_code == 403
    allowed = await client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": "http://localhost:3000"},
    )
    assert allowed.status_code == 200, allowed.text
