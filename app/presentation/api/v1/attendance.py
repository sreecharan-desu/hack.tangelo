"""Attendance endpoints – /api/v1/attendance/*."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.application.attendance.use_cases import (
    ManualAttendanceInput,
    UpdateAttendanceInput,
    check_in,
    check_out,
    create_manual_attendance,
    get_employee_attendance,
    list_attendance,
    update_attendance,
)
from app.application.common.access import (
    can_access_employee,
    has_org_wide_hr_access,
    require_actor_employee,
    resolve_attendance_employee_id,
)
from app.core.dependencies import (
    CurrentUser,
    RequestContext,
    get_current_user,
    get_request_context,
    get_uow,
    require_permission,
)
from app.core.exceptions import ForbiddenError, NotFoundError
from app.core.permissions import P
from app.core.responses import ORJSONResponse, created_response, success_response
from app.infrastructure.database.uow import SqlAlchemyUnitOfWork
from app.presentation.schemas.attendance import (
    ManualAttendanceRequest,
    UpdateAttendanceRequest,
)

router = APIRouter(prefix="/attendance", tags=["Attendance"])


@router.post("/check-in", summary="Check in")
async def check_in_endpoint(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    employee_id: str | None = Query(None, description="Defaults to the linked employee profile"),
) -> ORJSONResponse:
    eid = await resolve_attendance_employee_id(user, uow, employee_id)
    result = await check_in(uow, user, eid, ctx)
    return created_response(data=asdict(result), message="Checked in successfully.")


@router.post("/check-out", summary="Check out")
async def check_out_endpoint(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    employee_id: str | None = Query(None),
) -> ORJSONResponse:
    eid = await resolve_attendance_employee_id(user, uow, employee_id)
    result = await check_out(uow, user, eid, ctx)
    return success_response(data=asdict(result), message="Checked out successfully.")


@router.get("", summary="List attendance records")
async def list_attendance_endpoint(
    user: Annotated[CurrentUser, Depends(require_permission(P.ATTENDANCE_READ))],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
    employee_id: str | None = Query(None),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
) -> ORJSONResponse:
    scoped_employee_id = employee_id
    if not has_org_wide_hr_access(user):
        if scoped_employee_id is None:
            actor_employee = await require_actor_employee(user, uow)
            scoped_employee_id = actor_employee.id
        else:
            employee = await uow.employees.get_by_id(scoped_employee_id)
            if employee is None:
                raise NotFoundError("Employee not found.")
            if not await can_access_employee(user, employee, uow):
                raise ForbiddenError("You can only view your own attendance.")

    result = await list_attendance(
        uow,
        employee_id=scoped_employee_id,
        date_from=date_from,
        date_to=date_to,
        offset=offset,
        limit=limit,
    )
    return success_response(
        data={
            "items": [asdict(i) for i in result.items],
            "total": result.total,
            "offset": result.offset,
            "limit": result.limit,
        }
    )


@router.get("/{employee_id}", summary="Employee attendance history")
async def get_employee_attendance_endpoint(
    employee_id: str,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
) -> ORJSONResponse:
    employee = await uow.employees.get_by_id(employee_id)
    if employee is None:
        raise NotFoundError("Employee not found.")
    if not await can_access_employee(user, employee, uow):
        raise ForbiddenError("You can only view your own attendance.")

    result = await get_employee_attendance(
        uow,
        employee_id,
        date_from=date_from,
        date_to=date_to,
        offset=offset,
        limit=limit,
    )
    return success_response(
        data={
            "items": [asdict(i) for i in result.items],
            "total": result.total,
            "offset": result.offset,
            "limit": result.limit,
        }
    )


@router.post("/manual", summary="Record attendance manually")
async def manual_attendance_endpoint(
    body: ManualAttendanceRequest,
    user: Annotated[CurrentUser, Depends(require_permission(P.ATTENDANCE_UPDATE))],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
) -> ORJSONResponse:
    data = ManualAttendanceInput(
        employee_id=body.employee_id,
        work_date=body.work_date,
        check_in=body.check_in,
        check_out=body.check_out,
        status=body.status,
        remarks=body.remarks,
    )
    result = await create_manual_attendance(uow, user, data, ctx)
    return created_response(data=asdict(result), message="Manual attendance recorded.")


@router.patch("/{attendance_id}", summary="Update attendance record")
async def update_attendance_endpoint(
    attendance_id: str,
    body: UpdateAttendanceRequest,
    user: Annotated[CurrentUser, Depends(require_permission(P.ATTENDANCE_UPDATE))],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
) -> ORJSONResponse:
    data = UpdateAttendanceInput(
        check_in=body.check_in,
        check_out=body.check_out,
        status=body.status,
        remarks=body.remarks,
    )
    result = await update_attendance(uow, user, attendance_id, data, ctx)
    return success_response(data=asdict(result), message="Attendance updated.")
