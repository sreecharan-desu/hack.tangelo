"""Keep the real TCP peer when the app is served by uvicorn.

Default uvicorn installs ProxyHeadersMiddleware and trusts 127.0.0.1, which
rewrites ``scope["client"]`` from X-Forwarded-For before the application runs.
Login lockout needs the original peer unless TRUSTED_PROXIES lists it, so this
module replaces that rewrite with a pass-through. The application then applies
TRUSTED_PROXIES itself.
"""

from __future__ import annotations

from typing import Any


class PreserveTcpPeerMiddleware:
    """ASGI wrapper that leaves ``scope["client"]`` as the TCP peer."""

    def __init__(self, app: Any, trusted_hosts: Any = None) -> None:
        self.app = app
        self.trusted_hosts = trusted_hosts

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        await self.app(scope, receive, send)


def disable_uvicorn_client_rewrite() -> None:
    """Stop uvicorn from replacing the TCP peer with X-Forwarded-For."""
    try:
        import uvicorn.config as uvicorn_config
    except ImportError:
        return
    replacement: Any = PreserveTcpPeerMiddleware
    uvicorn_config.ProxyHeadersMiddleware = replacement  # type: ignore[attr-defined]
