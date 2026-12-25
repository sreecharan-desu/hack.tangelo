"""FastAPI dependencies – UoW, auth, permission checks, request context."""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import async_session_factory
from app.core.exceptions import AuthError, ForbiddenError
from app.core.permissions import ROLE_PERMISSIONS
from app.core.security import decode_access_token, secrets_equal
from app.domain.users.enums import UserStatus
from app.infrastructure.cache.redis import (
    cache_user_permissions,
    get_cached_permissions,
)
from app.infrastructure.database.uow import SqlAlchemyUnitOfWork

_bearer = HTTPBearer(auto_error=False)


# ── DB session (legacy compat) ───────────────────────────────────────


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async DB session and handle commit/rollback."""
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def get_app_settings() -> Settings:
    """Return the cached application settings singleton."""
    return get_settings()


# ── Unit of Work ─────────────────────────────────────────────────────


async def get_uow() -> AsyncGenerator[SqlAlchemyUnitOfWork, None]:
    """Yield a UoW scoped to the request."""
    async with SqlAlchemyUnitOfWork() as uow:
        yield uow


# ── Request context ──────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class RequestContext:
    ip: str
    user_agent: str
    request_id: str


def _forwarded_hops(request: Request) -> list[str]:
    forwarded = request.headers.get("X-Forwarded-For", "")
    return [hop.strip() for hop in forwarded.split(",") if hop.strip()]


def resolve_client_ip(request: Request, trusted_proxies: list[str] | None = None) -> str:
    """Return the client IP used for lockout and audit.

    X-Forwarded-For is ignored unless the direct TCP peer is a configured
    trusted proxy. When the peer is trusted, the rightmost untrusted hop is
    used so a client cannot prepend a spoofed address.

    When TRUSTED_PROXIES is empty, the lockout key is always the TCP peer.
    Adding or removing X-Forwarded-For must not select a different bucket.
    """
    peer = request.client.host if request.client else "unknown"
    trusted = set(
        trusted_proxies if trusted_proxies is not None else get_settings().TRUSTED_PROXIES
    )
    hops = _forwarded_hops(request)

    if not trusted or peer not in trusted:
        return peer

    if not hops:
        return peer
    for hop in reversed(hops):
        if hop not in trusted:
            return hop
    return hops[0]


async def get_request_context(request: Request) -> RequestContext:
    """Extract IP, User-Agent and X-Request-ID from the incoming request."""
    return RequestContext(
        ip=resolve_client_ip(request),
        user_agent=request.headers.get("User-Agent", ""),
        request_id=request.headers.get("X-Request-ID", uuid.uuid4().hex),
    )


# ── Current user (Bearer access token) ──────────────────────────────


@dataclass(frozen=True, slots=True)
class CurrentUser:
    id: str
    email: str
    roles: list[str]
    permissions: frozenset[str]


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)] = None,  # type: ignore[assignment]
) -> CurrentUser:
    """Decode the Bearer token, load the user, and return a ``CurrentUser``."""
    if credentials is None:
        raise AuthError("Missing authentication token.")
    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise AuthError("Invalid or expired token.") from exc

    user_id = payload.get("sub")
    if not user_id:
        raise AuthError("Token missing subject.")

    user = await uow.users.get_by_id(user_id)
    if user is None:
        raise AuthError("Invalid or expired token.")
    if user.status != UserStatus.ACTIVE:
        raise AuthError("Account is not active.")

    roles = [role.name for role in user.roles]

    cached = await get_cached_permissions(user.id)
    if cached is not None:
        perms = frozenset(cached)
    else:
        perm_set: set[str] = set()
        for role_name in roles:
            perm_set |= ROLE_PERMISSIONS.get(role_name, frozenset())
        perms = frozenset(perm_set)
        await cache_user_permissions(user.id, perm_set)

    return CurrentUser(
        id=user.id,
        email=user.email,
        roles=roles,
        permissions=perms,
    )


# ── Permission gate factory ─────────────────────────────────────────


def require_permission(code: str) -> Callable:
    """Return a FastAPI dependency that checks the user has *code* permission."""

    async def _check(
        user: Annotated[CurrentUser, Depends(get_current_user)],
    ) -> CurrentUser:
        if code not in user.permissions:
            raise ForbiddenError(f"Missing required permission: {code}")
        return user

    return _check


# ── Internal token guard ─────────────────────────────────────────────


async def require_internal_token(
    x_internal_token: Annotated[str | None, Header(alias="X-Internal-Token")] = None,
    settings: Settings = Depends(get_app_settings),
) -> None:
    """Validate the internal API token for protected internal routes."""
    if not settings.INTERNAL_API_TOKEN:
        raise AuthError("Internal API token not configured.")
    if not secrets_equal(x_internal_token, settings.INTERNAL_API_TOKEN):
        raise AuthError("Invalid internal API token.")
