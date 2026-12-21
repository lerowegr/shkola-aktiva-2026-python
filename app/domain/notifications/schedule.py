"""Когда уходит уведомление во внешние каналы.

Через минуту, а не сразу: если человек сейчас на сайте, он прочитает
колокольчик и в Telegram дублировать незачем. Ночью (23:00–08:00 по Москве)
несрочное ждёт утра; срочное уходит всегда.
"""

from __future__ import annotations

from datetime import datetime, timedelta

DELIVERY_DELAY = timedelta(minutes=1)
MOSCOW_OFFSET = timedelta(hours=3)
QUIET_FROM = 23
QUIET_TO = 8


def delivery_time(now: datetime, *, urgent: bool) -> datetime:
    at = now + DELIVERY_DELAY
    if urgent:
        return at

    moscow = at + MOSCOW_OFFSET
    hour = moscow.hour
    if QUIET_TO <= hour < QUIET_FROM:
        return at

    morning = moscow.replace(hour=QUIET_TO, minute=0, second=0, microsecond=0)
    if hour >= QUIET_FROM:
        morning += timedelta(days=1)
    return morning - MOSCOW_OFFSET
