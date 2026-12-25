"""Vercel Python entrypoint re-exporting the FastAPI application.

Vercel requires a FastAPI instance named ``app``. If application import fails,
this module still exports a FastAPI app that returns a configuration error
instead of crashing the deployment.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

try:
    from app.main import app
except Exception:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def _configuration_error(request: Request, call_next):
        del request, call_next
        return JSONResponse(
            status_code=503,
            content={
                "success": False,
                "error": {
                    "code": "CONFIGURATION_ERROR",
                    "message": (
                        "The API could not start. Set DATABASE_URL and "
                        "JWT_SECRET_KEY in the Vercel project environment, then redeploy."
                    ),
                },
            },
        )


__all__ = ["app"]
