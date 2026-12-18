"""Переходы Mini App: тест доступен до знакомства, кабинет — после него."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class EntryUser:
    is_staff: bool
    needs_profile: bool


def mini_app_site_path(user: EntryUser | None) -> str:
    if user is None or user.needs_profile:
        return "/"
    return "/staff" if user.is_staff else "/cabinet"


def mini_app_target(screen: object, to: object, user: EntryUser | None) -> str | None:
    """Прямые ссылки из уведомлений важнее выбора стартового экрана."""
    if (
        isinstance(to, str)
        and to.startswith("/")
        and not to.startswith("//")
        and not any(char == "\\" or ord(char) <= 32 for char in to)
        and not re.match(r"^/tg(?:[/?#]|$)", to)
    ):
        return to
    if screen == "test":
        return "/test"
    if screen == "site":
        return mini_app_site_path(user)
    return None


def test_next_action(user: EntryUser | None) -> dict[str, str]:
    if user is None:
        return {"href": "/", "label": "Перейти на сайт ША"}
    if user.is_staff:
        return {"href": "/staff", "label": "В кабинет организатора"}
    if user.needs_profile:
        return {"href": "/cabinet/welcome", "label": "Зарегистрироваться на ША"}
    return {"href": "/cabinet", "label": "В личный кабинет"}
