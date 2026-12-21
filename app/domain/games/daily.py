"""Ежедневное задание: одна головоломка в день, серия дней подряд.

Отдельно от обычных игр: попытка одна в день, рейтинг — длина серии,
а не очки. День и сид выводятся из даты по Москве, поэтому таблицу
самих заданий хранить не нужно: один и тот же день даёт всем одно и то
же задание. Решения — в DailySolutions (уникальность пары человек+день).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from datetime import date as date_cls
from typing import Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import as_utc, msk_day_key, to_msk
from app.domain.games.rules import ResultInput, implausible
from app.models import DailySolutions

logger = logging.getLogger("sha.games.daily")

DailyKind = Literal["MEMORY", "PIXEL", "QUIZ"]
ROTATION: tuple[DailyKind, ...] = ("MEMORY", "PIXEL", "QUIZ")


def _now(value: datetime | str | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    return as_utc(value)


def msk_date(now: datetime | str | None = None) -> str:
    """День YYYY-MM-DD по Москве."""
    return msk_day_key(_now(now))


def msk_hour(now: datetime | str | None = None) -> int:
    """Час дня 0…23 по Москве."""
    return to_msk(_now(now)).hour


def seed_from_date(date: str) -> int:
    """Сид дня: одинаковый у всех, детерминированный."""
    value = 2166136261
    for char in date:
        value ^= ord(char)
        value = (value * 16777619) & 0xFFFFFFFF
    return value & 0xFFFFFFFF


def daily_kind(date: str) -> DailyKind:
    """Вид задания дня — ротация по числу суток."""
    days = (date_cls.fromisoformat(date) - date_cls(1970, 1, 1)).days
    return ROTATION[days % len(ROTATION)]


def add_days(date: str, days: int) -> str:
    return (date_cls.fromisoformat(date) + timedelta(days=days)).isoformat()


def streak_of(dates: Sequence[str], today: str) -> dict[str, int]:
    """Серия: current — подряд до сегодня/вчера, best — лучшая ever."""
    solved = set(dates)
    best = 0
    run = 0
    sorted_dates = sorted(solved)
    previous = ""
    for date in sorted_dates:
        run = run + 1 if previous and add_days(previous, 1) == date else 1
        best = max(best, run)
        previous = date

    current = 0
    # Сегодня решено — считаем назад от сегодня, иначе от вчера: вчерашняя
    # серия ещё жива, пока сегодняшний день не кончился.
    cursor = today if today in solved else add_days(today, -1)
    while cursor in solved:
        current += 1
        cursor = add_days(cursor, -1)
    return {"current": current, "best": best}


def daily_status(
    session: Session,
    user_id: str,
    now: datetime | str | None = None,
) -> dict[str, object]:
    date = msk_date(now)
    solutions = (
        session.execute(
            select(DailySolutions.date).where(DailySolutions.userId == user_id).order_by(DailySolutions.date.asc())
        )
        .scalars()
        .all()
    )
    dates = [str(row) for row in solutions]
    streak = streak_of(dates, date)
    return {
        "date": date,
        "kind": daily_kind(date),
        "seed": seed_from_date(date),
        "solved": date in dates,
        "streak": streak["current"],
        "best": streak["best"],
    }


@dataclass(frozen=True)
class DailyInput:
    kind: str
    score: int
    time_ms: int
    moves: int | None = None


def solve_daily(
    session: Session,
    user_id: str,
    data: DailyInput,
    now: datetime | str | None = None,
) -> dict[str, object]:
    date = msk_date(now)
    if data.kind != daily_kind(date):
        return {"ok": False, "message": "Это задание уже не сегодняшнее. Откройте новое."}

    problem = implausible(
        ResultInput(
            game=data.kind,
            score=data.score,
            moves=data.moves,
            duration_ms=data.time_ms,
        )
    )
    # Партия ежедневного — та же форма, что обычная (тот же компонент, тот же
    # сид у всех), поэтому диапазоны правдоподобия общие.
    if problem:
        return {"ok": False, "message": problem}

    try:
        with session.begin_nested():
            session.add(
                DailySolutions(
                    id=new_cuid(),
                    userId=user_id,
                    date=date,
                    kind=data.kind,
                    score=data.score,
                    timeMs=data.time_ms,
                    createdAt=as_utc(_now(now)).replace(tzinfo=None),
                )
            )
            session.flush()
    except IntegrityError:
        return {"ok": False, "message": "Сегодняшнее задание уже решено."}
    except Exception:
        logger.exception("Не получилось сохранить задание дня")
        return {"ok": False, "message": "Не получилось сохранить. Попробуйте ещё раз."}

    status = daily_status(session, user_id, now)
    return {"ok": True, "streak": status["streak"], "best": status["best"]}
