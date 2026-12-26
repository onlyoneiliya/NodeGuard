"""Optional secret URL prefix for the whole panel.

Setting ``NODEGUARD_BASE_PATH=/secret-panel`` makes NodeGuard reachable only
under ``/secret-panel/...``.  Every other path (UI, assets, API, agent
endpoints) gets a plain 404 without ever reaching the application, which adds
a layer of obscurity in front of the login page.
"""

from __future__ import annotations

import re
from typing import Any, Callable

_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._~-]{0,63}$")
_NOT_FOUND_BODY = b"Not Found"
_MAX_PATH_LEN = 160


def normalize_base_path(value: str | None) -> str:
    """Return "" for root, or a canonical ``/seg/seg`` prefix (no trailing slash).

    Raises ValueError for unsafe or malformed paths.
    """
    raw = (value or "").strip()
    if not raw or raw == "/":
        return ""
    segments = [s for s in raw.split("/") if s]
    if not segments:
        return ""
    for segment in segments:
        if segment in (".", "..") or not _SEGMENT_RE.fullmatch(segment):
            raise ValueError(f"invalid base path segment: {segment!r}")
    result = "/" + "/".join(segments)
    if len(result) > _MAX_PATH_LEN:
        raise ValueError("base path is too long")
    return result


def base_path_from_scope(scope: dict) -> str:
    """The base path recorded by BasePathMiddleware for the current request."""
    state = scope.get("state") or {}
    return str(state.get("nodeguard_base_path") or "")


async def _send_plain(
    send: Callable,
    status: int,
    body: bytes,
    extra_headers: list[tuple[bytes, bytes]] | None = None,
) -> None:
    headers = list(extra_headers or [])
    headers.extend(
        [
            (b"content-type", b"text/plain; charset=utf-8"),
            (b"cache-control", b"no-store"),
            (b"x-content-type-options", b"nosniff"),
            (b"content-length", str(len(body)).encode("ascii")),
        ]
    )
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class BasePathMiddleware:
    """ASGI wrapper that only exposes the app below *base_path*."""

    def __init__(self, app: Any, base_path: str = "") -> None:
        self.app = app
        self.base_path = normalize_base_path(base_path)

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope.get("type") not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        bp = self.base_path
        if not bp:
            scope.setdefault("state", {})["nodeguard_base_path"] = ""
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path") or "")
        if path == bp:
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1000})
                return
            query = scope.get("query_string") or b""
            if isinstance(query, str):
                query = query.encode("latin-1")
            location = bp + "/"
            if query:
                location += "?" + query.decode("latin-1")
            await _send_plain(send, 307, b"", extra_headers=[(b"location", location.encode("latin-1"))])
            return

        if path.startswith(bp + "/"):
            child = dict(scope)
            child["path"] = path[len(bp):]
            raw = scope.get("raw_path")
            if isinstance(raw, bytes):
                prefix = bp.encode("latin-1")
                if raw.startswith(prefix):
                    child["raw_path"] = raw[len(prefix):]
            child.setdefault("state", {})["nodeguard_base_path"] = bp
            await self.app(child, receive, send)
            return

        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1000})
            return
        await _send_plain(send, 404, _NOT_FOUND_BODY)
