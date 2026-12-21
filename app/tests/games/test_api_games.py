from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.cabinet import games as games_api
from app.domain.games.daily import seed_from_date
from app.models import (
    DailySolutions,
    GameResults,
    Notifications,
    Reviews,
    StageDecisions,
    Users,
)
from app.tests.games.support import client_as, client_for, make_staff, make_user, play

VALID_DAILY = {
    "MEMORY": {"kind": "MEMORY", "score": 12, "moves": 12, "durationMs": 41_000},
    "PIXEL": {"kind": "PIXEL", "score": 500, "durationMs": 60_000},
    "QUIZ": {"kind": "QUIZ", "score": 100, "durationMs": 30_000},
}


def _walk_keys(value: Any) -> list[str]:
    keys: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            keys.append(str(key))
            keys.extend(_walk_keys(item))
    elif isinstance(value, list):
        for item in value:
            keys.extend(_walk_keys(item))
    return keys


def test_cabinet_routes_require_login(db: Session) -> None:
    client = client_for(db)
    for path in (
        "/api/cabinet/games",
        "/api/cabinet/games/board?game=catch",
        "/api/cabinet/daily",
        "/api/cabinet/rating",
        "/api/cabinet/test",
    ):
        response = client.get(path)
        assert response.status_code == 401, path
        assert response.json() == {"statusCode": 401, "statusMessage": "Нужно войти."}

    result = client.post(
        "/api/cabinet/games/result",
        json={"game": "CATCH", "score": 10, "durationMs": 45_000},
    )
    assert result.status_code == 403
    assert result.json() == {"ok": False, "message": "Нужно войти."}

    daily = client.post("/api/cabinet/daily/solve", json=VALID_DAILY["MEMORY"])
    assert daily.status_code == 403
    assert daily.json() == {"ok": False, "message": "Нужно войти."}

    submit = client.post(
        "/api/cabinet/test/submit",
        json={"answers": [{"questionId": "q", "chosen": 0, "ms": 1000}]},
    )
    assert submit.status_code == 403
    assert submit.json() == {"ok": False, "message": "Нужно войти."}


def test_games_list_board_and_results_contract(db: Session) -> None:
    user = make_user(db, firstName="Анна", lastName=None)
    client = client_as(db, user)
    reviews_before = db.execute(select(func.count()).select_from(Reviews)).scalar_one()
    decisions_before = db.execute(select(func.count()).select_from(StageDecisions)).scalar_one()

    listed = client.get("/api/cabinet/games")
    assert listed.status_code == 200
    data = listed.json()
    assert data["staff"] is False
    assert len(data["games"]) == 7
    assert [row["game"] for row in data["games"]] == [
        "MEMORY",
        "SLIDE",
        "CATCH",
        "TETRIS",
        "PIXEL",
        "SNAKE",
        "MERGE",
    ]
    assert data["games"][0] == {
        "game": "MEMORY",
        "best": None,
        "rank": None,
        "players": 0,
        "plays": 0,
    }

    board = client.get("/api/cabinet/games/board?game=pixels")
    assert board.status_code == 200
    assert board.json() == {
        "game": "PIXEL",
        "rows": [],
        "players": 0,
        "me": None,
    }
    for path in ("/api/cabinet/games/board?game=unknown", "/api/cabinet/games/board"):
        missing = client.get(path)
        assert missing.status_code == 404
        assert missing.json() == {"statusCode": 404, "statusMessage": "Такой игры нет."}

    saved = client.post(
        "/api/cabinet/games/result",
        json={"game": "CATCH", "score": 40, "moves": None, "durationMs": 45_000},
    )
    assert saved.status_code == 200
    assert saved.json() == {
        "ok": True,
        "record": True,
        "standing": {
            "game": "CATCH",
            "best": {"score": 40, "moves": None, "durationMs": 45_000},
            "rank": 1,
            "players": 1,
            "plays": 1,
        },
    }
    assert (
        db.execute(select(func.count()).select_from(GameResults).where(GameResults.userId == user.id)).scalar_one() == 1
    )

    impossible = client.post(
        "/api/cabinet/games/result",
        json={"game": "CATCH", "score": 9000, "durationMs": 45_000},
    )
    assert impossible.status_code == 200
    assert impossible.json() == {
        "ok": False,
        "message": "Такой результат получиться не мог. Сыграйте ещё раз.",
    }

    fast = client.post(
        "/api/cabinet/games/result",
        json={"game": "CATCH", "score": 41, "durationMs": 45_000},
    )
    assert fast.status_code == 200
    assert fast.json() == {
        "ok": False,
        "message": "Результаты приходят быстрее, чем идёт игра. Сыграйте ещё раз.",
    }

    quiz_result = client.post(
        "/api/cabinet/games/result",
        json={"game": "QUIZ", "score": 100, "durationMs": 30_000},
    )
    assert quiz_result.status_code == 200
    assert quiz_result.json()["ok"] is False

    broken = client.post("/api/cabinet/games/result", json={"game": "CATCH", "score": 10})
    assert broken.status_code == 200
    assert broken.json()["ok"] is False

    listed_after = client.get("/api/cabinet/games").json()
    catch = next(row for row in listed_after["games"] if row["game"] == "CATCH")
    assert catch["rank"] == 1
    assert catch["best"] == {"score": 40, "moves": None, "durationMs": 45_000}
    assert catch["plays"] == 1

    # Игры не трогают оценки и решения отбора.
    assert db.execute(select(func.count()).select_from(Reviews)).scalar_one() == reviews_before
    assert db.execute(select(func.count()).select_from(StageDecisions)).scalar_one() == decisions_before


