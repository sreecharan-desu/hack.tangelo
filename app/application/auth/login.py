"""Login use case – verify credentials, issue tokens."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.application.auth.throttle import login_failed, login_locked, login_succeeded
from app.core.config import get_settings
from app.core.exceptions import AuthError, RateLimitError, ServiceUnavailableError
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_refresh_token,
    verify_password,
)
from app.domain.users.enums import UserStatus
from app.infrastructure.cache.redis import LockoutStoreUnavailableError
from app.infrastructure.database.models.user import RefreshToken
from app.infrastructure.database.uow import SqlAlchemyUnitOfWork


@dataclass(frozen=True, slots=True)
class LoginResult:
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = 0
    user_id: str = ""
    email: str = ""
    roles: list[str] | None = None


async def login(
    email: str,
    password: str,
    ip: str,
    user_agent: str,
    uow: SqlAlchemyUnitOfWork,
) -> LoginResult:
    """Authenticate user with email + password and return token pair."""
    try:
        if await login_locked(email, ip, uow):
            raise RateLimitError("Too many login attempts. Try again in 15 minutes.")
    except LockoutStoreUnavailableError as exc:
        raise ServiceUnavailableError("Login lockout is unavailable.") from exc

    user = await uow.users.get_by_email(email)
    # Password hashing is CPU-bound; keep it off the event loop.
    if user is None or not await asyncio.to_thread(verify_password, password, user.password_hash):
        try:
            await login_failed(email, ip, uow)
        except LockoutStoreUnavailableError as exc:
            raise ServiceUnavailableError("Login lockout is unavailable.") from exc
        raise AuthError("Invalid email or password.")

    if user.status == UserStatus.LOCKED:
        raise AuthError("Account is locked. Contact your administrator.")

    if user.status != UserStatus.ACTIVE:
        raise AuthError("Account is not active.")

    settings = get_settings()
    role_names = [r.name for r in user.roles]

    access_token = create_access_token(
        subject=user.id,
        extra={"email": user.email, "roles": role_names},
    )

    raw_refresh = generate_refresh_token()
    family_id = str(uuid.uuid4())
    refresh_row = RefreshToken(
        token_hash=hash_refresh_token(raw_refresh),
        user_id=user.id,
        family_id=family_id,
        expires_at=datetime.now(UTC) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    await uow.refresh_tokens.create(refresh_row)
    user_id, user_email = user.id, user.email
    await uow.commit()

    try:
        await login_succeeded(email, ip, uow)
    except LockoutStoreUnavailableError as exc:
        raise ServiceUnavailableError("Login lockout is unavailable.") from exc

    return LoginResult(
        access_token=access_token,
        refresh_token=raw_refresh,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user_id=user_id,
        email=user_email,
        roles=role_names,
    )
