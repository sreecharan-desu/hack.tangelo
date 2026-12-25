"""Reporting endpoints – /api/v1/reports/*."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, func, select

from app.application.common.access import has_org_wide_hr_access
from app.core.dependencies import (
    CurrentUser,
    get_uow,
    require_permission,
)
from app.core.exceptions import ForbiddenError, ValidationAppError
from app.core.permissions import P
from app.core.responses import ORJSONResponse, success_response
from app.infrastructure.database.models.attendance import Attendance
from app.infrastructure.database.models.department import Department
from app.infrastructure.database.models.employee import Employee
from app.infrastructure.database.models.leave import LeaveBalance, LeaveType
from app.infrastructure.database.uow import SqlAlchemyUnitOfWork

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get("/headcount", summary="Headcount by department")
async def headcount_report(
    user: Annotated[CurrentUser, Depends(require_permission(P.EMPLOYEE_READ))],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
) -> ORJSONResponse:
    """Active employee count grouped by department."""
    if not has_org_wide_hr_access(user):
        raise ForbiddenError("Reports are limited to HR roles.")
    stmt = (
        select(
            Department.id.label("department_id"),
            Department.name.label("department_name"),
            func.count(Employee.id).label("headcount"),
        )
        .outerjoin(
            Employee,
            and_(
                Employee.department_id == Department.id,
                Employee.deleted_at.is_(None),
                Employee.status == "ACTIVE",
            ),
        )
        .group_by(Department.id, Department.name)
        .order_by(Department.name)
    )
    result = await uow.session.execute(stmt)
    rows = [
        {
            "department_id": r.department_id,
            "department_name": r.department_name,
            "headcount": r.headcount,
        }
        for r in result
    ]
    total = sum(r["headcount"] for r in rows)
    return success_response(data={"departments": rows, "total": total})


@router.get("/attendance-summary", summary="Attendance summary")
async def attendance_summary_report(
    user: Annotated[CurrentUser, Depends(require_permission(P.ATTENDANCE_READ))],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
    date_from: date = Query(..., alias="from"),
    date_to: date = Query(..., alias="to"),
) -> ORJSONResponse:
    """Attendance status counts within a date range."""
    if not has_org_wide_hr_access(user):
        raise ForbiddenError("Reports are limited to HR roles.")
    if date_from > date_to:
        raise ValidationAppError("from must be on or before to.")

    stmt = (
        select(
            Attendance.status,
            func.count(Attendance.id).label("count"),
        )
        .where(Attendance.work_date >= date_from)
        .where(Attendance.work_date <= date_to)
        .group_by(Attendance.status)
    )
    result = await uow.session.execute(stmt)
    rows = {r.status: r.count for r in result}
    return success_response(
        data={
            "from": date_from.isoformat(),
            "to": date_to.isoformat(),
            "statuses": rows,
            "total": sum(rows.values()),
        }
    )


@router.get("/leave-usage", summary="Leave usage by type")
async def leave_usage_report(
    user: Annotated[CurrentUser, Depends(require_permission(P.LEAVE_READ))],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
) -> ORJSONResponse:
    """Leave usage aggregated by leave type."""
    if not has_org_wide_hr_access(user):
        raise ForbiddenError("Reports are limited to HR roles.")
    stmt = (
        select(
            LeaveType.id.label("leave_type_id"),
            LeaveType.name.label("leave_type_name"),
            func.coalesce(func.sum(LeaveBalance.total_days), 0).label("total_allocated"),
            func.coalesce(func.sum(LeaveBalance.used_days), 0).label("total_used"),
            func.coalesce(func.sum(LeaveBalance.pending_days), 0).label("total_pending"),
        )
        .outerjoin(LeaveBalance, LeaveBalance.leave_type_id == LeaveType.id)
        .group_by(LeaveType.id, LeaveType.name)
        .order_by(LeaveType.name)
    )
    result = await uow.session.execute(stmt)
    rows = [
        {
            "leave_type_id": r.leave_type_id,
            "leave_type_name": r.leave_type_name,
            "total_allocated": str(r.total_allocated),
            "total_used": str(r.total_used),
            "total_pending": str(r.total_pending),
        }
        for r in result
    ]
    return success_response(data=rows)
