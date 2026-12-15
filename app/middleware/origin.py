"""Middleware проверки Origin.

Стоит middleware, а не обёртка действия: загрузки файлов идут мимо
defineAction, а забыть проверку в multipart-обработчике легко. Здесь она
покрывает все небезопасные методы разом.
"""

from __future__ import annotations

from fastapi import Request

from app.core.config import Settings
from app.core.request import forwarded_host
from app.core.security.origin import is_trusted_origin

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def origin_allowed(request: Request, settings: Settings) -> bool:
    if request.method in SAFE_METHODS:
        return True
    allowed = [settings.app_url, forwarded_host(request, settings.trusted_proxy_list)]
    return is_trusted_origin(request.headers.get("origin"), allowed)
