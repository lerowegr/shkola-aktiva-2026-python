"""Правила перенаправлений страниц входа и кабинета кандидата.

Зеркало старого `app/middleware/auth.global.ts` и клиентского
`frontend/shared/auth.ts`: настоящая проверка прав остаётся на сервере в
каждом API-обработчике, здесь только выбор, какую страницу показать.
"""

from __future__ import annotations

from typing import Protocol


class GuardUser(Protocol):
    is_staff: bool
    needs_profile: bool
    must_change_password: bool


def needs_user(path: str) -> bool:
    return path == "/test" or path.startswith("/cabinet") or path.startswith("/staff")


def home_for(user: GuardUser | None) -> str:
    return "/staff" if user is not None and user.is_staff else "/cabinet"


def auth_redirect(path: str, full_path: str, user: GuardUser | None) -> str | None:
    """Куда перенаправить до показа страницы, или None — показываем как есть."""
    if not needs_user(path):
        return None
    if user is not None and user.must_change_password:
        return "/password"
    if user is None:
        return f"/login?from={_quote(full_path)}"
    if path.startswith("/staff") and not user.is_staff:
        return "/cabinet"
    if path.startswith("/cabinet") and path != "/cabinet/welcome" and user.needs_profile:
        return f"/cabinet/welcome?next={_quote(full_path)}"
    return None


def login_redirect(user: GuardUser | None) -> str | None:
    """Уже вошедшего со страницы /login ведём в его кабинет."""
    return home_for(user) if user is not None else None


def _quote(value: str) -> str:
    # encodeURIComponent: пробелы → %20, «/» → %2F, кириллица — UTF-8 %XX.
    from urllib.parse import quote

    return quote(value, safe="-_.!~*'()")
