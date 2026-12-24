"""Upload confirmation must reject a stored object whose size does not match."""

from __future__ import annotations

import os

os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-32-bytes-long!!!")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite://")

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.infrastructure.database.models  # noqa: F401
from app.application.documents.use_cases import confirm_upload
from app.core.database import Base
from app.core.dependencies import CurrentUser
from app.core.exceptions import ValidationAppError
from app.domain.documents.enums import DocumentStatus
from app.infrastructure.database.models.document import Document
from app.infrastructure.database.uow import SqlAlchemyUnitOfWork

_engine = create_async_engine(
    "sqlite+aiosqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
_Session = async_sessionmaker(_engine, class_=AsyncSession, expire_on_commit=False)


@pytest_asyncio.fixture
async def uow():
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with SqlAlchemyUnitOfWork(session_factory=_Session) as unit:
        yield unit
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


def _actor() -> CurrentUser:
    return CurrentUser(
        id="user-1",
        email="uploader@example.com",
        roles=["EMPLOYEE"],
        permissions=frozenset({"document.upload"}),
    )


async def _pending_doc(uow: SqlAlchemyUnitOfWork, size_bytes: int = 1024) -> Document:
    doc = Document(
        storage_key="documents/abc/offer.pdf",
        filename="offer.pdf",
        content_type="application/pdf",
        size_bytes=size_bytes,
        uploaded_by="user-1",
        status=DocumentStatus.PENDING,
    )
    uow.session.add(doc)
    await uow.session.flush()
    return doc


@pytest.mark.asyncio
async def test_confirm_rejects_size_mismatch(uow, monkeypatch):
    doc = await _pending_doc(uow, size_bytes=1024)

    def fake_head(_key: str) -> dict:
        return {"ContentLength": 4096}

    monkeypatch.setattr("app.application.documents.use_cases.head_object", fake_head)

    with pytest.raises(ValidationAppError, match="size does not match"):
        await confirm_upload(doc.id, actor=_actor(), uow=uow)

    await uow.session.refresh(doc)
    assert doc.status == DocumentStatus.PENDING
    assert doc.size_bytes == 1024


@pytest.mark.asyncio
async def test_confirm_accepts_matching_size(uow, monkeypatch):
    doc = await _pending_doc(uow, size_bytes=1024)

    def fake_head(_key: str) -> dict:
        return {"ContentLength": 1024}

    monkeypatch.setattr("app.application.documents.use_cases.head_object", fake_head)

    confirmed = await confirm_upload(doc.id, actor=_actor(), uow=uow)
    assert confirmed.status == DocumentStatus.AVAILABLE
    assert confirmed.size_bytes == 1024