def test_rating_api_pseudonyms_and_staff_full_name(db: Session) -> None:
    candidate = make_user(
        db,
        firstName="СекретноеИмя",
        lastName="СекретнаяФамилия",
        email="secret.candidate@demo.local",
        telegramUsername="secret_tg",
        telegramId="888001",
    )
    other = make_user(db, firstName="Борис", lastName="Петров")
    master = make_staff(db, ["forms.manage"], name="Мастер")
    play(db, candidate.id, "CATCH", 40)
    play(db, other.id, "CATCH", 80)
    play(db, master.id, "CATCH", 500)

    candidate_client = client_as(db, candidate)
    board = candidate_client.get("/api/cabinet/games/board?game=catch")
    assert board.status_code == 200
    data = board.json()
    assert data["players"] == 2
    assert [row["score"] for row in data["rows"]] == [80, 40]
    assert all(row["fullName"] is None for row in data["rows"])
    assert data["me"] == {"rank": 2, "players": 2}

    rating = candidate_client.get("/api/cabinet/rating")
    assert rating.status_code == 200
    rating_data = rating.json()
    assert rating_data["players"] == 2
    assert rating_data["me"]["rank"] == 2
    assert "fullName" in _walk_keys(rating_data)
    text = json.dumps(rating_data, ensure_ascii=False)
    for secret in (
        "СекретноеИмя",
        "СекретнаяФамилия",
        "secret.candidate@demo.local",
        "secret_tg",
        "888001",
    ):
        assert secret not in text
    assert all(row["fullName"] is None for row in rating_data["rows"])

    master_client = client_as(db, master)
    staff_board = master_client.get("/api/cabinet/games/board?game=catch").json()
    assert any(row["fullName"] == "Борис Петров" for row in staff_board["rows"])
    staff_rating = master_client.get("/api/cabinet/rating").json()
    assert any(row["fullName"] == "Борис Петров" for row in staff_rating["rows"])


