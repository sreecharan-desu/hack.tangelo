"""Verify OTP use case – validates the OTP and returns a short-lived reset token."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.application.auth.reset_tokens import (
    RESET_TOKEN_TTL_MINUTES,
    is_usable,
    token_digest,
)
from app.application.auth.throttle import otp_failed, otp_locked, otp_succeeded
from app.core.exceptions import AuthError, ServiceUnavailableError
from app.infrastructure.cache.redis import LockoutStoreUnavailableError
from app.infrastructure.database.models.user import PasswordResetToken
from app.infrastructure.database.uow import SqlAlchemyUnitOfWork

_INVALID = "Invalid or expired OTP."


@dataclass(frozen=True, slots=True)
class VerifyOTPResult:
    reset_token: str
    message: str = "OTP verified successfully."


async def verify_otp(
    email: str,
    otp: str,
    uow: SqlAlchemyUnitOfWork,
) -> VerifyOTPResult:
    """Consume a valid OTP and issue a single-use reset token bound to the user."""
    try:
        locked = await otp_locked(email, uow)
    except LockoutStoreUnavailableError as exc:
        raise ServiceUnavailableError("Code verification is unavailable.") from exc
    if locked:
        raise AuthError("Too many attempts. Request a new code later.")

    user = await uow.users.get_by_email(email)
    if user is None:
        await otp_failed(email, uow)
        raise AuthError(_INVALID)

    expected = token_digest("otp", user.id, otp)
    token = await uow.password_resets.get_by_token_hash_for_update(expected)
    if not is_usable(token, user_id=user.id, expected_digest=expected):
        await otp_failed(email, uow)
        raise AuthError(_INVALID)
    assert token is not None
    if not await uow.password_resets.mark_used(token.id):
        await otp_failed(email, uow)
        raise AuthError(_INVALID)

    reset_token = secrets.token_urlsafe(48)
    await uow.password_resets.create(
        PasswordResetToken(
            token_hash=token_digest("reset", user.id, reset_token),
            user_id=user.id,
            expires_at=datetime.now(UTC) + timedelta(minutes=RESET_TOKEN_TTL_MINUTES),
        )
    )
    await uow.commit()
    await otp_succeeded(email, uow)
    return VerifyOTPResult(reset_token=reset_token)
