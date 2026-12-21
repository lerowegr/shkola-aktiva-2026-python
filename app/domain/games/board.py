"""Публичные таблицы рейтинга: топ игры и общий зачёт.

Только кандидаты (как в личном месте): организаторы играют вне рейтинга.
Наружу — псевдонимы и аватарки; настоящее имя — только если смотрит staff
(«админы видят всё», кандидаты друг друга — нет).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.domain.games.rules import GAMES, RATED_GAMES, is_better, js_round
from app.domain.profile.display import display_name
from app.models import Gamekind, GameResults, UserRoles, Users, Userstatus


@dataclass(frozen=True)
class Best:
    user_id: str
    score: int
    moves: int | None
    duration_ms: int
    nickname: str | None
    seq: int
    avatar_key: str | None
    first_name: str | None
    last_name: str | None


def _avatar_url(key: str | None) -> str | None:
    return f"/api/avatars/{key}" if key else None


def _full_name(row: Best) -> str | None:
    name = " ".join(part for part in (row.first_name, row.last_name) if part).strip()
    return name or None


def _game_bests(session: Session, game: str) -> list[Best]:
    """Лучший результат каждого кандидата + данные для подписи строки."""
    if GAMES[game].better == "lower":  # type: ignore[index]
        order = (GameResults.score.asc(), GameResults.durationMs.asc())
    else:
        order = (GameResults.score.desc(), GameResults.durationMs.asc())

    role_exists = select(UserRoles.id).where(UserRoles.userId == Users.id).exists()
    statement = (
        select(
            GameResults.userId,
            GameResults.score,
            GameResults.moves,
            GameResults.durationMs,
            Users.nickname,
            Users.seq,
            Users.avatarKey,
            Users.firstName,
            Users.lastName,
        )
        .join(Users, Users.id == GameResults.userId)
        .where(
            GameResults.game == Gamekind(game),
            Users.isOwner.is_(False),
            Users.status == Userstatus.ACTIVE,
            ~role_exists,
        )
        .order_by(GameResults.userId, *order)
        .ext(distinct_on(GameResults.userId))
    )
    return [
        Best(
            user_id=str(row.userId),
            score=int(row.score),
            moves=int(row.moves) if row.moves is not None else None,
            duration_ms=int(row.durationMs),
            nickname=str(row.nickname) if row.nickname is not None else None,
            seq=int(row.seq),
            avatar_key=str(row.avatarKey) if row.avatarKey is not None else None,
            first_name=str(row.firstName) if row.firstName is not None else None,
            last_name=str(row.lastName) if row.lastName is not None else None,
        )
        for row in session.execute(statement).all()
    ]


def _ranked(game: str, bests: list[Best]) -> list[tuple[int, Best]]:
    ranked = [(1 + sum(1 for other in bests if is_better(game, other, row)), row) for row in bests]
    ranked.sort(key=lambda item: item[0])
    return ranked


def game_board(
    session: Session,
    game: str,
    me_id: str,
    *,
    limit: int = 20,
    staff: bool = False,
) -> dict[str, object]:
    rows = _ranked(game, _game_bests(session, game))
    mine = next(((rank, row) for rank, row in rows if row.user_id == me_id), None)
    visible = list(rows[:limit])
    if mine is not None and not any(row.user_id == me_id for _rank, row in visible):
        visible.append(mine)

    return {
        "game": game,
        "rows": [
            {
                "rank": rank,
                "name": display_name(row),
                "avatar": _avatar_url(row.avatar_key),
                "score": row.score,
                "moves": row.moves,
                "durationMs": row.duration_ms,
                "isMe": row.user_id == me_id,
                "fullName": _full_name(row) if staff else None,
            }
            for rank, row in visible
        ],
        "players": len(rows),
        "me": {"rank": mine[0], "players": len(rows)} if mine is not None else None,
    }


def rank_points(rank: int, players: int) -> int:
    """Ранговые баллы: масштабонезависимы, направление игры неважно."""
    if players <= 0:
        return 0
    return js_round(1000 * (1 - (rank - 1) / players))


def overall_board(
    session: Session,
    me_id: str,
    *,
    limit: int = 20,
    staff: bool = False,
) -> dict[str, object]:
    totals: dict[str, dict[str, Any]] = {}
    for game in RATED_GAMES:
        rows = _ranked(game, _game_bests(session, game))
        players = len(rows)
        for rank, row in rows:
            points = rank_points(rank, players)
            entry = totals.get(row.user_id)
            if entry is None:
                entry = {"points": 0, "played": 0, "breakdown": [], "profile": row}
                totals[row.user_id] = entry
            entry["points"] = int(entry["points"]) + points
            entry["played"] = int(entry["played"]) + 1
            breakdown = entry["breakdown"]
            assert isinstance(breakdown, list)
            breakdown.append({"game": game, "rank": rank, "points": points})

    entries = [{"user_id": user_id, **entry} for user_id, entry in totals.items()]
    entries.sort(
        key=lambda entry: (
            -int(entry["points"]),
            -int(entry["played"]),
            int(entry["profile"].seq),
        )
    )
    for index, entry in enumerate(entries):
        entry["rank"] = index + 1

    visible = entries[:limit]
    mine = next((entry for entry in entries if entry["user_id"] == me_id), None)
    if mine is not None and not any(entry["user_id"] == me_id for entry in visible):
        visible.append(mine)

    def to_row(entry: dict[str, Any]) -> dict[str, object]:
        profile: Best = entry["profile"]
        return {
            "rank": entry["rank"],
            "name": display_name(profile),
            "avatar": _avatar_url(profile.avatar_key),
            "points": entry["points"],
            "played": entry["played"],
            "isMe": entry["user_id"] == me_id,
            "fullName": _full_name(profile) if staff else None,
            "breakdown": entry["breakdown"],
        }

    players = len(entries)
    return {
        "rows": [to_row(entry) for entry in visible],
        "players": players,
        "me": ({"rank": mine["rank"], "points": mine["points"], "players": players} if mine is not None else None),
    }
