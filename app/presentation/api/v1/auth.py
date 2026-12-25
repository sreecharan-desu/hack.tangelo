"""Authentication endpoints – /api/v1/auth/*."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Cookie, Depends, Request, Response

from app.application.auth.forgot_password import forgot_password
from app.application.auth.login import login
from app.application.auth.logout import logout
from app.application.auth.me import get_me
from app.application.auth.refresh import rotate_refresh_token
from app.application.auth.reset_password import reset_password
from app.application.auth.verify_otp import verify_otp
from app.core.config import get_settings
from app.core.dependencies import (
    CurrentUser,
    RequestContext,
    get_current_user,
    get_request_context,
    get_uow,
)
from app.core.exceptions import AuthError, ForbiddenError
from app.core.responses import ORJSONResponse, success_response
from app.infrastructure.database.uow import SqlAlchemyUnitOfWork
from app.presentation.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    ResetPasswordRequest,
    VerifyOTPRequest,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])

_COOKIE_NAME = "hrmf_refresh"
_COOKIE_PATH = "/api/v1/auth"


def _cookie_samesite() -> Literal["lax"]:
    # SameSite=Lax is enough: CORS_ORIGINS is an explicit allowlist and the
    # documented browser clients share a site with the API (ports do not
    # create a cross-site cookie). Native clients send the refresh token in
    # the JSON body. SameSite=None is not required by the current CORS setup.
    return "lax"


def _set_refresh_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=settings.is_production,
        samesite=_cookie_samesite(),
        path=_COOKIE_PATH,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    )


def _delete_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=_COOKIE_NAME,
        httponly=True,
        secure=settings.is_production,
        samesite=_cookie_samesite(),
        path=_COOKIE_PATH,
    )


def _allowed_cookie_origins(request: Request) -> set[str]:
    settings = get_settings()
    allowed = {origin.rstrip("/") for origin in settings.CORS_ORIGINS}
    allowed.add(f"{request.url.scheme}://{request.url.netloc}")
    return allowed


def _require_cookie_origin(request: Request) -> None:
    """Reject cookie-authenticated state changes from an untrusted Origin."""
    origin = request.headers.get("origin")
    if origin is None:
        raise ForbiddenError("Missing Origin for cookie-authenticated request.")
    if origin.rstrip("/") not in _allowed_cookie_origins(request):
        raise ForbiddenError("Origin is not allowed for cookie-authenticated request.")


@router.post("/login", summary="Sign in")
async def login_endpoint(
    body: LoginRequest,
    response: Response,
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
) -> ORJSONResponse:
    result = await login(
        email=body.email,
        password=body.password,
        ip=ctx.ip,
        user_agent=ctx.user_agent,
        uow=uow,
    )
    out = success_response(
        data={
            "access_token": result.access_token,
            "refresh_token": result.refresh_token,
            "token_type": result.token_type,
            "expires_in": result.expires_in,
            "user_id": result.user_id,
            "email": result.email,
            "roles": result.roles,
        },
        message="Login successful.",
    )
    # set the cookie on the response we return; mutating the injected
    # `response` is discarded when an explicit Response is returned.
    _set_refresh_cookie(out, result.refresh_token)
    return out


@router.post("/refresh", summary="Refresh access token")
async def refresh_endpoint(
    request: Request,
    response: Response,
    body: LogoutRequest | None = None,
    hrmf_refresh: Annotated[str | None, Cookie()] = None,
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)] = None,  # type: ignore[assignment]
) -> ORJSONResponse:
    body_token = body.refresh_token if body and body.refresh_token else None
    raw_token = body_token or hrmf_refresh
    if not raw_token:
        raise AuthError("No refresh token provided.")
    if body_token is None:
        _require_cookie_origin(request)

    result = await rotate_refresh_token(raw_token, uow)
    out = success_response(
        data={
            "access_token": result.access_token,
            "refresh_token": result.refresh_token,
            "token_type": result.token_type,
            "expires_in": result.expires_in,
        },
        message="Token refreshed.",
    )
    _set_refresh_cookie(out, result.refresh_token)
    return out


@router.post("/logout", summary="Sign out")
async def logout_endpoint(
    request: Request,
    response: Response,
    body: LogoutRequest | None = None,
    hrmf_refresh: Annotated[str | None, Cookie()] = None,
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)] = None,  # type: ignore[assignment]
) -> ORJSONResponse:
    body_token = body.refresh_token if body and body.refresh_token else None
    raw_token = body_token or hrmf_refresh
    if not raw_token:
        raise AuthError("No refresh token provided.")
    if body_token is None:
        _require_cookie_origin(request)

    await logout(raw_token, uow)
    out = success_response(message="Logged out successfully.")
    _delete_refresh_cookie(out)
    return out


@router.post("/forgot-password", summary="Request a password-reset code")
async def forgot_password_endpoint(
    body: ForgotPasswordRequest,
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
) -> ORJSONResponse:
    await forgot_password(email=body.email, uow=uow)
    return success_response(
        message="If the email is registered, a password reset OTP has been sent."
    )


@router.post("/verify-otp", summary="Verify a password-reset code")
async def verify_otp_endpoint(
    body: VerifyOTPRequest,
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
) -> ORJSONResponse:
    result = await verify_otp(email=body.email, otp=body.otp, uow=uow)
    return success_response(
        data={"reset_token": result.reset_token},
        message=result.message,
    )


@router.post("/reset-password", summary="Set a new password")
async def reset_password_endpoint(
    body: ResetPasswordRequest,
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
) -> ORJSONResponse:
    await reset_password(
        email=body.email,
        reset_token=body.reset_token,
        new_password=body.new_password,
        uow=uow,
    )
    return success_response(message="Password has been reset. Please log in again.")


@router.get("/me", summary="Current user")
async def me_endpoint(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)],
) -> ORJSONResponse:
    result = await get_me(user_id=user.id, uow=uow)
    return success_response(
        data={
            "id": result.id,
            "email": result.email,
            "status": result.status,
            "roles": result.roles,
            "permissions": result.permissions,
        }
    )
