"""CUID v1, совместимый с Prisma @default(cuid()).

Формат: c + 8 символов времени + 4 счётчика + 4 отпечатка + 8 случайных,
всё в base36. Длина 25, первый символ «c». Существующие id из базы
сохраняются; новые должны быть той же формы, иначе ломаются ссылки,
callback-данные и сортировка.
"""

from __future__ import annotations

import os
import secrets
import socket
import threading
import time

_B36 = "0123456789abcdefghijklmnopqrstuvwxyz"
_counter = int.from_bytes(os.urandom(2), "big")
_lock = threading.Lock()


def _base36(value: int, width: int) -> str:
    chars: list[str] = []
    while value:
        value, remainder = divmod(value, 36)
        chars.append(_B36[remainder])
    return ("".join(reversed(chars)) or "0").rjust(width, "0")[-width:]


def _fingerprint() -> str:
    host = socket.gethostname()
    host_part = sum(ord(ch) * (index + 1) for index, ch in enumerate(host)) % (36**2)
    pid_part = os.getpid() % (36**2)
    return _base36(host_part, 2) + _base36(pid_part, 2)


_FINGERPRINT = _fingerprint()


def new_cuid() -> str:
    global _counter
    with _lock:
        counter = _counter
        _counter = (_counter + 1) % (36**4)
    timestamp = _base36(int(time.time() * 1000), 8)
    random_part = "".join(secrets.choice(_B36) for _ in range(8))
    return f"c{timestamp}{_base36(counter, 4)}{_FINGERPRINT}{random_part}"
