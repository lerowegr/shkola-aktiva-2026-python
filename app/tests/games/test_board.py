from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.domain.games.board import game_board, overall_board, rank_points
from app.models import Userstatus
from app.tests.games.support import make_staff, make_user, play


def _candidate(db: Session, first_name: str, **fields: Any) -> str:
    user = make_user(db, firstName=first_name, lastName=None, **fields)
    return user.id


def test_game_board_top_own_row_and_no_staff(db: Session) -> None:
    ann = _candidate(db, "Анна")
    boris = _candidate(db, "Борис")
    master = make_staff(db, [], name="Мастер")
    play(db, ann, "CATCH", 50)
    play(db, boris, "CATCH", 80)
    play(db, master.id, "CATCH", 500)

    board = game_board(db, "CATCH", ann, staff=False)
    assert board["game"] == "CATCH"
    assert board["players"] == 2
    rows = board["rows"]
    assert isinstance(rows, list)
    assert [row["score"] for row in rows] == [80, 50]
    assert rows[0]["rank"] == 1
    assert rows[1]["rank"] == 2
    assert rows[1]["isMe"] is True
    assert str(rows[1]["name"]).startswith("Игрок ")
    assert all(row["fullName"] is None for row in rows)
    assert board["me"] == {"rank": 2, "players": 2}


def test_game_board_nickname_and_staff_full_name(db: Session) -> None:
    ann = _candidate(db, "Анна", nickname="Звезда")
    play(db, ann, "CATCH", 10)
    plain = game_board(db, "CATCH", ann, staff=False)
    staff = game_board(db, "CATCH", ann, staff=True)
    plain_rows = plain["rows"]
    staff_rows = staff["rows"]
    assert isinstance(plain_rows, list) and isinstance(staff_rows, list)
    assert plain_rows[0]["name"] == "Звезда"
    assert plain_rows[0]["fullName"] is None
    assert staff_rows[0]["fullName"] == "Анна"


def test_game_board_lower_is_better_and_ties(db: Session) -> None:
    ann = _candidate(db, "Анна")
    boris = _candidate(db, "Борис")
    vera = _candidate(db, "Вера")
    play(db, ann, "MEMORY", 12, moves=12, duration_ms=40_000)
    play(db, boris, "MEMORY", 10, moves=10, duration_ms=40_000)
    play(db, vera, "MEMORY", 12, moves=12, duration_ms=35_000)
    board = game_board(db, "MEMORY", ann, staff=False)
    rows = board["rows"]
    assert isinstance(rows, list)
    assert [row["score"] for row in rows] == [10, 12, 12]
    # Равные очки решает время: 35с лучше 40с.
    assert [row["rank"] for row in rows] == [1, 2, 3]
    assert rows[1]["durationMs"] == 35_000
    assert board["me"] == {"rank": 3, "players": 3}


def test_game_board_limit_appends_me_and_hides_blocked(db: Session) -> None:
    top = _candidate(db, "Первая")
    middle = _candidate(db, "Вторая")
    me = _candidate(db, "Третья")
    blocked = make_user(db, firstName="Заблокированная", lastName=None, status=Userstatus.BLOCKED)
    play(db, top, "CATCH", 90)
    play(db, middle, "CATCH", 80)
    play(db, me, "CATCH", 70)
    play(db, blocked.id, "CATCH", 999)

    board = game_board(db, "CATCH", me, limit=1, staff=False)
    rows = board["rows"]
    assert isinstance(rows, list)
    assert board["players"] == 3
    assert len(rows) == 2
    assert rows[0]["rank"] == 1 and rows[0]["isMe"] is False
    assert rows[1]["rank"] == 3 and rows[1]["isMe"] is True
    assert board["me"] == {"rank": 3, "players": 3}

    top_board = game_board(db, "CATCH", top, limit=1, staff=False)
    top_rows = top_board["rows"]
    assert isinstance(top_rows, list)
    assert len(top_rows) == 1 and top_rows[0]["isMe"] is True