def test_daily_api_contract_streak_notifications_and_moscow_day(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(games_api, "_now", lambda: datetime(2026, 10, 5, 12, 0, tzinfo=UTC))
    user = make_user(db, firstName="Анна", lastName=None)
    client = client_as(db, user)

    first = client.get("/api/cabinet/daily")
    assert first.status_code == 200
    assert first.json() == {
        "date": "2026-10-05",
        "kind": "PIXEL",
        "seed": seed_from_date("2026-10-05"),
        "solved": False,
        "streak": 0,
        "best": 0,
    }
    notes = (
        db.execute(
            select(Notifications).where(Notifications.userId == user.id, Notifications.key == "daily:2026-10-05")
        )
        .scalars()
        .all()
    )
    assert len(notes) == 1
    assert notes[0].category == "SYSTEM"
    assert notes[0].title == "Задание дня ждёт"
    assert notes[0].body == "Одна головоломка — и серия растёт."
    assert notes[0].url == "/cabinet/daily"
    client.get("/api/cabinet/daily")
    assert (
        db.execute(
            select(func.count())
            .select_from(Notifications)
            .where(Notifications.userId == user.id, Notifications.key == "daily:2026-10-05")
        ).scalar_one()
        == 1
    )

    wrong = client.post("/api/cabinet/daily/solve", json=VALID_DAILY["QUIZ"])
    assert wrong.status_code == 200
    assert wrong.json() == {"ok": False, "message": "Это задание уже не сегодняшнее. Откройте новое."}

    solved = client.post("/api/cabinet/daily/solve", json=VALID_DAILY["PIXEL"])
    assert solved.status_code == 200
    assert solved.json() == {"ok": True, "streak": 1, "best": 1}
    assert db.execute(select(func.count()).select_from(DailySolutions)).scalar_one() == 1

    again = client.post("/api/cabinet/daily/solve", json=VALID_DAILY["PIXEL"])
    assert again.status_code == 200
    assert again.json() == {"ok": False, "message": "Сегодняшнее задание уже решено."}

    after = client.get("/api/cabinet/daily")
    assert after.json()["solved"] is True
    assert after.json()["streak"] == 1 and after.json()["best"] == 1
    assert (
        db.execute(
            select(func.count())
            .select_from(Notifications)
            .where(Notifications.userId == user.id, Notifications.key == "daily:2026-10-05")
        ).scalar_one()
        == 1
    )

    monkeypatch.setattr(games_api, "_now", lambda: datetime(2026, 10, 6, 12, 0, tzinfo=UTC))
    next_day = client.get("/api/cabinet/daily")
    assert next_day.json()["date"] == "2026-10-06"
    assert next_day.json()["kind"] == "QUIZ"
    assert next_day.json()["solved"] is False
    assert next_day.json()["streak"] == 1 and next_day.json()["best"] == 1
    next_solved = client.post("/api/cabinet/daily/solve", json=VALID_DAILY["QUIZ"])
    assert next_solved.json() == {"ok": True, "streak": 2, "best": 2}


def test_daily_no_reminder_before_ten_moscow(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(games_api, "_now", lambda: datetime(2026, 10, 5, 6, 0, tzinfo=UTC))
    user = make_user(db, firstName="Анна", lastName=None)
    client = client_as(db, user)
    status = client.get("/api/cabinet/daily")
    assert status.status_code == 200
    assert status.json()["date"] == "2026-10-05"
    assert (
        db.execute(select(func.count()).select_from(Notifications).where(Notifications.userId == user.id)).scalar_one()
        == 0
    )


def test_games_do_not_write_reviews_or_decisions(db: Session) -> None:
    user = make_user(db, firstName="Анна", lastName=None)
    client = client_as(db, user)
    reviews_before = db.execute(select(func.count()).select_from(Reviews)).scalar_one()
    decisions_before = db.execute(select(func.count()).select_from(StageDecisions)).scalar_one()
    assert (
        client.post(
            "/api/cabinet/games/result",
            json={"game": "MEMORY", "score": 12, "moves": 12, "durationMs": 41_000},
        ).json()["ok"]
        is True
    )
    assert db.execute(select(Users.id).where(Users.id == user.id)).scalar_one() == user.id
    assert db.execute(select(func.count()).select_from(Reviews)).scalar_one() == reviews_before
    assert db.execute(select(func.count()).select_from(StageDecisions)).scalar_one() == decisions_before
