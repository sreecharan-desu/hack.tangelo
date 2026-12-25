"""Root status page, public health, and missing-configuration behaviour."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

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
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.main import create_app


@pytest.fixture
def application():
    get_settings.cache_clear()
    return create_app()


@pytest.mark.asyncio
async def test_root_html_status_page(application):
    async with AsyncClient(
        transport=ASGITransport(app=application), base_url="http://test"
    ) as client:
        response = await client.get("/", headers={"Accept": "text/html"})
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Tangelo" in response.text
    assert "Service status" in response.text


@pytest.mark.asyncio
async def test_root_json_status(application):
    async with AsyncClient(
        transport=ASGITransport(app=application), base_url="http://test"
    ) as client:
        response = await client.get("/", headers={"Accept": "application/json"})
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["name"] == "Tangelo"
    assert body["data"]["api"] == "/api/v1"


@pytest.mark.asyncio
async def test_public_health(application):
    async with AsyncClient(
        transport=ASGITransport(app=application), base_url="http://test"
    ) as client:
        response = await client.get("/health")
    assert response.status_code == 200
    assert response.json()["data"]["status"] == "ok"


def test_import_succeeds_without_database_url():
    repo = Path(__file__).resolve().parents[2]
    env = os.environ.copy()
    env["DATABASE_URL"] = ""
    env["JWT_SECRET_KEY"] = "test-secret-key-32-bytes-long!!!"
    env["APP_ENV"] = "development"
    env["PYTHONPATH"] = str(repo)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from fastapi.testclient import TestClient\n"
                "from api.index import app\n"
                "client = TestClient(app)\n"
                "root = client.get('/', headers={'Accept': 'application/json'})\n"
                "assert root.status_code == 200, root.text\n"
                "assert root.json()['data']['status'] == 'unconfigured'\n"
                "login = client.post('/api/v1/auth/login',"
                " json={'email': 'a@example.com', 'password': 'x'})\n"
                "assert login.status_code == 503, login.text\n"
                "assert login.json()['error']['code'] == 'CONFIGURATION_ERROR'\n"
            ),
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_short_jwt_does_not_crash_settings():
    repo = Path(__file__).resolve().parents[2]
    env = os.environ.copy()
    env["DATABASE_URL"] = "sqlite+aiosqlite://"
    env["JWT_SECRET_KEY"] = "too-short"
    env["APP_ENV"] = "development"
    env["PYTHONPATH"] = str(repo)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from fastapi.testclient import TestClient\n"
                "from api.index import app\n"
                "assert app.title == 'Tangelo'\n"
                "client = TestClient(app)\n"
                "login = client.post('/api/v1/auth/login',"
                " json={'email': 'a@example.com', 'password': 'x'})\n"
                "assert login.status_code == 503, login.text\n"
                "assert login.json()['error']['code'] == 'CONFIGURATION_ERROR'\n"
            ),
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_serverless_engine_uses_null_pool(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+asyncpg://user:pass@ep-example-pooler.us-east-2.aws.neon.tech/db",
    )
    monkeypatch.setenv("JWT_SECRET_KEY", "test-secret-key-32-bytes-long!!!")
    get_settings.cache_clear()
    from app.core.database import _build_engine

    engine = _build_engine()
    assert engine is not None
    assert engine.pool.__class__.__name__ == "NullPool"
    monkeypatch.undo()
    get_settings.cache_clear()
