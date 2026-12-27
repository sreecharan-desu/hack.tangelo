"""Standardised API response helpers.

Success envelope:  {"success": true,  "data": ..., "message": "..."}
Error   envelope:  {"success": false, "error": {"code": "...", "message": "..."}}
"""

from __future__ import annotations

from typing import Any

from fastapi.encoders import jsonable_encoder
from starlette.responses import JSONResponse


class APIResponse(JSONResponse):
    """JSON response that also accepts datetimes, UUIDs, decimals and enums."""

    def render(self, content: Any) -> bytes:
        return super().render(jsonable_encoder(content))


def success_response(
    data: Any = None,
    message: str = "OK",
    status_code: int = 200,
) -> APIResponse:
    return APIResponse(
        content={"success": True, "data": data, "message": message},
        status_code=status_code,
    )


def created_response(data: Any = None, message: str = "Created") -> APIResponse:
    return success_response(data=data, message=message, status_code=201)


def no_content_response() -> APIResponse:
    return APIResponse(content=None, status_code=204)


def error_response(
    code: str,
    message: str,
    status_code: int = 400,
) -> APIResponse:
    return APIResponse(
        content={
            "success": False,
            "error": {"code": code, "message": message},
        },
        status_code=status_code,
    )