def test_overall_rank_points_and_me(db: Session) -> None:
    ann = _candidate(db, "Анна")
    boris = _candidate(db, "Борис")
    vera = _candidate(db, "Вера")
    play(db, ann, "CATCH", 90)
    play(db, boris, "CATCH", 60)
    play(db, vera, "CATCH", 30)
    play(db, ann, "MEMORY", 20)
    play(db, boris, "MEMORY", 10)

    overall = overall_board(db, vera, staff=False)
    rows = overall["rows"]
    assert isinstance(rows, list)
    # CATCH: Анна 1000, Борис 667, Вера 333; MEMORY: Борис 1000, Анна 500.
    assert [row["points"] for row in rows] == [1667, 1500, 333]
    assert [row["played"] for row in rows] == [2, 2, 1]
    assert [row["rank"] for row in rows] == [1, 2, 3]
    assert rows[2]["isMe"] is True
    assert rows[2]["breakdown"] == [{"game": "CATCH", "rank": 3, "points": 333}]
    assert overall["players"] == 3
    assert overall["me"] == {"rank": 3, "points": 333, "players": 3}
    assert rank_points(1, 3) == 1000
    assert rank_points(2, 3) == 667
    assert rank_points(3, 3) == 333
    assert rank_points(1, 0) == 0


def test_overall_staff_names_and_append_me(db: Session) -> None:
    ann = make_user(db, firstName="Анна", lastName="Иванова")
    boris = make_user(db, firstName="Борис", lastName="Петров")
    vera = make_user(db, firstName="Вера", lastName="Сидорова")
    play(db, ann.id, "CATCH", 90)
    play(db, boris.id, "CATCH", 60)
    play(db, vera.id, "CATCH", 30)

    plain = overall_board(db, vera.id, staff=False)
    plain_rows = plain["rows"]
    assert isinstance(plain_rows, list)
    assert [row["fullName"] for row in plain_rows] == [None, None, None]
    staff = overall_board(db, vera.id, staff=True)
    staff_rows = staff["rows"]
    assert isinstance(staff_rows, list)
    assert [row["fullName"] for row in staff_rows] == ["Анна Иванова", "Борис Петров", "Вера Сидорова"]

    limited = overall_board(db, vera.id, limit=1, staff=False)
    limited_rows = limited["rows"]
    assert isinstance(limited_rows, list)
    assert len(limited_rows) == 2
    assert limited_rows[0]["rank"] == 1
    assert limited_rows[1]["rank"] == 3 and limited_rows[1]["isMe"] is True
    assert limited["players"] == 3
    assert limited["me"] == {"rank": 3, "points": 333, "players": 3}

    stranger = _candidate(db, "Новый")
    empty = overall_board(db, stranger, staff=False)
    assert empty["me"] is None


def test_public_rating_recursively_has_no_real_names_emails_or_telegram(db: Session) -> None:
    viewer = _candidate(db, "Зритель")
    secret = make_user(
        db,
        firstName="СекретноеИмя",
        lastName="СекретнаяФамилия",
        email="secret.ann@demo.local",
        telegramId="777001",
        telegramUsername="ann_secret_tg",
        phone="+79990001122",
    )
    play(db, viewer, "CATCH", 10)
    play(db, secret.id, "CATCH", 20)
    play(db, secret.id, "MEMORY", 12, moves=12, duration_ms=40_000)
    play(db, viewer, "MEMORY", 14, moves=14, duration_ms=40_000)

    secrets = [
        "СекретноеИмя",
        "СекретнаяФамилия",
        "secret.ann@demo.local",
        "777001",
        "ann_secret_tg",
        "+79990001122",
        secret.id,
    ]
    forbidden_keys = {
        "email",
        "telegramId",
        "telegramUsername",
        "firstName",
        "lastName",
        "phone",
        "nickname",
        "seq",
        "userId",
    }

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                assert key not in forbidden_keys, key
                if key == "fullName":
                    assert item is None
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str):
            for needle in secrets:
                assert needle not in value

    for board in (
        game_board(db, "CATCH", viewer, staff=False),
        game_board(db, "MEMORY", viewer, staff=False),
        overall_board(db, viewer, staff=False),
    ):
        walk(board)
