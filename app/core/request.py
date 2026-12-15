"""IP и браузер запроса.

Прокси-заголовкам верим только от доверенного прокси: иначе клиент подделает
X-Forwarded-For и попадёт в журнал чужим адресом.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

from fastapi import Request


def _is_trusted(address: str | None, trusted: list[str]) -> bool:
    if not address:
        return False
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    for item in trusted:
        try:
            if ip in ipaddress.ip_network(item, strict=False):
                return True
        except ValueError:
            if address == item:
                return True
    return False


def forwarded_host(request: Request, trusted: list[str] | None = None) -> str | None:
    """Host с учётом X-Forwarded-Host только от доверенного прокси."""
    direct = request.client.host if request.client else None
    if _is_trusted(direct, trusted or []):
        return request.headers.get("x-forwarded-host") or request.headers.get("host")
    return request.headers.get("host")


def client_ip(request: Request, trusted: list[str] | None = None) -> str | None:
    direct = request.client.host if request.client else None
    if _is_trusted(direct, trusted or []):
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return direct


@dataclass(frozen=True)
class RequestMeta:
    ip: str | None
    user_agent: str | None


def request_meta(request: Request, trusted: list[str] | None = None) -> RequestMeta:
    return RequestMeta(ip=client_ip(request, trusted), user_agent=request.headers.get("user-agent"))
