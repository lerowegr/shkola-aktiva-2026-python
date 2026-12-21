"""Время, числа и сортировка для отчётов и выгрузок.

Поведение повторяет JS-исходник: округление ``Math.round`` (вверх при .5),
московские дни независимо от пояса сервера, ``botWhen`` и сортировка
``localeCompare("ru")``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from app.core.time import MSK, as_utc
from app.core.time import msk_day_key as _core_msk_day_key
from app.core.time import msk_time as _core_msk_time


def now_utc(now: datetime | None = None) -> datetime:
    """Текущий момент в aware UTC. Naive-даты считаются UTC, как в базе."""
    if now is None:
        return datetime.now(UTC)
    return as_utc(now)


def naive_utc(value: datetime | str | date) -> datetime:
    """Naive UTC для параметров SQLAlchemy/PostgreSQL."""
    return as_utc(value).replace(tzinfo=None)


def msk_day_key(value: datetime | str | date) -> str:
    """Ключ московского дня ``YYYY-MM-DD``."""
    return _core_msk_day_key(value)


def msk_time(value: datetime | str | date) -> str:
    """Время по Москве ``HH:MM`` (24-часовой формат)."""
    return _core_msk_time(value)


def msk_day_range(day: str) -> tuple[datetime, datetime]:
    """Границы московского дня ``[00:00+03:00, +24ч)`` в aware UTC."""
    start = datetime.fromisoformat(f"{day}T00:00:00+03:00").astimezone(UTC)
    return start, start + timedelta(hours=24)


def msk_day_start_naive(day: str) -> datetime:
    """Начало московского дня, naive UTC — для сравнения с колонками БД."""
    return naive_utc(msk_day_range(day)[0])


def bot_when(value: datetime | str | date) -> str:
    """``dd.MM.yyyy, HH:mm`` по Москве — как ``Intl.DateTimeFormat`` ru-RU."""
    msk = as_utc(value).astimezone(MSK)
    return f"{msk:%d.%m.%Y, %H:%M}"


def moscow_short(value: datetime | str | date) -> str:
    """Короткая дата и время в ru-RU (dateStyle/timeStyle short)."""
    return bot_when(value)


def normalize_number(value: int | float) -> int | float:
    """Целочисленные значения отдаём как int: JS не различает 3 и 3.0."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def round_js(value: float) -> int:
    """``Math.round``: к ближайшему целому, половина — вверх."""
    return int(math.floor(value + 0.5))


def round1(value: float) -> int | float:
    """``Math.round(value * 10) / 10`` как в исходнике."""
    return normalize_number(round_js(value * 10) / 10)


def mean1(values: Sequence[float]) -> int | float | None:
    if not values:
        return None
    return round1(sum(values) / len(values))


def median(values: Sequence[float]) -> int | float | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    value = ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2
    return round1(value)


def pct_round(average: float | None, max_score: float) -> int | None:
    if average is None or not max_score:
        return None
    return round_js(average / max_score * 100)


def js_string(value: Any) -> str:
    """``String(value)`` для CSV дашбордов: null → пусто, целые числа без .0."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


# ---------------------------------------------------------------------------
# Сортировка localeCompare("ru")
# ---------------------------------------------------------------------------

_RU_LETTERS = "абвгдежзийклмнопрстуфхцчшщъыьэюя"
_LATIN = "abcdefghijklmnopqrstuvwxyz"
_RU_PRIMARY = {letter: 400 + index for index, letter in enumerate(_RU_LETTERS)}
# «ё» в ICU имеет первичный вес «е», а различие уходит во вторичный уровень.
_RU_PRIMARY["ё"] = _RU_PRIMARY["е"]
_LATIN_PRIMARY = {letter: 200 + index for index, letter in enumerate(_LATIN)}


def _char_weights(char: str) -> tuple[int, int, int]:
    lowered = char.lower()
    accent = 1 if lowered == "ё" else 0
    case = 1 if char.isupper() else 0
    if lowered in _RU_PRIMARY:
        return _RU_PRIMARY[lowered], accent, case
    if lowered in _LATIN_PRIMARY:
        return _LATIN_PRIMARY[lowered], accent, case
    if char == " ":
        return 1, 0, 0
    if char.isdigit():
        return 10 + int(char), 0, 0
    if char.isalpha():
        # Прочие буквы — после кириллицы, по коду.
        return 1000 + ord(lowered), accent, case
    if char == "-":
        return 2, 0, 0
    return 5 + ord(char), 0, 0


def ru_sort_key(value: str) -> tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...]]:
    weights = [_char_weights(char) for char in value]
    return (
        tuple(item[0] for item in weights),
        tuple(item[1] for item in weights),
        tuple(item[2] for item in weights),
    )
