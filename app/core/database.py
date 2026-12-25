"""Async SQLAlchemy engine and session factory (asyncpg + Neon)."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


class DatabaseNotConfiguredError(RuntimeError):
    """Raised when a session is requested without DATABASE_URL."""


def _normalise_url(url: str) -> str:
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    return url


def _is_serverless() -> bool:
    return bool(os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))


def _uses_external_pooler(url: str) -> bool:
    return "-pooler." in url or "pgbouncer=true" in url.lower()


def _build_engine() -> AsyncEngine | None:
    settings = get_settings()
    raw_url = settings.DATABASE_URL.strip()
    if not raw_url:
        return None

    url = _normalise_url(raw_url)
    is_sqlite = url.startswith("sqlite")
    kwargs: dict[str, Any] = {
        "echo": settings.is_development and not _is_serverless(),
    }

    if not is_sqlite:
        # Strip query params that asyncpg can't handle (e.g. channel_binding, sslmode)
        from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

        parsed = urlparse(url)
        qs = parse_qs(parsed.query)
        needs_ssl = qs.pop("sslmode", [None])[0] in ("require", "verify-ca", "verify-full")
        qs.pop("channel_binding", None)
        clean_url = urlunparse(parsed._replace(query=urlencode(qs, doseq=True)))
        url = clean_url

        connect_args: dict[str, Any] = {}
        if needs_ssl or "neon" in raw_url or ".neon." in raw_url:
            import ssl

            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            connect_args["ssl"] = ctx

        serverless = _is_serverless() or _uses_external_pooler(raw_url)
        if serverless:
            # Serverless instances freeze between requests. Hold no local pool
            # and leave multiplexing to Neon PgBouncer. Disable asyncpg's
            # statement cache so transaction-mode pooling stays valid.
            connect_args["statement_cache_size"] = 0
            kwargs.update(
                poolclass=NullPool,
                pool_pre_ping=True,
                connect_args=connect_args,
            )
        else:
            kwargs.update(
                pool_pre_ping=True,
                pool_size=5,
                max_overflow=10,
                pool_recycle=300,
                connect_args=connect_args,
            )

    return create_async_engine(url, **kwargs)


def _unconfigured_session_factory() -> AsyncSession:
    raise DatabaseNotConfiguredError(
        "DATABASE_URL is not set. Add a Postgres connection string and retry."
    )


engine: AsyncEngine | None = _build_engine()

async_session_factory: async_sessionmaker[AsyncSession] | Any
if engine is None:
    async_session_factory = _unconfigured_session_factory
else:
    async_session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    """Dependency-injectable async session generator."""
    if engine is None and not get_settings().database_configured:
        raise DatabaseNotConfiguredError(
            "DATABASE_URL is not set. Add a Postgres connection string and retry."
        )
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def dispose_engine() -> None:
    """Close pooled connections on process shutdown."""
    if engine is not None:
        await engine.dispose()
