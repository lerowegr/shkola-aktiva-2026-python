"""Мини-игры, ежедневное задание и рейтинг под псевдонимами."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_signed_in, require_user
from app.core.serialization import json_ready
from app.db.session import get_db
from app.domain.games.board import game_board, overall_board
from app.domain.games.daily import DailyInput, daily_status, msk_hour, solve_daily
from app.domain.games.results import save_result, standing, standings
from app.domain.games.rules import RATED_GAMES, ResultInput, game_by_slug
from app.domain.notifications.notify import NotifyInput, notify
from app.domain.users.actor import CurrentUser

router = APIRouter()

RatedGame = Literal["MEMORY", "SLIDE", "CATCH", "TETRIS", "PIXEL", "SNAKE", "MERGE"]
DailyKind = Literal["MEMORY", "PIXEL", "QUIZ"]


class GameResultBody(BaseModel):
    game: RatedGame
    score: int
    moves: int | None = None
    durationMs: int


class DailySolveBody(BaseModel):
    kind: DailyKind
    score: int
    moves: int | None = None
    durationMs: int


def _now() -> datetime:
    return datetime.now(UTC)


@router.get("/api/cabinet/games")
def games_get(
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    return JSONResponse(json_ready({"games": standings(session, user.id), "staff": user.is_staff}))


@router.get("/api/cabinet/games/board")
def games_board_get(
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
    game: Annotated[str, Query()] = "",
) -> JSONResponse:
    kind = game_by_slug(game)
    if kind is None:
        raise HTTPException(status_code=404, detail="Такой игры нет.")
    board = game_board(session, kind, user.id, staff=user.is_staff)
    return JSONResponse(json_ready(board))


@router.post("/api/cabinet/games/result")
def games_result_post(
    payload: Annotated[ActionPayload[GameResultBody], Depends(action(GameResultBody))],
    user: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    body = payload.body
    assert body.game in RATED_GAMES
    saved = save_result(
        payload.session,
        user.id,
        ResultInput(
            game=body.game,
            score=body.score,
            moves=body.moves,
            duration_ms=body.durationMs,
        ),
    )
    if not saved["ok"]:
        return saved
    current = standing(payload.session, user.id, body.game)
    payload.session.commit()
    return {"ok": True, "record": saved["record"], "standing": current}


@router.get("/api/cabinet/daily")
def daily_get(
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    now = _now()
    status = daily_status(session, user.id, now)
    if not status["solved"] and msk_hour(now) >= 10:
        notify(
            session,
            [
                NotifyInput(
                    user_id=user.id,
                    category="SYSTEM",
                    title="Задание дня ждёт",
                    body="Одна головоломка — и серия растёт.",
                    url="/cabinet/daily",
                    key=f"daily:{status['date']}",
                )
            ],
        )
    return JSONResponse(json_ready(status))


@router.post("/api/cabinet/daily/solve")
def daily_solve_post(
    payload: Annotated[ActionPayload[DailySolveBody], Depends(action(DailySolveBody))],
    user: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    body = payload.body
    result = solve_daily(
        payload.session,
        user.id,
        DailyInput(
            kind=body.kind,
            score=body.score,
            moves=body.moves,
            time_ms=body.durationMs,
        ),
        now=_now(),
    )
    if result["ok"]:
        payload.session.commit()
    return result


@router.get("/api/cabinet/rating")
def rating_get(
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    return JSONResponse(json_ready(overall_board(session, user.id, staff=user.is_staff)))
