"""Vercel Python entrypoint re-exporting the FastAPI application.

If application import fails, the function still responds with a configuration
error instead of crashing the deployment.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

ASGIApp = Callable[
    [dict[str, Any], Callable[..., Awaitable[Any]], Callable[..., Awaitable[None]]],
    Awaitable[None],
]


def _fallback_app(detail: str) -> ASGIApp:
    body = json.dumps(
        {
            "success": False,
            "error": {
                "code": "CONFIGURATION_ERROR",
                "message": detail,
            },
        }
    ).encode()

    async def app(
        scope: dict[str, Any],
        receive: Callable[..., Awaitable[Any]],
        send: Callable[..., Awaitable[None]],
    ) -> None:
        if scope["type"] != "http":
            return
        await send(
            {
                "type": "http.response.start",
                "status": 503,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    return app


try:
    from app.main import app
except Exception:
    app = _fallback_app(
        "The API could not start. Set DATABASE_URL and JWT_SECRET_KEY in the "
        "Vercel project environment, then redeploy."
    )

__all__ = ["app"]
