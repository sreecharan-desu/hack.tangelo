"""Public root and health routes."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.core.config import get_settings
from app.core.responses import ORJSONResponse, success_response
from app.presentation.landing import render_landing_page

router = APIRouter(tags=["Status"])


def _wants_html(request: Request) -> bool:
    accept = request.headers.get("accept", "")
    if "application/json" in accept and "text/html" not in accept:
        return False
    return "text/html" in accept or accept in ("", "*/*")


@router.get("/", summary="Service status", response_model=None)
async def root(request: Request) -> HTMLResponse | ORJSONResponse:
    settings = get_settings()
    missing = settings.missing_runtime_settings()
    payload = {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "ok" if not missing else "unconfigured",
        "docs": "/docs" if settings.docs_enabled else None,
        "health": "/health",
        "api": "/api/v1",
        "database": "configured" if settings.database_configured else "missing",
        "redis": "configured" if settings.redis_configured else "optional",
    }
    if _wants_html(request):
        return HTMLResponse(render_landing_page(settings))
    message = (
        "Tangelo HR API is ready."
        if not missing
        else "Tangelo HR API is running, but required settings are missing."
    )
    return success_response(data=payload, message=message)


@router.get("/health", summary="Liveness check")
async def public_health() -> ORJSONResponse:
    settings = get_settings()
    missing = settings.missing_runtime_settings()
    return success_response(
        data={
            "status": "ok" if not missing else "unconfigured",
            "configured": not missing,
        },
        message="Service is running.",
    )
