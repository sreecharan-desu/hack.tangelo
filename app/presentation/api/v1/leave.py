"""Leave endpoints – /api/v1/leaves/*."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.application.common.access import (
    can_access_employee,
    has_org_wide_hr_access,
    require_actor_employee,
)
from app.application.leave.use_cases import (
    ApplyLeaveInput,
    apply_leave,
    approve_leave,
    cancel_leave,
    get_leave,
    get_my_balances,
    list_leave_types,
    list_leaves,
    reject_leave,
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
from app.presentation.schemas.leave import (
    ApplyLeaveRequest,
    RejectLeaveRequest,
    ReviewLeaveRequest,
)

router = APIRouter(prefix="/leaves", tags=["Leave"])


@router.post("", summary="Submit a leave request")
async def apply_leave_endpoint(
    body: ApplyLeaveRequest,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
) -> ORJSONResponse:
    employee = await require_actor_employee(user, uow)
    data = ApplyLeaveInput(
        employee_id=employee.id,
        leave_type_id=body.leave_type_id,
        start_date=body.start_date.isoformat(),
        end_date=body.end_date.isoformat(),
        days=body.days,
        reason=body.reason,
    )
    result = await apply_leave(uow, user, data, ctx)
    return created_response(data=asdict(result), message="Leave request submitted.")


@router.get("", summary="List leave requests")
async def list_leaves_endpoint(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
    employee_id: str | None = Query(None),
    status: str | None = Query(None),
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
                raise ForbiddenError("You can only view your own leave requests.")

    result = await list_leaves(
        uow, employee_id=scoped_employee_id, status=status, offset=offset, limit=limit
    )
    return success_response(
        data={
            "items": [asdict(i) for i in result.items],
            "total": result.total,
            "offset": result.offset,
            "limit": result.limit,
        }
    )


@router.get("/balances/me", summary="Current user leave balances")
async def my_balances_endpoint(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
    year: int = Query(default_factory=lambda: date.today().year),
) -> ORJSONResponse:
    employee = await require_actor_employee(user, uow)
    balances = await get_my_balances(uow, employee.id, year)
    return success_response(data=[asdict(b) for b in balances])


@router.get("/{leave_id}", summary="Get leave request")
async def get_leave_endpoint(
    leave_id: str,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
) -> ORJSONResponse:
    result = await get_leave(uow, leave_id)
    employee = await uow.employees.get_by_id(result.employee_id)
    if employee is None:
        raise NotFoundError("Leave request not found.")
    if not await can_access_employee(user, employee, uow):
        raise ForbiddenError("You can only view your own leave requests.")
    return success_response(data=asdict(result))


@router.post("/{leave_id}/approve", summary="Approve leave request")
async def approve_leave_endpoint(
    leave_id: str,
    user: Annotated[CurrentUser, Depends(require_permission(P.LEAVE_APPROVE))],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    body: ReviewLeaveRequest | None = None,
) -> ORJSONResponse:
    comment = body.comment if body else None
    result = await approve_leave(uow, user, leave_id, ctx, comment=comment)
    return success_response(data=asdict(result), message="Leave request approved.")


@router.post("/{leave_id}/reject", summary="Reject leave request")
async def reject_leave_endpoint(
    leave_id: str,
    body: RejectLeaveRequest,
    user: Annotated[CurrentUser, Depends(require_permission(P.LEAVE_REJECT))],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
) -> ORJSONResponse:
    result = await reject_leave(uow, user, leave_id, body.reason, ctx)
    return success_response(data=asdict(result), message="Leave request rejected.")


@router.post("/{leave_id}/cancel", summary="Cancel leave request")
async def cancel_leave_endpoint(
    leave_id: str,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
) -> ORJSONResponse:
    result = await cancel_leave(uow, user, leave_id, ctx)
    return success_response(data=asdict(result), message="Leave request cancelled.")


# ── Leave types (read-only) ─────────────────────────────────────────

leave_types_router = APIRouter(prefix="/leave-types", tags=["Leave"])


@leave_types_router.get("", summary="List leave types")
async def list_leave_types_endpoint(
    _user: Annotated[CurrentUser, Depends(get_current_user)],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
) -> ORJSONResponse:
    types = await list_leave_types(uow)
    return success_response(data=[asdict(t) for t in types])
