"""Client IP resolution must ignore X-Forwarded-For unless the peer is trusted."""

from __future__ import annotations

from starlette.requests import Request

from app.core.dependencies import resolve_client_ip


def _request(peer: str, forwarded: str | None = None) -> Request:
    headers: list[tuple[bytes, bytes]] = []
    if forwarded is not None:
        headers.append((b"x-forwarded-for", forwarded.encode()))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/v1/auth/login",
        "raw_path": b"/api/v1/auth/login",
        "query_string": b"",
        "headers": headers,
        "client": (peer, 12345),
        "server": ("test", 80),
    }
    return Request(scope)


def test_untrusted_peer_ignores_spoofed_forwarded_for():
    request = _request("203.0.113.10", "198.51.100.1, 192.0.2.9")
    assert resolve_client_ip(request, trusted_proxies=[]) == "203.0.113.10"
    assert resolve_client_ip(request, trusted_proxies=["10.0.0.1"]) == "203.0.113.10"


def test_empty_trusted_proxies_uses_tcp_peer_with_or_without_header():
    bare = _request("127.0.0.1")
    spoofed = _request("127.0.0.1", "198.51.100.1")
    assert resolve_client_ip(bare, trusted_proxies=[]) == "127.0.0.1"
    assert resolve_client_ip(spoofed, trusted_proxies=[]) == "127.0.0.1"


def test_trusted_proxy_uses_rightmost_untrusted_hop():
    request = _request("10.0.0.1", "198.51.100.1, 192.0.2.9")
    assert resolve_client_ip(request, trusted_proxies=["10.0.0.1"]) == "192.0.2.9"


def test_trusted_proxy_without_header_uses_peer():
    request = _request("10.0.0.1")
    assert resolve_client_ip(request, trusted_proxies=["10.0.0.1"]) == "10.0.0.1"
