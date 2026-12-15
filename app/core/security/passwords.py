"""Совместимые пароли.

Формат старой платформы: scrypt$cost$r$p$salt$key (Base64), NFKC, UTF-8,
N = 2**cost. Проверка читает параметры из самой строки, поэтому старые хеши
продолжают работать после смены настроек.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import unicodedata

COST = 14
BLOCK_SIZE = 8
PARALLEL = 1
KEY_LENGTH = 64
SALT_LENGTH = 16


def memory_for(cost: int, block_size: int, parallel: int) -> int:
    return 128 * (1 << cost) * block_size * parallel + 1024 * 1024


def _scrypt(plain: str, salt: bytes, cost: int, block_size: int, parallel: int, key_length: int) -> bytes:
    return hashlib.scrypt(
        unicodedata.normalize("NFKC", plain).encode("utf-8"),
        salt=salt,
        n=1 << cost,
        r=block_size,
        p=parallel,
        dklen=key_length,
        maxmem=memory_for(cost, block_size, parallel),
    )


def hash_password(plain: str) -> str:
    salt = secrets.token_bytes(SALT_LENGTH)
    key = _scrypt(plain, salt, COST, BLOCK_SIZE, PARALLEL, KEY_LENGTH)
    return "$".join(
        [
            "scrypt",
            str(COST),
            str(BLOCK_SIZE),
            str(PARALLEL),
            base64.b64encode(salt).decode("ascii"),
            base64.b64encode(key).decode("ascii"),
        ]
    )


def needs_rehash(stored: str | None) -> bool:
    parts = (stored or "").split("$")
    if parts[0] != "scrypt":
        return False
    try:
        return (int(parts[1]), int(parts[2]), int(parts[3])) != (COST, BLOCK_SIZE, PARALLEL)
    except (IndexError, ValueError):
        return False


def verify_password(plain: str, stored: str | None) -> bool:
    if not stored:
        return False
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        cost, block_size, parallel = int(parts[1]), int(parts[2]), int(parts[3])
        salt = base64.b64decode(parts[4], validate=True)
        expected = base64.b64decode(parts[5], validate=True)
    except (ValueError, TypeError):
        return False
    if not (12 <= cost <= 20) or block_size <= 0 or parallel <= 0:
        return False
    key = _scrypt(plain, salt, cost, block_size, parallel, len(expected))
    return len(key) == len(expected) and hmac.compare_digest(key, expected)
