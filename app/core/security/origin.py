"""Проверка Origin для запросов, меняющих данные.

Cookie на https стоит SameSite=None (иначе не доезжает в Mini App во фрейме
Telegram), поэтому защиту от подделки запросов с чужих сайтов держит эта
проверка. Нет заголовка Origin — запрос не из браузера; «null» — песочница
или data:, точно не мы.
"""

from __future__ import annotations

from collections.abc import Sequence
from urllib.parse import urlsplit


def host_of(value: str) -> str:
    if "://" not in value:
        return value
    try:
        return urlsplit(value).netloc
    except ValueError:
        return value


def is_trusted_origin(origin: str | None, allowed_hosts: Sequence[str | None]) -> bool:
    if not origin:
        return True
    if origin == "null":
        return False
    try:
        host = urlsplit(origin).netloc
    except ValueError:
        return False
    return any(allowed and host_of(allowed) == host for allowed in allowed_hosts)
