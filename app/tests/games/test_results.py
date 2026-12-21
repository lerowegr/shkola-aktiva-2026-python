from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.games.results import games_activity, save_result, standing, standings
from app.domain.games.rules import RATED_GAMES, ResultInput
from app.models import GameResults, Reviews
from app.tests.games.support import make_staff, make_user


def _at(seconds: int) -> datetime:
    return datetime(2026, 10, 10, 12, 0, tzinfo=UTC) + timedelta(seconds=seconds)


def test_result_validation_and_rate_limit(db: Session) -> None:
    user = make_user(db)
    bad = save_result(db, user.id, ResultInput(game="MEMORY", score=5, moves=5, duration_ms=30_000))
    assert bad == {"ok": False, "message": "Такой результат получиться не мог. Сыграйте ещё раз."}

    play = ResultInput(game="CATCH", score=30, duration_ms=45_000)
    assert save_result(db, user.id, play, _at(0)) == {"ok": True, "record": True}
    fast = save_result(db, user.id, play, _at(10))
    assert fast == {
        "ok": False,
        "message": "Результаты приходят быстрее, чем идёт игра. Сыграйте ещё раз.",
    }
    assert save_result(db, user.id, play, _at(50))["ok"] is True


def test_rate_limit_is_per_game(db: Session) -> None:
    user = make_user(db)
    catch = ResultInput(game="CATCH", score=30, duration_ms=45_000)
    memory = ResultInput(game="MEMORY", score=12, moves=12, duration_ms=41_000)
    assert save_result(db, user.id, catch, _at(0))["ok"] is True
    assert save_result(db, user.id, memory, _at(0))["ok"] is True


def test_record_only_when_better_and_lower_moves_win(db: Session) -> None:
    user = make_user(db)
    assert save_result(db, user.id, ResultInput(game="MEMORY", score=14, moves=14, duration_ms=40_000), _at(0)) == {
        "ok": True,
        "record": True,
    }
    assert save_result(db, user.id, ResultInput(game="MEMORY", score=16, moves=16, duration_ms=30_000), _at(100)) == {
        "ok": True,
        "record": False,
    }
    assert save_result(db, user.id, ResultInput(game="MEMORY", score=14, moves=14, duration_ms=35_000), _at(200)) == {
        "ok": True,
        "record": True,
    }
    mine = standing(db, user.id, "MEMORY")
    assert mine["best"] == {"score": 14, "moves": 14, "durationMs": 35_000}
    assert mine["plays"] == 3
    assert mine["rank"] == 1 and mine["players"] == 1


def test_place_by_best_candidate_and_staff_excluded(db: Session) -> None:
    anna = make_user(db, firstName="Анна")
    boris = make_user(db, firstName="Борис")
    vera = make_user(db, firstName="Вера")
    master = make_staff(db, [], name="Мастер")

    assert save_result(db, anna.id, ResultInput(game="CATCH", score=40, duration_ms=45_000), _at(0))["ok"]
    assert save_result(db, anna.id, ResultInput(game="CATCH", score=10, duration_ms=45_000), _at(60))["ok"]
    assert save_result(db, boris.id, ResultInput(game="CATCH", score=55, duration_ms=45_000), _at(0))["ok"]
    assert save_result(db, vera.id, ResultInput(game="CATCH", score=20, duration_ms=45_000), _at(0))["ok"]
    assert save_result(db, master.id, ResultInput(game="CATCH", score=99, duration_ms=45_000), _at(0))["ok"]

    anna_standing = standing(db, anna.id, "CATCH")
    assert anna_standing["rank"] == 2
    assert anna_standing["players"] == 3
    assert anna_standing["plays"] == 2
    assert anna_standing["best"] == {"score": 40, "moves": None, "durationMs": 45_000}
    assert standing(db, boris.id, "CATCH")["rank"] == 1
    master_standing = standing(db, master.id, "CATCH")
    assert master_standing["rank"] is None
    assert master_standing["players"] == 3
    assert master_standing["best"] == {"score": 99, "moves": None, "durationMs": 45_000}
    assert games_activity(db) == {"players": 3, "plays": 4}


def test_owner_excluded_from_activity(db: Session) -> None:
    owner = make_user(db, firstName="Владелец", isOwner=True)
    candidate = make_user(db, firstName="Кандидат")
    assert save_result(db, owner.id, ResultInput(game="CATCH", score=99, duration_ms=45_000), _at(0))["ok"]
    assert save_result(db, candidate.id, ResultInput(game="CATCH", score=10, duration_ms=45_000), _at(0))["ok"]
    assert games_activity(db) == {"players": 1, "plays": 1}
    assert standing(db, owner.id, "CATCH")["rank"] is None
    assert standing(db, candidate.id, "CATCH")["players"] == 1


def test_standings_covers_rated_games_and_no_reviews(db: Session) -> None:
    user = make_user(db)
    rows = standings(db, user.id)
    assert [row["game"] for row in rows] == list(RATED_GAMES)
    for row in rows:
        assert row["best"] is None
        assert row["rank"] is None
        assert row["players"] == 0
        assert row["plays"] == 0

    reviews_before = db.execute(select(func.count()).select_from(Reviews)).scalar_one()
    save_result(db, user.id, ResultInput(game="CATCH", score=10, duration_ms=45_000), _at(0))
    assert (
        db.execute(select(func.count()).select_from(GameResults).where(GameResults.userId == user.id)).scalar_one() == 1
    )
    assert db.execute(select(func.count()).select_from(Reviews)).scalar_one() == reviews_before
