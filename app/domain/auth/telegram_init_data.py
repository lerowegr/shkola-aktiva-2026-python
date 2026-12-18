"""Проверка подписи Telegram Mini App.

Подпись считается по описанию Telegram:
  ключ    = HMAC_SHA256("WebAppData", токен бота)
  строка  = все поля кроме hash, «имя=значение», по алфавиту, через \\n
  подпись = HMAC_SHA256(строка, ключ)
Отдельно проверяется возраст: вчерашнюю подписанную строку пересылать нельзя.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import parse_qsl

INIT_DATA_MAX_AGE_SECONDS = 24 * 60 * 60


@dataclass(frozen=True)
class TelegramWebAppUser:
    id: str
    first_name: str | None
    last_name: str | None
    username: str | None


@dataclass(frozen=True)
class InitDataCheck:
    ok: bool
    user: TelegramWebAppUser | None = None
    auth_date: datetime | None = None
    reason: str = ""


def _equal_hex(expected: str, actual: str) -> bool:
    if len(expected) != len(actual):
        return False
    try:
        return hmac.compare_digest(bytes.fromhex(expected), bytes.fromhex(actual))
    except ValueError:
        return False


def check_init_data(init_data: str, bot_token: str, now: datetime | None = None) -> InitDataCheck:
    now = now or datetime.now(UTC)
    params = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = params.get("hash")

    if not received_hash or not bot_token:
        return InitDataCheck(ok=False, reason="no_signature")

    pairs = sorted(f"{key}={value}" for key, value in params.items() if key != "hash")
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, "\n".join(pairs).encode(), hashlib.sha256).hexdigest()

    if not _equal_hex(expected, received_hash):
        return InitDataCheck(ok=False, reason="bad_signature")

    try:
        auth_date = int(params.get("auth_date", ""))
    except ValueError:
        return InitDataCheck(ok=False, reason="expired")

    age = int(now.timestamp()) - auth_date
    if age > INIT_DATA_MAX_AGE_SECONDS or age < -60:
        return InitDataCheck(ok=False, reason="expired")

    raw = params.get("user")
    if not raw:
        return InitDataCheck(ok=False, reason="no_user")
    try:
        person = json.loads(raw)
    except json.JSONDecodeError:
        return InitDataCheck(ok=False, reason="no_user")
    if not isinstance(person, dict) or not isinstance(person.get("id"), int):
        return InitDataCheck(ok=False, reason="no_user")

    return InitDataCheck(
        ok=True,
        user=TelegramWebAppUser(
            id=str(person["id"]),
            first_name=person.get("first_name"),
            last_name=person.get("last_name"),
            username=person.get("username"),
        ),
        auth_date=datetime.fromtimestamp(auth_date, tz=UTC),
    )
