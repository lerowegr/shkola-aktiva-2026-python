"""Админка «Теста про ША»: вопросы, результаты и CSV."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_permission
from app.core.audit import audit
from app.core.config import get_settings
from app.core.season import require_current_season_id
from app.core.serialization import json_ready
from app.db.session import get_db
from app.domain.quiz.store import (
    QuestionInput,
    delete_quiz_question,
    load_quiz,
    move_quiz_question,
    save_quiz_question,
)
from app.domain.users.actor import CurrentUser

router = APIRouter()


class QuizSaveBody(BaseModel):
    id: str | None = Field(None, min_length=1)
    text: str = Field(max_length=300)
    options: list[Annotated[str, Field(max_length=150)]] = Field(max_length=6)
    correct: int = Field(ge=0, le=5)
    isActive: bool


class QuizIdBody(BaseModel):
    id: str = Field(min_length=1)


class QuizMoveBody(BaseModel):
    id: str = Field(min_length=1)
    dir: Literal["up", "down"]


@router.get("/api/admin/quiz")
def admin_quiz_get(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> JSONResponse:
    season_id = require_current_season_id(session)
    return JSONResponse(json_ready({"questions": load_quiz(session, season_id)}))


@router.post("/api/admin/quiz/save")
def admin_quiz_save(
    payload: Annotated[ActionPayload[QuizSaveBody], Depends(action(QuizSaveBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> dict[str, object]:
    body = payload.body
    season_id = require_current_season_id(payload.session)
    result = save_quiz_question(
        payload.session,
        season_id,
        QuestionInput(
            id=body.id,
            text=body.text,
            options=list(body.options),
            correct=body.correct,
            is_active=body.isActive,
        ),
    )
    if not result["ok"]:
        return result
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="quiz.question",
        entity_type="question",
        entity_id=body.id,
        meta={"text": body.text},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": "Вопрос сохранён."}


@router.post("/api/admin/quiz/delete")
def admin_quiz_delete(
    payload: Annotated[ActionPayload[QuizIdBody], Depends(action(QuizIdBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    result = delete_quiz_question(payload.session, season_id, payload.body.id)
    if not result["ok"]:
        return result
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="quiz.delete",
        entity_type="question",
        entity_id=payload.body.id,
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": "Вопрос удалён."}


@router.post("/api/admin/quiz/move")
def admin_quiz_move(
    payload: Annotated[ActionPayload[QuizMoveBody], Depends(action(QuizMoveBody))],
    _actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    result = move_quiz_question(payload.session, season_id, payload.body.id, payload.body.dir)
    if result["ok"]:
        payload.session.commit()
    return result
