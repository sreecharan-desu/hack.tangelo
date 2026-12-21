"""Authorization and self-service checks for employees, attendance, leave, and reports."""

from __future__ import annotations

import os

os.environ["JWT_SECRET_KEY"] = "test-secret-key-32-bytes-long!!!"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite://"
os.environ["APP_ENV"] = "development"

from datetime import date
from decimal import Decimal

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

from app.core.database import Base
from app.core.security import hash_password
from app.domain.users.enums import UserStatus
from app.infrastructure.database.models.employee import Employee
from app.infrastructure.database.models.leave import LeaveBalance, LeaveType
from app.infrastructure.database.models.user import Role, User
from app.infrastructure.database.uow import SqlAlchemyUnitOfWork

IDS: dict[str, str] = {}
YEAR = date.today().year


@pytest_asyncio.fixture(autouse=True)
async def _db():
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with _Session() as session:
        admin_role = Role(name="HR_ADMIN")
        employee_role = Role(name="EMPLOYEE")
        session.add_all([admin_role, employee_role])
        await session.flush()
        admin = User(
            email="admin@example.com",
            password_hash=hash_password("AdminPass123!"),
            status=UserStatus.ACTIVE,
            roles=[admin_role],
        )
        staff = User(
            email="staff@example.com",
            password_hash=hash_password("StaffPass123!"),
            status=UserStatus.ACTIVE,
            roles=[employee_role],
        )
        other = User(
            email="other@example.com",
            password_hash=hash_password("OtherPass123!"),
            status=UserStatus.ACTIVE,
            roles=[employee_role],
        )
        leave_type = LeaveType(
            name="Casual", code="CL", max_days_per_year=Decimal("12"), is_paid=True
        )
        session.add_all([admin, staff, other, leave_type])
        await session.flush()
        staff_emp = Employee(
            id="emp-staff",
            employee_code="S1",
            first_name="Staff",
            last_name="One",
            email="staff.emp@example.com",
            joining_date=date(2024, 1, 1),
            user_id=staff.id,
        )
        other_emp = Employee(
            id="emp-other",
            employee_code="S2",
            first_name="Other",
            last_name="Two",
            email="other.emp@example.com",
            joining_date=date(2024, 1, 1),
            user_id=other.id,
        )
        session.add_all([staff_emp, other_emp])
        await session.flush()
        session.add(
            LeaveBalance(
                employee_id=staff_emp.id,
                leave_type_id=leave_type.id,
                year=YEAR,
                total_days=Decimal("12"),
            )
        )
        await session.commit()
        IDS.update(
            admin=admin.id,
            staff=staff.id,
            other=other.id,
            staff_emp=staff_emp.id,
            other_emp=other_emp.id,
            leave_type=leave_type.id,
        )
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


async def _headers(client: AsyncClient, email: str, password: str) -> dict[str, str]:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


@pytest.mark.asyncio
async def test_employee_cannot_read_another_employee(client: AsyncClient):
    headers = await _headers(client, "staff@example.com", "StaffPass123!")
    own = await client.get(f"/api/v1/employees/{IDS['staff_emp']}", headers=headers)
    assert own.status_code == 200
    other = await client.get(f"/api/v1/employees/{IDS['other_emp']}", headers=headers)
    assert other.status_code == 403
    nested = await client.get(
        f"/api/v1/employees/{IDS['other_emp']}/attendance", headers=headers
    )
    assert nested.status_code == 403


@pytest.mark.asyncio
async def test_self_service_attendance_uses_linked_employee(client: AsyncClient):
    headers = await _headers(client, "staff@example.com", "StaffPass123!")
    check_in = await client.post("/api/v1/attendance/check-in", headers=headers)
    assert check_in.status_code == 201, check_in.text
    assert check_in.json()["data"]["employee_id"] == IDS["staff_emp"]

    foreign = await client.post(
        "/api/v1/attendance/check-in",
        headers=headers,
        params={"employee_id": IDS["other_emp"]},
    )
    assert foreign.status_code == 403

    listed = await client.get("/api/v1/attendance", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["data"]["total"] == 1
    assert listed.json()["data"]["items"][0]["employee_id"] == IDS["staff_emp"]


@pytest.mark.asyncio
async def test_leave_self_service_and_cross_employee_deny(client: AsyncClient):
    staff = await _headers(client, "staff@example.com", "StaffPass123!")
    other = await _headers(client, "other@example.com", "OtherPass123!")
    start = date(YEAR, 7, 1)
    body = {
        "leave_type_id": IDS["leave_type"],
        "start_date": start.isoformat(),
        "end_date": start.isoformat(),
        "days": 1,
        "reason": "personal",
    }
    created = await client.post("/api/v1/leaves", headers=staff, json=body)
    assert created.status_code == 201, created.text
    leave_id = created.json()["data"]["id"]
    assert created.json()["data"]["employee_id"] == IDS["staff_emp"]

    balances = await client.get(
        "/api/v1/leaves/balances/me", headers=staff, params={"year": YEAR}
    )
    assert balances.status_code == 200
    assert balances.json()["data"]

    own_list = await client.get("/api/v1/leaves", headers=staff)
    assert own_list.status_code == 200
    assert own_list.json()["data"]["total"] == 1

    denied = await client.get(f"/api/v1/leaves/{leave_id}", headers=other)
    assert denied.status_code == 403
    cancel = await client.post(f"/api/v1/leaves/{leave_id}/cancel", headers=other)
    assert cancel.status_code == 403


@pytest.mark.asyncio
async def test_employee_cannot_read_org_reports(client: AsyncClient):
    staff = await _headers(client, "staff@example.com", "StaffPass123!")
    admin = await _headers(client, "admin@example.com", "AdminPass123!")
    assert (await client.get("/api/v1/reports/headcount", headers=staff)).status_code == 403
    assert (await client.get("/api/v1/reports/headcount", headers=admin)).status_code == 200
    summary = await client.get(
        "/api/v1/reports/attendance-summary",
        headers=admin,
        params={"from": "2026-01-02", "to": "2026-01-01"},
    )
    assert summary.status_code == 422


@pytest.mark.asyncio
async def test_invalid_token_does_not_leak_jwt_details(client: AsyncClient):
    response = await client.get(
        "/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"}
    )
    assert response.status_code == 401
    message = response.json()["error"]["message"]
    assert message == "Invalid or expired token."
    assert "jwt" not in message.lower()
    assert "decode" not in message.lower()
