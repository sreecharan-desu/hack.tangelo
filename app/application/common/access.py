"""Resource-level access helpers for employee-scoped records."""

from __future__ import annotations

from app.core.dependencies import CurrentUser
from app.core.exceptions import ForbiddenError, NotFoundError
from app.core.permissions import P, Role
from app.infrastructure.database.models.employee import Employee
from app.infrastructure.database.uow import SqlAlchemyUnitOfWork

ORG_WIDE_ROLES: frozenset[str] = frozenset(
    {
        Role.SUPER_ADMIN,
        Role.HR_ADMIN,
        Role.HR_MANAGER,
        Role.HR_EXECUTIVE,
    }
)


def has_org_wide_hr_access(actor: CurrentUser) -> bool:
    """True when the actor's role can see organisation-wide HR records."""
    return bool(ORG_WIDE_ROLES.intersection(actor.roles))


async def get_actor_employee(
    actor: CurrentUser,
    uow: SqlAlchemyUnitOfWork,
) -> Employee | None:
    """Return the employee row linked to the current user, if any."""
    return await uow.employees.get_by_user_id(actor.id)


async def require_actor_employee(
    actor: CurrentUser,
    uow: SqlAlchemyUnitOfWork,
) -> Employee:
    """Return the linked employee row or raise if the account has none."""
    employee = await get_actor_employee(actor, uow)
    if employee is None:
        raise NotFoundError("No employee profile is linked to this account.")
    return employee


async def can_access_employee(
    actor: CurrentUser,
    employee: Employee,
    uow: SqlAlchemyUnitOfWork,
) -> bool:
    """HR can access any employee; others can access self or direct reports."""
    if has_org_wide_hr_access(actor):
        return True
    if employee.user_id is not None and employee.user_id == actor.id:
        return True
    actor_employee = await get_actor_employee(actor, uow)
    return bool(actor_employee and employee.manager_id == actor_employee.id)


async def require_employee_access(
    actor: CurrentUser,
    employee: Employee,
    uow: SqlAlchemyUnitOfWork,
) -> None:
    if not await can_access_employee(actor, employee, uow):
        raise ForbiddenError("You do not have access to this employee record.")


async def resolve_attendance_employee_id(
    actor: CurrentUser,
    uow: SqlAlchemyUnitOfWork,
    employee_id: str | None,
) -> str:
    """Resolve the employee id for check-in/out.

    Self-service uses the linked employee profile. Acting on another employee
    requires attendance.update.
    """
    if employee_id is None:
        employee = await require_actor_employee(actor, uow)
        return employee.id

    target = await uow.employees.get_by_id(employee_id)
    if target is None:
        raise NotFoundError("Employee not found.")

    actor_employee = await get_actor_employee(actor, uow)
    if actor_employee is not None and actor_employee.id == target.id:
        return target.id
    if P.ATTENDANCE_UPDATE in actor.permissions:
        return target.id
    raise ForbiddenError("You can only record attendance for yourself.")
