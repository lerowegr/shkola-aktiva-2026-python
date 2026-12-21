from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier

from sqlalchemy import Engine, delete, func, select, update
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.games.daily import DailyInput, daily_kind, solve_daily
from app.domain.quiz.store import submit_test
from app.domain.quiz.test import Submission
from app.models import DailySolutions, QuizAttempts, QuizQuestions, Seasons, Users, Userstatus


def _daily_input(kind: str) -> DailyInput:
    if kind == "MEMORY":
        return DailyInput(kind="MEMORY", score=12, moves=12, time_ms=41_000)
    if kind == "PIXEL":
        return DailyInput(kind="PIXEL", score=500, time_ms=60_000)
    return DailyInput(kind="QUIZ", score=100, time_ms=30_000)


def test_two_simultaneous_daily_solves_only_one_wins(engine: Engine) -> None:
    now = datetime(2030, 5, 15, 12, 0, tzinfo=UTC)
    kind = daily_kind("2030-05-15")
    season_id = new_cuid()
    user_id = new_cuid()
    with Session(engine) as setup:
        previous_current = list(setup.execute(select(Seasons.id).where(Seasons.isCurrent.is_(True))).scalars())
        setup.add(
            Seasons(
                id=season_id,
                slug=f"race-{season_id[-8:]}",
                title="Гонка",
                year=2030,
                isCurrent=True,
                updatedAt=utcnow(),
            )
        )
        setup.execute(update(Seasons).where(Seasons.id != season_id).values(isCurrent=False))
        setup.add(
            Users(
                id=user_id,
                email=f"race-{user_id[-8:]}@demo.local",
                status=Userstatus.ACTIVE,
                isOwner=False,
                mustChangePassword=False,
                updatedAt=utcnow(),
            )
        )
        setup.commit()

    barrier = Barrier(2)

    def worker() -> dict[str, object]:
        session = Session(engine)
        try:
            barrier.wait(timeout=10)
            result = solve_daily(session, user_id, _daily_input(kind), now)
            if result["ok"]:
                session.commit()
            return result
        finally:
            session.close()

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _index: worker(), range(2)))
        assert sum(1 for result in results if result["ok"]) == 1
        failed = next(result for result in results if not result["ok"])
        assert failed == {"ok": False, "message": "Сегодняшнее задание уже решено."}
        with Session(engine) as check:
            count = check.execute(
                select(func.count()).select_from(DailySolutions).where(DailySolutions.userId == user_id)
            ).scalar_one()
            assert count == 1
    finally:
        with Session(engine) as cleanup:
            cleanup.execute(delete(DailySolutions).where(DailySolutions.userId == user_id))
            cleanup.execute(delete(QuizAttempts).where(QuizAttempts.seasonId == season_id))
            cleanup.execute(delete(QuizQuestions).where(QuizQuestions.seasonId == season_id))
            cleanup.execute(delete(Users).where(Users.id == user_id))
            cleanup.execute(delete(Seasons).where(Seasons.id == season_id))
            if previous_current:
                cleanup.execute(update(Seasons).where(Seasons.id.in_(previous_current)).values(isCurrent=True))
            cleanup.commit()


def test_two_simultaneous_quiz_submissions_only_one_wins(engine: Engine) -> None:
    season_id = new_cuid()
    user_id = new_cuid()
    question_ids = [new_cuid(), new_cuid()]
    with Session(engine) as setup:
        previous_current = list(setup.execute(select(Seasons.id).where(Seasons.isCurrent.is_(True))).scalars())
        setup.add(
            Seasons(
                id=season_id,
                slug=f"race-{season_id[-8:]}",
                title="Гонка",
                year=2030,
                isCurrent=True,
                updatedAt=utcnow(),
            )
        )
        setup.execute(update(Seasons).where(Seasons.id != season_id).values(isCurrent=False))
        for order, (question_id, text, options, correct) in enumerate(
            [
                (question_ids[0], "Первый?", ["a", "b"], 1),
                (question_ids[1], "Второй?", ["c", "d"], 0),
            ],
            start=1,
        ):
            setup.add(
                QuizQuestions(
                    id=question_id,
                    seasonId=season_id,
                    order=order,
                    text=text,
                    options=options,
                    correct=correct,
                    isActive=True,
                    updatedAt=utcnow(),
                )
            )
        setup.add(
            Users(
                id=user_id,
                email=f"race-{user_id[-8:]}@demo.local",
                status=Userstatus.ACTIVE,
                isOwner=False,
                mustChangePassword=False,
                updatedAt=utcnow(),
            )
        )
        setup.commit()

    barrier = Barrier(2)
    answers = [
        Submission(question_id=question_ids[0], chosen=1, ms=1000),
        Submission(question_id=question_ids[1], chosen=1, ms=1000),
    ]

    def worker() -> dict[str, object]:
        session = Session(engine)
        try:
            barrier.wait(timeout=10)
            result = submit_test(session, user_id, answers)
            if result["ok"]:
                session.commit()
            return result
        finally:
            session.close()

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _index: worker(), range(2)))
        assert sum(1 for result in results if result["ok"]) == 1
        failed = next(result for result in results if not result["ok"])
        assert failed == {
            "ok": False,
            "message": "Вы уже прошли тест — засчитывается первая попытка.",
        }
        with Session(engine) as check:
            count = check.execute(
                select(func.count()).select_from(QuizAttempts).where(QuizAttempts.seasonId == season_id)
            ).scalar_one()
            assert count == 1
    finally:
        with Session(engine) as cleanup:
            cleanup.execute(delete(QuizAttempts).where(QuizAttempts.seasonId == season_id))
            cleanup.execute(delete(QuizQuestions).where(QuizQuestions.seasonId == season_id))
            cleanup.execute(delete(DailySolutions).where(DailySolutions.userId == user_id))
            cleanup.execute(delete(Users).where(Users.id == user_id))
            cleanup.execute(delete(Seasons).where(Seasons.id == season_id))
            if previous_current:
                cleanup.execute(update(Seasons).where(Seasons.id.in_(previous_current)).values(isCurrent=True))
            cleanup.commit()
