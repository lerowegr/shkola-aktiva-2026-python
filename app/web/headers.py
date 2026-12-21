"""HTTP-заголовки для страниц: noindex у приватных разделов."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

_PRIVATE_EXACT = frozenset({"/login", "/tg", "/cabinet", "/staff", "/invite"})
_PRIVATE_PREFIXES = ("/cabinet/", "/staff/", "/invite/")


def is_private_path(path: str) -> bool:
    return path in _PRIVATE_EXACT or path.startswith(_PRIVATE_PREFIXES)


class PrivateNoindexMiddleware(BaseHTTPMiddleware):
    """X-Robots-Tag: noindex для /cabinet/**, /staff/**, /login, /invite/**, /tg.

    Для `/` и `/test` заголовок не добавляется: в исходнике их индексировать
    можно.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        if is_private_path(request.url.path):
            response.headers["X-Robots-Tag"] = "noindex"
        return response
