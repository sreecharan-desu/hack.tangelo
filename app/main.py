"""Tangelo application factory and ASGI entry-point."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from app.core.config import get_settings
from app.core.database import DatabaseNotConfiguredError, dispose_engine
from app.core.exceptions import AppError
from app.core.logging import setup_logging
from app.core.middleware import RequestIDMiddleware, TimingMiddleware
from app.core.responses import ORJSONResponse, error_response
from app.core.uvicorn_proxy import disable_uvicorn_client_rewrite
from app.infrastructure.cache.redis import close_redis
from app.presentation.api.internal.admin import router as admin_router
from app.presentation.api.internal.health import router as health_router
from app.presentation.api.internal.jobs import router as jobs_router
from app.presentation.api.internal.ready import router as ready_router
from app.presentation.api.status import router as status_router
from app.presentation.api.v1.attendance import router as attendance_router
from app.presentation.api.v1.audit import router as audit_router
from app.presentation.api.v1.auth import router as auth_router
from app.presentation.api.v1.departments import router as departments_router
from app.presentation.api.v1.documents import router as documents_router
from app.presentation.api.v1.employees import router as employees_router
from app.presentation.api.v1.leave import leave_types_router
from app.presentation.api.v1.leave import router as leave_router
from app.presentation.api.v1.notifications import router as notifications_router
from app.presentation.api.v1.performance import router as performance_router
from app.presentation.api.v1.recruitment import (
    applications_router as recruitment_applications_router,
)
from app.presentation.api.v1.recruitment import (
    interviews_router as recruitment_interviews_router,
)
from app.presentation.api.v1.recruitment import (
    jobs_router as recruitment_jobs_router,
)
from app.presentation.api.v1.reports import router as reports_router
from app.presentation.api.v1.users import router as users_router

# Uvicorn imports this module, then wraps the app with ProxyHeadersMiddleware.
# Disable that rewrite here so request.client remains the real TCP peer.
disable_uvicorn_client_rewrite()

logger = structlog.stdlib.get_logger("unhandled")

_OPENAPI_TAGS = [
    {"name": "Status", "description": "Service landing page and liveness."},
    {"name": "Authentication", "description": "Login, token refresh, and password reset."},
    {"name": "Users", "description": "Account administration and role assignment."},
    {"name": "Employees", "description": "Employee directory and nested records."},
    {"name": "Departments", "description": "Organisation structure."},
    {"name": "Attendance", "description": "Check-in, check-out, and attendance records."},
    {"name": "Leave", "description": "Leave requests, balances, and leave types."},
    {"name": "Documents", "description": "Presigned uploads and document metadata."},
    {"name": "Notifications", "description": "In-app notifications for the signed-in user."},
    {"name": "Audit", "description": "Audit log of sensitive actions."},
    {"name": "Recruitment", "description": "Jobs, applications, interviews, and feedback."},
    {"name": "Performance", "description": "Review cycles and performance reviews."},
    {"name": "Reports", "description": "Headcount, attendance, and leave summaries."},
]

_PUBLIC_UNCONFIGURED_PATHS = frozenset(
    {
        "/",
        "/health",
        "/docs",
        "/redoc",
        "/openapi.json",
        "/docs/oauth2-redirect",
        "/internal/health",
        "/favicon.ico",
    }
)


class ConfigurationGuardMiddleware(BaseHTTPMiddleware):
    """Return a clear 503 when required runtime settings are missing."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        settings = get_settings()
        missing = settings.missing_runtime_settings()
        if missing and request.url.path not in _PUBLIC_UNCONFIGURED_PATHS:
            names = ", ".join(missing)
            return error_response(
                code="CONFIGURATION_ERROR",
                message=(
                    f"The API is not fully configured. Set {names} in the environment and retry."
                ),
                status_code=503,
            )
        return await call_next(request)


@asynccontextmanager
async def lifespan(_application: FastAPI) -> AsyncIterator[None]:
    yield
    await close_redis()
    await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()

    setup_logging(
        json=settings.is_production,
        level="INFO" if settings.is_production else "DEBUG",
    )

    show_docs = settings.docs_enabled

    application = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=(
            "Tangelo is an HR API for authentication, employees, departments, "
            "attendance, leave, documents, recruitment, performance, and reports. "
            "Business routes are under `/api/v1`. Successful responses use a "
            "`success` envelope; errors return a stable `code` and `message`."
        ),
        docs_url="/docs" if show_docs else None,
        redoc_url="/redoc" if show_docs else None,
        openapi_url="/openapi.json" if show_docs else None,
        default_response_class=ORJSONResponse,
        lifespan=lifespan,
        openapi_tags=_OPENAPI_TAGS,
    )

    # Middleware order: last added runs first.
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.add_middleware(TimingMiddleware)
    application.add_middleware(RequestIDMiddleware)
    application.add_middleware(ConfigurationGuardMiddleware)

    @application.exception_handler(AppError)
    async def _app_error_handler(request: Request, exc: AppError) -> ORJSONResponse:
        return error_response(
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
        )

    @application.exception_handler(DatabaseNotConfiguredError)
    async def _database_missing_handler(
        request: Request, exc: DatabaseNotConfiguredError
    ) -> ORJSONResponse:
        return error_response(
            code="CONFIGURATION_ERROR",
            message=str(exc),
            status_code=503,
        )

    @application.exception_handler(RequestValidationError)
    async def _validation_error_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> ORJSONResponse:
        if settings.is_production:
            return error_response(
                code="VALIDATION_ERROR",
                message="Request validation failed.",
                status_code=422,
            )
        details = []
        for err in exc.errors():
            loc = err.get("loc", ())
            field = (
                ".".join(str(p) for p in loc[1:])
                if len(loc) > 1
                else str(loc[0])
                if loc
                else "unknown"
            )
            details.append({"field": field, "message": err.get("msg", "")})
        return ORJSONResponse(
            content={
                "success": False,
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed.",
                    "details": details,
                },
            },
            status_code=422,
        )

    @application.exception_handler(Exception)
    async def _unhandled_error_handler(request: Request, exc: Exception) -> ORJSONResponse:
        await logger.aerror("unhandled_exception", exc_info=exc)
        message = "Internal server error." if settings.is_production else str(exc)
        return error_response(
            code="INTERNAL_ERROR",
            message=message,
            status_code=500,
        )

    application.include_router(status_router)
    application.include_router(health_router)
    application.include_router(jobs_router)
    application.include_router(ready_router)
    application.include_router(admin_router)
    application.include_router(auth_router, prefix="/api/v1")
    application.include_router(users_router, prefix="/api/v1")
    application.include_router(employees_router, prefix="/api/v1")
    application.include_router(departments_router, prefix="/api/v1")
    application.include_router(attendance_router, prefix="/api/v1")
    application.include_router(leave_router, prefix="/api/v1")
    application.include_router(leave_types_router, prefix="/api/v1")
    application.include_router(documents_router, prefix="/api/v1")
    application.include_router(notifications_router, prefix="/api/v1")
    application.include_router(audit_router, prefix="/api/v1")
    application.include_router(recruitment_jobs_router, prefix="/api/v1")
    application.include_router(recruitment_applications_router, prefix="/api/v1")
    application.include_router(recruitment_interviews_router, prefix="/api/v1")
    application.include_router(performance_router, prefix="/api/v1")
    application.include_router(reports_router, prefix="/api/v1")

    return application


app = create_app()
