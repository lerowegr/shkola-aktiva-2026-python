"""Результаты мини-игр: сохранить партию и узнать своё место.

Рейтинг — только среди кандидатов: организаторы играют, чтобы проверить,
и не должны отодвигать кандидатов. Чужих имён наружу нет — только место
и сколько всего играло.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import as_utc
from app.domain.games.rules import GAMES, RATED_GAMES, ResultInput, implausible, is_better
from app.models import Gamekind, GameResults, UserRoles, Users, Userstatus


@dataclass(frozen=True)
class Best:
    score: int
    moves: int | None
    duration_ms: int


def _naive_utc(value: datetime | str | None) -> datetime:
    if value is None:
        return datetime.now(UTC).replace(tzinfo=None)
    return as_utc(value).replace(tzinfo=None)


def _order(game: str) -> list[Any]:
    if GAMES[game].better == "lower":  # type: ignore[index]
        return [GameResults.score.asc(), GameResults.durationMs.asc()]
    return [GameResults.score.desc(), GameResults.durationMs.asc()]


def own_best(session: Session, user_id: str, game: str) -> Best | None:
    statement = (
        select(GameResults.score, GameResults.moves, GameResults.durationMs)
        .where(GameResults.userId == user_id, GameResults.game == Gamekind(game))
        .order_by(*_order(game))
        .limit(1)
    )
    row = session.execute(statement).first()
    if row is None:
        return None
    return Best(
        score=int(row.score),
        moves=int(row.moves) if row.moves is not None else None,
        duration_ms=int(row.durationMs),
    )


def candidate_bests(session: Session, game: str) -> list[tuple[str, Best]]:
    """Лучший результат каждого кандидата в игре."""
    role_exists = select(UserRoles.id).where(UserRoles.userId == Users.id).exists()
    statement = (
        select(GameResults.userId, GameResults.score, GameResults.moves, GameResults.durationMs)
        .join(Users, Users.id == GameResults.userId)
        .where(
            GameResults.game == Gamekind(game),
            Users.isOwner.is_(False),
            Users.status == Userstatus.ACTIVE,
            ~role_exists,
        )
        .order_by(GameResults.userId, *_order(game))
        .ext(distinct_on(GameResults.userId))
    )
    return [
        (
            str(row.userId),
            Best(
                score=int(row.score),
                moves=int(row.moves) if row.moves is not None else None,
                duration_ms=int(row.durationMs),
            ),
        )
        for row in session.execute(statement).all()
    ]


def save_result(
    session: Session,
    user_id: str,
    data: ResultInput,
    now: datetime | str | None = None,
) -> dict[str, object]:
    problem = implausible(data)
    if problem:
        return {"ok": False, "message": problem}

    now_naive = _naive_utc(now)
    last = session.execute(
        select(GameResults.createdAt)
        .where(GameResults.userId == user_id, GameResults.game == Gamekind(data.game))
        .order_by(GameResults.createdAt.desc())
        .limit(1)
    ).scalar_one_or_none()
    if last is not None:
        last_naive = _naive_utc(last)
        # Две партии не могут закончиться чаще, чем длится одна.
        if now_naive - last_naive < timedelta(milliseconds=data.duration_ms * 0.9):
            return {
                "ok": False,
                "message": "Результаты приходят быстрее, чем идёт игра. Сыграйте ещё раз.",
            }

    before = own_best(session, user_id, data.game)
    session.add(
        GameResults(
            id=new_cuid(),
            userId=user_id,
            game=Gamekind(data.game),
            score=data.score,
            moves=data.moves,
            durationMs=data.duration_ms,
            createdAt=now_naive,
        )
    )
    session.flush()
    return {
        "ok": True,
        "record": before is None or is_better(data.game, data, before),
    }


def standing(session: Session, user_id: str, game: str) -> dict[str, object]:
    bests = candidate_bests(session, game)
    best = own_best(session, user_id, game)
    plays = session.execute(
        select(func.count())
        .select_from(GameResults)
        .where(GameResults.userId == user_id, GameResults.game == Gamekind(game))
    ).scalar_one()

    mine = next((row_best for row_user, row_best in bests if row_user == user_id), None)
    rank: int | None = None
    if mine is not None:
        rank = 1 + sum(1 for _row_user, other in bests if is_better(game, other, mine))

    return {
        "game": game,
        "best": (
            {
                "score": best.score,
                "moves": best.moves,
                "durationMs": best.duration_ms,
            }
            if best is not None
            else None
        ),
        "rank": rank,
        "players": len(bests),
        "plays": int(plays),
    }


def standings(session: Session, user_id: str) -> list[dict[str, object]]:
    return [standing(session, user_id, game) for game in RATED_GAMES]


def games_activity(session: Session) -> dict[str, int]:
    """Для дашборда: сколько кандидатов играло и сколько партий."""
    role_exists = select(UserRoles.id).where(UserRoles.userId == Users.id).exists()
    has_results = select(GameResults.id).where(GameResults.userId == Users.id).exists()
    players = session.execute(
        select(func.count()).select_from(Users).where(Users.isOwner.is_(False), ~role_exists, has_results)
    ).scalar_one()
    plays = session.execute(
        select(func.count())
        .select_from(GameResults)
        .join(Users, Users.id == GameResults.userId)
        .where(Users.isOwner.is_(False), ~role_exists)
    ).scalar_one()
    return {"players": int(players), "plays": int(plays)}
