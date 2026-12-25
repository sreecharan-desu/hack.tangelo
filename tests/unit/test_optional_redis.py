"""Login lockout is skipped when Redis is not configured."""

from __future__ import annotations

import os

os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-32-bytes-long!!!")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///")

import pytest

from app.core.config import get_settings
from app.infrastructure.cache import redis as rc


@pytest.mark.asyncio
async def test_lockout_skipped_when_redis_url_empty(monkeypatch):
    monkeypatch.setattr(get_settings(), "REDIS_URL", "")
    rc._client = None
    assert await rc.get_redis() is None
    assert await rc.check_login_lockout("user@example.com", "127.0.0.1") is False
    await rc.record_failed_login("user@example.com", "127.0.0.1")
    await rc.clear_login_lockout("user@example.com", "127.0.0.1")
