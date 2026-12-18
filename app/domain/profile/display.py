"""Публичное имя для рейтинга: ник или обезличенный код.

Чистый модуль для сервера и страниц. Порядок и число регистраций наружу не
выходят: код не обратим и не упорядочен.
"""

from __future__ import annotations

import re

NICKNAME_MIN = 3
NICKNAME_MAX = 20
NICKNAME_RE = re.compile(r"^[A-Za-zА-Яа-яЁё0-9_]+$")

RESERVED = {
    word.lower()
    for word in (
        "admin",
        "админ",
        "администратор",
        "организатор",
        "организаторы",
        "master",
        "support",
        "поддержка",
        "sha",
        "ша",
        "moderator",
        "модератор",
    )
}

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def normalize_nickname(nickname: str) -> str:
    return nickname.strip().lower()


def nickname_error(nickname: str) -> str | None:
    trimmed = nickname.strip()
    if not trimmed:
        return "Придумайте ник."
    if not (NICKNAME_MIN <= len(trimmed) <= NICKNAME_MAX):
        return f"Ник — от {NICKNAME_MIN} до {NICKNAME_MAX} символов."
    if not NICKNAME_RE.fullmatch(trimmed):
        return "Только буквы, цифры и подчёркивание."
    if trimmed.lower() in RESERVED:
        return "Этот ник занят организаторами."
    return None


def fallback_code(seq: int) -> str:
    """4 символа из порядкового номера; порядок не читается."""
    value = ((seq * 2654435761) & 0xFFFFFFFF) ^ 0x9E3779B9
    value &= 0xFFFFFFFF
    code = ""
    for _ in range(4):
        code += ALPHABET[value % len(ALPHABET)]
        value //= len(ALPHABET)
    return code


def display_name(user: object) -> str:
    nickname = getattr(user, "nickname", None)
    if nickname:
        return str(nickname)
    return f"Игрок {fallback_code(int(getattr(user, 'seq', 0)))}"


def avatar_letters(name: str) -> str:
    return "".join(list(name.strip())[:2]).upper()
