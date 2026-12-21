"""Чистые помощники лендинга: сколько осталось до конца приёма анкет и
какие события истории показать на главной. Без базы — их зовёт и
страница в браузере.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from app.core.time import as_utc, msk_day_key, utcnow


def _day_key(value: datetime | str) -> str:
    return msk_day_key(as_utc(value))


def _moscow_days_between(start: datetime | str, end: datetime | str) -> int:
    start_day = datetime.strptime(_day_key(start), "%Y-%m-%d")
    end_day = datetime.strptime(_day_key(end), "%Y-%m-%d")
    return round((end_day - start_day).total_seconds() / 86_400)


def days_left(closes_at: str | datetime | None, now: datetime | None = None) -> str | None:
    """«Осталось 13 дней», «остался 1 день», «последний день» — до закрытия
    анкеты по Москве. Нет даты или уже закрыто — None: строку не показываем.
    """
    if not closes_at:
        return None
    end = as_utc(closes_at)
    current = as_utc(now or utcnow())
    if end <= current:
        return None

    days = _moscow_days_between(current, end)
    if days <= 0:
        return "последний день"
    mod10 = days % 10
    mod100 = days % 100
    if mod10 == 1 and mod100 != 11:
        return f"остался {days} день"
    if 2 <= mod10 <= 4 and (mod100 < 12 or mod100 > 14):
        return f"осталось {days} дня"
    return f"осталось {days} дней"


def _year_value(item: Any) -> str | None:
    raw = item.get("year") if isinstance(item, Mapping) else getattr(item, "year", None)
    return raw if isinstance(raw, str) else None


def _year_of(year: str | None) -> int | None:
    if year is None:
        return None
    match = re.match(r"^\s*(\d{4})", year)
    return int(match.group(1)) if match else None


def _indexed[T](items: Sequence[T]) -> list[tuple[int, T, int | None]]:
    return [(index, item, _year_of(_year_value(item))) for index, item in enumerate(items)]


def latest_events[T](items: Sequence[T], count: int = 3) -> list[T]:
    """Последние события для главной: по году, свежие первыми; без числа в
    году — в конце; при равных годах — как расставили организаторы.
    """
    entries = _indexed(items)
    entries.sort(key=lambda row: (1, 0, row[0]) if row[2] is None else (0, -row[2], row[0]))
    return [item for _index, item, _year in entries[:count]]


def timeline[T](items: Sequence[T]) -> list[T]:
    """Все события по годам для таймлайна: старые сверху, как читают историю."""
    entries = _indexed(items)
    entries.sort(key=lambda row: (1, 0, row[0]) if row[2] is None else (0, row[2], row[0]))
    return [item for _index, item, _year in entries]
