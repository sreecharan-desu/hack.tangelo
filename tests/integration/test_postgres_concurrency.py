"""Postgres-backed concurrency regressions for token rotation, reset, and leave."""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.infrastructure.database.models  # noqa: F401
from app.application.auth.reset_tokens import token_digest
from app.core.database import Base
from app.core.security import hash_password, hash_refresh_token
from app.domain.leave.enums import LeaveRequestStatus
from app.domain.users.enums import UserStatus
from app.infrastructure.database.models.employee import Employee
from app.infrastructure.database.models.leave import LeaveBalance, LeaveRequest, LeaveType
from app.infrastructure.database.models.user import PasswordResetToken, RefreshToken, Role, User
from app.infrastructure.database.uow import SqlAlchemyUnitOfWork

POSTGRES_URL = os.environ.get(
    "POSTGRES_TEST_URL",
    "postgresql+asyncpg://hrmf_test:hrmf_test@localhost:5432/hrmf_test",
)

os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-32-bytes-long!!!")
os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6379/0")


def _postgres_available() -> bool:
    return POSTGRES_URL.startswith("postgresql")


pytestmark = pytest.mark.skipif(
    not _postgres_available(),
    reason="Postgres concurrency tests require a postgresql URL",
)


@pytest_asyncio.fixture
async def pg_engine():
    engine = create_async_engine(POSTGRES_URL, pool_size=10, max_overflow=10)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:
        await engine.dispose()
        pytest.skip(f"local Postgres is unavailable: {exc}")
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    await engine.dispose()


@pytest_asyncio.fixture
async def pg_session_factory(pg_engine):
    return async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)


@pytest_asyncio.fixture
async def seeded(pg_session_factory):
    year = date.today().year
    async with pg_session_factory() as session:
        emp_role = Role(name="EMPLOYEE")
        session.add(emp_role)
        await session.flush()
        user = User(
            email="concurrent@example.com",
            password_hash=hash_password("TestPass123!"),
            status=UserStatus.ACTIVE,
            roles=[emp_role],
        )
        session.add(user)
        await session.flush()
        employee = Employee(
            employee_code="C1",
            first_name="Casey",
            last_name="Ng",
            email="casey.emp@example.com",
            joining_date=date(2024, 1, 1),
            user_id=user.id,
        )
        leave_type = LeaveType(
            name="Casual",
            code="CL",
            max_days_per_year=Decimal("12"),
            is_paid=True,
        )
        session.add_all([employee, leave_type])
        await session.flush()
        session.add(
            LeaveBalance(
                employee_id=employee.id,
                leave_type_id=leave_type.id,
                year=year,
                total_days=Decimal("1"),
            )
        )
        await session.commit()
        return {
            "user_id": user.id,
            "employee_id": employee.id,
            "leave_type_id": leave_type.id,
            "year": year,
        }


@pytest_asyncio.fixture
async def client(pg_session_factory):
    orig = SqlAlchemyUnitOfWork.__init__

    def patched(self, session_factory=pg_session_factory):
        orig(self, session_factory=session_factory)

    SqlAlchemyUnitOfWork.__init__ = patched  # type: ignore[assignment]
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    SqlAlchemyUnitOfWork.__init__ = orig  # type: ignore[assignment]


async def _login(client: AsyncClient) -> dict:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "concurrent@example.com", "password": "TestPass123!"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


@pytest.mark.asyncio
async def test_concurrent_refresh_issues_one_token(client, pg_session_factory, seeded):
    data = await _login(client)
    raw = data["refresh_token"]

    async def _refresh() -> int:
        resp = await client.post("/api/v1/auth/refresh", json={"refresh_token": raw})
        return resp.status_code

    statuses = await asyncio.gather(*[_refresh() for _ in range(8)])
    assert statuses.count(200) == 1
    assert statuses.count(401) == 7

    async with pg_session_factory() as session:
        original = (
            await session.execute(
                select(RefreshToken).where(
                    RefreshToken.token_hash == hash_refresh_token(raw)
                )
            )
        ).scalar_one()
        assert original.revoked_at is not None
        issued = (
            await session.execute(
                select(func.count(RefreshToken.id)).where(
                    RefreshToken.family_id == original.family_id,
                    RefreshToken.id != original.id,
                )
            )
        ).scalar_one()
        assert issued == 1


@pytest.mark.asyncio
async def test_concurrent_password_reset_is_single_use(client, pg_session_factory, seeded):
    raw = "concurrent-reset-token"
    async with pg_session_factory() as session:
        session.add(
            PasswordResetToken(
                token_hash=token_digest("reset", seeded["user_id"], raw),
                user_id=seeded["user_id"],
                expires_at=datetime.now(UTC) + timedelta(minutes=15),
            )
        )
        await session.commit()

    async def _reset(password: str) -> int:
        resp = await client.post(
            "/api/v1/auth/reset-password",
            json={
                "email": "concurrent@example.com",
                "reset_token": raw,
                "new_password": password,
            },
        )
        return resp.status_code

    statuses = await asyncio.gather(
        _reset("FirstNewPass1!"),
        _reset("SecondNewPass1!"),
        _reset("ThirdNewPass1!"),
    )
    assert statuses.count(200) == 1
    assert all(code in (200, 401) for code in statuses)

    logins = []
    for password in ("FirstNewPass1!", "SecondNewPass1!", "ThirdNewPass1!"):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "concurrent@example.com", "password": password},
        )
        logins.append(resp.status_code)
    assert logins.count(200) == 1


@pytest.mark.asyncio
async def test_concurrent_leave_applications_respect_balance(
    client, pg_session_factory, seeded
):
    data = await _login(client)
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    year = seeded["year"]

    async def _apply(offset: int) -> int:
        start = date(year, 6, 1) + timedelta(days=offset)
        resp = await client.post(
            "/api/v1/leaves",
            headers=headers,
            json={
                "leave_type_id": seeded["leave_type_id"],
                "start_date": start.isoformat(),
                "end_date": start.isoformat(),
                "days": 1,
                "reason": "concurrent",
            },
        )
        return resp.status_code

    statuses = await asyncio.gather(_apply(0), _apply(10))
    assert statuses.count(201) == 1
    assert any(code in (409, 422) for code in statuses)

    async with pg_session_factory() as session:
        pending = (
            await session.execute(
                select(func.count(LeaveRequest.id)).where(
                    LeaveRequest.employee_id == seeded["employee_id"],
                    LeaveRequest.status == LeaveRequestStatus.PENDING,
                )
            )
        ).scalar_one()
        balance = (
            await session.execute(
                select(LeaveBalance).where(
                    LeaveBalance.employee_id == seeded["employee_id"]
                )
            )
        ).scalar_one()
        assert pending == 1
        assert balance.pending_days == Decimal("1")
        assert balance.used_days == Decimal("0")
