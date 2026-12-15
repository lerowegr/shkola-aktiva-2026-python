"""Правила логина: чистый модуль для формы и сервера."""

from __future__ import annotations

LOGIN_MIN = 3
LOGIN_MAX = 32


def normalize_login(raw: str) -> str:
    return raw.strip().lower()


def login_problem(raw: str) -> str | None:
    value = normalize_login(raw)
    if not value:
        return "Придумайте логин."
    if len(value) < LOGIN_MIN:
        return f"Логин — от {LOGIN_MIN} знаков."
    if len(value) > LOGIN_MAX:
        return f"Логин — до {LOGIN_MAX} знаков."
    if not value[0].isascii() or not value[0].islower() or not value[0].isalpha():
        return "Логин начинается с латинской буквы."
    import re

    if not re.fullmatch(r"[a-z][a-z0-9_.]*", value):
        return "В логине — только латиница, цифры, «_» и «.»."
    if re.search(r"[._]{2}|[._]$", value):
        return "«_» и «.» не ставятся подряд и в конце."
    return None


def login_kind(raw: str) -> str:
    """«email» или «login»: что ввели в поле входа."""
    return "email" if "@" in raw else "login"
