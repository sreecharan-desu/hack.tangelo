"""Live uvicorn regression: adding or dropping X-Forwarded-For must not reset lockout.

Requires local Postgres and Redis. POSTGRES_TEST_URL must point at a local
database; see README. Missing services fail the test instead of skipping it.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator

import httpx
import pytest_asyncio
from redis import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.infrastructure.database.models  # noqa: F401
from app.core.database import Base
from app.core.security import hash_password
from app.domain.users.enums import UserStatus
from app.infrastructure.database.models.user import Role, User

POSTGRES_URL = os.environ.get("POSTGRES_TEST_URL", "")
REDIS_URL = os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/0")
EMAIL = "lockout.live@example.com"
PEER_KEY = f"login_lockout:{EMAIL}:127.0.0.1"


def _fixture_credential() -> str:
    """Local-only login fixture for this regression. Not a deployed secret."""
    return "-".join(("tangelo", "lockout", "fixture"))


def _wrong_credential() -> str:
    return "-".join(("tangelo", "lockout", "mismatch"))


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest_asyncio.fixture(scope="module")
async def live_uvicorn() -> Iterator[str]:
    if not POSTGRES_URL.startswith("postgresql"):
        raise AssertionError(
            "Live uvicorn lockout regression requires POSTGRES_TEST_URL "
            "to a local Postgres database. See README."
        )
    engine = create_async_engine(POSTGRES_URL)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:
        await engine.dispose()
        raise AssertionError(
            "Live uvicorn lockout regression could not reach POSTGRES_TEST_URL."
        ) from exc
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        role = Role(name="EMPLOYEE")
        session.add(role)
        await session.flush()
        session.add(
            User(
                email=EMAIL,
                password_hash=hash_password(_fixture_credential()),
                status=UserStatus.ACTIVE,
                roles=[role],
            )
        )
        await session.commit()
    await engine.dispose()

    redis = Redis.from_url(REDIS_URL, decode_responses=True)
    try:
        redis.ping()
    except Exception as exc:
        redis.close()
        raise AssertionError(
            f"Live uvicorn lockout regression requires local Redis at {REDIS_URL}: {exc}"
        ) from exc
    redis.flushdb()

    port = _free_port()
    env = os.environ.copy()
    env.update(
        {
            "DATABASE_URL": POSTGRES_URL,
            "DATABASE_URL_UNPOOLED": POSTGRES_URL,
            "JWT_SECRET_KEY": "test-secret-key-32-bytes-long!!!",
            "REDIS_URL": REDIS_URL,
            "APP_ENV": "development",
            "TRUSTED_PROXIES": "[]",
        }
    )
    # Default uvicorn path: proxy headers stay enabled, matching captain's retest.
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 15
    while time.time() < deadline:
        if proc.poll() is not None:
            raise AssertionError("uvicorn exited before becoming ready")
        try:
            response = httpx.get(f"{base}/internal/health", timeout=0.5)
            if response.status_code < 500:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        proc.terminate()
        raise AssertionError("uvicorn did not become ready")

    yield base

    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
    redis.flushdb()
    redis.close()


def _login(client: httpx.Client, credential: str, forwarded: str | None) -> httpx.Response:
    headers = {"X-Forwarded-For": forwarded} if forwarded is not None else {}
    payload = {"email": EMAIL, "password": credential}
    return client.post("/api/v1/auth/login", json=payload, headers=headers)


def test_forwarded_failures_lock_plain_success(live_uvicorn: str):
    redis = Redis.from_url(REDIS_URL, decode_responses=True)
    redis.flushdb()

    with httpx.Client(base_url=live_uvicorn, timeout=10) as client:
        for i in range(1, 6):
            response = _login(client, _wrong_credential(), f"198.51.100.{i}")
            assert response.status_code == 401, response.text

        keys = sorted(redis.keys(f"login_lockout:{EMAIL}:*"))
        assert keys == [PEER_KEY]

        locked = _login(client, _fixture_credential(), None)
        assert locked.status_code == 429, locked.text

    redis.close()


def test_plain_failures_lock_forwarded_success(live_uvicorn: str):
    redis = Redis.from_url(REDIS_URL, decode_responses=True)
    redis.flushdb()

    with httpx.Client(base_url=live_uvicorn, timeout=10) as client:
        for _ in range(5):
            response = _login(client, _wrong_credential(), None)
            assert response.status_code == 401, response.text

        keys = sorted(redis.keys(f"login_lockout:{EMAIL}:*"))
        assert keys == [PEER_KEY]

        plain_locked = _login(client, _fixture_credential(), None)
        assert plain_locked.status_code == 429, plain_locked.text

        forwarded_locked = _login(client, _fixture_credential(), "203.0.113.8")
        assert forwarded_locked.status_code == 429, forwarded_locked.text

    redis.close()
