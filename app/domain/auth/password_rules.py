"""Что считается годным паролем. Чистый модуль без криптографии."""

from __future__ import annotations

import unicodedata

MIN_LENGTH = 8
MAX_LENGTH = 128

OBVIOUS = (
    "password",
    "пароль",
    "qwerty",
    "йцукен",
    "123456",
    "12345678",
    "123456789",
    "1234567890",
    "11111111",
    "00000000",
    "iloveyou",
    "admin123",
    "qwerty123",
    "qwertyuiop",
    "abc12345",
    "password1",
    "welcome1",
    "shkola",
    "школа",
    "sha2026",
)


def password_problem(plain: str, context: dict[str, str | None] | None = None) -> str | None:
    context = context or {}
    value = unicodedata.normalize("NFKC", plain)

    if len(value) < MIN_LENGTH:
        return f"Пароль короче {MIN_LENGTH} знаков — такой подбирают за минуты."
    if len(value) > MAX_LENGTH:
        return f"Пароль длиннее {MAX_LENGTH} знаков сайт не примет."
    if not value.strip():
        return "Пароль из одних пробелов не годится."

    lower = value.lower()
    if any(lower == item or lower.startswith(item) for item in OBVIOUS):
        return "Такой пароль стоит первым в любом списке для подбора. Придумайте другой."
    if len(set(value)) <= 2:
        return "В пароле всего один-два разных знака. Так не пойдёт."

    email = context.get("email")
    local = email.split("@")[0].lower() if email else None
    if local and len(local) >= 3 and local in lower:
        return "Пароль повторяет вашу почту — его угадают с первой попытки."
    return None
