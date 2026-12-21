from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.games.daily import (
    DailyInput,
    DailyKind,
    add_days,
    daily_kind,
    daily_status,
    msk_date,
    msk_hour,
    seed_from_date,
    solve_daily,
    streak_of,
)
from app.models import DailySolutions
from app.tests.games.support import make_user


def _input_for(kind: str) -> DailyInput:
    if kind == "MEMORY":
        return DailyInput(kind="MEMORY", score=12, moves=12, time_ms=41_000)
    if kind == "PIXEL":
        return DailyInput(kind="PIXEL", score=500, time_ms=60_000)
    return DailyInput(kind="QUIZ", score=100, time_ms=30_000)


def test_moscow_date_and_hour() -> None:
    # 02:30 МСК 5 октября — в UTC ещё 4 октября.
    assert msk_date(datetime(2026, 10, 4, 23, 30, tzinfo=UTC)) == "2026-10-05"
    assert msk_date(datetime(2026, 10, 4, 20, 30, tzinfo=UTC)) == "2026-10-04"
    assert msk_date("2026-10-04T23:30:00+00:00") == "2026-10-05"
    assert msk_hour(datetime(2026, 10, 4, 23, 30, tzinfo=UTC)) == 2
    assert msk_hour(datetime(2026, 10, 5, 7, 0, tzinfo=UTC)) == 10
    assert msk_hour(datetime(2026, 10, 5, 6, 59, tzinfo=UTC)) == 9


def test_seed_and_kind_from_date() -> None:
    assert seed_from_date("2026-10-05") == 1635592497
    assert seed_from_date("2026-10-06") == 1585259640
    assert seed_from_date("2026-10-05") == seed_from_date("2026-10-05")
    assert seed_from_date("2026-10-05") != seed_from_date("2026-10-06")
    assert daily_kind("2026-10-04") == "MEMORY"
    assert daily_kind("2026-10-05") == "PIXEL"
    assert daily_kind("2026-10-06") == "QUIZ"
    assert daily_kind("2026-10-07") == "MEMORY"
    assert daily_kind("1969-12-31") == "QUIZ"
    kinds = {daily_kind(add_days("2026-10-05", offset)) for offset in range(6)}
    assert kinds == {"MEMORY", "PIXEL", "QUIZ"}


def test_add_days_crosses_month_and_leap() -> None:
    assert add_days("2026-10-31", 1) == "2026-11-01"
    assert add_days("2026-01-01", -1) == "2025-12-31"
    assert add_days("2028-02-28", 1) == "2028-02-29"
    assert add_days("2027-02-28", 1) == "2027-03-01"


def test_streak_cases() -> None:
    assert streak_of(["2026-10-03", "2026-10-04", "2026-10-05"], "2026-10-05") == {"current": 3, "best": 3}
    assert streak_of(["2026-10-03", "2026-10-05"], "2026-10-05") == {"current": 1, "best": 1}
    assert streak_of(["2026-10-01", "2026-10-02", "2026-10-04"], "2026-10-05") == {"current": 1, "best": 2}
    # Вчерашняя серия ещё жива, пока сегодня не решено.
    assert streak_of(["2026-10-03", "2026-10-04"], "2026-10-05") == {"current": 2, "best": 2}
    assert streak_of([], "2026-10-05") == {"current": 0, "best": 0}
    # Дубли и порядок не ломают счёт.
    assert streak_of(["2026-10-05", "2026-10-03", "2026-10-04", "2026-10-05"], "2026-10-05") == {
        "current": 3,
        "best": 3,
    }


def test_daily_status_and_single_attempt(db: Session) -> None:
    user = make_user(db)
    now = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)
    before = daily_status(db, user.id, now)
    assert before == {
        "date": "2026-10-06",
        "kind": "QUIZ",
        "seed": seed_from_date("2026-10-06"),
        "solved": False,
        "streak": 0,
        "best": 0,
    }

    wrong_kind = solve_daily(db, user.id, _input_for("PIXEL"), now)
    assert wrong_kind == {"ok": False, "message": "Это задание уже не сегодняшнее. Откройте новое."}

    bad = solve_daily(db, user.id, DailyInput(kind="QUIZ", score=-1, time_ms=30_000), now)
    assert bad == {"ok": False, "message": "Такой результат получиться не мог. Сыграйте ещё раз."}
    db.flush()
    assert db.execute(select(DailySolutions).where(DailySolutions.userId == user.id)).first() is None

    solved = solve_daily(db, user.id, _input_for("QUIZ"), now)
    assert solved == {"ok": True, "streak": 1, "best": 1}
    again = solve_daily(db, user.id, _input_for("QUIZ"), now)
    assert again == {"ok": False, "message": "Сегодняшнее задание уже решено."}

    after = daily_status(db, user.id, now)
    assert after["solved"] is True and after["streak"] == 1 and after["best"] == 1
    db.flush()
    assert len(db.execute(select(DailySolutions).where(DailySolutions.userId == user.id)).scalars().all()) == 1


def test_new_moscow_day_gives_new_task_and_streak(db: Session) -> None:
    user = make_user(db)
    day_one = datetime(2026, 10, 5, 12, 0, tzinfo=UTC)
    day_two = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)
    assert solve_daily(db, user.id, _input_for("PIXEL"), day_one) == {"ok": True, "streak": 1, "best": 1}

    # 23:30 UTC 5 октября — уже 6 октября по Москве: другое задание, серия жива.
    late = datetime(2026, 10, 5, 23, 30, tzinfo=UTC)
    status = daily_status(db, user.id, late)
    assert status["date"] == "2026-10-06" and status["kind"] == "QUIZ" and status["solved"] is False
    assert status["streak"] == 1 and status["best"] == 1
    assert solve_daily(db, user.id, _input_for("QUIZ"), late) == {"ok": True, "streak": 2, "best": 2}

    status_two = daily_status(db, user.id, day_two)
    assert status_two["streak"] == 2 and status_two["best"] == 2


def test_streak_gap_and_best_from_database(db: Session) -> None:
    user = make_user(db)
    for date in ("2026-10-01", "2026-10-02", "2026-10-04"):
        db.add(
            DailySolutions(
                id=new_cuid(),
                userId=user.id,
                date=date,
                kind=daily_kind(date),
                score=0,
                timeMs=10_000,
                createdAt=utcnow(),
            )
        )
    db.flush()
    status = daily_status(db, user.id, datetime(2026, 10, 5, 12, 0, tzinfo=UTC))
    assert status["date"] == "2026-10-05"
    assert status["solved"] is False
    assert status["streak"] == 1
    assert status["best"] == 2


def test_daily_kind_type_alias() -> None:
    kind: DailyKind = daily_kind("2026-10-05")
    assert kind == "PIXEL"
