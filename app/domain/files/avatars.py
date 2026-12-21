"""Сервис аватаров: проверка и квадрат 256 webp без метаданных.

Сам ресайз живёт в профиле (тикет 08) — здесь тот же сервис и раздача
файла по случайному ключу. Ключ всегда 32 hex-символа.
"""

from __future__ import annotations

import re
from pathlib import Path

from app.domain.profile.avatar import (
    AVATAR_MAX_BYTES,
    AVATAR_SIZE,
    NOT_IMAGE,
    TOO_BIG,
    AvatarResult,
    avatar_file,
    avatars_dir,
    delete_avatar_files,
    process_avatar,
)

AVATAR_KEY_RE = re.compile(r"^[0-9a-f]{32}$")
AVATAR_ERRORS = {"too_big": TOO_BIG, "not_image": NOT_IMAGE}


def is_valid_avatar_key(key: str) -> bool:
    return bool(AVATAR_KEY_RE.fullmatch(key))


def avatar_path(storage_key: str) -> Path | None:
    """Путь файла аватарки по ключу; чужой формат ключа не принимаем."""
    if not is_valid_avatar_key(storage_key):
        return None
    root = avatars_dir().resolve()
    target = (root / f"{storage_key}.webp").resolve()
    if not target.is_relative_to(root):
        return None
    return target


def read_avatar_file(storage_key: str) -> bytes | None:
    target = avatar_path(storage_key)
    if target is None:
        return None
    try:
        return target.read_bytes()
    except OSError:
        return None


__all__ = [
    "AVATAR_ERRORS",
    "AVATAR_KEY_RE",
    "AVATAR_MAX_BYTES",
    "AVATAR_SIZE",
    "AvatarResult",
    "NOT_IMAGE",
    "TOO_BIG",
    "avatar_file",
    "avatar_path",
    "avatars_dir",
    "delete_avatar_files",
    "is_valid_avatar_key",
    "process_avatar",
    "read_avatar_file",
]
