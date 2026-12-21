"""Background job handlers keyed by job type string."""

from __future__ import annotations

from typing import Any

import structlog
from sqlalchemy import select

import app.core.database as database
import app.infrastructure.email.smtp as smtp
from app.infrastructure.database.models.employee import Employee
from app.infrastructure.database.models.notification import Notification

logger = structlog.stdlib.get_logger(__name__)


async def handle_email_send(payload: dict[str, Any]) -> None:
    await smtp.send_email(
        to=payload["to"],
        subject=payload["subject"],
        body_text=payload["body_text"],
        body_html=payload.get("body_html"),
    )


async def handle_notification_create(payload: dict[str, Any]) -> None:
    """Persist an in-app notification from a background job."""
    async with database.async_session_factory() as session:
        notif = Notification(
            user_id=payload["user_id"],
            title=payload["title"],
            body=payload.get("body"),
            channel=payload.get("channel", "IN_APP"),
            link=payload.get("link"),
        )
        session.add(notif)
        await session.commit()
    await logger.ainfo("notification_created", user_id=payload["user_id"])


async def handle_leave_approved_notification(payload: dict[str, Any]) -> None:
    """Notify the employee that a leave request was approved."""
    employee_id = payload["employee_id"]
    async with database.async_session_factory() as session:
        result = await session.execute(select(Employee).where(Employee.id == employee_id))
        employee = result.scalars().first()
        if employee is None or not employee.user_id:
            await logger.awarning(
                "leave_notification_skipped",
                employee_id=employee_id,
                reason="employee missing or has no linked user",
            )
            return
        session.add(
            Notification(
                user_id=employee.user_id,
                title="Leave approved",
                body="Your leave request was approved.",
                link=f"/leaves/{payload['leave_request_id']}",
            )
        )
        await session.commit()
        user_id = employee.user_id
    await logger.ainfo("leave_approved_notification", user_id=user_id)


async def handle_sms_send(payload: dict[str, Any]) -> None:
    """SMS handler – no-op stub, logs the intent."""
    await logger.ainfo(
        "sms_stub",
        phone=payload.get("phone"),
        message=payload.get("message", "")[:80],
        note="SMS provider not integrated – logged only.",
    )


HANDLER_MAP: dict[str, Any] = {
    "email.send": handle_email_send,
    "notification.create": handle_notification_create,
    "leave.approved_notification": handle_leave_approved_notification,
    "sms.send": handle_sms_send,
}
